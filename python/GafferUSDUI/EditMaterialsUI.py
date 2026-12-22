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
	"Edit Materials" from its right-click menu, or press "Add Selected
	Materials".
	""",

	"icon", "boxNode.png",

	"noduleLayout:customGadget:addButtonTop:visible", False,
	"noduleLayout:customGadget:addButtonBottom:visible", False,
	"noduleLayout:customGadget:addButtonLeft:visible", False,
	"noduleLayout:customGadget:addButtonRight:visible", False,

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

## Adds the selected materials to the EditMaterials node being viewed or, if
# it isn't one, to a new one inserted after it, which then becomes the
# focus. Returns the EditMaterials node.
def _editSelectedMaterials( scene, scriptNode ) :

	locations = _selectedMaterials( scene, scriptNode )
	viewed = scene.node()

	with Gaffer.UndoScope( scriptNode ) :

		if isinstance( viewed, GafferUSD.EditMaterials ) and scene.isSame( viewed["out"] ) :
			viewed.addMaterials( locations )
			return viewed

		parent = viewed.parent()
		node = GafferUSD.EditMaterials()
		parent.addChild( node )

		# Insert after the viewed node, taking over its connections to the
		# nodes beside it. Editors' own connections are left alone.
		for output in list( scene.outputs() ) :
			if output.node().parent().isSame( parent ) and not output.node().isSame( node ) :
				output.setInput( node["out"] )
		node["in"].setInput( scene )

		if "__uiPosition" in viewed :
			node["__uiPosition"] = Gaffer.V2fPlug( defaultValue = imath.V2f( 0 ), flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
			node["__uiPosition"].setValue( viewed["__uiPosition"].getValue() + imath.V2f( 0, -8 ) )

		node.addMaterials( locations )

		scriptNode.selection().clear()
		scriptNode.selection().add( node )
		if scriptNode.getFocus() is not None and scriptNode.getFocus().isSame( viewed ) :
			scriptNode.setFocus( node )

	return node

def __editMaterials( editor, *unused ) :

	with GafferUI.ErrorDialogue.ErrorHandler( title = "Edit Materials", parentWindow = editor.ancestor( GafferUI.Window ) ) :
		_editSelectedMaterials( editor.scene(), editor.scriptNode() )

def __columnContextMenu( column, pathListing, menuDefinition ) :

	if pathListing.getColumns().index( column ) != 0 :
		return

	editor = pathListing.ancestor( GafferSceneUI.HierarchyView )
	if editor is None or editor.scene() is None :
		return

	with editor.context() :
		materials = _selectedMaterials( editor.scene(), editor.scriptNode() )

	viewed = editor.scene().node()
	adding = isinstance( viewed, GafferUSD.EditMaterials ) and editor.scene().isSame( viewed["out"] )

	menuDefinition.append( "/EditMaterialsDivider", { "divider" : True } )
	menuDefinition.append(
		"/Add to Edit Materials" if adding else "/Edit Materials",
		{
			"command" : functools.partial( __editMaterials, editor ),
			"active" : bool( materials ) and not Gaffer.MetadataAlgo.readOnly( viewed.parent() ),
		}
	)

def __hierarchyViewCreated( editor ) :

	if isinstance( editor, GafferSceneUI.HierarchyView ) :
		editor.sceneListing().columnContextMenuSignal().connect( __columnContextMenu )

GafferUI.Editor.instanceCreatedSignal().connect( __hierarchyViewCreated )
