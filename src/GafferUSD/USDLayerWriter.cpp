//////////////////////////////////////////////////////////////////////////
//
//  Copyright (c) 2022, Cinesite VFX Ltd. All rights reserved.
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

#include "GafferUSD/USDLayerWriter.h"

#include "GafferUSD/ResolveMaterialBindings.h"

#include "GafferScene/DeleteAttributes.h"
#include "GafferScene/DeleteObject.h"
#include "GafferScene/PathFilter.h"
#include "GafferScene/Prune.h"
#include "GafferScene/SceneAlgo.h"

#include "Gaffer/ContextQuery.h"
#include "Gaffer/NameSwitch.h"
#include "Gaffer/NameValuePlug.h"

#include "IECoreScene/SceneInterface.h"

IECORE_PUSH_DEFAULT_VISIBILITY
#include "pxr/usd/sdf/attributeSpec.h"
#include "pxr/usd/sdf/layer.h"
#include "pxr/usd/sdf/primSpec.h"
#include "pxr/usd/sdf/relationshipSpec.h"
#include "pxr/base/gf/matrix4d.h"
IECORE_POP_DEFAULT_VISIBILITY

#include "IECore/MessageHandler.h"

#include "boost/algorithm/string/join.hpp"
#include "boost/filesystem.hpp"

#include "fmt/format.h"

#include "tbb/parallel_reduce.h"

#include <filesystem>

using namespace std;
using namespace pxr;
using namespace IECore;
using namespace IECoreScene;
using namespace Gaffer;
using namespace GafferScene;
using namespace GafferUSD;

//////////////////////////////////////////////////////////////////////////
// Internal utilities
//////////////////////////////////////////////////////////////////////////

namespace
{

const PathMatcher g_emptyPathMatcher;

struct Filters
{
	bool fullyPruned = true; // True only if all descendants present in `prune`.
	PathMatcher prune;
	PathMatcher deleteObject;
	PathMatcher deleteAttributes;
	ScenePlug::ScenePath localPath;

	void mergeSibling( const Filters &sibling )
	{
		fullyPruned = fullyPruned && sibling.fullyPruned;
		prune.addPaths( sibling.prune );
		deleteAttributes.addPaths( sibling.deleteAttributes );
		deleteObject.addPaths( sibling.deleteObject );
	}

