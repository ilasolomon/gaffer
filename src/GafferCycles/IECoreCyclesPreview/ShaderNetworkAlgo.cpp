//////////////////////////////////////////////////////////////////////////
//
//  Copyright (c) 2018, Alex Fuller, Image Engine Design Inc.
//  All rights reserved.
//
//  Redistribution and use in source and binary forms, with or without
//  modification, are permitted provided that the following conditions are
//  met:
//
//      * Redistributions of source code must retain the above
//        copyright notice, this list of conditions and the following
//        disclaimer.
//
//      * Redistributions in binary form must reproduce the above
//        copyright notice, this list of conditions and the following
//        disclaimer in the documentation and/or other materials provided with
//        the distribution.
//
//      * Neither the name of John Haddon nor the names of
//        any other contributors to this software may be used to endorse or
//        promote products derived from this software without specific prior
//        written permission.
//
//  THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS
//  IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
//  THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
//  PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR
//  CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
//  EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
//  PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
//  PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
//  LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
//  NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
//  SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
//
//////////////////////////////////////////////////////////////////////////

#include "GafferCycles/IECoreCyclesPreview/ShaderNetworkAlgo.h"

#include "GafferCycles/IECoreCyclesPreview/SocketAlgo.h"

#include "TextureAlgo.h"

#include "IECoreScene/Shader.h"
#include "IECoreScene/ShaderNetworkAlgo.h"

#include "IECoreMaterialX/ShaderNetworkAlgo.h"

#include "IECore/AngleConversion.h"
#include "IECore/LRUCache.h"
#include "IECore/MessageHandler.h"
#include "IECore/SearchPath.h"
#include "IECore/SimpleTypedData.h"
#include "IECore/RampData.h"
#include "IECore/VectorTypedData.h"

#include "Imath/ImathFun.h"

#include "boost/algorithm/string.hpp"
#include "boost/algorithm/string/predicate.hpp"
#include "boost/lexical_cast.hpp"
#include "boost/unordered_map.hpp"

// Cycles
IECORE_PUSH_DEFAULT_VISIBILITY
#include "kernel/types.h"
#include "scene/shader_nodes.h"
#include "scene/object.h"
#include "scene/osl.h"
#include "util/path.h"
#include "util/version.h"
IECORE_POP_DEFAULT_VISIBILITY

#include "OSL/oslquery.h"

#include "fmt/format.h"

#include "tbb/blocked_range.h"
#include "tbb/parallel_for.h"

#include <array>
#include <filesystem>
#include <set>
#include <unordered_map>

using namespace std;
using namespace Imath;
using namespace IECore;
using namespace IECoreScene;
using namespace IECoreCycles;

namespace
{

std::string shaderCacheGetter( const std::string &shaderName, size_t &cost )
{
	cost = 1;
	const char *oslShaderPaths = getenv( "OSL_SHADER_PATHS" );
	SearchPath searchPath( oslShaderPaths ? oslShaderPaths : "" );
	boost::filesystem::path path = searchPath.find( shaderName + ".oso" );
	if( path.empty() )
	{
		return shaderName;
	}
	else
	{
		return path.generic_string();
	}
}

using ShaderSearchPathCache = IECore::LRUCache<std::string, std::string>;
ShaderSearchPathCache g_shaderSearchPathCache( shaderCacheGetter, 10000 );

using ShaderMap = boost::unordered_map<ShaderNetwork::Parameter, ccl::ShaderNode *>;

// MaterialX default geometric properties
// ======================================
//
// MaterialX's OSL code generator tags inputs that default to a geometric property
// with `mtlx_defaultgeomprop` metadata, eg. `"Tworld"` for the `tangent` input of
// `ND_normalmap`. When such an input is unconnected, the OSL code falls back to its
// own default, which is `dPdu` for `Tworld` and `dPdv` for `Bworld`. In Cycles
// those follow the parameterisation of each triangle rather than the UVs, so
// normal maps (and anisotropy) point in arbitrary directions.
//
// Cycles 5.2 connects some of these inputs itself, but Cycles 5.1 only
// recognises the old `defaultgeomprop` name, and even 5.2 uses the radial
// `geometry.Tangent`, which isn't derived from the UVs either. So at render
// time we connect unconnected `Tworld` and `Bworld` inputs to a UV tangent
// frame built from Cycles' own nodes. Cycles then computes MikkTSpace tangents
// for meshes that use the shader, from their FaceVarying `uv`, unless the mesh
// provides `uv.tangent` and `uv.tangent_sign` itself.

struct GeomPropDefaults
{
	// Pairs of input name and default geometric property.
	std::vector<std::pair<std::string, std::string>> inputs;
	// True for shaders that output closures (ie. surface shaders).
	bool closure = false;
};

using GeomPropDefaultsPtr = std::shared_ptr<const GeomPropDefaults>;

GeomPropDefaultsPtr geomPropDefaultsGetter( const std::string &shaderFileName, size_t &cost )
{
	cost = 1;
	auto result = std::make_shared<GeomPropDefaults>();
	OSL::OSLQuery query;
	if( !query.open( shaderFileName ) )
	{
		return result;
	}

	for( size_t i = 0; i < query.nparams(); ++i )
	{
		const OSL::OSLQuery::Parameter *parameter = query.getparam( i );
		if( parameter->isoutput )
		{
			result->closure = result->closure || parameter->isclosure;
			continue;
		}
		for( const auto &metadata : parameter->metadata )
		{
			if( metadata.name == "mtlx_defaultgeomprop" && metadata.type == OIIO::TypeDesc::STRING && metadata.sdefault.size() )
			{
				result->inputs.push_back( { parameter->name.string(), metadata.sdefault[0].string() } );
			}
		}
	}

	return result;
}

using GeomPropDefaultsCache = IECore::LRUCache<std::string, GeomPropDefaultsPtr>;
GeomPropDefaultsCache g_geomPropDefaultsCache( geomPropDefaultsGetter, 10000 );

// A world space UV tangent frame, shared by all the nodes of a graph.
struct TangentFrame
{

	ccl::ShaderOutput *tangent( ccl::ShaderGraph *graph )
	{
		if( !m_tangent )
		{
			// Orthogonal to the shading normal, like the `tangent` input of
			// Cycles' `normal_map`.
			auto tangentNode = graph->create_node<ccl::TangentNode>();
			tangentNode->set_direction_type( ccl::NODE_TANGENT_UVMAP );
			m_tangent = tangentNode->output( "Tangent" );
		}
		return m_tangent;
	}

	ccl::ShaderOutput *bitangent( ccl::ShaderGraph *graph )
	{
		if( !m_bitangent )
		{
			// `tangent_sign * cross( N, T )`, the MikkTSpace bitangent, as used by
			// Cycles' `normal_map`.
			auto sign = graph->create_node<ccl::AttributeNode>();
			sign->set_attribute( ccl::ustring( "tangent_sign" ) );
			auto geometry = graph->create_node<ccl::GeometryNode>();
			auto cross = graph->create_node<ccl::VectorMathNode>();
			cross->set_math_type( ccl::NODE_VECTOR_MATH_CROSS_PRODUCT );
			graph->connect( geometry->output( "Normal" ), cross->input( "Vector1" ) );
			graph->connect( tangent( graph ), cross->input( "Vector2" ) );
			auto scale = graph->create_node<ccl::VectorMathNode>();
			scale->set_math_type( ccl::NODE_VECTOR_MATH_SCALE );
			graph->connect( cross->output( "Vector" ), scale->input( "Vector1" ) );
			graph->connect( sign->output( "Fac" ), scale->input( "Scale" ) );
			m_bitangent = scale->output( "Vector" );
		}
		return m_bitangent;
	}

	private :

		ccl::ShaderOutput *m_tangent = nullptr;
		ccl::ShaderOutput *m_bitangent = nullptr;

};

// Surface shaders only use their tangent for anisotropic specular, and computing
// tangents has a cost for every mesh using the shader. So we only provide them
// when an anisotropy that depends on the tangent is non-zero or connected. Scattering
// anisotropies are phase function parameters, which don't.
bool usesTangent( const IECoreScene::Shader *shader, const IECoreScene::ShaderNetwork *shaderNetwork, const ShaderNetwork::Parameter &shaderParameter )
{
	for( const auto &[name, value] : shader->parameters() )
	{
		const std::string &n = name.string();
		if(
			!boost::ends_with( n, "nisotropy" ) ||
			boost::icontains( n, "scatter" ) || boost::icontains( n, "subsurface" )
		)
		{
			continue;
		}
		const FloatData *f = runTimeCast<const FloatData>( value.get() );
		if( ( f && f->readable() != 0.0f ) || shaderNetwork->input( { shaderParameter.shader, name } ) )
		{
			return true;
		}
	}
	return false;
}

void connectGeomPropDefaults( ccl::ShaderNode *node, const std::string &shaderFileName, const IECoreScene::Shader *shader, const IECoreScene::ShaderNetwork *shaderNetwork, const ShaderNetwork::Parameter &shaderParameter, ccl::ShaderGraph *shaderGraph, TangentFrame &tangentFrame )
{
	const GeomPropDefaultsPtr defaults = g_geomPropDefaultsCache.get( shaderFileName );
	if( defaults->inputs.empty() )
	{
		return;
	}

	bool checkedTangentUse = false;
	bool tangentUsed = true;
	for( const auto &[inputName, geomProp] : defaults->inputs )
	{
		if( geomProp != "Tworld" && geomProp != "Bworld" )
		{
			continue;
		}

		ccl::ShaderInput *input = node->input( ccl::ustring( inputName ) );
		if( !input || input->link )
		{
			continue;
		}

		if( defaults->closure && !checkedTangentUse )
		{
			tangentUsed = usesTangent( shader, shaderNetwork, shaderParameter );
			checkedTangentUse = true;
		}
		if( !tangentUsed )
		{
			return;
		}

		shaderGraph->connect(
			geomProp == "Tworld" ? tangentFrame.tangent( shaderGraph ) : tangentFrame.bitangent( shaderGraph ),
			input
		);
	}
}

// MaterialX's `tangent` and `bitangent` nodes output `normalize( dPdu )` and
// `normalize( dPdv )`, transformed to their `space`. In Cycles those follow each
// triangle rather than the UVs, so we output the UV tangent frame instead.
bool isMtlxTangent( const IECoreScene::Shader *shader )
{
	return
		boost::ends_with( shader->getName(), "ND_tangent_vector3" ) ||
		boost::ends_with( shader->getName(), "ND_bitangent_vector3" )
	;
}

ccl::ShaderNode *convertMtlxTangent( const IECoreScene::Shader *shader, ccl::ShaderGraph *shaderGraph, TangentFrame &tangentFrame )
{
	std::string space = "object";
	int index = 0;
	for( const auto &[name, value] : shader->parameters() )
	{
		if( name == "space" )
		{
			if( auto d = runTimeCast<const StringData>( value.get() ) )
			{
				space = d->readable();
			}
		}
		else if( name == "index" )
		{
			if( auto d = runTimeCast<const IntData>( value.get() ) )
			{
				index = d->readable();
			}
		}
	}

	if( index != 0 )
	{
		msg(
			Msg::Warning, "IECoreCycles::ShaderNetworkAlgo",
			fmt::format( "MaterialX node \"{}\" with `index` {} is not supported, and will use the default UVs.", shader->getName(), index )
		);
	}

	// A single output, so that connections from `out` find it.
	auto transform = shaderGraph->create_node<ccl::VectorTransformNode>();
	transform->set_transform_type( ccl::NODE_VECTOR_TRANSFORM_TYPE_VECTOR );
	transform->set_convert_from( ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_WORLD );
	transform->set_convert_to( space == "world" ? ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_WORLD : ccl::NODE_VECTOR_TRANSFORM_CONVERT_SPACE_OBJECT );
	shaderGraph->connect(
		boost::ends_with( shader->getName(), "ND_bitangent_vector3" ) ? tangentFrame.bitangent( shaderGraph ) : tangentFrame.tangent( shaderGraph ),
		transform->input( "Vector" )
	);
	return transform;
}

ccl::ShaderNode *convertWalk( const ShaderNetwork::Parameter &outputParameter, const IECoreScene::ShaderNetwork *shaderNetwork, const std::string &namePrefix, ccl::Scene *scene, ccl::ShaderGraph *shaderGraph, ShaderMap &converted, TangentFrame &tangentFrame )
{
	// Reuse previously created node if we can.
	const IECoreScene::Shader *shader = shaderNetwork->getShader( outputParameter.shader );
	ccl::ShaderNode *&node = converted[outputParameter.shader];
	if( node )
	{
		return node;
	}

	if( scene->shader_manager->use_osl() && isMtlxTangent( shader ) )
	{
		node = convertMtlxTangent( shader, shaderGraph, tangentFrame );
		node->name = ccl::ustring( namePrefix + outputParameter.shader.string() );
		return node;
	}

	// Create node for shader.

	const ccl::NodeType *nodeType = ccl::NodeType::find( ccl::ustring( shader->getName() ) );
	const bool isOSLShader =
		// If the type says it's OSL, then it's definitely OSL.
		boost::starts_with( shader->getType(), "osl:" ) ||
		// But we're trying to wean ourselves off `Shader::getType()`,
		// as it doesn't round-trip through USD. In this case use
		// some heuristics : if it's not a Cycles shader then assume
		// it's OSL.
		( !boost::starts_with( shader->getType(), "cycles:" ) && !nodeType )
	;

	std::string shaderFileName;
	if( isOSLShader )
	{
		if( scene->shader_manager->use_osl() )
		{
			shaderFileName = g_shaderSearchPathCache.get( shader->getName() );
			node = ccl::OSLShaderManager::osl_node( shaderGraph, scene, shaderFileName.c_str() );
		}
		else
		{
			msg(
				Msg::Warning, "IECoreCycles::ShaderNetworkAlgo",
				fmt::format( "Couldn't load OSL shader \"{}\" as the shading system is not set to OSL.", shader->getName() )
			);
			return node;
		}
	}
	else if( nodeType )
	{
		if( nodeType->type == ccl::NodeType::SHADER && nodeType->create )
		{
			node = shaderGraph->create_node( nodeType );
		}
	}

	if( !node )
	{
		msg( Msg::Warning, "IECoreCycles::ShaderNetworkAlgo", fmt::format( "Couldn't load shader \"{}\"", shader->getName() ) );
		return node;
	}

	node->name = ccl::ustring( namePrefix + outputParameter.shader.string() );

	// Set the shader parameters

	const bool isImageTexture = shader->getName() == "image_texture";

	for( const auto &namedParameter : shader->parameters() )
	{
		// We needed to change any "." found in the socket input names to
		// "__", revert that change here.
		string parameterName = boost::replace_first_copy( namedParameter.first.string(), "__", "." );

		if( const RampffData *rampData = runTimeCast<const RampffData>( namedParameter.second.get() ) )
		{
			// For OSL, ramps are handled by convertToOSLConventions
			assert( !isOSLShader );

			if( const ccl::SocketType *socket = node->type->find_input( ccl::ustring( parameterName.c_str() ) ) )
			{
				SocketAlgo::setRampSocket( node, socket, rampData->readable() );
			}
		}
		else if( const RampfColor3fData *rampData = runTimeCast<const RampfColor3fData>( namedParameter.second.get() ) )
		{
			// For OSL, ramps are handled by convertToOSLConventions
			assert( !isOSLShader );

			if( const ccl::SocketType *socket = node->type->find_input( ccl::ustring( parameterName.c_str() ) ) )
			{
				SocketAlgo::setRampSocket( node, socket, rampData->readable() );
			}
		}
		else if( isImageTexture && parameterName == "filename" )
		{
			if( const StringData *stringData = runTimeCast<const StringData>( namedParameter.second.get() ) )
			{
				string pathFileName( stringData->readable() );
				string fileName = ccl::path_filename( pathFileName );
				size_t offset = fileName.find( "<UDIM>" );
				ccl::ImageTextureNode *imgTexNode = (ccl::ImageTextureNode*)node;
				if( offset != string::npos )
				{
					// Workaround to find all available tiles
					string baseFileName = fileName.substr( 0, offset );
					vector<string> files;
					const std::filesystem::path path( ccl::path_dirname( pathFileName ) );
					for( const auto &d : std::filesystem::directory_iterator( path ) )
					{
						if( std::filesystem::is_regular_file( d.status() ) || std::filesystem::is_symlink( d.status() ) )
						{
							string foundFile = d.path().stem().string();
							if( baseFileName == ( foundFile.substr( 0, offset ) ) )
							{
								files.push_back( foundFile );
							}
						}
					}

					ccl::array<int> tiles;
					for( string file : files )
					{
						tiles.push_back_slow( atoi( file.substr( offset, offset+3 ).c_str() ) );
					}
					imgTexNode->set_tiles( tiles );
				}
				imgTexNode->set_filename( ccl::ustring( pathFileName ) );
			}
		}
		else
		{
			SocketAlgo::setSocket( node, parameterName, namedParameter.second.get() );
		}
	}

	// Recurse through input connections

	for( const auto &connection : shaderNetwork->inputConnections( outputParameter.shader ) )
	{
		ccl::ShaderNode *sourceNode = convertWalk( connection.source, shaderNetwork, namePrefix, scene, shaderGraph, converted, tangentFrame );
		if( !sourceNode )
		{
			continue;
		}

		// We needed to change any "." found in the socket input names to
		// "__", revert that change here.
		string parameterName = boost::replace_first_copy( connection.destination.name.string(), "__", "." );

		InternedString sourceName = connection.source.name;

		if( ccl::ShaderOutput *shaderOutput = IECoreCycles::ShaderNetworkAlgo::output( sourceNode, sourceName ) )
		{
			if( ccl::ShaderInput *shaderInput = IECoreCycles::ShaderNetworkAlgo::input( node, parameterName ) )
			{
				shaderGraph->connect( shaderOutput, shaderInput );
			}
		}
	}

	if( isOSLShader )
	{
		connectGeomPropDefaults( node, shaderFileName, shader, shaderNetwork, outputParameter, shaderGraph, tangentFrame );
	}

	return node;
}

template<typename T>
T parameterValue( const IECore::Data *data, const IECore::InternedString &name, const T &defaultValue )
{
	using DataType = IECore::TypedData<T>;
	if( auto d = runTimeCast<const DataType>( data ) )
	{
		return d->readable();
	}

	IECore::msg(
		IECore::Msg::Warning, "IECoreCycles::ShaderNetworkAlgo",
		fmt::format( "Expected {} but got {} for parameter \"{}\".", DataType::staticTypeName(), data->typeName(), name.c_str() )
	);
	return defaultValue;
}

template<typename T>
T parameterValue( const IECore::CompoundDataMap &parameters, const IECore::InternedString &name, const T &defaultValue )
{
	auto it = parameters.find( name );
	if( it != parameters.end() )
	{
		return parameterValue<T>( it->second.get(), name, defaultValue );
	}

	return defaultValue;
}

const bool g_disableMaterialxUSDShaders = []() -> bool {
	const char *c = getenv( "GAFFERCYCLES_DISABLE_MATERIALX_USD_SHADERS" );
	if( !c )
	{
		return false;
	}
	return strcmp( c, "0" );
}();

const bool g_useLegacyLights = []() -> bool {
	const char *c = getenv( "GAFFERCYCLES_USE_LEGACY_LIGHTS" );
	if( !c )
	{
		return false;
	}
	return strcmp( c, "0" );
}();

// Cycles lights just have a single `strength` parameter which
// we want to present as separate "virtual" parameters for
// intensity, color, exposure.
bool contributesToLightStrength( InternedString parameterName )
{
	return
		parameterName == "intensity" ||
		parameterName == "color" ||
		parameterName == "exposure"
	;
}

Imath::Color3f constantLightStrength( const IECoreScene::ShaderNetwork *light )
{
	const IECoreScene::Shader *lightShader = light->outputShader();

	Imath::Color3f strength( 1 );
	if( !light->input( { light->getOutput().shader, "intensity" } ) )
	{
		strength *= parameterValue<float>( lightShader->parameters(), "intensity", 1.0f );
	}

	if( !light->input( { light->getOutput().shader, "color" } ) )
	{
		strength *= parameterValue<Imath::Color3f>( lightShader->parameters(), "color", Imath::Color3f( 1.0f ) );
	}

	// We don't support input connections to exposure - it seems unlikely that
	// you'd want to texture that.
	strength *= powf( 2.0f, parameterValue<float>( lightShader->parameters(), "exposure", 0.0f ) );

	if(
		!g_useLegacyLights &&
		(
			lightShader->getName() == "disk_light" ||
			lightShader->getName() == "point_light" ||
			lightShader->getName() == "quad_light" ||
			lightShader->getName() == "spot_light"
		)
	)
	{
		// Blender/hdCycles scale by `pi` to convert intensity to radiant flux.
		// We do the same here to ensure lights exported from Blender to USD render
		// with an equivalent strength. This also causes these lights to match
		// the equivalent Arnold light at the same intensity.
		//
		// Though all is not perfect and we still have the following quirks :
		//
		// Blender scales `distant_light` strength down by 4 when exporting intensity
		// to USD and scales intensity up by 4 when importing USD or rendering with hdCycles.
		// For lack of clarity in the UsdLuxLight specification, this value appears to have
		// been chosen as it approximately matches Karma. Given the lack of clarity here, we
		// do not apply the same scaling factor. As a result, distant lights render with 4
		// times less strength than Blender/hdCycles but match Arnold.
		//
		// Cycles and Arnold normalize point (sphere) and spotlights differently,
		// with Arnold lights rendering 4 times brighter than Cycles at the same intensity,
		// though they match when not normalized. For lack of a definition of standard
		// behaviour in UsdLuxLight, we don't attempt to match normalization between the two.
		strength *= M_PI;
	}

	return strength;
}

const InternedString g_empty( "" );
const InternedString g_out( "out" );

// The MaterialX image nodes, converted to OSL shaders, read their `file` with
// OSL's `texture()`, which is only efficient with tiled, MIP-mapped textures.
// Replace plain images with converted copies (see `TextureAlgo`). Native
// Cycles image nodes load whole images, so they don't need this.
const InternedString g_oslFileParameter( "file" );

void convertOSLTextures( ShaderNetwork *network )
{
	struct Texture
	{
		InternedString handle;
		const Shader *shader;
		ShaderPtr converted;
	};

	vector<Texture> textures;
	for( const auto &[handle, shader] : network->shaders() )
	{
		if( shader->parametersData()->member<StringData>( g_oslFileParameter ) && boost::starts_with( shader->getType(), "osl:" ) )
		{
			textures.push_back( { handle, shader.get(), nullptr } );
		}
	}

	// Convert in parallel, since a first conversion can take seconds per image.
	tbb::parallel_for(
		tbb::blocked_range<size_t>( 0, textures.size(), 1 ),
		[&]( const tbb::blocked_range<size_t> &range ) {
			for( size_t i = range.begin(); i != range.end(); ++i )
			{
				Texture &t = textures[i];
				const string &fileName = t.shader->parametersData()->member<StringData>( g_oslFileParameter )->readable();
				const string texture = IECoreCycles::TextureAlgo::textureFileName( fileName );
				if( texture != fileName )
				{
					t.converted = t.shader->copy();
					t.converted->parameters()[g_oslFileParameter] = new StringData( texture );
				}
			}
		}
	);

	for( auto &t : textures )
	{
		if( t.converted )
		{
			network->setShader( t.handle, std::move( t.converted ) );
		}
	}
}

} // namespace

