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

import unittest

import IECore

import Gaffer
import GafferScene
import GafferSceneUI
import GafferUITest
import GafferUSD
import GafferUSDUI

class EditMaterialsUITest( GafferUITest.TestCase ) :

	def __script( self ) :

		fileName = self.temporaryDirectory() / "materials.usda"
		with open( fileName, "w" ) as f :
			f.write( """#usda 1.0
def Mesh "a" ( prepend apiSchemas = ["MaterialBindingAPI"] )
{
	int[] faceVertexCounts = [4]
	int[] faceVertexIndices = [0, 1, 2, 3]
	point3f[] points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
	rel material:binding = </mtl/red>
}
def Scope "mtl"
{
	def Material "red"
	{
		token outputs:mtlx:surface.connect = </mtl/red/unlit.outputs:out>
		def Shader "unlit"
		{
			uniform token info:id = "ND_surface_unlit"
			token outputs:out
		}
	}
	def Material "blue"
	{
		token outputs:mtlx:surface.connect = </mtl/blue/unlit.outputs:out>
		def Shader "unlit"
		{
			uniform token info:id = "ND_surface_unlit"
			token outputs:out
		}
	}
}
""" )

		script = Gaffer.ScriptNode()
		script["reader"] = GafferScene.SceneReader()
		script["reader"]["fileName"].setValue( fileName )
		script["options"] = GafferScene.StandardOptions()
		script["options"]["in"].setInput( script["reader"]["out"] )
		return script

	def testEditSelectedMaterials( self ) :

		script = self.__script()
		script.setFocus( script["reader"] )

		# Only material locations are used.
		GafferSceneUI.ScriptNodeAlgo.setSelectedPaths( script, IECore.PathMatcher( [ "/mtl/red", "/a", "/mtl" ] ) )
		self.assertEqual( GafferUSDUI.EditMaterialsUI._selectedMaterials( script["reader"]["out"], script ), [ "/mtl/red" ] )

		# A new node is inserted after the viewed one, and takes the focus.
		node = GafferUSDUI.EditMaterialsUI._editSelectedMaterials( script["reader"]["out"], script )
		self.assertIsInstance( node, GafferUSD.EditMaterials )
		self.assertTrue( node["in"].getInput().isSame( script["reader"]["out"] ) )
		self.assertTrue( script["options"]["in"].getInput().isSame( node["out"] ) )
		self.assertEqual( node.locations(), [ "/mtl/red" ] )
		self.assertTrue( script.getFocus().isSame( node ) )
		self.assertEqual( list( script.selection() ), [ node ] )

		# Viewing that node, more materials are added to it.
		GafferSceneUI.ScriptNodeAlgo.setSelectedPaths( script, IECore.PathMatcher( [ "/mtl/blue", "/mtl/red" ] ) )
		self.assertTrue( GafferUSDUI.EditMaterialsUI._editSelectedMaterials( node["out"], script ).isSame( node ) )
		self.assertEqual( node.locations(), [ "/mtl/red", "/mtl/blue" ] )
		self.assertEqual( len( script.children( GafferUSD.EditMaterials ) ), 1 )

		# All in one undoable step each.
		script.undo()
		self.assertEqual( node.locations(), [ "/mtl/red" ] )
		script.undo()
		self.assertNotIn( node.getName(), script )
		self.assertTrue( script["options"]["in"].getInput().isSame( script["reader"]["out"] ) )

	def testAddSelectedMaterialsButton( self ) :

		script = self.__script()
		script["edit"] = GafferUSD.EditMaterials()
		script["edit"]["in"].setInput( script["reader"]["out"] )

		GafferSceneUI.ScriptNodeAlgo.setSelectedPaths( script, IECore.PathMatcher( [ "/a" ] ) )
		with self.assertRaisesRegex( RuntimeError, "No material locations are selected" ) :
			GafferUSDUI.EditMaterialsUI._addSelectedMaterials( script["edit"] )

		GafferSceneUI.ScriptNodeAlgo.setSelectedPaths( script, IECore.PathMatcher( [ "/mtl/blue" ] ) )
		GafferUSDUI.EditMaterialsUI._addSelectedMaterials( script["edit"] )
		self.assertEqual( script["edit"].locations(), [ "/mtl/blue" ] )

	def testHierarchyViewMenu( self ) :

		script = self.__script()
		script["edit"] = GafferUSD.EditMaterials()
		script["edit"]["in"].setInput( script["reader"]["out"] )

		def menuItems( viewedNode ) :
			editor = GafferSceneUI.HierarchyView( script )
			editor.settings()["in"].setInput( viewedNode["out"] )
			listing = editor.sceneListing()
			menuDefinition = IECore.MenuDefinition()
			listing.columnContextMenuSignal()( listing.getColumns()[0], listing, menuDefinition )
			return { path : item for path, item in menuDefinition.items() if "Edit Materials" in path }

		GafferSceneUI.ScriptNodeAlgo.setSelectedPaths( script, IECore.PathMatcher( [ "/a" ] ) )
		items = menuItems( script["reader"] )
		self.assertEqual( list( items.keys() ), [ "/Edit Materials" ] )
		self.assertFalse( items["/Edit Materials"].active )

		GafferSceneUI.ScriptNodeAlgo.setSelectedPaths( script, IECore.PathMatcher( [ "/mtl/red" ] ) )
		self.assertTrue( menuItems( script["reader"] )["/Edit Materials"].active )
		self.assertEqual( list( menuItems( script["edit"] ).keys() ), [ "/Add to Edit Materials" ] )

if __name__ == "__main__":
	unittest.main()