	void mergeChildren( const Filters &children )
	{
		fullyPruned = fullyPruned && children.fullyPruned;
		prune.addPaths( children.prune, localPath );
		deleteAttributes.addPaths( children.deleteAttributes, localPath );
		deleteObject.addPaths( children.deleteObject, localPath );
	}

};

const IECore::InternedString g_schemaTypeAttributeName( "usd:schemaType" );

bool isMaterial( const GafferScene::ScenePlug *scene )
{
	IECore::ConstCompoundObjectPtr attributes = scene->attributesPlug()->getValue();
	const auto *schemaType = attributes->member<IECore::StringData>( g_schemaTypeAttributeName );
	return schemaType && schemaType->readable() == "Material";
}

// Warns about material bindings in `scene` that point at locations that
// don't exist : USD would bind no material to them. This happens when
// materials are moved or renamed after being assigned.
void warnAboutMissingMaterials( const GafferScene::ScenePlug *scene, const std::string &nodeName )
{
	IECore::ConstCompoundDataPtr missingMaterials = ResolveMaterialBindings::missingMaterials( scene );
	if( missingMaterials->readable().empty() )
	{
		return;
	}

	std::vector<std::string> missing;
	for( const auto &[material, data] : missingMaterials->readable() )
	{
		const auto &locations = static_cast<const IECore::StringVectorData *>( data.get() )->readable();
		missing.push_back(
			fmt::format(
				"\"{}\" (bound at \"{}\"{})", material.string(), locations.front(),
				locations.size() > 1 ? fmt::format( " and {} more", locations.size() - 1 ) : ""
			)
		);
	}

	const size_t n = missing.size();
	IECore::msg(
		IECore::Msg::Warning, nodeName,
		fmt::format(
			"{} material{} bound in the `layer` scene {} not there, so {} will bind nothing unless another "
			"layer provides {} : {}. If the materials were moved or renamed, use ResolveMaterialBindings to update "
			"the bindings.",
			n, n > 1 ? "s" : "", n > 1 ? "are" : "is", n > 1 ? "they" : "it", n > 1 ? "them" : "it",
			boost::algorithm::join( missing, ", " )
		)
	);
}

// Recursively builds the PathMatchers held in a Filters struct, such that :
//
// - Objects with identical hashes will be included in `Filter::deleteObject`.
// - Attributes with identical hashes will be included in `Filter::deleteAttributes`.
// - Subtrees which are identical in all properties will be included in `Filter::prune`.
Filters buildFilters( const GafferScene::ScenePlug *baseScene, const GafferScene::ScenePlug *layerScene, const std::vector<float> &frames )
{
	Context::EditableScope childNamesScope( Context::current() );

	// We'll evaluate the childNames at shutter open, seems to be consistent with what we do elsewhere.
	childNamesScope.setFrame( frames[0] );

	return GafferScene::SceneAlgo::parallelReduceLocations(
		baseScene,
		Filters(),
		[&] ( const ScenePlug *scene, const ScenePlug::ScenePath &path ) -> Filters
		{
			bool attributesMatch = true;
			bool objectsMatch = true;
			// Materials are never pruned, and keep their attributes even when
			// unchanged, because Cortex needs them to write bindings to the
			// material from locations that did change. They are removed from
			// the layer by `createDiff()` when identical.
			const bool material = isMaterial( scene );
			bool canPrune = !material;

			Context::EditableScope scope( Context::current() );
			for( auto frame : frames )
			{
				scope.setFrame( frame );

				if( !layerScene->existsPlug()->getValue() )
				{
					return { false, g_emptyPathMatcher, g_emptyPathMatcher, g_emptyPathMatcher, ScenePlug::ScenePath() };
				}

				if( attributesMatch )
				{
					attributesMatch = baseScene->attributesPlug()->hash() == layerScene->attributesPlug()->hash();
					canPrune = canPrune && attributesMatch;
				}

				if( objectsMatch )
				{
					objectsMatch = baseScene->objectPlug()->hash() == layerScene->objectPlug()->hash();
					canPrune = canPrune && objectsMatch;
				}

				if( canPrune )
				{
					canPrune = baseScene->transformPlug()->hash() == layerScene->transformPlug()->hash();
				}

				if( canPrune )
				{
					canPrune = baseScene->boundPlug()->hash() == layerScene->boundPlug()->hash();
				}
			}

			Filters result;
			if( path.size() )
			{
				// We only need the last part, because we prefix with
				// the parent path as we unwind the recursion.
				result.localPath.push_back( path.back() );
			}

			result.fullyPruned = canPrune;
			if( attributesMatch && !material )
			{
				result.deleteAttributes.addPath( result.localPath );
			}
			if( objectsMatch )
			{
				result.deleteObject.addPath( result.localPath );
			}

			return result;
		},
		[]( Filters &result, const Filters &childrenResult )
		{
			result.mergeChildren( childrenResult );
			if( result.fullyPruned )
			{
				result.prune.addPath( result.localPath );
			}
		},
		[]( Filters &result, const Filters &siblingResult )
		{
			result.mergeSibling( siblingResult );
		}
	);
}

class ScopedDirectory : boost::noncopyable
{

	public :

		ScopedDirectory( const std::filesystem::path &p )
			:	m_path( p )
		{
			std::filesystem::create_directories( m_path );
		}

		~ScopedDirectory()
		{
			std::filesystem::remove_all( m_path );
		}

	private :

