//////////////////////////////////////////////////////////////////////////
//
//  Copyright (c) 2025, Alex Fuller. All rights reserved.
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

#include "IECoreMaterialX/ShaderNetworkAlgo.h"

#include "IECoreMaterialX/CompileAlgo.h"

#include "IECore/LRUCache.h"
#include "IECore/MurmurHash.h"
#include "IECore/MessageHandler.h"
#include "IECore/SearchPath.h"
#include "IECore/SimpleTypedData.h"
#include "IECore/VectorTypedData.h"

#include "IECoreScene/ShaderNetworkAlgo.h"

#include "OSL/oslquery.h"

#include "MaterialXCore/Node.h"
#include "MaterialXCore/Document.h"
#include "MaterialXFormat/Environ.h"
#include "MaterialXFormat/Util.h"
#include "MaterialXFormat/XmlIo.h"
#include "MaterialXGenShader/Shader.h"
#include "MaterialXGenShader/Util.h"
#include "MaterialXGenOsl/OslShaderGenerator.h"
#include "MaterialXRender/Util.h"

#include "boost/algorithm/string.hpp"
#include "boost/algorithm/string/predicate.hpp"
#include "boost/container/flat_map.hpp"
#include "boost/regex.hpp"

#include "fmt/format.h"

#include <array>
#include <tuple>
#include <unordered_map>
#include <unordered_set>

using namespace std;
using namespace IECore;
using namespace IECoreScene;
using namespace IECoreMaterialX;

namespace mx = MaterialX;
namespace fs = std::filesystem;
namespace
{

const InternedString g_arnoldRendererName( "arnold" );
const InternedString g_cyclesRendererName( "cycles" );
const InternedString g_rendermanRendererName( "renderman" );

const InternedString g_inParameter( "in" );
const InternedString g_in1Parameter( "in1" );
const InternedString g_in2Parameter( "in2" );
const InternedString g_in3Parameter( "in3" );
const InternedString g_in4Parameter( "in4" );

const InternedString g_outParameter( "out" );
const InternedString g_outrParameter( "outr" );
const InternedString g_outgParameter( "outg" );
const InternedString g_outbParameter( "outb" );
const InternedString g_outDotrgbParameter( "out.rgb" );
const InternedString g_outDotaParameter( "out.a" );
const InternedString g_outxParameter( "outx" );
const InternedString g_outyParameter( "outy" );
const InternedString g_outDotxParameter( "out.x" );
const InternedString g_outDotyParameter( "out.y" );
const InternedString g_outDotzParameter( "out.z" );
const InternedString g_outDotwParameter( "out.w" );

const InternedString g_resultParameter( "result" );
const InternedString g_attributeParameter( "attribute" );
const InternedString g_UVParameter( "UV" );
const InternedString g_varnameParameter( "varname" );
const InternedString g_typeParameter( "type" );
const InternedString g_resultRParameter( "resultR" );
const InternedString g_resultGParameter( "resultG" );
const InternedString g_surfaceParameter( "surface" );
const InternedString g_opacityModeParameter( "opacityMode" );

const InternedString g_separateColorShaderName( "separate_color" );
const InternedString g_separateVectorShaderName( "separate_vector" );
const InternedString g_combineColorShaderName( "combine_color" );
const InternedString g_combineVectorShaderName( "combine_vector" );

const InternedString g_usdPreviewSurfaceShader( "UsdPreviewSurface" );
const InternedString g_mtlxUsdPreviewSurfaceShader( "ND_UsdPreviewSurface_surfaceshader" );


const InternedString g_mtlxUVTextureShader( "ND_UsdUVTexture" );
const InternedString g_sourceColorSpaceParameter( "sourceColorSpace" );
const InternedString g_fileColorspaceParameter( "file_colorspace" );

const InternedString g_mtlxVector2Type( "vector2" );
const InternedString g_mtlxVector4Type( "vector4" );
const InternedString g_mtlxColor4Type( "color4" );
const InternedString g_mtlxSurfaceShaderType( "surfaceshader" );

// For backwards-compatibility translation
const InternedString g_inxParameter( "inx" );
const InternedString g_inyParameter( "iny" );
const InternedString g_mtlxAtan2FloatShader( "ND_atan2_float" );
const InternedString g_mtlxAtan2Vector2Shader( "ND_atan2_vector2" );
const InternedString g_mtlxAtan2Vector3Shader( "ND_atan2_vector3" );
const InternedString g_mtlxAtan2Vector4Shader( "ND_atan2_vector4" );

const string g_usdNamePrefix( "Usd" );
const string g_mtlxNDNamePrefix( "ND_" );
//const string g_mtlxNDImageNamePrefix( "ND_image" );
//const string g_mtlxNDTexcoordNamePrefix( "ND_texcoord" );
//const string g_mtlxNDGeompropvaluePrefix( "ND_geompropvalue" );

const string g_mtlxPrefix( "mtlx:" );
const string g_mtlxVector2Suffix( "vector2" );
const string g_mtlxVector4Suffix( "vector4" );
const string g_mtlxColor4Suffix( "color4" );
const string g_oslShader( "osl:shader" );

const string g_mtlxUsdTransform2dShader( "ND_UsdTransform2d" );
//const string g_mtlxGeompropvalueVector2Shader( "ND_geompropvalue_vector2" );

// Use these converter adapters to smooth out rough edging
// for vector2/vector4/color4 structs are used when MaterialX
// translates these to OSL inputs and outputs.
const string g_mtlxCombine3Color3Shader( "ND_combine3_color3" );
const string g_mtlxCombine3Vector3Shader( "ND_combine3_vector3" );
const string g_mtlxSeparate3Color3Shader( "ND_separate3_color3" );
const string g_mtlxSeparate3Vector3Shader( "ND_separate3_vector3" );

// TODO: Our way of detecting the type by checking the suffix name color4
// fails miserably sometimes, need to find a better way.
const string g_mtlxGltfImageColor4Shader( "ND_gltf_image_color4_color4_1_0" );

const string g_usdTransform2dShader( "UsdTransform2d" );
const string g_usdPrimvarReaderPrefix( "UsdPrimvarReader_" );
const string g_usdPrimvarReaderFloat2Shader( "UsdPrimvarReader_float2" );
const string g_usdPrimvarReaderFloat4Shader( "UsdPrimvarReader_float4" );

const string g_presenceName( "presence" );

// Convert any USD shader nodes into their named equivalents in MaterialX
boost::container::flat_map<string, string> g_nameOverrides = {
	{ "UsdPreviewSurface", "ND_UsdPreviewSurface_surfaceshader" },
	{ "UsdTransform2d", "ND_UsdTransform2d" },
	{ "UsdUVTexture", "ND_UsdUVTexture" },
	{ "UsdPrimvarReader_float", "ND_UsdPrimvarReader_float" },
	{ "UsdPrimvarReader_float2", "ND_UsdPrimvarReader_vector2" },
	{ "UsdPrimvarReader_float3", "ND_UsdPrimvarReader_vector3" },
	{ "UsdPrimvarReader_float4", "ND_UsdPrimvarReader_vector4" },
	{ "UsdPrimvarReader_point", "ND_UsdPrimvarReader_vector3" },
	{ "UsdPrimvarReader_vector", "ND_UsdPrimvarReader_vector3" },
	{ "UsdPrimvarReader_normal", "ND_UsdPrimvarReader_vector3" },
	{ "UsdPrimvarReader_int", "ND_UsdPrimvarReader_integer" },
	{ "UsdPrimvarReader_string", "ND_UsdPrimvarReader_string" },
#if MATERIALX_MAJOR_VERSION == 1 && MATERIALX_MINOR_VERSION >= 39
	// TODO: Look into seeing if there's an automatic way to detect old nodes
	// and upgrade them to their newer names? Might be something for usdMtlx to address...
	// https://github.com/AcademySoftwareFoundation/MaterialX/releases/tag/v1.39.0
	{ "ND_normalmap", "ND_normalmap_float"},
#endif
};

array<InternedString, 4> g_inComponents = { { g_in1Parameter, g_in2Parameter, g_in3Parameter, g_in4Parameter } };

using ParamMap = std::map<InternedString, vector<const OSL::OSLQuery::Parameter*>>;
using StructParamMap = std::map<InternedString, const OSL::OSLQuery::Parameter*>;
// Component parameter names of struct outputs, keyed by the struct name.
using OutParamNames = std::map<InternedString, vector<InternedString>>;

fs::path shaderCacheGetter( const std::string &shaderName, size_t &cost )
{
	cost = 1;
	const char *oslShaderPaths = getenv( "OSL_SHADER_PATHS" );
	SearchPath searchPath( oslShaderPaths ? oslShaderPaths : "" );
	std::string lookupName = fmt::format( "__mtlx/__{}", shaderName );
	boost::filesystem::path path = searchPath.find( lookupName + ".oso" );
	if( path.empty() )
	{
		try
		{
			return IECoreMaterialX::ShaderNetworkAlgo::convertToOSO( lookupName, shaderName );
		}
		catch( const std::exception &e )
		{
			msg(
				Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
				fmt::format( "Couldn't convert MaterialX shader \"{}\" : {}", lookupName, e.what() )
			);
			return {};
		}
		catch( ... )
		{
			msg(
				Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
				fmt::format( "Couldn't convert MaterialX shader \"{}\".", lookupName )
			);
			return {};
		}
	}
	else
	{
		return path.generic_string();
	}
}

typedef IECore::LRUCache<std::string, fs::path> ShaderSearchPathCache;
ShaderSearchPathCache g_shaderSearchPathCache( shaderCacheGetter, 10000 );

// Arnold
// ======
//
// Arnold's OSL doesn't provide the closures that the MaterialX OSL shaders call
// (`oren_nayar_diffuse_bsdf()`, `dielectric_bsdf()`, `layer()`...) as builtins :
// its own `stdosl.h` defines them as functions of Arnold's closures. So shaders
// with closure outputs are compiled a second time for Arnold, against that header.

// - MaterialX 1.39 calls the OSL 1.14 form of `subsurface_bssrdf()`, with a mean free
//   path, which Arnold's `stdosl.h` doesn't declare.
// - Arnold's builtin `conductor_bsdf()` ignores `ior` and `extinction` (every metal is
//   grey), so calls to it are redirected to Arnold's `metal()` closure, as Arnold's own
//   MaterialX implementation does. The thin film is ignored.
// - `__GAFFER_ARNOLD__` is defined, for Gaffer's OSL implementations that differ for
//   Arnold (`mx_anisotropic_vdf.osl`).
const std::string g_arnoldCompatibilityCode = R"(
#define __GAFFER_ARNOLD__
closure color subsurface_bssrdf( normal N, color albedo, color radius, float anisotropy )
{
	return randomwalk_bssrdf( vector( radius ), albedo, anisotropy );
}
closure color __gafferConductorBSDF( normal N, vector U, float roughness_x, float roughness_y, color ior, color extinction, string distribution )
{
	return metal( distribution, N, U, ior, extinction, roughness_x, roughness_y );
}
closure color __gafferConductorBSDF( normal N, vector U, float roughness_x, float roughness_y, color ior, color extinction, string distribution, string label1, float value1, string label2, float value2 )
{
	return metal( distribution, N, U, ior, extinction, roughness_x, roughness_y );
}
)";

