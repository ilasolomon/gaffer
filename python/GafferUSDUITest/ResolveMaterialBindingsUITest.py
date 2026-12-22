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
import GafferUI
import GafferUITest
import GafferScene
import GafferUSD
import GafferUSDUI

from GafferUSDUI import ResolveMaterialBindingsUI

class ResolveMaterialBindingsUITest( GafferUITest.TestCase ) :

	def __script( self, bindings ) :

		# `/plane` bound to `bindings`, with `/asset/mtl/rock`, `/asset/mtl/sand`,
		# `/a/twin` and `/b/twin` in the scene.

		script = Gaffer.ScriptNode()
		script["plane"] = GafferScene.Plane()

		script["parent"] = GafferScene.Parent()
		script["parent"]["in"].setInput( script["plane"]["out"] )
		script["parent"]["parent"].setValue( "/" )

		def group( name, children ) :
			script[name] = GafferScene.Group()
			script[name]["name"].setValue( name.rstrip( "0123456789" ) )
			for i, c in enumerate( children ) :
				script[name]["in"][i].setInput( c["out"] )
			return script[name]

		def sphere( name ) :
			script[name] = GafferScene.Sphere()
			script[name]["name"].setValue( name.rstrip( "0123456789" ) )
			return script[name]

		script["parent"]["children"][0].setInput( group( "asset", [ group( "mtl", [ sphere( "rock" ), sphere( "sand" ) ] ) ] )["out"] )
		script["parent"]["children"][1].setInput( group( "a", [ sphere( "twin1" ) ] )["out"] )
		script["parent"]["children"][2].setInput( group( "b", [ sphere( "twin2" ) ] )["out"] )

		script["filter"] = GafferScene.PathFilter()
		script["filter"]["paths"].setValue( IECore.StringVectorData( [ "/plane" ] ) )
		script["attributes"] = GafferScene.CustomAttributes()
		script["attributes"]["in"].setInput( script["parent"]["out"] )
		script["attributes"]["filter"].setInput( script["filter"]["out"] )
		for name, value in bindings.items() :
			script["attributes"]["attributes"].addChild( Gaffer.NameValuePlug( name, value ) )

		script["remap"] = GafferUSD.ResolveMaterialBindings()
		script["remap"]["in"].setInput( script["attributes"]["out"] )

		return script

	def testSuggestRemaps( self ) :

		script = self.__script( {
			"usd:material:binding" : "/mtl/rock",
			"usd:material:binding:full" : "/mtl/sand",
			"usd:material:binding:preview" : "/old/twin",
			"user:a" : "/nothing",
		} )
		# Unrelated, missing everywhere.
		script["attributes"]["attributes"].addChild( Gaffer.NameValuePlug( "usd:material:binding:other", "/gone/away" ) )

		remaps, unresolved = ResolveMaterialBindingsUI.suggestRemaps( script["remap"]["out"] )
		self.assertEqual( remaps, [ ( "/mtl", "/asset/mtl" ) ] )
		# `twin` is in two places.
		self.assertEqual( unresolved, [ "/gone/away", "/old/twin" ] )

		for fromPath, toPath in remaps :
			ResolveMaterialBindingsUI.addRemap( script["remap"], fromPath, toPath )
		self.assertEqual(
			set( GafferUSD.ResolveMaterialBindings.missingMaterials( script["remap"]["out"] ).keys() ),
			{ "/gone/away", "/old/twin" }
		)

	def testSuggestRemapsSplit( self ) :

		script = self.__script( {
			"usd:material:binding" : "/old/rock",
			"usd:material:binding:full" : "/old/twin",
			"usd:material:binding:preview" : "/x/a/twin",
		} )

		# `/old/twin` is in two places, so `/old` isn't remapped as a whole :
		# that would send `/old/twin` to `/asset/mtl/twin`. `/x/a/twin` ends
		# most like `/a/twin`.
		remaps, unresolved = ResolveMaterialBindingsUI.suggestRemaps( script["remap"]["out"] )
		self.assertEqual( remaps, [ ( "/old/rock", "/asset/mtl/rock" ), ( "/x/a", "/a" ) ] )
		self.assertEqual( unresolved, [ "/old/twin" ] )

		# Materials moved together.
		script["attributes"]["attributes"][1]["value"].setValue( "/old/sand" )
		remaps, unresolved = ResolveMaterialBindingsUI.suggestRemaps( script["remap"]["out"] )
		self.assertEqual( remaps, [ ( "/x/a", "/a" ), ( "/old", "/asset/mtl" ) ] )
		self.assertEqual( unresolved, [] )

		# `/a` still exists, with `/a/twin` bound and fine, so it isn't
		# remapped as a whole.
		script["attributes"]["attributes"][0]["value"].setValue( "/a/rock" )
		script["attributes"]["attributes"][1]["value"].setValue( "/a/sand" )
		script["attributes"]["attributes"][2]["value"].setValue( "/a/twin" )
		remaps, unresolved = ResolveMaterialBindingsUI.suggestRemaps( script["remap"]["out"] )
		self.assertEqual( remaps, [ ( "/a/rock", "/asset/mtl/rock" ), ( "/a/sand", "/asset/mtl/sand" ) ] )
		self.assertEqual( unresolved, [] )

	def testSuggestRemapsRoot( self ) :

		script = self.__script( { "usd:material:binding" : "/mtl/rock" } )
		script["parent"]["parent"].setValue( "/plane" )
		# `/plane/asset/mtl/rock` : the materials are one level deeper.
		remaps, unresolved = ResolveMaterialBindingsUI.suggestRemaps( script["remap"]["out"] )
		self.assertEqual( remaps, [ ( "/mtl", "/plane/asset/mtl" ) ] )
		self.assertEqual( unresolved, [] )

	def testMetadata( self ) :

		node = GafferUSD.ResolveMaterialBindings()
		plug = ResolveMaterialBindingsUI.addRemap( node, "/a", "/b" )
		self.assertEqual( plug["name"].getValue(), "/a" )
		self.assertEqual( plug["value"].getValue(), "/b" )
		self.assertTrue( plug["enabled"].getValue() )

		self.assertTrue( Gaffer.Metadata.value( node, "description" ) )
		self.assertIn( "ResolveMaterialBindings.html", Gaffer.Metadata.value( node, "documentation:url" ) )
		self.assertEqual( Gaffer.Metadata.value( node, "nodeGadget:color" ), GafferUSDUI.MaterialXUI.color )
		for p in ( node["filter"], node["remaps"], plug, plug["name"], plug["value"], plug["enabled"] ) :
			self.assertTrue( Gaffer.Metadata.value( p, "description" ), p.relativeName( node ) )

	def testWidgets( self ) :

		script = self.__script( { "usd:material:binding" : "/mtl/rock" } )
		node = script["remap"]

		with GafferUI.Window() as window :
			missingWidget = ResolveMaterialBindingsUI._MissingMaterialsWidget( node )
		window.setVisible( True )
		self.waitForIdle( 1000 )

		self.assertEqual( missingWidget._missing(), IECore.CompoundData( { "/mtl/rock" : IECore.StringVectorData( [ "/plane" ] ) } ) )

		# Adding remaps updates it.
		with Gaffer.UndoScope( script ) :
			plug = ResolveMaterialBindingsUI.addRemap( node, "/mtl", "/asset/mtl" )
		self.waitForIdle( 1000 )
		self.assertEqual( missingWidget._missing(), IECore.CompoundData() )

		# The row deletes itself, undoably.
		with GafferUI.Window() as window2 :
			rowWidget = ResolveMaterialBindingsUI._RemapPlugValueWidget( plug )
		window2.setVisible( True )
		rowWidget._RemapPlugValueWidget__deleteButton.clickedSignal()( rowWidget._RemapPlugValueWidget__deleteButton )
		self.assertEqual( node["remaps"].keys(), [] )
		self.waitForIdle( 1000 )
		self.assertEqual( list( missingWidget._missing().keys() ), [ "/mtl/rock" ] )

		script.undo()
		self.assertEqual( node["remaps"].keys(), [ "remap1" ] )

	def testNodeEditor( self ) :

		# No upstream scene : tearing one down under a NodeEditor gives
		# errors from GafferUI's PlugLayout, with any node.
		script = Gaffer.ScriptNode()
		script["remap"] = GafferUSD.ResolveMaterialBindings()
		ResolveMaterialBindingsUI.addRemap( script["remap"], "/mtl", "/asset/mtl" )

		with GafferUI.Window() as window :
			editor = GafferUI.NodeEditor( script )
		script.selection().add( script["remap"] )
		window.setVisible( True )
		self.waitForIdle( 1000 )

		nodeUI = editor.nodeUI()
		self.assertIsInstance(
			nodeUI.plugValueWidget( script["remap"]["remaps"]["remap1"] ),
			ResolveMaterialBindingsUI._RemapPlugValueWidget
		)

if __name__ == "__main__":
	unittest.main()