		std::filesystem::path m_path;

};

void createDirectories( const std::string &fileName )
{
	std::filesystem::path filePath( fileName );
	std::filesystem::path directory = filePath.parent_path();
	if( !directory.empty() )
	{
		std::filesystem::create_directories( directory );
	}
}

// True if `value` is an identity matrix.
bool isIdentity( const VtValue &value )
{
	if( !value.IsHolding<GfMatrix4d>() )
	{
		return false;
	}

	// Element by element, as GafferUSD doesn't link to `usd_gf`.
	const double *m = value.UncheckedGet<GfMatrix4d>().GetArray();
	for( int i = 0; i < 16; ++i )
	{
		if( m[i] != ( i % 5 == 0 ? 1.0 : 0.0 ) )
		{
			return false;
		}
	}
	return true;
}

// Removes the transform of `prim`, and of its descendants, where it is only
// the identity. SceneWriter writes a transform for every location, and in a
// prim that isn't in the base (a location moved or renamed, for instance),
// an identity transform is only noise.
void removeIdentityTransforms( const SdfPrimSpecHandle &prim )
{
	static const TfToken g_transformOp( "xformOp:transform" );
	static const TfToken g_xformOpOrder( "xformOpOrder" );

	const SdfPath transformPath = SdfPath::ReflexiveRelativePath().AppendProperty( g_transformOp );
	const SdfPath orderPath = SdfPath::ReflexiveRelativePath().AppendProperty( g_xformOpOrder );
	if( SdfAttributeSpecHandle transform = prim->GetAttributeAtPath( transformPath ) )
	{
		bool identity = !transform->HasDefaultValue() || isIdentity( transform->GetDefaultValue() );
		for( const auto &[time, value] : transform->GetTimeSampleMap() )
		{
			identity = identity && isIdentity( value );
		}

		SdfAttributeSpecHandle order = prim->GetAttributeAtPath( orderPath );
		const bool onlyTransformOp =
			!order || (
				order->HasDefaultValue() && order->GetDefaultValue().IsHolding<VtTokenArray>() &&
				order->GetDefaultValue().UncheckedGet<VtTokenArray>() == VtTokenArray( { g_transformOp } )
			)
		;

		if( identity && onlyTransformOp )
		{
			prim->RemoveProperty( transform );
			if( order )
			{
				prim->RemoveProperty( order );
			}
		}
	}

	for( const auto &child : prim->GetNameChildren().values() )
	{
		removeIdentityTransforms( child );
	}
}

// Returns `true` if this prim should be retained, or `false` if it should be
// removed from its parent.
bool createDiff( const SdfPrimSpecHandle &prim, SdfLayer &layer, const SdfPrimSpecHandle &basePrim, SdfLayer &baseLayer )
{

	// Author an inactive prim for any children in `basePrim` that are not in
	// `prim`. This prunes the child from the composed scene.

	bool keepThisPrim = false;

	const vector<SdfPrimSpecHandle> childPrims = prim->GetNameChildren().values();
	for( auto &baseChildPrim : basePrim->GetNameChildren().values() )
	{
		if( !prim->GetPrimAtPath( SdfPath::ReflexiveRelativePath().AppendChild( baseChildPrim->GetNameToken() ) ) )
		{
			SdfPrimSpec::New( prim, baseChildPrim->GetName(), SdfSpecifierOver )->SetActive( false );
			keepThisPrim = true;
		}
	}

	// Recurse to process our children (not including newly-made inactive prims),
	// and remove any children we no longer need.

	for( const auto &childPrim : childPrims )
	{
		if( auto baseChildPrim = basePrim->GetPrimAtPath( SdfPath::ReflexiveRelativePath().AppendChild( childPrim->GetNameToken() ) ) )
		{
			if( createDiff( childPrim, layer, baseChildPrim, baseLayer ) )
			{
				keepThisPrim = true;
			}
			else
			{
				prim->RemoveNameChild( childPrim );
			}
		}
		else
		{
			removeIdentityTransforms( childPrim );
			keepThisPrim = true;
		}
	}

	// Author a blocking value for any attributes which exist in the base prim
	// but not on this prim.

	for( const auto &baseAttribute : basePrim->GetAttributes() )
	{
		if( !prim->GetAttributeAtPath( SdfPath::ReflexiveRelativePath().AppendProperty( baseAttribute->GetNameToken() ) ) )
		{
			SdfAttributeSpecHandle attribute = SdfAttributeSpec::New(
				prim, baseAttribute->GetName(), baseAttribute->GetTypeName(),
				baseAttribute->GetVariability(), baseAttribute->IsCustom()
			);
			attribute->SetDefaultValue( VtValue( SdfValueBlock() ) );
			keepThisPrim = true;
		}
	}

	// Author an empty target list for any relationships which exist in the
	// base prim but not on this prim, such as a material binding that was
	// removed. Like the blocking value of an attribute, this stops the base's
	// targets composing through.

	for( const auto &baseRelationship : basePrim->GetRelationships() )
	{
		if( !prim->GetRelationshipAtPath( SdfPath::ReflexiveRelativePath().AppendProperty( baseRelationship->GetNameToken() ) ) )
		{
			SdfRelationshipSpecHandle relationship = SdfRelationshipSpec::New(
				prim, baseRelationship->GetName(), baseRelationship->IsCustom(), baseRelationship->GetVariability()
			);
			relationship->GetTargetPathList().ClearEditsAndMakeExplicit();
			keepThisPrim = true;
		}
	}

	// Remove any properties that are identical to those in the base prim.

	for( const auto &property : prim->GetProperties().values() )
	{
		bool keepThisProperty = false;
		SdfPropertySpecHandle baseProperty = basePrim->GetPropertyAtPath( SdfPath::ReflexiveRelativePath().AppendProperty( property->GetNameToken() ) );
		if( baseProperty )
		{
			for( auto &field : property->ListFields() )
			{
				if( property->GetField( field ) != baseProperty->GetField( field ) )
				{
					keepThisProperty = true;
					break;
				}
			}
		}
		else
		{
			keepThisProperty = true;
		}

		if( keepThisProperty )
		{
			keepThisPrim = true;
		}
		else
		{
			prim->RemoveProperty( property );
		}
	}

	// Remove any metadata that is identical to the metadata on the base prim.
	// Since a prim's type and specifier is stored as metadata, this has the
	// side effect of converting our prim to an "over" if we have the same type
	// as the base prim.
	//
	// I haven't been able to find a way to "deactivate" or "block" metadata like
	// we can for prims and attributes, so we can't block any metadata that exists
	// on the base prim but not this one. The closest I've been able to get is
	// to use `prim->GetSchema().GetFieldDefinition( key )->GetFallbackValue()` to
	// revert to the default value for the field, but that ends up producing things like
	// `kind == ""`, which isn't ideal. So for now we punt on that.

	for( const auto &key : prim->ListInfoKeys() )
	{
		if( prim->GetField( key ) == basePrim->GetField( key ) )
		{
			prim->ClearField( key );
		}
		else
		{
			keepThisPrim = true;
		}
	}

	return keepThisPrim;
}

} // namespace