namespace IECoreCycles
{

namespace ShaderNetworkAlgo
{

// These functions do exist in Cycles, however they check the 'ui_name' and not
// the true 'name' which is really annoying, so we check the 'name' with these.
// We might as well use IECore::InternedString here also for a cleaner API.

ccl::ShaderInput *input( ccl::ShaderNode *node, IECore::InternedString name )
{
	ccl::ustring cname = ccl::ustring( name.c_str() );
	for( ccl::ShaderInput *socket : node->inputs )
	{
		if( socket->socket_type.name == cname )
			return socket;
	}

	msg(
		Msg::Warning, "IECoreCycles::ShaderNetworkAlgo",
		fmt::format( "Couldn't find socket input \"{}\" on shaderNode \"{}\"", name.string(), node->name.c_str() )
	);
	return nullptr;
}

ccl::ShaderOutput *output( ccl::ShaderNode *node, IECore::InternedString name )
{
	const ccl::ustring cname = ccl::ustring( name.c_str() );
	for( ccl::ShaderOutput *socket : node->outputs )
	{
		if( socket->socket_type.name == cname )
			return socket;
	}

	// Workaround for degenerate ShaderNetworks in which the output
	// parameter name is not specified correctly. These are currently
	// produced by the ShaderView - see `ShaderView::g_viewDescription`.
	if( name == g_empty || name == g_out )
	{
		if( node->outputs.size() )
		{
			return node->outputs[0];
		}
	}

	msg(
		Msg::Warning, "IECoreCycles::ShaderNetworkAlgo",
		fmt::format( "Couldn't find socket output \"{}\" on shaderNode \"{}\"", name.string(), node->name.c_str() )
	);
	return nullptr;
}

std::unique_ptr<ccl::ShaderGraph> convertGraph( const IECoreScene::ShaderNetwork *surfaceShader,
								const IECoreScene::ShaderNetwork *displacementShader,
								const IECoreScene::ShaderNetwork *volumeShader,
								ccl::Scene *scene,
								const std::string &namePrefix )
{
	std::unique_ptr<ccl::ShaderGraph> graph = std::make_unique<ccl::ShaderGraph>();

	// Shared by the surface, displacement and volume networks.
	TangentFrame tangentFrame;

	using NamedNetwork = std::pair<std::string, const IECoreScene::ShaderNetwork *>;
	for( const auto &[name, network] : { NamedNetwork( "surface", surfaceShader ), NamedNetwork( "displacement", displacementShader ), NamedNetwork( "volume", volumeShader ) } )
	{
		if( !network )
		{
			continue;
		}
		if( network->getOutput().shader.string().empty() )
		{
			msg( Msg::Warning, "IECoreCycles::ShaderNetworkAlgo", "Shader has no output" );
			continue;
		}

		ShaderNetworkPtr toConvert = network->copy();

		/// Hardcoded to the old OSL version to indicate that component connection adapters are
		/// required - even though OSL now supports component connections, the Cycles API AFAIK doesn't.
		IECoreScene::ShaderNetworkAlgo::convertToOSLConventions( toConvert.get(), 10900 );
		// Convert MaterialX nodes that are better suited to native Cycles shaders eg.
		// ND_geompropvalue_*/ND_image_*. Images only in SVM mode, OSL mode keeps the
		// MaterialX OSL implementations.
		IECoreCycles::ShaderNetworkAlgo::convertMtlxShaders( toConvert.get(), /* convertTextures */ !scene->shader_manager->use_osl() );
		// Convert all MaterialX nodes to OSL nodes. `convertToOSLConventions()` above only adds component
		// connection adapters for `osl:` shaders, so let `convertToOSLNodes()` add them for `mtlx:` ones.
		// For the OSL backend, use the MaterialX OSL implementations of UsdPreviewSurface/UsdUVTexture/etc.
		// as these would be a better match to the specification, and then pass to convertUSDShaders for the rest.
		// GAFFERCYCLES_DISABLE_MATERIALX_USD_SHADERS environment variable disables this and uses the same
		// conversion that the SVM backend uses.
		const bool usdNodes = scene->shader_manager->use_osl() && !g_disableMaterialxUSDShaders;
		if( scene->shader_manager->use_osl() )
		{
			IECoreMaterialX::ShaderNetworkAlgo::convertToOSLNodes( toConvert.get(), "cycles", /* usdNodes */ usdNodes, /* addAdapters */ true );
			convertOSLTextures( toConvert.get() );
		}
		IECoreCycles::ShaderNetworkAlgo::convertUSDShaders( toConvert.get() );
		// The above only added component connection adaptors for OSL and MaterialX. Now add them for
		// native Cycles shaders. In OSL mode this is limited to `cycles:` shaders, because the converted
		// MaterialX shaders are `osl:` shaders whose struct inputs are connected per member (eg.
		// `texcoord.x` on a `vector2`), which must not be mistaken for color/vector components.
		IECoreScene::ShaderNetworkAlgo::addComponentConnectionAdapters(
			toConvert.get(), scene->shader_manager->use_osl() ? "cycles:" : ""
		);
		ShaderMap converted;
		ccl::ShaderNode *node = convertWalk( toConvert->getOutput(), toConvert.get(), namePrefix, scene, graph.get(), converted, tangentFrame );

		if( node )
		{
			// Connect to the main output node of the cycles shader graph, either
			// surface, displacement or volume.
			if( ccl::ShaderOutput *shaderOutput = output( node, toConvert->getOutput().name ) )
			{
				graph->connect( shaderOutput, input( (ccl::ShaderNode *)graph->output(), name ) );
			}
		}
	}

	return graph;
}

void convertAOV( const IECoreScene::ShaderNetwork *shaderNetwork, ccl::ShaderGraph *graph, ccl::Scene *scene, const std::string &namePrefix )
{
	ShaderMap converted;
	TangentFrame tangentFrame;
	convertWalk( shaderNetwork->getOutput(), shaderNetwork, namePrefix, scene, graph, converted, tangentFrame );
}

void setSingleSided( ccl::ShaderGraph *graph )
{
	// Cycles doesn't natively support setting single-sided on objects, however we can build
	// a shader which does it for us by checking for backfaces and using a transparentBSDF
	// to emulate the effect.
	ccl::ShaderNode *mixClosure = graph->create_node<ccl::MixClosureNode>();
	ccl::ShaderNode *transparentBSDF = graph->create_node<ccl::TransparentBsdfNode>();
	ccl::ShaderNode *geometry = graph->create_node<ccl::GeometryNode>();

	if( ccl::ShaderOutput *shaderOutput = ShaderNetworkAlgo::output( geometry, "backfacing" ) )
		if( ccl::ShaderInput *shaderInput = ShaderNetworkAlgo::input( mixClosure, "fac" ) )
			graph->connect( shaderOutput, shaderInput );

	if( ccl::ShaderOutput *shaderOutput = ShaderNetworkAlgo::output( transparentBSDF, "BSDF" ) )
		if( ccl::ShaderInput *shaderInput = ShaderNetworkAlgo::input( mixClosure, "closure2" ) )
			graph->connect( shaderOutput, shaderInput );

	ccl::OutputNode *output = graph->output();

	if( ccl::ShaderInput *shaderInput = ShaderNetworkAlgo::input( (ccl::ShaderNode*)output, "surface" ) )
	{
		ccl::ShaderOutput *shaderOutput = shaderInput->link;
		if( shaderOutput )
		{
			shaderInput->disconnect();
			if( ccl::ShaderInput *shaderInput2 = ShaderNetworkAlgo::input( mixClosure, "closure1" ) )
				graph->connect( shaderOutput, shaderInput2 );

			if( ccl::ShaderOutput *shaderOutput2 = ShaderNetworkAlgo::output( mixClosure, "closure" ) )
				graph->connect( shaderOutput2, shaderInput );
		}
	}
}

bool hasOSL( const ccl::Shader *cshader )
{
	for( ccl::ShaderNode *snode : cshader->graph->nodes )
	{
		if( snode->special_type == ccl::SHADER_SPECIAL_TYPE_OSL )
			return true;
	}
	return false;
}

void convertLight( const IECoreScene::ShaderNetwork *light, ccl::Light *cyclesLight )
{
	const IECoreScene::Shader *lightShader = light->outputShader();
	if( !lightShader )
	{
		msg( Msg::Warning, "IECoreCycles::ShaderNetworkAlgo::convertLight", "ShaderNetwork has no output shader" );
		return;
	}

	// Convert type

	if( lightShader->getName() == "spot_light" )
	{
		cyclesLight->set_light_type( ccl::LIGHT_SPOT );
	}
	else if( lightShader->getName() == "distant_light" )
	{
		cyclesLight->set_light_type( ccl::LIGHT_DISTANT );
	}
	else if( lightShader->getName() == "background_light" )
	{
		cyclesLight->set_light_type( ccl::LIGHT_BACKGROUND );
	}
	else if(
		lightShader->getName() == "quad_light" ||
		lightShader->getName() == "portal"
	)
	{
		cyclesLight->set_light_type( ccl::LIGHT_AREA );
		cyclesLight->set_size( 1.0f );
		cyclesLight->set_sizeu( 2.0f );
		cyclesLight->set_sizev( 2.0f );

		cyclesLight->set_ellipse( false );
	}
	else if( lightShader->getName() == "disk_light" )
	{
		cyclesLight->set_light_type( ccl::LIGHT_AREA );
		cyclesLight->set_size( 1.0f );
		cyclesLight->set_sizeu( 2.0f );
		cyclesLight->set_sizev( 2.0f );

		cyclesLight->set_ellipse( true );
	}
	else
	{
		cyclesLight->set_light_type( ccl::LIGHT_POINT );
	}

	// Convert parameters

	for( const auto &[name, value] : lightShader->parameters() )
	{
		if( contributesToLightStrength( name ) )
		{
			continue;
		}

		// Convert angle-based parameters, where we use degrees and Cycles uses radians.
		else if( name == "angle" )
		{
			cyclesLight->set_angle( IECore::degreesToRadians( parameterValue<float>( value.get(), name, 0.0f ) ) );
		}
		else if( name == "spot_angle" )
		{
			cyclesLight->set_spot_angle( IECore::degreesToRadians( parameterValue<float>( value.get(), name, 45.0f ) ) );
		}
		else if( name == "spread" )
		{
			cyclesLight->set_spread( IECore::degreesToRadians( parameterValue<float>( value.get(), name, 180.0f ) ) );
		}
		else if( name == "width" )
		{
			cyclesLight->set_sizeu( parameterValue<float>( value.get(), name, 2.0f ) );
			// No oval support yet, just apply width to height.
			if( lightShader->getName() == "disk_light" )
			{
				cyclesLight->set_sizev( parameterValue<float>( value.get(), name, 2.0f ) );
			}
		}
		else if( name == "height" )
		{
			cyclesLight->set_sizev( parameterValue<float>( value.get(), name, 2.0f ) );
		}
		// Convert generic parameters.
		else
		{
			SocketAlgo::setSocket( cyclesLight, name, value.get() );
		}
	}

	// Convert "virtual" parameters to strength. We can't do this for background
	// lights because Cycles will ignore it - we deal with that in
	// `convertLightShader()` instead.
	if( cyclesLight->get_light_type() != ccl::LIGHT_BACKGROUND )
	{
		const Imath::Color3f strength = constantLightStrength( light );
		cyclesLight->set_strength( ccl::make_float3( strength[0], strength[1], strength[2] ) );
	}
	else
	{
		cyclesLight->set_strength( ccl::one_float3() );
	}
}

IECoreScene::ShaderNetworkPtr convertLightShader( const IECoreScene::ShaderNetwork *light )
{
	// Take a copy and replace the output shader (the light itself) with a
	// Cycles emission or background shader as appropriate.

	ShaderNetworkPtr result = light->copy();

	result->removeShader( result->getOutput().shader );

	IECoreScene::ShaderPtr outputShader;
	if( light->outputShader()->getName() == "background_light" )
	{
		outputShader = new IECoreScene::Shader( "background_shader", "cycles:surface" );
	}
	else
	{
		outputShader = new IECoreScene::Shader( "emission", "cycles:surface" );
	}

	outputShader->parameters()["color"] = new Color3fData( Imath::Color3f( 1.0f ) );
	outputShader->parameters()["strength"] = new FloatData( 1.0f );
	InternedString outputHandle = result->addShader( "output", std::move( outputShader ) );
	result->setOutput( outputHandle );

	// Connect up intensity and color to the emission shader if necessary.

	if( auto intensityInput = light->input( { light->getOutput().shader, "intensity" } ) )
	{
		result->addConnection( { intensityInput, { outputHandle, "strength" } } );
	}

	const auto colorInput = light->input( { light->getOutput().shader, "color" } );
	if( colorInput )
	{
		result->addConnection( { colorInput, { outputHandle, "color" } } );
	}

	// Workaround for Cycles ignoring strength for background lights - insert a
	// shader to multiply it into the input `color`. Hopefully we can remove
	// this at some point.
	if( light->outputShader()->getName() == "background_light" )
	{
		const Imath::Color3f strength = constantLightStrength( light );
		if( strength != Imath::Color3f( 1 ) )
		{
			if( colorInput )
			{
				IECoreScene::ShaderPtr tintShader = new IECoreScene::Shader( "vector_math", "cycles:shader" );
				tintShader->parameters()["math_type"] = new StringData( "multiply" );
				tintShader->parameters()["vector2"] = new V3fData( strength );
				const IECore::InternedString tintHandle = result->addShader( "tint", std::move( tintShader ) );
				result->addConnection( { colorInput, { tintHandle, "vector1" } } );
				result->removeConnection( { colorInput, { outputHandle, "color" } } );
				result->addConnection( { { tintHandle, "vector" }, { outputHandle, "color" } } );
			}
			else
			{
				outputShader = result->getShader( outputHandle )->copy();
				outputShader->parameters()["color"] = new Color3fData( strength );
				result->setShader( outputHandle, std::move( outputShader ) );
			}
		}
	}

	return result;
}

} // namespace ShaderNetworkAlgo

} // namespace IECoreCycles


