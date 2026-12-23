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

#include "OutputAlgo.h"

#include "DataAlgo.h"

#include "IECore/MessageHandler.h"
#include "IECore/SimpleTypedData.h"

#include "scene_rdl2/scene/rdl2/RenderOutput.h"

#include "boost/algorithm/string/predicate.hpp"

#include "fmt/format.h"

#include <algorithm>
#include <cstring>

#include <unordered_map>

using namespace std;
using namespace IECore;
using namespace IECoreScene;
using namespace IECoreMoonRay;

namespace rdl2 = scene_rdl2::rdl2;
using RO = rdl2::RenderOutput;

namespace
{

const string g_moonRayPrefix = "moonray:";

int typeChannels( const string &type )
{
	if( type == "float" || type == "int" )
	{
		return 1;
	}
	if( type == "uv" )
	{
		return 2;
	}
	if( type == "color" || type == "vector" || type == "normal" || type == "point" )
	{
		return 3;
	}
	return 0;
}

struct StateVariable
{
	rdl2::Int value;
	int numChannels;
};

const std::unordered_map<string, StateVariable> &stateVariables()
{
	static const std::unordered_map<string, StateVariable> g_stateVariables = {
		{ "P", { RO::STATE_VARIABLE_P, 3 } },
		{ "Ng", { RO::STATE_VARIABLE_NG, 3 } },
		{ "N", { RO::STATE_VARIABLE_N, 3 } },
		{ "St", { RO::STATE_VARIABLE_ST, 2 } },
		{ "dPds", { RO::STATE_VARIABLE_DPDS, 3 } },
		{ "dPdt", { RO::STATE_VARIABLE_DPDT, 3 } },
		{ "dSdx", { RO::STATE_VARIABLE_DSDX, 1 } },
		{ "dSdy", { RO::STATE_VARIABLE_DSDY, 1 } },
		{ "dTdx", { RO::STATE_VARIABLE_DTDX, 1 } },
		{ "dTdy", { RO::STATE_VARIABLE_DTDY, 1 } },
		{ "Wp", { RO::STATE_VARIABLE_WP, 3 } },
		{ "depth", { RO::STATE_VARIABLE_DEPTH, 1 } },
		{ "motionvec", { RO::STATE_VARIABLE_MOTION, 2 } },
	};
	return g_stateVariables;
}

struct Result
{
	rdl2::Int value;
	int numChannels;
};

const std::unordered_map<string, Result> &results()
{
	static const std::unordered_map<string, Result> g_results = {
		{ "alpha", { RO::RESULT_ALPHA, 1 } },
		{ "weight", { RO::RESULT_WEIGHT, 1 } },
		{ "heat_map", { RO::RESULT_HEAT_MAP, 1 } },
		{ "wireframe", { RO::RESULT_WIREFRAME, 1 } },
		{ "beauty_aux", { RO::RESULT_BEAUTY_AUX, 3 } },
		{ "alpha_aux", { RO::RESULT_ALPHA_AUX, 1 } },
	};
	return g_results;
}

// The parts of an output's data.
struct DataParts
{
	string type;
	string name;
};

DataParts split( const string &data )
{
	DataParts result;
	const size_t space = data.find( ' ' );
	if( space == string::npos )
	{
		result.name = data;
	}
	else
	{
		result.type = data.substr( 0, space );
		result.name = data.substr( space + 1 );
	}
	return result;
}

template<typename T>
T parameter( const IECoreScene::Output *output, const char *name, const T &defaultValue )
{
	using DataType = IECore::TypedData<T>;
	if( auto d = output->parametersData()->member<DataType>( name ) )
	{
		return d->readable();
	}
	return defaultValue;
}

string layerName( const InternedString &outputName, const IECoreScene::Output *output, const string &dataName )
{
	const string layer = parameter<string>( output, "layerName", "" );
	if( !layer.empty() )
	{
		return layer;
	}
	if( !dataName.empty() )
	{
		return dataName;
	}
	// Light path expressions aren't names : use the output's, without the
	// "Interactive/" or "Batch/" its presets are registered under.
	const string &n = outputName.string();
	const size_t slash = n.rfind( '/' );
	return slash == string::npos ? n : n.substr( slash + 1 );
}

} // namespace

