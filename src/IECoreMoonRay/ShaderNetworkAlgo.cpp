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

#include "ShaderNetworkAlgo.h"

#include "DataAlgo.h"
#include "TextureCache.h"

#include "IECore/MessageHandler.h"
#include "IECore/SimpleTypedData.h"

#include "boost/algorithm/string/case_conv.hpp"

#include "fmt/format.h"

#include <map>
#include <set>

#include <unordered_map>

using namespace std;
using namespace IECore;
using namespace IECoreScene;
using namespace IECoreMoonRay;
namespace rdl2 = scene_rdl2::rdl2;

namespace
{

const char *g_context = "IECoreMoonRay::ShaderNetworkAlgo";

const rdl2::Attribute *findAttribute( const rdl2::SceneObject *object, const std::string &name )
{
	try
	{
		return object->getSceneClass().getAttribute( name );
	}
	catch( ... )
	{
		return nullptr;
	}
}

// MoonRay multiplies a bound Float, Rgb or Vec2f attribute's value by the map's
// result (a Float by the average of its r, g and b), and doesn't evaluate the map
// at all if the value is zero (`EvalAttribute.cc`). A connection replaces the
// value, so it is set to one. Vec3f, Vec4f, Rgba and matrices take the map's
// result as it is.
void setBoundValue( rdl2::SceneObject *object, const rdl2::Attribute &attribute )
{
	switch( attribute.getType() )
	{
		case rdl2::TYPE_FLOAT :
			object->set( rdl2::AttributeKey<rdl2::Float>( attribute ), 1.0f );
			break;
		case rdl2::TYPE_RGB :
			object->set( rdl2::AttributeKey<rdl2::Rgb>( attribute ), rdl2::Rgb( 1.0f ) );
			break;
		case rdl2::TYPE_VEC2F :
			object->set( rdl2::AttributeKey<rdl2::Vec2f>( attribute ), rdl2::Vec2f( 1.0f ) );
			break;
		default :
			break;
	}
}

using ObjectMap = std::unordered_map<InternedString, rdl2::SceneObject *>;

// The channel of a connection from one component of a map's output (`out.r`,
// `out.g`, `out.b`, or `x`, `y`, `z` for vector outputs), or -1.
int componentIndex( const string &name )
{
	const size_t dot = name.rfind( '.' );
	const string component = dot == string::npos ? name : name.substr( dot + 1 );
	if( component == "r" || component == "x" )
	{
		return 0;
	}
	else if( component == "g" || component == "y" )
	{
		return 1;
	}
	else if( component == "b" || component == "z" )
	{
		return 2;
	}
	return -1;
}

// MoonRay maps have a single colour output, and a Float bound to one takes the
// average of its channels. A connection from one channel (`out.r`, the way
// Gaffer connects a colour to a float) goes through MoonRay's own RgbToFloatMap,
// which picks the channel. One per source and channel.
rdl2::SceneObject *channelMap( rdl2::SceneObject *source, int channel, const ShaderNetwork::Parameter &sourceParameter, const std::string &namePrefix, rdl2::SceneContext &context, ObjectMap &converted )
{
	const InternedString key( sourceParameter.shader.string() + "." + sourceParameter.name.string() );
	auto it = converted.find( key );
	if( it != converted.end() )
	{
		return it->second;
	}

	rdl2::SceneObject *object = context.createSceneObject( "RgbToFloatMap", namePrefix + "/" + key.string() );
	{
		rdl2::SceneObject::UpdateGuard guard( object );
		const rdl2::Attribute *input = findAttribute( object, "input" );
		object->setBinding( *input, source );
		setBoundValue( object, *input );
		object->set( rdl2::AttributeKey<rdl2::Int>( *findAttribute( object, "mode" ) ), channel );
	}
	converted[key] = object;
	return object;
}

rdl2::SceneObject *convertWalk( const ShaderNetwork::Parameter &outputParameter, const ShaderNetwork *network, const std::string &namePrefix, rdl2::SceneContext &context, ObjectMap &converted, TextureCache *textureCache )
{
	auto it = converted.find( outputParameter.shader );
	if( it != converted.end() )
	{
		return it->second;
	}

	const Shader *shader = network->getShader( outputParameter.shader );
	const string objectName = namePrefix + "/" + outputParameter.shader.string();

	rdl2::SceneObject *object = nullptr;
	try
	{
		object = context.createSceneObject( shader->getName(), objectName );
	}
	catch( const std::exception &e )
	{
		msg( Msg::Warning, g_context, fmt::format( "Can't create shader \"{}\" of type \"{}\" : {}", objectName, shader->getName(), e.what() ) );
	}
	converted[outputParameter.shader] = object;
	if( !object )
	{
		return nullptr;
	}

	// Convert upstream shaders first, since an object can't be modified
	// while another one is being updated.
	vector<std::pair<const rdl2::Attribute *, rdl2::SceneObject *>> inputs;
	for( const auto &connection : network->inputConnections( outputParameter.shader ) )
	{
		rdl2::SceneObject *source = convertWalk( connection.source, network, namePrefix, context, converted, textureCache );
		if( !source )
		{
			continue;
		}
		const rdl2::Attribute *attribute = findAttribute( object, connection.destination.name );
		if( !attribute )
		{
			msg( Msg::Warning, g_context, fmt::format( "{} has no parameter \"{}\" (connected from \"{}\")", shader->getName(), connection.destination.name.string(), connection.source.shader.string() ) );
			continue;
		}
		const string &sourceName = connection.source.name.string();
		if( !sourceName.empty() && sourceName != "out" && sourceName != "result" )
		{
			const int channel = componentIndex( sourceName );
			if( channel >= 0 && source->isA<rdl2::Map>() )
			{
				source = channelMap( source, channel, connection.source, namePrefix, context, converted );
			}
			else
			{
				msg( Msg::Warning, g_context, fmt::format( "Connection from \"{}.{}\" : MoonRay shaders have a single output, using it", connection.source.shader.string(), sourceName ) );
			}
		}
		inputs.push_back( { attribute, source } );
	}

	rdl2::SceneObject::UpdateGuard guard( object );
	ShaderNetworkAlgo::setParameters( object, shader, textureCache );
	for( const auto &[attribute, source] : inputs )
	{
		if( attribute->getType() == rdl2::TYPE_SCENE_OBJECT )
		{
			object->set( rdl2::AttributeKey<rdl2::SceneObject *>( *attribute ), source );
		}
		else if( attribute->isBindable() )
		{
			object->setBinding( *attribute, source );
			setBoundValue( object, *attribute );
		}
		else
		{
			msg( Msg::Warning, g_context, fmt::format( "Parameter \"{}.{}\" can't take a connection", shader->getName(), attribute->getName() ) );
		}
	}

	return object;
}

const InternedString g_fileColorspaceParameterName( "file_colorspace" );
const InternedString g_sourceColorSpaceParameterName( "sourceColorSpace" );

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

} // namespace

