//////////////////////////////////////////////////////////////////////////
//
//  Copyright (c) 2026, Gaffer[X] contributors. All rights reserved.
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

#include "MaterialXAlgo.h"

#include "IECoreScene/ShaderNetworkAlgo.h"

#include "IECore/MessageHandler.h"
#include "IECore/NullMessageHandler.h"
#include "IECore/SimpleTypedData.h"

#include "MaterialXCore/Document.h"
#include "MaterialXCore/Generated.h"
#include "MaterialXFormat/Util.h"

#include "boost/algorithm/string/case_conv.hpp"
#include "boost/algorithm/string/join.hpp"
#include "boost/algorithm/string/predicate.hpp"

#include "fmt/format.h"

#include <algorithm>
#include <cmath>
#include <map>
#include <memory>
#include <set>
#include <unordered_map>

using namespace std;
using namespace Imath;
using namespace IECore;
using namespace IECoreScene;
using namespace IECoreMoonRay;

namespace
{

const char *g_context = "IECoreMoonRay::MaterialXAlgo";

const InternedString g_inParameterName( "in" );
const InternedString g_fileColorspaceParameterName( "file_colorspace" );

//////////////////////////////////////////////////////////////////////////
// Values
//////////////////////////////////////////////////////////////////////////

// Colours are averaged, as MoonRay does when a colour map is bound to a Float.
float floatValue( const Data *data, float fallback = 0.0f )
{
	if( !data )
	{
		return fallback;
	}
	switch( data->typeId() )
	{
		case FloatDataTypeId : return static_cast<const FloatData *>( data )->readable();
		case DoubleDataTypeId : return static_cast<const DoubleData *>( data )->readable();
		case IntDataTypeId : return static_cast<const IntData *>( data )->readable();
		case BoolDataTypeId : return static_cast<const BoolData *>( data )->readable();
		case Color3fDataTypeId : { const Color3f &c = static_cast<const Color3fData *>( data )->readable(); return ( c[0] + c[1] + c[2] ) / 3.0f; }
		case V3fDataTypeId : { const V3f &c = static_cast<const V3fData *>( data )->readable(); return ( c[0] + c[1] + c[2] ) / 3.0f; }
		default : return fallback;
	}
}

Color3f colorValue( const Data *data, const Color3f &fallback = Color3f( 0.0f ) )
{
	if( !data )
	{
		return fallback;
	}
	switch( data->typeId() )
	{
		case Color3fDataTypeId : return static_cast<const Color3fData *>( data )->readable();
		case V3fDataTypeId : { const V3f &v = static_cast<const V3fData *>( data )->readable(); return Color3f( v[0], v[1], v[2] ); }
		case Color4fDataTypeId : { const Color4f &c = static_cast<const Color4fData *>( data )->readable(); return Color3f( c[0], c[1], c[2] ); }
		case FloatDataTypeId : return Color3f( static_cast<const FloatData *>( data )->readable() );
		default : return fallback;
	}
}

// IECoreUSD holds `file_colorspace` as `InternedStringData`; Gaffer's own shaders as `StringData`.
string stringValue( const Data *data )
{
	if( auto s = runTimeCast<const StringData>( data ) )
	{
		return s->readable();
	}
	if( auto s = runTimeCast<const InternedStringData>( data ) )
	{
		return s->readable().string();
	}
	return string();
}

InternedString uniqueHandle( const ShaderNetwork *network, const string &base )
{
	string handle = base;
	for( int i = 1; network->getShader( handle ); ++i )
	{
		handle = fmt::format( "{}{}", base, i );
	}
	return handle;
}

vector<ShaderNetwork::Connection> outputConnections( const ShaderNetwork *network, const InternedString &handle )
{
	vector<ShaderNetwork::Connection> result;
	for( const auto &[destinationHandle, shader] : network->shaders() )
	{
		for( const auto &c : network->inputConnections( destinationHandle ) )
		{
			if( c.source.shader == handle )
			{
				result.push_back( c );
			}
		}
	}
	return result;
}

//////////////////////////////////////////////////////////////////////////
// Pattern nodes
//////////////////////////////////////////////////////////////////////////

// MoonRay has no `separate` classes : each output in use becomes an `extract`.
void convertSeparates( ShaderNetwork *network )
{
	vector<InternedString> handles;
	for( const auto &[handle, shader] : network->shaders() )
	{
		if( boost::starts_with( shader->getName(), "ND_separate" ) )
		{
			handles.push_back( handle );
		}
	}

	for( const auto &handle : handles )
	{
		const Shader *separate = network->getShader( handle );
		// ND_separate3_color3 -> ND_extract_color3
		const string &name = separate->getName();
		const string extractName = "ND_extract_" + name.substr( name.find( '_', 3 ) + 1 );
		const ShaderNetwork::Parameter inSource = network->input( { handle, g_inParameterName } );
		const Data *inValue = separate->parametersData()->member<Data>( g_inParameterName );

		std::map<InternedString, InternedString> extracts;
		for( const auto &c : outputConnections( network, handle ) )
		{
			auto it = extracts.find( c.source.name );
			if( it == extracts.end() )
			{
				const string &output = c.source.name.string();
				const char component = output.empty() ? 'r' : output.back();
				int index = 0;
				switch( component )
				{
					case 'r' : case 'x' : index = 0; break;
					case 'g' : case 'y' : index = 1; break;
					case 'b' : case 'z' : index = 2; break;
					case 'a' : case 'w' : index = 3; break;
					default :
						msg( Msg::Warning, g_context, fmt::format( "Unknown output \"{}\" of \"{}\" ({})", output, handle.string(), name ) );
				}
				ShaderPtr extract = new Shader( extractName, separate->getType() );
				extract->parameters()["index"] = new IntData( index );
				if( inValue )
				{
					extract->parameters()[g_inParameterName] = inValue->copy();
				}
				const InternedString extractHandle = uniqueHandle( network, fmt::format( "{}.{}", handle.string(), output ) );
				network->addShader( extractHandle, std::move( extract ) );
				if( inSource )
				{
					network->addConnection( { inSource, { extractHandle, g_inParameterName } } );
				}
				it = extracts.insert( { c.source.name, extractHandle } ).first;
			}
			network->removeConnection( c );
			network->addConnection( { { it->second, InternedString() }, c.destination } );
		}
		network->removeShader( handle );
	}
}

// `dot` nodes pass their input through.
void convertDots( ShaderNetwork *network )
{
	vector<InternedString> handles;
	for( const auto &[handle, shader] : network->shaders() )
	{
		if( boost::starts_with( shader->getName(), "ND_dot_" ) )
		{
			handles.push_back( handle );
		}
	}

	for( const auto &handle : handles )
	{
		const ShaderNetwork::Parameter inSource = network->input( { handle, g_inParameterName } );
		ConstDataPtr inValue = network->getShader( handle )->parametersData()->member<Data>( g_inParameterName );
		for( const auto &c : outputConnections( network, handle ) )
		{
			network->removeConnection( c );
			if( inSource )
			{
				network->addConnection( { inSource, c.destination } );
			}
			else if( inValue )
			{
				ShaderPtr destination = network->getShader( c.destination.shader )->copy();
				destination->parameters()[c.destination.name] = inValue->copy();
				network->setShader( c.destination.shader, std::move( destination ) );
			}
		}
		if( network->getOutput().shader == handle )
		{
			network->setOutput( inSource );
		}
		network->removeShader( handle );
	}
}

// MaterialX 1.39.5 put the top values of `ramptb`, `splittb` and `ramp4` at the
// top (v = 1); 1.39.4 had them at the bottom (MaterialX PR 2721). MoonRay's own
// implementations of these nodes keep the old order, so the top and bottom
// inputs are swapped to render as Gaffer's MaterialX library (and Cycles and
// RenderMan) does.
void convertTopBottomRamps( ShaderNetwork *network )
{
#if MATERIALX_MAJOR_VERSION > 1 || ( MATERIALX_MAJOR_VERSION == 1 && ( MATERIALX_MINOR_VERSION > 39 || ( MATERIALX_MINOR_VERSION == 39 && MATERIALX_BUILD_VERSION >= 5 ) ) )
	static const vector<pair<InternedString, InternedString>> g_twoValues = { { "valuet", "valueb" } };
	static const vector<pair<InternedString, InternedString>> g_fourValues = { { "valuetl", "valuebl" }, { "valuetr", "valuebr" } };

	vector<pair<InternedString, const vector<pair<InternedString, InternedString>> *>> ramps;
	for( const auto &[handle, shader] : network->shaders() )
	{
		const string &name = shader->getName();
		if( boost::starts_with( name, "ND_ramptb_" ) || boost::starts_with( name, "ND_splittb_" ) )
		{
			ramps.push_back( { handle, &g_twoValues } );
		}
		else if( boost::starts_with( name, "ND_ramp4_" ) )
		{
			ramps.push_back( { handle, &g_fourValues } );
		}
	}

	for( const auto &[handle, pairs] : ramps )
	{
		ShaderPtr ramp = network->getShader( handle )->copy();
		CompoundDataMap &parameters = ramp->parameters();
		for( const auto &[top, bottom] : *pairs )
		{
			// Values
			DataPtr topValue, bottomValue;
			if( auto it = parameters.find( top ); it != parameters.end() )
			{
				topValue = it->second;
				parameters.erase( it );
			}
			if( auto it = parameters.find( bottom ); it != parameters.end() )
			{
				bottomValue = it->second;
				parameters.erase( it );
			}
			if( topValue )
			{
				parameters[bottom] = topValue;
			}
			if( bottomValue )
			{
				parameters[top] = bottomValue;
			}

			// Connections
			const ShaderNetwork::Parameter topSource = network->input( { handle, top } );
			const ShaderNetwork::Parameter bottomSource = network->input( { handle, bottom } );
			if( topSource )
			{
				network->removeConnection( { topSource, { handle, top } } );
			}
			if( bottomSource )
			{
				network->removeConnection( { bottomSource, { handle, bottom } } );
			}
			if( topSource )
			{
				network->addConnection( { topSource, { handle, bottom } } );
			}
			if( bottomSource )
			{
				network->addConnection( { bottomSource, { handle, top } } );
			}
		}
		network->setShader( handle, std::move( ramp ) );
	}
#endif
}

// MoonRay's image classes decode sRGB with their `gamma` input, which our
// MoonRay fork adds. It is set from the colour space authored on the file, as
// MaterialX would convert it : only colour images are converted.
void convertImages( ShaderNetwork *network )
{
	vector<InternedString> handles;
	for( const auto &[handle, shader] : network->shaders() )
	{
		const string &name = shader->getName();
		if(
			boost::starts_with( name, "ND_image_" ) || boost::starts_with( name, "ND_tiledimage_" ) ||
			boost::starts_with( name, "ND_hextiledimage_" ) || boost::starts_with( name, "ND_hextilednormalmap_" )
		)
		{
			handles.push_back( handle );
		}
	}

	for( const auto &handle : handles )
	{
		ShaderPtr image = network->getShader( handle )->copy();
		const string &name = image->getName();
		const string authored = stringValue( image->parametersData()->member<Data>( g_fileColorspaceParameterName ) );
		image->parameters().erase( g_fileColorspaceParameterName );

		int gamma = 0;
		if( boost::ends_with( name, "_color3" ) || boost::ends_with( name, "_color4" ) )
		{
			const string colorSpace = boost::algorithm::to_lower_copy( authored );
			if( colorSpace == "srgb_texture" || colorSpace == "srgb" )
			{
				gamma = 1;
			}
			else if( !colorSpace.empty() && colorSpace != "raw" && colorSpace != "auto" && colorSpace != "lin_rec709" )
			{
				msg( Msg::Warning, g_context, fmt::format( "\"{}\" : MoonRay can't convert from colour space \"{}\", using the file's values as they are", handle.string(), authored ) );
			}
		}
		image->parameters()["gamma"] = new IntData( gamma );

		// MoonRay's `tiledimage` has no real-world size inputs. At their default
		// of one they don't change anything.
		for( const char *sizeName : { "realworldimagesize", "realworldtilesize" } )
		{
			auto it = image->parameters().find( sizeName );
			if( it == image->parameters().end() )
			{
				continue;
			}
			auto size = runTimeCast<const V2fData>( it->second.get() );
			if( !size || size->readable() != V2f( 1.0f ) )
			{
				msg( Msg::Warning, g_context, fmt::format( "\"{}\" : MoonRay's {} has no \"{}\" input, ignoring it", handle.string(), name, sizeName ) );
			}
			image->parameters().erase( it );
		}
		network->setShader( handle, std::move( image ) );
	}
}

// True if `parameter` is the default texture coordinates : unconnected, or
// connected to a `texcoord` of index 0.
bool defaultTexcoord( const ShaderNetwork *network, const InternedString &handle )
{
	const ShaderNetwork::Parameter source = network->input( { handle, "texcoord" } );
	if( !source )
	{
		return true;
	}
	const Shader *texcoord = network->getShader( source.shader );
	if( texcoord->getName() != "ND_texcoord_vector2" )
	{
		return false;
	}
	auto it = texcoord->parameters().find( "index" );
	return it == texcoord->parameters().end() || floatValue( it->second.get() ) == 0.0f;
}

// Images that `convertCurveImages()` converts : those looked up with the
// default texture coordinates, with no other input connected.
vector<InternedString> curveImages( const ShaderNetwork *network )
{
	vector<InternedString> handles;
	for( const auto &[handle, shader] : network->shaders() )
	{
		const string &name = shader->getName();
		if( name != "ND_image_color3" && name != "ND_image_vector3" && name != "ND_image_float" )
		{
			continue;
		}
		bool otherInputs = false;
		for( const auto &c : network->inputConnections( handle ) )
		{
			otherInputs = otherInputs || c.destination.name != "texcoord";
		}
		if( !otherInputs && defaultTexcoord( network, handle ) )
		{
			handles.push_back( handle );
		}
	}
	return handles;
}

// For curves : images looked up with the default texture coordinates become
// ImageMaps that point sample the curves' `uv` (see `convertForCurves()`).
void convertCurveImages( ShaderNetwork *network )
{
	const vector<InternedString> handles = curveImages( network );

	for( const auto &handle : handles )
	{
		const Shader *image = network->getShader( handle );
		ShaderPtr imageMap = new Shader( "ImageMap", image->getType() );
		auto &parameters = imageMap->parameters();
		auto parameter = [&] ( const char *name ) -> const Data * {
			auto it = image->parameters().find( name );
			return it != image->parameters().end() ? runTimeCast<const Data>( it->second.get() ) : nullptr;
		};
		if( auto file = parameter( "file" ) )
		{
			parameters["texture"] = new StringData( stringValue( file ) );
		}
		// `convertImages()` has set the decoding from the file's colour space.
		auto gamma = runTimeCast<const IntData>( parameter( "gamma" ) );
		parameters["gamma"] = new IntData( gamma ? gamma->readable() : 0 );
		// "hair surface" : the curves' `uv`, which goes to MoonRay as
		// "surface_st" (see `GeometryAlgo`), point sampled.
		parameters["texture_coordinates"] = new IntData( 1 );
		const string uMode = stringValue( parameter( "uaddressmode" ) );
		const string vMode = stringValue( parameter( "vaddressmode" ) );
		const bool clamped = ( uMode == "clamp" || uMode == "constant" ) && ( vMode == "clamp" || vMode == "constant" );
		parameters["wrap_around"] = new BoolData( !clamped );

		if( const ShaderNetwork::Parameter texcoord = network->input( { handle, "texcoord" } ) )
		{
			network->removeConnection( { texcoord, { handle, "texcoord" } } );
		}
		network->setShader( handle, std::move( imageMap ) );
	}
}

// The inputs of each MaterialX node definition that default to the texture
// coordinates (`defaultgeomprop="UV0"`). Loading the libraries takes tens of
// milliseconds, so it is done once.
const std::unordered_map<string, vector<string>> &texcoordInputs()
{
	static const std::unordered_map<string, vector<string>> g_inputs = [] {
		namespace mx = MaterialX;
		std::unordered_map<string, vector<string>> result;
		const char *searchPath = getenv( "PXR_MTLX_STDLIB_SEARCH_PATHS" );
		mx::DocumentPtr document = mx::createDocument();
		mx::loadLibraries( { "libraries" }, mx::FileSearchPath( searchPath ? searchPath : "" ), document );
		for( const mx::NodeDefPtr &nodeDef : document->getNodeDefs() )
		{
			for( const mx::InputPtr &input : nodeDef->getActiveInputs() )
			{
				if( input->getDefaultGeomPropString() == "UV0" )
				{
					result[nodeDef->getName()].push_back( input->getName() );
				}
			}
		}
		return result;
	}();
	return g_inputs;
}

bool isDefaultTexcoordNode( const Shader *shader )
{
	const string &name = shader->getName();
	if( name != "ND_texcoord_vector2" && name != "ND_texcoord_vector3" )
	{
		return false;
	}
	auto it = shader->parameters().find( "index" );
	return it == shader->parameters().end() || floatValue( it->second.get() ) == 0.0f;
}

// True if `network` reads the default texture coordinates.
bool readsTexcoords( const ShaderNetwork *network )
{
	const auto &inputs = texcoordInputs();
	for( const auto &[handle, shader] : network->shaders() )
	{
		if( isDefaultTexcoordNode( shader.get() ) )
		{
			return true;
		}
		auto it = inputs.find( shader->getName() );
		if( it == inputs.end() )
		{
			continue;
		}
		for( const string &input : it->second )
		{
			if( !network->input( { handle, input } ) )
			{
				return true;
			}
		}
	}
	return false;
}

// For curves, after `convertCurveImages()` : the default texture coordinates
// (`texcoord` nodes of index 0, and unconnected inputs that default to them)
// read the curves' `uv`, which goes to MoonRay as "surface_st" (MoonRay's
// MaterialX classes read their st, which on curves is their own
// parametrisation).
void convertCurveTexcoords( ShaderNetwork *network )
{
	InternedString surfaceST;
	auto surfaceSTOutput = [&]( const string &type ) -> ShaderNetwork::Parameter {
		if( surfaceST.string().empty() )
		{
			surfaceST = uniqueHandle( network, "curves.surface_st" );
			network->addShader( surfaceST, new Shader( "ND_geompropvalue_vector2", type, { { "geomprop", new StringData( "surface_st" ) } } ) );
		}
		return { surfaceST, InternedString() };
	};

	const auto &inputs = texcoordInputs();
	const vector<std::pair<InternedString, ConstShaderPtr>> shaders( network->shaders().begin(), network->shaders().end() );
	for( const auto &[handle, shader] : shaders )
	{
		if( isDefaultTexcoordNode( shader.get() ) )
		{
			if( shader->getName() == "ND_texcoord_vector2" )
			{
				network->setShader( handle, new Shader( "ND_geompropvalue_vector2", shader->getType(), { { "geomprop", new StringData( "surface_st" ) } } ) );
			}
			else
			{
				network->setShader( handle, new Shader( "ND_convert_vector2_vector3", shader->getType() ) );
				network->addConnection( { surfaceSTOutput( shader->getType() ), { handle, g_inParameterName } } );
			}
			continue;
		}
		auto it = inputs.find( shader->getName() );
		if( it == inputs.end() )
		{
			continue;
		}
		for( const string &input : it->second )
		{
			if( !network->input( { handle, input } ) )
			{
				network->addConnection( { surfaceSTOutput( shader->getType() ), { handle, input } } );
			}
		}
	}
}

// Inputs MaterialX added that MoonRay's classes don't have, with the default
// they behave as.
struct MissingInput
{
	const char *shaderPrefix;
	const char *name;
	int defaultValue;
};

const MissingInput g_missingInputs[] = {
	// MaterialX 1.39's worley noise `style` : MoonRay's is always "Distance".
	{ "ND_worleynoise", "style", 0 },
};

void removeMissingInputs( ShaderNetwork *network )
{
	vector<InternedString> handles;
	for( const auto &[handle, shader] : network->shaders() )
	{
		handles.push_back( handle );
	}
	for( const auto &handle : handles )
	{
		for( const auto &missing : g_missingInputs )
		{
			const Shader *shader = network->getShader( handle );
			if( !boost::starts_with( shader->getName(), missing.shaderPrefix ) )
			{
				continue;
			}
			const Data *value = shader->parametersData()->member<Data>( missing.name );
			const bool connected = (bool)network->input( { handle, missing.name } );
			if( !value && !connected )
			{
				continue;
			}
			if( connected || (int)floatValue( value, missing.defaultValue ) != missing.defaultValue )
			{
				msg( Msg::Warning, g_context, fmt::format( "\"{}\" : MoonRay's {} has no \"{}\" input, ignoring it", handle.string(), shader->getName(), missing.name ) );
			}
			if( connected )
			{
				network->removeConnection( { network->input( { handle, missing.name } ), { handle, missing.name } } );
			}
			ShaderPtr copy = shader->copy();
			copy->parameters().erase( missing.name );
			network->setShader( handle, std::move( copy ) );
		}
	}
}

//////////////////////////////////////////////////////////////////////////
// Sheen
//////////////////////////////////////////////////////////////////////////

// Float arithmetic on values and connections : constants are folded, and a
// connected operand gets a MaterialX node. `T` is a struct of a `value` and
// the `source` it is connected to.
template<typename T>
class FloatExpression
{