//////////////////////////////////////////////////////////////////////////
// USDLayerWriter implementation
//////////////////////////////////////////////////////////////////////////

GAFFER_NODE_DEFINE_TYPE( USDLayerWriter );

size_t USDLayerWriter::g_firstPlugIndex = 0;

USDLayerWriter::USDLayerWriter( const std::string &name )
	: TaskNode( name )
{
	storeIndexOfNextChild( g_firstPlugIndex );
	addChild( new ScenePlug( "base", Plug::In ) );
	addChild( new ScenePlug( "layer", Plug::In ) );
	addChild( new StringPlug( "fileName" ) );
	addChild( new ScenePlug( "out", Plug::Out, Plug::Default & ~Plug::Serialisable ) );

	SceneWriterPtr sceneWriter = new SceneWriter( "__sceneWriter" );
	addChild( sceneWriter );

	NameSwitchPtr sceneSwitch = new NameSwitch( "__sceneSwitch" );
	sceneSwitch->selectorPlug()->setValue( "${usdLayerWriter:fileName}" );
	sceneSwitch->deleteContextVariablesPlug()->setValue( "usdLayerWriter:*" );
	sceneSwitch->setup( basePlug() );
	sceneSwitch->inPlugs()->getChild<NameValuePlug>( 0 )->valuePlug()->setInput( basePlug() );
	sceneSwitch->inPlugs()->getChild<NameValuePlug>( 1 )->valuePlug()->setInput( layerPlug() );
	sceneSwitch->inPlugs()->getChild<NameValuePlug>( 1 )->namePlug()->setValue( "*layer.usdc" );

	addChild( sceneSwitch );

	// The biggest bottleneck in USDLayerWriter is writing scenes via the
	// SceneWriter, where we're hampered by the fact that we can only write from
	// a single thread. To improve performance, we pre-process the scenes before
	// writing, to delete identical objects and attributes and prune entire
	// identical subtrees. This is done with the following internal node network.

	ConstValuePlugPtr queryPrototype = new StringVectorDataPlug( "queryPrototype" );
	ContextQueryPtr contextQuery = new ContextQuery( "__contextQuery" );
	const NameValuePlug *pruneQuery = contextQuery->addQuery( queryPrototype.get(), "usdLayerWriter:pruneFilter" );
	const NameValuePlug *deleteObjectQuery = contextQuery->addQuery( queryPrototype.get(), "usdLayerWriter:deleteObjectFilter" );
	const NameValuePlug *deleteAttributesQuery = contextQuery->addQuery( queryPrototype.get(), "usdLayerWriter:deleteAttributesFilter" );
	addChild( contextQuery );

	PathFilterPtr pruneFilter = new PathFilter( "__pruneFilter" );
	pruneFilter->pathsPlug()->setInput( contextQuery->valuePlugFromQueryPlug( pruneQuery ) );
	addChild( pruneFilter );

	PrunePtr prune = new Prune( "__prune" );
	prune->inPlug()->setInput( static_cast<NameValuePlug *>( sceneSwitch->outPlug() )->valuePlug() );
	// Sneaky pass-through so that sets don't get pruned, since we still need to
	// write them in full.
	prune->outPlug()->setPlug()->setInput( prune->inPlug()->setPlug() );
	prune->filterPlug()->setInput( pruneFilter->outPlug() );
	addChild( prune );

	PathFilterPtr deleteObjectFilter = new PathFilter( "__deleteObjectFilter" );
	deleteObjectFilter->pathsPlug()->setInput( contextQuery->valuePlugFromQueryPlug( deleteObjectQuery ) );
	addChild( deleteObjectFilter );

	DeleteObjectPtr deleteObject = new GafferScene::DeleteObject( "__deleteObject" );
	deleteObject->inPlug()->setInput( prune->outPlug() );
	deleteObject->filterPlug()->setInput( deleteObjectFilter->outPlug() );
	addChild( deleteObject );

	PathFilterPtr deleteAttributesFilter = new PathFilter( "__deleteAttributesFilter" );
	deleteAttributesFilter->pathsPlug()->setInput( contextQuery->valuePlugFromQueryPlug( deleteAttributesQuery ) );
	addChild( deleteAttributesFilter );

	DeleteAttributesPtr deleteAttributes = new DeleteAttributes( "__deleteAttributes" );
	deleteAttributes->inPlug()->setInput( deleteObject->outPlug() );
	deleteAttributes->filterPlug()->setInput( deleteAttributesFilter->outPlug() );
	// Keep `usd:schemaType`, because the type of a prim affects how its
	// descendants are written : Cortex only writes the networks of a location
	// as a Material if its parent is a Scope. A type identical to the base is
	// removed by `createDiff()` anyway, since it is stored as metadata.
	deleteAttributes->namesPlug()->setValue( "usd:schemaType" );
	deleteAttributes->invertNamesPlug()->setValue( true );
	addChild( deleteAttributes );

	sceneWriter->inPlug()->setInput( deleteAttributes->outPlug() );
	sceneWriter->fileNamePlug()->setValue( "${usdLayerWriter:fileName}" );

	outPlug()->setInput( layerPlug() );
}