namespace
{

template<typename T>
string joined( const T *begin, size_t n )
{
	string result;
	for( size_t i = 0; i < n; ++i )
	{
		result += ( i ? " " : "" ) + fmt::format( "{}", begin[i] );
	}
	return result;
}

// MoonRay's Metadata type and value for `data`, or false.
bool headerValue( const Data *data, string &type, string &value )
{
	switch( data->typeId() )
	{
		case IntDataTypeId :
			type = "int"; value = fmt::format( "{}", static_cast<const IntData *>( data )->readable() ); return true;
		case BoolDataTypeId :
			type = "int"; value = static_cast<const BoolData *>( data )->readable() ? "1" : "0"; return true;
		case FloatDataTypeId :
			type = "float"; value = fmt::format( "{}", static_cast<const FloatData *>( data )->readable() ); return true;
		case DoubleDataTypeId :
			type = "double"; value = fmt::format( "{}", static_cast<const DoubleData *>( data )->readable() ); return true;
		case StringDataTypeId :
			type = "string"; value = static_cast<const StringData *>( data )->readable(); return true;
		case V2iDataTypeId :
			type = "v2i"; value = joined( static_cast<const V2iData *>( data )->readable().getValue(), 2 ); return true;
		case V2fDataTypeId :
			type = "v2f"; value = joined( static_cast<const V2fData *>( data )->readable().getValue(), 2 ); return true;
		case V3iDataTypeId :
			type = "v3i"; value = joined( static_cast<const V3iData *>( data )->readable().getValue(), 3 ); return true;
		case V3fDataTypeId :
			type = "v3f"; value = joined( static_cast<const V3fData *>( data )->readable().getValue(), 3 ); return true;
		case Color3fDataTypeId :
			type = "v3f"; value = joined( static_cast<const Color3fData *>( data )->readable().getValue(), 3 ); return true;
		case M33fDataTypeId :
			type = "m33f"; value = joined( static_cast<const M33fData *>( data )->readable().getValue(), 9 ); return true;
		case M44fDataTypeId :
			type = "m44f"; value = joined( static_cast<const M44fData *>( data )->readable().getValue(), 16 ); return true;
		default :
			return false;
	}
}

} // namespace

void OutputAlgo::headerMetadata( const IECoreScene::Output *output, std::vector<std::string> &attributeNames, std::vector<std::string> &types, std::vector<std::string> &values )
{
	static const string g_prefix = "header:";
	for( const auto &[name, data] : output->parameters() )
	{
		if( !boost::starts_with( name.string(), g_prefix ) )
		{
			continue;
		}
		const string attributeName = name.string().substr( g_prefix.size() );
		string type, value;
		if( !headerValue( data.get(), type, value ) )
		{
			msg( Msg::Warning, "IECoreMoonRay::OutputAlgo", fmt::format( "Output \"{}\" : header \"{}\" has a type MoonRay can't write ({})", output->getName(), attributeName, data->typeName() ) );
			continue;
		}
		// A later value replaces an earlier one.
		auto it = std::find( attributeNames.begin(), attributeNames.end(), attributeName );
		if( it != attributeNames.end() )
		{
			const size_t i = it - attributeNames.begin();
			types[i] = type;
			values[i] = value;
			continue;
		}
		attributeNames.push_back( attributeName );
		types.push_back( type );
		values.push_back( value );
	}
}

const std::string &OutputAlgo::idPrimitiveAttribute()
{
	static const string g_name = "gaffer_id";
	return g_name;
}

const std::string &OutputAlgo::instanceIDPrimitiveAttribute()
{
	static const string g_name = "gaffer_instance_id";
	return g_name;
}

const std::string &OutputAlgo::cryptomattePrimitiveAttribute()
{
	static const string g_name = "cryptomatte_object";
	return g_name;
}

namespace
{

// MurmurHash3_x86_32, with a seed of 0, as the Cryptomatte specification uses.
uint32_t murmurHash3( const string &key )
{
	const uint8_t *data = reinterpret_cast<const uint8_t *>( key.data() );
	const size_t length = key.size();
	const size_t numBlocks = length / 4;
	uint32_t h = 0;
	const uint32_t c1 = 0xcc9e2d51;
	const uint32_t c2 = 0x1b873593;
	auto rotl = [] ( uint32_t x, int r ) { return ( x << r ) | ( x >> ( 32 - r ) ); };

	for( size_t i = 0; i < numBlocks; ++i )
	{
		uint32_t k;
		std::memcpy( &k, data + i * 4, 4 );
		k *= c1; k = rotl( k, 15 ); k *= c2;
		h ^= k; h = rotl( h, 13 ); h = h * 5 + 0xe6546b64;
	}

	const uint8_t *tail = data + numBlocks * 4;
	uint32_t k = 0;
	switch( length & 3 )
	{
		case 3 : k ^= tail[2] << 16; [[fallthrough]];
		case 2 : k ^= tail[1] << 8; [[fallthrough]];
		case 1 : k ^= tail[0]; k *= c1; k = rotl( k, 15 ); k *= c2; h ^= k;
	}

	h ^= static_cast<uint32_t>( length );
	h ^= h >> 16; h *= 0x85ebca6b; h ^= h >> 13; h *= 0xc2b2ae35; h ^= h >> 16;
	return h;
}

uint32_t cryptomatteHash( const string &name )
{
	uint32_t hash = murmurHash3( name );
	// Avoid denormals, infinities and NaNs.
	const uint32_t exponent = ( hash >> 23 ) & 255;
	if( exponent == 0 || exponent == 255 )
	{
		hash ^= 1 << 23;
	}
	return hash;
}

} // namespace