	public :

		FloatExpression( ShaderNetwork *network, const string &handleBase, const string &type )
			:	m_network( network ), m_handleBase( handleBase ), m_type( type )
		{
		}

		T constant( float f ) const
		{
			return { new FloatData( f ), {} };
		}

		T add( const T &a, const T &b ) { return binary( "add", a, b, []( float x, float y ) { return x + y; } ); }
		T subtract( const T &a, const T &b ) { return binary( "subtract", a, b, []( float x, float y ) { return x - y; } ); }
		T multiply( const T &a, const T &b )
		{
			if( isOne( a ) || isOne( b ) )
			{
				return isOne( a ) ? b : a;
			}
			return binary( "multiply", a, b, []( float x, float y ) { return x * y; } );
		}
		T divide( const T &a, const T &b ) { return binary( "divide", a, b, []( float x, float y ) { return y != 0.0f ? x / y : 0.0f; } ); }
		T max( const T &a, const T &b ) { return binary( "max", a, b, []( float x, float y ) { return std::max( x, y ); } ); }
		T min( const T &a, const T &b ) { return binary( "min", a, b, []( float x, float y ) { return std::min( x, y ); } ); }

		T clamp( const T &a, float low, float high )
		{
			return min( max( a, constant( low ) ), constant( high ) );
		}

		// c[0] + c[1] x + c[2] x^2 + ...
		T polynomial( const T &x, const vector<float> &c )
		{
			T result = constant( c.back() );
			for( auto it = c.rbegin() + 1; it != c.rend(); ++it )
			{
				result = add( multiply( result, x ), constant( *it ) );
			}
			return result;
		}

	private :

		static bool isOne( const T &a )
		{
			return !a.source && floatValue( a.value.get() ) == 1.0f;
		}

		template<typename F>
		T binary( const char *op, const T &a, const T &b, F f )
		{
			if( !a.source && !b.source )
			{
				return constant( f( floatValue( a.value.get() ), floatValue( b.value.get() ) ) );
			}
			const InternedString handle = uniqueHandle( m_network, fmt::format( "{}.{}", m_handleBase, op ) );
			ShaderPtr shader = new Shader( fmt::format( "ND_{}_float", op ), m_type );
			const T *operands[2] = { &a, &b };
			const char *names[2] = { "in1", "in2" };
			for( int i = 0; i < 2; ++i )
			{
				if( !operands[i]->source )
				{
					shader->parameters()[names[i]] = new FloatData( floatValue( operands[i]->value.get() ) );
				}
			}
			m_network->addShader( handle, std::move( shader ) );
			for( int i = 0; i < 2; ++i )
			{
				if( operands[i]->source )
				{
					m_network->addConnection( { operands[i]->source, { handle, names[i] } } );
				}
			}
			return { nullptr, { handle, InternedString() } };
		}