const boost::regex g_conductorBSDFCall( R"(\bconductor_bsdf\s*\()" );

std::string arnoldIncludePath()
{
	const char *arnoldRoot = getenv( "ARNOLD_ROOT" );
	if( !arnoldRoot )
	{
		return "";
	}
	const fs::path includePath = fs::path( arnoldRoot ) / "osl" / "include";
	return fs::exists( includePath / "stdosl.h" ) ? includePath.generic_string() : "";
}

fs::path arnoldShaderCacheGetter( const std::string &shaderName, size_t &cost )
{
	cost = 1;
	static const std::string includePath = arnoldIncludePath();
	if( includePath.empty() )
	{
		return {};
	}

	try
	{
		const std::string source = IECoreMaterialX::ShaderNetworkAlgo::convertToOSL( fmt::format( "__mtlx/__{}", shaderName ), shaderName );
		if( source.empty() )
		{
			return {};
		}
		const std::string arnoldSource = g_arnoldCompatibilityCode + boost::regex_replace( source, g_conductorBSDFCall, "__gafferConductorBSDF(" );
		// The compiled shader is cached by name, so the name includes a hash of the code
		// and of Arnold's `stdosl.h` location, to recompile when either changes.
		IECore::MurmurHash h;
		h.append( arnoldSource );
		h.append( includePath );
		return IECoreMaterialX::CompileAlgo::compile( fmt::format( "{}_arnold_{}", shaderName, h.toString().substr( 0, 12 ) ), arnoldSource, { includePath } );
	}
	catch( const std::exception &e )
	{
		msg(
			Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
			fmt::format( "Couldn't compile MaterialX shader \"{}\" for Arnold : {}", shaderName, e.what() )
		);
		return {};
	}
}

ShaderSearchPathCache g_arnoldShaderCache( arnoldShaderCacheGetter, 10000 );

// Cycles
// ======
//
// Cycles' OSL microfacet closures (`conductor_bsdf()`, `dielectric_bsdf()`,
// `generalized_schlick_bsdf()`) lose the energy of multiple scattering with the
// `ggx` distribution MaterialX asks for, and only compensate it with Cycles'
// own `multi_ggx` : at roughness 0.5, a gold conductor was 0.7 of MoonRay,
// RenderMan and Arnold, which compensate it, as MaterialX's GLSL reference
// does. So shaders with closure outputs are compiled a second time for Cycles,
// with calls to those closures going through functions that ask for
// `multi_ggx` instead. The MaterialX graphs keep `ggx`. MaterialX always passes
// the thin film as the same two keyword arguments.
//
// The dielectric's IOR is also inverted on back faces : MaterialX passes it as
// it is and expects the closure to invert it when a ray leaves the object, as
// MaterialX's GLSL reference does, but Cycles 5.1's `dielectric_bsdf()` closure
// doesn't (Cycles' own glass shader inverts it before the closure), so MaterialX
// glass bent light the wrong way on the way out, like a lens (Cycles fixed its
// closure in blender/blender PR #162634).
//
// And a dielectric that only transmits (MaterialX's `scatter_mode` "T") goes
// through `generalized_schlick_bsdf()` without a Fresnel term. MaterialX layers
// the reflection over it (`standard_surface`, `open_pbr_surface`), and the layer
// takes the reflected energy away from the transmission, as MaterialX's GLSL
// reference does; Cycles' `dielectric_bsdf()` takes the Fresnel away from its
// transmission too, so these glasses lost it twice (OpenPBR glass was 0.85 of
// Arnold). A negative exponent gives Cycles the IOR to refract with.
const std::string g_cyclesCompatibilityCode = R"(
string __gafferDistribution( string distribution )
{
	return distribution == "ggx" ? "multi_ggx" : distribution;
}
closure color __gafferConductorBSDF( normal N, vector U, float roughness_x, float roughness_y, color ior, color extinction, string distribution )
{
	return conductor_bsdf( N, U, roughness_x, roughness_y, ior, extinction, __gafferDistribution( distribution ) );
}
closure color __gafferConductorBSDF( normal N, vector U, float roughness_x, float roughness_y, color ior, color extinction, string distribution, string label1, float value1, string label2, float value2 )
{
	return conductor_bsdf( N, U, roughness_x, roughness_y, ior, extinction, __gafferDistribution( distribution ), "thinfilm_thickness", value1, "thinfilm_ior", value2 );
}
closure color __gafferDielectricBSDF( normal N, vector U, color reflection_tint, color transmission_tint, float roughness_x, float roughness_y, float ior, string distribution )
{
	float eta = backfacing() ? 1.0 / ior : ior;
	if( reflection_tint == color( 0 ) )
	{
		return generalized_schlick_bsdf( N, U, color( 0 ), transmission_tint, roughness_x, roughness_y, color( 0 ), color( 0 ), -eta, __gafferDistribution( distribution ) );
	}
	return dielectric_bsdf( N, U, reflection_tint, transmission_tint, roughness_x, roughness_y, eta, __gafferDistribution( distribution ) );
}
closure color __gafferDielectricBSDF( normal N, vector U, color reflection_tint, color transmission_tint, float roughness_x, float roughness_y, float ior, string distribution, string label1, float value1, string label2, float value2 )
{
	float eta = backfacing() ? 1.0 / ior : ior;
	if( reflection_tint == color( 0 ) )
	{
		// The thin film only changes the Fresnel, which a transmission without one doesn't have.
		return generalized_schlick_bsdf( N, U, color( 0 ), transmission_tint, roughness_x, roughness_y, color( 0 ), color( 0 ), -eta, __gafferDistribution( distribution ) );
	}
	return dielectric_bsdf( N, U, reflection_tint, transmission_tint, roughness_x, roughness_y, eta, __gafferDistribution( distribution ), "thinfilm_thickness", value1, "thinfilm_ior", value2 );
}
closure color __gafferGeneralizedSchlickBSDF( normal N, vector U, color reflection_tint, color transmission_tint, float roughness_x, float roughness_y, color f0, color f90, float exponent, string distribution )
{
	return generalized_schlick_bsdf( N, U, reflection_tint, transmission_tint, roughness_x, roughness_y, f0, f90, exponent, __gafferDistribution( distribution ) );
}
closure color __gafferGeneralizedSchlickBSDF( normal N, vector U, color reflection_tint, color transmission_tint, float roughness_x, float roughness_y, color f0, color f90, float exponent, string distribution, string label1, float value1, string label2, float value2 )
{
	return generalized_schlick_bsdf( N, U, reflection_tint, transmission_tint, roughness_x, roughness_y, f0, f90, exponent, __gafferDistribution( distribution ), "thinfilm_thickness", value1, "thinfilm_ior", value2 );
}
)";

const boost::regex g_dielectricBSDFCall( R"(\bdielectric_bsdf\s*\()" );
const boost::regex g_generalizedSchlickBSDFCall( R"(\bgeneralized_schlick_bsdf\s*\()" );

fs::path cyclesShaderCacheGetter( const std::string &shaderName, size_t &cost )
{
	cost = 1;
	try
	{
		const std::string source = IECoreMaterialX::ShaderNetworkAlgo::convertToOSL( fmt::format( "__mtlx/__{}", shaderName ), shaderName );
		if( source.empty() )
		{
			return {};
		}
		std::string cyclesSource = boost::regex_replace( source, g_conductorBSDFCall, "__gafferConductorBSDF(" );
		cyclesSource = boost::regex_replace( cyclesSource, g_dielectricBSDFCall, "__gafferDielectricBSDF(" );
		cyclesSource = boost::regex_replace( cyclesSource, g_generalizedSchlickBSDFCall, "__gafferGeneralizedSchlickBSDF(" );
		if( cyclesSource == source )
		{
			// No microfacet closures : the shared shader does.
			return {};
		}
		cyclesSource = g_cyclesCompatibilityCode + cyclesSource;
		IECore::MurmurHash h;
		h.append( cyclesSource );
		return IECoreMaterialX::CompileAlgo::compile( fmt::format( "{}_cycles_{}", shaderName, h.toString().substr( 0, 12 ) ), cyclesSource );
	}
	catch( const std::exception &e )
	{
		msg(
			Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
			fmt::format( "Couldn't compile MaterialX shader \"{}\" for Cycles : {}", shaderName, e.what() )
		);
		return {};
	}
}

ShaderSearchPathCache g_cyclesShaderCache( cyclesShaderCacheGetter, 10000 );

bool hasClosureOutput( const OSL::OSLQuery &query )
{
	for( size_t i = 0; i < query.nparams(); ++i )
	{
		const OSL::OSLQuery::Parameter *parameter = query.getparam( i );
		if( parameter->isoutput && parameter->isclosure )
		{
			return true;
		}
	}
	return false;
}