//////////////////////////////////////////////////////////////////////////
// USD conversion code
//////////////////////////////////////////////////////////////////////////

namespace
{

// Traits class to handle the GeometricTypedData fiasco.
template<typename T>
struct DataTraits
{

	using DataType = IECore::TypedData<T>;

};

template<typename T>
struct DataTraits<Vec2<T> >
{

	using DataType = IECore::GeometricTypedData<Vec2<T>>;

};

template<typename T>
struct DataTraits<Vec3<T> >
{

	using DataType = IECore::GeometricTypedData<Vec3<T>>;

};

Color3f blackbody( float kelvins )
{
	// Table borrowed from `UsdLuxBlackbodyTemperatureAsRgb()`, which in
	// turn is borrowed from Colour Rendering of Spectra by John Walker.
	static SplinefColor3f g_spline(
		CubicBasisf::catmullRom(),
		{
			{  1000.0f, Color3f( 1.000000f, 0.027490f, 0.000000f ) },
			{  1000.0f, Color3f( 1.000000f, 0.027490f, 0.000000f ) },
			{  1500.0f, Color3f( 1.000000f, 0.149664f, 0.000000f ) },
			{  2000.0f, Color3f( 1.000000f, 0.256644f, 0.008095f ) },
			{  2500.0f, Color3f( 1.000000f, 0.372033f, 0.067450f ) },
			{  3000.0f, Color3f( 1.000000f, 0.476725f, 0.153601f ) },
			{  3500.0f, Color3f( 1.000000f, 0.570376f, 0.259196f ) },
			{  4000.0f, Color3f( 1.000000f, 0.653480f, 0.377155f ) },
			{  4500.0f, Color3f( 1.000000f, 0.726878f, 0.501606f ) },
			{  5000.0f, Color3f( 1.000000f, 0.791543f, 0.628050f ) },
			{  5500.0f, Color3f( 1.000000f, 0.848462f, 0.753228f ) },
			{  6000.0f, Color3f( 1.000000f, 0.898581f, 0.874905f ) },
			{  6500.0f, Color3f( 1.000000f, 0.942771f, 0.991642f ) },
			{  7000.0f, Color3f( 0.906947f, 0.890456f, 1.000000f ) },
			{  7500.0f, Color3f( 0.828247f, 0.841838f, 1.000000f ) },
			{  8000.0f, Color3f( 0.765791f, 0.801896f, 1.000000f ) },
			{  8500.0f, Color3f( 0.715255f, 0.768579f, 1.000000f ) },
			{  9000.0f, Color3f( 0.673683f, 0.740423f, 1.000000f ) },
			{  9500.0f, Color3f( 0.638992f, 0.716359f, 1.000000f ) },
			{ 10000.0f, Color3f( 0.609681f, 0.695588f, 1.000000f ) },
			{ 10000.0f, Color3f( 0.609681f, 0.695588f, 1.000000f ) },
		}
	);

	Color3f c = g_spline( kelvins );
	c /= c.dot( V3f( 0.2126f, 0.7152f, 0.0722f ) ); // Normalise luminance
	return Color3f( max( c[0], 0.0f ), max( c[1], 0.0f ), max( c[2], 0.0f ) );
}

template<typename T>
T parameterValue( const Shader *shader, InternedString parameterName, const T &defaultValue )
{
	if( auto d = shader->parametersData()->member<TypedData<T>>( parameterName ) )
	{
		return d->readable();
	}

	if constexpr( is_same_v<remove_cv_t<T>, Color3f> )
	{
		// Correction for USD files which author `float3` instead of `color3f`.
		// See `ShaderNetworkAlgoTest.testConvertUSDFloat3ToColor3f()`.
		if( auto d = shader->parametersData()->member<V3fData>( parameterName ) )
		{
			return d->readable();
		}
	}
	else if constexpr( is_same_v<remove_cv_t<T>, string> )
	{
		// Support for USD `token`, which will be loaded as `InternedString`, but which
		// we want to translate to `string`.
		if( auto d = shader->parametersData()->member<InternedStringData>( parameterName ) )
		{
			return d->readable().string();
		}
	}
	else if constexpr( is_same_v<remove_cv_t<T>, V3f> )
	{
		// Convert V2f to V3f, UVs from MaterialX are often V2f but Cycles expects V3f.
		if( auto d = shader->parametersData()->member<V2fData>( parameterName ) )
		{
			return V3f( d->readable()[0], d->readable()[1], 0.0f );
		}
	}
	else if constexpr( is_same_v<remove_cv_t<T>, float > )
	{
		// Conversion of V2f to the first value eg. `ND_normalmap_vector2`
		if( auto d = shader->parametersData()->member<V2fData>( parameterName ) )
		{
			const V2f &v = d->readable();
			return v[0];
		}
	}

	return defaultValue;
}

template<typename T>
void transferUSDParameter( ShaderNetwork *network, InternedString shaderHandle, const Shader *usdShader, InternedString usdName, Shader *shader, InternedString name, const T &defaultValue )
{
	shader->parameters()[name] = new typename DataTraits<T>::DataType( parameterValue( usdShader, usdName, defaultValue ) );

	if( ShaderNetwork::Parameter input = network->input( { shaderHandle, usdName } ) )
	{
		if( name != usdName )
		{
			network->addConnection( { input, { shaderHandle, name } } );
			network->removeConnection( { input, { shaderHandle, usdName } } );
		}
	}
}

const InternedString g_absorptionCoeffsParameter( "absorption_coeffs" );
const InternedString g_absorptionParameter( "absorption" );
const InternedString g_anisotropyParameter( "anisotropy" );
const InternedString g_transmissionParameter( "transmission" );
const InternedString g_transmissionDepthParameter( "transmission_depth" );
const InternedString g_thicknessParameter( "thickness" );
const InternedString g_aParameter( "a" );
const InternedString g_alphaParameter( "alpha" );
const InternedString g_angleParameter( "angle" );
const InternedString g_attributeParameter( "attribute" );
const InternedString g_baseColorParameter( "base_color" );
const InternedString g_bgParameter( "bg" );
const InternedString g_bParameter( "b" );
const InternedString g_biasParameter( "bias" );
const InternedString g_BSDFParameter( "BSDF" );
const InternedString g_castShadowParameter( "cast_shadow" );
const InternedString g_clearcoatParameter( "clearcoat" );
const InternedString g_clearcoatRoughnessParameter( "clearcoatRoughness" );
const InternedString g_closure1Parameter( "closure1" );
const InternedString g_closure2Parameter( "closure2" );
const InternedString g_coatRoughnessParameter( "coat_roughness" );
const InternedString g_coatWeightParameter( "coat_weight" );
const InternedString g_colorParameter( "color" );
const InternedString g_colorRParameter( "color.r" );
const InternedString g_colorGParameter( "color.g" );
const InternedString g_colorBParameter( "color.b" );
const InternedString g_colorspaceParameter( "colorspace" );
const InternedString g_colorTemperatureParameter( "colorTemperature" );
const InternedString g_diffuseParameter( "diffuse" );
const InternedString g_diffuseColorParameter( "diffuseColor" );
const InternedString g_displacementParameter( "displacement" );
const InternedString g_edfParameter( "edf" );
const InternedString g_emissionCoeffsParameter( "emission_coeffs" );
const InternedString g_emissionColorParameter( "emission_color" );
const InternedString g_emissionStrengthParameter( "emission_strength" );
const InternedString g_emissiveColorParameter( "emissiveColor" );
const InternedString g_enableColorTemperatureParameter( "enableColorTemperature" );
const InternedString g_exposureParameter( "exposure" );
const InternedString g_extensionParameter( "extension" );
const InternedString g_facParameter( "fac" );
const InternedString g_fallbackParameter( "fallback" );
const InternedString g_fallbackAParameter( "fallback.a" );
const InternedString g_fgParameter( "fg" );
const InternedString g_fileParameter( "file" );
const InternedString g_fileColorspaceParameter( "file_colorspace" );
const InternedString g_filenameParameter( "filename" );
const InternedString g_gParameter( "g" );
const InternedString g_heightParameter( "height" );
const InternedString g_in1Parameter( "in1" );
const InternedString g_in2Parameter( "in2" );
const InternedString g_inParameter( "in" );
const InternedString g_mixParameter( "mix" );
const InternedString g_outParameter( "out" );
const InternedString g_intensityParameter( "intensity" );
const InternedString g_midlevelParameter( "midlevel" );
const InternedString g_iorParameter( "ior" );
const InternedString g_lengthParameter( "length" );
const InternedString g_locationParameter( "location" );
const InternedString g_mappingTypeParameter( "mapping_type" );
const InternedString g_mathTypeParameter( "math_type" );
const InternedString g_metallicParameter( "metallic" );
const InternedString g_missingParameter( "missing" );
const InternedString g_missingAlphaParameter( "missing_alpha" );
const InternedString g_normalParameter( "normal" );
const InternedString g_normalizeParameter( "normalize" );
const InternedString g_occlusionParameter( "occlusion" );
const InternedString g_opacityParameter( "opacity" );
const InternedString g_opacityModeParameter( "opacityMode" );
const InternedString g_opacityThresholdParameter( "opacityThreshold" );
const InternedString g_parametricParameter( "parametric" );
const InternedString g_phaseParameter( "phase" );
const InternedString g_positionParameter( "position");
const InternedString g_projectionParameter( "projection");
const InternedString g_rParameter( "r" );
const InternedString g_radiusParameter( "radius" );
const InternedString g_resultParameter( "result" );
const InternedString g_rgbParameter( "rgb" );
const InternedString g_rotationParameter( "rotation" );
const InternedString g_scaleParameter( "scale" );
const InternedString g_scatterCoeffsParameter( "scatter_coeffs" );
const InternedString g_scatteringParameter( "scattering" );
const InternedString g_spaceParameter( "space" );
const InternedString g_strengthParameter( "strength" );
const InternedString g_roughnessParameter( "roughness" );
const InternedString g_shadowEnableParameter( "shadow:enable" );
const InternedString g_shapingConeAngleParameter( "shaping:cone:angle" );
const InternedString g_shapingConeSoftnessParameter( "shaping:cone:softness" );
const InternedString g_sizeParameter( "size" );
const InternedString g_sourceColorSpaceParameter( "sourceColorSpace" );
const InternedString g_specularParameter( "specular" );
const InternedString g_specularColorParameter( "specularColor" );
const InternedString g_specularTintParameter( "specular_tint" );
const InternedString g_specularIORLevelParameter( "specular_ior_level" );
const InternedString g_spotAngleParameter( "spot_angle" );
const InternedString g_spotSmoothParameter( "spot_smooth" );
const InternedString g_stParameter( "st" );
const InternedString g_surfaceParameter( "surface" );
const InternedString g_textureFileParameter( "texture:file" );
const InternedString g_textureFormatParameter( "texture:format" );
const InternedString g_texMappingScaleParameter( "tex_mapping__scale" );
const InternedString g_texMappingXMappingParameter( "tex_mapping__x_mapping" );
const InternedString g_texMappingYMappingParameter( "tex_mapping__y_mapping" );
const InternedString g_texMappingZMappingParameter( "tex_mapping__z_mapping" );
const InternedString g_translationParameter( "translation" );
const InternedString g_transmissionWeightParameter( "transmission_weight" );
const InternedString g_treatAsPointParameter( "treatAsPoint" );
const InternedString g_useClampParameter( "use_clamp" );
const InternedString g_useMISParameter( "use_mis" );
const InternedString g_useSpecularWorkflowParameter( "useSpecularWorkflow" );
const InternedString g_UVParameter( "UV" );
const InternedString g_valueParameter( "value" );
const InternedString g_value1Parameter( "value1" );
const InternedString g_value2Parameter( "value2" );
const InternedString g_value3Parameter( "value3" );
const InternedString g_varnameParameter( "varname" );
const InternedString g_vdfParameter( "vdf" );
const InternedString g_vectorParameter( "vector" );
const InternedString g_xParameter( "x" );
const InternedString g_yParameter( "y" );
const InternedString g_zParameter( "z" );
const InternedString g_vectorXParameter( "vector.x" );
const InternedString g_vectorYParameter( "vector.y" );
const InternedString g_vectorZParameter( "vector.z" );
const InternedString g_vector1Parameter( "vector1" );
const InternedString g_vector2Parameter( "vector2" );
const InternedString g_vector3Parameter( "vector3" );
const InternedString g_widthParameter( "width" );
const InternedString g_wrapSParameter( "wrapS" );
const InternedString g_wrapTParameter( "wrapT" );
const InternedString g_USDRayVisibilityBlindDataKey( "__USDRayVisibility" );
// UsdLux gives sphere radii in the light's own space, so the light's transform
// scales them, but Cycles takes a point or spot light's `size` in world space and
// ignores the scale in the object's transform. We record the light-space size
// here, and `CyclesLight` scales it by the transform (see Renderer.cpp).
const InternedString g_USDLightSpaceSizeBlindDataKey( "__USDLightSpaceSize" );

const InternedString g_closureOutput( "closure" );
const InternedString g_emissionOutput( "emission" );
const InternedString g_isCameraRayOutput( "is_camera_ray" );
const InternedString g_isReflectionRayOutput( "is_reflection_ray" );
const InternedString g_isTransmissionRayOutput( "is_transmission_ray" );
const InternedString g_vectorOutput( "vector" );
const InternedString g_interpolationParameter( "interpolation" );
const InternedString g_filterTypeParameter( "filtertype" );
const InternedString g_uAddressModeParameter( "uaddressmode" );
const InternedString g_vAddressModeParameter( "vaddressmode" );
const InternedString g_texcoordParameter( "texcoord" );
const InternedString g_defaultParameter( "default" );
const InternedString g_defaultAParameter( "default.a" );
const InternedString g_geompropParameter( "geomprop" );
const InternedString g_indexParameter( "index" );
const InternedString g_tangentParameter( "tangent" );
const InternedString g_bitangentParameter( "bitangent" );

const string g_cyclesNamespace( "cycles:" );

const InternedString g_lightAttributeName( "light" );

// Followed by the `:full` variants of USD material bindings with the `full` purpose, as
// searched by `Attributes.cpp` for the shaders themselves.
const std::vector<InternedString> g_surfaceShaderAttributeNames = {
	"cycles:surface",
	"mtlx:surface",
	"osl:surface",
	"osl:shader",
	"surface",
	"cycles:surface:full",
	"mtlx:surface:full",
	"osl:surface:full",
	"osl:shader:full",
	"surface:full"
};

/// \todo This is copied from `IECoreCyclesPreview/Renderer`. Should
/// it be shared in some way?
IECoreScene::ConstShaderNetworkPtr g_facingRatio = []() {

	ShaderNetworkPtr result = new ShaderNetwork;

	const InternedString geometryHandle = result->addShader(
		"geometry", new Shader( "geometry" )
	);
	const InternedString vectorMathHandle = result->addShader(
		"vectorMath", new Shader(
			"vector_math", "shader",
			{
				{ "math_type", new StringData( "dot_product" ) }
			}
		)
	);

	result->addConnection( { { geometryHandle, "normal" }, { vectorMathHandle, "vector1" } } );
	result->addConnection( { { geometryHandle, "incoming" }, { vectorMathHandle, "vector2" } } );
	result->setOutput( { vectorMathHandle, "value" } );

	return result;

} ();

Color3f colorTemperatureTint( const Shader *shader )
{
	return parameterValue( shader, g_enableColorTemperatureParameter, false ) ?
		blackbody( parameterValue( shader, g_colorTemperatureParameter, 6500.0f ) ) :
		Color3f( 1.f )
	;
}

void transferCommonUSDLightParameters( const Shader *usdShader, Shader *shader )
{
	const Color3f color = parameterValue( usdShader, g_colorParameter, Color3f( 1 ) ) * colorTemperatureTint( usdShader );
	shader->parameters()[g_colorParameter] = new Color3fData( color );

	int visibility = (int)ccl::PATH_RAY_ALL_VISIBILITY;
	if( parameterValue( usdShader, g_diffuseParameter, 1.0f ) == 0.0f )
	{
		visibility &= ~(int)ccl::PATH_RAY_DIFFUSE;
	}
	if( parameterValue( usdShader, g_specularParameter, 1.0f ) == 0.0f )
	{
		visibility &= ~(int)ccl::PATH_RAY_GLOSSY;
	}
	shader->blindData()->writable()[g_USDRayVisibilityBlindDataKey] = new IntData( visibility );

	for( const auto &[name, value] : usdShader->parameters() )
	{
		if( boost::starts_with( name.string(), g_cyclesNamespace ) )
		{
			shader->parameters()[name.string().substr(g_cyclesNamespace.size())] = value;
		}
	}
}

void transferUSDLightParameters( ShaderNetwork *network, InternedString shaderHandle, const Shader *usdShader, Shader *shader )
{
	transferCommonUSDLightParameters( usdShader, shader );

	transferUSDParameter( network, shaderHandle, usdShader, g_exposureParameter, shader, g_exposureParameter, 0.0f );
	transferUSDParameter( network, shaderHandle, usdShader, g_intensityParameter, shader, g_intensityParameter, usdShader->getName() == "DistantLight" ? 50000.0f : 1.0f );
	transferUSDParameter( network, shaderHandle, usdShader, g_normalizeParameter, shader, g_normalizeParameter, false );
	transferUSDParameter( network, shaderHandle, usdShader, g_shadowEnableParameter, shader, g_castShadowParameter, true );

	shader->parameters().try_emplace( g_useMISParameter, new BoolData( true ) );
}

void transferUSDShapingParameters( ShaderNetwork *network, InternedString shaderHandle, const Shader *usdShader, Shader *shader )
{
	if( auto d = usdShader->parametersData()->member<FloatData>( g_shapingConeAngleParameter ) )
	{
		shader->setName( "spot_light" );
		shader->parameters()[g_spotAngleParameter] = new FloatData( d->readable() * 2.0f );
		/// \todo This logic is copied from `IECoreArnold::ShaderNetworkAlgo` for reasons
		/// documented there, but I suspect things have moved on a bit and we can probably
		/// take this at face value now.
		if( parameterValue( usdShader, g_shapingConeSoftnessParameter, 0.0f ) > 1.0 )
		{
			IECore::msg( IECore::Msg::Warning, "transferUSDShapingParameters", "Ignoring `shaping:cone:softness` as it is greater than 1" );
		}
		else
		{
			transferUSDParameter( network, shaderHandle, usdShader, g_shapingConeSoftnessParameter, shader, g_spotSmoothParameter, 0.0f );
		}
	}
}

// Should be called after `transferUSDLightParameters()`, as it needs to examine
// the transferred `color` parameter.
void transferUSDTextureFile( ShaderNetwork *network, InternedString shaderHandle, const Shader *usdShader, const Shader *shader )
{
	const string textureFile = parameterValue( usdShader, g_textureFileParameter, string() );
	if( textureFile.empty() )
	{
		return;
	}

	ShaderPtr imageShader;
	if( usdShader->getName() == "DomeLight" )
	{
		imageShader = new Shader( "environment_texture", "cycles:shader" );
		string format = parameterValue( usdShader, g_textureFormatParameter, string( "equirectangular" ) );
		if( format == "mirroredBall" )
		{
			format = "mirror_ball";
		}
		else if( format == "latlong" )
		{
			format = "equirectangular";
		}
		else
		{
			IECore::msg( IECore::Msg::Warning, "convertUSDShaders", fmt::format( "Unsupported value \"{}\" for DomeLight.format", format ) );
			format = "equirectangular";
		}
		imageShader->parameters()[g_projectionParameter] = new StringData( format );
		if( format == "mirror_ball" )
		{
			// USD's mirrored ball is photographed from +Z with +Y up, and Cycles' from -Y
			// with +Z up : Cycles must see ( x, -z, y ). The `mapping` shader added below
			// has already turned the direction into ( -z, y, x ).
			imageShader->parameters()[g_texMappingXMappingParameter] = new StringData( "z" );
			imageShader->parameters()[g_texMappingYMappingParameter] = new StringData( "x" );
			imageShader->parameters()[g_texMappingZMappingParameter] = new StringData( "y" );
		}
		else
		{
			imageShader->parameters()[g_texMappingScaleParameter] = new V3fData( V3f( -1.0f, 1.0f, 1.0f ) );
			imageShader->parameters()[g_texMappingYMappingParameter] = new StringData( "z" );
			imageShader->parameters()[g_texMappingZMappingParameter] = new StringData( "y" );
		}
	}
	else
	{
		// RectLight
		imageShader = new Shader( "image_texture", "cycles:shader" );
		imageShader->parameters()[g_texMappingScaleParameter] = new V3fData( V3f( -1.0f, 1.0f, 1.0f ) );
	}

	imageShader->parameters()[g_filenameParameter] = new StringData( textureFile );
	const InternedString imageHandle = network->addShader( "ColorImage", std::move( imageShader ) );

	const Color3f color = parameterValue( shader, g_colorParameter, Color3f( 1 ) );
	if( color != Color3f( 1 ) )
	{
		// Multiply image with color
		ShaderPtr multiplyShader = new Shader( "vector_math" );
		multiplyShader->parameters()[g_mathTypeParameter] = new StringData( "multiply" );
		multiplyShader->parameters()[g_vector2Parameter] = new Color3fData( color );
		const InternedString multiplyHandle = network->addShader( shaderHandle.string() + "Multiply", std::move( multiplyShader ) );
		network->addConnection( ShaderNetwork::Connection( { multiplyHandle, g_vectorParameter }, { shaderHandle, g_colorParameter } ) );
		network->addConnection( ShaderNetwork::Connection( { imageHandle, g_colorParameter }, { multiplyHandle, g_vector1Parameter } ) );
	}
	else
	{
		// Connect image directly
		network->addConnection( ShaderNetwork::Connection( { imageHandle, g_colorParameter }, { shaderHandle, g_colorParameter } ) );
	}

	if( shader->getName() == "quad_light" )
	{
		// For the correct coordinate mapping for quad lights, a geometry
		// shader with the parametric output is needed.
		ShaderPtr geometryShader = new Shader( "geometry" );
		const InternedString geometryHandle = network->addShader( shaderHandle.string() + "Geometry", std::move( geometryShader ) );
		network->addConnection( ShaderNetwork::Connection( { geometryHandle, g_parametricParameter }, { imageHandle, g_vectorParameter } ) );
	}
	else if( shader->getName() == "background_light" )
	{
		// We need a 90 degree rotation about Y on the map, which we could
		// easily add as a `tex_mapping.rotation` parameter value on
		// `imageShader`. Except that it would get clobbered by
		// `ShaderCache::updateShaders()` in `Renderer.cpp` - see additional
		// comments there. So instead we insert a `mapping` shader to do that
		// separately.
		ShaderPtr mappingShader = new Shader( "mapping" );
		mappingShader->parameters()[g_rotationParameter] = new V3fData( V3f( 0, -M_PI / 2.0, 0 ) );
		const InternedString mappingHandle = network->addShader( shaderHandle.string() + "Mapping", std::move( mappingShader ) );
		network->addConnection( ShaderNetwork::Connection( { mappingHandle, g_vectorParameter }, { imageHandle, g_vectorParameter } ) );
		ShaderPtr geometryShader = new Shader( "geometry" );
		const InternedString geometryHandle = network->addShader( shaderHandle.string() + "Geometry", std::move( geometryShader ) );
		network->addConnection( ShaderNetwork::Connection( { geometryHandle, g_positionParameter }, { mappingHandle, g_vectorParameter } ) );
	}
}

// Map of USD shader output parameter names to their equivalent Cycles parameter name.
const std::unordered_map<InternedString, InternedString> g_outputParameterMap = {
	{ g_surfaceParameter, g_BSDFParameter },
	{ g_rgbParameter, g_colorParameter },
	{ g_rParameter, g_colorRParameter },
	{ g_gParameter, g_colorGParameter},
	{ g_bParameter, g_colorBParameter },
	{ g_aParameter, g_alphaParameter },
};

// Map of USD shaders with `result` parameters to the output of their equivalent Cycles shader.
const std::unordered_map<std::string, InternedString> g_resultParameterMap = {
	{ "UsdPrimvarReader_int", g_facParameter },
	{ "UsdPrimvarReader_float", g_facParameter },
	{ "UsdPrimvarReader_float2", g_UVParameter },
	{ "UsdPrimvarReader_float3", g_colorParameter },
	{ "UsdPrimvarReader_float4", g_colorParameter },
	{ "UsdPrimvarReader_normal", g_vectorParameter },
	{ "UsdPrimvarReader_point", g_vectorParameter },
	{ "UsdPrimvarReader_vector", g_vectorParameter },
	{ "UsdTransform2d", g_vectorParameter },
	{ "ND_geompropvalue_boolean", g_facParameter },
	{ "ND_geompropvalue_float", g_facParameter },
	{ "ND_geompropvalue_integer", g_facParameter },
	{ "ND_geompropvalue_color3", g_colorParameter },
	{ "ND_geompropvalue_color4", g_colorParameter },
	{ "ND_geompropvalue_vector2", g_UVParameter },
	{ "ND_geompropvalue_vector3", g_colorParameter },
	{ "ND_geompropvalue_vector4", g_colorParameter },
	{ "ND_geomcolor_float", g_facParameter },
	{ "ND_geomcolor_color3", g_colorParameter },
	{ "ND_geomcolor_color4", g_colorParameter },
	{ "ND_normalmap", g_normalParameter },
	{ "ND_normalmap_float", g_normalParameter },
	{ "ND_normalmap_vector2", g_normalParameter },
};

// MaterialX closure nodes, and the output of the Cycles shader that replaces each
// (see `convertMtlxShaders()`).
const std::unordered_map<std::string, InternedString> g_mtlxClosureOutputMap = {
	{ "ND_chiang_hair_bsdf", "BSDF" },
	{ "ND_volume", "closure" },
	{ "ND_anisotropic_vdf", "volume" },
	{ "ND_absorption_vdf", "volume" },
	{ "ND_mix_vdf", "closure" },
	{ "ND_add_vdf", "closure" },
};

const InternedString remapOutputParameterName( const InternedString name, const InternedString shaderName )
{
	if( auto it = g_mtlxClosureOutputMap.find( shaderName ); it != g_mtlxClosureOutputMap.end() )
	{
		return it->second;
	}
	else if( name == g_resultParameter )
	{
		// `result` parameters are remapped based on the shader name
		const auto it = g_resultParameterMap.find( shaderName );
		if( it != g_resultParameterMap.end() )
		{
			return it->second;
		}
	}
	else if( boost::starts_with( shaderName.string(), "ND_image" ) )
	{
		return g_colorParameter;
	}
	else if( boost::starts_with( shaderName.string(), "ND_displacement" ) )
	{
		return g_displacementParameter;
	}
	else
	{
		// other parameters can be remapped from their name directly
		const auto it = g_outputParameterMap.find( name );
		if( it != g_outputParameterMap.end() )
		{
			return it->second;
		}
	}

	return name;
}

// Moves a connection from one input of a shader to another, for inputs without values
// (closures).
void transferConnection( ShaderNetwork *network, InternedString shaderHandle, InternedString from, InternedString to )
{
	if( ShaderNetwork::Parameter input = network->input( { shaderHandle, from } ) )
	{
		network->removeConnection( { input, { shaderHandle, from } } );
		network->addConnection( { input, { shaderHandle, to } } );
	}
}

void removeInput( ShaderNetwork *network, const ShaderNetwork::Parameter &parameter )
{
	if( auto i = network->input( parameter ) )
	{
		network->removeConnection( { i, parameter } );
	}
}

// MaterialX `chiang_hair_bsdf`
// ============================
//
// The node takes, for each of its R, TT and TRT lobes, a `vector2` of the longitudinal
// variance and the azimuthal scale, which `chiang_hair_roughness` computes from the
// artist-facing roughnesses (Chiang et al. 2016, equations 7 and 8). Cycles'
// `principled_hair_bsdf` takes the artist-facing roughnesses and applies the same
// mapping itself, so the conversion inverts it.

const InternedString g_hairRoughnessParameters[3] = { "roughness_R", "roughness_TT", "roughness_TRT" };
const V2f g_hairRoughnessDefaults[3] = { V2f( 0.1f ), V2f( 0.05f ), V2f( 0.2f ) };
const InternedString g_hairTintParameters[3] = { "tint_R", "tint_TT", "tint_TRT" };
const InternedString g_absorptionCoefficientParameter( "absorption_coefficient" );
const InternedString g_azimuthalParameter( "azimuthal" );
const InternedString g_curveDirectionParameter( "curve_direction" );
const InternedString g_cuticleAngleParameter( "cuticle_angle" );
const InternedString g_longitudinalParameter( "longitudinal" );
const InternedString g_modelParameter( "model" );
const InternedString g_offsetParameter( "offset" );
const InternedString g_parametrizationParameter( "parametrization" );
const InternedString g_radialRoughnessParameter( "radial_roughness" );
const InternedString g_scaleTTParameter( "scale_TT" );
const InternedString g_scaleTRTParameter( "scale_TRT" );

float hairLongitudinalVariance( float roughness )
{
	roughness = std::clamp( roughness, 0.001f, 1.0f );
	const float x = 0.726f * roughness + 0.812f * roughness * roughness + 3.7f * std::pow( roughness, 20.0f );
	return x * x;
}

float hairAzimuthalScale( float roughness )
{
	roughness = std::clamp( roughness, 0.001f, 1.0f );
	return 0.265f * roughness + 1.194f * roughness * roughness + 5.372f * std::pow( roughness, 22.0f );
}

// Inverts one of the two functions above, which increase monotonically over [0.001, 1].
template<typename F>
float hairRoughnessFrom( F mapping, float value )
{
	float low = 0.001f;
	float high = 1.0f;
	if( value <= mapping( low ) )
	{
		return low;
	}
	if( value >= mapping( high ) )
	{
		return high;
	}
	for( int i = 0; i < 40; ++i )
	{
		const float middle = 0.5f * ( low + high );
		( mapping( middle ) < value ? low : high ) = middle;
	}
	return 0.5f * ( low + high );
}

// Returns the ( variance, scale ) roughness of each lobe of the `chiang_hair_bsdf` at
// `handle`, and removes their input connections. A connection is supported from a
// `chiang_hair_roughness` with constant inputs, which is evaluated here. Other
// connections are ignored with a warning.
std::array<V2f, 3> hairRoughness( ShaderNetwork *network, InternedString handle )
{
	const Shader *shader = network->getShader( handle );
	std::array<V2f, 3> result;
	for( int i = 0; i < 3; ++i )
	{
		const InternedString name = g_hairRoughnessParameters[i];
		result[i] = parameterValue( shader, name, g_hairRoughnessDefaults[i] );
		const ShaderNetwork::Parameter source = network->input( { handle, name } );
		if( !source )
		{
			continue;
		}
		network->removeConnection( { source, { handle, name } } );

		const Shader *sourceShader = network->getShader( source.shader );
		const ShaderNetwork::ConnectionRange sourceInputs = network->inputConnections( source.shader );
		if( sourceShader->getName() != "ND_chiang_hair_roughness" || sourceInputs.begin() != sourceInputs.end() )
		{
			msg(
				Msg::Warning, "IECoreCycles::ShaderNetworkAlgo",
				fmt::format(
					"Input to \"{}.{}\" is not supported in Cycles, which only supports a `chiang_hair_roughness` node with constant inputs there. Using the value instead.",
					handle.string(), name.string()
				)
			);
			continue;
		}

		float scale = 1.0f;
		if( source.name == g_hairRoughnessParameters[1] )
		{
			scale = parameterValue( sourceShader, g_scaleTTParameter, 0.5f );
		}
		else if( source.name == g_hairRoughnessParameters[2] )
		{
			scale = parameterValue( sourceShader, g_scaleTRTParameter, 2.0f );
		}
		result[i] = V2f(
			hairLongitudinalVariance( parameterValue( sourceShader, g_longitudinalParameter, 0.1f ) ) * scale * scale,
			hairAzimuthalScale( parameterValue( sourceShader, g_azimuthalParameter, 0.2f ) )
		);
	}
	return result;
}

// Converts a MaterialX `chiang_hair_bsdf` to Cycles' `principled_hair_bsdf`, which
// implements the same model. Cycles' OSL doesn't provide the `chiang_hair_bsdf`
// closure that MaterialX's OSL implementation uses.
ShaderPtr convertMtlxHair( ShaderNetwork *network, InternedString handle, const Shader *shader )
{
	auto warning = [&] ( const std::string &what ) {
		msg(
			Msg::Warning, "IECoreCycles::ShaderNetworkAlgo",
			fmt::format( "{} of MaterialX node \"{}\" is not supported in Cycles", what, handle.string() )
		);
	};

	ShaderPtr result = new Shader( "principled_hair_bsdf", "cycles:shader" );
	result->parameters()[g_modelParameter] = new StringData( "Chiang" );
	result->parameters()[g_parametrizationParameter] = new StringData( "Absorption coefficient" );
	transferUSDParameter( network, handle, shader, g_absorptionCoefficientParameter, result.get(), g_absorptionCoefficientParameter, V3f( 0.0f ) );
	transferUSDParameter( network, handle, shader, g_iorParameter, result.get(), g_iorParameter, 1.55f );

	// MaterialX maps `cuticle_angle` from [0, 1] to a tilt of [-pi/2, pi/2] radians, applied
	// as Cycles applies `offset` (both follow Chiang et al.).
	result->parameters()[g_offsetParameter] = new FloatData(
		parameterValue( shader, g_cuticleAngleParameter, 0.5f ) * float( M_PI ) - float( M_PI_2 )
	);
	if( network->input( { handle, g_cuticleAngleParameter } ) )
	{
		warning( "An input to `cuticle_angle`" );
		removeInput( network, { handle, g_cuticleAngleParameter } );
	}

	// Cycles derives the TT and TRT roughness from the R roughness, as
	// `chiang_hair_roughness` does with its default scales.
	const std::array<V2f, 3> roughness = hairRoughness( network, handle );
	result->parameters()[g_roughnessParameter] = new FloatData( hairRoughnessFrom( hairLongitudinalVariance, roughness[0].x ) );
	result->parameters()[g_radialRoughnessParameter] = new FloatData( hairRoughnessFrom( hairAzimuthalScale, roughness[0].y ) );
	if(
		!equalWithRelError( roughness[1].x, 0.25f * roughness[0].x, 1e-3f ) ||
		!equalWithRelError( roughness[2].x, 4.0f * roughness[0].x, 1e-3f ) ||
		!equalWithRelError( roughness[1].y, roughness[0].y, 1e-3f ) ||
		!equalWithRelError( roughness[2].y, roughness[0].y, 1e-3f )
	)
	{
		warning( "Separate TT and TRT roughness (other than `chiang_hair_roughness` with its default scales)" );
	}

	bool tinted = false;
	for( const auto &tint : g_hairTintParameters )
	{
		if( network->input( { handle, tint } ) || parameterValue( shader, tint, Color3f( 1.0f ) ) != Color3f( 1.0f ) )
		{
			tinted = true;
		}
		removeInput( network, { handle, tint } );
	}
	if( tinted )
	{
		warning( "Tinting" );
	}

	// Cycles shades hair in the frame of the curve.
	for( const auto &name : { g_normalParameter, g_curveDirectionParameter } )
	{
		if( network->input( { handle, name } ) )
		{
			warning( fmt::format( "An input to `{}`", name.string() ) );
			removeInput( network, { handle, name } );
		}
	}

	return result;
}

void replaceUSDShader( ShaderNetwork *network, InternedString handle, ShaderPtr &&newShader )
{
	const InternedString shaderName = network->getShader( handle )->getName();

	// Replace original shader with the new.
	network->setShader( handle, std::move( newShader ) );

	// Need a separate node
	InternedString separareHandle;
	bool hasSeparateNode = false;
	if( shaderName == "image_texture" )
	{
		ShaderNetwork::ConnectionRange range = network->outputConnections( handle );
		vector<ShaderNetwork::Connection> outputConnections( range.begin(), range.end() );
		for( auto &c : outputConnections )
		{
			if(
				c.source.name == g_rParameter ||
				c.source.name == g_gParameter ||
				c.source.name == g_bParameter
			)
			{
				hasSeparateNode = true;
				break;
			}
		}
		if( hasSeparateNode )
		{
			ShaderPtr separate = new Shader( "separate_color", "cycles:shader" );
			separareHandle = network->addShader( handle.string() + "Separate", std::move( separate ) );
			network->addConnection( ShaderNetwork::Connection( { handle, g_rgbParameter }, { separareHandle, g_colorParameter } ) );
		}
	}

	// When replacing the output shader, remap the network output parameter name.
	ShaderNetwork::Parameter outParameter = network->getOutput();
	if( outParameter.shader == handle )
	{
		outParameter.name = remapOutputParameterName( outParameter.name, shaderName );
		network->setOutput( outParameter );
	}

	// Iterating over a copy because we will modify the range during iteration.
	ShaderNetwork::ConnectionRange range = network->outputConnections( handle );
	vector<ShaderNetwork::Connection> outputConnections( range.begin(), range.end() );
	for( auto &c : outputConnections )
	{
		network->removeConnection( c );
		if( hasSeparateNode && ( c.source.name == g_rParameter || c.source.name == g_gParameter || c.source.name == g_bParameter ) )
		{
			c.source.shader = separareHandle;
		}
		else
		{
			c.source.name = remapOutputParameterName( c.source.name, shaderName );
		}
		network->addConnection( c );
	}
}

// Returns the colour space to give the Cycles `image_texture` shader, which looks it
// up in the OCIO config. The colour space authored on the file is held in the
// `file_colorspace` parameter by IECoreUSD. For `UsdUVTexture`, `sourceColorSpace`
// takes precedence unless it is `auto` (which is passed on if nothing else is
// authored). USD's `sRGB` token is mapped to the
// MaterialX `srgb_texture` name, which the OCIO studio configs define.
string imageColorSpace( const Shader *shader )
{
	string colorSpace;
	if( shader->getName() == "UsdUVTexture" )
	{
		colorSpace = parameterValue( shader, g_sourceColorSpaceParameter, string() );
	}
	if( colorSpace.empty() || colorSpace == "auto" )
	{
		const string fileColorSpace = parameterValue( shader, g_fileColorspaceParameter, string() );
		if( !fileColorSpace.empty() )
		{
			colorSpace = fileColorSpace;
		}
	}

	if( colorSpace == "sRGB" )
	{
		return "srgb_texture";
	}
	return colorSpace;
}

void convertUSDUVTextures( ShaderNetwork *network )
{
	for( const auto &[handle, shader] : network->shaders() )
	{
		if( shader->getName() != "UsdUVTexture" )
		{
			continue;
		}

		ShaderPtr imageShader = new Shader( "image_texture", "cycles:shader" );
		transferUSDParameter( network, handle, shader.get(), g_fileParameter, imageShader.get(), g_filenameParameter, string() );
		imageShader->parameters()[g_colorspaceParameter] = new StringData( imageColorSpace( shader.get() ) );

		// Cycles has a single "extension" parameter for wrapping a texture in
		// both directions, so we take the first wrap parameter with a value.
		string mode = parameterValue( shader.get(), g_wrapSParameter, string() );
		if( mode.empty() )
		{
			mode = parameterValue( shader.get(), g_wrapTParameter, string( "useMetadata" ) );
		}
		if( mode == "useMetadata" )
		{
			// Cycles has no mode matching "useMetadata" so the UsdPreviewSurface spec
			// says this should fall back to "black".
			mode = "black";
		}
		else if( mode == "repeat" )
		{
			mode = "periodic";
		}
		imageShader->parameters()[g_extensionParameter] = new StringData( mode );

		if( auto input = network->input( { handle, g_stParameter } ) )
		{
			transferUSDParameter( network, handle, shader.get(), g_stParameter, imageShader.get(), g_vectorParameter, V3f( 0 ) );
		}

		// The Cycles image_texture shader provides no parameters for colour correction,
		// so we insert additional shaders to handle any scale and bias adjustments.
		const Color4f scale = parameterValue( shader.get(), g_scaleParameter, Color4f( 1 ) );
		const Color4f bias = parameterValue( shader.get(), g_biasParameter, Color4f( 0 ) );
		if( scale != Color4f( 1 ) || bias != Color4f( 0 ) )
		{
			ShaderPtr multiplyAddShader = new Shader( "vector_math", "cycles:shader" );
			multiplyAddShader->parameters()[g_mathTypeParameter] = new StringData( "multiply_add" );
			multiplyAddShader->parameters()[g_vector2Parameter] = new Color3fData( Color3f( scale.r, scale.g, scale.b ) );
			multiplyAddShader->parameters()[g_vector3Parameter] = new Color3fData( Color3f( bias.r, bias.g, bias.b ) );
			const InternedString multiplyAddHandle = network->addShader( handle.string() + "MultiplyAdd", std::move( multiplyAddShader ) );

			ShaderPtr alphaMultiplyAddShader = new Shader( "math", "cycles:shader" );
			alphaMultiplyAddShader->parameters()[g_mathTypeParameter] = new StringData( "multiply_add" );
			alphaMultiplyAddShader->parameters()[g_value2Parameter] = new FloatData( scale.a );
			alphaMultiplyAddShader->parameters()[g_value3Parameter] = new FloatData( bias.a );
			const InternedString alphaMultiplyAddHandle = network->addShader( handle.string() + "AlphaMultiplyAdd", std::move( alphaMultiplyAddShader ) );

			ShaderNetwork::ConnectionRange range = network->outputConnections( handle );
			vector<ShaderNetwork::Connection> outputConnections( range.begin(), range.end() );
			for( auto &c : outputConnections )
			{
				InternedString sourceHandle = multiplyAddHandle;
				InternedString sourceParameter = g_vectorParameter;
				if( c.source.name == g_rParameter )
				{
					sourceParameter = g_vectorXParameter;
				}
				else if( c.source.name == g_gParameter )
				{
					sourceParameter = g_vectorYParameter;
				}
				else if( c.source.name == g_bParameter )
				{
					sourceParameter = g_vectorZParameter;
				}
				else if( c.source.name == g_aParameter )
				{
					sourceHandle = alphaMultiplyAddHandle;
					sourceParameter = g_valueParameter;
				}

				network->removeConnection( c );
				network->addConnection( ShaderNetwork::Connection( { sourceHandle, sourceParameter }, c.destination ) );
			}

			network->addConnection( ShaderNetwork::Connection( { handle, g_colorParameter }, { multiplyAddHandle, g_vector1Parameter } ) );
			network->addConnection( ShaderNetwork::Connection( { handle, g_alphaParameter }, { alphaMultiplyAddHandle, g_value1Parameter } ) );
		}

		// Fallback
		const Color4f rgba = parameterValue( shader.get(), g_fallbackParameter, Color4f( 0.0f ) );
		imageShader->parameters()[g_missingParameter] = new Color3fData( Color3f( rgba.r, rgba.g, rgba.b ) );
		imageShader->parameters()[g_missingAlphaParameter] = new FloatData( rgba.a );
		if( const ShaderNetwork::Parameter fallbackInput = network->input( { handle, g_fallbackParameter } ) )
		{
			network->addConnection( ShaderNetwork::Connection( fallbackInput, { handle, g_missingParameter } ) );
			network->removeConnection( ShaderNetwork::Connection( fallbackInput, { handle, g_fallbackParameter } ) );
		}
		if( const ShaderNetwork::Parameter fallbackInput = network->input( { handle, g_fallbackAParameter } ) )
		{
			network->addConnection( ShaderNetwork::Connection( fallbackInput, { handle, g_missingAlphaParameter } ) );
			network->removeConnection( ShaderNetwork::Connection( fallbackInput, { handle, g_fallbackAParameter } ) );
		}

		replaceUSDShader( network, handle, std::move( imageShader ) );
	}
}

void convertMtlxTextures( ShaderNetwork *network )
{
	for( const auto &[handle, shader] : network->shaders() )
	{
		if( !boost::starts_with( shader->getName(), "ND_image" ) )
		{
			continue;
		}

		ShaderPtr imageShader = new Shader( "image_texture", "cycles:shader" );
		transferUSDParameter( network, handle, shader.get(), g_fileParameter, imageShader.get(), g_filenameParameter, string() );
		// MaterialX only applies colour spaces to colour images.
		const bool isColor = boost::starts_with( shader->getName(), "ND_image_color" );
		imageShader->parameters()[g_colorspaceParameter] = new StringData( isColor ? imageColorSpace( shader.get() ) : string() );

		// ND_image has the same matching names as Cycles for `closest`, `linear`, `cubic`
		imageShader->parameters()[g_interpolationParameter] = new StringData( parameterValue( shader.get(), g_filterTypeParameter, string( "linear" ) ) );

		// Cycles has a single "extension" parameter for wrapping a texture in
		// both directions, so we take the first wrap parameter with a value.
		// All seem to match Cycles except `constant`, which we will map to `black`.
		string mode = parameterValue( shader.get(), g_uAddressModeParameter, string() );
		if( mode.empty() )
		{
			mode = parameterValue( shader.get(), g_vAddressModeParameter, string( "periodic" ) );
		}
		if( mode == "constant" )
		{
			mode = "black";
		}
		imageShader->parameters()[g_extensionParameter] = new StringData( mode );

		transferUSDParameter( network, handle, shader.get(), g_texcoordParameter, imageShader.get(), g_vectorParameter, V3f( 0.0f ) );

		if( shader->getName() == "ND_image_color4" || shader->getName() == "ND_image_vector4" )
		{
			const Color4f rgba = parameterValue( shader.get(), g_defaultParameter, Color4f( 0.0f, 0.0f, 0.0f, 1.0f ) );
			imageShader->parameters()[g_missingParameter] = new Color3fData( Color3f( rgba.r, rgba.g, rgba.b ) );
			imageShader->parameters()[g_missingAlphaParameter] = new FloatData( rgba.a );
			if( const ShaderNetwork::Parameter defaultInput = network->input( { handle, g_defaultParameter } ) )
			{
				network->addConnection( ShaderNetwork::Connection( defaultInput, { handle, g_missingParameter } ) );
				network->removeConnection( ShaderNetwork::Connection( defaultInput, { handle, g_defaultParameter } ) );
			}
			if( const ShaderNetwork::Parameter defaultInput = network->input( { handle, g_defaultAParameter } ) )
			{
				network->addConnection( ShaderNetwork::Connection( defaultInput, { handle, g_missingAlphaParameter } ) );
				network->removeConnection( ShaderNetwork::Connection( defaultInput, { handle, g_defaultAParameter } ) );
			}
		}
		else if( shader->getName() == "ND_image_color3" || shader->getName() == "ND_image_vector3" )
		{
			transferUSDParameter( network, handle, shader.get(), g_defaultParameter, imageShader.get(), g_missingParameter, Color3f( 0.0f ) );
		}

		replaceUSDShader( network, handle, std::move( imageShader ) );
	}
}

template<typename T>
T *reportedCast( const IECore::RunTimeTyped *v, const char *type, const IECore::InternedString &name )
{
	if( !v )
	{
		return nullptr;
	}

	T *t = IECore::runTimeCast<T>( v );
	if( t )
	{
		return t;
	}

	IECore::msg( IECore::Msg::Warning, "IECoreCycles::ShaderNetworkAlgo", fmt::format( "Expected {} but got {} for {} \"{}\".", T::staticTypeName(), v->typeName(), type, name.c_str() ) );
	return nullptr;
}

template<typename T>
const T *attribute( const IECore::CompoundObject::ObjectMap &attributes, IECore::InternedString name )
{
	auto it = attributes.find( name );
	if( it == attributes.end() )
	{
		return nullptr;
	}

	return reportedCast<const T>( it->second.get(), "attribute", name );
}

using ShaderNetworkAttributePair = pair<IECore::InternedString, const IECoreScene::ShaderNetwork *>;
ShaderNetworkAttributePair shaderNetworkAttribute( const vector<IECore::InternedString> &attributeNames, const IECore::CompoundObject::ObjectMap &attributes )
{
	for( const auto &name : attributeNames )
	{
		if( const auto *shaderNetwork = attribute<IECoreScene::ShaderNetwork>( attributes, name ) )
		{
			return { name, shaderNetwork };
		}
	}
	return { IECore::InternedString(), nullptr };
}

std::pair<ShaderNetwork::Parameter, ShaderNetwork::Parameter> surfaceGlowParameters( const ShaderNetwork *shaderNetwork )
{
	ShaderNetwork::Parameter emissionColorParameter;
	ShaderNetwork::Parameter emissionColorInput;

	if( !shaderNetwork )
	{
		return { emissionColorParameter, emissionColorInput };
	}

	for( const auto &[handle, shader] : shaderNetwork->shaders() )
	{
		if( shader->getName() == "principled_bsdf" )
		{
			emissionColorParameter = { handle, "emission_color" };
			break;
		}
		else if( shader->getName() == "UsdPreviewSurface" )
		{
			emissionColorParameter = { handle, g_emissiveColorParameter };
			break;
		}
	}

	if( emissionColorParameter )
	{
		emissionColorInput = shaderNetwork->input( emissionColorParameter );
	}

	return { emissionColorParameter, emissionColorInput };
}

using MultiplierVariant = std::variant<ShaderNetwork::Parameter, Color3f>;

MultiplierVariant multiplierTree( ShaderNetwork *network, const std::vector<MultiplierVariant> &multipliers, const int start, const int end )
{
	if( end == start )
	{
		// Nothing to combine, return the multiplier as-is.
		return multipliers[start];
	}

	const MultiplierVariant left = multipliers[start];
	const MultiplierVariant right = ( end - start == 1 ) ? multipliers[end] : multiplierTree( network, multipliers, start + 1, end );

	ShaderPtr tintShader = new Shader( "vector_math", "shader", { { g_mathTypeParameter, new StringData( "multiply" ) } } );
	if( std::holds_alternative<Color3f>( left ) )
	{
		tintShader->parameters()[g_vector1Parameter] = new Color3fData( std::get<Color3f>( left ) );
	}
	if( std::holds_alternative<Color3f>( right ) )
	{
		tintShader->parameters()[g_vector2Parameter] = new Color3fData( std::get<Color3f>( right ) );
	}

	const InternedString tintHandle = network->addShader( InternedString( "tint" ), std::move( tintShader ) );

	if( std::holds_alternative<ShaderNetwork::Parameter>( left ) )
	{
		network->addConnection( { std::get<ShaderNetwork::Parameter>( left ), { tintHandle, g_vector1Parameter } } );
	}
	if( std::holds_alternative<ShaderNetwork::Parameter>( right ) )
	{
		network->addConnection( { std::get<ShaderNetwork::Parameter>( right ), { tintHandle, g_vector2Parameter } } );
	}

	return ShaderNetwork::Parameter( { tintHandle, g_vectorOutput } );
}

// The `missing` and `missing_alpha` fallback sockets on the `attribute` and `image_texture`
// nodes don't exist before Cycles 5.2. With older versions, strip them (and any connections
// into them) so that Cycles doesn't warn about unknown sockets. Missing primvars and textures
// then fall back to Cycles' own defaults, as they did before MaterialX support was added.
// MaterialX's `ND_bump_vector3` is implemented by a nodegraph of `heighttonormal` and
// `normalmap`, and the OSL code generated for it reads the texture coordinates of
// `heighttonormal` from OSL's `u` and `v` globals. In Cycles those are per-triangle
// barycentrics rather than the mesh's UVs, so the bump direction was skewed. We
// expand the nodegraph into its two MaterialX nodes instead, so that the default
// `texcoord` and `tangent`/`bitangent` inputs are connected to the mesh's UVs and
// UV tangents like those of any other node.
void expandMtlxBump( ShaderNetwork *network )
{
	std::vector<InternedString> bumps;
	for( const auto &[handle, shader] : network->shaders() )
	{
		if( shader->getName() == "ND_bump_vector3" )
		{
			bumps.push_back( handle );
		}
	}

	for( const auto &handle : bumps )
	{
		const Shader *bump = network->getShader( handle );

		ShaderPtr heightToNormal = new Shader( "ND_heighttonormal_vector3", bump->getType() );
		auto heightIt = bump->parameters().find( g_heightParameter );
		if( heightIt != bump->parameters().end() )
		{
			heightToNormal->parameters()[g_inParameter] = heightIt->second->copy();
		}
		const InternedString heightToNormalHandle = network->addShader( handle.string() + "HeightToNormal", std::move( heightToNormal ) );

		if( const ShaderNetwork::Parameter heightInput = network->input( { handle, g_heightParameter } ) )
		{
			network->removeConnection( { heightInput, { handle, g_heightParameter } } );
			network->addConnection( { heightInput, { heightToNormalHandle, g_inParameter } } );
		}

		ShaderPtr normalMap = new Shader( "ND_normalmap_float", bump->getType(), bump->parameters() );
		normalMap->parameters().erase( g_heightParameter );
		network->setShader( handle, std::move( normalMap ) );
		network->addConnection( { { heightToNormalHandle, g_outParameter }, { handle, g_inParameter } } );
	}
}

// MaterialX layers a `top` BSDF over a `base` as `top + base * T( top )`, where `T` is the
// top's vertical-layering transmittance, and `mix` mixes both responses and transmittances
// linearly. Cycles' `layer()` closure supports less than this, so two cases are rewritten
// at render time into equivalent graphs that Cycles does support :
//
// - A `mix` in the top containing a closure that isn't layerable in Cycles, such as a
//   diffuse : Cycles then hides the base entirely, however small the closure's weight.
//   Assets mix such a BSDF with a dielectric of zero weight to apply it through a mask
//   (eg. stains or dust over a glaze), and in Cycles the base then disappears everywhere.
//   As layering is linear in the top, the layer is distributed over the mix :
//   `layer( mix( fg, bg, m ), base )` becomes `mix( layer( fg, base ), layer( bg, base ), m )`.
//   Where the mask is zero, only the layer of the dielectric remains, which shows the base.
//
// - A `layer` in the top : Cycles doesn't support layers in the top of another layer
//   (`kernel/osl/osl.h` asserts against it, in debug builds only), and in release builds
//   the base then isn't attenuated by the top at all. NVIDIA's Lion layers dust, itself
//   a sheen layered over a masked diffuse, over its gold and glaze, which showed at full
//   strength through the dust. Layering is associative, so
//   `layer( layer( a, b ), c )` becomes `layer( a, layer( b, c ) )` : both are
//   `a + T( a ) * ( b + T( b ) * c )`.
//
// Each rewrite can expose the other case, so both are repeated until nothing changes.
void restructureMtlxLayers( ShaderNetwork *network )
{
	static const InternedString g_layerBSDF( "ND_layer_bsdf" );
	static const InternedString g_mixBSDF( "ND_mix_bsdf" );
	static const InternedString g_top( "top" );
	static const InternedString g_base( "base" );
	static const InternedString g_fg( "fg" );
	static const InternedString g_bg( "bg" );
	static const InternedString g_mix( "mix" );
	static const std::set<string> g_layerable = {
		"ND_dielectric_bsdf", "ND_generalized_schlick_bsdf", "ND_sheen_bsdf"
	};

	auto isLayerable = [&] ( const ShaderNetwork::Parameter &source ) {
		if( !source )
		{
			return true;
		}
		return g_layerable.count( network->getShader( source.shader )->getName() ) > 0;
	};

	// Removes `handle` if nothing uses it any more.
	auto removeIfUnused = [&] ( InternedString handle ) {
		if( network->outputConnections( handle ).empty() && network->getOutput().shader != handle )
		{
			network->removeShader( handle );
		}
	};

	// `layer( layer( a, b ), c )` -> `layer( a, layer( b, c ) )`. The inner layer may be used
	// elsewhere too, so it is left as it is, and a new layer of `b` over `c` is made.
	auto reassociateLayer = [&] ( InternedString handle, const ShaderNetwork::Parameter &topInput, const ShaderNetwork::Parameter &baseInput ) {
		const ShaderNetwork::Parameter a = network->input( { topInput.shader, g_top } );
		const ShaderNetwork::Parameter b = network->input( { topInput.shader, g_base } );

		network->removeConnection( { topInput, { handle, g_top } } );
		if( baseInput )
		{
			network->removeConnection( { baseInput, { handle, g_base } } );
		}

		// A missing top passes everything on, and a missing base adds nothing.
		ShaderNetwork::Parameter newBase = baseInput;
		if( b && baseInput )
		{
			const InternedString bOverC = network->addShader(
				handle.string() + "Base", new Shader( g_layerBSDF.string(), network->getShader( handle )->getType() )
			);
			network->addConnection( { b, { bOverC, g_top } } );
			network->addConnection( { baseInput, { bOverC, g_base } } );
			newBase = { bOverC, g_outParameter };
		}
		else if( b )
		{
			newBase = b;
		}

		if( a )
		{
			network->addConnection( { a, { handle, g_top } } );
		}
		if( newBase )
		{
			network->addConnection( { newBase, { handle, g_base } } );
		}

		removeIfUnused( topInput.shader );
	};

	bool changed = true;
	while( changed )
	{
		changed = false;
		std::vector<InternedString> layers;
		for( const auto &[handle, shader] : network->shaders() )
		{
			if( shader->getName() == g_layerBSDF.string() )
			{
				layers.push_back( handle );
			}
		}

		for( const auto &handle : layers )
		{
			if( !network->getShader( handle ) )
			{
				// Removed as unused earlier in this pass.
				continue;
			}
			const ShaderNetwork::Parameter topInput = network->input( { handle, g_top } );
			const ShaderNetwork::Parameter baseInput = network->input( { handle, g_base } );
			if( !topInput )
			{
				continue;
			}
			if( network->getShader( topInput.shader )->getName() == g_layerBSDF.string() )
			{
				reassociateLayer( handle, topInput, baseInput );
				changed = true;
				continue;
			}
			const Shader *mix = network->getShader( topInput.shader );
			if( mix->getName() != g_mixBSDF.string() )
			{
				continue;
			}
			if( !baseInput )
			{
				continue;
			}
			const ShaderNetwork::Parameter fgInput = network->input( { topInput.shader, g_fg } );
			const ShaderNetwork::Parameter bgInput = network->input( { topInput.shader, g_bg } );
			if( isLayerable( fgInput ) && isLayerable( bgInput ) )
			{
				continue;
			}

			const Shader *layer = network->getShader( handle );
			ShaderPtr newMix = new Shader( g_mixBSDF.string(), layer->getType() );
			auto mixIt = mix->parameters().find( g_mix );
			if( mixIt != mix->parameters().end() )
			{
				newMix->parameters()[g_mix] = mixIt->second->copy();
			}
			const ShaderNetwork::Parameter mixInput = network->input( { topInput.shader, g_mix } );
			const string layerType = layer->getType();

			network->removeConnection( { topInput, { handle, g_top } } );
			network->removeConnection( { baseInput, { handle, g_base } } );
			network->setShader( handle, std::move( newMix ) );
			if( mixInput )
			{
				network->addConnection( { mixInput, { handle, g_mix } } );
			}

			for( const auto &[source, destination] : { std::make_pair( fgInput, g_fg ), std::make_pair( bgInput, g_bg ) } )
			{
				if( !source )
				{
					// An empty top lets all of the base through.
					network->addConnection( { baseInput, { handle, destination } } );
					continue;
				}
				const InternedString newLayer = network->addShader(
					handle.string() + "Layer" + ( destination == g_fg ? "Fg" : "Bg" ), new Shader( g_layerBSDF.string(), layerType )
				);
				network->addConnection( { source, { newLayer, g_top } } );
				network->addConnection( { baseInput, { newLayer, g_base } } );
				network->addConnection( { { newLayer, g_outParameter }, { handle, destination } } );
			}

			// Remove the old mix if nothing else uses it.
			removeIfUnused( topInput.shader );
			changed = true;
		}
	}
}

void convertMtlxVectorDisplacement( ShaderNetwork *network )
{
	std::vector<InternedString> displacements;
	for( const auto &[handle, shader] : network->shaders() )
	{
		if( shader->getName() == "ND_displacement_vector3" )
		{
			displacements.push_back( handle );
		}
	}

	for( const auto &handle : displacements )
	{
		const Shader *shader = network->getShader( handle );

		// MaterialX vector displacement is in tangent space, with X along
		// dPdu, Y along dPdv and Z along the normal. Cycles' `vector_displacement`
		// `tangent` space (using the tangents of the default UV set) has Y along
		// the normal and Z along the bitangent instead, so we swap Y and Z.
		ShaderPtr newShader = new Shader( "vector_displacement", "cycles:shader" );
		const V3f displacement = parameterValue( shader, g_displacementParameter, V3f( 0.0f ) );
		newShader->parameters()[g_vectorParameter] = new V3fData( V3f( displacement.x, displacement.z, displacement.y ) );
		newShader->parameters()[g_scaleParameter] = new FloatData( parameterValue( shader, g_scaleParameter, 1.0f ) );
		newShader->parameters()[g_midlevelParameter] = new FloatData( 0.0f );
		newShader->parameters()[g_spaceParameter] = new StringData( "tangent" );

		if( const ShaderNetwork::Parameter input = network->input( { handle, g_displacementParameter } ) )
		{
			network->removeConnection( { input, { handle, g_displacementParameter } } );
			const InternedString separateHandle = network->addShader( handle.string() + "Separate", new Shader( "separate_xyz", "cycles:shader" ) );
			const InternedString combineHandle = network->addShader( handle.string() + "Combine", new Shader( "combine_xyz", "cycles:shader" ) );
			network->addConnection( { input, { separateHandle, g_vectorParameter } } );
			network->addConnection( { { separateHandle, g_xParameter }, { combineHandle, g_xParameter } } );
			network->addConnection( { { separateHandle, g_yParameter }, { combineHandle, g_zParameter } } );
			network->addConnection( { { separateHandle, g_zParameter }, { combineHandle, g_yParameter } } );
			network->addConnection( { { combineHandle, g_vectorParameter }, { handle, g_vectorParameter } } );
		}

		replaceUSDShader( network, handle, std::move( newShader ) );
	}
}

void removeUnsupportedMissingParameters( ShaderNetwork *shaderNetwork )
{
#if CYCLES_VERSION_MAJOR < 5 || ( CYCLES_VERSION_MAJOR == 5 && CYCLES_VERSION_MINOR < 2 )
	vector<InternedString> handles;
	for( const auto &[handle, shader] : shaderNetwork->shaders() )
	{
		if( shader->getName() == "attribute" || shader->getName() == "image_texture" )
		{
			handles.push_back( handle );
		}
	}

	for( const auto &handle : handles )
	{
		removeInput( shaderNetwork, { handle, g_missingParameter } );
		removeInput( shaderNetwork, { handle, g_missingAlphaParameter } );

		const Shader *shader = shaderNetwork->getShader( handle );
		if( shader->parameters().count( g_missingParameter ) || shader->parameters().count( g_missingAlphaParameter ) )
		{
			ShaderPtr newShader = shader->copy();
			newShader->parameters().erase( g_missingParameter );
			newShader->parameters().erase( g_missingAlphaParameter );
			shaderNetwork->setShader( handle, std::move( newShader ) );
		}
	}
#endif
}

} // namespace

