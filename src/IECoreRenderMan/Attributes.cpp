//////////////////////////////////////////////////////////////////////////
//
//  Copyright (c) 2024, Cinesite VFX Ltd. All rights reserved.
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

#include "Attributes.h"

#include "ParamListAlgo.h"
#include "Loader.h"

#include "IECoreRenderMan/ShaderNetworkAlgo.h"

#include "IECoreScene/ShaderNetwork.h"

#include "IECore/SimpleTypedData.h"

#include "boost/algorithm/string.hpp"
#include "boost/algorithm/string/predicate.hpp"
#include "boost/container/flat_map.hpp"

#include "fmt/format.h"

using namespace std;
using namespace IECore;
using namespace IECoreScene;
using namespace IECoreRenderMan;

namespace
{

// List generated from `$RMANTREE/lib/defaults/PRManPrimVars.args` using
// `contrib/scripts/renderManPrototypeAttributes.py`.
boost::container::flat_map<InternedString, RtUString> g_prototypeAttributes = {
	{ "ri:identifier:object", RtUString( "identifier:object" ) },
	{ "ri:stats:prototypeIdentifier", RtUString( "stats:prototypeIdentifier" ) },
	{ "ri:derivatives:extrapolate", RtUString( "derivatives:extrapolate" ) },
	{ "ri:trace:autobias", RtUString( "trace:autobias" ) },
	{ "ri:trace:bias", RtUString( "trace:bias" ) },
	{ "ri:trace:sssautobias", RtUString( "trace:sssautobias" ) },
	{ "ri:trace:sssbias", RtUString( "trace:sssbias" ) },
	{ "ri:trace:displacements", RtUString( "trace:displacements" ) },
	{ "ri:displacementbound:CoordinateSystem", RtUString( "displacementbound:CoordinateSystem" ) },
	{ "ri:displacementbound:offscreen", RtUString( "displacementbound:offscreen" ) },
	{ "ri:displacementbound:sphere", RtUString( "displacementbound:sphere" ) },
	{ "ri:displacement:ignorereferenceinstance", RtUString( "displacement:ignorereferenceinstance" ) },
	{ "ri:Ri:Orientation", RtUString( "Ri:Orientation" ) },
	{ "ri:dice:micropolygonlength", RtUString( "dice:micropolygonlength" ) },
	{ "ri:dice:offscreenstrategy", RtUString( "dice:offscreenstrategy" ) },
	{ "ri:dice:rasterorient", RtUString( "dice:rasterorient" ) },
	{ "ri:dice:referencecamera", RtUString( "dice:referencecamera" ) },
	{ "ri:dice:referenceinstance", RtUString( "dice:referenceinstance" ) },
	{ "ri:dice:strategy", RtUString( "dice:strategy" ) },
	{ "ri:dice:worlddistancelength", RtUString( "dice:worlddistancelength" ) },
	{ "ri:Ri:GeometricApproximationFocusFactor", RtUString( "Ri:GeometricApproximationFocusFactor" ) },
	{ "ri:dice:offscreenmultiplier", RtUString( "dice:offscreenmultiplier" ) },
	{ "ri:falloffpower", RtUString( "falloffpower" ) },
	{ "ri:curve:opacitysamples", RtUString( "curve:opacitysamples" ) },
	{ "ri:curve:widthaffectscurvature", RtUString( "curve:widthaffectscurvature" ) },
	{ "ri:dice:minlength", RtUString( "dice:minlength" ) },
	{ "ri:dice:minlengthspace", RtUString( "dice:minlengthspace" ) },
	{ "ri:Ri:Bound", RtUString( "Ri:Bound" ) },
	{ "ri:volume:aggregate", RtUString( "volume:aggregate" ) },
	{ "ri:volume:dsominmax", RtUString( "volume:dsominmax" ) },
	{ "ri:volume:fps", RtUString( "volume:fps" ) },
	{ "ri:volume:shutteroffset", RtUString( "volume:shutteroffset" ) },
	{ "ri:volume:velocityshuttercorrection", RtUString( "volume:velocityshuttercorrection" ) },
	{ "ri:volume:aggregaterespectvisibility", RtUString( "volume:aggregaterespectvisibility" ) },
	{ "ri:volume:dsovelocity", RtUString( "volume:dsovelocity" ) },
	{ "ri:dice:pretessellate", RtUString( "dice:pretessellate" ) },
	{ "ri:dice:watertight", RtUString( "dice:watertight" ) },
	{ "ri:shade:faceset", RtUString( "shade:faceset" ) },
	{ "ri:stitchbound:CoordinateSystem", RtUString( "stitchbound:CoordinateSystem" ) },
	{ "ri:stitchbound:sphere", RtUString( "stitchbound:sphere" ) },
	{ "ri:trimcurve:sense", RtUString( "trimcurve:sense" ) },
	{ "ri:polygon:concave", RtUString( "polygon:concave" ) },
	{ "ri:polygon:smoothdisplacement", RtUString( "polygon:smoothdisplacement" ) },
	{ "ri:polygon:smoothnormals", RtUString( "polygon:smoothnormals" ) },
	{ "ri:procedural:immediatesubdivide", RtUString( "procedural:immediatesubdivide" ) },
	{ "ri:procedural:reentrant", RtUString( "procedural:reentrant" ) }
};

const string g_renderManPrefix( "ri:" );
const IECore::InternedString g_automaticInstancingAttributeName( "gaffer:automaticInstancing" );
const IECore::InternedString g_dsoMinMaxAttributeName( "ri:volume:dsominmax" );
const IECore::InternedString g_mtlxVolumeAttributeName( "mtlx:volume" );
const InternedString g_doubleSidedAttributeName( "doubleSided" );
const InternedString g_lightAttributeName( "light" );
const InternedString g_lightMuteAttributeName( "light:mute" );
const InternedString g_renderManLightFilterAttributeName( "ri:lightFilter" );
const RtUString g_userMaterialId( "user:__materialid" );

// Returns `names` followed by the same names with the `:full` suffix. USD material
// bindings with the `full` purpose are loaded by IECoreUSD with that suffix (eg.
// `mtlx:surface:full`), and are what a final render should use when there is no
// all-purpose binding (Houdini often binds by purpose only). Plain names come first,
// so that shaders assigned in Gaffer win over purpose bindings loaded from USD.
std::vector<IECore::InternedString> withFullPurpose( std::initializer_list<IECore::InternedString> names )
{
	std::vector<IECore::InternedString> result( names );
	for( const auto &name : names )
	{
		result.push_back( name.string() + ":full" );
	}
	return result;
}

const vector<InternedString> g_displacementAttributeNames = withFullPurpose( { "ri:displacement", "mtlx:displacement", "osl:displacement", "displacement" } );
const vector<InternedString> g_lightAttributeNames = { "ri:light", "light" };
const vector<InternedString> g_surfaceAttributeNames = withFullPurpose( { "ri:surface", "mtlx:surface", "surface" } );
// `mtlx:volume` is converted to `PxrVolume` by `ShaderNetworkAlgo::convertUSDShaders()`.
const vector<InternedString> g_volumeAttributeNames = withFullPurpose( { "ri:volume", "mtlx:volume", "volume" } );

template<typename T>
T *attributeCast( const IECore::RunTimeTyped *v, const IECore::InternedString &name )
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