		ShaderNetwork *m_network;
		const string m_handleBase;
		const string m_type;

};

// Dwa's fuzz is a velvet lobe, sin(theta_h)^(1/roughness), broader than
// MaterialX's sheens : passed through, it reflects about 2x the light of
// `sheen_bsdf`'s Conty-Kulla mode (standard_surface's sheen) and 10x its Zeltner
// mode (OpenPBR's fuzz) at roughness 0.3. `sheenToFuzz()` picks the fuzz
// roughness and weight that best match each mode's directional albedo, so the
// sheen reflects about the right light and hides the right part of the base.
// The lobe shapes still differ. Fitted by `checks/moonray_sheen_fit.py` (the
// coefficients below) : albedo RMS error 0.016-0.03 for Conty-Kulla from
// roughness 0.15 (0.13-0.40 passed through; below 0.15 its grazing albedo of
// one is out of the velvet's reach) and 0.003-0.03 for Zeltner (0.15-0.39).
struct SheenFit
{
	// fuzz_roughness = t ( a + b t ), t = max( roughness - start, 0 ).
	float start, a, b;
	// The factor on the fuzz weight : a polynomial in the roughness.
	vector<float> weight;
};

const SheenFit g_contyKullaSheen = { 0.07f, 0.6636f, 0.0108f, { 0.8456f, 0.0135f, -1.7805f, 1.4281f } };
const SheenFit g_zeltnerSheen = { 0.37f, 0.1973f, 2.2076f, { -0.1466f, 3.5163f, -4.8371f, 2.1308f } };

// MoonRay's velvet normalisation steps every 0.05 of roughness
// (`BsdfFabricVelvet_precomputedNormalizationTable`); the fit assumes it
// interpolated between the steps. The factor that undoes the step, for a lobe
// roughness of 0.05 + `fuzzRoughness`, as DwaBaseMaterial makes it.
float velvetStepCompensation( float fuzzRoughness )
{
	static const float g_table[20] = {
		0.20789f, 0.43665f, 0.62931f, 0.78663f, 0.91573f, 1.02585f, 1.10919f, 1.18676f, 1.25177f, 1.30365f,
		1.35732f, 1.39961f, 1.43324f, 1.48466f, 1.50755f, 1.53596f, 1.56253f, 1.58541f, 1.60406f, 1.62693f
	};
	const float x = std::clamp( 0.05f + fuzzRoughness, 0.05f, 1.0f ) * 20.0f - 1.0f;
	const int i = std::clamp( (int)floor( x ), 0, 19 );
	const float interpolated = i < 19 ? g_table[i] + ( x - i ) * ( g_table[i + 1] - g_table[i] ) : g_table[19];
	return g_table[i] / interpolated;
}

// The fuzz weight and roughness for a `sheen_bsdf` of `mode`, its weight and
// roughness as values or connections. Connected inputs get MaterialX nodes
// named after `handleBase`; a connected roughness skips the step compensation.
template<typename T>
std::pair<T, T> sheenToFuzz( ShaderNetwork *network, const string &handleBase, const string &type, const string &mode, const T &weight, const T &roughness )
{
	const SheenFit &fit = mode == "zeltner" ? g_zeltnerSheen : g_contyKullaSheen;
	FloatExpression<T> e( network, handleBase, type );
	const T r = e.clamp( roughness, 0.0f, 1.0f );
	const T t = e.max( e.subtract( r, e.constant( fit.start ) ), e.constant( 0.0f ) );
	const T fuzzRoughness = e.min( e.multiply( t, e.add( e.constant( fit.a ), e.multiply( e.constant( fit.b ), t ) ) ), e.constant( 0.95f ) );
	T factor = e.clamp( e.polynomial( r, fit.weight ), 0.0f, 1.0f );
	if( !fuzzRoughness.source )
	{
		factor = e.multiply( factor, e.constant( velvetStepCompensation( floatValue( fuzzRoughness.value.get() ) ) ) );
	}
	return { e.multiply( weight, factor ), fuzzRoughness };
}

//////////////////////////////////////////////////////////////////////////
// Surfaces
//////////////////////////////////////////////////////////////////////////

// Input names of a MaterialX surface model, for the DwaBaseMaterial inputs
// they map to.
struct SurfaceModel
{
	const char *baseWeight;
	const char *baseColor;
	const char *diffuseRoughness;
	const char *metalness;
	const char *specularWeight;
	const char *specularColor;
	const char *specularRoughness;
	const char *specularIOR;
	const char *specularAnisotropy;
	const char *transmissionWeight;
	const char *transmissionColor;
	const char *coatWeight;
	const char *coatRoughness;
	const char *coatIOR;
	const char *coatNormal;
	const char *fuzzWeight;
	const char *fuzzColor;
	const char *fuzzRoughness;
	const char *emissionWeight;
	const char *emissionColor;
	const char *opacity;
	const char *thinWalled;
	const char *normal;
	// Inputs DwaBaseMaterial has no equivalent for. A warning lists those
	// that are connected or not at their default.
	vector<const char *> unsupported;
	// The nodedef's defaults, for the inputs above.
	CompoundDataPtr defaults;
	// Subsurface : the weight, the albedo, and the scattering distance as a
	// colour times a length (standard_surface's radius times scale, OpenPBR's
	// radius scale times radius).
	const char *subsurfaceWeight;
	const char *subsurfaceColor;
	const char *subsurfaceRadiusColor;
	const char *subsurfaceRadiusLength;
	// The `mode` of the model's `sheen_bsdf`.
	const char *sheenMode;
	// OpenPBR's `coat_darkening`, none in standard_surface.
	const char *coatDarkening = nullptr;
};

CompoundDataPtr defaults( std::initializer_list<std::pair<const char *, DataPtr>> values )
{
	CompoundDataPtr result = new CompoundData;
	for( const auto &[name, value] : values )
	{
		result->writable()[name] = value;
	}
	return result;
}

const SurfaceModel &standardSurface()
{
	static const SurfaceModel g_model = {
		"base", "base_color", "diffuse_roughness", "metalness",
		"specular", "specular_color", "specular_roughness", "specular_IOR", "specular_anisotropy",
		"transmission", "transmission_color",
		"coat", "coat_roughness", "coat_IOR", "coat_normal",
		"sheen", "sheen_color", "sheen_roughness",
		"emission", "emission_color",
		"opacity", "thin_walled", "normal",
		{
			"specular_rotation", "transmission_depth", "transmission_scatter", "transmission_scatter_anisotropy",
			"transmission_dispersion", "transmission_extra_roughness", "subsurface_anisotropy", "coat_color", "coat_anisotropy",
			"coat_rotation", "coat_affect_color", "coat_affect_roughness", "thin_film_thickness", "tangent"
		},
		// ND_standard_surface_surfaceshader (1.0.1)
		defaults( {
			{ "base", new FloatData( 1.0f ) }, { "base_color", new Color3fData( Color3f( 0.8f ) ) },
			{ "diffuse_roughness", new FloatData( 0.0f ) }, { "metalness", new FloatData( 0.0f ) },
			{ "specular", new FloatData( 1.0f ) }, { "specular_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "specular_roughness", new FloatData( 0.2f ) }, { "specular_IOR", new FloatData( 1.5f ) },
			{ "specular_anisotropy", new FloatData( 0.0f ) }, { "specular_rotation", new FloatData( 0.0f ) },
			{ "transmission", new FloatData( 0.0f ) }, { "transmission_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "transmission_depth", new FloatData( 0.0f ) }, { "transmission_scatter", new Color3fData( Color3f( 0.0f ) ) },
			{ "transmission_scatter_anisotropy", new FloatData( 0.0f ) }, { "transmission_dispersion", new FloatData( 0.0f ) },
			{ "transmission_extra_roughness", new FloatData( 0.0f ) }, { "subsurface", new FloatData( 0.0f ) },
			{ "subsurface_color", new Color3fData( Color3f( 1.0f ) ) }, { "subsurface_radius", new Color3fData( Color3f( 1.0f ) ) },
			{ "subsurface_scale", new FloatData( 1.0f ) }, { "subsurface_anisotropy", new FloatData( 0.0f ) },
			{ "sheen", new FloatData( 0.0f ) }, { "sheen_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "sheen_roughness", new FloatData( 0.3f ) },
			{ "coat", new FloatData( 0.0f ) }, { "coat_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "coat_roughness", new FloatData( 0.1f ) }, { "coat_anisotropy", new FloatData( 0.0f ) },
			{ "coat_rotation", new FloatData( 0.0f ) }, { "coat_IOR", new FloatData( 1.5f ) },
			{ "coat_affect_color", new FloatData( 0.0f ) }, { "coat_affect_roughness", new FloatData( 0.0f ) },
			{ "thin_film_thickness", new FloatData( 0.0f ) },
			{ "emission", new FloatData( 0.0f ) }, { "emission_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "opacity", new Color3fData( Color3f( 1.0f ) ) }, { "thin_walled", new BoolData( false ) },
		} ),
		"subsurface", "subsurface_color", "subsurface_radius", "subsurface_scale",
		"conty_kulla"
	};
	return g_model;
}

const SurfaceModel &openPBRSurface()
{
	static const SurfaceModel g_model = {
		"base_weight", "base_color", "base_diffuse_roughness", "base_metalness",
		"specular_weight", "specular_color", "specular_roughness", "specular_ior", "specular_roughness_anisotropy",
		"transmission_weight", "transmission_color",
		"coat_weight", "coat_roughness", "coat_ior", "geometry_coat_normal",
		"fuzz_weight", "fuzz_color", "fuzz_roughness",
		"emission_luminance", "emission_color",
		"geometry_opacity", "geometry_thin_walled", "geometry_normal",
		{
			"transmission_depth", "transmission_scatter", "transmission_scatter_anisotropy", "transmission_dispersion_scale",
			"subsurface_scatter_anisotropy", "coat_color", "coat_roughness_anisotropy", "thin_film_weight",
			"geometry_tangent", "geometry_coat_tangent"
		},
		// ND_open_pbr_surface_surfaceshader (1.1)
		defaults( {
			{ "base_weight", new FloatData( 1.0f ) }, { "base_color", new Color3fData( Color3f( 0.8f ) ) },
			{ "base_diffuse_roughness", new FloatData( 0.0f ) }, { "base_metalness", new FloatData( 0.0f ) },
			{ "specular_weight", new FloatData( 1.0f ) }, { "specular_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "specular_roughness", new FloatData( 0.3f ) }, { "specular_ior", new FloatData( 1.5f ) },
			{ "specular_roughness_anisotropy", new FloatData( 0.0f ) },
			{ "transmission_weight", new FloatData( 0.0f ) }, { "transmission_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "transmission_depth", new FloatData( 0.0f ) }, { "transmission_scatter", new Color3fData( Color3f( 0.0f ) ) },
			{ "transmission_scatter_anisotropy", new FloatData( 0.0f ) }, { "transmission_dispersion_scale", new FloatData( 0.0f ) },
			{ "subsurface_weight", new FloatData( 0.0f ) }, { "subsurface_color", new Color3fData( Color3f( 0.8f ) ) },
			{ "subsurface_radius", new FloatData( 1.0f ) }, { "subsurface_radius_scale", new Color3fData( Color3f( 1.0f, 0.5f, 0.25f ) ) },
			{ "subsurface_scatter_anisotropy", new FloatData( 0.0f ) },
			{ "fuzz_weight", new FloatData( 0.0f ) }, { "fuzz_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "fuzz_roughness", new FloatData( 0.5f ) },
			{ "coat_weight", new FloatData( 0.0f ) }, { "coat_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "coat_roughness", new FloatData( 0.0f ) }, { "coat_roughness_anisotropy", new FloatData( 0.0f ) },
			{ "coat_ior", new FloatData( 1.6f ) }, { "coat_darkening", new FloatData( 1.0f ) },
			{ "thin_film_weight", new FloatData( 0.0f ) },
			{ "emission_luminance", new FloatData( 0.0f ) }, { "emission_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "geometry_opacity", new FloatData( 1.0f ) }, { "geometry_thin_walled", new BoolData( false ) },
		} ),
		"subsurface_weight", "subsurface_color", "subsurface_radius_scale", "subsurface_radius",
		"zeltner", "coat_darkening"
	};
	return g_model;
}

const SurfaceModel *surfaceModel( const string &shaderName )
{
	if( shaderName == "ND_standard_surface_surfaceshader" )
	{
		return &standardSurface();
	}
	if( shaderName == "ND_open_pbr_surface_surfaceshader" )
	{
		return &openPBRSurface();
	}
	return nullptr;
}

// Replaces a surface model shader with a DwaBaseMaterial. MoonRay multiplies a
// bound Float or Rgb input by its value, but the shader network conversion sets
// that value to one, so products with a connected factor get a multiply node.
class SurfaceConverter
{

	public :

		SurfaceConverter( ShaderNetwork *network, const InternedString &handle, const SurfaceModel &model )
			:	m_network( network ), m_handle( handle ), m_model( model ), m_shader( network->getShader( handle ) ),
				m_material( new Shader( "DwaBaseMaterial", m_shader->getType() ) )
		{
			for( const auto &c : network->inputConnections( handle ) )
			{
				m_inputs[c.destination.name] = c.source;
			}
		}

		void convert()
		{
			const SurfaceModel &m = m_model;

			m_material->parameters()["bssrdf"] = new IntData( 2 ); // Random walk.
			subsurface();
			copyFloat( "diffuse_roughness", m.diffuseRoughness );
			copyFloat( "metallic", m.metalness );
			product( "metallic_color", m.baseWeight, m.baseColor );
			// Both models use `specular_color` twice : the metal's edge colour, and a
			// tint on the dielectric reflection alone (not its transmission).
			copyColor( "metallic_edge_color", m.specularColor );
			copyColor( "specular_tint", m.specularColor );
			copyFloat( "specular", m.specularWeight );
			copyFloat( "roughness", m.specularRoughness );
			copyFloat( "refractive_index", m.specularIOR );
			copyFloat( "anisotropy", m.specularAnisotropy );
			copyFloat( "transmission", m.transmissionWeight );
			copyColor( "transmission_color", m.transmissionColor );
			if( show( "show_clearcoat", m.coatWeight ) )
			{
				copyFloat( "clearcoat", m.coatWeight );
				copyFloat( "clearcoat_roughness", m.coatRoughness );
				copyFloat( "clearcoat_refractive_index", m.coatIOR );
				normal( "independent_clearcoat_normal", m.coatNormal, "use_independent_clearcoat_normal" );
			}
			if( show( "show_fuzz", m.fuzzWeight ) )
			{
				const auto [weight, roughness] = sheenToFuzz(
					m_network, m_handle.string() + ".fuzz", m_shader->getType(), m.sheenMode,
					term( m.fuzzWeight ), term( m.fuzzRoughness )
				);
				assign( "fuzz", weight );
				copyColor( "fuzz_albedo", m.fuzzColor );
				assign( "fuzz_roughness", roughness );
			}
			if( show( "show_emission", m.emissionWeight ) )
			{
				product( "emission", m.emissionWeight, m.emissionColor );
			}
			copyFloat( "presence", m.opacity );
			if( !connected( m.thinWalled ) )
			{
				m_material->parameters()["thin_geometry"] = new BoolData( floatValue( value( m.thinWalled ) ) != 0.0f );
			}
			normal( "input_normal", m.normal, nullptr );
			coatDarkening();

			warnUnsupported();

			for( const auto &[destination, source] : m_inputs )
			{
				m_network->removeConnection( { source, { m_handle, destination } } );
			}
			m_network->setShader( m_handle, m_material->copy() );
			for( const auto &c : m_connections )
			{
				m_network->addConnection( c );
			}
		}

	private :

		ShaderNetwork::Parameter source( const char *name ) const
		{
			auto it = m_inputs.find( name );
			return it != m_inputs.end() ? it->second : ShaderNetwork::Parameter();
		}

		bool connected( const char *name ) const
		{
			return (bool)source( name );
		}

		const Data *value( const char *name ) const
		{
			if( const Data *d = m_shader->parametersData()->member<Data>( name ) )
			{
				return d;
			}
			return m_model.defaults->member<Data>( name );
		}

		void connect( const ShaderNetwork::Parameter &source, const char *destination )
		{
			m_connections.push_back( { source, { m_handle, destination } } );
		}

		void copyFloat( const char *destination, const char *name )
		{
			if( auto s = source( name ) )
			{
				connect( s, destination );
			}
			else
			{
				m_material->parameters()[destination] = new FloatData( floatValue( value( name ) ) );
			}
		}

		void copyColor( const char *destination, const char *name )
		{
			if( auto s = source( name ) )
			{
				connect( s, destination );
			}
			else
			{
				m_material->parameters()[destination] = new Color3fData( colorValue( value( name ) ) );
			}
		}

		bool show( const char *destination, const char *weight )
		{
			const bool result = connected( weight ) || floatValue( value( weight ) ) > 0.0f;
			m_material->parameters()[destination] = new BoolData( result );
			return result;
		}

		// `destination` = `weight` * `color`.
		void product( const char *destination, const char *weight, const char *color )
		{
			const ShaderNetwork::Parameter weightSource = source( weight );
			const ShaderNetwork::Parameter colorSource = source( color );
			const float w = floatValue( value( weight ) );
			const Color3f c = colorValue( value( color ) );
			if( !weightSource && !colorSource )
			{
				m_material->parameters()[destination] = new Color3fData( c * w );
				return;
			}
			if( !weightSource && w == 1.0f )
			{
				connect( colorSource, destination );
				return;
			}

			ShaderPtr multiply = new Shader( "ND_multiply_color3FA", m_shader->getType() );
			const InternedString handle = uniqueHandle( m_network, fmt::format( "{}.{}", m_handle.string(), destination ) );
			if( !colorSource )
			{
				multiply->parameters()["in1"] = new Color3fData( c );
			}
			if( !weightSource )
			{
				multiply->parameters()["in2"] = new FloatData( w );
			}
			m_network->addShader( handle, std::move( multiply ) );
			if( colorSource )
			{
				m_network->addConnection( { colorSource, { handle, "in1" } } );
			}
			if( weightSource )
			{
				m_network->addConnection( { weightSource, { handle, "in2" } } );
			}
			connect( { handle, InternedString() }, destination );
		}

		// MaterialX normals are vectors, but DwaBaseMaterial takes a NormalMap
		// object. RgbToNormalMap passes a vector through as the normal.
		void normal( const char *destination, const char *name, const char *enable )
		{
			const ShaderNetwork::Parameter s = source( name );
			if( !s )
			{
				return;
			}
			const InternedString handle = uniqueHandle( m_network, fmt::format( "{}.{}", m_handle.string(), destination ) );
			m_network->addShader( handle, new Shader( "RgbToNormalMap", m_shader->getType() ) );
			m_network->addConnection( { s, { handle, "input" } } );
			connect( { handle, InternedString() }, destination );
			if( enable )
			{
				m_material->parameters()[enable] = new BoolData( true );
			}
		}

		// A value, or the output it is connected to.
		struct Term
		{
			ConstDataPtr value;
			ShaderNetwork::Parameter source;
		};

		Term term( const char *name ) const
		{
			if( auto s = source( name ) )
			{
				return { nullptr, s };
			}
			return { value( name ), {} };
		}

		InternedString addNode( const string &className, const string &suffix )
		{
			const InternedString handle = uniqueHandle( m_network, fmt::format( "{}.{}", m_handle.string(), suffix ) );
			m_network->addShader( handle, new Shader( className, m_shader->getType() ) );
			return handle;
		}

		void setNodeInput( const InternedString &handle, const char *name, const Term &t )
		{
			if( t.source )
			{
				m_network->addConnection( { t.source, { handle, name } } );
			}
			else
			{
				ShaderPtr shader = m_network->getShader( handle )->copy();
				shader->parameters()[name] = t.value->copy();
				m_network->setShader( handle, std::move( shader ) );
			}
		}

		void assign( const char *destination, const Term &t )
		{
			if( t.source )
			{
				connect( t.source, destination );
			}
			else
			{
				m_material->parameters()[destination] = t.value->copy();
			}
		}

		Term colorTimesFloat( const Term &color, const Term &f, const string &suffix )
		{
			if( !color.source && !f.source )
			{
				return { new Color3fData( colorValue( color.value.get() ) * floatValue( f.value.get() ) ), {} };
			}
			if( !f.source && floatValue( f.value.get() ) == 1.0f )
			{
				return color;
			}
			const InternedString handle = addNode( "ND_multiply_color3FA", suffix );
			setNodeInput( handle, "in1", color.source ? color : Term{ new Color3fData( colorValue( color.value.get() ) ), {} } );
			setNodeInput( handle, "in2", f.source ? f : Term{ new FloatData( floatValue( f.value.get() ) ), {} } );
			return { nullptr, { handle, InternedString() } };
		}

		Term floatTimesFloat( const Term &a, const Term &b, const string &suffix )
		{
			if( !a.source && !b.source )
			{
				return { new FloatData( floatValue( a.value.get() ) * floatValue( b.value.get() ) ), {} };
			}
			if( !b.source && floatValue( b.value.get() ) == 1.0f )
			{
				return a;
			}
			if( !a.source && floatValue( a.value.get() ) == 1.0f )
			{
				return b;
			}
			const InternedString handle = addNode( "ND_multiply_float", suffix );
			setNodeInput( handle, "in1", a.source ? a : Term{ new FloatData( floatValue( a.value.get() ) ), {} } );
			setNodeInput( handle, "in2", b.source ? b : Term{ new FloatData( floatValue( b.value.get() ) ), {} } );
			return { nullptr, { handle, InternedString() } };
		}

		// `bg` * ( 1 - `mix` ) + `fg` * `mix`.
		Term mixColor( const Term &fg, const Term &bg, const Term &mix, const string &suffix )
		{
			if( !mix.source && floatValue( mix.value.get() ) <= 0.0f )
			{
				return bg;
			}
			if( !mix.source && floatValue( mix.value.get() ) >= 1.0f )
			{
				return fg;
			}
			if( !fg.source && !bg.source && !mix.source )
			{
				const float t = floatValue( mix.value.get() );
				return { new Color3fData( colorValue( bg.value.get() ) * ( 1.0f - t ) + colorValue( fg.value.get() ) * t ), {} };
			}
			const InternedString handle = addNode( "ND_mix_color3", suffix );
			setNodeInput( handle, "fg", fg.source ? fg : Term{ new Color3fData( colorValue( fg.value.get() ) ), {} } );
			setNodeInput( handle, "bg", bg.source ? bg : Term{ new Color3fData( colorValue( bg.value.get() ) ), {} } );
			setNodeInput( handle, "mix", mix.source ? mix : Term{ new FloatData( floatValue( mix.value.get() ) ), {} } );
			return { nullptr, { handle, InternedString() } };
		}

		// `a` `op` `b` per channel, for "multiply", "subtract" and "divide" :
		// folded when both are values, else a MaterialX node.
		Term colorOp( const string &op, const Term &a, const Term &b, const string &suffix )
		{
			if( !a.source && !b.source )
			{
				const Color3f x = colorValue( a.value.get() );
				const Color3f y = colorValue( b.value.get() );
				Color3f r;
				for( int i = 0; i < 3; ++i )
				{
					r[i] = op == "multiply" ? x[i] * y[i] : op == "subtract" ? x[i] - y[i] : ( y[i] != 0.0f ? x[i] / y[i] : 0.0f );
				}
				return { new Color3fData( r ), {} };
			}
			if( op == "multiply" )
			{
				for( const auto &[x, y] : { std::make_pair( &a, &b ), std::make_pair( &b, &a ) } )
				{
					if( !x->source && colorValue( x->value.get() ) == Color3f( 1.0f ) )
					{
						return *y;
					}
				}
			}
			const InternedString handle = addNode( "ND_" + op + "_color3", suffix );
			for( const auto &[name, t] : { std::make_pair( "in1", &a ), std::make_pair( "in2", &b ) } )
			{
				setNodeInput( handle, name, t->source ? *t : Term{ new Color3fData( colorValue( t->value.get() ) ), {} } );
			}
			return { nullptr, { handle, InternedString() } };
		}

		// What `destination` was given : a value or a connection.
		Term assigned( const char *destination ) const
		{
			for( const auto &c : m_connections )
			{
				if( c.destination.name == destination )
				{
					return { nullptr, c.source };
				}
			}
			return { m_material->parametersData()->member<Data>( destination ), {} };
		}

		void reassign( const char *destination, const Term &t )
		{
			m_connections.erase(
				std::remove_if(
					m_connections.begin(), m_connections.end(),
					[destination]( const ShaderNetwork::Connection &c ) { return c.destination.name == destination; }
				),
				m_connections.end()
			);
			m_material->parameters().erase( destination );
			assign( destination, t );
		}

		// OpenPBR darkens the base under a coat by the light the coat reflects
		// back into it : the base is multiplied by `( 1 - K ) / ( 1 - E K )`, K
		// being the coat's internal reflectance and E the base's albedo, estimated
		// as in MaterialX's graph, and mixed in by `coat_weight * coat_darkening`.
		// DwaBaseMaterial's clearcoat only takes its Fresnel off the base (as
		// `coat_darkening` 0 does), so the colours of everything under it are
		// multiplied by that factor : the diffuse or subsurface, the metal, the
		// dielectric reflection and the transmission. Fuzz and emission aren't
		// darkened, as in OpenPBR.
		void coatDarkening()
		{
			const SurfaceModel &m = m_model;
			if( !m.coatDarkening )
			{
				return;
			}
			const Term amount = floatTimesFloat( term( m.coatWeight ), term( m.coatDarkening ), "coatDarkeningAmount" );
			if( !amount.source && floatValue( amount.value.get() ) <= 0.0f )
			{
				return;
			}

			// K = 1 - ( 1 - F0 ) / ior^2, F0 = ( ( ior - 1 ) / ( ior + 1 ) )^2.
			FloatExpression<Term> e( m_network, m_handle.string() + ".coatDarkening", m_shader->getType() );
			const Term one = e.constant( 1.0f );
			const Term ior = term( m.coatIOR );
			const Term f0Root = e.divide( e.subtract( ior, one ), e.add( ior, one ) );
			const Term k = e.subtract( one, e.divide( e.subtract( one, e.multiply( f0Root, f0Root ) ), e.multiply( ior, ior ) ) );

			// E : the metal's `base_color * specular_weight`, mixed by the metalness
			// with the dielectric's base or subsurface colour.
			const Term metal = colorTimesFloat( term( m.baseColor ), term( m.specularWeight ), "coatDarkeningMetal" );
			const Term dielectric = mixColor( term( m.subsurfaceColor ), term( m.baseColor ), term( m.subsurfaceWeight ), "coatDarkeningDielectric" );
			const Term albedo = mixColor( metal, dielectric, term( m.metalness ), "coatDarkeningAlbedo" );

			const Term white = { new Color3fData( Color3f( 1.0f ) ), {} };
			const Term denominator = colorOp( "subtract", white, colorTimesFloat( albedo, k, "coatDarkeningEK" ), "coatDarkeningDenominator" );
			const Term darkening = colorTimesFloat(
				colorOp( "divide", white, denominator, "coatDarkeningReciprocal" ), e.subtract( one, k ), "coatDarkeningFactor"
			);
			const Term factor = mixColor( darkening, white, amount, "coatDarkeningMix" );

			for( const char *destination : { "albedo", "metallic_color", "metallic_edge_color", "specular_tint", "transmission_color" } )
			{
				reassign( destination, colorOp( "multiply", assigned( destination ), factor, fmt::format( "coatDarkening.{}", destination ) ) );
			}
		}

		// DwaBaseMaterial's subsurface replaces its diffuse : `albedo` is then the
		// subsurface's, and the scattering distance is `scattering_color` (at
		// most one) times `scattering_radius`, per channel. MaterialX layers the
		// subsurface under part of the diffuse instead; a partial weight here mixes
		// the two albedos and scales the scattering distance by the weight, which
		// is how Dwa blends a diffuse and a subsurface material. Exact at weights
		// of 0 and 1. Random walk, as Arnold and Cycles use.
		void subsurface()
		{
			const SurfaceModel &m = m_model;
			const Term diffuse = colorTimesFloat( term( m.baseColor ), term( m.baseWeight ), "albedo" );
			const Term weight = term( m.subsurfaceWeight );
			if( !weight.source && floatValue( weight.value.get() ) <= 0.0f )
			{
				assign( "albedo", diffuse );
				return;
			}

			const Term color = term( m.subsurfaceColor );
			if( !weight.source && floatValue( weight.value.get() ) >= 1.0f )
			{
				assign( "albedo", color );
			}
			else
			{
				assign( "albedo", mixColor( color, diffuse, weight, "subsurfaceAlbedo" ) );
			}

			Term radiusColor = term( m.subsurfaceRadiusColor );
			Term radiusLength = term( m.subsurfaceRadiusLength );
			if( !radiusColor.source )
			{
				// Normalise the colour, which Dwa clamps to one.
				const Color3f c = colorValue( radiusColor.value.get() );
				const float maxC = std::max( { c[0], c[1], c[2], 0.0f } );
				radiusColor = { new Color3fData( maxC > 0.0f ? c / maxC : Color3f( 0.0f ) ), {} };
				radiusLength = floatTimesFloat( radiusLength, { new FloatData( maxC ), {} }, "subsurfaceRadius" );
			}
			assign( "scattering_color", radiusColor );
			assign( "scattering_radius", floatTimesFloat( radiusLength, weight, "subsurfaceRadiusWeight" ) );
		}

		void warnUnsupported() const
		{
			vector<string> names;
			for( const char *name : m_model.unsupported )
			{
				const Data *d = m_shader->parametersData()->member<Data>( name );
				const Data *defaultValue = m_model.defaults->member<Data>( name );
				// Inputs without a default (geometric ones such as `tangent`) only
				// count when connected.
				const bool differs = d && defaultValue && (
					runTimeCast<const Color3fData>( defaultValue ) ? colorValue( d ) != colorValue( defaultValue ) : floatValue( d ) != floatValue( defaultValue )
				);
				if( connected( name ) || differs )
				{
					names.push_back( name );
				}
			}
			if( names.size() )
			{
				msg(
					Msg::Warning, g_context,
					fmt::format(
						"\"{}\" ({}) : MoonRay's DwaBaseMaterial has no equivalent for {}, ignoring them",
						m_handle.string(), m_shader->getName(), boost::algorithm::join( names, ", " )
					)
				);
			}
		}

		ShaderNetwork *m_network;
		const InternedString m_handle;
		const SurfaceModel &m_model;
		ConstShaderPtr m_shader;
		ShaderPtr m_material;
		std::map<InternedString, ShaderNetwork::Parameter> m_inputs;
		vector<ShaderNetwork::Connection> m_connections;

};

//////////////////////////////////////////////////////////////////////////
// BSDF graphs
//////////////////////////////////////////////////////////////////////////

// A DwaBaseMaterial input : a value, or the output it is connected to.
struct Input
{
	ConstDataPtr value;
	ShaderNetwork::Parameter source;
};

// A BSDF graph, flattened : a null closure, a set of DwaBaseMaterial inputs, or
// a blend of two of them, as DwaLayerMaterial does.
struct Closure;
using ClosurePtr = std::shared_ptr<const Closure>;

struct Closure
{
	enum class Type { Null, Leaf, Blend };
	Type type = Type::Null;

	// Leaf : the DwaBaseMaterial inputs, and the lobes they use.
	std::map<string, Input> params;
	bool diffuse = false;
	bool specular = false;
	bool metal = false;
	bool transmission = false;
	bool coat = false;
	bool fuzz = false;
	// A `chiang_hair_bsdf` : `params` are HairMaterial_v3 inputs.
	bool hair = false;

	// Blend : `a` weighted by `mask`, `b` by one minus `mask`.
	ClosurePtr a;
	ClosurePtr b;
	Input mask;

	bool opaque() const { return diffuse || metal || transmission || hair; }
};

const ClosurePtr g_nullClosure = std::make_shared<Closure>();

const char *g_specularInputs[] = { "specular", "roughness", "refractive_index" };

// MaterialX's `chiang_hair_bsdf` takes, for each lobe, the longitudinal variance
// and the azimuthal scale, which `chiang_hair_roughness` computes from the
// artist-facing roughnesses with these functions (Chiang et al. 2016, equations
// 7 and 8). MoonRay's HairMaterial_v3 takes the artist-facing roughnesses, and
// applies the same functions (`HairUtil::longitudinalVar()` and
// `azimuthalVar()`, which includes the sqrt(pi/8) that MaterialX applies in the
// BSDF).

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

// The factor in `chiang_hair_absorption_from_color` (Chiang et al. 2016, equation 9),
// which gives the absorption for a colour C as ( log( C ) / factor )^2. MoonRay's
// `HairUtil::computeAbsorptionCoefficients()` converts its hair colour the same way.
float hairColorFactor( float azimuthalRoughness )
{
	const float b = azimuthalRoughness;
	const float b2 = b * b;
	const float b4 = b2 * b2;
	return 5.969f - 0.215f * b + 2.532f * b2 - 10.73f * b2 * b + 5.574f * b4 + 0.245f * b4 * b;
}

// The colour that MoonRay converts to `absorption` : exp( -sqrt( absorption ) * factor ).
Color3f hairColorFromAbsorption( const Color3f &absorption, float factor )
{
	Color3f result;
	for( int i = 0; i < 3; ++i )
	{
		result[i] = std::exp( -std::sqrt( std::max( absorption[i], 0.0f ) ) * factor );
	}
	return result;
}
const char *g_coatInputs[] = { "clearcoat", "clearcoat_roughness", "clearcoat_refractive_index" };
const char *g_fuzzInputs[] = { "show_fuzz", "fuzz", "fuzz_albedo", "fuzz_roughness" };

// Translates a MaterialX BSDF graph (`ND_surface`) to Dwa materials. MoonRay's
// Dwa materials blend their inputs rather than their lobes, so this is an
// approximation : a `mix_bsdf` becomes a DwaLayerMaterial, a dielectric layered
// over a diffuse or a conductor becomes the specular or the clearcoat of one
// DwaBaseMaterial, and a sheen layer becomes its fuzz. A mix in a layer's top
// is moved above the layer : layer( mix( a, b ), base ) is
// mix( layer( a, base ), layer( b, base ) ).
class BSDFConverter
{

	public :

		BSDFConverter( ShaderNetwork *network )
			:	m_network( network ), m_surfaceHandle( network->getOutput().shader ),
				m_type( network->outputShader()->getType() )
		{
		}

		void convert()
		{
			ClosurePtr root = closure( m_network->input( { m_surfaceHandle, "bsdf" } ) );

			m_presence = input( m_surfaceHandle, "opacity", new FloatData( 1.0f ) );
			if( const ShaderNetwork::Parameter edf = m_network->input( { m_surfaceHandle, "edf" } ) )
			{
				const Shader *edfShader = m_network->getShader( edf.shader );
				if( edfShader->getName() == "ND_uniform_edf" )
				{
					m_emission = input( edf.shader, "color", new Color3fData( Color3f( 1.0f ) ) );
				}
				else
				{
					m_unsupported.insert( edfShader->getName() );
				}
			}

			// DwaLayerMaterial blends `specular` as well as `metallic`, so a metal
			// mixed with a material that has no specular lobe would be scaled
			// twice. Those materials keep `specular` on, with a refractive index of
			// one, which reflects nothing.
			m_specularOn = root->type == Closure::Type::Blend && hasMetal( *root );
			m_network->setOutput( emit( root ) );

			if( m_unsupported.size() )
			{
				msg(
					Msg::Warning, g_context,
					fmt::format(
						"\"{}\" : MoonRay renders MaterialX BSDF graphs with Dwa materials, which have no equivalent for {}, ignoring them",
						m_surfaceHandle.string(), boost::algorithm::join( m_unsupported, ", " )
					)
				);
			}
		}

	private :

		//////////////////////////////////////////////////////////////////////
		// Inputs
		//////////////////////////////////////////////////////////////////////

		const Data *value( const InternedString &handle, const char *name, const Data *fallback ) const
		{
			const Data *d = m_network->getShader( handle )->parametersData()->member<Data>( name );
			return d ? d : fallback;
		}

		// The input `name` of the shader `handle`, as a value or a connection.
		// Constant nodes are replaced by their value.
		Input input( const InternedString &handle, const char *name, const ConstDataPtr &fallback ) const
		{
			ShaderNetwork::Parameter source = m_network->input( { handle, name } );
			while( source && boost::starts_with( m_network->getShader( source.shader )->getName(), "ND_constant_" ) )
			{
				const ShaderNetwork::Parameter upstream = m_network->input( { source.shader, "value" } );
				if( !upstream )
				{
					return { value( source.shader, "value", fallback.get() ), {} };
				}
				source = upstream;
			}
			if( source )
			{
				return { nullptr, source };
			}
			return { value( handle, name, fallback.get() ), {} };
		}

		// For DwaBaseMaterial inputs that can't be bound.
		float uniformFloat( const Input &input, float fallback, const string &what )
		{
			if( input.source )
			{
				m_unsupported.insert( what + " connected" );
				return fallback;
			}
			return floatValue( input.value.get(), fallback );
		}

		InternedString addShader( const string &name, const string &handleSuffix )
		{
			const InternedString handle = uniqueHandle( m_network, fmt::format( "{}.{}", m_surfaceHandle.string(), handleSuffix ) );
			m_network->addShader( handle, new Shader( name, m_type ) );
			return handle;
		}

		void setInput( const InternedString &handle, const string &name, const Input &input )
		{
			if( input.source )
			{
				m_network->addConnection( { input.source, { handle, name } } );
			}
			else if( input.value )
			{
				ShaderPtr shader = m_network->getShader( handle )->copy();
				shader->parameters()[name] = input.value->copy();
				m_network->setShader( handle, std::move( shader ) );
			}
		}

		// `weight` * `color`, as a colour.
		Input product( const Input &weight, const Input &color, const string &handleSuffix )
		{
			const float w = floatValue( weight.value.get(), 1.0f );
			if( !weight.source && !color.source )
			{
				return { new Color3fData( colorValue( color.value.get() ) * w ), {} };
			}
			if( !weight.source && w == 1.0f )
			{
				return color;
			}
			const InternedString handle = addShader( "ND_multiply_color3FA", handleSuffix );
			setInput( handle, "in1", color.source ? color : Input{ new Color3fData( colorValue( color.value.get() ) ), {} } );
			setInput( handle, "in2", weight.source ? weight : Input{ new FloatData( w ), {} } );
			return { nullptr, { handle, InternedString() } };
		}

		// MaterialX microfacet roughness is the `vector2` alpha; Dwa's roughness is
		// its square root, as `standard_surface`'s `specular_roughness`.
		Input roughness( const InternedString &handle )
		{
			const ShaderNetwork::Parameter source = m_network->input( { handle, "roughness" } );
			if( !source )
			{
				static ConstDataPtr g_default = new V2fData( V2f( 0.05f ) );
				const V2fData *alpha = runTimeCast<const V2fData>( value( handle, "roughness", g_default.get() ) );
				const V2f a = alpha ? alpha->readable() : V2f( 0.05f );
				if( a.x != a.y )
				{
					m_unsupported.insert( "anisotropic roughness" );
				}
				return { new FloatData( sqrt( 0.5f * ( a.x + a.y ) ) ), {} };
			}

			const string &sourceName = m_network->getShader( source.shader )->getName();
			if( sourceName == "ND_roughness_anisotropy" )
			{
				const Input anisotropy = input( source.shader, "anisotropy", new FloatData( 0.0f ) );
				if( anisotropy.source || floatValue( anisotropy.value.get() ) != 0.0f )
				{
					m_unsupported.insert( "anisotropic roughness" );
				}
				return input( source.shader, "roughness", new FloatData( 0.0f ) );
			}

			Input alpha;
			if( sourceName == "ND_convert_float_vector2" )
			{
				alpha = input( source.shader, "in", new FloatData( 0.0f ) );
			}
			else
			{
				const InternedString extract = addShader( "ND_extract_vector2", "roughness" );
				setInput( extract, "in", { nullptr, source } );
				setInput( extract, "index", { new IntData( 0 ), {} } );
				alpha = { nullptr, { extract, InternedString() } };
			}
			if( !alpha.source )
			{
				return { new FloatData( sqrt( std::max( floatValue( alpha.value.get() ), 0.0f ) ) ), {} };
			}
			const InternedString sqrtHandle = addShader( "ND_sqrt_float", "roughness" );
			setInput( sqrtHandle, "in", alpha );
			return { nullptr, { sqrtHandle, InternedString() } };
		}

		//////////////////////////////////////////////////////////////////////
		// Closures
		//////////////////////////////////////////////////////////////////////

		ClosurePtr closure( const ShaderNetwork::Parameter &source )
		{
			if( !source )
			{
				return g_nullClosure;
			}
			const InternedString &h = source.shader;
			const string &name = m_network->getShader( h )->getName();

			if( name == "ND_mix_bsdf" )
			{
				return blend(
					closure( m_network->input( { h, "fg" } ) ), closure( m_network->input( { h, "bg" } ) ),
					input( h, "mix", new FloatData( 0.0f ) )
				);
			}
			if( name == "ND_layer_bsdf" )
			{
				return layer( closure( m_network->input( { h, "top" } ) ), closure( m_network->input( { h, "base" } ) ) );
			}
			if( name == "ND_add_bsdf" )
			{
				m_unsupported.insert( "add_bsdf (rendered as a layer)" );
				return layer( closure( m_network->input( { h, "in1" } ) ), closure( m_network->input( { h, "in2" } ) ) );
			}

			const Input weight = input( h, "weight", new FloatData( 1.0f ) );
			if( !weight.source && floatValue( weight.value.get() ) == 0.0f )
			{
				return g_nullClosure;
			}

			auto leaf = std::make_shared<Closure>();
			leaf->type = Closure::Type::Leaf;
			auto &params = leaf->params;

			if( name == "ND_oren_nayar_diffuse_bsdf" || name == "ND_subsurface_bsdf" )
			{
				leaf->diffuse = true;
				params["albedo"] = product( weight, input( h, "color", new Color3fData( Color3f( 0.18f ) ) ), "albedo" );
				if( name == "ND_oren_nayar_diffuse_bsdf" )
				{
					params["diffuse_roughness"] = input( h, "roughness", new FloatData( 0.0f ) );
				}
				else
				{
					// The scattering distance per channel is Dwa's `scattering_color`
					// (clamped to one) times `scattering_radius`.
					const Input radius = input( h, "radius", new Color3fData( Color3f( 1.0f ) ) );
					if( radius.source )
					{
						params["scattering_color"] = radius;
						params["scattering_radius"] = { new FloatData( 1.0f ), {} };
					}
					else
					{
						const Color3f c = colorValue( radius.value.get() );
						const float maxC = std::max( { c[0], c[1], c[2], 0.0f } );
						params["scattering_color"] = { new Color3fData( maxC > 0.0f ? c / maxC : Color3f( 0.0f ) ), {} };
						params["scattering_radius"] = { new FloatData( maxC ), {} };
					}
					const Input anisotropy = input( h, "anisotropy", new FloatData( 0.0f ) );
					if( anisotropy.source || floatValue( anisotropy.value.get() ) != 0.0f )
					{
						m_unsupported.insert( "subsurface_bsdf anisotropy" );
					}
				}
			}
			else if( name == "ND_dielectric_bsdf" )
			{
				static ConstDataPtr g_reflect = new StringData( "R" );
				const string mode = stringValue( value( h, "scatter_mode", g_reflect.get() ) );
				const Input tint = input( h, "tint", new Color3fData( Color3f( 1.0f ) ) );
				params["roughness"] = roughness( h );
				params["refractive_index"] = { new FloatData( uniformFloat( input( h, "ior", new FloatData( 1.5f ) ), 1.5f, "dielectric_bsdf ior" ) ), {} };
				// The tint scales the reflection and the transmission alike.
				const bool tinted = tint.source || colorValue( tint.value.get() ) != Color3f( 1.0f );
				if( mode == "R" )
				{
					leaf->specular = true;
					params["specular"] = weight;
					if( tinted )
					{
						params["specular_tint"] = tint;
					}
				}
				else
				{
					leaf->transmission = true;
					params["transmission"] = weight;
					params["transmission_color"] = tint;
					params["specular"] = { new FloatData( mode == "RT" ? 1.0f : 0.0f ), {} };
					if( mode == "RT" && tinted )
					{
						params["specular_tint"] = tint;
					}
				}
				thinFilm( h );
			}
			else if( name == "ND_conductor_bsdf" )
			{
				leaf->metal = true;
				params["metallic"] = { new FloatData( 1.0f ), {} };
				// Dwa's `specular` turns the metal lobe on too.
				params["specular"] = { new FloatData( 1.0f ), {} };
				Input reflectivity, edgeColor;
				conductorColors( h, reflectivity, edgeColor );
				params["metallic_color"] = product( weight, reflectivity, "metallic_color" );
				params["metallic_edge_color"] = edgeColor;
				params["roughness"] = roughness( h );
				thinFilm( h );
			}
			else if( boost::starts_with( name, "ND_generalized_schlick_bsdf" ) )
			{
				generalizedSchlick( h, *leaf, weight );
			}
			else if( name == "ND_sheen_bsdf" )
			{
				leaf->fuzz = true;
				params["show_fuzz"] = { new BoolData( true ), {} };
				static ConstDataPtr g_defaultMode = new StringData( "conty_kulla" );
				const StringData *mode = runTimeCast<const StringData>( value( h, "mode", g_defaultMode.get() ) );
				const auto [fuzzWeight, fuzzRoughness] = sheenToFuzz(
					m_network, h.string() + ".fuzz", m_type, mode ? mode->readable() : "conty_kulla",
					weight, input( h, "roughness", new FloatData( 0.3f ) )
				);
				params["fuzz"] = fuzzWeight;
				params["fuzz_albedo"] = input( h, "color", new Color3fData( Color3f( 1.0f ) ) );
				params["fuzz_roughness"] = fuzzRoughness;
			}
			else if( name == "ND_chiang_hair_bsdf" )
			{
				leaf->hair = true;
				chiangHair( h, params );
			}
			else
			{
				m_unsupported.insert( name );
				return g_nullClosure;
			}

			if( !leaf->fuzz && !leaf->hair )
			{
				if( const ShaderNetwork::Parameter normal = m_network->input( { h, "normal" } ) )
				{
					params["input_normal"] = { nullptr, normal };
				}
			}
			return leaf;
		}

		// MaterialX's `chiang_hair_bsdf` as MoonRay's HairMaterial_v3. Both are
		// based on Chiang et al. 2016, with these differences in MoonRay :
		// - The R and TRT lobes have a fixed azimuthal distribution
		//   (cos(phi / 2) / 4) : only the TT lobe takes the azimuthal roughness.
		// - The TRRT+ lobe has four times the R lobe's longitudinal roughness,
		//   and no tint (MaterialX's has TRT's roughness and tint).
		// - It takes the hair colour instead of the absorption, which it computes
		//   with the TT lobe's azimuthal roughness, as
		//   `chiang_hair_absorption_from_color` does.
		void chiangHair( const InternedString &h, std::map<string, Input> &params )
		{
			const HairRoughness r = hairRoughness( h, 0 );
			const HairRoughness tt = hairRoughness( h, 1 );
			const HairRoughness trt = hairRoughness( h, 2 );
			params["primary_specular_roughness"] = r.longitudinal;
			params["use_independent_transmission_roughness"] = { new BoolData( true ), {} };
			params["independent_transmission_roughness"] = tt.longitudinal;
			params["use_independent_secondary_specular_roughness"] = { new BoolData( true ), {} };
			params["independent_secondary_specular_roughness"] = trt.longitudinal;
			params["transmission_azimuthal_roughness"] = tt.azimuthal;

			// MoonRay clamps the azimuthal roughness it converts the colour with.
			float azimuthal = 0.2f;
			if( tt.azimuthal.source )
			{
				m_unsupported.insert( "chiang_hair_bsdf hair colour for a connected azimuthal roughness (converted for 0.2)" );
			}
			else
			{
				azimuthal = floatValue( tt.azimuthal.value.get(), 0.2f );
			}
			azimuthal = std::clamp( azimuthal, 0.01f, 0.9999f );
			params["hair_color"] = hairColor( h, azimuthal );

			static ConstDataPtr g_white = new Color3fData( Color3f( 1.0f ) );
			params["primary_specular_tint"] = input( h, "tint_R", g_white );
			params["transmission_tint"] = input( h, "tint_TT", g_white );
			params["secondary_specular_tint"] = input( h, "tint_TRT", g_white );
			params["refractive_index"] = { new FloatData( uniformFloat( input( h, "ior", new FloatData( 1.55f ) ), 1.55f, "chiang_hair_bsdf ior" ) ), {} };

			// MaterialX maps `cuticle_angle` from [0, 1] to a tilt `alpha` of
			// [-90, 90] degrees, and shifts the incoming elevation of the R, TT and
			// TRT lobes by 2, -1 and -4 times `alpha`. MoonRay's offsets shift the
			// incoming elevation of each lobe the same way, and are limited to 10
			// degrees either way.
			const float alpha = uniformFloat( input( h, "cuticle_angle", new FloatData( 0.5f ) ), 0.5f, "chiang_hair_bsdf cuticle_angle" ) * 180.0f - 90.0f;
			const std::pair<const char *, float> offsets[3] = {
				{ "primary_specular_offset", 2.0f * alpha },
				{ "transmission_offset", -alpha },
				{ "secondary_specular_offset", -4.0f * alpha }
			};
			for( const auto &[name, offset] : offsets )
			{
				if( std::abs( offset ) > 10.0f )
				{
					m_unsupported.insert( "chiang_hair_bsdf cuticle_angle outside [0.486, 0.514] (lobe shifts over 10 degrees)" );
				}
				params[name] = { new FloatData( std::clamp( offset, -10.0f, 10.0f ) ), {} };
			}

			if( m_network->input( { h, "curve_direction" } ) )
			{
				m_unsupported.insert( "chiang_hair_bsdf curve_direction connected" );
			}
		}

		// The artist-facing longitudinal and azimuthal roughness of a lobe.
		struct HairRoughness
		{
			Input longitudinal;
			Input azimuthal;
		};

		// The roughness of lobe `index` (R, TT or TRT) of the `chiang_hair_bsdf`
		// `h`. Constant values are converted exactly. A `chiang_hair_roughness`
		// passes its inputs through, connected or not : its TT and TRT variances
		// are the R variance scaled by `scale_TT` and `scale_TRT` squared, which
		// is a scale of the roughness when it is low, where the variance is close
		// to quadratic.
		HairRoughness hairRoughness( const InternedString &h, int index )
		{
			static const char *g_names[3] = { "roughness_R", "roughness_TT", "roughness_TRT" };
			static const V2f g_defaults[3] = { V2f( 0.1f ), V2f( 0.05f ), V2f( 0.2f ) };

			const ShaderNetwork::Parameter source = m_network->input( { h, g_names[index] } );
			if( source && m_network->getShader( source.shader )->getName() == "ND_chiang_hair_roughness" )
			{
				Input longitudinal = input( source.shader, "longitudinal", new FloatData( 0.1f ) );
				const Input azimuthal = input( source.shader, "azimuthal", new FloatData( 0.2f ) );
				Input scale = { new FloatData( 1.0f ), {} };
				if( source.name == g_names[1] )
				{
					scale = input( source.shader, "scale_TT", new FloatData( 0.5f ) );
				}
				else if( source.name == g_names[2] )
				{
					scale = input( source.shader, "scale_TRT", new FloatData( 2.0f ) );
				}

				if( !longitudinal.source && !scale.source )
				{
					const float s = floatValue( scale.value.get() );
					longitudinal = { new FloatData( hairRoughnessFrom( hairLongitudinalVariance, hairLongitudinalVariance( floatValue( longitudinal.value.get() ) ) * s * s ) ), {} };
				}
				else
				{
					FloatExpression<Input> e( m_network, fmt::format( "{}.{}", h.string(), g_names[index] ), m_type );
					longitudinal = e.clamp( e.multiply( longitudinal, scale ), 0.001f, 1.0f );
				}
				return { longitudinal, azimuthal };
			}

			if( source )
			{
				m_unsupported.insert( fmt::format( "chiang_hair_bsdf {} from another node than chiang_hair_roughness", g_names[index] ) );
			}
			static ConstDataPtr g_defaultData[3] = { new V2fData( g_defaults[0] ), new V2fData( g_defaults[1] ), new V2fData( g_defaults[2] ) };
			const V2fData *data = runTimeCast<const V2fData>( value( h, g_names[index], g_defaultData[index].get() ) );
			const V2f v = data ? data->readable() : g_defaults[index];
			return {
				{ new FloatData( hairRoughnessFrom( hairLongitudinalVariance, v.x ) ), {} },
				{ new FloatData( hairRoughnessFrom( hairAzimuthalScale, v.y ) ), {} }
			};
		}

		// The HairMaterial_v3 `hair_color` for the absorption of the
		// `chiang_hair_bsdf` `h`, for MoonRay's `azimuthal` roughness. MaterialX's
		// hair helpers aren't MoonRay classes : `chiang_hair_absorption_from_color`
		// becomes a power of its colour (or the colour itself, for the same
		// roughness), and `deon_hair_absorption_from_melanin` is evaluated, or
		// made from MaterialX nodes when connected.
		Input hairColor( const InternedString &h, float azimuthal )
		{
			const float factor = hairColorFactor( azimuthal );
			const Input absorption = input( h, "absorption_coefficient", new V3fData( V3f( 0.0f ) ) );
			if( !absorption.source )
			{
				return { new Color3fData( hairColorFromAbsorption( colorValue( absorption.value.get() ), factor ) ), {} };
			}

			const InternedString &sourceHandle = absorption.source.shader;
			const string &sourceName = m_network->getShader( sourceHandle )->getName();
			if( sourceName == "ND_chiang_hair_absorption_from_color" )
			{
				// The colour C gives an absorption of ( log( C ) / f )^2, for
				// which MoonRay's colour is C^( factor / f ).
				const Input color = input( sourceHandle, "color", new Color3fData( Color3f( 1.0f ) ) );
				const float sourceRoughness = uniformFloat(
					input( sourceHandle, "azimuthal_roughness", new FloatData( 0.2f ) ), azimuthal,
					"chiang_hair_absorption_from_color azimuthal_roughness"
				);
				const float exponent = factor / hairColorFactor( sourceRoughness );
				if( std::abs( exponent - 1.0f ) < 1e-4f )
				{
					return color;
				}
				if( !color.source )
				{
					Color3f c = colorValue( color.value.get() );
					for( int i = 0; i < 3; ++i )
					{
						c[i] = std::pow( std::clamp( c[i], 0.001f, 1.0f ), exponent );
					}
					return { new Color3fData( c ), {} };
				}
				const InternedString power = addShader( "ND_power_color3FA", "hairColor" );
				setInput( power, "in1", color );
				setInput( power, "in2", { new FloatData( exponent ), {} } );
				return { nullptr, { power, InternedString() } };
			}

			ShaderNetwork::Parameter sigma = absorption.source;
			if( sourceName == "ND_deon_hair_absorption_from_melanin" )
			{
				const Input concentration = input( sourceHandle, "melanin_concentration", new FloatData( 0.25f ) );
				const Input redness = input( sourceHandle, "melanin_redness", new FloatData( 0.5f ) );
				// The absorption of each melanin, -log( color ).
				auto melaninAbsorption = [&]( const char *name, const Color3f &fallback ) {
					const Input i = input( sourceHandle, name, new Color3fData( fallback ) );
					Color3f c = fallback;
					if( i.source )
					{
						m_unsupported.insert( fmt::format( "deon_hair_absorption_from_melanin {} connected", name ) );
					}
					else
					{
						c = colorValue( i.value.get(), fallback );
					}
					V3f result;
					for( int j = 0; j < 3; ++j )
					{
						result[j] = -std::log( std::max( c[j], 1e-6f ) );
					}
					return result;
				};
				const V3f eumelanin = melaninAbsorption( "eumelanin_color", Color3f( 0.657704f, 0.498077f, 0.254107f ) );
				const V3f pheomelanin = melaninAbsorption( "pheomelanin_color", Color3f( 0.829444f, 0.67032f, 0.349938f ) );

				if( !concentration.source && !redness.source )
				{
					const float melanin = -std::log( std::max( 1.0f - floatValue( concentration.value.get() ), 0.0001f ) );
					const float r = floatValue( redness.value.get() );
					const V3f s = eumelanin * ( melanin * ( 1.0f - r ) ) + pheomelanin * ( melanin * r );
					return { new Color3fData( hairColorFromAbsorption( Color3f( s.x, s.y, s.z ), factor ) ), {} };
				}

				FloatExpression<Input> e( m_network, h.string() + ".melanin", m_type );
				const Input transmittance = e.max( e.subtract( e.constant( 1.0f ), concentration ), e.constant( 0.0001f ) );
				Input melanin;
				if( transmittance.source )
				{
					const InternedString ln = addShader( "ND_ln_float", "melanin" );
					setInput( ln, "in", transmittance );
					melanin = e.multiply( { nullptr, { ln, InternedString() } }, e.constant( -1.0f ) );
				}
				else
				{
					melanin = e.constant( -std::log( floatValue( transmittance.value.get() ) ) );
				}
				const Input amounts[2] = {
					e.multiply( melanin, e.subtract( e.constant( 1.0f ), redness ) ),
					e.multiply( melanin, redness )
				};
				const V3f colors[2] = { eumelanin, pheomelanin };
				InternedString terms[2];
				for( int i = 0; i < 2; ++i )
				{
					terms[i] = addShader( "ND_multiply_vector3FA", "melanin" );
					setInput( terms[i], "in1", { new V3fData( colors[i] ), {} } );
					setInput( terms[i], "in2", amounts[i] );
				}
				const InternedString add = addShader( "ND_add_vector3", "melanin" );
				setInput( add, "in1", { nullptr, { terms[0], InternedString() } } );
				setInput( add, "in2", { nullptr, { terms[1], InternedString() } } );
				sigma = { add, InternedString() };
			}

			// exp( -sqrt( max( sigma, 0 ) ) * factor ), from MaterialX nodes.
			const InternedString positive = addShader( "ND_max_vector3FA", "hairColor" );
			setInput( positive, "in1", { nullptr, sigma } );
			setInput( positive, "in2", { new FloatData( 0.0f ), {} } );
			const InternedString root = addShader( "ND_sqrt_vector3", "hairColor" );
			setInput( root, "in", { nullptr, { positive, InternedString() } } );
			const InternedString scaled = addShader( "ND_multiply_vector3FA", "hairColor" );
			setInput( scaled, "in1", { nullptr, { root, InternedString() } } );
			setInput( scaled, "in2", { new FloatData( -factor ), {} } );
			const InternedString exponential = addShader( "ND_exp_vector3", "hairColor" );
			setInput( exponential, "in", { nullptr, { scaled, InternedString() } } );
			const InternedString convert = addShader( "ND_convert_vector3_color3", "hairColor" );
			setInput( convert, "in", { nullptr, { exponential, InternedString() } } );
			return { nullptr, { convert, InternedString() } };
		}

		// A Schlick Fresnel from `color0` (normal incidence) to `color90`
		// (grazing), with `color82` tinting it near grazing (F82). Two uses :
		// - A metal (OpenPBR's, with its `specular_color` as `color82`) : a Dwa
		//   metal, `color0` its reflectivity and `color82` its edge colour, as
		//   `open_pbr_surface` itself is translated (an approximation : Dwa's
		//   edge colour, Gulbrandsen's edge tint, isn't the F82 tint).
		// - A grey `color0` below 0.2 with white `color82` and `color90` : a
		//   dielectric, its refractive index from `color0`. As are transmissive
		//   ones (`scatter_mode` T or RT), from `color0`'s mean.
		// Dwa's Fresnel reaches white at grazing with an exponent of 5 : other
		// `color90` and `exponent` values are ignored.
		void generalizedSchlick( const InternedString &h, Closure &leaf, const Input &weight )
		{
			auto &params = leaf.params;
			static ConstDataPtr g_reflect = new StringData( "R" );
			const string mode = stringValue( value( h, "scatter_mode", g_reflect.get() ) );
			const Input color0 = input( h, "color0", new Color3fData( Color3f( 1.0f ) ) );
			const Input color82 = input( h, "color82", new Color3fData( Color3f( 1.0f ) ) );
			const Input color90 = input( h, "color90", new Color3fData( Color3f( 1.0f ) ) );
			const Input exponent = input( h, "exponent", new FloatData( 5.0f ) );
			if( color90.source || colorValue( color90.value.get() ) != Color3f( 1.0f ) )
			{
				m_unsupported.insert( "generalized_schlick_bsdf color90 other than white" );
			}
			if( exponent.source || floatValue( exponent.value.get() ) != 5.0f )
			{
				m_unsupported.insert( "generalized_schlick_bsdf exponent other than 5" );
			}

			const Color3f f0 = color0.source ? Color3f( 1.0f ) : colorValue( color0.value.get() );
			const bool white82 = !color82.source && colorValue( color82.value.get() ) == Color3f( 1.0f );
			const bool dielectric = mode != "R" || (
				!color0.source && white82 && f0[0] == f0[1] && f0[1] == f0[2] && f0[0] < 0.2f
			);

			params["roughness"] = roughness( h );
			if( dielectric )
			{
				const float meanF0 = std::min( std::max( ( f0[0] + f0[1] + f0[2] ) / 3.0f, 0.0f ), 0.99f );
				if( color0.source || f0[0] != f0[1] || f0[1] != f0[2] )
				{
					m_unsupported.insert( "generalized_schlick_bsdf tinted color0 in transmission" );
				}
				const float r = sqrt( meanF0 );
				params["refractive_index"] = { new FloatData( ( 1.0f + r ) / ( 1.0f - r ) ), {} };
				if( mode == "R" )
				{
					leaf.specular = true;
					params["specular"] = weight;
				}
				else
				{
					leaf.transmission = true;
					params["transmission"] = weight;
					params["specular"] = { new FloatData( mode == "RT" ? 1.0f : 0.0f ), {} };
				}
			}
			else
			{
				leaf.metal = true;
				params["metallic"] = { new FloatData( 1.0f ), {} };
				params["specular"] = { new FloatData( 1.0f ), {} };
				params["metallic_color"] = product( weight, color0, "metallic_color" );
				params["metallic_edge_color"] = color82;
			}
			thinFilm( h );
		}

		void thinFilm( const InternedString &handle )
		{
			const Input thickness = input( handle, "thinfilm_thickness", new FloatData( 0.0f ) );
			if( thickness.source || floatValue( thickness.value.get() ) != 0.0f )
			{
				m_unsupported.insert( "thin film" );
			}
		}

		// Dwa's metals take the reflectivity and edge colours of MaterialX's
		// `artistic_ior` (Gulbrandsen 2014). An `artistic_ior` node is skipped;
		// constant `ior` and `extinction` values are converted back.
		void conductorColors( const InternedString &handle, Input &reflectivity, Input &edgeColor )
		{
			const ShaderNetwork::Parameter iorSource = m_network->input( { handle, "ior" } );
			const ShaderNetwork::Parameter extinctionSource = m_network->input( { handle, "extinction" } );
			if( iorSource && m_network->getShader( iorSource.shader )->getName() == "ND_artistic_ior" )
			{
				if( extinctionSource.shader != iorSource.shader )
				{
					m_unsupported.insert( "conductor_bsdf extinction from another node than its ior" );
				}
				reflectivity = input( iorSource.shader, "reflectivity", new Color3fData( Color3f( 0.944f, 0.776f, 0.373f ) ) );
				edgeColor = input( iorSource.shader, "edge_color", new Color3fData( Color3f( 0.998f, 0.981f, 0.751f ) ) );
				return;
			}

			static ConstDataPtr g_ior = new Color3fData( Color3f( 0.183f, 0.421f, 1.373f ) );
			static ConstDataPtr g_extinction = new Color3fData( Color3f( 3.424f, 2.346f, 1.770f ) );
			Input ior = input( handle, "ior", g_ior );
			Input extinction = input( handle, "extinction", g_extinction );
			if( ior.source || extinction.source )
			{
				m_unsupported.insert( "conductor_bsdf ior or extinction connected (other than to artistic_ior)" );
				ior = { g_ior, {} };
				extinction = { g_extinction, {} };
			}
			const Color3f n = colorValue( ior.value.get() );
			const Color3f k = colorValue( extinction.value.get() );
			Color3f r, g;
			for( int i = 0; i < 3; ++i )
			{
				r[i] = ( ( n[i] - 1 ) * ( n[i] - 1 ) + k[i] * k[i] ) / ( ( n[i] + 1 ) * ( n[i] + 1 ) + k[i] * k[i] );
				const float rr = std::min( std::max( r[i], 0.0f ), 0.9999f );
				const float nMin = ( 1 - rr ) / ( 1 + rr );
				const float nMax = ( 1 + sqrt( rr ) ) / ( 1 - sqrt( rr ) );
				g[i] = std::min( std::max( ( nMax - n[i] ) / ( nMax - nMin ), 0.0f ), 1.0f );
			}
			reflectivity = { new Color3fData( r ), {} };
			edgeColor = { new Color3fData( g ), {} };
		}

		ClosurePtr blend( const ClosurePtr &a, const ClosurePtr &b, const Input &mask )
		{
			if( !mask.source )
			{
				const float m = floatValue( mask.value.get() );
				if( m >= 1.0f )
				{
					return a;
				}
				if( m <= 0.0f )
				{
					return b;
				}
			}
			if( a->type == Closure::Type::Null && b->type == Closure::Type::Null )
			{
				return g_nullClosure;
			}
			// MoonRay mixes hair materials with hair materials only
			// (HairLayerMaterial), so the blends below hold either no hair,
			// or hair alone.
			const bool hairA = hasHair( *a );
			const bool hairB = hasHair( *b );
			if( hairA != hairB )
			{
				m_unsupported.insert( "chiang_hair_bsdf mixed with another BSDF or with nothing (MoonRay mixes hair with hair only, so the hair is rendered alone)" );
				return hairA ? a : b;
			}
			auto result = std::make_shared<Closure>();
			result->type = Closure::Type::Blend;
			result->a = a;
			result->b = b;
			result->mask = mask;
			return result;
		}

		ClosurePtr layer( const ClosurePtr &top, const ClosurePtr &base )
		{
			if( top->type == Closure::Type::Null )
			{
				return base;
			}
			if( base->type == Closure::Type::Null )
			{
				return top;
			}
			if( top->type == Closure::Type::Blend )
			{
				return blend( layer( top->a, base ), layer( top->b, base ), top->mask );
			}
			if( base->type == Closure::Type::Blend )
			{
				return blend( layer( top, base->a ), layer( top, base->b ), base->mask );
			}
			return merge( *top, *base );
		}

		// Two leaves : the top's lobes are added to the base's.
		ClosurePtr merge( const Closure &top, const Closure &base )
		{
			if( top.opaque() )
			{
				// Nothing passes through a diffuse, a conductor, a hair or a
				// transmission we can't layer.
				return std::make_shared<Closure>( top );
			}
			if( base.hair )
			{
				// HairMaterial_v3 has no lobes to add the top's to.
				m_unsupported.insert( "a layer over chiang_hair_bsdf" );
				return std::make_shared<Closure>( base );
			}

			auto result = std::make_shared<Closure>( base );
			auto &params = result->params;
			auto copy = [&]( const char *from, const char *to ) {
				auto it = top.params.find( from );
				if( it != top.params.end() )
				{
					params[to] = it->second;
				}
			};

			if( top.coat )
			{
				addCoat( *result, top, true );
			}
			if( top.specular )
			{
				auto topNormal = top.params.find( "input_normal" );
				auto baseNormal = params.find( "input_normal" );
				const bool sameNormal =
					topNormal == top.params.end() ||
					( baseNormal != params.end() && baseNormal->second.source == topNormal->second.source )
				;
				if( !result->specular && !result->metal && sameNormal )
				{
					for( const char *name : g_specularInputs )
					{
						copy( name, name );
					}
					copy( "specular_tint", "specular_tint" );
					result->specular = true;
				}
				else
				{
					addCoat( *result, top, false );
				}
			}
			if( top.fuzz )
			{
				if( result->fuzz )
				{
					m_unsupported.insert( "more than one sheen layer" );
				}
				for( const char *name : g_fuzzInputs )
				{
					copy( name, name );
				}
				result->fuzz = true;
			}
			return result;
		}

		// Adds the top's specular (or clearcoat, if `fromCoat`) as the result's clearcoat.
		void addCoat( Closure &result, const Closure &top, bool fromCoat )
		{
			if( result.coat )
			{
				m_unsupported.insert( "more than two dielectric layers" );
				return;
			}
			if( !fromCoat && top.params.count( "specular_tint" ) )
			{
				// DwaBase's clearcoat has no reflection tint (`clearcoat_attenuation_color`
				// is absorption in the coat).
				m_unsupported.insert( "dielectric_bsdf tint in a coat layer" );
			}
			const char **from = fromCoat ? g_coatInputs : g_specularInputs;
			for( int i = 0; i < 3; ++i )
			{
				auto it = top.params.find( from[i] );
				if( it != top.params.end() )
				{
					result.params[g_coatInputs[i]] = it->second;
				}
			}
			result.params["show_clearcoat"] = { new BoolData( true ), {} };
			auto normal = top.params.find( fromCoat ? "independent_clearcoat_normal" : "input_normal" );
			if( normal != top.params.end() )
			{
				result.params["independent_clearcoat_normal"] = normal->second;
				result.params["use_independent_clearcoat_normal"] = { new BoolData( true ), {} };
			}
			result.coat = true;
		}

		//////////////////////////////////////////////////////////////////////
		// Materials
		//////////////////////////////////////////////////////////////////////

		static bool hasHair( const Closure &closure )
		{
			switch( closure.type )
			{
				case Closure::Type::Leaf : return closure.hair;
				case Closure::Type::Blend : return hasHair( *closure.a ) || hasHair( *closure.b );
				default : return false;
			}
		}

		static bool hasMetal( const Closure &closure )
		{
			switch( closure.type )
			{
				case Closure::Type::Leaf : return closure.metal;
				case Closure::Type::Blend : return hasMetal( *closure.a ) || hasMetal( *closure.b );
				default : return false;
			}
		}

		// Note : Dwa's `metallic` blends Fresnel terms over a diffuse, so a
		// metal mixed with a diffuse by a mask between 0 and 1 is darker than
		// MaterialX's linear mix (about 25% at 0.5).
		ShaderNetwork::Parameter emit( const ClosurePtr &closure )
		{
			switch( closure->type )
			{
				case Closure::Type::Null :
					if( m_nullMaterial.string().empty() )
					{
						m_nullMaterial = leafMaterial( Closure() );
					}
					return { m_nullMaterial, InternedString() };
				case Closure::Type::Leaf :
					return { leafMaterial( *closure ), InternedString() };
				case Closure::Type::Blend :
				default : {
					const ShaderNetwork::Parameter a = emit( closure->a );
					const ShaderNetwork::Parameter b = emit( closure->b );
					const bool hair = hasHair( *closure );
					const InternedString handle = addShader( hair ? "HairLayerMaterial" : "DwaLayerMaterial", "layer" );
					m_network->addConnection( { a, { handle, hair ? "hair_material_A" : "material_A" } } );
					m_network->addConnection( { b, { handle, hair ? "hair_material_B" : "material_B" } } );
					setInput( handle, "mask", closure->mask );
					return { handle, InternedString() };
				}
			}
		}

		InternedString leafMaterial( const Closure &leaf )
		{
			if( leaf.hair )
			{
				return hairMaterial( leaf );
			}

			const InternedString handle = addShader( "DwaBaseMaterial", "material" );
			{
				// Every lobe the leaf doesn't use is off.
				ShaderPtr material = m_network->getShader( handle )->copy();
				material->parameters()["albedo"] = new Color3fData( Color3f( 0.0f ) );
				material->parameters()["specular"] = new FloatData( 0.0f );
				material->parameters()["metallic"] = new FloatData( 0.0f );
				material->parameters()["transmission"] = new FloatData( 0.0f );
				// Random walk subsurface, on every leaf so that blends don't mix models.
				material->parameters()["bssrdf"] = new IntData( 2 );
				if( m_specularOn && !leaf.specular && !leaf.metal )
				{
					material->parameters()["specular"] = new FloatData( 1.0f );
					material->parameters()["refractive_index"] = new FloatData( 1.0f );
				}
				m_network->setShader( handle, std::move( material ) );
			}
			for( const auto &[name, input] : leaf.params )
			{
				if( name == "input_normal" || name == "independent_clearcoat_normal" )
				{
					m_network->addConnection( { normalMap( input.source ), { handle, name } } );
				}
				else
				{
					setInput( handle, name, input );
				}
			}
			setInput( handle, "presence", m_presence );
			if( m_emission.source || m_emission.value )
			{
				setInput( handle, "show_emission", { new BoolData( true ), {} } );
				setInput( handle, "emission", m_emission );
			}
			return handle;
		}

		InternedString hairMaterial( const Closure &leaf )
		{
			const InternedString handle = addShader( "HairMaterial_v3", "material" );
			for( const auto &[name, input] : leaf.params )
			{
				setInput( handle, name, input );
			}
			setInput( handle, "presence", m_presence );
			if( m_emission.source || m_emission.value )
			{
				setInput( handle, "show_emission", { new BoolData( true ), {} } );
				setInput( handle, "emission", m_emission );
			}
			return handle;
		}

		// MaterialX normals are vectors, but Dwa materials take a NormalMap
		// object. RgbToNormalMap passes a vector through as the normal.
		ShaderNetwork::Parameter normalMap( const ShaderNetwork::Parameter &source )
		{
			auto it = m_normalMaps.find( source );
			if( it == m_normalMaps.end() )
			{
				const InternedString handle = addShader( "RgbToNormalMap", "normal" );
				m_network->addConnection( { source, { handle, "input" } } );
				it = m_normalMaps.insert( { source, handle } ).first;
			}
			return { it->second, InternedString() };
		}

		ShaderNetwork *m_network;
		const InternedString m_surfaceHandle;
		const string m_type;
		Input m_presence;
		Input m_emission;
		InternedString m_nullMaterial;
		bool m_specularOn = false;
		std::map<ShaderNetwork::Parameter, InternedString> m_normalMaps;
		std::set<string> m_unsupported;

};

//////////////////////////////////////////////////////////////////////////
// Transparent shadows
//////////////////////////////////////////////////////////////////////////

// MoonRay's shadow rays stop at refractive surfaces, and Dwa materials only
// refract light on paths that haven't been through a diffuse bounce, unless
// `casts_caustics` is on (and even then a small light such as the sun is
// almost never found through the glass). So light doesn't reach a diffuse
// surface behind glass, such as an eye under its cornea. Arnold and RenderMan
// let shadow rays through transmissive surfaces instead, ignoring refraction,
// as OpenPBR suggests ("transparent shadows", with a transmittance of
// `1 - opacity * ( 1 - ( 1 - metalness ) * transmission )`).
//
// A transmissive material is wrapped in a RaySwitchMaterial : camera and
// indirect rays get the material, and shadow rays the switch's default material,
// whose presence is the material's presence times one minus its transmittance.
// MoonRay evaluates presence on shadow rays when `enable_presence_shadows` is
// on, which the Renderer makes the default.

// A float in the shadow presence : a value, or a map's output.
struct Term
{
	float value = 0.0f;
	ShaderNetwork::Parameter source;
	bool connected() const { return !source.shader.string().empty(); }
};

class ShadowPresence
{

	public :

		ShadowPresence( ShaderNetwork *network, const string &type )
			:	m_network( network ), m_type( type )
		{
		}

		// True if the material `handle` may let light through, other than
		// through its presence.
		bool transmits( const InternedString &handle ) const
		{
			const Shader *shader = m_network->getShader( handle );
			if( shader->getName() == "DwaLayerMaterial" )
			{
				for( const char *name : { "material_A", "material_B" } )
				{
					const ShaderNetwork::Parameter m = m_network->input( { handle, name } );
					if( m && transmits( m.shader ) )
					{
						return true;
					}
				}
				return false;
			}
			if( shader->getName() != "DwaBaseMaterial" )
			{
				return false;
			}
			auto isConstant = [&] ( const char *name, float value ) {
				if( m_network->input( { handle, name } ) )
				{
					return false;
				}
				auto it = shader->parameters().find( name );
				return it != shader->parameters().end() && floatValue( it->second.get(), -1.0f ) == value;
			};
			const bool noTransmission = !m_network->input( { handle, "transmission" } ) && (
				shader->parameters().find( "transmission" ) == shader->parameters().end() ||
				floatValue( shader->parameters().find( "transmission" )->second.get() ) == 0.0f
			);
			return !noTransmission && !isConstant( "metallic", 1.0f );
		}

		// The presence of the material `handle`, as seen by shadow rays.
		Term shadowPresence( const InternedString &handle )
		{
			const Shader *shader = m_network->getShader( handle );
			if( shader->getName() == "DwaLayerMaterial" )
			{
				const ShaderNetwork::Parameter a = m_network->input( { handle, "material_A" } );
				const ShaderNetwork::Parameter b = m_network->input( { handle, "material_B" } );
				const Term pa = a ? shadowPresence( a.shader ) : Term();
				const Term pb = b ? shadowPresence( b.shader ) : Term();
				return mix( pa, pb, input( handle, "mask", 1.0f ) );
			}
			// presence * ( 1 - ( 1 - metallic ) * transmission * transmission_color ).
			const Term presence = input( handle, "presence", 1.0f );
			const Term dielectric = multiply(
				oneMinus( input( handle, "metallic", 0.0f ) ),
				multiply( input( handle, "transmission", 0.0f ), luminance( handle, "transmission_color" ) )
			);
			return multiply( presence, oneMinus( dielectric ) );
		}

	private :

		Term constant( float value )
		{
			Term t;
			t.value = value;
			return t;
		}

		Term input( const InternedString &handle, const InternedString &name, float fallback )
		{
			Term t;
			if( const ShaderNetwork::Parameter source = m_network->input( { handle, name } ) )
			{
				t.source = source;
				return t;
			}
			const Shader *shader = m_network->getShader( handle );
			auto it = shader->parameters().find( name );
			t.value = it != shader->parameters().end() ? floatValue( it->second.get(), fallback ) : fallback;
			return t;
		}

		Term luminance( const InternedString &handle, const InternedString &name )
		{
			if( const ShaderNetwork::Parameter source = m_network->input( { handle, name } ) )
			{
				const InternedString h = addShader( "ND_luminance_color3", "shadowLuminance" );
				m_network->addConnection( { source, { h, "in" } } );
				Term t;
				t.source = { h, InternedString() };
				return t;
			}
			const Shader *shader = m_network->getShader( handle );
			auto it = shader->parameters().find( name );
			const Color3f c = it != shader->parameters().end() ? colorValue( it->second.get(), Color3f( 1.0f ) ) : Color3f( 1.0f );
			return constant( c.dot( V3f( 0.2126f, 0.7152f, 0.0722f ) ) );
		}

		Term multiply( const Term &a, const Term &b )
		{
			if( !a.connected() && !b.connected() )
			{
				return constant( a.value * b.value );
			}
			if( ( !a.connected() && a.value == 0.0f ) || ( !b.connected() && b.value == 0.0f ) )
			{
				return constant( 0.0f );
			}
			if( !a.connected() && a.value == 1.0f )
			{
				return b;
			}
			if( !b.connected() && b.value == 1.0f )
			{
				return a;
			}
			return binary( "ND_multiply_float", "shadowMultiply", "in1", a, "in2", b );
		}

		Term oneMinus( const Term &a )
		{
			if( !a.connected() )
			{
				return constant( 1.0f - a.value );
			}
			return binary( "ND_subtract_float", "shadowOneMinus", "in1", constant( 1.0f ), "in2", a );
		}

		// `a` weighted by `mask`, `b` by one minus it.
		Term mix( const Term &a, const Term &b, const Term &mask )
		{
			if( !mask.connected() )
			{
				if( !a.connected() && !b.connected() )
				{
					return constant( a.value * mask.value + b.value * ( 1.0f - mask.value ) );
				}
				if( mask.value == 1.0f )
				{
					return a;
				}
				if( mask.value == 0.0f )
				{
					return b;
				}
			}
			const InternedString h = addShader( "ND_mix_float", "shadowMix" );
			setTerm( h, "fg", a );
			setTerm( h, "bg", b );
			setTerm( h, "mix", mask );
			Term t;
			t.source = { h, InternedString() };
			return t;
		}

		Term binary( const char *shaderName, const char *handleBase, const char *nameA, const Term &a, const char *nameB, const Term &b )
		{
			const InternedString h = addShader( shaderName, handleBase );
			setTerm( h, nameA, a );
			setTerm( h, nameB, b );
			Term t;
			t.source = { h, InternedString() };
			return t;
		}

		void setTerm( const InternedString &handle, const InternedString &name, const Term &t )
		{
			if( t.connected() )
			{
				m_network->addConnection( { t.source, { handle, name } } );
			}
			else
			{
				ShaderPtr shader = m_network->getShader( handle )->copy();
				shader->parameters()[name] = new FloatData( t.value );
				m_network->setShader( handle, std::move( shader ) );
			}
		}

		InternedString addShader( const string &name, const string &handleBase )
		{
			const InternedString handle = uniqueHandle( m_network, handleBase );
			m_network->addShader( handle, new Shader( name, m_type ) );
			return handle;
		}

		ShaderNetwork *m_network;
		const string m_type;

};

// A copy of the material `handle`, and of the DwaBaseMaterials and
// DwaLayerMaterials it blends, whose DwaBaseMaterials light their specular
// transmission lobes with `lightSet` only. Their other inputs are shared.
InternedString unlitTransmissionCopy( ShaderNetwork *network, const InternedString &handle, const InternedString &lightSet )
{
	const Shader *shader = network->getShader( handle );
	const bool base = shader->getName() == "DwaBaseMaterial";
	const InternedString copy = uniqueHandle( network, handle.string() + "Indirect" );
	network->addShader( copy, shader->copy() );

	const auto range = network->inputConnections( handle );
	const vector<ShaderNetwork::Connection> connections( range.begin(), range.end() );
	for( const auto &c : connections )
	{
		if( base && c.destination.name == "transmission_lightset" )
		{
			continue;
		}
		ShaderNetwork::Parameter source = c.source;
		if( !base && ( c.destination.name == "material_A" || c.destination.name == "material_B" ) )
		{
			const string &sourceName = network->getShader( source.shader )->getName();
			if( sourceName == "DwaBaseMaterial" || sourceName == "DwaLayerMaterial" )
			{
				source = { unlitTransmissionCopy( network, source.shader, lightSet ), source.name };
			}
		}
		network->addConnection( { source, { copy, c.destination.name } } );
	}
	if( base )
	{
		network->addConnection( { { lightSet, InternedString() }, { copy, "transmission_lightset" } } );
	}
	return copy;
}

void addTransparentShadows( ShaderNetwork *network )
{
	const ShaderNetwork::Parameter output = network->getOutput();
	const Shader *material = network->getShader( output.shader );
	if( !material )
	{
		return;
	}

	ShadowPresence shadowPresence( network, material->getType() );
	if( !shadowPresence.transmits( output.shader ) )
	{
		// Shadow rays see the material's presence already.
		return;
	}

	const Term presence = shadowPresence.shadowPresence( output.shader );
	const InternedString shadowHandle = uniqueHandle( network, "shadowMaterial" );
	ShaderPtr shadowMaterial = new Shader( "DwaBaseMaterial", material->getType() );
	if( !presence.connected() )
	{
		shadowMaterial->parameters()["presence"] = new FloatData( presence.value );
	}
	network->addShader( shadowHandle, std::move( shadowMaterial ) );
	if( presence.connected() )
	{
		network->addConnection( { presence.source, { shadowHandle, "presence" } } );
	}

	// MoonRay lights a surface only through the shadow rays it sends from
	// each path vertex, not when an indirect ray reaches a light. Those rays
	// now pass through the material, so a vertex in front of it already counts
	// the light behind it, ignoring refraction; lighting the transmission
	// lobes again where an indirect ray hits the material counts the light
	// twice (a dome seen through glass was twice as bright). Indirect rays get
	// a copy whose specular transmission lobes take no direct light, through an
	// empty light set that is `direct_only` : by default MoonRay applies a lobe's
	// light set to the rest of the path too, which left everything seen through
	// the glass unlit. Reflections keep their lights : the vertex before
	// doesn't count those. For a mix, every material it blends is copied that
	// way : DwaLayerMaterial keeps a light set its two materials share. This
	// needs our MoonRay fork (gaffer_moonray-2026.51), which adds all three :
	// `direct_only`, `transmission_lightset` and the shared light sets.
	ShaderNetwork::Parameter indirectMaterial = output;
	if( material->getName() == "DwaBaseMaterial" || material->getName() == "DwaLayerMaterial" )
	{
		const InternedString lightSetHandle = uniqueHandle( network, "noDirectLights" );
		ShaderPtr lightSet = new Shader( "LightSet", material->getType() );
		lightSet->parameters()["direct_only"] = new BoolData( true );
		network->addShader( lightSetHandle, std::move( lightSet ) );
		indirectMaterial = { unlitTransmissionCopy( network, output.shader, lightSetHandle ), InternedString() };
	}

	const InternedString switchHandle = uniqueHandle( network, "shadowSwitch" );
	network->addShader( switchHandle, new Shader( "RaySwitchMaterial", material->getType() ) );
	network->addConnection( { output, { switchHandle, "camera_ray_material" } } );
	for( const char *name : { "indirect_mirror_ray_material", "indirect_glossy_ray_material", "indirect_diffuse_ray_material" } )
	{
		network->addConnection( { indirectMaterial, { switchHandle, name } } );
	}
	network->addConnection( { { shadowHandle, InternedString() }, { switchHandle, "default_material" } } );
	network->setOutput( { switchHandle, InternedString() } );
}

} // namespace

namespace
{

ShaderNetworkPtr convertInternal( const ShaderNetwork *network, bool curves )
{
	const Shader *output = network->outputShader();
	if( !output )
	{
		return nullptr;
	}

	const SurfaceModel *model = surfaceModel( output->getName() );
	const bool bsdfGraph = output->getName() == "ND_surface";
	if( !model && !bsdfGraph )
	{
		msg( Msg::Warning, g_context, fmt::format( "MaterialX surface \"{}\" isn't supported by MoonRay, ignoring the network", output->getName() ) );
		return nullptr;
	}

	ShaderNetworkPtr result = network->copy();
	// Gaffer's own MaterialX networks may connect to vector and colour
	// components; USD networks can't.
	IECoreScene::ShaderNetworkAlgo::addComponentConnectionAdapters( result.get(), "mtlx:" );
	convertSeparates( result.get() );
	convertDots( result.get() );
	convertTopBottomRamps( result.get() );
	convertImages( result.get() );
	if( curves )
	{
		convertCurveImages( result.get() );
		convertCurveTexcoords( result.get() );
	}
	removeMissingInputs( result.get() );
	if( bsdfGraph )
	{
		BSDFConverter( result.get() ).convert();
	}
	else
	{
		SurfaceConverter( result.get(), result->getOutput().shader, *model ).convert();
	}
	addTransparentShadows( result.get() );

	return result;
}

// MaterialX's displacement shaders, as MoonRay's own : `ND_displacement_float`
// moves along the normal (NormalDisplacement, height times `scale`), and
// `ND_displacement_vector3` by a tangent space vector, whose x, y and z are
// the tangent, bitangent and normal (VectorDisplacement in its "tbn" style).
bool convertDisplacementShader( ShaderNetwork *network )
{
	const InternedString handle = network->getOutput().shader;
	const ConstShaderPtr output = network->getShader( handle );
	const bool vector = output->getName() == "ND_displacement_vector3";
	if( !vector && output->getName() != "ND_displacement_float" )
	{
		msg( Msg::Warning, g_context, fmt::format( "MaterialX displacement \"{}\" isn't supported by MoonRay, ignoring the network", output->getName() ) );
		return false;
	}

	const ShaderNetwork::Parameter displacementSource = network->input( { handle, "displacement" } );
	const ShaderNetwork::Parameter scaleSource = network->input( { handle, "scale" } );
	for( const auto &[parameter, source] : { std::pair( "displacement", displacementSource ), std::pair( "scale", scaleSource ) } )
	{
		if( source )
		{
			network->removeConnection( { source, { handle, parameter } } );
		}
	}
	const Data *displacementValue = output->parametersData()->member<Data>( "displacement" );
	const float scale = floatValue( output->parametersData()->member<Data>( "scale" ), 1.0f );

	ShaderPtr displacement;
	if( !vector )
	{
		displacement = new Shader( "NormalDisplacement", output->getType() );
		displacement->parameters()["height"] = new FloatData( floatValue( displacementValue ) );
		displacement->parameters()["zero_value"] = new FloatData( 0.0f );
		displacement->parameters()["height_multiplier"] = new FloatData( scale );
		network->setShader( handle, std::move( displacement ) );
		if( displacementSource )
		{
			network->addConnection( { displacementSource, { handle, "height" } } );
		}
		if( scaleSource )
		{
			network->addConnection( { scaleSource, { handle, "height_multiplier" } } );
		}
		return true;
	}

	auto v3f = runTimeCast<const V3fData>( displacementValue );
	const V3f value = v3f ? v3f->readable() : V3f( 0.0f );
	displacement = new Shader( "VectorDisplacement", output->getType() );
	displacement->parameters()["vector"] = new V3fData( value );
	displacement->parameters()["factor"] = new FloatData( scaleSource ? 1.0f : scale );
	displacement->parameters()["source_space"] = new IntData( 0 ); // tangent
	displacement->parameters()["tangent_space_style"] = new IntData( 1 ); // tbn
	network->setShader( handle, std::move( displacement ) );
	ShaderNetwork::Parameter vectorSource = displacementSource;
	if( scaleSource )
	{
		// `factor` can't be connected : multiply the vector instead.
		const InternedString multiply = uniqueHandle( network, handle.string() + ".scale" );
		ShaderPtr multiplyShader = new Shader( "ND_multiply_vector3FA", output->getType() );
		multiplyShader->parameters()["in1"] = new V3fData( value );
		network->addShader( multiply, std::move( multiplyShader ) );
		if( displacementSource )
		{
			network->addConnection( { displacementSource, { multiply, "in1" } } );
		}
		network->addConnection( { scaleSource, { multiply, "in2" } } );
		vectorSource = { multiply, InternedString() };
	}
	if( vectorSource )
	{
		network->addConnection( { vectorSource, { handle, "vector" } } );
	}
	return true;
}

// MaterialX volumes
// =================
//
// MoonRay's BaseVolume describes a medium by its extinction (`attenuation_color`),
// its scattering albedo (`diffuse_color`), its anisotropy and its emission, where
// MaterialX's VDFs give absorption and scattering coefficients. A VdbGeometry
// multiplies the extinction by its density grid, which MaterialX graphs read
// themselves (with `geompropvalue`) : the extinction is divided by that grid,
// read by an OpenVdbMap, so that the graph's coefficients are the ones rendered.
// The grids the graph reads become OpenVdbMaps too. MoonRay evaluates the
// extinction on a grid baked at the VDB's resolution.

struct VolumeTerm
{
	Color3f value;
	// Connected, for a value only known at render time.
	ShaderNetwork::Parameter source;
};

VolumeTerm volumeTerm( const ShaderNetwork *network, const InternedString &handle, const Shader *shader, const InternedString &name, const Color3f &fallback )
{
	if( const ShaderNetwork::Parameter source = network->input( { handle, name } ) )
	{
		return { Color3f( 1.0f ), source };
	}
	return { colorValue( shader->parametersData()->member<Data>( name ), fallback ), {} };
}

// Adds a MaterialX `<op>_color3` node (or `<op>_color3FA` with a float `b`),
// unless both terms are constants, which are combined here.
VolumeTerm volumeOp( ShaderNetwork *network, const string &op, const VolumeTerm &a, const VolumeTerm &b, const string &handleBase, bool floatB = false )
{
	if( !a.source && !b.source )
	{
		Color3f r;
		for( int i = 0; i < 3; ++i )
		{
			const float x = a.value[i], y = b.value[i];
			r[i] = op == "add" ? x + y : op == "divide" ? ( y != 0.0f ? x / y : 0.0f ) : std::max( x, y );
		}
		return { r, {} };
	}

	const InternedString handle = uniqueHandle( network, handleBase );
	ShaderPtr shader = new Shader( "ND_" + op + "_color3" + ( floatB ? "FA" : "" ), "mtlx:shader" );
	shader->parameters()["in1"] = new Color3fData( a.value );
	if( floatB )
	{
		shader->parameters()["in2"] = new FloatData( b.value[0] );
	}
	else
	{
		shader->parameters()["in2"] = new Color3fData( b.value );
	}
	network->addShader( handle, std::move( shader ) );
	if( a.source )
	{
		network->addConnection( { a.source, { handle, "in1" } } );
	}
	if( b.source )
	{
		network->addConnection( { b.source, { handle, "in2" } } );
	}
	return { Color3f( 1.0f ), { handle, InternedString() } };
}

void setVolumeInput( ShaderNetwork *network, const InternedString &handle, const InternedString &name, const VolumeTerm &term )
{
	ShaderPtr shader = network->getShader( handle )->copy();
	shader->parameters()[name] = new Color3fData( term.source ? Color3f( 1.0f ) : term.value );
	network->setShader( handle, std::move( shader ) );
	if( term.source )
	{
		network->addConnection( { term.source, { handle, name } } );
	}
}

void removeInputConnections( ShaderNetwork *network, const InternedString &handle )
{
	const auto range = network->inputConnections( handle );
	const vector<ShaderNetwork::Connection> connections( range.begin(), range.end() );
	for( const auto &c : connections )
	{
		network->removeConnection( c );
	}
}

ShaderPtr openVdbMap( const string &grid, const Color3f &defaultValue )
{
	ShaderPtr map = new Shader( "OpenVdbMap", "mtlx:shader" );
	map->parameters()["grid_name"] = new StringData( grid );
	map->parameters()["vdb_source"] = new IntData( 1 ); // from OpenVdbGeometry
	map->parameters()["interpolation"] = new IntData( 1 ); // box (trilinear)
	map->parameters()["default_value"] = new Color3fData( defaultValue );
	return map;
}

bool convertVolumeShader( ShaderNetwork *network, const string &densityGrid, const std::vector<string> &grids )
{
	const InternedString handle = network->getOutput().shader;
	const ConstShaderPtr volume = network->getShader( handle );
	if( volume->getName() != "ND_volume" )
	{
		msg( Msg::Warning, g_context, fmt::format( "MaterialX volume \"{}\" isn't supported by MoonRay, ignoring the network", volume->getName() ) );
		return false;
	}

	// The grids the graph reads. Collected first : the network can't be
	// changed while its shaders or connections are iterated.
	vector<std::pair<InternedString, ConstShaderPtr>> gridReaders;
	for( const auto &[shaderHandle, shader] : network->shaders() )
	{
		if( !boost::starts_with( shader->getName(), "ND_geompropvalue_" ) )
		{
			continue;
		}
		const string grid = stringValue( shader->parametersData()->member<Data>( "geomprop" ) );
		if( std::find( grids.begin(), grids.end(), grid ) != grids.end() )
		{
			gridReaders.push_back( { shaderHandle, shader } );
		}
	}
	for( const auto &[shaderHandle, shader] : gridReaders )
	{
		removeInputConnections( network, shaderHandle );
		network->setShader(
			shaderHandle,
			openVdbMap( stringValue( shader->parametersData()->member<Data>( "geomprop" ) ), colorValue( shader->parametersData()->member<Data>( "default" ) ) )
		);
	}

	VolumeTerm absorption = { Color3f( 0.0f ), {} };
	VolumeTerm scattering = { Color3f( 0.0f ), {} };
	VolumeTerm anisotropy = { Color3f( 0.0f ), {} };
	if( const ShaderNetwork::Parameter vdfSource = network->input( { handle, "vdf" } ) )
	{
		const ConstShaderPtr vdf = network->getShader( vdfSource.shader );
		if( vdf->getName() != "ND_anisotropic_vdf" && vdf->getName() != "ND_absorption_vdf" )
		{
			msg( Msg::Warning, g_context, fmt::format( "MaterialX VDF \"{}\" isn't supported by MoonRay, ignoring the network. Only `anisotropic_vdf` and `absorption_vdf` are.", vdf->getName() ) );
			return false;
		}
		absorption = volumeTerm( network, vdfSource.shader, vdf.get(), "absorption", Color3f( 0.0f ) );
		if( vdf->getName() == "ND_anisotropic_vdf" )
		{
			scattering = volumeTerm( network, vdfSource.shader, vdf.get(), "scattering", Color3f( 0.0f ) );
			anisotropy = volumeTerm( network, vdfSource.shader, vdf.get(), "anisotropy", Color3f( 0.0f ) );
		}
	}

	VolumeTerm emission = { Color3f( 0.0f ), {} };
	if( const ShaderNetwork::Parameter edfSource = network->input( { handle, "edf" } ) )
	{
		const ConstShaderPtr edf = network->getShader( edfSource.shader );
		if( edf->getName() == "ND_uniform_edf" )
		{
			emission = volumeTerm( network, edfSource.shader, edf.get(), "color", Color3f( 1.0f ) );
		}
		else
		{
			msg( Msg::Warning, g_context, fmt::format( "MaterialX EDF \"{}\" isn't supported in a MoonRay volume, ignoring it. Only `uniform_edf` is.", edf->getName() ) );
		}
	}

	removeInputConnections( network, handle );
	ShaderPtr baseVolume = new Shader( "BaseVolume", volume->getType() );
	baseVolume->parameters()["attenuation_intensity"] = new FloatData( 1.0f );
	baseVolume->parameters()["attenuation_factor"] = new FloatData( 1.0f );
	baseVolume->parameters()["emission_intensity"] = new FloatData( 1.0f );
	baseVolume->parameters()["anisotropy"] = new FloatData( anisotropy.source ? 1.0f : anisotropy.value[0] );
	network->setShader( handle, std::move( baseVolume ) );

	const string base = handle.string() + ".";
	const VolumeTerm extinction = volumeOp( network, "add", absorption, scattering, base + "extinction" );
	const VolumeTerm albedo = volumeOp(
		network, "divide", scattering,
		volumeOp( network, "max", extinction, { Color3f( 1e-6f ), {} }, base + "extinctionNonZero", /* floatB = */ true ),
		base + "albedo"
	);

	const InternedString densityHandle = uniqueHandle( network, base + "density" );
	network->addShader( densityHandle, openVdbMap( densityGrid, Color3f( 0.0f ) ) );
	const VolumeTerm density = volumeOp(
		network, "max", { Color3f( 1.0f ), { densityHandle, InternedString() } }, { Color3f( 1e-4f ), {} },
		base + "densityNonZero", /* floatB = */ true
	);
	const VolumeTerm attenuation = volumeOp( network, "divide", extinction, density, base + "attenuation" );

	setVolumeInput( network, handle, "attenuation_color", attenuation );
	setVolumeInput( network, handle, "diffuse_color", albedo );
	setVolumeInput( network, handle, "emission_color", emission );
	if( anisotropy.source )
	{
		network->addConnection( { anisotropy.source, { handle, "anisotropy" } } );
	}

	return true;
}

} // namespace

ShaderNetworkPtr MaterialXAlgo::convertDisplacement( const ShaderNetwork *network )
{
	if( !network->outputShader() )
	{
		return nullptr;
	}
	ShaderNetworkPtr result = network->copy();
	IECoreScene::ShaderNetworkAlgo::addComponentConnectionAdapters( result.get(), "mtlx:" );
	convertSeparates( result.get() );
	convertDots( result.get() );
	convertTopBottomRamps( result.get() );
	convertImages( result.get() );
	removeMissingInputs( result.get() );
	if( !convertDisplacementShader( result.get() ) )
	{
		return nullptr;
	}
	return result;
}

ShaderNetworkPtr MaterialXAlgo::convertVolume( const ShaderNetwork *network, const std::string &densityGrid, const std::vector<std::string> &grids )
{
	if( !network->outputShader() )
	{
		return nullptr;
	}
	ShaderNetworkPtr result = network->copy();
	IECoreScene::ShaderNetworkAlgo::addComponentConnectionAdapters( result.get(), "mtlx:" );
	convertSeparates( result.get() );
	convertDots( result.get() );
	convertTopBottomRamps( result.get() );
	convertImages( result.get() );
	removeMissingInputs( result.get() );
	if( !convertVolumeShader( result.get(), densityGrid, grids ) )
	{
		return nullptr;
	}
	return result;
}

ShaderNetworkPtr MaterialXAlgo::convert( const ShaderNetwork *network )
{
	return convertInternal( network, /* curves = */ false );
}

ShaderNetworkPtr MaterialXAlgo::convertForCurves( const ShaderNetwork *network )
{
	if( !readsTexcoords( network ) )
	{
		return nullptr;
	}
	// `convert()` has reported anything else already.
	IECore::MessageHandler::Scope scope( new IECore::NullMessageHandler );
	return convertInternal( network, /* curves = */ true );
}
