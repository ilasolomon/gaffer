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

#include "GafferUSD/ResolveMaterialBindings.h"

#include "GafferScene/SceneAlgo.h"

#include "Gaffer/NameValuePlug.h"
#include "Gaffer/StringPlug.h"

#include "IECore/SimpleTypedData.h"
#include "IECore/VectorTypedData.h"

#include "boost/algorithm/string/predicate.hpp"

#include "tbb/spin_mutex.h"

#include <map>

using namespace std;
using namespace IECore;
using namespace Gaffer;
using namespace GafferScene;
using namespace GafferUSD;

namespace
{

const std::string g_bindingPrefix( "usd:material:binding" );

bool isBinding( const std::string &name )
{
	return name == g_bindingPrefix || boost::starts_with( name, g_bindingPrefix + ":" );
}

string normalised( const string &path )
{
	string result = path;
	while( result.size() > 1 && result.back() == '/' )
	{
		result.pop_back();
	}
	return result;
}

} // namespace

GAFFER_NODE_DEFINE_TYPE( ResolveMaterialBindings );

size_t ResolveMaterialBindings::g_firstPlugIndex = 0;

ResolveMaterialBindings::ResolveMaterialBindings( const std::string &name )
	:	FilteredSceneProcessor( name, IECore::PathMatcher::EveryMatch )
{
	storeIndexOfNextChild( g_firstPlugIndex );
	addChild( new ValuePlug( "remaps" ) );

	// Fast pass-throughs for everything but the attributes.
	for( auto &p : Plug::Range( *outPlug() ) )
	{
		if( p != outPlug()->attributesPlug() )
		{
			p->setInput( inPlug()->getChild<Plug>( p->getName() ) );
		}
	}
}

ResolveMaterialBindings::~ResolveMaterialBindings()
{
}

Gaffer::ValuePlug *ResolveMaterialBindings::remapsPlug()
{
	return getChild<ValuePlug>( g_firstPlugIndex );
}

const Gaffer::ValuePlug *ResolveMaterialBindings::remapsPlug() const
{
	return getChild<ValuePlug>( g_firstPlugIndex );
}

void ResolveMaterialBindings::affects( const Gaffer::Plug *input, AffectedPlugsContainer &outputs ) const
{
	FilteredSceneProcessor::affects( input, outputs );

	if(
		input == filterPlug() ||
		input == inPlug()->attributesPlug() ||
		remapsPlug()->isAncestorOf( input )
	)
	{
		outputs.push_back( outPlug()->attributesPlug() );
	}
}

std::string ResolveMaterialBindings::remap( const std::string &path, const std::vector<std::pair<std::string, std::string>> &remaps )
{
	for( const auto &[fromPath, toPath] : remaps )
	{
		const string from = normalised( fromPath );
		const string to = toPath.empty() ? "/" : normalised( toPath );
		if( from.empty() )
		{
			continue;
		}

		if( from == "/" )
		{
			if( boost::starts_with( path, "/" ) )
			{
				return to == "/" ? path : to + path;
			}
			continue;
		}

		if( path == from )
		{
			return to;
		}
		if( boost::starts_with( path, from ) && path[from.size()] == '/' )
		{
			return ( to == "/" ? "" : to ) + path.substr( from.size() );
		}
	}

	return path;
}

IECore::CompoundDataPtr ResolveMaterialBindings::missingMaterials( const GafferScene::ScenePlug *scene )
{
	map<string, vector<string>> bindings;
	tbb::spin_mutex mutex;

	auto collect = [&] ( const ScenePlug *scene, const ScenePlug::ScenePath &path ) {
		ConstCompoundObjectPtr attributes = scene->attributesPlug()->getValue();
		for( const auto &[name, value] : attributes->members() )
		{
			if( !isBinding( name.string() ) )
			{
				continue;
			}
			if( const auto *material = runTimeCast<const StringData>( value.get() ) )
			{
				tbb::spin_mutex::scoped_lock lock( mutex );
				bindings[material->readable()].push_back( ScenePlug::pathToString( path ) );
			}
		}
		return true;
	};
	SceneAlgo::parallelTraverse( scene, collect );

	CompoundDataPtr result = new CompoundData;
	for( auto &[material, locations] : bindings )
	{
		ScenePlug::ScenePath materialPath;
		ScenePlug::stringToPath( material, materialPath );
		if( !materialPath.empty() && SceneAlgo::exists( scene, materialPath ) )
		{
			continue;
		}
		sort( locations.begin(), locations.end() );
		// A location bound by several purposes to the same material is listed once.
		locations.erase( unique( locations.begin(), locations.end() ), locations.end() );
		result->writable()[material] = new StringVectorData( locations );
	}

	return result;
}

std::vector<std::pair<std::string, std::string>> ResolveMaterialBindings::remaps() const
{
	vector<pair<string, string>> result;
	for( const auto &plug : NameValuePlug::Range( *remapsPlug() ) )
	{
		if( const BoolPlug *enabled = plug->enabledPlug() )
		{
			if( !enabled->getValue() )
			{
				continue;
			}
		}
		const StringPlug *to = plug->valuePlug<StringPlug>();
		if( !to )
		{
			continue;
		}
		const string from = plug->namePlug()->getValue();
		if( from.empty() )
		{
			continue;
		}
		result.push_back( { from, to->getValue() } );
	}
	return result;
}

void ResolveMaterialBindings::hashAttributes( const ScenePath &path, const Gaffer::Context *context, const GafferScene::ScenePlug *parent, IECore::MurmurHash &h ) const
{
	const auto r = ( filterValue( context ) & PathMatcher::ExactMatch ) ? remaps() : vector<pair<string, string>>();
	if( r.empty() )
	{
		h = inPlug()->attributesPlug()->hash();
		return;
	}

	FilteredSceneProcessor::hashAttributes( path, context, parent, h );
	inPlug()->attributesPlug()->hash( h );
	for( const auto &[from, to] : r )
	{
		h.append( from );
		h.append( to );
	}
}

IECore::ConstCompoundObjectPtr ResolveMaterialBindings::computeAttributes( const ScenePath &path, const Gaffer::Context *context, const GafferScene::ScenePlug *parent ) const
{
	ConstCompoundObjectPtr inputAttributes = inPlug()->attributesPlug()->getValue();
	const auto r = ( filterValue( context ) & PathMatcher::ExactMatch ) ? remaps() : vector<pair<string, string>>();
	if( r.empty() )
	{
		return inputAttributes;
	}

	CompoundObjectPtr result;
	for( const auto &[name, value] : inputAttributes->members() )
	{
		if( !isBinding( name.string() ) )
		{
			continue;
		}
		const StringData *binding = runTimeCast<const StringData>( value.get() );
		if( !binding )
		{
			continue;
		}
		const string remapped = remap( binding->readable(), r );
		if( remapped == binding->readable() )
		{
			continue;
		}
		if( !result )
		{
			result = new CompoundObject;
			// Shallow copy : the other members are shared with the input.
			result->members() = inputAttributes->members();
		}
		result->members()[name] = new StringData( remapped );
	}

	return result ? result : inputAttributes;
}