	IECore::msg( IECore::Msg::Warning, "IECoreRenderMan::Renderer", fmt::format( "Expected {} but got {} for attribute \"{}\".", T::staticTypeName(), v->typeName(), name.c_str() ) );
	return nullptr;
}

template<typename T>
T attributeCast( const IECore::RunTimeTyped *v, const IECore::InternedString &name, const T &defaultValue )
{
	using DataType = IECore::TypedData<T>;
	auto d = attributeCast<const DataType>( v, name );
	return d ? d->readable() : defaultValue;
}

template<typename T>
const T *attribute( const CompoundObject::ObjectMap &attributes, IECore::InternedString name )
{
	auto it = attributes.find( name );
	if( it == attributes.end() )
	{
		return nullptr;
	}

	return attributeCast<const T>( it->second.get(), name );
}

template<typename T>
T attributeValue( const CompoundObject::ObjectMap &attributes, IECore::InternedString name, const T &defaultValue )
{
	using DataType = IECore::TypedData<T>;
	const DataType *data = attribute<DataType>( attributes, name );
	return data ? data->readable() : defaultValue;
}

pair<InternedString, const ShaderNetwork *> shaderNetworkAttribute( const CompoundObject::ObjectMap &attributes, const vector<InternedString> &attributeNames )
{
	for( const auto &name : attributeNames )
	{
		if( const auto *shaderNetwork = attribute<ShaderNetwork>( attributes, name ) )
		{
			return { name, shaderNetwork };
		}
	}
	return { InternedString(), nullptr };
}

bool isUSDMeshLight( const IECoreScene::ShaderNetwork *lightShader )
{
	const IECoreScene::Shader *outputShader = lightShader->outputShader();
	return outputShader && outputShader->getName() == "MeshLight";
}

