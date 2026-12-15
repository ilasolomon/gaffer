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
#include "IECore/SimpleTypedData.h"

#include "boost/algorithm/string/case_conv.hpp"
#include "boost/algorithm/string/join.hpp"
#include "boost/algorithm/string/predicate.hpp"

#include "fmt/format.h"

#include <map>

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
			"transmission_dispersion", "transmission_extra_roughness", "subsurface", "coat_color", "coat_anisotropy",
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
			{ "sheen", new FloatData( 0.0f ) }, { "sheen_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "sheen_roughness", new FloatData( 0.3f ) },
			{ "coat", new FloatData( 0.0f ) }, { "coat_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "coat_roughness", new FloatData( 0.1f ) }, { "coat_anisotropy", new FloatData( 0.0f ) },
			{ "coat_rotation", new FloatData( 0.0f ) }, { "coat_IOR", new FloatData( 1.5f ) },
			{ "coat_affect_color", new FloatData( 0.0f ) }, { "coat_affect_roughness", new FloatData( 0.0f ) },
			{ "thin_film_thickness", new FloatData( 0.0f ) },
			{ "emission", new FloatData( 0.0f ) }, { "emission_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "opacity", new Color3fData( Color3f( 1.0f ) ) }, { "thin_walled", new BoolData( false ) },
		} )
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
			"subsurface_weight", "coat_color", "coat_roughness_anisotropy", "thin_film_weight",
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
			{ "subsurface_weight", new FloatData( 0.0f ) },
			{ "fuzz_weight", new FloatData( 0.0f ) }, { "fuzz_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "fuzz_roughness", new FloatData( 0.5f ) },
			{ "coat_weight", new FloatData( 0.0f ) }, { "coat_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "coat_roughness", new FloatData( 0.0f ) }, { "coat_roughness_anisotropy", new FloatData( 0.0f ) },
			{ "coat_ior", new FloatData( 1.6f ) },
			{ "thin_film_weight", new FloatData( 0.0f ) },
			{ "emission_luminance", new FloatData( 0.0f ) }, { "emission_color", new Color3fData( Color3f( 1.0f ) ) },
			{ "geometry_opacity", new FloatData( 1.0f ) }, { "geometry_thin_walled", new BoolData( false ) },
		} )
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

			product( "albedo", m.baseWeight, m.baseColor );
			copyFloat( "diffuse_roughness", m.diffuseRoughness );
			copyFloat( "metallic", m.metalness );
			product( "metallic_color", m.baseWeight, m.baseColor );
			copyColor( "metallic_edge_color", m.specularColor );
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
				copyFloat( "fuzz", m.fuzzWeight );
				copyColor( "fuzz_albedo", m.fuzzColor );
				copyFloat( "fuzz_roughness", m.fuzzRoughness );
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

} // namespace

ShaderNetworkPtr MaterialXAlgo::convert( const ShaderNetwork *network )
{
	const Shader *output = network->outputShader();
	if( !output )
	{
		return nullptr;
	}

	const SurfaceModel *model = surfaceModel( output->getName() );
	if( !model )
	{
		if( output->getName() == "ND_surface" )
		{
			msg( Msg::Warning, g_context, "MaterialX BSDF graphs (\"ND_surface\") aren't supported by MoonRay yet, ignoring the network" );
		}
		else
		{
			msg( Msg::Warning, g_context, fmt::format( "MaterialX surface \"{}\" isn't supported by MoonRay, ignoring the network", output->getName() ) );
		}
		return nullptr;
	}

	ShaderNetworkPtr result = network->copy();
	// Gaffer's own MaterialX networks may connect to vector and colour
	// components; USD networks can't.
	IECoreScene::ShaderNetworkAlgo::addComponentConnectionAdapters( result.get(), "mtlx:" );
	convertSeparates( result.get() );
	convertDots( result.get() );
	convertImages( result.get() );
	SurfaceConverter( result.get(), result->getOutput().shader, *model ).convert();

	return result;
}