float OutputAlgo::cryptomatteID( const std::string &name )
{
	const uint32_t hash = cryptomatteHash( name );
	float result;
	std::memcpy( &result, &hash, sizeof( result ) );
	return result;
}

void OutputAlgo::cryptomatteMetadata( const std::vector<std::string> &names, std::vector<std::string> &attributeNames, std::vector<std::string> &types, std::vector<std::string> &values )
{
	// The key is the start of the MD5 of the layer name, "Cryptomatte", which
	// MoonRay uses for its channels.
	const string prefix = "cryptomatte/c469f99/";
	string manifest = "{";
	for( size_t i = 0; i < names.size(); ++i )
	{
		string escaped;
		for( char c : names[i] )
		{
			if( c == '"' || c == '\\' )
			{
				escaped += '\\';
			}
			escaped += c;
		}
		manifest += fmt::format( "{}\"{}\":\"{:08x}\"", i ? "," : "", escaped, cryptomatteHash( names[i] ) );
	}
	manifest += "}";

	attributeNames = { prefix + "name", prefix + "hash", prefix + "conversion", prefix + "manifest" };
	types = { "string", "string", "string", "string" };
	values = { "Cryptomatte", "MurmurHash3_32", "uint32_to_float32", manifest };
}

OutputAlgo::AOV OutputAlgo::parse( const IECore::InternedString &name, const IECoreScene::Output *output )
{
	AOV result;
	const string &data = output->getData();
	if( data == "rgba" || data == "rgb" )
	{
		result.kind = AOV::Kind::Beauty;
		result.alpha = data == "rgba";
		result.numChannels = result.alpha ? 4 : 3;
		return result;
	}
	if( data == "z" || data == "float Z" )
	{
		result.kind = AOV::Kind::Depth;
		result.layerName = "Z";
		result.numChannels = 1;
		return result;
	}

	const DataParts d = split( data );
	if( d.type == "cryptomatte" && d.name == "object" )
	{
		result.kind = AOV::Kind::RenderOutput;
		result.cryptomatte = true;
		result.layerName = "Cryptomatte";
		return result;
	}
	if( d.type == "float" && ( d.name == "id" || d.name == "instanceID" ) )
	{
		result.kind = AOV::Kind::RenderOutput;
		result.numChannels = 1;
		result.id = true;
		result.idAttribute = d.name == "id" ? idPrimitiveAttribute() : instanceIDPrimitiveAttribute();
		result.layerName = layerName( name, output, d.name );
		return result;
	}
	if( d.type == "lpe" && !d.name.empty() )
	{
		result.kind = AOV::Kind::RenderOutput;
		result.numChannels = 3;
		result.layerName = layerName( name, output, "" );
		return result;
	}

	const int numChannels = typeChannels( d.type );
	if( !numChannels )
	{
		return result;
	}

	if( boost::starts_with( d.name, "shader:" ) || boost::starts_with( d.name, "primvar:" ) )
	{
		const string n = d.name.substr( d.name.find( ':' ) + 1 );
		if( n.empty() )
		{
			return result;
		}
		result.kind = AOV::Kind::RenderOutput;
		result.numChannels = numChannels;
		// Material aov expressions aren't names either.
		result.layerName = layerName( name, output, boost::starts_with( d.name, "primvar:" ) ? n : "" );
		return result;
	}

	auto s = stateVariables().find( d.name );
	if( s != stateVariables().end() )
	{
		result.kind = AOV::Kind::RenderOutput;
		result.numChannels = s->second.numChannels;
		result.layerName = layerName( name, output, d.name );
		return result;
	}

	auto r = results().find( d.name );
	if( r != results().end() )
	{
		result.kind = AOV::Kind::RenderOutput;
		result.numChannels = r->second.numChannels;
		result.layerName = layerName( name, output, d.name );
		return result;
	}

	return result;
}