void IECoreCycles::ShaderNetworkAlgo::convertUSDShaders( ShaderNetwork *shaderNetwork )
{
	// Must convert these first, before we convert the connected
	// UsdPrimvarReader inputs.
	convertUSDUVTextures( shaderNetwork );

	for( const auto &[handle, shader] : shaderNetwork->shaders() )
	{
		ShaderPtr newShader;
		if( shader->getName() == "UsdPreviewSurface" )
		{
			newShader = new Shader( "principled_bsdf", "cycles:surface" );

			// Easy stuff with a one-to-one correspondence between `UsdPreviewSurface` and `principled_bsdf`.

			transferUSDParameter( shaderNetwork, handle, shader.get(), g_diffuseColorParameter, newShader.get(), g_baseColorParameter, Color3f( 0.18 ) );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_roughnessParameter, newShader.get(), g_roughnessParameter, 0.5f );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_clearcoatParameter, newShader.get(), g_coatWeightParameter, 0.0f );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_clearcoatRoughnessParameter, newShader.get(), g_coatRoughnessParameter, 0.01f );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_iorParameter, newShader.get(), g_iorParameter, 1.5f );

			// Emission. UsdPreviewSurface only has `emissiveColor`, which we transfer to `emission_color`. But then
			// we need to turn on Cycles' `emission_strength` to that the `emission_color` is actually used.

			transferUSDParameter( shaderNetwork, handle, shader.get(), g_emissiveColorParameter, newShader.get(), g_emissionColorParameter, Color3f( 0 ) );
			const bool hasEmission =
				shaderNetwork->input( { handle, g_emissionColorParameter } ) ||
				parameterValue( newShader.get(), g_emissionColorParameter, Color3f( 0 ) ) != Color3f( 0 );
			;
			newShader->parameters()[g_emissionStrengthParameter] = new FloatData( hasEmission ? 1.0f : 0.0f );

			// Specular.

			// Cycles' default value of `specular_ior_level` is 0, we need to set it to 0.5 to enable specular.
			newShader->parameters()[g_specularIORLevelParameter] = new FloatData( 0.5f );
			if( parameterValue<int>( shader.get(), g_useSpecularWorkflowParameter, 0 ) )
			{
				transferUSDParameter( shaderNetwork, handle, shader.get(), g_specularColorParameter, newShader.get(), g_specularTintParameter, Color3f( 0.0f ) );
				removeInput( shaderNetwork, { handle, g_metallicParameter } );
			}
			else
			{
				transferUSDParameter( shaderNetwork, handle, shader.get(), g_metallicParameter, newShader.get(), g_metallicParameter, 0.0f );
			}

			removeInput( shaderNetwork, { handle, g_specularColorParameter } );

			// Opacity. USD has a funky `opacityThreshold` thing, that we need to implement
			// with a little compare/multiply network.

			float opacity = parameterValue( shader.get(), g_opacityParameter, 1.0f );
			// When `opacityMode` isn't authored, default to "presence" so that opacity maps to
			// `alpha` as it always has in Gaffer. Only an explicit "transparent" uses transmission.
			const string opacityMode = parameterValue( shader.get(), g_opacityModeParameter, string( "presence" ) );
			const float opacityThreshold = parameterValue( shader.get(), g_opacityThresholdParameter, 0.0f );
			if( const ShaderNetwork::Parameter opacityInput = shaderNetwork->input( { handle, g_opacityParameter } ) )
			{
				if( opacityThreshold != 0.0f )
				{
					ShaderPtr compareShader = new Shader( "math", "cycles:shader" );
					compareShader->parameters()[g_value2Parameter] = new FloatData( opacityThreshold );
					compareShader->parameters()[g_mathTypeParameter] = new StringData( "greater_than" );
					const InternedString compareHandle = shaderNetwork->addShader( handle.string() + "OpacityCompare", std::move( compareShader ) );
					shaderNetwork->addConnection( ShaderNetwork::Connection( opacityInput, { compareHandle, g_value1Parameter } ) );
					ShaderPtr multiplyShader = new Shader( "math", "cycles:shader" );
					multiplyShader->parameters()[g_mathTypeParameter] = new StringData( "multiply" );
					const InternedString multiplyHandle = shaderNetwork->addShader( handle.string() + "OpacityMultiply", std::move( multiplyShader ) );
					shaderNetwork->addConnection( ShaderNetwork::Connection( opacityInput, { multiplyHandle, g_value1Parameter } ) );
					shaderNetwork->addConnection( ShaderNetwork::Connection( { compareHandle, g_valueParameter }, { multiplyHandle, g_value2Parameter } ) );
					shaderNetwork->removeConnection( ShaderNetwork::Connection( opacityInput, { handle, g_opacityParameter } ) );
					shaderNetwork->addConnection( ShaderNetwork::Connection( { multiplyHandle, g_valueParameter }, { handle, g_alphaParameter } ) );
				}
				else if( opacityMode == string( "presence" ) )
				{
					transferUSDParameter( shaderNetwork, handle, shader.get(), g_opacityParameter, newShader.get(), g_alphaParameter, 1.0f );
				}
				else
				{
					shaderNetwork->removeConnection( ShaderNetwork::Connection( opacityInput, { handle, g_opacityParameter } ) );
				}

				if( opacityMode == string( "transparent" ) )
				{
					ShaderPtr invertShader = new Shader( "math", "cycles:shader" );
					invertShader->parameters()[g_value1Parameter] = new FloatData( 1.0f );
					invertShader->parameters()[g_mathTypeParameter] = new StringData( "subtract" );
					invertShader->parameters()[g_useClampParameter] = new BoolData( true );
					const InternedString invertHandle = shaderNetwork->addShader( handle.string() + "OpacityInvert", std::move( invertShader ) );
					shaderNetwork->addConnection( ShaderNetwork::Connection( opacityInput, { invertHandle, g_value2Parameter } ) );
					shaderNetwork->addConnection( ShaderNetwork::Connection( { invertHandle, g_valueParameter }, { handle, g_transmissionWeightParameter } ) );
				}
			}
			else if( opacityMode == string( "transparent" ) )
			{
				newShader->parameters()[g_transmissionWeightParameter] = new FloatData( 1.0f - opacity );
			}
			else
			{
				opacity = opacity > opacityThreshold ? opacity : 0.0f;
				newShader->parameters()[g_alphaParameter] = new FloatData( opacity );
			}

			// Normal.
			if( const ShaderNetwork::Parameter normalInput = shaderNetwork->input( { handle, g_normalParameter } ) )
			{
				// Cycles' normal_map expects normals in the [0,1] range, so we remap UsdPreviewSurface's [-1,1] range.
				ShaderPtr multiplyAddShader = new Shader( "vector_math", "cycles:shader" );
				multiplyAddShader->parameters()[g_mathTypeParameter] = new StringData( "multiply_add" );
				multiplyAddShader->parameters()[g_vector2Parameter] = new Color3fData( Color3f( 0.5f ) );
				multiplyAddShader->parameters()[g_vector3Parameter] = new Color3fData( Color3f( 0.5f ) );
				const InternedString multiplyAddHandle = shaderNetwork->addShader( handle.string() + "NormalMultiplyAdd", std::move( multiplyAddShader ) );

				ShaderPtr normalmapShader = new Shader( "normal_map", "cycles:shader" );
				const InternedString normalmapHandle = shaderNetwork->addShader( handle.string() + "NormalMap", std::move( normalmapShader ) );
				shaderNetwork->addConnection( ShaderNetwork::Connection( normalInput, { multiplyAddHandle, g_vector1Parameter } ) );
				shaderNetwork->addConnection( ShaderNetwork::Connection( { multiplyAddHandle, g_vectorParameter }, { normalmapHandle, g_colorParameter } ) );
				shaderNetwork->removeConnection( ShaderNetwork::Connection( normalInput, { handle, g_normalParameter } ) );
				shaderNetwork->addConnection( ShaderNetwork::Connection( { normalmapHandle, g_normalParameter }, { handle, g_normalParameter } ) );
			}

			// Remove occlusion.
			removeInput( shaderNetwork, { handle, g_occlusionParameter } );
		}
		else if( shader->getName() == "UsdTransform2d" )
		{
			newShader = new Shader( "mapping", "cycles:shader" );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_inParameter, newShader.get(), g_vectorParameter, V3f( 0 ) );
			const V2f t = parameterValue( shader.get(), g_translationParameter, V2f( 0 ) );
			const float r = parameterValue( shader.get(), g_rotationParameter, 0.0f );
			const V2f s = parameterValue( shader.get(), g_scaleParameter, V2f( 1 ) );
			// The `mapping` shader has a "texture" mapping type, but it is not useful in this case as we are
			// transforming the texture coordinates, not the textures themselves.
			newShader->parameters()[g_mappingTypeParameter] = new StringData( "point" );
			newShader->parameters()[g_locationParameter] = new V3fData( V3f( t.x, t.y, 0.0f ) );
			newShader->parameters()[g_rotationParameter] = new V3fData( V3f( 0.0f, 0.0f, IECore::degreesToRadians( r ) ) );
			newShader->parameters()[g_scaleParameter] = new V3fData( V3f( s.x, s.y, 1.0f ) );
		}
		else if( shader->getName() == "UsdPrimvarReader_float2" )
		{
			newShader = new Shader( "uvmap", "cycles:shader" );

			if( parameterValue<string>( shader.get(), g_varnameParameter, "" ) == "st" )
			{
				newShader->parameters()[g_attributeParameter] = new StringData( "uv" );
			}
			else
			{
				transferUSDParameter( shaderNetwork, handle, shader.get(), g_varnameParameter, newShader.get(), g_attributeParameter, string() );
			}
		}
		else if(
			shader->getName() == "UsdPrimvarReader_float3" ||
			shader->getName() == "UsdPrimvarReader_normal" ||
			shader->getName() == "UsdPrimvarReader_point" ||
			shader->getName() == "UsdPrimvarReader_vector"
		)
		{
			newShader = new Shader( "attribute", "cycles:shader" );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_varnameParameter, newShader.get(), g_attributeParameter, string() );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_fallbackParameter, newShader.get(), g_missingParameter, Imath::Color3f( 0.0f ) );
		}
		else if(
			shader->getName() == "UsdPrimvarReader_float" ||
			shader->getName() == "UsdPrimvarReader_int" ||
			shader->getName() == "UsdPrimvarReader_string"
		)
		{
			newShader = new Shader( "attribute", "cycles:shader" );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_varnameParameter, newShader.get(), g_attributeParameter, string() );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_fallbackParameter, newShader.get(), g_missingAlphaParameter, 0.0f );
		}
		else if( shader->getName() == "UsdPrimvarReader_float4" )
		{
			newShader = new Shader( "attribute", "cycles:shader" );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_varnameParameter, newShader.get(), g_attributeParameter, string() );
			const Color4f rgba = parameterValue( shader.get(), g_fallbackParameter, Color4f( 0.0f ) );
			newShader->parameters()[g_missingParameter] = new Color3fData( Color3f( rgba.r, rgba.g, rgba.b ) );
			newShader->parameters()[g_missingAlphaParameter] = new FloatData( rgba.a );
			// Fallback
			if( const ShaderNetwork::Parameter fallbackInput = shaderNetwork->input( { handle, g_fallbackParameter } ) )
			{
				shaderNetwork->addConnection( ShaderNetwork::Connection( fallbackInput, { handle, g_missingParameter } ) );
				shaderNetwork->removeConnection( ShaderNetwork::Connection( fallbackInput, { handle, g_fallbackParameter } ) );
			}
			if( const ShaderNetwork::Parameter fallbackInput = shaderNetwork->input( { handle, g_fallbackAParameter } ) )
			{
				shaderNetwork->addConnection( ShaderNetwork::Connection( fallbackInput, { handle, g_missingAlphaParameter } ) );
				shaderNetwork->removeConnection( ShaderNetwork::Connection( fallbackInput, { handle, g_fallbackAParameter } ) );
			}
		}
		else if( shader->getName() == "SphereLight" )
		{
			newShader = new Shader( "point_light", "cycles:light" );
			transferUSDLightParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDShapingParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_radiusParameter, newShader.get(), g_sizeParameter, 0.5f );
			if( parameterValue( shader.get(), g_treatAsPointParameter, false ) )
			{
				newShader->parameters()[g_sizeParameter] = new FloatData( 0.0 );
				newShader->parameters()[g_normalizeParameter] = new BoolData( true );
			}
			newShader->blindData()->writable()[g_USDLightSpaceSizeBlindDataKey] = new FloatData( parameterValue( newShader.get(), g_sizeParameter, 0.5f ) );
		}
		else if( shader->getName() == "DiskLight" )
		{
			newShader = new Shader( "disk_light", "cycles:light" );
			transferUSDLightParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDShapingParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			const float radius = parameterValue( shader.get(), g_radiusParameter, 1.0f );
			if( newShader->getName() == "spot_light" )
			{
				// Cycles' spot light is a sphere. One of the disk's radius has the disk's
				// intensity along its axis, but not the disk's cosine falloff away from it.
				newShader->parameters()[g_sizeParameter] = new FloatData( radius );
				newShader->blindData()->writable()[g_USDLightSpaceSizeBlindDataKey] = new FloatData( radius );
			}
			else
			{
				newShader->parameters()[g_widthParameter] = new FloatData( radius * 2.0f );
			}
		}
		else if( shader->getName() == "CylinderLight" )
		{
			// No cylinder light in Cycles, so convert to a point light of vaguely the right size.
			newShader = new Shader( "point_light", "cycles:light" );
			transferUSDLightParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDShapingParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			const float radius = parameterValue( shader.get(), g_radiusParameter, 0.5f );
			const float length = parameterValue( shader.get(), g_lengthParameter, 1.0f );
			newShader->parameters()[g_sizeParameter] = new FloatData( std::max( radius, length / 2.0f ) );
			newShader->blindData()->writable()[g_USDLightSpaceSizeBlindDataKey] = new FloatData( std::max( radius, length / 2.0f ) );
			IECore::msg( IECore::Msg::Warning, "ShaderNetworkAlgo", "Converting USD CylinderLight to Cycles point light" );
		}
		else if( shader->getName() == "DistantLight" )
		{
			newShader = new Shader( "distant_light", "cycles:light" );
			transferUSDLightParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDShapingParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_angleParameter, newShader.get(), g_angleParameter, 0.53f );
		}
		else if( shader->getName() == "DomeLight" )
		{
			newShader = new Shader( "background_light", "cycles:light" );
			transferUSDLightParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDTextureFile( shaderNetwork, handle, shader.get(), newShader.get() );
			/// \todo This brings performance into line with a default-created `background_light`
			/// using the CyclesLight node, which will define a resolution of 1024 to override
			/// the auto-resolution-from-map behaviour of Cycles. If we don't do this, viewer
			/// update gets very choppy when using high resolution maps. I suspect this may
			/// indicate a problem whereby we are causing Cycles to rebuild importance maps
			/// unnecessarily when moving the free camera.
			newShader->parameters()["map_resolution"] = new IntData( 1024 );
		}
		else if( shader->getName() == "RectLight" )
		{
			newShader = new Shader( "quad_light", "cycles:light" );
			transferUSDLightParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_widthParameter, newShader.get(), g_widthParameter, 1.0f );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_heightParameter, newShader.get(), g_heightParameter, 1.0f );
			transferUSDTextureFile( shaderNetwork, handle, shader.get(), newShader.get() );
		}

		if( newShader )
		{
			replaceUSDShader( shaderNetwork, handle, std::move( newShader ) );
		}
	}

	IECoreScene::ShaderNetworkAlgo::removeUnusedShaders( shaderNetwork );
	removeUnsupportedMissingParameters( shaderNetwork );
}

