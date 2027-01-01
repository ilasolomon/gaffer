##########################################################################
#
#  Copyright (c) 2026, Gaffer[X] contributors. All rights reserved.
#
#  Redistribution and use in source and binary forms, with or without
#  modification, are permitted provided that the following conditions are
#  met:
#
#      * Redistributions of source code must retain the above
#        copyright notice, this list of conditions and the following
#        disclaimer.
#
#      * Redistributions in binary form must reproduce the above
#        copyright notice, this list of conditions and the following
#        disclaimer in the documentation and/or other materials provided with
#        the distribution.
#
#      * Neither the name of John Haddon nor the names of
#        any other contributors to this software may be used to endorse or
#        promote products derived from this software without specific prior
#        written permission.
#
#  THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS
#  IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
#  THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
#  PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR
#  CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
#  EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
#  PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
#  PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
#  LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
#  NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
#  SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
#
##########################################################################

import functools
import weakref

import imath

import IECore

import Gaffer
import GafferUI
import GafferScene
import GafferSceneUI
import GafferUSD

Gaffer.Metadata.registerNode(

	GafferUSD.EditMaterials,

	"description",
	"""
	Edits several materials, with an Edit Material node per material
	inside, chained in order. Enter the node to see them, and enter one
	of them to edit its shader nodes. Each can be loaded from upstream,
	disabled or deleted on its own.

	To start, select material locations in the Hierarchy View and use
	"Edit Materials" from its right-click menu, which inserts the node
	after the one selected in the Graph Editor (or, with none selected,
	after the viewed node), or press "Add Selected Materials".
	""",

	"icon", "boxNode.png",

	"noduleLayout:customGadget:addButtonTop:visible", False,
	"noduleLayout:customGadget:addButtonBottom:visible", False,
	"noduleLayout:customGadget:addButtonLeft:visible", False,
	"noduleLayout:customGadget:addButtonRight:visible", False,
	# And the Node Editor's, as on the other MaterialX Boxes.
	"layout:customWidget:addButton:widgetType", "",

	"layout:customWidget:upstreamChanged:widgetType", "GafferUSDUI.EditMaterialUI._UpstreamChangedWidget",
	"layout:customWidget:upstreamChanged:index", 2,

	plugs = {

		"*" : {

			"deletable" : False,
			"renameable" : False,

		},

		"in" : {

			"description" :
			"""
			The input scene.
			""",

		},

		"out" : {

			"description" :
			"""
			The input scene, with the edited materials.
			""",

		},

		"addSelectedMaterials" : {

			"description" :
			"""
			Adds an Edit Material for each material location selected in the
			Hierarchy View or Viewer, and loads it. Materials already edited
			here are skipped, and so are locations that aren't materials.
			""",

			"label" : "Add Selected Materials",
			"plugValueWidget:type" : "GafferUI.ButtonPlugValueWidget",
			"buttonPlugValueWidget:clicked" : "__import__( 'GafferUSDUI' ).EditMaterialsUI._addSelectedMaterials( plug.node() )",
			"layout:label" : "",
			"nodule:type" : "",

		},

		"reloadAll" : {

			"description" :
			"""
			Loads every material from upstream again, discarding all the edits
			made inside. This can be undone.
			""",

			"label" : "Reload All",
			"plugValueWidget:type" : "GafferUI.ButtonPlugValueWidget",
			"buttonPlugValueWidget:clicked" : "__import__( 'GafferUSDUI' ).EditMaterialsUI._reloadAll( plug.node(), button )",
			"layout:label" : "",
			"nodule:type" : "",

		},

	}

)

def __isMaterial( scene, path ) :

	schemaType = scene.attributes( path ).get( "usd:schemaType" )
	return isinstance( schemaType, IECore.StringData ) and schemaType.value == "Material"

## The selected locations of `scene` that are materials, in a stable order.
def _selectedMaterials( scene, scriptNode ) :

	selection = GafferSceneUI.ScriptNodeAlgo.getSelectedPaths( scriptNode )
	result = []
	for path in selection.paths() :
		if scene.exists( path ) and __isMaterial( scene, path ) :
			result.append( path )

	return sorted( result )

def _addSelectedMaterials( node ) :

	locations = _selectedMaterials( node["in"], node.scriptNode() )
	if not locations :
		raise RuntimeError( "No material locations are selected. Select them in the Hierarchy View or Viewer." )

	node.addMaterials( locations )

def _reloadAll( node, button ) :

	if not node.editMaterials() :
		return

	dialogue = GafferUI.ConfirmationDialogue(
		"Reload All Materials",
		"Load every material from upstream again, discarding the edits inside ?",
		confirmLabel = "Reload"
	)
	if dialogue.waitForConfirmation( parentWindow = button.ancestor( GafferUI.Window ) ) :
		node.reloadAll()

