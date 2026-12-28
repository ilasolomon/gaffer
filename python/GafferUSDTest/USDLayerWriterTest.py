##########################################################################
#
#  Copyright (c) 2022, Cinesite VFX Ltd. All rights reserved.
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
#      * Neither the name of Image Engine Design Inc nor the names of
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

import pathlib
import unittest
import os
import subprocess

import pxr.Sdf
import pxr.Usd
import pxr.UsdShade
import pxr.UsdGeom
import pxr.Gf

import IECore
import IECoreScene

import Gaffer
import GafferTest
import GafferDispatch
import GafferUSD
import GafferScene
import GafferSceneTest

class USDLayerWriterTest( GafferSceneTest.SceneTestCase ) :

	def __writeLayerAndComposition( self, base, layer, frames = None ) :

		baseWriter = GafferScene.SceneWriter()
		baseWriter["in"].setInput( base )
		baseWriter["fileName"].setValue( self.temporaryDirectory() / "base.usda" )
		baseWriter["task"].execute()

		layerWriter = GafferUSD.USDLayerWriter()
		layerWriter["base"].setInput( base )
		layerWriter["layer"].setInput( layer )
		layerWriter["fileName"].setValue( self.temporaryDirectory() / "layer.usda" )
		if frames is None :
			layerWriter["task"].execute()
		else :
			layerWriter["task"].executeSequence( frames )

		compositionFilePath = self.temporaryDirectory() / "composed.usda"
		composition = pxr.Usd.Stage.CreateNew( str( compositionFilePath ) )
		composition.GetRootLayer().subLayerPaths = [
			layerWriter["fileName"].getValue(),
			baseWriter["fileName"].getValue(),
		]
		composition.GetRootLayer().Save()

		return layerWriter["fileName"].getValue(), compositionFilePath

	def test( self ) :

		# Make a simple scene, and write it to a USD file.
		#
		# - group
		#   - plane
		#   - plane1
		#   - sphere
		#   - sphere1

		plane = GafferScene.Plane()
		sphere = GafferScene.Sphere()
		sphere["type"].setValue( GafferScene.Sphere.Type.Primitive )

		group = GafferScene.Group()
		group["in"][0].setInput( plane["out"] )
		group["in"][1].setInput( plane["out"] )
		group["in"][2].setInput( sphere["out"] )
		group["in"][3].setInput( sphere["out"] )

		# Make downstream modifications to the scene :
		#
		#  - Transform `/group/sphere` and assign a shader to it
		#  - Add a visibility attribute to `/group/plane`
		#  - Add a new location at `/group/sphere2`
		#  - Prune `/group/plane1`

		sphereFilter = GafferScene.PathFilter()
		sphereFilter["paths"].setValue( IECore.StringVectorData( [ "/group/sphere" ] ) )

		transform = GafferScene.Transform()
		transform["in"].setInput( group["out"] )
		transform["filter"].setInput( sphereFilter["out"] )
		transform["transform"]["translate"]["x"].setValue( 10 )

		shaderAssignment = GafferScene.CustomAttributes()
		shaderAssignment["in"].setInput( transform["out"] )
		shaderAssignment["filter"].setInput( sphereFilter["out"] )
		# Assigning shader manually, because IECoreUSD won't round-trip the
		# blindData that the Shader and ShaderAssignment nodes would add.
		shaderAssignment["extraAttributes"].setValue( {
			"surface" : IECoreScene.ShaderNetwork( { "output" : IECoreScene.Shader( "flat" ) }, output = "output" )
		} )

		planeFilter = GafferScene.PathFilter()
		planeFilter["paths"].setValue( IECore.StringVectorData( [ "/group/plane" ] ) )

		attributes = GafferScene.StandardAttributes()
		attributes["in"].setInput( shaderAssignment["out"] )
		attributes["filter"].setInput( planeFilter["out"] )

		attributes["attributes"]["scene:visible"]["enabled"].setValue( True )
		attributes["attributes"]["scene:visible"]["value"].setValue( False )

		groupFilter = GafferScene.PathFilter()
		groupFilter["paths"].setValue( IECore.StringVectorData( [ "/group" ] ) )

		parent = GafferScene.Parent()
		parent["in"].setInput( attributes["out"] )
		parent["filter"].setInput( groupFilter["out"] )
		parent["children"][0].setInput( sphere["out"] )

		plane1Filter = GafferScene.PathFilter()
		plane1Filter["paths"].setValue( IECore.StringVectorData( [ "/group/plane1" ] ) )

		prune = GafferScene.Prune()
		prune["in"].setInput( parent["out"] )
		prune["filter"].setInput( plane1Filter["out"] )

		# Write the differences into a USD layer, and compose them back with the original.
		# The composed result should be identical to the Gaffer scene.

		layerFileName, compositionFilePath = self.__writeLayerAndComposition( group["out"], prune["out"] )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( compositionFilePath )
		self.assertScenesEqual( reader["out"], prune["out"], checks = self.allSceneChecks - { "sets" } )

		# Check that we've actually got a minimal set of opinions in the
		# layer. We could pass the tests above just by writing
		# _everything_!

		layer = pxr.Sdf.Layer.OpenAsAnonymous( layerFileName )

		# We didn't modify `/group/sphere1`, so it shouldn't even be present in the layer.
		self.assertIsNone( layer.GetPrimAtPath( "/group/sphere1" ) )
		# We did modify `/group/plane`, but we didn't change its type, so we expect
		# an "over" in the layer, and a minimal set of authored properties.
		self.assertEqual( layer.GetPrimAtPath( "/group/plane" ).specifier, pxr.Sdf.SpecifierOver )
		self.assertEqual( layer.GetPrimAtPath( "/group/plane" ).typeName, "" )
		self.assertEqual( list( layer.GetPrimAtPath( "/group/plane" ).properties.keys() ), [ "visibility" ] )
		# Likewise for `/group/sphere`.
		self.assertEqual( layer.GetPrimAtPath( "/group/sphere" ).specifier, pxr.Sdf.SpecifierOver )
		self.assertEqual( layer.GetPrimAtPath( "/group/sphere" ).typeName, "" )
		self.assertEqual( set( layer.GetPrimAtPath( "/group/sphere" ).properties.keys() ), { "material:binding", "xformOp:transform" } )
		# `/group/sphere2` is newly added, so should be fully defined.
		self.assertEqual( layer.GetPrimAtPath( "/group/sphere2" ).specifier, pxr.Sdf.SpecifierDef )

	def testCreateDirectories( self ) :

		sphere = GafferScene.Sphere()

		writer = GafferUSD.USDLayerWriter()
		writer["base"].setInput( sphere["out"] )
		writer["layer"].setInput( sphere["out"] )
		writer["fileName"].setValue( self.temporaryDirectory() / "subdir" / "test.usda" )

		writer["task"].execute()
		self.assertTrue( pathlib.Path( writer["fileName"].getValue() ).is_file() )

	def testRemoveAttribute( self ) :

		sphere = GafferScene.Sphere()
		sphereFilter = GafferScene.PathFilter()
		sphereFilter["paths"].setValue( IECore.StringVectorData( [ "/sphere" ] ) )

		attributes = GafferScene.StandardAttributes()
		attributes["in"].setInput( sphere["out"] )
		attributes["filter"].setInput( sphereFilter["out"] )
		attributes["attributes"]["scene:visible"]["enabled"].setValue( True )

		layer, composition = self.__writeLayerAndComposition( base = attributes["out"], layer = sphere["out"] )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( composition )

		self.assertScenesEqual( reader["out"], sphere["out"], checks = self.allSceneChecks - { "sets" } )

	def testKind( self ) :

		sphere = GafferScene.Sphere()
		sphere["type"].setValue( sphere.Type.Primitive )

		sphereFilter = GafferScene.PathFilter()
		sphereFilter["paths"].setValue( IECore.StringVectorData( [ "/sphere" ] ) )

		attributes = GafferUSD.USDAttributes()
		attributes["in"].setInput( sphere["out"] )
		attributes["filter"].setInput( sphereFilter["out"] )
		attributes["attributes"]["usd:kind"]["enabled"].setValue( True )

		layerFileName, compositionFileName = self.__writeLayerAndComposition( sphere["out"], attributes["out"] )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( compositionFileName )
		self.assertScenesEqual( reader["out"], attributes["out"], checks = self.allSceneChecks - { "sets" } )

	def testChangePrimitiveType( self ) :

		sphereMesh = GafferScene.Sphere()

		spherePrimitive = GafferScene.Sphere()
		spherePrimitive["type"].setValue( spherePrimitive.Type.Primitive )

		layerFileName, compositionFileName = self.__writeLayerAndComposition( sphereMesh["out"], spherePrimitive["out"] )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( compositionFileName )
		self.assertScenesEqual( reader["out"], spherePrimitive["out"], checks = self.allSceneChecks - { "sets" } )

	def testNoContextLeaks( self ) :

		sphere = GafferScene.Sphere()

		layerWriter = GafferUSD.USDLayerWriter()
		layerWriter["base"].setInput( sphere["out"] )
		layerWriter["layer"].setInput( sphere["out"] )
		layerWriter["fileName"].setValue( self.temporaryDirectory() / "layer.usda" )

		with Gaffer.ContextMonitor( sphere ) as monitor :
			layerWriter["task"].execute()

		self.assertNotIn( "usdLayerWriter:fileName", monitor.combinedStatistics().variableNames() )

	def testNoWritePermissions( self ) :

		sphere = GafferScene.Sphere()

		layerWriter = GafferUSD.USDLayerWriter()
		layerWriter["base"].setInput( sphere["out"] )
		layerWriter["layer"].setInput( sphere["out"] )
		layerWriter["fileName"].setValue( self.temporaryDirectory() / "layer.usda" )

		if os.name != "nt" :
			self.temporaryDirectory().chmod( 444 )
		else :
			subprocess.check_call(
				[ "icacls", self.temporaryDirectory(), "/deny", "Users:(OI)(CI)(W)" ],
				stdout = subprocess.DEVNULL,
				stderr = subprocess.STDOUT
			)

		with self.assertRaisesRegex( RuntimeError, 'Failed to export layer to "{}"'.format( layerWriter["fileName"].getValue() ) ) :
			layerWriter["task"].execute()

	def testAddSet( self ) :

		sphere = GafferScene.Sphere()
		group = GafferScene.Group()
		group["in"][0].setInput( sphere["out"] )

		cube = GafferScene.Cube()

		parent = GafferScene.Parent()
		parent["in"].setInput( group["out"] )
		parent["children"][0].setInput( cube["out"] )
		parent["parent"].setValue( "/" )

		pathFilter = GafferScene.PathFilter()
		pathFilter["paths"].setValue( IECore.StringVectorData( [ "/cube", "/group/sphere" ] ) )

		setNode = GafferScene.Set()
		setNode["in"].setInput( parent["out"] )
		setNode["filter"].setInput( pathFilter["out"] )
		setNode["name"].setValue( "setA" )
		self.assertEqual( setNode["out"].set( "setA" ).value, IECore.PathMatcher( [ "/cube", "/group/sphere" ] ) )

		layerFileName, compositionFileName = self.__writeLayerAndComposition( parent["out"], setNode["out"] )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( compositionFileName )
		self.assertEqual( reader["out"].set( "setA" ), setNode["out"].set( "setA" ) )

	# We'll need to analyse the list operations on `apiSchemas` metadata and
	# author appropriate deletions to make this work.
	@unittest.expectedFailure
	def testRemoveSet( self ) :

		plane = GafferScene.Plane()
		plane["sets"].setValue( "setA setB" )

		deleteSets = GafferScene.DeleteSets()
		deleteSets["in"].setInput( plane["out"] )
		deleteSets["names"].setValue( "setA" )
		self.assertNotIn( "setA", deleteSets["out"].setNames() )
		self.assertIn( "setB", deleteSets["out"].setNames() )

		layerFileName, compositionFileName = self.__writeLayerAndComposition( plane["out"], deleteSets["out"] )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( compositionFileName )
		self.assertNotIn( "setA", reader["out"].setNames() )
		self.assertIn( "setB", reader["out"].setNames() )
		self.assertEqual( reader["out"].set( "setB" ).value, IECore.PathMatcher( [ "/plane" ] ) )

	def testAddToSet( self ) :

		sphere = GafferScene.Sphere()
		sphere["sets"].setValue( "setA" )
		group = GafferScene.Group()
		group["in"][0].setInput( sphere["out"] )

		cube = GafferScene.Cube()

		parent = GafferScene.Parent()
		parent["in"].setInput( group["out"] )
		parent["children"][0].setInput( cube["out"] )
		parent["parent"].setValue( "/" )

		pathFilter = GafferScene.PathFilter()
		pathFilter["paths"].setValue( IECore.StringVectorData( [ "/cube" ] ) )

		setNode = GafferScene.Set()
		setNode["in"].setInput( parent["out"] )
		setNode["filter"].setInput( pathFilter["out"] )
		setNode["name"].setValue( "setA" )
		setNode["mode"].setValue( setNode.Mode.Add )
		self.assertEqual( setNode["out"].set( "setA" ).value, IECore.PathMatcher( [ "/cube", "/group/sphere" ] ) )

		layerFileName, compositionFileName = self.__writeLayerAndComposition( parent["out"], setNode["out"] )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( compositionFileName )
		self.assertEqual( reader["out"].set( "setA" ), setNode["out"].set( "setA" ) )

	def testRemoveFromSet( self ) :

		sphere = GafferScene.Sphere()
		sphere["sets"].setValue( "setA" )
		group = GafferScene.Group()
		group["in"][0].setInput( sphere["out"] )
		group["in"][1].setInput( sphere["out"] )

		pathFilter = GafferScene.PathFilter()
		pathFilter["paths"].setValue( IECore.StringVectorData( [ "/group/sphere" ] ) )

		setNode = GafferScene.Set()
		setNode["in"].setInput( group["out"] )
		setNode["filter"].setInput( pathFilter["out"] )
		setNode["name"].setValue( "setA" )
		setNode["mode"].setValue( setNode.Mode.Remove )
		self.assertEqual( setNode["out"].set( "setA" ).value, IECore.PathMatcher( [ "/group/sphere1" ] ) )

		layerFileName, compositionFileName = self.__writeLayerAndComposition( group["out"], setNode["out"] )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( compositionFileName )
		self.assertEqual( reader["out"].set( "setA" ), setNode["out"].set( "setA" ) )

	def testAnimatedTransform( self ) :

		sphere = GafferScene.Sphere()

		frame = GafferTest.FrameNode()
		animatedSphere = GafferScene.Sphere()
		animatedSphere["transform"]["translate"]["x"].setInput( frame["output"] )

		with Gaffer.Context() as context :
			# Transforms are identical on frame zero, so we need to detect
			# that they are different on subsequent frames.
			layerFileName, compositionFileName = self.__writeLayerAndComposition( sphere["out"], animatedSphere["out"], frames = [ 0, 1, 2, 3 ] )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( compositionFileName )

		with Gaffer.Context() as context :
			for frame in [ 0, 1, 2, 3 ] :
				context.setFrame( frame )
				self.assertEqual( reader["out"].transform( "/sphere" ), animatedSphere["out"].transform( "/sphere" ) )

	def testDispatch( self ) :

		script = Gaffer.ScriptNode()

		script["reader"] = GafferScene.SceneReader()
		script["reader"]["fileName"].setValue( Gaffer.rootPath() / "python" / "GafferSceneTest" / "usdFiles" / "generalTestMesh.usd" )

		script["writer"] = GafferUSD.USDLayerWriter()
		script["writer"]["base"].setInput( script["reader"]["out"] )
		script["writer"]["layer"].setInput( script["reader"]["out"] )
		script["writer"]["fileName"].setValue( self.temporaryDirectory() / "test.usda" )

		script["dispatcher"] = GafferDispatch.LocalDispatcher( jobPool = GafferDispatch.LocalDispatcher.JobPool() )
		script["dispatcher"]["tasks"][0].setInput( script["writer"]["task"] )
		script["dispatcher"]["jobsDirectory"].setValue( self.temporaryDirectory() / "localJobs" )
		script["dispatcher"]["task"].execute()

		self.assertTrue( ( self.temporaryDirectory() / "test.usda" ).is_file() )

	def testMaterialEditKeepsBindings( self ) :

		# /geo/group is bound to /mtl/a, /geo/group/child to /mtl/b, and
		# /geo/group/full to /mtl/a for the `full` purpose. Editing /mtl/a
		# (and the network copies the reader puts on the locations it reaches)
		# must give a layer that changes only the material, and keeps every
		# binding where it was authored.

		def material( name, base ) :
			return """
			def Material "{name}"
			{{
				token outputs:mtlx:surface.connect = </mtl/{name}/surface.outputs:out>
				def Shader "surface"
				{{
					uniform token info:id = "ND_standard_surface_surfaceshader"
					float inputs:base = {base}
					token outputs:out
				}}
			}}
			""".format( name = name, base = base )

		basePath = self.temporaryDirectory() / "materialBase.usda"
		basePath.write_text( """#usda 1.0
		def Scope "mtl"
		{{
			{a}
			{b}
		}}
		def Xform "geo"
		{{
			def Xform "group" ( prepend apiSchemas = ["MaterialBindingAPI"] )
			{{
				rel material:binding = </mtl/a>
				{mesh}
				def Xform "child" ( prepend apiSchemas = ["MaterialBindingAPI"] )
				{{
					rel material:binding = </mtl/b>
					{mesh}
				}}
			}}
			def Xform "full" ( prepend apiSchemas = ["MaterialBindingAPI"] )
			{{
				rel material:binding:full = </mtl/a>
				{mesh}
			}}
		}}
		""".format(
			a = material( "a", 0.1 ), b = material( "b", 0.2 ),
			mesh = """def Mesh "mesh"
				{
					int[] faceVertexCounts = [3]
					int[] faceVertexIndices = [0, 1, 2]
					point3f[] points = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
				}"""
		) )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( basePath )

		# Every location that has the networks of /mtl/a.
		pathFilter = GafferScene.PathFilter()
		pathFilter["paths"].setValue( IECore.StringVectorData( [ "/mtl/a", "/geo/group", "/geo/group/mesh", "/geo/full", "/geo/full/mesh" ] ) )

		tweaks = GafferScene.ShaderTweaks()
		tweaks["in"].setInput( reader["out"] )
		tweaks["filter"].setInput( pathFilter["out"] )
		tweaks["shader"].setValue( "mtlx:surface*" )
		tweaks["tweaks"].addChild( Gaffer.TweakPlug( "surface.base", 0.5 ) )
		self.assertEqual( tweaks["out"].attributes( "/geo/full/mesh" )["mtlx:surface:full"].outputShader().parameters["base"].value, 0.5 )

		layerWriter = GafferUSD.USDLayerWriter()
		layerWriter["base"].setInput( reader["out"] )
		layerWriter["layer"].setInput( tweaks["out"] )
		layerWriter["fileName"].setValue( self.temporaryDirectory() / "materialLayer.usda" )
		with IECore.CapturingMessageHandler() as mh :
			layerWriter["task"].execute()
		self.assertEqual( [ m.message for m in mh.messages if "bind" in m.message or "unique" in m.message ], [] )

		# The layer holds the edit and nothing about bindings.

		layer = pxr.Sdf.Layer.FindOrOpen( str( layerWriter["fileName"].getValue() ) )
		properties = []
		layer.Traverse( "/", lambda p : properties.append( str( p ) ) if p.IsPropertyPath() else None )
		self.assertEqual( properties, [ "/mtl/a/mtlx_surface_shaders/surface.inputs:base" ] )
		self.assertEqual( layer.GetAttributeAtPath( properties[0] ).default, 0.5 )
		self.assertFalse( layer.GetPrimAtPath( "/geo" ) )

		# Composed over the base, the bindings are as authored.

		stage = pxr.Usd.Stage.Open( pxr.Sdf.Layer.CreateAnonymous() )
		stage.GetRootLayer().subLayerPaths = [ str( layerWriter["fileName"].getValue() ), str( basePath ) ]

		def bound( path, purpose = pxr.UsdShade.Tokens.allPurpose ) :
			return pxr.UsdShade.MaterialBindingAPI( stage.GetPrimAtPath( path ) ).ComputeBoundMaterial( purpose )[0].GetPath()

		self.assertEqual( bound( "/geo/group/mesh" ), "/mtl/a" )
		self.assertEqual( bound( "/geo/group/child/mesh" ), "/mtl/b" )
		self.assertEqual( bound( "/geo/full/mesh", pxr.UsdShade.Tokens.full ), "/mtl/a" )
		self.assertAlmostEqual( stage.GetAttributeAtPath( "/mtl/b/surface.inputs:base" ).Get(), 0.2, places = 6 )

	def testRemoveBinding( self ) :

		# Removing a location's material binding must block the binding in the
		# base, as removing an attribute does, rather than leave it to compose
		# through. /geo/a is bound to /mtl/a, and /geo/group to /mtl/a with
		# /geo/group/child bound to /mtl/b.

		def material( name ) :
			return """
			def Material "{name}"
			{{
				token outputs:mtlx:surface.connect = </mtl/{name}/surface.outputs:out>
				def Shader "surface"
				{{
					uniform token info:id = "ND_surface_unlit"
					token outputs:out
				}}
			}}
			""".format( name = name )

		mesh = """def Mesh "mesh"
				{
					int[] faceVertexCounts = [3]
					int[] faceVertexIndices = [0, 1, 2]
					point3f[] points = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
				}"""

		basePath = self.temporaryDirectory() / "bindingBase.usda"
		basePath.write_text( """#usda 1.0
		def Scope "mtl"
		{{
			{a}
			{b}
		}}
		def Xform "geo"
		{{
			def Xform "a" ( prepend apiSchemas = ["MaterialBindingAPI"] )
			{{
				rel material:binding = </mtl/a>
				{mesh}
			}}
			def Xform "group" ( prepend apiSchemas = ["MaterialBindingAPI"] )
			{{
				rel material:binding = </mtl/a>
				def Xform "child" ( prepend apiSchemas = ["MaterialBindingAPI"] )
				{{
					rel material:binding = </mtl/b>
					{mesh}
				}}
			}}
		}}
		""".format( a = material( "a" ), b = material( "b" ), mesh = mesh ) )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( basePath )

		# Unbind /geo/a, and /geo/group/child, which then inherits the binding
		# of /geo/group. The reader puts copies of the networks on every
		# location a binding reaches, so those go too.

		pathFilter = GafferScene.PathFilter()
		pathFilter["paths"].setValue( IECore.StringVectorData( [ "/geo/a", "/geo/a/mesh", "/geo/group/child", "/geo/group/child/mesh" ] ) )
		deleteAttributes = GafferScene.DeleteAttributes()
		deleteAttributes["in"].setInput( reader["out"] )
		deleteAttributes["filter"].setInput( pathFilter["out"] )
		deleteAttributes["names"].setValue( "usd:material:binding mtlx:surface" )

		layerWriter = GafferUSD.USDLayerWriter()
		layerWriter["base"].setInput( reader["out"] )
		layerWriter["layer"].setInput( deleteAttributes["out"] )
		layerWriter["fileName"].setValue( self.temporaryDirectory() / "bindingLayer.usda" )
		layerWriter["task"].execute()

		layer = pxr.Sdf.Layer.FindOrOpen( str( layerWriter["fileName"].getValue() ) )
		for path in ( "/geo/a.material:binding", "/geo/group/child.material:binding" ) :
			relationship = layer.GetRelationshipAtPath( path )
			self.assertTrue( relationship, path )
			self.assertTrue( relationship.targetPathList.isExplicit )
			self.assertEqual( list( relationship.targetPathList.explicitItems ), [] )

		stage = pxr.Usd.Stage.Open( pxr.Sdf.Layer.CreateAnonymous() )
		stage.GetRootLayer().subLayerPaths = [ str( layerWriter["fileName"].getValue() ), str( basePath ) ]

		def bound( path ) :
			return pxr.UsdShade.MaterialBindingAPI( stage.GetPrimAtPath( path ) ).ComputeBoundMaterial()[0].GetPath()

		self.assertEqual( bound( "/geo/a/mesh" ), pxr.Sdf.Path() )
		self.assertEqual( bound( "/geo/group/child/mesh" ), "/mtl/a" )

	def testMovedLocationsWithoutNoise( self ) :

		# Moving locations makes new prims in the layer. They hold what the
		# locations hold, but not identity transforms, nor transforms on
		# Scopes and Materials, which aren't Xformable, nor a `__materials`
		# collection listing Materials, which are in that set by their type.

		basePath = self.temporaryDirectory() / "movedBase.usda"
		basePath.write_text( """#usda 1.0
		def Xform "asset"
		{
			def Xform "geo"
			{
				def Sphere "ball" ( prepend apiSchemas = ["MaterialBindingAPI"] )
				{
					rel material:binding = </asset/mtl/red>
				}
				def Sphere "ball2"
				{
				}
			}
			def Scope "mtl"
			{
				def Material "red"
				{
					token outputs:mtlx:surface.connect = </asset/mtl/red/surface.outputs:out>
					def Shader "surface"
					{
						uniform token info:id = "ND_surface_unlit"
						token outputs:out
					}
				}
			}
		}
		""" )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( basePath )

		pathFilter = GafferScene.PathFilter()
		pathFilter["paths"].setValue( IECore.StringVectorData( [ "/asset/geo/ball2", "/asset/mtl" ] ) )
		rename = GafferScene.Rename()
		rename["in"].setInput( reader["out"] )
		rename["filter"].setInput( pathFilter["out"] )
		rename["name"].setValue( "renamed" )

		layerWriter = GafferUSD.USDLayerWriter()
		layerWriter["base"].setInput( reader["out"] )
		layerWriter["layer"].setInput( rename["out"] )
		layerWriter["fileName"].setValue( self.temporaryDirectory() / "movedLayer.usda" )
		with IECore.CapturingMessageHandler() :
			layerWriter["task"].execute()

		layer = pxr.Sdf.Layer.FindOrOpen( str( layerWriter["fileName"].getValue() ) )
		self.assertTrue( layer.GetPrimAtPath( "/asset/geo/renamed" ) )
		self.assertFalse( layer.GetAttributeAtPath( "/asset/geo/renamed.xformOp:transform" ) )
		self.assertFalse( layer.GetAttributeAtPath( "/asset/geo/renamed.xformOpOrder" ) )
		for path in ( "/asset/renamed", "/asset/renamed/red" ) :
			self.assertTrue( layer.GetPrimAtPath( path ), path )
			for name in ( "xformOp:transform", "xformOpOrder" ) :
				self.assertFalse( layer.GetAttributeAtPath( path + "." + name ), path + "." + name )
		self.assertEqual(
			[ p.name for p in layer.GetPrimAtPath( "/asset" ).properties ], []
		)

		stage = pxr.Usd.Stage.Open( pxr.Sdf.Layer.CreateAnonymous() )
		stage.GetRootLayer().subLayerPaths = [ str( layerWriter["fileName"].getValue() ), str( basePath ) ]
		material = pxr.UsdShade.Material( stage.GetPrimAtPath( "/asset/renamed/red" ) )
		self.assertTrue( material )
		self.assertEqual( material.GetOutput( "mtlx:surface" ).GetConnectedSource()[0].GetPath(), "/asset/renamed/red/mtlx_surface_shaders/surface" )
		self.assertFalse( stage.GetPrimAtPath( "/asset/mtl" ).IsActive() )

	def testMovedLocationKeepsTransform( self ) :

		# A location that is moved with a transform keeps it.

		basePath = self.temporaryDirectory() / "movedTransformBase.usda"
		basePath.write_text( """#usda 1.0
		def Xform "asset"
		{
			def Sphere "ball"
			{
				double3 xformOp:translate = (1, 0, 0)
				uniform token[] xformOpOrder = ["xformOp:translate"]
			}
		}
		""" )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( basePath )
		pathFilter = GafferScene.PathFilter()
		pathFilter["paths"].setValue( IECore.StringVectorData( [ "/asset/ball" ] ) )
		rename = GafferScene.Rename()
		rename["in"].setInput( reader["out"] )
		rename["filter"].setInput( pathFilter["out"] )
		rename["name"].setValue( "renamed" )

		layerFileName, compositionFileName = self.__writeLayerAndComposition( reader["out"], rename["out"] )
		stage = pxr.Usd.Stage.Open( str( compositionFileName ) )
		xformable = pxr.UsdGeom.Xformable( stage.GetPrimAtPath( "/asset/renamed" ) )
		# SceneWriter writes time samples.
		self.assertEqual( xformable.ComputeLocalToWorldTransform( pxr.Usd.TimeCode.EarliestTime() ).ExtractTranslation(), pxr.Gf.Vec3d( 1, 0, 0 ) )
		self.assertTrue( pxr.Sdf.Layer.FindOrOpen( str( layerFileName ) ).GetAttributeAtPath( "/asset/renamed.xformOp:transform" ) )

	def testIdenticalNamesInDifferentGroups( self ) :

		# /plane  <- modified in layer
		# /group
		#   /plane  <- identical

		plane = GafferScene.Plane()

		group = GafferScene.Group()
		group["in"][0].setInput( plane["out"] )

		parent = GafferScene.Parent()
		parent["in"].setInput( plane["out"] )
		parent["children"][0].setInput( group["out"] )
		parent["parent"].setValue( "/" )

		pathFilter = GafferScene.PathFilter()
		pathFilter["paths"].setValue( IECore.StringVectorData( [ "/plane" ] ) )

		primitiveVariables = GafferScene.PrimitiveVariables()
		primitiveVariables["in"].setInput( parent["out"] )
		primitiveVariables["filter"].setInput( pathFilter["out"] )
		primitiveVariables["primitiveVariables"].addChild( Gaffer.NameValuePlug( "a", 10 ) )

		layerFileName, compositionFileName = self.__writeLayerAndComposition( parent["out"], primitiveVariables["out"] )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( compositionFileName )
		self.assertScenesEqual( primitiveVariables["out"], reader["out"], checks = self.allSceneChecks - { "sets" } )