ConstCompoundObjectPtr IECoreCycles::ShaderNetworkAlgo::convertUSDMeshLightAttributes( const CompoundObject *attributes )
{
	const auto *lightNetwork = attribute<ShaderNetwork>( attributes->members(), g_lightAttributeName );
	if( !lightNetwork )
	{
		return attributes;
	}

	const Shader *lightShader = lightNetwork->outputShader();
	if( !lightShader || lightShader->getName() != "MeshLight" )
	{
		return attributes;
	}

	CompoundObjectPtr result = attributes->copy();

	// Get the surface shader or create a default shader if no surface shader is present.
	const auto [surfaceAttribute, surfaceNetwork] = [&attributes, &result]
	{
		const auto attr = shaderNetworkAttribute( g_surfaceShaderAttributeNames, attributes->members() );
		if( !attr.second )
		{
			const InternedString surfaceAttribute = g_surfaceShaderAttributeNames.front();
			result->members()[surfaceAttribute] = g_facingRatio->copy();
			return ShaderNetworkAttributePair{ surfaceAttribute, result->member<ShaderNetwork>( surfaceAttribute ) };
		}
		return attr;
	}();

	ShaderNetworkPtr newSurfaceNetwork = surfaceNetwork->copy();

	// Build a list of multiplication factors that need to be included in the light color and
	// convert it to a shader network if needed.

	Color3f constantMultiplier = Color3f( 1.f );
	std::vector<MultiplierVariant> multipliers;

	const auto &[emissionColorParameter, emissionColorInput] = surfaceGlowParameters( newSurfaceNetwork.get() );
	if( emissionColorInput )
	{
		multipliers.push_back( emissionColorInput );
	}
	else if( emissionColorParameter )
	{
		constantMultiplier *= parameterValue( surfaceNetwork->getShader( emissionColorParameter.shader ), emissionColorParameter.name, Color3f( 0.f ) );
	}

	ShaderNetwork::Parameter lightOutputParameter = lightNetwork->getOutput();
	const ShaderNetwork::Parameter meshLightColorInput = lightNetwork->input( { lightOutputParameter.shader, g_colorParameter } );
	if( meshLightColorInput )
	{
		ShaderNetworkPtr meshLightColorNetwork = lightNetwork->copy();
		meshLightColorNetwork->setOutput( meshLightColorInput );
		IECoreScene::ShaderNetworkAlgo::removeUnusedShaders( meshLightColorNetwork.get() );
		ShaderNetwork::Parameter newLightColorInput = IECoreScene::ShaderNetworkAlgo::addShaders( newSurfaceNetwork.get(), meshLightColorNetwork.get(), /* connections = */ true );

		multipliers.push_back( newLightColorInput );
	}
	else
	{
		constantMultiplier *= parameterValue( lightShader, g_colorParameter, Color3f( 1.f ) );
	}

	constantMultiplier *= colorTemperatureTint( lightShader );

	ShaderPtr emissionShader = new Shader( "emission", "shader" );
	transferCommonUSDLightParameters( lightShader, emissionShader.get() );

	// `constantLightStrength()` includes `color`, which we handle separately, so we do our own calculation.
	const float intensity = parameterValue( lightShader->parameters(), g_intensityParameter, 1.f );
	const float exposure = parameterValue( lightShader->parameters(), g_exposureParameter, 0.f );
	emissionShader->parameters()[g_strengthParameter] = new FloatData( intensity * powf( 2.f, exposure ) );
	emissionShader->parameters()[g_colorParameter] = new Color3fData( constantMultiplier );

	DataPtr visibilityData;
	auto visibilityIterator = emissionShader->blindData()->readable().find( g_USDRayVisibilityBlindDataKey );
	if( visibilityIterator != emissionShader->blindData()->readable().end() )
	{
		visibilityData = visibilityIterator->second;
		emissionShader->blindData()->writable().erase( g_USDRayVisibilityBlindDataKey );
	}

	const InternedString emissionShaderHandle = newSurfaceNetwork->addShader( InternedString( "emission" ), std::move( emissionShader ) );

	ShaderPtr lightPathShader = new Shader( "light_path", "shader" );
	const InternedString lightPathShaderHandle = newSurfaceNetwork->addShader( InternedString( "lightPath" ), std::move( lightPathShader ) );

	ShaderPtr floatAddShaderA = new Shader( "math", "shader" );
	floatAddShaderA->parameters()[g_mathTypeParameter] = new StringData( "add" );
	const InternedString floatAddShaderAHandle = newSurfaceNetwork->addShader( InternedString( "floatAddShaderA" ), std::move( floatAddShaderA ) );

	ShaderPtr floatAddShaderB = new Shader( "math", "shader" );
	floatAddShaderB->parameters()[g_mathTypeParameter] = new StringData( "add" );
	floatAddShaderB->parameters()[g_useClampParameter] = new BoolData( true );
	const InternedString floatAddShaderBHandle = newSurfaceNetwork->addShader( InternedString( "floatAddShaderB" ), std::move( floatAddShaderB ) );

	ShaderPtr mixShader = new Shader( "mix_closure", "cycles:surface" );
	if( visibilityData )
	{
		mixShader->blindData()->writable()[g_USDRayVisibilityBlindDataKey] = visibilityData;
	}
	const InternedString mixShaderHandle = newSurfaceNetwork->addShader( InternedString( "mixShader" ), std::move( mixShader ) );

	const ShaderNetwork::Parameter originalOutputParameter = newSurfaceNetwork->getOutput();

	newSurfaceNetwork->setOutput( { mixShaderHandle, g_closureOutput } );
	newSurfaceNetwork->addConnection( { { lightPathShaderHandle, g_isCameraRayOutput }, { floatAddShaderAHandle, g_value1Parameter } } );
	newSurfaceNetwork->addConnection( { { lightPathShaderHandle, g_isReflectionRayOutput }, { floatAddShaderAHandle, g_value2Parameter } } );
	newSurfaceNetwork->addConnection( { { floatAddShaderAHandle, g_valueParameter }, { floatAddShaderBHandle, g_value1Parameter } } );
	newSurfaceNetwork->addConnection( { { lightPathShaderHandle, g_isTransmissionRayOutput }, { floatAddShaderBHandle, g_value2Parameter } } );
	newSurfaceNetwork->addConnection( { { floatAddShaderBHandle, g_valueParameter }, { mixShaderHandle, g_facParameter } } );
	newSurfaceNetwork->addConnection( { { emissionShaderHandle, g_emissionOutput }, { mixShaderHandle, g_closure1Parameter } } );
	newSurfaceNetwork->addConnection( { originalOutputParameter, { mixShaderHandle, g_closure2Parameter } } );

	if( constantMultiplier != Color3f( 0.f ) && !multipliers.empty() )
	{
		if( constantMultiplier != Color3f( 1.f ) )
		{
			multipliers.push_back( constantMultiplier );
		}

		MultiplierVariant terminalParameter = multiplierTree( newSurfaceNetwork.get(), multipliers, 0, (int)multipliers.size() - 1 );
		// The only time `multipliers` will contain a non-`Parameter` element is if `constantMultiplier`
		// is included, which will require at least one multiply shader. That guarantees the result
		// is `Parameter`.
		assert( std::holds_alternative<ShaderNetwork::Parameter>( terminalParameter ) );
		newSurfaceNetwork->addConnection( {
			std::get<ShaderNetwork::Parameter>( terminalParameter ),
			{ emissionShaderHandle, g_colorParameter }
		} );
	}

	IECoreScene::ShaderNetworkAlgo::removeUnusedShaders( newSurfaceNetwork.get() );

	result->members()[surfaceAttribute] = std::move( newSurfaceNetwork );
	result->members().erase( g_lightAttributeName );

	return result;
}

