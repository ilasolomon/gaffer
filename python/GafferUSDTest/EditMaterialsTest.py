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

import imath

import IECore

import Gaffer
import GafferScene
import GafferSceneTest
import GafferUSD

class EditMaterialsTest( GafferSceneTest.SceneTestCase ) :

	def __scene( self ) :

		# `a` is bound to `red`, `b` to `blue` and `c` to `green`.

		fileName = self.temporaryDirectory() / "materials.usda"
		material = """
	def Material "{name}"
	{{
		token outputs:mtlx:surface.connect = </mtl/{name}/unlit.outputs:out>
		def Shader "unlit"
		{{
			uniform token info:id = "ND_surface_unlit"
			color3f inputs:emission_color = {color}
			token outputs:out
		}}
	}}
"""
		mesh = """
	def Mesh "{name}" ( prepend apiSchemas = ["MaterialBindingAPI"] )
	{{
		int[] faceVertexCounts = [4]
		int[] faceVertexIndices = [0, 1, 2, 3]
		point3f[] points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
		rel material:binding = </mtl/{material}>
	}}
"""
		with open( fileName, "w" ) as f :
			f.write(
				"#usda 1.0\ndef Xform \"geo\"\n{\n" +
				"".join( mesh.format( name = n, material = m ) for n, m in ( ( "a", "red" ), ( "b", "blue" ), ( "c", "green" ) ) ) +
				"}\ndef Scope \"mtl\"\n{\n" +
				"".join( material.format( name = n, color = c ) for n, c in ( ( "red", "(1, 0, 0)" ), ( "blue", "(0, 0, 1)" ), ( "green", "(0, 1, 0)" ) ) ) +
				"}\n"
			)

		script = Gaffer.ScriptNode()
		script["reader"] = GafferScene.SceneReader()
		script["reader"]["fileName"].setValue( fileName )
		script["edit"] = GafferUSD.EditMaterials()
		script["edit"]["in"].setInput( script["reader"]["out"] )
		return script

	def __color( self, scene, path ) :

		return scene.attributes( path )["mtlx:surface"].getShader( "unlit" ).parameters["emission_color"].value

	def testPassThroughWhenEmpty( self ) :

		script = self.__scene()
		self.assertEqual( script["edit"].editMaterials(), [] )
		self.assertScenesEqual( script["edit"]["out"], script["reader"]["out"] )
		self.assertSceneHashesEqual( script["edit"]["out"], script["reader"]["out"] )

	def testAddMaterials( self ) :

		script = self.__scene()
		edit = script["edit"]

		# Duplicates and locations that aren't materials are skipped, with a
		# warning for the latter.
		with IECore.CapturingMessageHandler() as mh :
			nodes = edit.addMaterials( [ "/mtl/red", "/geo/a", "/mtl/blue", "/mtl/red" ] )

		self.assertEqual( [ n.getName() for n in nodes ], [ "red", "blue" ] )
		self.assertEqual( edit.editMaterials(), nodes )
		self.assertEqual( edit.locations(), [ "/mtl/red", "/mtl/blue" ] )
		self.assertEqual( len( mh.messages ), 1 )
		self.assertIn( "is not a material location", mh.messages[0].message )
		self.assertEqual( [ n.getName() for n in edit.children( Gaffer.Node ) if isinstance( n, GafferUSD.EditMaterial ) ], [ "red", "blue" ] )

		# Each is loaded, and edits to each reach their bound locations.

		self.assertScenesEqual( edit["out"], script["reader"]["out"], checks = self.allSceneChecks - { "attributes" } )
		edit["red"]["unlit"]["parameters"]["emission_color"].setValue( imath.Color3f( 0.5, 0, 0 ) )
		edit["blue"]["unlit"]["parameters"]["emission_color"].setValue( imath.Color3f( 0, 0, 0.5 ) )
		self.assertEqual( self.__color( edit["out"], "/geo/a" ), imath.Color3f( 0.5, 0, 0 ) )
		self.assertEqual( self.__color( edit["out"], "/geo/b" ), imath.Color3f( 0, 0, 0.5 ) )
		self.assertEqual( edit["out"].attributes( "/geo/c" ), script["reader"]["out"].attributes( "/geo/c" ) )

		# More are added at the end of the chain, keeping the edits.

		edit.addMaterials( [ "/mtl/blue", "/mtl/green" ] )
		self.assertEqual( edit.locations(), [ "/mtl/red", "/mtl/blue", "/mtl/green" ] )
		self.assertEqual( self.__color( edit["out"], "/geo/a" ), imath.Color3f( 0.5, 0, 0 ) )
		edit["green"]["unlit"]["parameters"]["emission_color"].setValue( imath.Color3f( 0, 0.5, 0 ) )
		self.assertEqual( self.__color( edit["out"], "/geo/c" ), imath.Color3f( 0, 0.5, 0 ) )

	def testDisable( self ) :

		script = self.__scene()
		edit = script["edit"]
		edit.addMaterials( [ "/mtl/red", "/mtl/blue" ] )
		edit["red"]["unlit"]["parameters"]["emission_color"].setValue( imath.Color3f( 0.5, 0, 0 ) )

		self.assertTrue( edit.enabledPlug().isSame( edit["enabled"] ) )
		self.assertTrue( edit.correspondingInput( edit["out"] ).isSame( edit["in"] ) )
		edit["enabled"].setValue( False )
		self.assertScenesEqual( edit["out"], script["reader"]["out"] )

		# One material disabled on its own.
		edit["enabled"].setValue( True )
		edit["red"]["enabled"].setValue( False )
		self.assertEqual( self.__color( edit["out"], "/geo/a" ), imath.Color3f( 1, 0, 0 ) )

	def testDeleteOneMaterial( self ) :

		script = self.__scene()
		edit = script["edit"]
		edit.addMaterials( [ "/mtl/red", "/mtl/blue", "/mtl/green" ] )
		edit["blue"]["unlit"]["parameters"]["emission_color"].setValue( imath.Color3f( 0, 0, 0.5 ) )
		edit["green"]["unlit"]["parameters"]["emission_color"].setValue( imath.Color3f( 0, 0.5, 0 ) )

		# Deleting as the GraphEditor does reconnects the chain around the node.
		for name in ( "blue", "green" ) :
			script.deleteNodes( edit, Gaffer.StandardSet( [ edit[name] ] ), reconnect = True )
			self.assertNotIn( name, edit )

		self.assertEqual( edit.locations(), [ "/mtl/red" ] )
		self.assertEqual( edit["out"].attributes( "/geo/b" ), script["reader"]["out"].attributes( "/geo/b" ) )
		self.assertEqual( edit["out"].attributes( "/geo/c" ), script["reader"]["out"].attributes( "/geo/c" ) )

		edit.addMaterials( [ "/mtl/green" ] )
		self.assertEqual( edit.locations(), [ "/mtl/red", "/mtl/green" ] )

	def testReloadAll( self ) :

		script = self.__scene()
		edit = script["edit"]
		edit.addMaterials( [ "/mtl/red", "/mtl/blue" ] )
		edit["red"]["unlit"]["parameters"]["emission_color"].setValue( imath.Color3f( 0.5, 0, 0 ) )
		edit["blue"]["extra"] = GafferUSD.USDShader()

		with Gaffer.UndoScope( script ) :
			edit.reloadAll()

		self.assertEqual( self.__color( edit["out"], "/geo/a" ), imath.Color3f( 1, 0, 0 ) )
		self.assertNotIn( "extra", edit["blue"] )

		script.undo()
		self.assertEqual( self.__color( edit["out"], "/geo/a" ), imath.Color3f( 0.5, 0, 0 ) )

	def testAddIsUndoable( self ) :

		script = self.__scene()
		with Gaffer.UndoScope( script ) :
			script["edit"].addMaterials( [ "/mtl/red", "/mtl/blue" ] )

		script.undo()
		self.assertEqual( len( script["edit"].children( Gaffer.Node ) ), 0 )
		self.assertScenesEqual( script["edit"]["out"], script["reader"]["out"] )

	def testUpstreamChanged( self ) :

		script = self.__scene()
		script["tweaks"] = GafferScene.ShaderTweaks()
		script["tweaks"]["in"].setInput( script["reader"]["out"] )
		script["filter"] = GafferScene.PathFilter()
		script["filter"]["paths"].setValue( IECore.StringVectorData( [ "/mtl/blue" ] ) )
		script["tweaks"]["filter"].setInput( script["filter"]["out"] )
		script["tweaks"]["shader"].setValue( "mtlx:surface" )
		script["tweaks"]["tweaks"].addChild( Gaffer.TweakPlug( "unlit.emission_color", imath.Color3f( 1 ) ) )
		script["tweaks"]["enabled"].setValue( False )
		script["edit"]["in"].setInput( script["tweaks"]["out"] )

		edit = script["edit"]
		self.assertEqual( edit.upstreamChanged(), [] )
		edit.addMaterials( [ "/mtl/red", "/mtl/blue" ] )
		self.assertEqual( edit.upstreamChanged(), [] )

		script["tweaks"]["enabled"].setValue( True )
		self.assertEqual( edit.upstreamChanged(), [ edit["blue"] ] )

		edit.reloadAll()
		self.assertEqual( edit.upstreamChanged(), [] )

	def testSerialisation( self ) :

		script = self.__scene()
		script["edit"].addMaterials( [ "/mtl/red", "/mtl/blue" ] )
		script["edit"]["red"]["unlit"]["parameters"]["emission_color"].setValue( imath.Color3f( 0.5, 0, 0 ) )

		script2 = Gaffer.ScriptNode()
		script2.execute( script.serialise() )

		edit2 = script2["edit"]
		self.assertIsInstance( edit2, GafferUSD.EditMaterials )
		self.assertEqual( [ n.getName() for n in edit2.children( Gaffer.Node ) ], [ n.getName() for n in script["edit"].children( Gaffer.Node ) ] )
		self.assertEqual( edit2.locations(), [ "/mtl/red", "/mtl/blue" ] )
		self.assertScenesEqual( edit2["out"], script["edit"]["out"] )

		edit2.addMaterials( [ "/mtl/green" ] )
		self.assertEqual( edit2.locations(), [ "/mtl/red", "/mtl/blue", "/mtl/green" ] )
		self.assertEqual( self.__color( edit2["out"], "/geo/a" ), imath.Color3f( 0.5, 0, 0 ) )

if __name__ == "__main__":
	unittest.main()