const InternedString remapOutputParameterName( const InternedString name, const InternedString shaderName )
{
	if( shaderName == g_usdPreviewSurfaceShader && name == g_surfaceParameter )
	{
		return g_outParameter;
	}
	else if( name == g_resultParameter )
	{
		auto typeIt = g_nameOverrides.find( shaderName.string() );
		if( typeIt != g_nameOverrides.end() )
		{
			return g_outParameter;
		}
	}

	return name;
}

// For 'upgrading' parameter names eg. USD files with older published MaterialX files
// TODO: Can MaterialX itself or usdMtlx do the upgrading when loading in a USD file?
const InternedString getParameterName( const InternedString &shaderName, const InternedString &parameterName )
{
#if MATERIALX_MAJOR_VERSION == 1 && MATERIALX_MINOR_VERSION >= 39
	if( shaderName == g_mtlxAtan2FloatShader ||
		shaderName == g_mtlxAtan2Vector2Shader ||
		shaderName == g_mtlxAtan2Vector3Shader ||
		shaderName == g_mtlxAtan2Vector4Shader )
	{
		if( parameterName == g_in1Parameter )
		{
			return g_inyParameter;
		}
		if( parameterName == g_in2Parameter )
		{
			return g_inxParameter;
		}
	}
#endif
	if( shaderName == g_mtlxUVTextureShader && parameterName == g_sourceColorSpaceParameter )
	{
		return g_fileColorspaceParameter;
	}
	return parameterName;
}

void replaceMtlxShader( ShaderNetwork *network, InternedString handle, ShaderPtr &&newShader, const OutParamNames &outParamMap )
{
	const InternedString shaderName = network->getShader( handle )->getName();

	// Replace original shader with the new.
	network->setShader( handle, std::move( newShader ) );

	// When replacing the output shader, remap the network output parameter name.
	ShaderNetwork::Parameter outParameter = network->getOutput();
	if( outParameter.shader == handle )
	{
		// If the output is a vector2 or vector4, these are structs with separated components
		// that we need to take the first 2 or 3 float values and connect them into a combiner.
		InternedString parameterName = remapOutputParameterName( outParameter.name, shaderName );
		auto typeIt = outParamMap.find( parameterName );
		if( typeIt != outParamMap.end() )
		{
			// color4 has out.rgb + out.a form, so just use out.rgb
			if( typeIt->second.size() == 2 && typeIt->second[0] == g_outDotrgbParameter )
			{
				outParameter.name = g_outDotrgbParameter;
			}
			else
			{
				fs::path combinePath = g_shaderSearchPathCache.get( g_mtlxCombine3Color3Shader );
				ShaderPtr combine = new Shader( combinePath.replace_extension().generic_string(), g_oslShader );
				InternedString combineHandle = network->addShader( g_combineColorShaderName, std::move( combine ) );
				for( size_t i = 0; i < typeIt->second.size() && i < g_inComponents.size(); ++i )
				{
					network->addConnection( { { outParameter.shader, typeIt->second[i] }, { combineHandle, g_inComponents[i] } } );
				}
				outParameter.shader = combineHandle;
				outParameter.name = g_outParameter;
			}
		}
		else
		{
			outParameter.name = parameterName;
		}
		network->setOutput( outParameter );
	}

	IECore::msg(
		IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
		fmt::format(
			"Replaced MaterialX node `{}` with an OSL implementation.",
			shaderName
		)
	);
}

// Remaps the connections from the outputs of a replaced shader, splitting struct outputs into
// their components and renaming plain outputs. This must run after _all_ shaders have been
// replaced, because a converted downstream shader remaps its own input connections from the
// original network, and would fail to find connections that had already been changed here.
void remapOutputConnections( ShaderNetwork *network, InternedString handle, InternedString shaderName, const OutParamNames &outParamMap )
{
	// Iterating over a copy because we will modify the range during iteration.
	ShaderNetwork::ConnectionRange range = network->outputConnections( handle );
	vector<ShaderNetwork::Connection> outputConnections( range.begin(), range.end() );
	for( auto &c : outputConnections )
	{
		InternedString parameterName = remapOutputParameterName( c.source.name, shaderName );
		auto typeIt = outParamMap.find( parameterName );
		if( typeIt != outParamMap.end() )
		{
			// color4 has out.rgb + out.a form, so just use out.rgb (unless it has been done already)
			if( c.source.name != g_outDotrgbParameter &&
				typeIt->second.size() == 2 &&
				typeIt->second[0] == g_outDotrgbParameter )
			{
				IECore::msg(
					IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
					fmt::format(
						"Remapped color4 struct connection `{}.{}` -> `{}.{}` into `{}->{}`, but skipping `{}`",
						c.source.shader.string(), c.source.name.string(), c.destination.shader.string(), c.destination.name.string(),
						g_outDotrgbParameter.string(),  c.destination.name.string(), g_outDotaParameter.string()
					)
				);

				// Unfortunately Renderman seems to not resolve color4 outputs eg. out.rgb so this
				// needs further investigation, or avoid any color4/vector4 output nodes?
				network->removeConnection( c );
				c.source.name = g_outDotrgbParameter;
				network->addConnection( c );
			}
			else if( typeIt->second.size() == 2 && typeIt->second[0] == g_outDotxParameter )
			{
				// vector2 .x/y -> vector3
				fs::path combinePath = g_shaderSearchPathCache.get( g_mtlxCombine3Vector3Shader ) ;
				ShaderPtr combine = new Shader( combinePath.replace_extension().generic_string(), g_oslShader );
				InternedString combineHandle = network->addShader( g_combineVectorShaderName, std::move( combine ) );
				for( size_t i = 0; i < typeIt->second.size() && i < g_inComponents.size(); ++i )
				{
					network->addConnection( { { handle, typeIt->second[i] }, { combineHandle, g_inComponents[i] } } );
				}
				network->removeConnection( c );
				c.source.shader = combineHandle;
				network->addConnection( c );

				IECore::msg(
					IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
					fmt::format(
						"Remapped vector2 struct connection `{}.{}` -> `{}.{}` using adapter into `.{}|.{}->in1|in2->{}.{}->{}`",
						c.source.shader.string(), c.source.name.string(), c.destination.shader.string(), c.destination.name.string(),
						g_outDotxParameter.string(), g_outDotyParameter.string(), g_combineColorShaderName.string(), g_outParameter.string(), c.destination.name.string()
					)
				);
			}
		}
		else if( parameterName != c.source.name )
		{
			// Plain (non-struct) output that was renamed, eg. USD `result` -> MaterialX `out`.
			// Mirrors the network output handling above.
			network->removeConnection( c );
			c.source.name = parameterName;
			network->addConnection( c );
		}
	}
}

using InputNamesMap = std::unordered_map<std::string, vector<InternedString>>;

// Maps the names of all MaterialX node definitions to the names of their inputs.
// Loading the libraries takes tens of milliseconds, so it is done once rather
// than for every node converted.
const InputNamesMap &nodeDefInputNames()
{
	static const InputNamesMap g_inputNames = [] {
		InputNamesMap result;
		mx::FileSearchPath searchPath = mx::FileSearchPath( getenv( "PXR_MTLX_STDLIB_SEARCH_PATHS" ) );
		mx::DocumentPtr mxDoc = mx::createDocument();
		mx::loadLibraries( { "libraries" }, searchPath, mxDoc );
		for( const mx::NodeDefPtr &nodeDef : mxDoc->getNodeDefs() )
		{
			vector<InternedString> &inputs = result[nodeDef->getName()];
			for( const mx::InputPtr &input : nodeDef->getActiveInputs() )
			{
				inputs.push_back( input->getName() );
			}
		}
		return result;
	}();
	return g_inputNames;
}

