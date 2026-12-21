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

#include "GafferMoonRay/MoonRayShader.h"

#include "IECoreMoonRay/ClassAlgo.h"

#include "GafferScene/ShaderTweakProxy.h"

#include "Gaffer/CompoundNumericPlug.h"
#include "Gaffer/Metadata.h"
#include "Gaffer/NumericPlug.h"
#include "Gaffer/StringPlug.h"
#include "Gaffer/TypedObjectPlug.h"
#include "Gaffer/TypedPlug.h"

#include "IECore/MessageHandler.h"
#include "IECore/SimpleTypedData.h"

#include "fmt/format.h"

#include <algorithm>
#include <limits>

using namespace std;
using namespace Imath;
using namespace IECore;
using namespace Gaffer;
using namespace GafferScene;
using namespace GafferMoonRay;

namespace
{

ShaderTweakProxy::ShaderLoaderDescription<MoonRayShader> g_shaderTweakProxyLoaderRegistration( "moonray" );

bool hasInterface( const CompoundData *description, const char *name )
{
	const auto &interfaces = description->member<StringVectorData>( "interfaces" )->readable();
	return std::find( interfaces.begin(), interfaces.end(), name ) != interfaces.end();
}

template<typename T>
const T *member( const CompoundData *d, const char *name )
{
	return d->member<T>( name );
}

// Creates a plug for an rdl2 attribute, or returns nullptr for types
// that have no plug equivalent.
PlugPtr createPlug( const std::string &name, const CompoundData *attribute )
{
	const string &type = member<StringData>( attribute, "type" )->readable();
	const Data *defaultValue = member<Data>( attribute, "defaultValue" );
	const Plug::Direction in = Plug::In;
	const unsigned flags = Plug::Default;

	if( type == "Bool" )
	{
		return new BoolPlug( name, in, static_cast<const BoolData *>( defaultValue )->readable(), flags );
	}
	else if( type == "Int" )
	{
		return new IntPlug( name, in, static_cast<const IntData *>( defaultValue )->readable(), std::numeric_limits<int>::lowest(), std::numeric_limits<int>::max(), flags );
	}
	else if( type == "Long" )
	{
		return new IntPlug( name, in, static_cast<int>( static_cast<const Int64Data *>( defaultValue )->readable() ), std::numeric_limits<int>::lowest(), std::numeric_limits<int>::max(), flags );
	}
	else if( type == "Float" )
	{
		return new FloatPlug( name, in, static_cast<const FloatData *>( defaultValue )->readable(), std::numeric_limits<float>::lowest(), std::numeric_limits<float>::max(), flags );
	}
	else if( type == "Double" )
	{
		return new FloatPlug( name, in, static_cast<const DoubleData *>( defaultValue )->readable(), std::numeric_limits<float>::lowest(), std::numeric_limits<float>::max(), flags );
	}
	else if( type == "String" )
	{
		return new StringPlug( name, in, static_cast<const StringData *>( defaultValue )->readable(), flags );
	}
	else if( type == "Rgb" )
	{
		return new Color3fPlug( name, in, static_cast<const Color3fData *>( defaultValue )->readable(), Color3f( std::numeric_limits<float>::lowest() ), Color3f( std::numeric_limits<float>::max() ), flags );
	}
	else if( type == "Rgba" || type == "Vec4f" || type == "Vec4d" )
	{
		return new Color4fPlug( name, in, static_cast<const Color4fData *>( defaultValue )->readable(), Color4f( std::numeric_limits<float>::lowest() ), Color4f( std::numeric_limits<float>::max() ), flags );
	}
	else if( type == "Vec2f" || type == "Vec2d" )
	{
		return new V2fPlug( name, in, static_cast<const V2fData *>( defaultValue )->readable(), V2f( std::numeric_limits<float>::lowest() ), V2f( std::numeric_limits<float>::max() ), flags );
	}
	else if( type == "Vec3f" || type == "Vec3d" )
	{
		return new V3fPlug( name, in, static_cast<const V3fData *>( defaultValue )->readable(), V3f( std::numeric_limits<float>::lowest() ), V3f( std::numeric_limits<float>::max() ), flags );
	}
	else if( type == "Mat4f" || type == "Mat4d" )
	{
		return new M44fPlug( name, in, static_cast<const M44fData *>( defaultValue )->readable(), flags );
	}
	else if( type == "SceneObject*" )
	{
		// Takes a connection from another shader (eg a material layer).
		return new Plug( name, in, flags );
	}
	else if( type == "BoolVector" )
	{
		return new BoolVectorDataPlug( name, in, static_cast<const BoolVectorData *>( defaultValue ), flags );
	}
	else if( type == "IntVector" )
	{
		return new IntVectorDataPlug( name, in, static_cast<const IntVectorData *>( defaultValue ), flags );
	}
	else if( type == "FloatVector" )
	{
		return new FloatVectorDataPlug( name, in, static_cast<const FloatVectorData *>( defaultValue ), flags );
	}
	else if( type == "StringVector" )
	{
		return new StringVectorDataPlug( name, in, static_cast<const StringVectorData *>( defaultValue ), flags );
	}
	else if( type == "RgbVector" )
	{
		return new Color3fVectorDataPlug( name, in, static_cast<const Color3fVectorData *>( defaultValue ), flags );
	}
	else if( type == "Vec2fVector" )
	{
		return new V2fVectorDataPlug( name, in, static_cast<const V2fVectorData *>( defaultValue ), flags );
	}
	else if( type == "Vec3fVector" )
	{
		return new V3fVectorDataPlug( name, in, static_cast<const V3fVectorData *>( defaultValue ), flags );
	}

	return nullptr;
}

} // namespace