ShaderNetworkPtr ShaderNetworkAlgo::convertUSDDisplacement( const IECoreScene::ShaderNetwork *network )
{
	const IECoreScene::Shader *surface = network->outputShader();
	if( !surface || surface->getName() != "UsdPreviewSurface" )
	{
		return nullptr;
	}

	const InternedString handle = network->getOutput().shader;
	const ShaderNetwork::Parameter source = network->input( { handle, "displacement" } );
	const FloatData *value = surface->parametersData()->member<FloatData>( "displacement" );
	const float height = value ? value->readable() : 0.0f;
	if( !source && height == 0.0f )
	{
		return nullptr;
	}

	ShaderNetworkPtr result = network->copy();
	// Only the displacement input is kept.
	for( const auto &c : network->inputConnections( handle ) )
	{
		result->removeConnection( c );
	}
	// UsdPreviewSurface displaces along the normal by `displacement`, in object
	// space units, as NormalDisplacement does by `height` from `zero_value`.
	ShaderPtr displacement = new Shader( "NormalDisplacement", surface->getType() );
	displacement->parameters()["height"] = new FloatData( height );
	displacement->parameters()["zero_value"] = new FloatData( 0.0f );
	displacement->parameters()["height_multiplier"] = new FloatData( 1.0f );
	result->setShader( handle, std::move( displacement ) );
	if( source )
	{
		result->addConnection( { source, { handle, "height" } } );
	}
	result->setOutput( { handle, "" } );

	// Only what the displacement uses.
	std::set<InternedString> used = { handle };
	vector<InternedString> toVisit = { handle };
	while( toVisit.size() )
	{
		const InternedString h = toVisit.back();
		toVisit.pop_back();
		for( const auto &c : result->inputConnections( h ) )
		{
			if( used.insert( c.source.shader ).second )
			{
				toVisit.push_back( c.source.shader );
			}
		}
	}
	vector<InternedString> unused;
	for( const auto &[h, shader] : result->shaders() )
	{
		if( !used.count( h ) )
		{
			unused.push_back( h );
		}
	}
	for( const auto &h : unused )
	{
		result->removeShader( h );
	}

	return ShaderNetworkAlgo::convertUSDShaders( result.get() );
}