void IECoreCycles::ShaderNetworkAlgo::convertMtlxShaders( ShaderNetwork *shaderNetwork, bool convertTextures )
{
	expandMtlxBump( shaderNetwork );
	restructureMtlxLayers( shaderNetwork );
	convertMtlxVectorDisplacement( shaderNetwork );

	// Must convert these first.
	// Cycles doesn't allow us to use UDIMs on any other shaders except
	// the built-in `image_texture` node, so we convert those.
	// Unfortunately the biggest drawback here is there's no `default`
	// or `missingColor` fallback so those cases will fail...
	if( convertTextures )
	{
		convertMtlxTextures( shaderNetwork );
	}

	// Four-component primvar readers, whose `attribute` replacement only has a colour
	// and an alpha output.
	vector<std::pair<InternedString, bool>> fourComponentReaders;

	for( const auto &[handle, shader] : shaderNetwork->shaders() )
	{
		ShaderPtr newShader;
		if( shader->getName() == "ND_geompropvalue_vector2" )
		{
			// Cycles seems to do some extra plumbing to get UV reading to work that
			// free-form calls to `getattribute` in OSL would fail on, so we swap it
			// in the Cycles `uvmap` node.
			newShader = new Shader( "uvmap", "cycles:shader" );

			if( parameterValue<string>( shader.get(), g_geompropParameter, "" ) == "st" )
			{
				newShader->parameters()[g_attributeParameter] = new StringData( "uv" );
			}
			else
			{
				transferUSDParameter( shaderNetwork, handle, shader.get(), g_geompropParameter, newShader.get(), g_attributeParameter, string() );
			}
		}
		else if( boost::starts_with( shader->getName(), "ND_geompropvalue" ) )
		{
			// Same story for geompropvalue, we swap these for a Cycles `attribute`.
			newShader = new Shader( "attribute", "cycles:shader" );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_geompropParameter, newShader.get(), g_attributeParameter, string() );
			if( shader->getName() == "ND_geompropvalue_color4" || shader->getName() == "ND_geompropvalue_vector4" )
			{
				fourComponentReaders.push_back( { handle, shader->getName() == "ND_geompropvalue_color4" } );
			}
		}
		else if( boost::starts_with( shader->getName(), "ND_texcoord" ) )
		{
			// This shader is an index, most likely for the GLSL backend of MaterialX
			// which GenOSL essentially just maps u and v builtins of OSL and ignores
			// the index number entirely. This isn't quite what we expect, so just default
			// to the default UVs of the model and ignore the index number.
			// Maya's LookdevX will make a similar warning that the node isn't supported
			// for name-based renderers.
			newShader = new Shader( "uvmap", "cycles:shader" );
			newShader->parameters()[g_attributeParameter] = new StringData( "uv" );

			if( parameterValue<int>( shader.get(), g_indexParameter, 0 ) != 0 )
			{
				msg(
					Msg::Warning, "IECoreCycles::ShaderNetworkAlgo",
					fmt::format( "MaterialX node \"{}\" is not supported in a name-based renderer and will use the default UVs.", shader->getName() )
				);
			}
		}
		else if( shader->getName() == "ND_displacement_float" )
		{
			// MaterialX displaces along the normal by `displacement * scale`,
			// as Cycles' `displacement` node does by `( height - midlevel ) * scale`.
			// Both are in object space.
			newShader = new Shader( "displacement", "cycles:shader" );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_displacementParameter, newShader.get(), g_heightParameter, 0.0f );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_scaleParameter, newShader.get(), g_scaleParameter, 1.0f );
			newShader->parameters()[g_midlevelParameter] = new FloatData( 0.0f );
			newShader->parameters()[g_spaceParameter] = new StringData( "object" );
		}
		else if( shader->getName() == "ND_anisotropic_vdf" || shader->getName() == "ND_absorption_vdf" )
		{
			// MaterialX VDFs take absorption and scattering coefficients, as Cycles'
			// `volume_coefficients` does. MaterialX 1.39.4 has no OSL implementation of
			// `absorption_vdf`, and implements `anisotropic_vdf` with an OSL closure that
			// Cycles doesn't provide.
			newShader = new Shader( "volume_coefficients", "cycles:shader" );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_absorptionParameter, newShader.get(), g_absorptionCoeffsParameter, V3f( 0.0f ) );
			if( shader->getName() == "ND_anisotropic_vdf" )
			{
				transferUSDParameter( shaderNetwork, handle, shader.get(), g_scatteringParameter, newShader.get(), g_scatterCoeffsParameter, V3f( 0.0f ) );
				transferUSDParameter( shaderNetwork, handle, shader.get(), g_anisotropyParameter, newShader.get(), g_anisotropyParameter, 0.0f );
			}
			else
			{
				newShader->parameters()[g_scatterCoeffsParameter] = new V3fData( V3f( 0.0f ) );
			}
			newShader->parameters()[g_emissionCoeffsParameter] = new V3fData( V3f( 0.0f ) );
			newShader->parameters()[g_phaseParameter] = new StringData( "Henyey-Greenstein" );
		}
		else if( shader->getName() == "ND_chiang_hair_bsdf" )
		{
			newShader = convertMtlxHair( shaderNetwork, handle, shader.get() );
		}
		else if( shader->getName() == "ND_open_pbr_surface_surfaceshader" || shader->getName() == "ND_gltf_pbr_surfaceshader" )
		{
			// These put a medium inside transmissive surfaces, as an `anisotropic_vdf`
			// under the transmission. Cycles only takes volumes from a volume shader, so
			// Gaffer's OSL implementation of `anisotropic_vdf` leaves the medium out (see
			// `materialX/gaffer/genosl/mx_anisotropic_vdf.osl`).
			const bool openPBR = shader->getName() == "ND_open_pbr_surface_surfaceshader";
			const InternedString weight = openPBR ? g_transmissionWeightParameter : g_transmissionParameter;
			const InternedString depth = openPBR ? g_transmissionDepthParameter : g_thicknessParameter;
			auto used = [&] ( InternedString name ) {
				return shaderNetwork->input( { handle, name } ) || parameterValue<float>( shader.get(), name, 0.0f ) > 0.0f;
			};
			if( used( weight ) && used( depth ) )
			{
				msg(
					Msg::Warning, "IECoreCycles::ShaderNetworkAlgo",
					fmt::format(
						"The transmission medium (`{}`) of MaterialX node \"{}\" is not supported in Cycles, so its absorption and scattering are ignored",
						depth.string(), handle.string()
					)
				);
			}
		}
		else if( shader->getName() == "ND_volume" || shader->getName() == "ND_add_vdf" )
		{
			// `volume` combines a VDF and an EDF (MaterialX 1.39.4 has no OSL implementation
			// of it). Cycles' `uniform_edf` closure emits in volumes.
			newShader = new Shader( "add_closure", "cycles:shader" );
			const bool isVolume = shader->getName() == "ND_volume";
			transferConnection( shaderNetwork, handle, isVolume ? g_vdfParameter : g_in1Parameter, g_closure1Parameter );
			transferConnection( shaderNetwork, handle, isVolume ? g_edfParameter : g_in2Parameter, g_closure2Parameter );
		}
		else if( shader->getName() == "ND_mix_vdf" )
		{
			newShader = new Shader( "mix_closure", "cycles:shader" );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_mixParameter, newShader.get(), g_facParameter, 0.0f );
			transferConnection( shaderNetwork, handle, g_bgParameter, g_closure1Parameter );
			transferConnection( shaderNetwork, handle, g_fgParameter, g_closure2Parameter );
		}
		else if( boost::starts_with( shader->getName(), "ND_multiply_vdf" ) )
		{
			msg(
				Msg::Warning, "IECoreCycles::ShaderNetworkAlgo",
				fmt::format( "MaterialX node \"{}\" is not supported in Cycles.", shader->getName() )
			);
		}
		else if( boost::starts_with( shader->getName(), "ND_geomcolor" ) )
		{
			// MaterialX's geometry colour is Gaffer's `Cs` primitive variable (USD's
			// `displayColor`). MaterialX's OSL reads a `color` attribute, which nothing
			// provides.
			newShader = new Shader( "attribute", "cycles:shader" );
			newShader->parameters()[g_attributeParameter] = new StringData( "Cs" );
			if( parameterValue<int>( shader.get(), g_indexParameter, 0 ) != 0 )
			{
				msg(
					Msg::Warning, "IECoreCycles::ShaderNetworkAlgo",
					fmt::format( "MaterialX node \"{}\" reads `Cs` whatever its `index`.", handle.string() )
				);
			}
			if( shader->getName() == "ND_geomcolor_color4" )
			{
				fourComponentReaders.push_back( { handle, true } );
			}
		}
		/*
		else if( boost::starts_with( shader->getName(), "ND_normalmap" ) )
		{
			newShader = new Shader( "normal_map", "cycles:shader" );

			transferUSDParameter( shaderNetwork, handle, shader.get(), g_inParameter, newShader.get(), g_colorParameter, V3f( 0.5f, 0.5, 1.0f ) );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_scaleParameter, newShader.get(), g_strengthParameter, 1.0f );

			if( const ShaderNetwork::Parameter tangentInput = shaderNetwork->input( { handle, g_tangentParameter } ) )
			{
				const Shader *inShader = shaderNetwork->getShader( tangentInput.shader );
				if( boost::starts_with( inShader->getName(), "ND_tangent" ) )
				{
					IECore::msg(
						IECore::Msg::Warning,
						"IECoreCycles",
						fmt::format( "MaterialX node `{}` is not supported in a name-based renderer.",
						inShader->getName() ) );
				}
				shaderNetwork->removeConnection( { tangentInput, { handle, g_tangentParameter } } );
			}

			if( const ShaderNetwork::Parameter bitangentInput = shaderNetwork->input( { handle, g_bitangentParameter } ) )
			{
				const Shader *inShader = shaderNetwork->getShader( bitangentInput.shader );
				if( boost::starts_with( inShader->getName(), "ND_bitangent" ) )
				{
					IECore::msg(
						IECore::Msg::Warning,
						"IECoreCycles",
						fmt::format( "MaterialX node `{}` is not supported in a name-based renderer.",
						inShader->getName() ) );
				}
				shaderNetwork->removeConnection( { bitangentInput, { handle, g_bitangentParameter } } );
			}
		}
		*/

		for( const auto &c : shaderNetwork->inputConnections( handle ) )
		{
			const Shader *inShader = shaderNetwork->getShader( c.source.shader );
			if( boost::starts_with( shader->getName(), "ND_geompropvalueuniform" ) )
			{
				const std::string paramValue = parameterValue<string>( inShader, g_geompropParameter, std::string() );
				if( !paramValue.empty() )
				{
					newShader->parameters()[c.destination.name] = new StringData( fmt::format( "<attr:{}>", paramValue ) );
					msg(
						Msg::Debug, "IECoreCycles::ShaderNetworkAlgo",
						fmt::format( "MaterialX node \"{}\" of shader \"{}\" has been converted to a string substitution onto \"{}.{}\" but will ignore the default fallback value.",
						inShader->getName(), c.source.shader.string(), handle.string(), c.destination.name.string() )
					);
				}
				shaderNetwork->removeConnection( c );
			}
		}

		if( newShader )
		{
			replaceUSDShader( shaderNetwork, handle, std::move( newShader ) );
		}
	}

	// Put the four components back together, with a MaterialX `combine2` (compiled to
	// OSL with the rest), so that color4 and vector4 inputs can take the result.
	for( const auto &[handle, color] : fourComponentReaders )
	{
		const InternedString rgb = color ? g_colorParameter : g_vectorParameter;
		ShaderNetwork::ConnectionRange range = shaderNetwork->outputConnections( handle );
		const vector<ShaderNetwork::Connection> outputConnections( range.begin(), range.end() );
		if( outputConnections.empty() )
		{
			continue;
		}
		ShaderPtr combine = new Shader( color ? "ND_combine2_color4CF" : "ND_combine2_vector4VF", "mtlx:shader" );
		const InternedString combineHandle = shaderNetwork->addShader( handle.string() + "Combine", std::move( combine ) );
		shaderNetwork->addConnection( { { handle, rgb }, { combineHandle, g_in1Parameter } } );
		shaderNetwork->addConnection( { { handle, g_alphaParameter }, { combineHandle, g_in2Parameter } } );
		for( auto c : outputConnections )
		{
			shaderNetwork->removeConnection( c );
			c.source = { combineHandle, g_outParameter };
			shaderNetwork->addConnection( c );
		}
	}

	IECoreScene::ShaderNetworkAlgo::removeUnusedShaders( shaderNetwork );
	removeUnsupportedMissingParameters( shaderNetwork );
}