bool isPxrMeshLight( const IECoreScene::ShaderNetwork *lightShader )
{
	const IECoreScene::Shader *outputShader = lightShader->outputShader();
	return outputShader && outputShader->getName() == "PxrMeshLight";
}

IECoreScene::ConstShaderNetworkPtr g_facingRatio = []() {

	ShaderNetworkPtr result = new ShaderNetwork;

	const InternedString facingRatioHandle = result->addShader(
		"facingRatio", new Shader( "PxrFacingRatio" )
	);
	const InternedString toFloat3Handle = result->addShader(
		"toFloat3", new Shader( "PxrToFloat3" )
	);
	const InternedString constantHandle = result->addShader(
		"defaultFacingRatio", new Shader( "PxrConstant" )
	);

	result->addConnection( { { facingRatioHandle, "resultF" }, { toFloat3Handle, "input" } } );
	result->addConnection( { { toFloat3Handle, "resultRGB" }, { constantHandle, "emitColor" } } );
	result->setOutput( { "defaultFacingRatio", "out" } );

	return result;

} ();

IECoreScene::ConstShaderNetworkPtr g_black = []() {

	ShaderNetworkPtr result = new ShaderNetwork;
	const InternedString blackHandle = result->addShader(
		"black", new Shader( "PxrBlack" )
	);
	result->setOutput( { blackHandle, "out" } );

	return result;

} ();

const std::string g_renderAttributePrefix( "render:" );
const std::string g_userAttributePrefix( "user:" );

} // namespace