USDLayerWriter::~USDLayerWriter()
{
}

GafferScene::ScenePlug *USDLayerWriter::basePlug()
{
	return getChild<ScenePlug>( g_firstPlugIndex );
}

const GafferScene::ScenePlug *USDLayerWriter::basePlug() const
{
	return getChild<ScenePlug>( g_firstPlugIndex );
}

GafferScene::ScenePlug *USDLayerWriter::layerPlug()
{
	return getChild<ScenePlug>( g_firstPlugIndex + 1 );
}

const GafferScene::ScenePlug *USDLayerWriter::layerPlug() const
{
	return getChild<ScenePlug>( g_firstPlugIndex + 1 );
}

StringPlug *USDLayerWriter::fileNamePlug()
{
	return getChild<StringPlug>( g_firstPlugIndex + 2 );
}

const StringPlug *USDLayerWriter::fileNamePlug() const
{
	return getChild<StringPlug>( g_firstPlugIndex + 2 );
}

GafferScene::ScenePlug *USDLayerWriter::outPlug()
{
	return getChild<ScenePlug>( g_firstPlugIndex + 3 );
}

const GafferScene::ScenePlug *USDLayerWriter::outPlug() const
{
	return getChild<ScenePlug>( g_firstPlugIndex + 3 );
}

