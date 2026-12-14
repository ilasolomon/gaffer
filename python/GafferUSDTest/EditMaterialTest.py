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
import IECoreScene

import Gaffer
import GafferScene
import GafferSceneTest
import GafferUSD

class EditMaterialTest( GafferSceneTest.SceneTestCase ) :

	def __scene( self ) :

		# Two identical MaterialX materials, `red` and `red2`. `a` is bound
		# to `red` for all purposes, `b` to `red` for the `full` purpose and
		# to `blue` for all purposes, and `c` to `red2`. The network uses a
		# texture with a colour space, a node graph, and a node with two
		# outputs.

		fileName = self.temporaryDirectory() / "materials.usda"
		material = """
	def Material "{name}"
	{{
		token outputs:mtlx:surface.connect = </mtl/{name}/surface.outputs:out>
		def Shader "surface"
		{{
			uniform token info:id = "ND_standard_surface_surfaceshader"
			float inputs:base = 0.9
			color3f inputs:base_color.connect = </mtl/{name}/graph/multiply.outputs:out>
			color3f inputs:specular_color.connect = </mtl/{name}/ior.outputs:ior>
			token outputs:out
		}}
		def Shader "ior"
		{{
			uniform token info:id = "ND_artistic_ior"
			color3f inputs:reflectivity = (0.9, 0.6, 0.2)
			color3f outputs:ior
			color3f outputs:extinction
		}}
		def NodeGraph "graph"
		{{
			def Shader "texture"
			{{
				uniform token info:id = "ND_image_color3"
				asset inputs:file = @texture.png@ (
					colorSpace = "srgb_texture"
				)
				color3f outputs:out
			}}
			def Shader "multiply"
			{{
				uniform token info:id = "ND_multiply_color3"
				color3f inputs:in1.connect = </mtl/{name}/graph/texture.outputs:out>
				color3f inputs:in2 = (1, 0, 0)
				color3f outputs:out
			}}
		}}
	}}
"""
		with open( fileName, "w" ) as f :
			f.write( """#usda 1.0
def Xform "geo"
{{
	def Mesh "a" ( prepend apiSchemas = ["MaterialBindingAPI"] )
	{{
		int[] faceVertexCounts = [4]
		int[] faceVertexIndices = [0, 1, 2, 3]
		point3f[] points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
		rel material:binding = </mtl/red>
	}}
	def Mesh "b" ( prepend apiSchemas = ["MaterialBindingAPI"] )
	{{
		int[] faceVertexCounts = [4]
		int[] faceVertexIndices = [0, 1, 2, 3]
		point3f[] points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
		rel material:binding = </mtl/blue>
		rel material:binding:full = </mtl/red>
	}}
	def Mesh "c" ( prepend apiSchemas = ["MaterialBindingAPI"] )
	{{
		int[] faceVertexCounts = [4]
		int[] faceVertexIndices = [0, 1, 2, 3]
		point3f[] points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
		rel material:binding = </mtl/red2>
	}}
}}
def Scope "mtl"
{{
{red}
{red2}
	def Material "blue"
	{{
		token outputs:mtlx:surface.connect = </mtl/blue/unlit.outputs:out>
		def Shader "unlit"
		{{
			uniform token info:id = "ND_surface_unlit"
			color3f inputs:emission_color = (0, 0, 1)
			token outputs:out
		}}
	}}
}}
""".format( red = material.format( name = "red" ), red2 = material.format( name = "red2" ) ) )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( fileName )
		return reader

	def __equivalent( self, network, expected ) :

		# Equivalent networks, ignoring the handles' NodeGraph prefixes
		# and the shader types, which IECoreUSD reads as `surface`.

		handles = { h : h.rpartition( "/" )[2] for h in expected.shaders().keys() }
		self.assertEqual( sorted( network.shaders().keys() ), sorted( handles.values() ) )
		self.assertEqual( network.getOutput().shader, handles[expected.getOutput().shader] )

		for handle, shader in expected.shaders().items() :
			edited = network.getShader( handles[handle] )
			self.assertEqual( edited.name, shader.name )
			connected = { c.destination.name for c in expected.inputConnections( handle ) }
			for name, value in shader.parameters.items() :
				if name in connected :
					continue
				self.assertIn( name, edited.parameters )
				if isinstance( value, IECore.InternedStringData ) :
					self.assertEqual( edited.parameters[name].value, value.value )
				else :
					self.assertEqual( edited.parameters[name], value )
			self.assertEqual(
				sorted( ( handles[c.source.shader], c.source.name, c.destination.name ) for c in expected.inputConnections( handle ) if c.source.name not in ( "", "out" ) ) +
				sorted( ( handles[c.source.shader], c.destination.name ) for c in expected.inputConnections( handle ) if c.source.name in ( "", "out" ) ),
				sorted( ( c.source.shader, c.source.name, c.destination.name ) for c in network.inputConnections( handles[handle] ) if c.source.name not in ( "", "out" ) ) +
				sorted( ( c.source.shader, c.destination.name ) for c in network.inputConnections( handles[handle] ) if c.source.name in ( "", "out" ) ),
			)

	def testPassThroughBeforeLoad( self ) :

		reader = self.__scene()
		edit = GafferUSD.EditMaterial()
		edit["in"].setInput( reader["out"] )
		edit["location"].setValue( "/mtl/red" )

		self.assertScenesEqual( edit["out"], reader["out"] )
		self.assertSceneHashesEqual( edit["out"], reader["out"] )
		self.assertEqual( len( edit.children( Gaffer.Node ) ), 0 )

	def testLoad( self ) :

		reader = self.__scene()
		edit = GafferUSD.EditMaterial()
		edit["in"].setInput( reader["out"] )
		edit["location"].setValue( "/mtl/red" )
		edit.loadFromUpstream()

		upstream = reader["out"].attributes( "/mtl/red" )["mtlx:surface"]
		self.assertEqual( len( upstream.shaders() ), 4 )
		network = edit["out"].attributes( "/mtl/red" )["mtlx:surface"]
		self.__equivalent( network, upstream )

		# One node per shader, connected as in the network.

		self.assertEqual( len( edit.children( GafferUSD.USDShader ) ), 4 )
		self.assertEqual( edit["texture"]["parameters"]["file_colorspace"].getValue(), "srgb_texture" )
		self.assertTrue( edit["surface"]["parameters"]["specular_color"].getInput().isSame( edit["ior"]["out"]["ior"] ) )

		# Bound locations get the edited network, with the purpose of their
		# binding. Other materials and their locations are untouched.

		self.assertEqual( edit["out"].attributes( "/geo/a" )["mtlx:surface"], network )
		self.assertEqual( edit["out"].attributes( "/geo/b" )["mtlx:surface:full"], network )
		for path in ( "/geo/c", "/mtl/red2", "/mtl/blue" ) :
			self.assertEqual( edit["out"].attributes( path ), reader["out"].attributes( path ) )
		for name in reader["out"].attributes( "/geo/b" ).keys() :
			if name != "mtlx:surface:full" :
				self.assertEqual( edit["out"].attributes( "/geo/b" )[name], reader["out"].attributes( "/geo/b" )[name] )

		# Other attributes of the edited locations are kept.

		for path in ( "/mtl/red", "/geo/a" ) :
			attributes = reader["out"].attributes( path )
			for name in attributes.keys() :
				if not name.startswith( "mtlx:" ) :
					self.assertEqual( edit["out"].attributes( path )[name], attributes[name] )

	def testEdit( self ) :

		reader = self.__scene()
		edit = GafferUSD.EditMaterial()
		edit["in"].setInput( reader["out"] )
		edit["location"].setValue( "/mtl/red" )
		edit.loadFromUpstream()

		edit["multiply"]["parameters"]["in2"].setValue( imath.Color3f( 0, 1, 0 ) )
		edit["surface"]["parameters"]["base"].setValue( 0.5 )

		for path, attributeName in [ ( "/mtl/red", "mtlx:surface" ), ( "/geo/a", "mtlx:surface" ), ( "/geo/b", "mtlx:surface:full" ) ] :
			network = edit["out"].attributes( path )[attributeName]
			self.assertEqual( network.getShader( "multiply" ).parameters["in2"].value, imath.Color3f( 0, 1, 0 ) )
			self.assertEqual( network.getShader( "surface" ).parameters["base"].value, 0.5 )

		self.assertEqual( edit["out"].attributes( "/geo/c" ), reader["out"].attributes( "/geo/c" ) )

		# A new node connected in.

		edit["constant"] = GafferUSD.USDShader()
		edit["constant"].loadShader( "ND_constant_color3" )
		edit["constant"]["parameters"]["value"].setValue( imath.Color3f( 0.25 ) )
		edit["surface"]["parameters"]["base_color"].setInput( edit["constant"]["out"]["out"] )

		network = edit["out"].attributes( "/geo/a" )["mtlx:surface"]
		self.assertEqual( sorted( network.shaders().keys() ), [ "constant", "ior", "surface" ] )

	def testDisable( self ) :

		script = Gaffer.ScriptNode()
		script["reader"] = self.__scene()
		script["edit"] = GafferUSD.EditMaterial()
		script["edit"]["in"].setInput( script["reader"]["out"] )
		script["edit"]["location"].setValue( "/mtl/red" )
		script["edit"].loadFromUpstream()
		script["edit"]["surface"]["parameters"]["base"].setValue( 0.5 )
		edited = script["edit"]["out"].attributes( "/geo/a" )["mtlx:surface"]

		self.assertTrue( script["edit"].enabledPlug().isSame( script["edit"]["enabled"] ) )
		self.assertTrue( script["edit"].correspondingInput( script["edit"]["out"] ).isSame( script["edit"]["in"] ) )

		# Disabled, the input scene passes through, edits included.

		script["edit"]["enabled"].setValue( False )
		self.assertScenesEqual( script["edit"]["out"], script["reader"]["out"] )

		script2 = Gaffer.ScriptNode()
		script2.execute( script.serialise() )
		self.assertFalse( script2["edit"]["enabled"].getValue() )
		self.assertScenesEqual( script2["edit"]["out"], script2["reader"]["out"] )

		script2["edit"]["enabled"].setValue( True )
		self.assertEqual( script2["edit"]["out"].attributes( "/geo/a" )["mtlx:surface"], edited )

		# Loading again keeps the bypass working.

		script["edit"].loadFromUpstream()
		self.assertScenesEqual( script["edit"]["out"], script["reader"]["out"] )
		script["edit"]["enabled"].setValue( True )
		self.assertNotEqual( script["edit"]["out"].attributes( "/geo/a" )["mtlx:surface"].getShader( "surface" ).parameters["base"].value, 0.5 )

	def testLoadDiscardsEdits( self ) :

		reader = self.__scene()
		edit = GafferUSD.EditMaterial()
		edit["in"].setInput( reader["out"] )
		edit["location"].setValue( "/mtl/red" )
		edit.loadFromUpstream()
		loaded = edit["out"].attributes( "/geo/a" )["mtlx:surface"]

		edit["surface"]["parameters"]["base"].setValue( 0.25 )
		edit["extra"] = GafferUSD.USDShader()
		self.assertNotEqual( edit["out"].attributes( "/geo/a" )["mtlx:surface"], loaded )

		edit.loadFromUpstream()
		self.assertNotIn( "extra", edit )
		self.assertEqual( edit["out"].attributes( "/geo/a" )["mtlx:surface"], loaded )

	def testLoadIsUndoable( self ) :

		script = Gaffer.ScriptNode()
		script["reader"] = self.__scene()
		script["edit"] = GafferUSD.EditMaterial()
		script["edit"]["in"].setInput( script["reader"]["out"] )
		script["edit"]["location"].setValue( "/mtl/red" )

		with Gaffer.UndoScope( script ) :
			script["edit"].loadFromUpstream()
		self.assertEqual( len( script["edit"].children( GafferUSD.USDShader ) ), 4 )

		script.undo()
		self.assertEqual( len( script["edit"].children( Gaffer.Node ) ), 0 )
		self.assertScenesEqual( script["edit"]["out"], script["reader"]["out"] )

	def testSerialisation( self ) :

		script = Gaffer.ScriptNode()
		script["reader"] = self.__scene()
		script["edit"] = GafferUSD.EditMaterial()
		script["edit"]["in"].setInput( script["reader"]["out"] )
		script["edit"]["location"].setValue( "/mtl/red" )
		script["edit"].loadFromUpstream()
		script["edit"]["surface"]["parameters"]["base"].setValue( 0.5 )

		script2 = Gaffer.ScriptNode()
		script2.execute( script.serialise() )

		self.assertIsInstance( script2["edit"], GafferUSD.EditMaterial )
		self.assertEqual(
			[ n.getName() for n in script2["edit"].children( Gaffer.Node ) ],
			[ n.getName() for n in script["edit"].children( Gaffer.Node ) ]
		)
		self.assertScenesEqual( script2["edit"]["out"], script["edit"]["out"] )

	def testLayout( self ) :

		reader = self.__scene()
		edit = GafferUSD.EditMaterial()
		edit["in"].setInput( reader["out"] )
		edit["location"].setValue( "/mtl/red" )
		edit.loadFromUpstream()

		def position( node ) :
			return node["__uiPosition"].getValue()

		# Every shader node is left of the nodes it feeds.

		for node in edit.children( GafferUSD.USDShader ) :
			for plug in Gaffer.Plug.RecursiveInputRange( node["parameters"] ) :
				source = plug.getInput()
				if source is not None and isinstance( source.node(), GafferUSD.USDShader ) :
					self.assertLess( position( source.node() ).x, position( node ).x, plug.fullName() )

		# The node graph is framed by a Backdrop, and the other shaders aren't.

		backdrops = edit.children( Gaffer.Backdrop )
		self.assertEqual( len( backdrops ), 1 )
		self.assertEqual( backdrops[0]["title"].getValue(), "graph" )
		bound = backdrops[0]["__uiBound"].getValue()
		bound = imath.Box2f( bound.min() + position( backdrops[0] ), bound.max() + position( backdrops[0] ) )
		for name, inside in ( ( "texture", True ), ( "multiply", True ), ( "surface", False ), ( "ior", False ) ) :
			self.assertEqual( bound.intersects( position( edit[name] ) ), inside, name )

		# No shared suffix, so no labels.

		for node in edit.children( GafferUSD.USDShader ) :
			self.assertIsNone( Gaffer.Metadata.value( node, "nodeGadget:label" ) )

		# Loading again replaces the Backdrop.

		edit.loadFromUpstream()
		self.assertEqual( len( edit.children( Gaffer.Backdrop ) ), 1 )

	def testLabels( self ) :

		# Most node names end with the material's name, as DCCs often write them.
		# They are shown without it, keeping their names (and so the exported
		# shader names).

		fileName = self.temporaryDirectory() / "labels.usda"
		with open( fileName, "w" ) as f :
			f.write( """#usda 1.0
def Scope "mtl"
{
	def Material "rock"
	{
		token outputs:mtlx:surface.connect = </mtl/rock/surface_rock_mat.outputs:out>
		def Shader "surface_rock_mat"
		{
			uniform token info:id = "ND_surface_unlit"
			color3f inputs:emission_color.connect = </mtl/rock/mix_rock_mat.outputs:out>
			token outputs:out
		}
		def Shader "mix_rock_mat"
		{
			uniform token info:id = "ND_mix_color3"
			color3f inputs:fg.connect = </mtl/rock/noise_rock_mat.outputs:out>
			color3f inputs:bg.connect = </mtl/rock/constant.outputs:out>
			color3f outputs:out
		}
		def Shader "noise_rock_mat"
		{
			uniform token info:id = "ND_noise2d_color3"
			color3f outputs:out
		}
		def Shader "constant"
		{
			uniform token info:id = "ND_constant_color3"
			color3f outputs:out
		}
	}
}
""" )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( fileName )
		edit = GafferUSD.EditMaterial()
		edit["in"].setInput( reader["out"] )
		edit["location"].setValue( "/mtl/rock" )
		edit.loadFromUpstream()

		for name, label in ( ( "surface_rock_mat", "surface" ), ( "mix_rock_mat", "mix" ), ( "noise_rock_mat", "noise" ), ( "constant", None ) ) :
			self.assertEqual( Gaffer.Metadata.value( edit[name], "nodeGadget:label" ), label )

		self.assertEqual(
			sorted( edit["out"].attributes( "/mtl/rock" )["mtlx:surface"].shaders().keys() ),
			[ "constant", "mix_rock_mat", "noise_rock_mat", "surface_rock_mat" ]
		)

	def testUpstreamChanged( self ) :

		script = Gaffer.ScriptNode()
		script["reader"] = self.__scene()
		script["tweaks"] = GafferScene.ShaderTweaks()
		script["tweaks"]["in"].setInput( script["reader"]["out"] )
		script["filter"] = GafferScene.PathFilter()
		script["filter"]["paths"].setValue( IECore.StringVectorData( [ "/mtl/red" ] ) )
		script["tweaks"]["filter"].setInput( script["filter"]["out"] )
		script["tweaks"]["shader"].setValue( "mtlx:surface" )
		script["tweaks"]["tweaks"].addChild( Gaffer.TweakPlug( "surface.base", 0.5 ) )
		tweak = script["tweaks"]["tweaks"][0]
		tweak["enabled"].setValue( False )

		script["edit"] = GafferUSD.EditMaterial()
		edit = script["edit"]
		edit["in"].setInput( script["tweaks"]["out"] )
		edit["location"].setValue( "/mtl/red" )
		self.assertFalse( edit.upstreamChanged() )

		edit.loadFromUpstream()
		self.assertFalse( edit.upstreamChanged() )

		# Edits inside don't count.
		edit["surface"]["parameters"]["base"].setValue( 0.25 )
		self.assertFalse( edit.upstreamChanged() )

		# Upstream changes do, until loaded again.
		tweak["enabled"].setValue( True )
		self.assertTrue( edit.upstreamChanged() )
		tweak["enabled"].setValue( False )
		self.assertFalse( edit.upstreamChanged() )
		tweak["enabled"].setValue( True )

		# What was loaded is kept when saved.
		script2 = Gaffer.ScriptNode()
		script2.execute( script.serialise() )
		self.assertTrue( script2["edit"].upstreamChanged() )
		script2["tweaks"]["tweaks"][0]["enabled"].setValue( False )
		self.assertFalse( script2["edit"].upstreamChanged() )

		edit.loadFromUpstream()
		self.assertFalse( edit.upstreamChanged() )

		# So does the location going away, or changing.
		edit["location"].setValue( "/mtl/none" )
		self.assertTrue( edit.upstreamChanged() )
		edit["location"].setValue( "/mtl/red" )
		self.assertFalse( edit.upstreamChanged() )
		script["reader"]["fileName"].setValue( "" )
		self.assertTrue( edit.upstreamChanged() )

		# Undoing a load restores what was loaded before.
		script["reader"]["fileName"].setValue( script2["reader"]["fileName"].getValue() )
		tweak["enabled"].setValue( False )
		self.assertTrue( edit.upstreamChanged() )
		with Gaffer.UndoScope( script ) :
			edit.loadFromUpstream()
		self.assertFalse( edit.upstreamChanged() )
		script.undo()
		self.assertTrue( edit.upstreamChanged() )

	def testErrors( self ) :

		reader = self.__scene()
		edit = GafferUSD.EditMaterial()
		edit["in"].setInput( reader["out"] )

		for location, message in [
			( "", "does not exist" ),
			( "/mtl/notThere", "does not exist" ),
			( "/geo/a", "is not a material location" ),
			( "/mtl", "is not a material location" ),
		] :
			edit["location"].setValue( location )
			with self.assertRaisesRegex( RuntimeError, message ) :
				edit.loadFromUpstream()
			self.assertEqual( len( edit.children( Gaffer.Node ) ), 0 )

if __name__ == "__main__":
	unittest.main()