Attributes::Attributes( const IECore::CompoundObject *attributes, MaterialCache *materialCache )
{
	const auto *lightShader = attribute<ShaderNetwork>( attributes->members(), g_lightAttributeName );
	m_isUSDMeshLight = lightShader && ::isUSDMeshLight( lightShader );

	ConstCompoundObjectPtr modifiedAttributes = ShaderNetworkAlgo::convertUSDMeshLightAttributes( attributes );
	attributes = modifiedAttributes.get();

	// Convert shaders.

	const auto [surfaceName, surface] = shaderNetworkAttribute( attributes->members(), g_surfaceAttributeNames );
	const auto [volumeName, volume] = shaderNetworkAttribute( attributes->members(), g_volumeAttributeNames );

	InternedString materialId;
	if( volume )
	{
		// We can only choose a single material - either a volume or a surface.
		// RenderMan supports rendering closed geometry (as well as VDBs) with a
		// volume shader, so if a volume shader is assigned then we use it for all
		// geometry types.
		m_material = materialCache->getMaterial( volume, volumeName, attributes );
		materialId = volume->getOutput().shader;
	}
	else
	{
		// No volume shader available, so use surface shader, falling back to a simple
		// facing ratio.
		// > Note : This is no good for VDBs, but we don't fall back to a default
		// > volume as we don't know the right value for the `densityFloatPrimVar`
		// > parameter.
		m_material = materialCache->getMaterial( surface ? surface : g_facingRatio.get(), surface ? surfaceName : InternedString(), attributes );
		materialId = surface ? surface->getOutput().shader : g_facingRatio->getOutput().shader;
	}

	if( !volume )
	{
		// Face set materials, loaded from USD GeomSubsets as `<surfaceAttribute>:geomSubset:<faceSetName>`.
		// As for the main material, the first matching name in `g_surfaceAttributeNames` wins.
		std::map<std::string, std::pair<size_t, std::pair<InternedString, const ShaderNetwork *>>> faceSetSurfaces;
		for( const auto &[name, value] : attributes->members() )
		{
			const size_t pos = name.string().find( ":geomSubset:" );
			if( pos == std::string::npos )
			{
				continue;
			}
			auto shaderNetwork = runTimeCast<const ShaderNetwork>( value.get() );
			const auto surfaceIt = std::find( g_surfaceAttributeNames.begin(), g_surfaceAttributeNames.end(), InternedString( name.string().substr( 0, pos ) ) );
			if( !shaderNetwork || surfaceIt == g_surfaceAttributeNames.end() )
			{
				continue;
			}
			const size_t priority = surfaceIt - g_surfaceAttributeNames.begin();
			auto [it, inserted] = faceSetSurfaces.try_emplace( name.string().substr( pos + 12 ), priority, std::make_pair( name, shaderNetwork ) );
			if( !inserted && priority < it->second.first )
			{
				it->second = { priority, { name, shaderNetwork } };
			}
		}
		for( const auto &[faceSetName, surface] : faceSetSurfaces )
		{
			m_faceSetMaterials[faceSetName] = materialCache->getMaterial( surface.second.second, surface.second.first, attributes );
		}
	}

	const auto [displacementName, displacement] = shaderNetworkAttribute( attributes->members(), g_displacementAttributeNames );
	if( displacement )
	{
		m_displacement = materialCache->getDisplacement( displacement, displacementName, attributes );
	}

	// Face set displacements, loaded from USD GeomSubsets as `<displacementAttribute>:geomSubset:<faceSetName>`.
	// As for the main displacement, the first matching name in `g_displacementAttributeNames` wins.
	std::map<std::string, std::pair<size_t, std::pair<InternedString, const ShaderNetwork *>>> faceSetDisplacements;
	if( !volume )
	{
		for( const auto &[name, value] : attributes->members() )
		{
			const size_t pos = name.string().find( ":geomSubset:" );
			if( pos == std::string::npos )
			{
				continue;
			}
			auto shaderNetwork = runTimeCast<const ShaderNetwork>( value.get() );
			const auto displacementIt = std::find( g_displacementAttributeNames.begin(), g_displacementAttributeNames.end(), InternedString( name.string().substr( 0, pos ) ) );
			if( !shaderNetwork || displacementIt == g_displacementAttributeNames.end() )
			{
				continue;
			}
			const size_t priority = displacementIt - g_displacementAttributeNames.begin();
			auto [it, inserted] = faceSetDisplacements.try_emplace( name.string().substr( pos + 12 ), priority, std::make_pair( name, shaderNetwork ) );
			if( !inserted && priority < it->second.first )
			{
				it->second = { priority, { name, shaderNetwork } };
			}
		}
		for( const auto &[faceSetName, faceSetDisplacement] : faceSetDisplacements )
		{
			m_faceSetDisplacements[faceSetName] = materialCache->getDisplacement( faceSetDisplacement.second.second, faceSetDisplacement.second.first, attributes );
		}
	}

	m_lightShader = shaderNetworkAttribute( attributes->members(), g_lightAttributeNames ).second;
	if( m_lightShader && isPxrMeshLight( m_lightShader.get() ) )
	{
		// Mesh lights default to having a black material so they don't appear
		// in indirect rays, but the user can override with a surface assignment
		// if they want further control. Other lights don't have materials.
		// We assume that a volume shader makes no sense here.
		// We check for `m_isUSDMeshLight` because after the `convertUSDMeshLightAttributes()`
		// call above, all mesh lights are PxrMeshLight and the only remaining evidence we have
		// that a light started as a USDMeshLight is `m_isUSDMeshLight`.
		m_lightMaterial = materialCache->getMaterial( ( surface && !m_isUSDMeshLight ) ? surface : g_black.get(), ( surface && !m_isUSDMeshLight ) ? surfaceName : InternedString(), attributes );
	}

	// Set up material id for PxrCryptomatte. This can be overridden if desired
	// by specifying it in `attributes`, in which case it will be set again below.
	m_instanceAttributes.SetString( g_userMaterialId, RtUString( materialId.c_str() ) );

	// Convert attributes into parameter lists for instances and prototypes, and
	// calculate a hash for how the latter affects automatic instancing.

	if( attributeValue<bool>( attributes->members(), g_automaticInstancingAttributeName, true ) )
	{
		m_prototypeHash.emplace( IECore::MurmurHash() );
		if( displacement )
		{
			displacement->hash( *m_prototypeHash );
		}
		for( const auto &[faceSetName, faceSetDisplacement] : faceSetDisplacements )
		{
			m_prototypeHash->append( faceSetName );
			faceSetDisplacement.second.second->hash( *m_prototypeHash );
		}
	}

	for( const auto &[name, value] : attributes->members() )
	{
		auto data = runTimeCast<const Data>( value.get() );
		if( !data )
		{
			continue;
		}

		auto it = g_prototypeAttributes.find( name );
		if( it != g_prototypeAttributes.end() )
		{
			ParamListAlgo::convertParameter( it->second, data, m_prototypeAttributes );
			if( m_prototypeHash )
			{
				/// \todo Make the hash match between non-specified attributes and attributes which
				/// are explicitly specified with their default values.
				data->hash( *m_prototypeHash );
			}
			continue;
		}

		if( name == g_lightMuteAttributeName )
		{
			ParamListAlgo::convertParameter( Loader::strings().k_lighting_mute, data, m_instanceAttributes );
		}
		else if( name == g_doubleSidedAttributeName )
		{
			int sides = attributeCast<bool>( value.get(), name, true ) ? 2 : 1;
			m_instanceAttributes.SetInteger( Loader::strings().k_Ri_Sides, sides );
		}
		else if( boost::starts_with( name.string(), g_userAttributePrefix ) )
		{
			ParamListAlgo::convertParameter( RtUString( name.c_str() ), data, m_instanceAttributes );
		}
		else if( boost::starts_with( name.string(), g_renderAttributePrefix ) )
		{
			const string withUserPrefix = g_userAttributePrefix + ( name.c_str() + g_renderAttributePrefix.size() );
			ParamListAlgo::convertParameter(
				RtUString( withUserPrefix.c_str() ), data, m_instanceAttributes
			);
		}
		else if( !boost::starts_with( name.c_str(), g_renderManPrefix.c_str() ) )
		{
			// Avoid appending to `m_instanceAttributesHash`.
			continue;
		}
		else
		{
			ParamListAlgo::convertParameter( RtUString( name.c_str() + g_renderManPrefix.size() ), data, m_instanceAttributes );
		}

		value->hash( m_instanceAttributesHash );
	}

	if(
		volume && boost::starts_with( volumeName.string(), g_mtlxVolumeAttributeName.string() ) &&
		attributes->members().find( g_dsoMinMaxAttributeName ) == attributes->members().end()
	)
	{
		// RenderMan bounds the density of a VDB using the min and max of its grids,
		// which assumes that the volume shader doesn't increase the density. A MaterialX
		// volume computes its density with patterns (`power`, constants...) that can,
		// and a majorant that is too low gives a much too bright render. So use RenderMan's
		// unbiased default unless the user asks otherwise.
		m_prototypeAttributes.SetInteger( Loader::strings().k_volume_dsominmax, 0 );
		if( m_prototypeHash )
		{
			m_prototypeHash->append( g_dsoMinMaxAttributeName );
		}
	}

	m_lightFilter = attribute<ShaderNetwork>( attributes->members(), g_renderManLightFilterAttributeName );

	// Only USD mesh lights get these visibility overrides : they have a
	// separate camera-visible surface `Object`, so the light emitter itself
	// should be hidden from camera, indirect and transmission rays. Native
	// PxrMeshLights have no such surface and must remain camera-visible by
	// default (and honour any user-authored visibility).
	if( m_isUSDMeshLight )
	{
		m_lightInstanceAttributes = RtParamList( m_instanceAttributes );

		m_lightInstanceAttributes->SetInteger( Loader::strings().k_visibility_camera, 0 );
		m_lightInstanceAttributes->SetInteger( Loader::strings().k_visibility_indirect, 0 );
		m_lightInstanceAttributes->SetInteger( Loader::strings().k_visibility_transmission, 0 );
		m_lightInstanceAttributes->SetInteger( Loader::strings().k_Ri_Sides, 1 );
	}
}