IE_CORE_DEFINERUNTIMETYPED( MoonRayShader );

MoonRayShader::MoonRayShader( const std::string &name )
	:	GafferScene::Shader( name )
{
	// A generic output, replaced by a typed one for maps in `loadShader()`.
	// It must exist from the start because MoonRayLight connects to it.
	addChild( new Plug( "out", Plug::Out ) );
}

MoonRayShader::~MoonRayShader()
{
}

std::string MoonRayShader::shaderType( const std::string &className )
{
	ConstCompoundDataPtr description = IECoreMoonRay::ClassAlgo::describe( className );
	const CompoundData *d = description.get();
	if( hasInterface( d, "Light" ) )
	{
		return "moonray:light";
	}
	else if( hasInterface( d, "LightFilter" ) )
	{
		return "moonray:lightFilter";
	}
	else if( hasInterface( d, "Material" ) )
	{
		return "moonray:surface";
	}
	else if( hasInterface( d, "Displacement" ) )
	{
		return "moonray:displacement";
	}
	else if( hasInterface( d, "VolumeShader" ) )
	{
		return "moonray:volume";
	}
	else if( hasInterface( d, "Map" ) || hasInterface( d, "NormalMap" ) )
	{
		return "moonray:shader";
	}
	return "";
}

void MoonRayShader::loadShader( const std::string &shaderName, bool keepExistingValues )
{
	ConstCompoundDataPtr description = IECoreMoonRay::ClassAlgo::describe( shaderName );
	const string type = shaderType( shaderName );
	if( type.empty() )
	{
		throw IECore::Exception( fmt::format( "MoonRay class \"{}\" is not a shader or light", shaderName ) );
	}

	Plug *parameters = parametersPlug()->source();
	if( !keepExistingValues )
	{
		parameters->clearChildren();
	}

	namePlug()->setValue( shaderName );
	typePlug()->setValue( type );

	const CompoundData *attributes = description->member<CompoundData>( "attributes" );
	for( const auto &attributeName : description->member<StringVectorData>( "attributeNames" )->readable() )
	{
		if( attributeName == "node_xform" )
		{
			// Lights and light filters are positioned by Gaffer's transform.
			continue;
		}
		const CompoundData *attribute = attributes->member<CompoundData>( attributeName );
		PlugPtr plug = createPlug( attributeName, attribute );
		if( !plug )
		{
			continue;
		}
		if( Plug *existing = parameters->getChild<Plug>( attributeName ) )
		{
			if( existing->typeId() == plug->typeId() )
			{
				continue;
			}
			parameters->removeChild( existing );
		}
		parameters->addChild( plug );
	}

	// Maps produce a colour and normal maps a vector, which may be
	// connected to bindable parameters. Everything else is only
	// referenced by other objects.
	PlugPtr out;
	if( type == "moonray:shader" )
	{
		if( hasInterface( description.get(), "NormalMap" ) )
		{
			out = new V3fPlug( "out", Plug::Out );
		}
		else
		{
			out = new Color3fPlug( "out", Plug::Out );
		}
	}
	else
	{
		out = new Plug( "out", Plug::Out );
	}

	Plug *existingOut = outPlug();
	if( !existingOut || existingOut->typeId() != out->typeId() )
	{
		setChild( "out", out );
	}
}