const GafferScene::SceneWriter *USDLayerWriter::sceneWriter() const
{
	return getChild<SceneWriter>( g_firstPlugIndex + 4 );
}

IECore::MurmurHash USDLayerWriter::hash( const Gaffer::Context *context ) const
{
	const std::string fileName = fileNamePlug()->getValue();
	if( !basePlug()->getInput() || !layerPlug()->getInput() || fileName.empty() )
	{
		return IECore::MurmurHash();
	}

	IECore::MurmurHash h = TaskNode::hash( context );
	h.append( fileName );
	h.append( context->hash() );

	return h;
}

bool USDLayerWriter::requiresSequenceExecution() const
{
	return true;
}

void USDLayerWriter::execute() const
{
	std::vector<float> frame( 1, Context::current()->getFrame() );
	executeSequence( frame );
}

void USDLayerWriter::executeSequence( const std::vector<float> &frames ) const
{
	if( !basePlug()->getInput() )
	{
		throw IECore::Exception( "No `base` input" );
	}

	if( !layerPlug()->getInput() )
	{
		throw IECore::Exception( "No `layer` input" );
	}

	const std::string outputFileName = fileNamePlug()->getValue();
	if( outputFileName.empty() )
	{
		return;
	}

	{
		Context::EditableScope frameScope( Context::current() );
		frameScope.setFrame( frames.empty() ? Context::current()->getFrame() : frames.front() );
		warnAboutMissingMaterials( layerPlug(), fullName() );
	}

	// Figure out the filters for our Prune, DeleteObject and DeleteAttribute
	// nodes.
	const Filters filters = buildFilters( basePlug(), layerPlug(), frames );

	// Pass the filter settings via context variables since we can't call
	// `Plug::setValue()` from `executeSequence()` because it would violate
	// thread-safety.

	Context::EditableScope context( Context::current() );

	vector<string> pruneFilter; filters.prune.paths( pruneFilter );
	context.set( "usdLayerWriter:pruneFilter", &pruneFilter );
	vector<string> deleteObjectFilter; filters.deleteObject.paths( deleteObjectFilter );
	context.set( "usdLayerWriter:deleteObjectFilter", &deleteObjectFilter );
	vector<string> deleteAttributesFilter; filters.deleteAttributes.paths( deleteAttributesFilter );
	context.set( "usdLayerWriter:deleteAttributesFilter", &deleteAttributesFilter );

	// Write the complete base and layer inputs into temporary USD files. We use
	// a ScopedDirectory so that the files are cleaned up no matter how we exit
	// this function.

	const std::filesystem::path tempDirectory = std::filesystem::temp_directory_path() / boost::filesystem::unique_path().string();
	ScopedDirectory scopedTempDirectory( tempDirectory );

	const string baseFileName = ( tempDirectory / "base.usdc" ).generic_string();
	const string layerFileName = ( tempDirectory / "layer.usdc" ).generic_string();
	for( const auto &fileName : { baseFileName, layerFileName } )
	{
		context.set( "usdLayerWriter:fileName", &fileName );
		sceneWriter()->taskPlug()->executeSequence( frames );
	}

	// Load the temporary USD files, and process `layer` in place so that it
	// contains only the differences from `baseLayer`. Then write the result
	// out.

	SdfLayerRefPtr baseLayer = SdfLayer::OpenAsAnonymous( baseFileName );
	SdfLayerRefPtr layer = SdfLayer::OpenAsAnonymous( layerFileName );

	SdfChangeBlock changeBlock;
	createDiff( layer->GetPseudoRoot(), *layer, baseLayer->GetPseudoRoot(), *baseLayer );

	createDirectories( outputFileName );
	if( !layer->Export( outputFileName ) )
	{
		throw IECore::Exception( fmt::format( "Failed to export layer to \"{}\"", outputFileName ) );
	}
}