Attributes::~Attributes()
{
}

const std::optional<IECore::MurmurHash> &Attributes::prototypeHash() const
{
	return m_prototypeHash;
}

const RtParamList &Attributes::prototypeAttributes() const
{
	return m_prototypeAttributes;
}

const RtParamList &Attributes::instanceAttributes() const
{
	return m_instanceAttributes;
}

const IECore::MurmurHash &Attributes::instanceAttributesHash() const
{
	return m_instanceAttributesHash;
}

const RtParamList &Attributes::lightInstanceAttributes() const
{
	return m_lightInstanceAttributes ? *m_lightInstanceAttributes : m_instanceAttributes;
}

const Material *Attributes::material() const
{
	return m_material.get();
}

const Displacement *Attributes::faceSetDisplacement( const std::string &faceSetName ) const
{
	auto it = m_faceSetDisplacements.find( faceSetName );
	return it != m_faceSetDisplacements.end() ? it->second.get() : m_displacement.get();
}

const Material *Attributes::faceSetMaterial( const std::string &faceSetName ) const
{
	auto it = m_faceSetMaterials.find( faceSetName );
	return it != m_faceSetMaterials.end() ? it->second.get() : m_material.get();
}

const Material *Attributes::lightMaterial() const
{
	return m_lightMaterial.get();
}

const IECoreScene::ShaderNetwork *Attributes::lightShader() const
{
	return m_lightShader.get();
}

const IECoreScene::ShaderNetwork *Attributes::lightFilter() const
{
	return m_lightFilter.get();
}

bool Attributes::isUSDMeshLight() const
{
	return m_isUSDMeshLight;
}