const std::vector<InternedString> &getMtlxNodeParameterNames( const std::string &mxNodeName )
{
	const InputNamesMap &inputNames = nodeDefInputNames();
	const auto it = inputNames.find( mxNodeName );
	if( it != inputNames.end() )
	{
		return it->second;
	}

	msg( Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo", fmt::format( "Node definition '{}' not found in MaterialX Library.", mxNodeName ) );
	static const std::vector<InternedString> g_empty;
	return g_empty;
}

using UV0InputMap = std::unordered_map<std::string, vector<InternedString>>;

// Maps the names of all MaterialX node definitions to the names of their inputs that
// default to the `UV0` geometric property (eg. `texcoord` on `ND_image_*`).
const UV0InputMap &uv0Inputs()
{
	static const UV0InputMap g_uv0Inputs = [] {
		UV0InputMap result;
		mx::FileSearchPath searchPath = mx::FileSearchPath( getenv( "PXR_MTLX_STDLIB_SEARCH_PATHS" ) );
		mx::DocumentPtr mxDoc = mx::createDocument();
		mx::loadLibraries( { "libraries" }, searchPath, mxDoc );
		for( const mx::NodeDefPtr &nodeDef : mxDoc->getNodeDefs() )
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
	return g_uv0Inputs;
}

// USD's MaterialX file format plugin (UsdMtlx) names the output of `surfaceshader`,
// `displacementshader` and `volumeshader` nodes after their type, eg. `outputs:surface`,
// where the MaterialX node definitions and the OSL shaders generated from them use `out`.
// When the network output or an output connection names an output that the OSL shader
// doesn't have, and the shader has just one output, we use that output instead, but
// only for those names and the USD names `remapOutputParameterName()` knows. Other
// names are mistakes in the network : they are reported and left as they are, rather
// than being connected to whatever the only output is.
// Defined below.
const std::unordered_map<string, std::unordered_map<string, string>> &nodeDefOutputTypes();

void remapUnknownOutputs( ShaderNetwork *network, const InternedString &handle, const InternedString &shaderName, const string &nodeDefName, const OSL::OSLQuery &query )
{
	InternedString onlyOutput;
	size_t numOutputs = 0;
	for( size_t i = 0; i < query.nparams(); ++i )
	{
		const OSL::OSLQuery::Parameter *parameter = query.getparam( i );
		if( parameter->isoutput && parameter->name.find( '.' ) == OSL::ustring::npos )
		{
			onlyOutput = parameter->name.c_str();
			numOutputs++;
		}
	}
	if( numOutputs != 1 )
	{
		return;
	}

	auto isUnknown = [&query] ( const InternedString &name ) {
		return !name.string().empty() && name.string().find( '.' ) == string::npos && !query.getparam( name.string() );
	};

	// The MaterialX type of the only output, eg. `surfaceshader`.
	string outputType;
	const auto &outputTypes = nodeDefOutputTypes();
	const auto typesIt = outputTypes.find( nodeDefName );
	if( typesIt != outputTypes.end() && typesIt->second.size() == 1 )
	{
		outputType = typesIt->second.begin()->second;
	}

	auto isKnownAlias = [&] ( const InternedString &name ) {
		return
			remapOutputParameterName( name, shaderName ) == onlyOutput ||
			( !outputType.empty() && name.string() + "shader" == outputType )
		;
	};

	ShaderNetwork::Parameter output = network->getOutput();
	if( output.shader == handle && isUnknown( output.name ) )
	{
		if( isKnownAlias( output.name ) )
		{
			network->setOutput( { handle, onlyOutput } );
		}
		else
		{
			msg(
				Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
				fmt::format( "Shader \"{}\" has no output \"{}\" for the network output. The network output is left as it is.", handle.string(), output.name.string() )
			);
		}
	}

	vector<ShaderNetwork::Connection> connections;
	for( const auto &c : network->outputConnections( handle ) )
	{
		if( !isUnknown( c.source.name ) )
		{
			continue;
		}
		if( isKnownAlias( c.source.name ) )
		{
			connections.push_back( c );
		}
		else
		{
			msg(
				Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
				fmt::format(
					"Shader \"{}\" has no output \"{}\" for its connection to \"{}.{}\". The connection is left as it is.",
					handle.string(), c.source.name.string(), c.destination.shader.string(), c.destination.name.string()
				)
			);
		}
	}
	for( const auto &c : connections )
	{
		network->removeConnection( c );
		network->addConnection( { { handle, onlyOutput }, c.destination } );
	}
}

// The OSL code generated for an unconnected input with `defaultgeomprop="UV0"` reads the
// OSL `u` and `v` globals. In Cycles these are the barycentric coordinates of the triangle
// rather than the mesh's UVs, so we connect a native Cycles `uvmap` node instead. This also
// matches the SVM backend, where the native `image_texture` uses the default UVs whenever its
// `vector` input is unconnected. Like it, an unconnected input's value is ignored.
//
// RenderMan's `u` and `v` are the surface parameterisation too (per face, for meshes), so
// there we read the `st` primvar (Gaffer's `uv`) with a `PxrPrimvar`, and combine its two
// components into the `vector2` with a MaterialX `combine2`, converted with the rest below.
// This mattered for `ND_tiledimage`, which RenderMan doesn't convert to a native `PxrTexture`
// as it does `ND_image` : the cracks normal map of NVIDIA's Lion pointed in arbitrary directions.
void addDefaultUVReaders( ShaderNetwork *network, const bool usdNodes, const InternedString &renderer )
{
	const UV0InputMap &inputMap = uv0Inputs();

	// Iterating over a copy because we add shaders as we go.
	vector<std::pair<InternedString, ConstShaderPtr>> shaders;
	for( const auto &[h, s] : network->shaders() )
	{
		shaders.push_back( { h, s } );
	}
	for( const auto &[handle, shader] : shaders )
	{
		std::string nodeDefName = shader->getName();
		if( boost::starts_with( nodeDefName, g_usdNamePrefix ) )
		{
			auto it = g_nameOverrides.find( nodeDefName );
			if( !usdNodes || it == g_nameOverrides.end() || boost::starts_with( nodeDefName, g_usdPrimvarReaderPrefix ) )
			{
				// Converted to native Cycles shaders rather than MaterialX ones.
				continue;
			}
			nodeDefName = it->second;
		}

		auto inputsIt = inputMap.find( nodeDefName );
		if( inputsIt == inputMap.end() )
		{
			continue;
		}

		for( const auto &inputName : inputsIt->second )
		{
			const InternedString parameterName = getParameterName( nodeDefName, inputName );
			if( network->input( { handle, parameterName } ) )
			{
				continue;
			}

			if( renderer == g_cyclesRendererName )
			{
				ShaderPtr uvMap = new Shader( "uvmap", "cycles:shader" );
				uvMap->parameters()[g_attributeParameter] = new StringData( "uv" );
				const InternedString uvMapHandle = network->addShader( handle.string() + "DefaultUV", std::move( uvMap ) );
				network->addConnection( { { uvMapHandle, g_UVParameter }, { handle, parameterName } } );
			}
			else
			{
				ShaderPtr primvar = new Shader( "PxrPrimvar", "osl:shader" );
				primvar->parameters()[g_varnameParameter] = new StringData( "st" );
				primvar->parameters()[g_typeParameter] = new StringData( "float2" );
				const InternedString primvarHandle = network->addShader( handle.string() + "DefaultST", std::move( primvar ) );
				const InternedString combineHandle = network->addShader( handle.string() + "DefaultUV", new Shader( "ND_combine2_vector2", "mtlx:shader" ) );
				network->addConnection( { { primvarHandle, g_resultRParameter }, { combineHandle, g_in1Parameter } } );
				network->addConnection( { { primvarHandle, g_resultGParameter }, { combineHandle, g_in2Parameter } } );
				network->addConnection( { { combineHandle, g_outParameter }, { handle, parameterName } } );
			}

			IECore::msg(
				IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
				fmt::format( "Connected default UVs to `{}.{}`", handle.string(), parameterName.string() )
			);
		}
	}
}

// OSL implementations that Gaffer overrides, found in `gaffer/genosl` on the
// MaterialX source search path (`$GAFFER_ROOT/materialX`). They backport the
// upstream MaterialX fix that keeps UDIM tiles when flipping V. See
// `materialX/gaffer/genosl/README.md`. Keep in sync with `_MaterialXUtils.py`.
const std::vector<std::pair<std::string, std::string>> g_gafferOSLImplementations = {
	{ "IM_image_float_genosl", "gaffer/genosl/mx_image_float.osl" },
	{ "IM_image_color3_genosl", "gaffer/genosl/mx_image_color3.osl" },
	{ "IM_image_color4_genosl", "gaffer/genosl/mx_image_color4.osl" },
	{ "IM_image_vector2_genosl", "gaffer/genosl/mx_image_vector2.osl" },
	{ "IM_image_vector3_genosl", "gaffer/genosl/mx_image_vector3.osl" },
	{ "IM_image_vector4_genosl", "gaffer/genosl/mx_image_vector4.osl" },
	// Implemented inline by MaterialX, with a closure that Cycles doesn't provide.
	{ "IM_translucent_bsdf_genosl", "gaffer/genosl/mx_translucent_bsdf.osl" },
	// Implemented inline by MaterialX. Cycles crashes on a `layer()` with an empty base.
	{ "IM_layer_bsdf_genosl", "gaffer/genosl/mx_layer_bsdf.osl" },
	{ "IM_layer_vdf_genosl", "gaffer/genosl/mx_layer_vdf.osl" },
	// Uses a closure that Cycles doesn't provide, for the medium of transmissive surfaces.
	{ "IM_anisotropic_vdf_genosl", "gaffer/genosl/mx_anisotropic_vdf.osl" },
	// Backports Cycles 5.2's fix to the `subsurface_bssrdf` closure. Remove with Cycles 5.2.
	{ "IM_subsurface_bsdf_genosl", "gaffer/genosl/mx_subsurface_bsdf.osl" },
	// Backports Cycles 5.2's fix to the `subsurface_bssrdf` closure. Remove with Cycles 5.2.
	{ "IM_subsurface_bsdf_genosl", "gaffer/genosl/mx_subsurface_bsdf.osl" },
	// Implemented inline by MaterialX with the renderer's `I`, which renderers define differently.
	{ "IM_viewdirection_vector3_genosl", "gaffer/genosl/mx_viewdirection_vector3.osl" },
	// MaterialX 1.39.4 has only stubs for these in OSL (constant or zero outputs).
	{ "IM_deon_hair_absorption_from_melanin_genosl", "gaffer/genosl/mx_deon_hair_absorption_from_melanin.osl" },
	{ "IM_chiang_hair_absorption_from_color_genosl", "gaffer/genosl/mx_chiang_hair_absorption_from_color.osl" },
	{ "IM_chiang_hair_roughness_genosl", "gaffer/genosl/mx_chiang_hair_roughness.osl" },
};

const InternedString g_fileColorspaceParameterName( "file_colorspace" );
const InternedString g_sourceColorSpaceParameterName( "sourceColorSpace" );
const InternedString g_scaleParameterName( "scale" );
const InternedString g_biasParameterName( "bias" );
const InternedString g_indexParameterName( "index" );
const InternedString g_rgbParameterName( "rgb" );
const InternedString g_rParameterName( "r" );
const InternedString g_gParameterName( "g" );
const InternedString g_bParameterName( "b" );

// The colour space that MaterialX nodes compute in. This is the MaterialX default for
// documents that don't specify one.
const string g_workingColorSpace( "lin_rec709" );

const std::unordered_set<string> &nodeDefNames()
{
	static const std::unordered_set<string> g_nodeDefNames = [] {
		std::unordered_set<string> result;
		mx::FileSearchPath searchPath = mx::FileSearchPath( getenv( "PXR_MTLX_STDLIB_SEARCH_PATHS" ) );
		mx::DocumentPtr mxDoc = mx::createDocument();
		mx::loadLibraries( { "libraries" }, searchPath, mxDoc );
		for( const mx::NodeDefPtr &nodeDef : mxDoc->getNodeDefs() )
		{
			result.insert( nodeDef->getName() );
		}
		return result;
	}();
	return g_nodeDefNames;
}

// The output types of every MaterialX node definition, by nodedef and output name.
using OutputTypes = std::unordered_map<string, string>;
const std::unordered_map<string, OutputTypes> &nodeDefOutputTypes()
{
	static const std::unordered_map<string, OutputTypes> g_outputTypes = [] {
		std::unordered_map<string, OutputTypes> result;
		mx::FileSearchPath searchPath = mx::FileSearchPath( getenv( "PXR_MTLX_STDLIB_SEARCH_PATHS" ) );
		mx::DocumentPtr mxDoc = mx::createDocument();
		mx::loadLibraries( { "libraries" }, searchPath, mxDoc );
		for( const mx::NodeDefPtr &nodeDef : mxDoc->getNodeDefs() )
		{
			OutputTypes &outputs = result[nodeDef->getName()];
			for( const mx::OutputPtr &output : nodeDef->getActiveOutputs() )
			{
				outputs[output->getName()] = output->getType();
			}
		}
		return result;
	}();
	return g_outputTypes;
}

// Returns true if output `outputName` of `shader` has MaterialX type `type`. The type comes
// from the node definition, as the nodedef name doesn't always end in its output type
// (eg. `ND_multiply_color4FA`, `ND_ifgreater_color4I`, `ND_combine2_vector4VF`). Shaders
// without a MaterialX node definition fall back to the name check.
bool hasOutputType( const Shader *shader, const InternedString &outputName, const string &type )
{
	auto nameIt = g_nameOverrides.find( shader->getName() );
	const string &nodeDefName = nameIt != g_nameOverrides.end() ? nameIt->second : shader->getName();

	const auto &outputTypes = nodeDefOutputTypes();
	auto it = outputTypes.find( nodeDefName );
	if( it == outputTypes.end() || it->second.empty() )
	{
		return boost::ends_with( shader->getName(), type );
	}

	auto outputIt = it->second.find( outputName.string() );
	if( outputIt == it->second.end() )
	{
		if( it->second.size() != 1 )
		{
			return false;
		}
		outputIt = it->second.begin();
	}
	return outputIt->second == type;
}

// Returns a string parameter value, which may be held as `InternedStringData` (as
// IECoreUSD does for `file_colorspace`) or `StringData`.
string stringParameter( const Shader *shader, InternedString name )
{
	const Data *data = shader->parametersData()->member<Data>( name );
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

// Maps the USD `sourceColorSpace` tokens to MaterialX colour space names. Returns an
// empty string when no conversion is needed. MaterialX names are lowercase, but files
// often have OCIO's capitalisation of the same names (eg. `ACEScg`, `Raw`).
string mtlxColorSpace( const string &authored )
{
	const string colorSpace = boost::algorithm::to_lower_copy( authored );
	if( colorSpace == "srgb" )
	{
		return "srgb_texture";
	}
	if( colorSpace == "raw" || colorSpace == "auto" || colorSpace == g_workingColorSpace )
	{
		return "";
	}
	return colorSpace;
}

// Adds a colour transform node to convert from `colorSpace` to the working colour space,
// returning its handle, or an empty handle if MaterialX has no such transform.
InternedString addColorTransform( ShaderNetwork *network, const InternedString &handle, const string &colorSpace, const string &authoredColorSpace, const string &type )
{
	const string nodeDef = fmt::format( "ND_{}_to_{}_{}", colorSpace, g_workingColorSpace, type );
	if( !nodeDefNames().count( nodeDef ) )
	{
		msg(
			Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
			fmt::format( "Unsupported colour space \"{}\" on shader \"{}\". The texture will not be converted.", authoredColorSpace, handle.string() )
		);
		return InternedString();
	}
	return network->addShader( handle.string() + "_colorTransform", new Shader( nodeDef, "mtlx:shader" ) );
}

// Reroutes the output connections of `source` that read from `outputName` (or one of its
// components) to read from `newSource` instead.
void rerouteOutputs( ShaderNetwork *network, const InternedString &source, const InternedString &outputName, const ShaderNetwork::Parameter &newSource )
{
	ShaderNetwork::ConnectionRange range = network->outputConnections( source );
	vector<ShaderNetwork::Connection> connections( range.begin(), range.end() );
	for( const auto &c : connections )
	{
		if( c.source.name != outputName && !boost::starts_with( c.source.name.string(), outputName.string() + "." ) )
		{
			continue;
		}
		network->removeConnection( c );
		InternedString name = newSource.name;
		if( c.source.name != outputName )
		{
			name = newSource.name.string() + c.source.name.string().substr( outputName.string().size() );
		}
		network->addConnection( { { newSource.shader, name }, c.destination } );
	}

	ShaderNetwork::Parameter output = network->getOutput();
	if( output.shader == source && output.name == outputName )
	{
		network->setOutput( newSource );
	}
}

// Called once a colour transform has been inserted after `handle`. MaterialX's OSL image
// shaders also pass the authored colour space to OSL's `texture()`, as `file.colorspace`.
// Cycles ignores it, but Arnold converts the texels with it, converting them twice. So the
// colour space is removed from the shader, leaving the conversion to the transform alone.
void removeTextureColorSpace( ShaderNetwork *network, const InternedString &handle )
{
	ShaderPtr shader = network->getShader( handle )->copy();
	shader->parameters().erase( g_fileColorspaceParameterName );
	if( shader->parameters().count( g_sourceColorSpaceParameterName ) )
	{
		// `UsdUVTexture`, whose `sourceColorSpace` is passed as `file.colorspace` too.
		shader->parameters()[g_sourceColorSpaceParameterName] = new StringData( "raw" );
	}
	network->setShader( handle, std::move( shader ) );
}

// Converts colour textures from the colour space authored on them to the working
// colour space, by inserting the MaterialX colour transform nodes that MaterialX's
// own shader generation would insert for a document. The authored colour space comes
// from the `file_colorspace` parameter, which IECoreUSD reads from the `colorSpace`
// of the `file` input, or from the `sourceColorSpace` input of `UsdUVTexture`.
void addColorTransforms( ShaderNetwork *network, const bool usdNodes )
{
	ConstShaderNetworkPtr original = network->copy();
	for( const auto &[handle, shader] : original->shaders() )
	{
		const string &name = shader->getName();
		if( name == "ND_image_color3" || name == "ND_image_color4" || name == "ND_tiledimage_color3" || name == "ND_tiledimage_color4" )
		{
			const string authored = stringParameter( shader.get(), g_fileColorspaceParameterName );
			const string colorSpace = mtlxColorSpace( authored );
			if( colorSpace.empty() )
			{
				continue;
			}
			const InternedString transform = addColorTransform( network, handle, colorSpace, authored, name.substr( name.size() - 6 ) );
			if( transform.string().empty() )
			{
				continue;
			}
			rerouteOutputs( network, handle, g_outParameter, { transform, g_outParameter } );
			network->addConnection( { { handle, g_outParameter }, { transform, g_inParameter } } );
			removeTextureColorSpace( network, handle );
		}
		else if( usdNodes && name == "UsdUVTexture" )
		{
			// `sourceColorSpace` takes precedence, unless it is `auto`.
			string authored = stringParameter( shader.get(), g_sourceColorSpaceParameterName );
			if( authored.empty() || authored == "auto" )
			{
				authored = stringParameter( shader.get(), g_fileColorspaceParameterName );
			}
			const string colorSpace = mtlxColorSpace( authored );
			if( colorSpace.empty() )
			{
				continue;
			}

			// The MaterialX `UsdUVTexture` has no colour space input and is a single OSL
			// shader, so we can only convert its outputs, after `scale` and `bias`.
			const auto *scale = shader->parametersData()->member<Color4fData>( g_scaleParameterName );
			const auto *bias = shader->parametersData()->member<Color4fData>( g_biasParameterName );
			if( ( scale && scale->readable() != Imath::Color4f( 1 ) ) || ( bias && bias->readable() != Imath::Color4f( 0 ) ) )
			{
				msg(
					Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
					fmt::format( "Colour space \"{}\" on shader \"{}\" is applied after its scale and bias.", authored, handle.string() )
				);
			}

			const InternedString transform = addColorTransform( network, handle, colorSpace, authored, "color3" );
			if( transform.string().empty() )
			{
				continue;
			}
			rerouteOutputs( network, handle, g_rgbParameterName, { transform, g_outParameter } );
			network->addConnection( { { handle, g_rgbParameterName }, { transform, g_inParameter } } );
			removeTextureColorSpace( network, handle );

			// The single channel outputs are extracted from the converted colour.
			int index = 0;
			for( const auto &channel : { g_rParameterName, g_gParameterName, g_bParameterName } )
			{
				bool used = false;
				for( const auto &c : network->outputConnections( handle ) )
				{
					used = used || c.source.name == channel;
				}
				if( used )
				{
					ShaderPtr extract = new Shader( "ND_extract_color3", "mtlx:shader" );
					extract->parameters()[g_indexParameterName] = new IntData( index );
					const InternedString extractHandle = network->addShader( handle.string() + "_" + channel.string(), std::move( extract ) );
					network->addConnection( { { transform, g_outParameter }, { extractHandle, g_inParameter } } );
					rerouteOutputs( network, handle, channel, { extractHandle, g_outParameter } );
				}
				index++;
			}
		}
	}
}

// `UsdUVTexture` wrap modes, for MaterialX's `UsdUVTexture`. It passes `wrapS` and
// `wrapT` to `image` as they are, and `image` passes them to OSL's `texture()`, which
// knows neither "repeat" nor "useMetadata" and reads black outside 0-1 for them. OSL's
// "default" reads the wrap mode from the file's metadata, and is black without it, as
// UsdPreviewSurface specifies for "useMetadata" (the USD default).
const InternedString g_wrapSParameterName( "wrapS" );
const InternedString g_wrapTParameterName( "wrapT" );

void convertUSDWrapModes( ShaderNetwork *network )
{
	ConstShaderNetworkPtr original = network->copy();
	for( const auto &[handle, shader] : original->shaders() )
	{
		if( shader->getName() != "UsdUVTexture" )
		{
			continue;
		}
		ShaderPtr converted;
		for( const InternedString &name : { g_wrapSParameterName, g_wrapTParameterName } )
		{
			const string mode = stringParameter( shader.get(), name );
			const string oslMode = mode == "repeat" ? "periodic" : ( mode.empty() || mode == "useMetadata" ) ? "default" : mode;
			if( oslMode != mode || !shader->parametersData()->member<StringData>( name ) )
			{
				if( !converted )
				{
					converted = shader->copy();
				}
				converted->parameters()[name] = new StringData( oslMode );
			}
		}
		if( converted )
		{
			network->setShader( handle, std::move( converted ) );
		}
	}
}

void useGafferOSLImplementations( mx::DocumentPtr mxDoc )
{
	for( const auto &[implementationName, file] : g_gafferOSLImplementations )
	{
		if( mx::ImplementationPtr implementation = mxDoc->getImplementation( implementationName ) )
		{
			implementation->setFile( file );
			if( implementation->hasAttribute( "sourcecode" ) )
			{
				// Replace an inline implementation with the function named after the file.
				implementation->removeAttribute( "sourcecode" );
				implementation->setFunction( mx::FilePath( file ).getBaseName().substr( 0, mx::FilePath( file ).getBaseName().size() - 4 ) );
			}
		}
	}
}

}; // namespace

std::string IECoreMaterialX::ShaderNetworkAlgo::convertToOSL( const std::string &shaderName, const std::string &mxNodeName )
{
	mx::FileSearchPath searchPath = mx::FileSearchPath( getenv( "PXR_MTLX_STDLIB_SEARCH_PATHS" ) );
	mx::FilePathVec libraryFolders = { "libraries" };
	mx::ShaderGeneratorPtr generator = mx::OslShaderGenerator::create();
	mx::GenContext context( generator );
	context.getOptions().addUpstreamDependencies = false;
	context.registerSourceCodeSearchPath( searchPath );
	context.getOptions().fileTextureVerticalFlip = true;

	mx::DocumentPtr mxDoc = mx::createDocument();
	mx::loadLibraries( libraryFolders, searchPath, mxDoc );
	useGafferOSLImplementations( mxDoc );
	mx::NodeDefPtr mxDef;
	for( const mx::NodeDefPtr& nodeDef : mxDoc->getNodeDefs() )
	{
		if( nodeDef->getName() == mxNodeName )
		{
			mxDef = nodeDef;
			break;
		}
	}

	if( !mxDef )
	{
		msg( Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo", fmt::format( "Node definition '{}' not found in MaterialX Library.", mxNodeName ) );
		return mx::EMPTY_STRING;
	}

	// The node's name becomes the OSL shader's name. MaterialX 1.39.4 made names like
	// `__mtlx/__ND_surface_unlit` valid when the node was added; 1.39.5 keeps them as they are,
	// and the `/` is then a syntax error in the shader declaration.
	mx::NodePtr mxNode = mxDoc->addNodeInstance( mxDef, mx::createValidName( shaderName ) );

	if( !mxNode )
	{
		msg( Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo", fmt::format( "Node '{}' not found in MaterialX Library.", shaderName ) );
		return mx::EMPTY_STRING;
	}

	// Generate the OSL Shader for the Node
	msg( Msg::Info, "IECoreMaterialX::ShaderNetworkAlgo", fmt::format( "Generate a MaterialX OSL shader for '{}' node.", shaderName ) );
	mx::ShaderPtr mxShader;

	try
	{
		mxShader = generator->generate( mxNode->getName(), mxNode, context );
	}
	catch( mx::Exception& exception )
	{
		msg( Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo", fmt::format( "Unable to create OSL Shader '{}' from MaterialX node '{}'.\nMxException: {}", shaderName, mxNodeName, exception.what() ) );
		return mx::EMPTY_STRING;
	}

	if( !mxShader )
	{
		msg( Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo", fmt::format( "Unable to create OSL Shader '{}' for node '{}'.", shaderName, mxNodeName ) );
		return mx::EMPTY_STRING;
	}

	return mxShader->getSourceCode();

}

fs::path IECoreMaterialX::ShaderNetworkAlgo::convertToOSO( const std::string &shaderName, const std::string &mxNodeName )
{
	// The compiled shader is cached by name, so the name includes a hash of the code,
	// to recompile when it changes (eg. a Gaffer OSL implementation override).
	const std::string source = convertToOSL( shaderName, mxNodeName );
	IECore::MurmurHash h;
	h.append( source );
	return IECoreMaterialX::CompileAlgo::compile( fmt::format( "{}_{}", mxNodeName, h.toString().substr( 0, 12 ) ), source );
}

void IECoreMaterialX::ShaderNetworkAlgo::convertToOSLNodes( ShaderNetwork *network, const InternedString renderer, const bool usdNodes, const bool addAdapters )
{
	if( addAdapters )
	{
		IECoreScene::ShaderNetworkAlgo::addComponentConnectionAdapters( network, g_mtlxPrefix );
	}

	if( renderer == g_cyclesRendererName || renderer == g_rendermanRendererName )
	{
		addDefaultUVReaders( network, usdNodes, renderer );
	}

	addColorTransforms( network, usdNodes );
	if( usdNodes )
	{
		convertUSDWrapModes( network );
	}

	// Find the shaders with OSL implementations before converting anything, and map
	// output names that their OSL shaders don't have (see `remapUnknownOutputs()`).
	// This is done in a pass of its own so that every shader below is converted from
	// a network that already uses the OSL output names, whatever order the shaders
	// are visited in.
	struct OSLCandidate
	{
		string shaderName;
		fs::path path;
		std::unique_ptr<OSL::OSLQuery> query;
	};
	std::unordered_map<InternedString, OSLCandidate> candidates;

	vector<std::pair<InternedString, ConstShaderPtr>> shadersToConvert;
	for( const auto &[handle, shader] : network->shaders() )
	{
		shadersToConvert.push_back( { handle, shader } );
	}

	for( const auto &[handle, shader] : shadersToConvert )
	{
		const bool isUsdPrefix = boost::starts_with( shader->getName(), g_usdNamePrefix );
		if( !usdNodes && isUsdPrefix )
		{
			// Skip USD node conversion early if usdNodes isn't set and has a USD prefix.
			continue;
		}

		if( renderer == g_cyclesRendererName && boost::starts_with( shader->getName(), g_usdPrimvarReaderPrefix ) )
		{
			// Leave UsdPrimvarReaders for IECoreCycles::ShaderNetworkAlgo::convertUSDShaders() to turn
			// into native `attribute` nodes. The MaterialX implementations read primvars with OSL's
			// `getattribute()`, which doesn't see Gaffer's `user:` object attributes in Cycles,
			// whereas the native node requests them from the scene.
			continue;
		}

		// Unfortunately, we don't have a `mtlx:` prefix on the shader type out in the wild
		// from other authored sources of MaterialX shaders, so the next best thing is to
		// look out for the `ND_` prefix for `surface`/`displacement`/`volume` types.
		const bool isMtlxTypePrefix = boost::starts_with( shader->getType(), g_mtlxPrefix );
		const bool isNDPrefix = boost::starts_with( shader->getName(), g_mtlxNDNamePrefix );
		if( !isNDPrefix && !isUsdPrefix && !isMtlxTypePrefix )
		{
			// No Usd or ND prefix name, no mtlx: type, skip
			continue;
		}

		IECore::msg(
			IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
			fmt::format(
				"Attempting to replace MaterialX node `{}` with an OSL implementation.",
				shader->getName()
			)
		);

		auto typeIt = g_nameOverrides.find( shader->getName() );
		const string shaderName = typeIt != g_nameOverrides.end() ? typeIt->second : shader->getName();

		// Can't find this particular USD Shader
		if( usdNodes && isUsdPrefix && typeIt == g_nameOverrides.end() )
		{
			msg(
				Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
				fmt::format( "Couldn't find USD shader \"{}\" for shader \"{}\".", shaderName, handle.string() )
			);
			continue;
		}

		fs::path path = g_shaderSearchPathCache.get( shaderName );
		if( path.empty() )
		{
			continue;
		}

		auto query = std::make_unique<OSL::OSLQuery>();
		if( !query->open( fs::path( path ).replace_extension().generic_string() ) )
		{
			msg(
				Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
				fmt::format( "Couldn't open OSL shader \"{}\".", handle.string() )
			);
			continue;
		}

		if( renderer == g_arnoldRendererName && hasClosureOutput( *query ) )
		{
			const fs::path arnoldPath = g_arnoldShaderCache.get( shaderName );
			auto arnoldQuery = std::make_unique<OSL::OSLQuery>();
			if( !arnoldPath.empty() && arnoldQuery->open( fs::path( arnoldPath ).replace_extension().generic_string() ) )
			{
				path = arnoldPath;
				query = std::move( arnoldQuery );
			}
		}

		if( renderer == g_cyclesRendererName && hasClosureOutput( *query ) )
		{
			const fs::path cyclesPath = g_cyclesShaderCache.get( shaderName );
			auto cyclesQuery = std::make_unique<OSL::OSLQuery>();
			if( !cyclesPath.empty() && cyclesQuery->open( fs::path( cyclesPath ).replace_extension().generic_string() ) )
			{
				path = cyclesPath;
				query = std::move( cyclesQuery );
			}
		}

		remapUnknownOutputs( network, handle, shader->getName(), shaderName, *query );
		candidates[handle] = { shaderName, path, std::move( query ) };
	}

	// Make a const copy to reference from as we change the network coming in
	ConstShaderNetworkPtr originalNetwork = network->copy();

	// Shaders that were replaced, with the component names of their struct outputs,
	// for remapping their output connections once everything has been replaced.
	vector<std::tuple<InternedString, InternedString, OutParamNames>> replaced;

	for( const auto &[handle, shader] : originalNetwork->shaders() )
	{
		auto candidateIt = candidates.find( handle );
		if( candidateIt == candidates.end() )
		{
			continue;
		}

		const string &shaderName = candidateIt->second.shaderName;
		fs::path path = candidateIt->second.path;
		const OSL::OSLQuery &query = *candidateIt->second.query;
		const bool isNDPrefix = boost::starts_with( shader->getName(), g_mtlxNDNamePrefix );

		std::vector<std::string> split;
		boost::split( split, shader->getType(), boost::is_any_of( ":" ) );
		ShaderPtr oslShader = new Shader( path.replace_extension().generic_string(), fmt::format( "osl:{}", split.back() ) );

		// vector as one parameter can be split into multiple parameters
		ParamMap paramMap;
		ParamMap outParamMap;
		StructParamMap structParamMap;
		const vector<InternedString> &paramNames = getMtlxNodeParameterNames( shaderName );

		for( const auto &namedParameter : paramNames )
		{
			const OSL::OSLQuery::Parameter *parameter = query.getparam( namedParameter.string() );
			if( parameter && parameter->isstruct )
			{
				structParamMap[namedParameter] = parameter;
				continue;
			}

			if( !parameter )
			{
				// The parameter used a reserved name and MaterialX will make a "1" suffix
				parameter = query.getparam( fmt::format( "{}1", namedParameter.string() ) );

				if( parameter && parameter->isstruct )
				{
					structParamMap[namedParameter] = parameter;
					continue;
				}

				if( parameter )
				{
					IECore::msg(
						IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
						fmt::format(
							"Detected suffix on OSL shader `{}` implementation with parameter `{}` and remapping to `{}1`.",
							shader->getName(), namedParameter.string(), namedParameter.string()
						)
					);
					paramMap[namedParameter].push_back( parameter );
				}
			}
		}

		// Find any output structs with split-out parameters
		for( size_t i = 0; i < query.nparams(); ++i )
		{
			const OSL::OSLQuery::Parameter *parameter = query.getparam( i );
			if( parameter->isstruct && parameter->isoutput )
			{
				structParamMap[parameter->name.c_str()] = parameter;
			}
		}

		// Now get all the parameters that are a part of a struct
		for( const auto &[name, structParam] : structParamMap )
		{
			// Get all the component parameters and map to the original parameter name
			for( size_t i = 0; i < query.nparams(); ++i )
			{
				const OSL::OSLQuery::Parameter *parameter = query.getparam( i );

				// Cannot do a simple starts_with check here as for example, the switch
				// node has in1 and in10 and will all resolve to in1...
				std::vector<std::string> split;
				boost::split( split, parameter->name.c_str(), boost::is_any_of( "." ) );

				if( parameter->name != structParam->name &&
					split.front() == structParam->name.c_str() )
				{
					structParam->isoutput ? outParamMap[name].push_back( parameter ) :
											paramMap[name].push_back( parameter );
				}
			}
		}

		// Arnold seems to allow direct assignment of parameter values
		// and connections for vector2, vector4 and color4 - this makes things
		// a lot simpler to translate, we just need to make sure the suffixed
		// parameters remap and not worry about direct-mapping of struct components.
		if( renderer == g_arnoldRendererName )
		{
			// Parameters
			for( const auto &[name, value] : shader->parameters() )
			{
				InternedString parameterName = getParameterName( shaderName, name );
				StructParamMap::const_iterator structIt = structParamMap.find( parameterName );
				if( structIt != structParamMap.end() )
				{
					// Just use the struct name directly
					oslShader->parameters()[structIt->second->name.c_str()] = value;
				}
				else
				{
					ParamMap::const_iterator paramIt = paramMap.find( parameterName );
					if( paramIt != paramMap.end() )
					{
						oslShader->parameters()[paramIt->second.front()->name.c_str()] = value;
					}
					else
					{
						oslShader->parameters()[parameterName] = value;
					}
				}
			}

			// Connections
			for( const auto &c : originalNetwork->inputConnections( handle ) )
			{
				InternedString destinationName = getParameterName( shaderName, c.destination.name );
				StructParamMap::const_iterator structIt = structParamMap.find( destinationName );
				if( structIt != structParamMap.end() )
				{
					// We have all structs here and not just the suffix rename ones, so only
					// replace the connection if the names don't match
					InternedString structName = structIt->second->name.c_str();
					if( destinationName != structName )
					{
						network->addConnection( { c.source, { handle, structName } } );
						network->removeConnection( c );
					}
				}
				else
				{
					ParamMap::const_iterator paramIt = paramMap.find( destinationName );
					if( paramIt != paramMap.end() )
					{
						// The parameter is a suffixed one so we need to replace the connection
						network->addConnection( { c.source, { handle, paramIt->second.front()->name.c_str() } } );
						network->removeConnection( c );
					}
					else if( destinationName != c.destination.name )
					{
						// If the parameter has been renamed due to updating a legacy shader definition,
						// make sure we use this new parameter name for any connections.
						network->addConnection( { c.source, { handle, destinationName } } );
						network->removeConnection( c );
					}
				}
			}

			network->setShader( handle, std::move( oslShader ) );
			IECore::msg(
				IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
				fmt::format(
					"Replaced MaterialX node `{}` with an OSL implementation.",
					shader->getName()
				)
			);
			continue;
		}

		// From the limited testing so far, both Cycles and Renderman need a helping-hand
		// to map OSL structs by their float components for vector2, vector4 and color4 which would
		// be vector2 .x + .y, vector4 .x + .y + .z + .w and color4 .rgb + .a for both parameter
		// data and the connections (with helper adapters where needed).

		for( const auto &namedParameter : shader->parameters() )
		{
			InternedString parameterName = getParameterName( shaderName, namedParameter.first );
			IECore::TypeId type = namedParameter.second->typeId();
			ParamMap::const_iterator it = paramMap.find( parameterName );
			if( it != paramMap.end() )
			{
				if( it->second.size() == 2 )
				{
					if( type == IECore::V2fDataTypeId )
					{
						oslShader->parameters()[it->second[0]->name.c_str()] =
							new IECore::FloatData( static_cast<const IECore::V2fData *>( namedParameter.second.get() )->readable()[0] );
						oslShader->parameters()[it->second[1]->name.c_str()] =
							new IECore::FloatData( static_cast<const IECore::V2fData *>( namedParameter.second.get() )->readable()[1] );
					}
					else if( type == IECore::Color4fDataTypeId )
					{
						Imath::Color4f color = static_cast<const IECore::Color4fData *>( namedParameter.second.get() )->readable();
						oslShader->parameters()[it->second[0]->name.c_str()] =
							new IECore::Color3fData( Imath::Color3f( color[0], color[1], color[2] ) );
						oslShader->parameters()[it->second[1]->name.c_str()] =
							new IECore::FloatData( color[3] );
					}
					else
					{
						IECore::msg(
							IECore::Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
							fmt::format(
								"Unsupported parameter `{}` on shader node `{}`",
								parameterName.string(), handle.string()
							)
						);
					}
				}
				else if( it->second.size() == 4 && type == IECore::Color4fDataTypeId )
				{
					Imath::Color4f color = static_cast<const IECore::Color4fData *>( namedParameter.second.get() )->readable();
					oslShader->parameters()[it->second[0]->name.c_str()] = new IECore::FloatData( color[0] );
					oslShader->parameters()[it->second[1]->name.c_str()] = new IECore::FloatData( color[1] );
					oslShader->parameters()[it->second[2]->name.c_str()] = new IECore::FloatData( color[2] );
					oslShader->parameters()[it->second[3]->name.c_str()] = new IECore::FloatData( color[3] );
				}
				else if( it->second.size() > 1 )
				{
					IECore::msg(
						IECore::Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
						fmt::format(
							"Unsupported parameter `{}` on shader node `{}`",
							parameterName.string(), handle.string()
						)
					);
				}
				else
				{
					oslShader->parameters()[it->second.front()->name.c_str()] = namedParameter.second;
				}
			}
			else if( usdNodes &&
				parameterName == g_opacityModeParameter &&
				shader->getName() == g_usdPreviewSurfaceShader.string() )
			{
				// Gaffer represents the opacityMode as a string from its original enum/token form, but
				// MaterialX takes in an integer index of the enum. Do the basic conversion here.
				const string mode = static_cast<const IECore::StringData *>( namedParameter.second.get() )->readable();
				if( mode == g_presenceName )
				{
					oslShader->parameters()[parameterName] = new IntData( 1 );
				}
				else
				{
					oslShader->parameters()[parameterName] = new IntData( 0 );
				}
			}
			else
			{
				oslShader->parameters()[parameterName] = namedParameter.second;
			}
		}

		// Now do all the connections, adding conversion helpers when needed for vector2/vector4/color4
		for( const auto &c : originalNetwork->inputConnections( handle ) )
		{
			InternedString destinationName = getParameterName( shaderName, c.destination.name );
			ParamMap::const_iterator it = paramMap.find( destinationName );
			if( it != paramMap.end() )
			{
				IECore::TypeId type = IECore::InvalidTypeId;
				StructParamMap::const_iterator structIt = structParamMap.find( destinationName );
				if( structIt != structParamMap.end() )
				{
					InternedString typeName( structIt->second->structname.c_str() );
					if( typeName == g_mtlxVector2Type )
					{
						type = IECore::V2fDataTypeId;
					}
					else if( typeName == g_mtlxVector4Type )
					{
						type = IECore::Color4fDataTypeId;
					}
					else if( typeName == g_mtlxColor4Type )
					{
						type = IECore::Color4fDataTypeId;
					}
					else if( typeName == g_mtlxSurfaceShaderType )
					{
						// Inputs such as `ND_mix_surfaceshader.fg` are `surfaceshader` structs of
						// `bsdf`, `edf` and `opacity`, but the shaders that feed them output one
						// closure with opacity already applied (eg. `ND_standard_surface_surfaceshader`
						// or another mix). Closures combine linearly, so connecting that to `bsdf`,
						// with `edf` left empty and `opacity` at its default of 1, gives the same result.
						const string bsdfMember = structIt->second->name.string() + ".bsdf";
						auto member = std::find_if(
							it->second.begin(), it->second.end(),
							[&bsdfMember] ( const OSL::OSLQuery::Parameter *p ) { return p->name == bsdfMember; }
						);
						if( member != it->second.end() )
						{
							network->removeConnection( c );
							network->addConnection( { c.source, { handle, InternedString( bsdfMember ) } } );
							continue;
						}
						IECore::msg(
							IECore::Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
							fmt::format(
								"No `bsdf` member in struct parameter `{}` on `{}`",
								destinationName.string(), c.destination.shader.string()
							)
						);
						network->removeConnection( c );
						continue;
					}
					else
					{
						IECore::msg(
							IECore::Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
							fmt::format(
								"Unknown struct type `{}` for parameter `{}` on `{}`",
								typeName.string(), destinationName.string(), c.destination.shader.string()
							)
						);
						network->removeConnection( c );
						continue;
					}
				}

				if( it->second.size() == 2 )
				{
					if( type == IECore::V2fDataTypeId )
					{
						const Shader *inShader = originalNetwork->getShader( c.source.shader );
						if( inShader->getName() == g_mtlxUsdTransform2dShader ||
							( usdNodes && ( inShader->getName() == g_usdTransform2dShader || inShader->getName() == g_usdPrimvarReaderFloat2Shader ) ) ||
							( isNDPrefix && hasOutputType( inShader, c.source.name, g_mtlxVector2Suffix ) ) )
						{
							network->addConnection( { { c.source.shader, g_outDotxParameter }, { handle, it->second[0]->name.c_str() } } );
							network->addConnection( { { c.source.shader, g_outDotyParameter }, { handle, it->second[1]->name.c_str() } } );

							IECore::msg(
								IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
								fmt::format(
									"Remapped vector2 struct connection `{}.{}` -> `{}.{}` into `{}->{}` and `{}->{}`",
									c.source.shader.string(), c.source.name.string(), c.destination.shader.string(), destinationName.string(),
									g_outDotxParameter.string(),  it->second[0]->name.c_str(), g_outDotyParameter.string(), it->second[1]->name.c_str()
								)
							);
						}
						else
						{
							// Make a separate vec2 helper
							fs::path separatePath = g_shaderSearchPathCache.get( g_mtlxSeparate3Vector3Shader );
							ShaderPtr separate = new Shader( separatePath.replace_extension().generic_string(), g_oslShader );
							InternedString separateHandle = network->addShader( g_separateVectorShaderName, std::move( separate ) );
							network->addConnection( { c.source, { separateHandle, g_inParameter } } );
							network->addConnection( { { separateHandle, g_outxParameter }, { handle, it->second[0]->name.c_str() } } );
							network->addConnection( { { separateHandle, g_outyParameter }, { handle, it->second[1]->name.c_str() } } );

							IECore::msg(
								IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
								fmt::format(
									"Remapped vector2 struct connection `{}.{}` -> `{}.{}` with adapter `-> {}.{}` `{}->{}` and `{}->{}`",
									c.source.shader.string(), c.source.name.string(), c.destination.shader.string(), destinationName.string(),
									separateHandle.string(), g_inParameter.string(),
									g_outxParameter.string(), it->second[0]->name.c_str(), g_outyParameter.string(), it->second[1]->name.c_str()
								)
							);
						}
						network->removeConnection( c );
					}
					else if( type == IECore::Color4fDataTypeId )
					{
						const Shader *inShader = originalNetwork->getShader( c.source.shader );
						if( hasOutputType( inShader, c.source.name, g_mtlxColor4Suffix ) || inShader->getName() == g_mtlxGltfImageColor4Shader )
						{
							// .out.rgb/.out.a
							network->addConnection( { { c.source.shader, g_outDotrgbParameter }, { handle, it->second[0]->name.c_str() } } );
							network->addConnection( { { c.source.shader, g_outDotaParameter }, { handle, it->second[1]->name.c_str() } } );

							IECore::msg(
								IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
								fmt::format(
									"Remapped color4 struct connection `{}.{}` -> `{}.{}` into `{}->{}` and `{}->{}`",
									c.source.shader.string(), c.source.name.string(), c.destination.shader.string(), destinationName.string(),
									g_outDotrgbParameter.string(),  it->second[0]->name.c_str(), g_outDotaParameter.string(), it->second[1]->name.c_str()
								)
							);
						}
						else if( ( usdNodes && inShader->getName() == g_usdPrimvarReaderFloat4Shader ) ||
							hasOutputType( inShader, c.source.name, g_mtlxVector4Suffix ) )
						{
							fs::path combinePath = g_shaderSearchPathCache.get( g_mtlxCombine3Color3Shader );
							ShaderPtr combine = new Shader( combinePath.replace_extension().generic_string(), g_oslShader );
							InternedString combineHandle = network->addShader( g_combineColorShaderName, std::move( combine ) );
							network->addConnection( { { c.source.shader, g_outDotxParameter }, { combineHandle, g_in1Parameter } } );
							network->addConnection( { { c.source.shader, g_outDotyParameter }, { combineHandle, g_in2Parameter } } );
							network->addConnection( { { c.source.shader, g_outDotzParameter }, { combineHandle, g_in3Parameter } } );
							network->addConnection( { { combineHandle, g_outParameter }, { handle, it->second[0]->name.c_str() } } );
							network->addConnection( { { c.source.shader, g_outDotwParameter }, { handle, it->second[1]->name.c_str() } } );

							IECore::msg(
								IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
								fmt::format(
									"Remapped vector4 struct connection `{}.{}` -> `{}.{}` with adapter `-> {}.{}+{}+{}` `{}->{}` and `{}->{}`",
									c.source.shader.string(), c.source.name.string(), c.destination.shader.string(), destinationName.string(),
									combineHandle.string(), g_in1Parameter.string(), g_in2Parameter.string(), g_in3Parameter.string(),
									g_outParameter.string(),  it->second[0]->name.c_str(), g_outDotwParameter.string(), it->second[1]->name.c_str()
								)
							);
						}
						else
						{
							IECore::msg(
								IECore::Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
								fmt::format(
									"Cannot translate connection between `{}.{}` and `{}.{}`",
									c.source.shader.string(), c.source.name.string(), c.destination.shader.string(), destinationName.string()
								)
							);
						}
						IECore::msg(
							IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
							fmt::format(
								"Remapped connections `{}.{}` to `{}.{}`",
								c.source.shader.string(), c.source.name.string(), c.destination.shader.string(), destinationName.string()
							)
						);
						network->removeConnection( c );
					}
					else
					{
						IECore::msg(
							IECore::Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
							fmt::format(
								"Unsupported parameter `{}` on shader node `{}`",
								destinationName.string(), handle.string()
							)
						);
						IECore::msg(
							IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
							fmt::format(
								"Remapped connections `{}.{}` to `{}.{}`",
								c.source.shader.string(), c.source.name.string(), c.destination.shader.string(), destinationName.string()
							)
						);
						network->removeConnection( c );
					}
				}
				else if( it->second.size() == 4 && type == IECore::Color4fDataTypeId )
				{
					const Shader *inShader = originalNetwork->getShader( c.source.shader );
					if( hasOutputType( inShader, c.source.name, g_mtlxVector4Suffix ) )
					{
						// .out.x/.out.y/.out.z/.out.w
						network->addConnection( { { c.source.shader, g_outDotxParameter }, { handle, it->second[0]->name.c_str() } } );
						network->addConnection( { { c.source.shader, g_outDotyParameter }, { handle, it->second[1]->name.c_str() } } );
						network->addConnection( { { c.source.shader, g_outDotzParameter }, { handle, it->second[2]->name.c_str() } } );
						network->addConnection( { { c.source.shader, g_outDotwParameter }, { handle, it->second[3]->name.c_str() } } );
					}
					else if( hasOutputType( inShader, c.source.name, g_mtlxColor4Suffix ) )
					{
						// .out.rgb/.out.a
						fs::path separatePath = g_shaderSearchPathCache.get( g_mtlxSeparate3Color3Shader );
						ShaderPtr separate = new Shader( separatePath.replace_extension().generic_string(), g_oslShader );
						InternedString separateHandle = network->addShader( g_separateColorShaderName, std::move( separate ) );
						network->addConnection( { { c.source.shader, g_outDotrgbParameter }, { separateHandle, g_inParameter } } );
						network->addConnection( { { separateHandle, g_outrParameter }, { handle, it->second[0]->name.c_str() } } );
						network->addConnection( { { separateHandle, g_outgParameter }, { handle, it->second[1]->name.c_str() } } );
						network->addConnection( { { separateHandle, g_outbParameter }, { handle, it->second[2]->name.c_str() } } );
						network->addConnection( { { c.source.shader, g_outDotaParameter }, { handle, it->second[3]->name.c_str() } } );
					}
					else
					{
						IECore::msg(
							IECore::Msg::Warning, "IECoreMaterialX::ShaderNetworkAlgo",
							fmt::format(
								"Cannot translate connection between `{}.{}` and `{}.{}`",
								c.source.shader.string(), c.source.name.string(), c.destination.shader.string(), destinationName.string()
							)
						);
					}
					IECore::msg(
						IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
						fmt::format(
							"Remapped connections `{}.{}` to `{}.{}`",
							c.source.shader.string(), c.source.name.string(), c.destination.shader.string(), destinationName.string()
						)
					);
					network->removeConnection( c );
				}
				else
				{
					IECore::msg(
						IECore::Msg::Debug, "IECoreMaterialX::ShaderNetworkAlgo",
						fmt::format(
							"Renamed connection parameter `{}` on `{}` to `{}`",
							c.destination.name.string(), c.destination.shader.string(), it->second.front()->name.c_str()
						)
					);
					network->addConnection( { c.source, { handle, it->second.front()->name.c_str() } } );
					network->removeConnection( c );
				}
			}
			else if( destinationName != c.destination.name )
			{
				// If the parameter has been renamed due to updating a legacy shader definition,
				// make sure we use this new parameter name for any connections.
				network->addConnection( { c.source, { handle, destinationName } } );
				network->removeConnection( c );
			}
		}

		OutParamNames outParamNames;
		for( const auto &[name, parameters] : outParamMap )
		{
			for( const auto parameter : parameters )
			{
				outParamNames[name].push_back( parameter->name.c_str() );
			}
		}
		replaceMtlxShader( network, handle, std::move( oslShader ), outParamNames );
		replaced.push_back( { handle, shader->getName(), std::move( outParamNames ) } );
	}

	for( const auto &[handle, shaderName, outParamNames] : replaced )
	{
		remapOutputConnections( network, handle, shaderName, outParamNames );
	}
}