ShaderNetworkPtr ShaderNetworkAlgo::convertUSDShaders( const IECoreScene::ShaderNetwork *network )
{
	ShaderNetworkPtr result = network->copy();

	vector<InternedString> textures;
	vector<InternedString> uvReaders;
	for( const auto &[handle, shader] : result->shaders() )
	{
		if( shader->getName() == "UsdUVTexture" )
		{
			textures.push_back( handle );
		}
		else if( shader->getName() == "UsdPrimvarReader_float2" && stringValue( shader->parametersData()->member<Data>( "varname" ) ) == "uv" )
		{
			uvReaders.push_back( handle );
		}
	}

	// Gaffer names a mesh's UVs `uv` (IECoreUSD reads USD's `st` as `uv`), and
	// they become the geometry's own UVs, which MoonRay's reader calls `st`.
	for( const auto &handle : uvReaders )
	{
		ShaderPtr reader = result->getShader( handle )->copy();
		reader->parameters()["varname"] = new StringData( "st" );
		result->setShader( handle, std::move( reader ) );
	}

	for( const auto &handle : textures )
	{
		ShaderPtr texture = result->getShader( handle )->copy();

		// IECoreUSD reads the `colorSpace` of `file` into `file_colorspace`. It
		// is the newer way to author it, so it wins over `sourceColorSpace`.
		const string authored = stringValue( texture->parametersData()->member<Data>( g_fileColorspaceParameterName ) );
		texture->parameters().erase( g_fileColorspaceParameterName );
		if( !authored.empty() )
		{
			const string colorSpace = boost::algorithm::to_lower_copy( authored );
			if( colorSpace == "raw" || colorSpace == "lin_rec709" || colorSpace == "linear" )
			{
				texture->parameters()[g_sourceColorSpaceParameterName] = new StringData( "raw" );
			}
			else if( colorSpace == "srgb" || colorSpace == "srgb_texture" )
			{
				texture->parameters()[g_sourceColorSpaceParameterName] = new StringData( "sRGB" );
			}
			else if( colorSpace == "auto" )
			{
				texture->parameters()[g_sourceColorSpaceParameterName] = new StringData( "auto" );
			}
			else
			{
				msg( Msg::Warning, g_context, fmt::format( "\"{}\" : MoonRay's UsdUVTexture can't convert from colour space \"{}\", using the file's values as they are", handle.string(), authored ) );
				texture->parameters()[g_sourceColorSpaceParameterName] = new StringData( "raw" );
			}
		}

		// One copy of the texture per output in use.
		vector<ShaderNetwork::Connection> outputs;
		for( const auto &[destinationHandle, shader] : result->shaders() )
		{
			for( const auto &c : result->inputConnections( destinationHandle ) )
			{
				if( c.source.shader == handle )
				{
					outputs.push_back( c );
				}
			}
		}

		std::map<InternedString, InternedString> copies;
		for( const auto &c : outputs )
		{
			auto it = copies.find( c.source.name );
			if( it == copies.end() )
			{
				const string &output = c.source.name.string();
				ShaderPtr copy = texture->copy();
				if( output == "rgb" || output == "r" || output == "g" || output == "b" || output == "a" )
				{
					copy->parameters()["output_mode"] = new StringData( output );
				}
				else if( !output.empty() )
				{
					msg( Msg::Warning, g_context, fmt::format( "\"{}\" : UsdUVTexture has no output \"{}\"", handle.string(), output ) );
				}
				// The first output keeps the original handle; others get handles of their own.
				InternedString copyHandle = handle;
				if( copies.size() )
				{
					copyHandle = fmt::format( "{}.{}", handle.string(), output );
					for( int i = 1; result->getShader( copyHandle ); ++i )
					{
						copyHandle = fmt::format( "{}.{}{}", handle.string(), output, i );
					}
					const ShaderNetwork::ConnectionRange inputs = result->inputConnections( handle );
					const vector<ShaderNetwork::Connection> inputConnections( inputs.begin(), inputs.end() );
					result->addShader( copyHandle, std::move( copy ) );
					for( const auto &input : inputConnections )
					{
						result->addConnection( { input.source, { copyHandle, input.destination.name } } );
					}
				}
				else
				{
					result->setShader( handle, std::move( copy ) );
				}
				it = copies.insert( { c.source.name, copyHandle } ).first;
			}
			result->removeConnection( c );
			result->addConnection( { { it->second, InternedString() }, c.destination } );
		}
		if( copies.empty() )
		{
			result->setShader( handle, std::move( texture ) );
		}
	}

	return result;
}