void OutputAlgo::setRenderOutput( rdl2::SceneObject *renderOutput, const IECoreScene::Output *output, const AOV &aov )
{
	const DataParts d = split( output->getData() );

	renderOutput->set( "active", true );
	renderOutput->set( "channel_name", aov.layerName );
	renderOutput->set( "channel_suffix_mode", rdl2::Int( RO::SUFFIX_MODE_RGB ) );
	renderOutput->set( "channel_format", rdl2::Int( parameter<bool>( output, "halfFloat", false ) ? RO::CHANNEL_FORMAT_HALF : RO::CHANNEL_FORMAT_FLOAT ) );

	if( aov.cryptomatte )
	{
		renderOutput->set( "result", rdl2::Int( RO::RESULT_CRYPTOMATTE ) );
	}
	else if( aov.id )
	{
		renderOutput->set( "result", rdl2::Int( RO::RESULT_PRIMITIVE_ATTRIBUTE ) );
		renderOutput->set( "primitive_attribute", aov.idAttribute );
		renderOutput->set( "primitive_attribute_type", rdl2::Int( RO::PRIMITIVE_ATTRIBUTE_TYPE_FLOAT ) );
	}
	else if( d.type == "lpe" )
	{
		renderOutput->set( "result", rdl2::Int( RO::RESULT_LIGHT_AOV ) );
		renderOutput->set( "lpe", d.name );
	}
	else if( boost::starts_with( d.name, "shader:" ) )
	{
		renderOutput->set( "result", rdl2::Int( RO::RESULT_MATERIAL_AOV ) );
		renderOutput->set( "material_aov", d.name.substr( 7 ) );
	}
	else if( boost::starts_with( d.name, "primvar:" ) )
	{
		renderOutput->set( "result", rdl2::Int( RO::RESULT_PRIMITIVE_ATTRIBUTE ) );
		renderOutput->set( "primitive_attribute", d.name.substr( 8 ) );
		rdl2::Int type = RO::PRIMITIVE_ATTRIBUTE_TYPE_FLOAT;
		if( d.type == "uv" )
		{
			type = RO::PRIMITIVE_ATTRIBUTE_TYPE_VEC2F;
		}
		else if( d.type == "color" )
		{
			type = RO::PRIMITIVE_ATTRIBUTE_TYPE_RGB;
		}
		else if( aov.numChannels == 3 )
		{
			type = RO::PRIMITIVE_ATTRIBUTE_TYPE_VEC3F;
		}
		renderOutput->set( "primitive_attribute_type", type );
	}
	else if( auto s = stateVariables().find( d.name ); s != stateVariables().end() )
	{
		renderOutput->set( "result", rdl2::Int( RO::RESULT_STATE_VARIABLE ) );
		renderOutput->set( "state_variable", s->second.value );
	}
	else if( auto r = results().find( d.name ); r != results().end() )
	{
		renderOutput->set( "result", r->second.value );
	}

	// Gaffer's filter names that MoonRay has. Other filters are pixel filters,
	// which MoonRay sets for the whole image (`pixel_filter` option).
	const string filter = parameter<string>( output, "filter", "" );
	static const std::unordered_map<string, rdl2::Int> g_mathFilters = {
		{ "closest", RO::MATH_FILTER_CLOSEST },
		{ "min", RO::MATH_FILTER_MIN },
		{ "max", RO::MATH_FILTER_MAX },
		{ "sum", RO::MATH_FILTER_SUM },
		{ "zmin", RO::MATH_FILTER_MIN },
	};
	auto f = g_mathFilters.find( filter );
	renderOutput->set( "math_filter", aov.id ? rdl2::Int( RO::MATH_FILTER_CLOSEST ) : f != g_mathFilters.end() ? f->second : rdl2::Int( RO::MATH_FILTER_AVG ) );

	for( const auto &[parameterName, value] : output->parameters() )
	{
		if( !boost::starts_with( parameterName.string(), g_moonRayPrefix ) )
		{
			continue;
		}
		// Warns if there is no such attribute, or the value doesn't fit it.
		if( auto data = runTimeCast<const IECore::Data>( value.get() ) )
		{
			DataAlgo::setAttribute( renderOutput, parameterName.string().substr( g_moonRayPrefix.size() ), data );
		}
	}
}
