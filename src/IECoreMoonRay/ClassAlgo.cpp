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

#include "IECoreMoonRay/ClassAlgo.h"

#include "DataAlgo.h"

#include "IECore/Exception.h"
#include "IECore/SimpleTypedData.h"

#include "scene_rdl2/scene/rdl2/rdl2.h"

#include <filesystem>
#include <mutex>
#include <unordered_map>

using namespace std;
using namespace IECore;
using namespace IECoreMoonRay;
namespace rdl2 = scene_rdl2::rdl2;

namespace
{

const string g_proxySuffix = ".so.proxy";

// A SceneContext used only to load classes, never to create objects.
struct ClassContext
{
	ClassContext()
	{
		context.setProxyModeEnabled( true );
		context.setDsoPath( ClassAlgo::dsoPath() );
	}

	rdl2::SceneContext context;
	std::mutex mutex;
	std::unordered_map<string, ConstCompoundDataPtr> descriptions;
};

ClassContext &classContext()
{
	static ClassContext *c = new ClassContext;
	return *c;
}

// Must be called with the mutex held.
const rdl2::SceneClass *loadClass( ClassContext &c, const std::string &className )
{
	if( c.context.sceneClassExists( className ) )
	{
		return c.context.getSceneClass( className );
	}
	try
	{
		return c.context.createSceneClass( className );
	}
	catch( ... )
	{
		return nullptr;
	}
}

StringVectorDataPtr interfaceNames( int interfaces )
{
	StringVectorDataPtr result = new StringVectorData;
	for( int bit = 0; bit < 31; ++bit )
	{
		if( interfaces & ( 1 << bit ) )
		{
			const string name = rdl2::interfaceTypeName( rdl2::SceneObjectInterface( 1 << bit ) );
			if( name.compare( 0, 5, "Not a" ) != 0 )
			{
				result->writable().push_back( name );
			}
		}
	}
	return result;
}

} // namespace

std::string ClassAlgo::dsoPath()
{
	for( const char *var : { "GAFFERMOONRAY_DSO_PATH", "RDL2_DSO_PATH" } )
	{
		if( const char *v = getenv( var ) )
		{
			if( *v )
			{
				return v;
			}
		}
	}
	return string( IECOREMOONRAY_CLIENT_ROOT ) + "/rdl2dso";
}

IECore::ConstStringVectorDataPtr ClassAlgo::classNames()
{
	static ConstStringVectorDataPtr g_names = [] {
		StringVectorDataPtr result = new StringVectorData;
		std::error_code ec;
		// The DSO path may hold several directories separated by ':' (';' on
		// Windows, where paths start with a drive).
#ifdef _WIN32
		const char separator = ';';
#else
		const char separator = ':';
#endif
		string paths = dsoPath();
		size_t start = 0;
		while( start <= paths.size() )
		{
			size_t end = paths.find( separator, start );
			if( end == string::npos ) end = paths.size();
			const string dir = paths.substr( start, end - start );
			start = end + 1;
			if( dir.empty() )
			{
				continue;
			}
			for( const auto &entry : std::filesystem::directory_iterator( dir, ec ) )
			{
				const string f = entry.path().filename().string();
				if( f.size() > g_proxySuffix.size() && f.compare( f.size() - g_proxySuffix.size(), string::npos, g_proxySuffix ) == 0 )
				{
					result->writable().push_back( f.substr( 0, f.size() - g_proxySuffix.size() ) );
				}
			}
		}
		std::sort( result->writable().begin(), result->writable().end() );
		return result;
	}();
	return g_names;
}

bool ClassAlgo::classExists( const std::string &className )
{
	ClassContext &c = classContext();
	std::lock_guard<std::mutex> lock( c.mutex );
	return loadClass( c, className );
}

IECore::ConstCompoundDataPtr ClassAlgo::describe( const std::string &className )
{
	ClassContext &c = classContext();
	std::lock_guard<std::mutex> lock( c.mutex );

	auto it = c.descriptions.find( className );
	if( it != c.descriptions.end() )
	{
		return it->second;
	}

	const rdl2::SceneClass *sceneClass = loadClass( c, className );
	if( !sceneClass )
	{
		throw IECore::Exception( "MoonRay class \"" + className + "\" not found in \"" + dsoPath() + "\"" );
	}

	// Group membership.
	std::unordered_map<const rdl2::Attribute *, string> groups;
	for( auto g = sceneClass->beginGroups(); g != sceneClass->endGroups(); ++g )
	{
		for( const rdl2::Attribute *a : sceneClass->getAttributeGroup( *g ) )
		{
			groups[a] = *g;
		}
	}

	CompoundDataPtr result = new CompoundData;
	result->writable()["interfaces"] = interfaceNames( sceneClass->getDeclaredInterface() );
	StringVectorDataPtr attributeNames = new StringVectorData;
	CompoundDataPtr attributes = new CompoundData;

	for( auto it = sceneClass->beginAttributes(); it != sceneClass->endAttributes(); ++it )
	{
		const rdl2::Attribute &a = **it;
		attributeNames->writable().push_back( a.getName() );

		CompoundDataPtr d = new CompoundData;
		auto &m = d->writable();
		m["type"] = new StringData( rdl2::attributeTypeName( a.getType() ) );
		if( DataPtr v = DataAlgo::defaultValue( a ) )
		{
			m["defaultValue"] = v;
		}
		m["bindable"] = new BoolData( a.isBindable() );
		m["filename"] = new BoolData( a.isFilename() );
		if( a.getType() == rdl2::TYPE_SCENE_OBJECT || a.getType() == rdl2::TYPE_SCENE_OBJECT_VECTOR || a.getType() == rdl2::TYPE_SCENE_OBJECT_INDEXABLE )
		{
			m["objectType"] = interfaceNames( a.getObjectType() );
		}
		auto g = groups.find( &a );
		m["group"] = new StringData( g != groups.end() ? g->second : "" );

		if( a.isEnumerable() )
		{
			StringVectorDataPtr enumNames = new StringVectorData;
			IntVectorDataPtr enumValues = new IntVectorData;
			for( auto e = a.beginEnumValues(); e != a.endEnumValues(); ++e )
			{
				enumValues->writable().push_back( e->first );
				enumNames->writable().push_back( e->second );
			}
			m["enumNames"] = enumNames;
			m["enumValues"] = enumValues;
		}

		CompoundDataPtr metadata = new CompoundData;
		for( auto md = a.beginMetadata(); md != a.endMetadata(); ++md )
		{
			metadata->writable()[md->first] = new StringData( md->second );
		}
		m["metadata"] = metadata;
		m["aliases"] = new StringVectorData( a.getAliases() );

		attributes->writable()[a.getName()] = d;
	}

	result->writable()["attributeNames"] = attributeNames;
	result->writable()["attributes"] = attributes;

	c.descriptions[className] = result;
	return result;
}
