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

#include "IECore/MessageHandler.h"

#include "fmt/format.h"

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

rdl2::SceneObject *convertWalk( const ShaderNetwork::Parameter &outputParameter, const ShaderNetwork *network, const std::string &namePrefix, rdl2::SceneContext &context, ObjectMap &converted )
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
		rdl2::SceneObject *source = convertWalk( connection.source, network, namePrefix, context, converted );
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
		if( !connection.source.name.string().empty() && connection.source.name != "out" )
		{
			msg( Msg::Warning, g_context, fmt::format( "Connection from \"{}.{}\" : MoonRay shaders have a single output, using it", connection.source.shader.string(), connection.source.name.string() ) );
		}
		inputs.push_back( { attribute, source } );
	}

	rdl2::SceneObject::UpdateGuard guard( object );
	ShaderNetworkAlgo::setParameters( object, shader );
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

} // namespace

void ShaderNetworkAlgo::setParameters( rdl2::SceneObject *object, const IECoreScene::Shader *shader )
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
		if( data )
		{
			DataAlgo::setAttribute( object, *attribute, data );
		}
	}
}

rdl2::SceneObject *ShaderNetworkAlgo::convert( const IECoreScene::ShaderNetwork *network, const std::string &namePrefix, rdl2::SceneContext &context )
{
	const ShaderNetwork::Parameter output = network->getOutput();
	if( !output )
	{
		msg( Msg::Warning, g_context, fmt::format( "Network \"{}\" has no output", namePrefix ) );
		return nullptr;
	}
	ObjectMap converted;
	return convertWalk( output, network, namePrefix, context, converted );
}