## The scene to edit materials after : the output of the node selected in
# the Graph Editor (the last selected, if several have a scene output), or,
# with none selected, `scene`, the scene being viewed (usually the focus,
# often at the end of the graph).
def _insertionScene( scene, scriptNode ) :

	for node in reversed( list( scriptNode.selection() ) ) :
		out = node.getChild( "out" )
		if isinstance( out, GafferScene.ScenePlug ) and out.direction() == Gaffer.Plug.Direction.Out and node.parent() is not None :
			return out

	return scene

## True if `scene` is the output of an EditMaterials node, to which
# materials are added rather than to a new node.
def __isEditMaterialsOutput( scene ) :

	node = scene.node()
	return isinstance( node, GafferUSD.EditMaterials ) and scene.isSame( node["out"] )

## Adds the materials selected in `scene` to an EditMaterials node : the
# one selected in the Graph Editor or, with no node selected, the one being
# viewed. If that isn't an EditMaterials node, a new one is inserted after it
# and selected; it also becomes the focus when inserted after the focus.
# Returns the EditMaterials node.
def _editSelectedMaterials( scene, scriptNode ) :

	insertion = _insertionScene( scene, scriptNode )
	anchor = insertion.node()

	locations = _selectedMaterials( insertion, scriptNode )
	if not locations :
		if _selectedMaterials( scene, scriptNode ) :
			raise RuntimeError(
				'The selected materials aren\'t in the output of "{}", the node selected in the Graph Editor. '
				'Select a node they come out of, or deselect all nodes to edit them after the viewed node.'.format( anchor.relativeName( scriptNode ) )
			)
		raise RuntimeError( "No material locations are selected. Select them in the Hierarchy View or Viewer." )

	with Gaffer.UndoScope( scriptNode ) :

		if __isEditMaterialsOutput( insertion ) :
			anchor.addMaterials( locations )
			return anchor

		parent = anchor.parent()
		node = GafferUSD.EditMaterials()
		parent.addChild( node )

		# Insert after the anchor node, taking over its connections to the
		# nodes beside it. Editors' own connections are left alone : their
		# settings nodes have no parent.
		for output in list( insertion.outputs() ) :
			outputNode = output.node()
			if outputNode is None or outputNode.isSame( node ) :
				continue
			if outputNode.parent() is not None and outputNode.parent().isSame( parent ) :
				output.setInput( node["out"] )
		node["in"].setInput( insertion )

		if "__uiPosition" in anchor :
			node["__uiPosition"] = Gaffer.V2fPlug( defaultValue = imath.V2f( 0 ), flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
			node["__uiPosition"].setValue( anchor["__uiPosition"].getValue() + imath.V2f( 0, -8 ) )

		node.addMaterials( locations )

		scriptNode.selection().clear()
		scriptNode.selection().add( node )
		if scriptNode.getFocus() is not None and scriptNode.getFocus().isSame( anchor ) :
			scriptNode.setFocus( node )

	return node

def __editMaterials( editorWeakRef, *unused ) :

	editor = editorWeakRef()
	if editor is None :
		return

	with GafferUI.ErrorDialogue.ErrorHandler( title = "Edit Materials", parentWindow = editor.ancestor( GafferUI.Window ) ) :
		_editSelectedMaterials( editor.scene(), editor.scriptNode() )

def __columnContextMenu( column, pathListing, menuDefinition ) :

	if pathListing.getColumns().index( column ) != 0 :
		return

	editor = pathListing.ancestor( GafferSceneUI.HierarchyView )
	if editor is None or editor.scene() is None :
		return

	insertion = _insertionScene( editor.scene(), editor.scriptNode() )
	with editor.context() :
		materials = _selectedMaterials( editor.scene(), editor.scriptNode() )

	adding = __isEditMaterialsOutput( insertion )

	menuDefinition.append( "/EditMaterialsDivider", { "divider" : True } )
	label = "Add to Edit Materials" if adding else "Edit Materials"
	if len( materials ) > 1 :
		label += " ({})".format( len( materials ) )
	menuDefinition.append(
		"/" + label,
		{
			# A weak reference, as the menu belongs to the editor.
			"command" : functools.partial( __editMaterials, weakref.ref( editor ) ),
			"active" : bool( materials ) and not Gaffer.MetadataAlgo.readOnly( insertion.node().parent() ),
		}
	)

def __hierarchyViewCreated( editor ) :

	if isinstance( editor, GafferSceneUI.HierarchyView ) :
		editor.sceneListing().columnContextMenuSignal().connect( __columnContextMenu )

GafferUI.Editor.instanceCreatedSignal().connect( __hierarchyViewCreated )
