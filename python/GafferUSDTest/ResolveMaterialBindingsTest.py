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
import GafferTest
import GafferScene
import GafferSceneTest
import GafferUSD

class ResolveMaterialBindingsTest( GafferSceneTest.SceneTestCase ) :

	def __scene( self, bindings ) :

		# `bindings` maps attribute names to material paths, all applied to
		# `/plane`. `/mtl/rock` and `/asset/mtl/sand` exist.

		plane = GafferScene.Plane()

		material = GafferScene.Group()
		material["name"].setValue( "mtl" )
		rock = GafferScene.Sphere()
		rock["name"].setValue( "rock" )
		material["in"][0].setInput( rock["out"] )

		asset = GafferScene.Group()
		asset["name"].setValue( "asset" )
		sand = GafferScene.Group()
		sand["name"].setValue( "mtl" )
		sandSphere = GafferScene.Sphere()
		sandSphere["name"].setValue( "sand" )
		sand["in"][0].setInput( sandSphere["out"] )
		asset["in"][0].setInput( sand["out"] )

		parent = GafferScene.Parent()
		parent["in"].setInput( plane["out"] )
		parent["parent"].setValue( "/" )
		parent["children"][0].setInput( material["out"] )
		parent["children"][1].setInput( asset["out"] )

		planeFilter = GafferScene.PathFilter()
		planeFilter["paths"].setValue( IECore.StringVectorData( [ "/plane" ] ) )

		attributes = GafferScene.CustomAttributes()
		attributes["in"].setInput( parent["out"] )
		attributes["filter"].setInput( planeFilter["out"] )
		for name, value in bindings.items() :
			attributes["attributes"].addChild( Gaffer.NameValuePlug( name, value ) )

		self.__keep = [ plane, material, rock, asset, sand, sandSphere, parent, planeFilter, attributes ]
		return attributes["out"]

	def testRemap( self ) :

		remap = GafferUSD.ResolveMaterialBindings.remap

		self.assertEqual( remap( "/mtl/rock", [] ), "/mtl/rock" )
		self.assertEqual( remap( "/mtl/rock", [ ( "/mtl", "/asset/mtl" ) ] ), "/asset/mtl/rock" )
		self.assertEqual( remap( "/mtl", [ ( "/mtl", "/asset/mtl" ) ] ), "/asset/mtl" )
		# Whole names only.
		self.assertEqual( remap( "/mtl2/rock", [ ( "/mtl", "/asset/mtl" ) ] ), "/mtl2/rock" )
		# Trailing slashes are ignored.
		self.assertEqual( remap( "/mtl/rock", [ ( "/mtl/", "/asset/mtl/" ) ] ), "/asset/mtl/rock" )
		# The first match wins.
		self.assertEqual(
			remap( "/mtl/rock", [ ( "/mtl/rock", "/lib/stone" ), ( "/mtl", "/asset/mtl" ) ] ),
			"/lib/stone"
		)
		self.assertEqual(
			remap( "/mtl/sand", [ ( "/mtl/rock", "/lib/stone" ), ( "/mtl", "/asset/mtl" ) ] ),
			"/asset/mtl/sand"
		)
		# The root.
		self.assertEqual( remap( "/mtl/rock", [ ( "/", "/asset" ) ] ), "/asset/mtl/rock" )
		self.assertEqual( remap( "/asset/mtl/rock", [ ( "/asset", "/" ) ] ), "/mtl/rock" )
		self.assertEqual( remap( "/asset/mtl/rock", [ ( "/asset", "" ) ] ), "/mtl/rock" )
		# Empty From paths are skipped.
		self.assertEqual( remap( "/mtl/rock", [ ( "", "/x" ) ] ), "/mtl/rock" )

	def testNode( self ) :

		scene = self.__scene( {
			"usd:material:binding" : "/old/rock",
			"usd:material:binding:full" : "/old/rock",
			"usd:material:binding:preview" : "/old/sand",
			"usd:material:bindingOther" : "/old/rock",
			"user:path" : "/old/rock",
		} )

		node = GafferUSD.ResolveMaterialBindings()
		node["in"].setInput( scene )
		self.assertSceneValid( node["out"] )

		# No remaps : a pass-through.
		self.assertScenesEqual( node["out"], scene )
		self.assertSceneHashesEqual( node["out"], scene )

		remap = Gaffer.NameValuePlug( "/old", Gaffer.StringPlug( "value", defaultValue = "/mtl" ), True, "remap1", flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
		node["remaps"].addChild( remap )
		sand = Gaffer.NameValuePlug( "/old/sand", Gaffer.StringPlug( "value", defaultValue = "/asset/mtl/sand" ), True, "remap0", flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
		node["remaps"].addChild( sand )

		attributes = node["out"].attributes( "/plane" )
		self.assertEqual( attributes["usd:material:binding"].value, "/mtl/rock" )
		self.assertEqual( attributes["usd:material:binding:full"].value, "/mtl/rock" )
		# Order is the order of the plugs, not their names : `remap1` is first.
		self.assertEqual( attributes["usd:material:binding:preview"].value, "/mtl/sand" )
		# Other attributes are left alone.
		self.assertEqual( attributes["usd:material:bindingOther"].value, "/old/rock" )
		self.assertEqual( attributes["user:path"].value, "/old/rock" )
		self.assertEqual( node["out"].attributes( "/mtl/rock" ), scene.attributes( "/mtl/rock" ) )

		# Turning a remap off.
		remap["enabled"].setValue( False )
		attributes = node["out"].attributes( "/plane" )
		self.assertEqual( attributes["usd:material:binding"].value, "/old/rock" )
		self.assertEqual( attributes["usd:material:binding:preview"].value, "/asset/mtl/sand" )
		remap["enabled"].setValue( True )

		# The filter.
		otherFilter = GafferScene.PathFilter()
		otherFilter["paths"].setValue( IECore.StringVectorData( [ "/mtl" ] ) )
		node["filter"].setInput( otherFilter["out"] )
		self.assertEqual( node["out"].attributes( "/plane" ), scene.attributes( "/plane" ) )

		node["filter"].setInput( None )
		self.assertEqual( node["out"].attributes( "/plane" )["usd:material:binding"].value, "/mtl/rock" )

		# Everything but the attributes is a pass-through.
		for name in ( "bound", "transform", "object", "childNames", "globals", "setNames", "set" ) :
			self.assertTrue( node["out"][name].getInput().isSame( node["in"][name] ) )

	def testAffects( self ) :

		node = GafferUSD.ResolveMaterialBindings()
		remap = Gaffer.NameValuePlug( "/a", Gaffer.StringPlug( "value", defaultValue = "/b" ), True, "remap1", flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
		node["remaps"].addChild( remap )

		for plug in ( remap["name"], remap["value"], remap["enabled"], node["in"]["attributes"], node["filter"] ) :
			self.assertIn( node["out"]["attributes"], node.affects( plug ) )

	def testMissingMaterials( self ) :

		scene = self.__scene( {
			"usd:material:binding" : "/mtl/rock",
			"usd:material:binding:full" : "/old/sand",
			"usd:material:binding:preview" : "/old/sand",
		} )

		missing = GafferUSD.ResolveMaterialBindings.missingMaterials( scene )
		self.assertEqual( missing, IECore.CompoundData( { "/old/sand" : IECore.StringVectorData( [ "/plane" ] ) } ) )

		node = GafferUSD.ResolveMaterialBindings()
		node["in"].setInput( scene )
		node["remaps"].addChild( Gaffer.NameValuePlug( "/old", Gaffer.StringPlug( "value", defaultValue = "/asset/mtl" ), True, "remap1", flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic ) )
		self.assertEqual( GafferUSD.ResolveMaterialBindings.missingMaterials( node["out"] ), IECore.CompoundData() )

	def testSerialisation( self ) :

		script = Gaffer.ScriptNode()
		script["node"] = GafferUSD.ResolveMaterialBindings()
		script["node"]["remaps"].addChild( Gaffer.NameValuePlug( "/old", Gaffer.StringPlug( "value", defaultValue = "" ), True, "remap1", flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic ) )
		script["node"]["remaps"]["remap1"]["value"].setValue( "/mtl" )
		script["node"]["remaps"]["remap1"]["enabled"].setValue( False )

		script2 = Gaffer.ScriptNode()
		script2.execute( script.serialise() )
		self.assertEqual( script2["node"]["remaps"].keys(), [ "remap1" ] )
		self.assertEqual( script2["node"]["remaps"]["remap1"]["name"].getValue(), "/old" )
		self.assertEqual( script2["node"]["remaps"]["remap1"]["value"].getValue(), "/mtl" )
		self.assertEqual( script2["node"]["remaps"]["remap1"]["enabled"].getValue(), False )

	def testOldName( self ) :

		# Scripts saved before the node was renamed load, and are saved with the
		# new name.
		script = Gaffer.ScriptNode()
		script.execute( 'import GafferUSD\n__children = script.children()\nscript.addChild( GafferUSD.RemapMaterialBindings( "RemapMaterialBindings" ) )' )
		node = script["RemapMaterialBindings"]
		self.assertIsInstance( node, GafferUSD.ResolveMaterialBindings )
		self.assertEqual( node.typeName(), "GafferUSD::ResolveMaterialBindings" )
		self.assertIn( "GafferUSD.ResolveMaterialBindings(", script.serialise() )

	def testLayerWriterWarning( self ) :

		scene = self.__scene( {
			"usd:material:binding" : "/mtl/rock",
			"usd:material:binding:full" : "/old/sand",
		} )

		writer = GafferUSD.USDLayerWriter()
		writer["base"].setInput( scene )
		writer["layer"].setInput( scene )
		writer["fileName"].setValue( self.temporaryDirectory() / "layer.usda" )

		# Cortex also warns as it writes, since the "materials" here aren't
		# USD Material prims : only the writer's own messages are checked.
		with IECore.CapturingMessageHandler() as mh :
			writer["task"].execute()

		messages = [ m for m in mh.messages if m.context == writer.fullName() ]
		self.assertEqual( len( messages ), 1 )
		self.assertEqual( messages[0].level, IECore.Msg.Level.Warning )
		self.assertIn( '1 material bound in the `layer` scene is not there', messages[0].message )
		self.assertIn( '"/old/sand" (bound at "/plane")', messages[0].message )
		self.assertNotIn( "/mtl/rock", messages[0].message )

		node = GafferUSD.ResolveMaterialBindings()
		node["in"].setInput( scene )
		node["remaps"].addChild( Gaffer.NameValuePlug( "/old", Gaffer.StringPlug( "value", defaultValue = "/asset/mtl" ), True, "remap1", flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic ) )
		writer["layer"].setInput( node["out"] )

		with IECore.CapturingMessageHandler() as mh :
			writer["task"].execute()

		self.assertEqual( [ m.message for m in mh.messages if m.context == writer.fullName() ], [] )

if __name__ == "__main__":
	unittest.main()