void ShaderNetworkAlgo::setParameters( rdl2::SceneObject *object, const IECoreScene::Shader *shader, TextureCache *textureCache )
{
	for( const auto &[name, value] : shader->parameters() )
	{
		const rdl2::Attribute *attribute = findAttribute( object, name );
		if( !attribute )
		{
			msg( Msg::Warning, g_context, fmt::format( "{} has no parameter \"{}\"", shader->getName(), name.string() ) );
			continue;
		}
		if( attribute->getType() == rdl2::TYPE_SCENE_OBJECT || attribute->getType() == rdl2::TYPE_SCENE_OBJECT_VECTOR || attribute->getType() == rdl2::TYPE_SCENE_OBJECT_INDEXABLE )
		{
			// Only set by connections.
			continue;
		}
		auto data = runTimeCast<const Data>( value.get() );
		if( !data )
		{
			continue;
		}
		if( textureCache && TextureCache::isTextureAttribute( object, *attribute ) )
		{
			if( auto path = runTimeCast<const StringData>( data ) )
			{
				const StringDataPtr mapped = new StringData( textureCache->map( path->readable(), object, *attribute ) );
				DataAlgo::setAttribute( object, *attribute, mapped.get() );
				continue;
			}
		}
		DataAlgo::setAttribute( object, *attribute, data );
	}
}

rdl2::SceneObject *ShaderNetworkAlgo::convert( const IECoreScene::ShaderNetwork *network, const std::string &namePrefix, rdl2::SceneContext &context, TextureCache *textureCache )
{
	const ShaderNetwork::Parameter output = network->getOutput();
	if( !output )
	{
		msg( Msg::Warning, g_context, fmt::format( "Network \"{}\" has no output", namePrefix ) );
		return nullptr;
	}
	ObjectMap converted;
	return convertWalk( output, network, namePrefix, context, converted, textureCache );
}
