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

import glob
import json
import struct
import tempfile
import os
import math
import re
import pathlib
import time
import unittest

import imath
import MaterialX

import IECore
import IECoreScene
import IECoreImage

import GafferTest
import GafferScene

import IECoreMoonRay
import IECoreMoonRayTest

class RendererTest( GafferTest.TestCase ) :

	def __renderer( self, renderType, fileName ) :

		return GafferScene.Private.IECoreScenePreview.Renderer.create(
			"MoonRay", renderType, str( fileName )
		)

	def __addScene( self, renderer, imageFileName ) :

		renderer.output( "beauty", IECoreScene.Output( str( imageFileName ), "exr", "rgba", {} ) )
		renderer.option( "camera", IECore.StringData( "/camera" ) )
		renderer.option( "moonray:pixel_samples", IECore.IntData( 2 ) )

		camera = IECoreScene.Camera()
		camera.setProjection( "perspective" )
		camera.setFocalLength( 35 )
		camera.setAperture( imath.V2f( 36, 24 ) )
		camera.setResolution( imath.V2i( 64, 48 ) )
		camera.setClippingPlanes( imath.V2f( 0.1, 100 ) )
		renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) ).transform(
			imath.M44f().translate( imath.V3f( 0, 0, 5 ) )
		)

		material = IECoreScene.ShaderNetwork(
			shaders = { "m" : IECoreScene.Shader( "DwaBaseMaterial", "moonray:surface", { "albedo" : imath.Color3f( 1, 0, 0 ) } ) },
			output = ( "m", "out" )
		)
		renderer.object(
			"/sphere", IECoreScene.SpherePrimitive( 1 ),
			renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material, "moonray:visible_shadow" : IECore.BoolData( False ) } ) )
		)

		light = IECoreScene.ShaderNetwork(
			shaders = { "l" : IECoreScene.Shader( "EnvLight", "moonray:light", { "intensity" : 0.5 } ) },
			output = ( "l", "out" )
		)
		renderer.light( "/light", None, renderer.attributes( IECore.CompoundObject( { "moonray:light" : light } ) ) )

	@staticmethod
	def __quoted( path ) :

		# As `.rdla` files write it, with Windows' backslashes escaped.
		return '"{}"'.format( str( path ).replace( "\\", "\\\\" ) )

	@staticmethod
	def __block( rdla, objectName ) :

		start = rdla.index( '("{}") {{'.format( objectName ) )
		return rdla[start:rdla.index( "\n}", start )]

	@classmethod
	def __prototype( cls, rdla, name ) :

		# The name of the geometry instanced by "geometry:<name>".
		return re.search( r'\["references"\] = \{ \w+\("(prototype:[0-9a-f]+)"\)', cls.__block( rdla, "geometry:" + name ) ).group( 1 )

	def testSceneDescription( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		self.__addScene( renderer, self.temporaryDirectory() / "test.exr" )

		mesh = IECoreScene.MeshPrimitive.createPlane( imath.Box2f( imath.V2f( -1 ), imath.V2f( 1 ) ) )
		renderer.object( "/plane", mesh, renderer.attributes( IECore.CompoundObject() ) )

		curves = IECoreScene.CurvesPrimitive( IECore.IntVectorData( [ 4 ] ), IECore.CubicBasisf.bSpline(), False, IECore.V3fVectorData( [ imath.V3f( x ) for x in range( 4 ) ] ) )
		renderer.object( "/curves", curves, renderer.attributes( IECore.CompoundObject() ) )

		points = IECoreScene.PointsPrimitive( IECore.V3fVectorData( [ imath.V3f( x ) for x in range( 3 ) ] ) )
		renderer.object( "/points", points, renderer.attributes( IECore.CompoundObject() ) )

		renderer.render()
		del renderer

		rdla = fileName.read_text()
		for expected in [
			'PerspectiveCamera("camera:/camera")',
			'SphereGeometry("geometry:/sphere")',
			'RdlInstancerGeometry("geometry:/plane")',
			'RdlInstancerGeometry("geometry:/curves")',
			'RdlInstancerGeometry("geometry:/points")',
			'EnvLight("light:/light")',
			'["image_width"] = 64',
			'["image_height"] = 48',
			'["pixel_samples"] = 2',
			'["curve_type"] = "bspline"',
			'["visible_shadow"] = false',
			'["is_subd"] = false',
			'["result"] = "alpha"',
		] :
			self.assertIn( expected, rdla )

		# The material is assigned to the sphere, the default material to the rest.
		self.assertRegex( rdla, r'SphereGeometry\("geometry:/sphere"\), "", DwaBaseMaterial\("shader:[0-9a-f]+/m"\)' )
		# Meshes, curves and points are instanced.
		for name, className in [ ( "/plane", "RdlMeshGeometry" ), ( "/curves", "RdlCurveGeometry" ), ( "/points", "RdlPointGeometry" ) ] :
			self.assertIn( '{}("{}")'.format( className, self.__prototype( rdla, name ) ), rdla )
		self.assertIn( 'RdlMeshGeometry("{}"), "", DwaBaseMaterial("__defaultMaterial")'.format( self.__prototype( rdla, "/plane" ) ), rdla )
		# 36mm aperture with a 35mm lens, expressed with MoonRay's fixed 50mm focal length.
		self.assertRegex( rdla, r'\["film_width_aperture"\] = 51\.428' )

	def testCurvesUV( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		# One `uv` per curve, as groomed hair has, and one per vertex.
		for name, interpolation, uvs in [
			( "uniform", IECoreScene.PrimitiveVariable.Interpolation.Uniform, [ imath.V2f( 0.25, 0.5 ), imath.V2f( 0.75, 0.5 ) ] ),
			( "vertex", IECoreScene.PrimitiveVariable.Interpolation.Vertex, [ imath.V2f( x * 0.1 ) for x in range( 4 ) ] ),
		] :
			curves = IECoreScene.CurvesPrimitive( IECore.IntVectorData( [ 2, 2 ] ), IECore.CubicBasisf.linear(), False, IECore.V3fVectorData( [ imath.V3f( x ) for x in range( 4 ) ] ) )
			curves["uv"] = IECoreScene.PrimitiveVariable( interpolation, IECore.V2fVectorData( uvs ) )
			renderer.object( "/" + name, curves, renderer.attributes( IECore.CompoundObject() ) )

		renderer.render()
		del renderer

		# The uv goes to MoonRay as "surface_st", the uv of the surface hair grows
		# from : as "uv_list" it would replace the curves' own st, from which
		# MoonRay's hair material works out where rays cross the hair.

		rdla = fileName.read_text()
		self.assertNotIn( "uv_list", rdla )
		userData = lambda name : self.__block( rdla, "primvar:{}:surface_st".format( self.__prototype( rdla, "/" + name ) ) )
		self.assertIn( '["vec2f_key"] = "surface_st"', userData( "uniform" ) )
		self.assertIn( '["vec2f_values_0"] = { Vec2(0.25, 0.5), Vec2(0.75, 0.5)}', userData( "uniform" ) )
		self.assertIn( '["rate"] = "uniform"', userData( "uniform" ) )
		self.assertRegex( userData( "vertex" ), r'\["vec2f_values_0"\] = \{ Vec2\(0, 0\), Vec2\(0\.1[0-9]*, 0\.1[0-9]*\), Vec2\(0\.2[0-9]*, 0\.2[0-9]*\), Vec2\(0\.3[0-9]*, 0\.3[0-9]*\)\}' )
		self.assertIn( '["rate"] = "vertex"', userData( "vertex" ) )

	def testConnectedParameterValues( self ) :

		# MoonRay multiplies a bound Float or Rgb by its value, so a
		# connection must replace the value with one.

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		material = IECoreScene.ShaderNetwork(
			shaders = {
				"m" : IECoreScene.Shader( "DwaBaseMaterial", "moonray:surface", { "albedo" : imath.Color3f( 0 ), "roughness" : 0.0 } ),
				"c" : IECoreScene.Shader( "CheckerboardMap", "moonray:shader" ),
			},
			connections = [
				( ( "c", "" ), ( "m", "albedo" ) ),
				( ( "c", "" ), ( "m", "roughness" ) ),
			],
			output = ( "m", "out" )
		)
		renderer.object(
			"/sphere", IECoreScene.SpherePrimitive( 1 ),
			renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material } ) )
		)
		renderer.render()
		del renderer

		rdla = fileName.read_text()
		self.assertRegex( rdla, r'\["albedo"\] = bind\(CheckerboardMap\("shader:[0-9a-f]+/c"\), Rgb\(1, 1, 1\)\)' )
		self.assertRegex( rdla, r'\["roughness"\] = bind\(CheckerboardMap\("shader:[0-9a-f]+/c"\), 1\)' )

	def testComponentConnections( self ) :

		# A connection from one channel of a map (Gaffer's `out.r` for a colour
		# into a float) goes through an RgbToFloatMap that picks the channel,
		# rather than MoonRay's average of the three. One per source and channel.

		fileName = self.temporaryDirectory() / "test.rdla"
		messageHandler = IECore.CapturingMessageHandler()
		renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
			"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, str( fileName ), messageHandler
		)

		material = IECoreScene.ShaderNetwork(
			shaders = {
				"layer" : IECoreScene.Shader( "DwaLayerMaterial", "moonray:surface" ),
				"a" : IECoreScene.Shader( "DwaBaseMaterial", "moonray:surface", { "roughness" : 0.5 } ),
				"b" : IECoreScene.Shader( "DwaBaseMaterial", "moonray:surface" ),
				"c" : IECoreScene.Shader( "CheckerboardMap", "moonray:shader" ),
			},
			connections = [
				( ( "a", "out" ), ( "layer", "material_A" ) ),
				( ( "b", "out" ), ( "layer", "material_B" ) ),
				( ( "c", "out.g" ), ( "layer", "mask" ) ),
				( ( "c", "out.g" ), ( "a", "roughness" ) ),
				( ( "c", "out.b" ), ( "b", "metallic" ) ),
				( ( "c", "out" ), ( "b", "albedo" ) ),
			],
			output = ( "layer", "out" )
		)
		renderer.object(
			"/sphere", IECoreScene.SpherePrimitive( 1 ),
			renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material } ) )
		)
		renderer.render()
		del renderer

		self.assertEqual( [ m.message for m in messageHandler.messages if m.level <= IECore.Msg.Level.Warning ], [] )
		rdla = fileName.read_text()
		self.assertEqual( len( re.findall( r'^RgbToFloatMap\(', rdla, re.M ) ), 2 )
		green = re.search( r'RgbToFloatMap\("(shader:[0-9a-f]+/c\.out\.g)"\) \{(.*?)\n\}', rdla, re.S )
		blue = re.search( r'RgbToFloatMap\("(shader:[0-9a-f]+/c\.out\.b)"\) \{(.*?)\n\}', rdla, re.S )
		for match, mode in [ ( green, "g" ), ( blue, "b" ) ] :
			self.assertRegex( match.group( 2 ), r'\["input"\] = bind\(CheckerboardMap\("shader:[0-9a-f]+/c"\), Rgb\(1, 1, 1\)\)' )
			self.assertIn( '["mode"] = "{}"'.format( mode ), match.group( 2 ) )
		self.assertIn( '["mask"] = bind(RgbToFloatMap("{}"), 1)'.format( green.group( 1 ) ), rdla )
		self.assertIn( '["roughness"] = bind(RgbToFloatMap("{}"), 1)'.format( green.group( 1 ) ), rdla )
		self.assertIn( '["metallic"] = bind(RgbToFloatMap("{}"), 1)'.format( blue.group( 1 ) ), rdla )
		# A whole output is bound as it is.
		self.assertRegex( rdla, r'\["albedo"\] = bind\(CheckerboardMap\("shader:[0-9a-f]+/c"\), Rgb\(1, 1, 1\)\)' )

	def testMaterialXSurface( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		material = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader(
					"ND_standard_surface_surfaceshader", "surface",
					{ "base" : 0.5, "specular_roughness" : 0.3, "coat" : 0.0, "emission" : 0.0 }
				),
				"image" : IECoreScene.Shader(
					"ND_image_color3", "shader",
					{ "file" : "albedo.png", "file_colorspace" : IECore.InternedStringData( "srgb_texture" ) }
				),
				"normalImage" : IECoreScene.Shader( "ND_image_vector3", "shader", { "file" : "normal.png" } ),
				"normalMap" : IECoreScene.Shader( "ND_normalmap_float", "shader" ),
			},
			connections = [
				( ( "image", "out" ), ( "surface", "base_color" ) ),
				( ( "normalImage", "out" ), ( "normalMap", "in" ) ),
				( ( "normalMap", "out" ), ( "surface", "normal" ) ),
			],
			output = ( "surface", "out" )
		)
		renderer.object(
			"/sphere", IECoreScene.SpherePrimitive( 1 ),
			renderer.attributes( IECore.CompoundObject( { "mtlx:surface" : material } ) )
		)
		renderer.render()
		del renderer

		rdla = fileName.read_text()
		self.assertRegex( rdla, r'SphereGeometry\("geometry:/sphere"\), "", DwaBaseMaterial\("shader:[0-9a-f]+/surface"\)' )
		# base * base_color, with base_color connected, needs a multiply.
		self.assertRegex( rdla, r'\["albedo"\] = bind\(ND_multiply_color3FA\("shader:[0-9a-f]+/surface.albedo"\), Rgb\(1, 1, 1\)\)' )
		self.assertRegex( rdla, r'ND_multiply_color3FA\("shader:[0-9a-f]+/surface.albedo"\) \{[^}]*\["in1"\] = bind\(ND_image_color3\("shader:[0-9a-f]+/image"\)' )
		self.assertRegex( rdla, r'ND_multiply_color3FA\("shader:[0-9a-f]+/surface.albedo"\) \{[^}]*\["in2"\] = 0.5,' )
		self.assertRegex( rdla, r'\["roughness"\] = 0.3' )
		self.assertNotIn( '"show_clearcoat"] = true', rdla )
		# The authored colour space decodes sRGB; non-colour images are never decoded.
		self.assertRegex( rdla, r'ND_image_color3\("shader:[0-9a-f]+/image"\) \{\s*\["gamma"\] = "on"' )
		self.assertRegex( rdla, r'ND_image_vector3\("shader:[0-9a-f]+/normalImage"\) \{\s*\["gamma"\] = "off"' )
		self.assertNotIn( "file_colorspace", rdla )
		# MaterialX normals are vectors; DwaBaseMaterial takes a NormalMap.
		self.assertRegex( rdla, r'\["input_normal"\] = RgbToNormalMap\("shader:[0-9a-f]+/surface.input_normal"\)' )
		self.assertRegex( rdla, r'\["input"\] = bind\(ND_normalmap_float\("shader:[0-9a-f]+/normalMap"\)' )

	def testMaterialXTransparentShadows( self ) :

		# Shadow rays see a transmissive surface through its presence, as Arnold's
		# and RenderMan's do : a RaySwitchMaterial gives them a material whose
		# presence is one minus the transmittance.

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		def surface( parameters ) :
			return IECoreScene.ShaderNetwork(
				shaders = { "surface" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface", parameters ) },
				output = ( "surface", "out" )
			)

		image = IECoreScene.Shader( "ND_image_float", "shader", { "file" : "mask.png" } )
		textured = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface", { "transmission" : 0.5 } ),
				"image" : image,
			},
			connections = [ ( ( "image", "out" ), ( "surface", "opacity" ) ) ],
			output = ( "surface", "out" )
		)

		for name, material in {
			"glass" : surface( { "transmission" : 1.0, "opacity" : imath.Color3f( 0.5 ) } ),
			"tinted" : surface( { "transmission" : 0.5, "transmission_color" : imath.Color3f( 1, 0, 0 ) } ),
			"metal" : surface( { "transmission" : 1.0, "metalness" : 1.0 } ),
			"opaque" : surface( { "base" : 0.8 } ),
			"textured" : textured,
		}.items() :
			renderer.object(
				"/" + name, IECoreScene.SpherePrimitive( 1 ),
				renderer.attributes( IECore.CompoundObject( { "mtlx:surface" : material } ) )
			)

		renderer.render()
		del renderer

		rdla = fileName.read_text()

		def assignment( name ) :
			return re.search( r'SphereGeometry\("geometry:/{}"\), "", (\w+)\("(shader:[0-9a-f]+)/'.format( name ), rdla ).groups()

		def block( objectName ) :
			start = rdla.index( '("{}") {{'.format( objectName ) )
			return rdla[start:rdla.index( "\n}", start )]

		# Surfaces that can't transmit are left as they are.
		self.assertEqual( assignment( "opaque" )[0], "DwaBaseMaterial" )
		self.assertEqual( assignment( "metal" )[0], "DwaBaseMaterial" )

		for name, presence in { "glass" : 0.0, "tinted" : 1.0 - 0.5 * 0.2126 } .items() :
			className, prefix = assignment( name )
			self.assertEqual( className, "RaySwitchMaterial" )
			switch = block( prefix + "/shadowSwitch" )
			self.assertIn( '["camera_ray_material"] = DwaBaseMaterial("{}/surface")'.format( prefix ), switch )
			# Indirect rays see a copy whose transmission lobes take no direct
			# light : the shadow rays of the vertex before have counted it. The
			# light set is direct only, so the rest of the path keeps its lights.
			for ray in ( "indirect_mirror_ray_material", "indirect_glossy_ray_material", "indirect_diffuse_ray_material" ) :
				self.assertIn( '["{}"] = DwaBaseMaterial("{}/surfaceIndirect")'.format( ray, prefix ), switch )
			indirect = block( prefix + "/surfaceIndirect" )
			self.assertIn( '["transmission_lightset"] = LightSet("{}/noDirectLights")'.format( prefix ), indirect )
			self.assertEqual(
				re.sub( r'\s*\["transmission_lightset"\].*', "", indirect.split( "{", 1 )[1] ),
				block( prefix + "/surface" ).split( "{", 1 )[1]
			)
			self.assertEqual( block( prefix + "/noDirectLights" ).split( "{", 1 )[1].strip(), '["direct_only"] = true,' )
			self.assertIn( '["default_material"] = DwaBaseMaterial("{}/shadowMaterial")'.format( prefix ), switch )
			shadow = block( prefix + "/shadowMaterial" )
			if presence == 0.0 :
				# Presence 0.5, times no transmittance at all.
				self.assertIn( '["presence"] = 0,', shadow )
			else :
				value = float( re.search( r'\["presence"\] = ([0-9.e-]+)', shadow ).group( 1 ) )
				self.assertAlmostEqual( value, presence, places = 5 )

		# A connected presence is multiplied by one minus the transmittance.
		className, prefix = assignment( "textured" )
		self.assertEqual( className, "RaySwitchMaterial" )
		self.assertRegex( block( prefix + "/shadowMaterial" ), r'\["presence"\] = bind\(ND_multiply_float\("{}/shadowMultiply"\), 1\)'.format( prefix ) )
		multiply = block( prefix + "/shadowMultiply" )
		self.assertIn( '["in1"] = bind(ND_image_float("{}/image"), 1)'.format( prefix ), multiply )
		self.assertIn( '["in2"] = 0.5', multiply )

		# Shadow rays only see presence when presence shadows are on.
		self.assertIn( '["enable_presence_shadows"] = true', rdla )

	def testMaterialXCurvesImages( self ) :

		# Curves' uv goes to MoonRay as "surface_st" (see `testCurvesUV`), so
		# curves get their own material, whose default texture coordinates read
		# it : images become ImageMaps with MoonRay's "hair surface" coordinates
		# (point sampled, as MoonRay filters textures on curves over their
		# parametrisation), texcoord nodes and inputs that default to the
		# texture coordinates read it as a primitive attribute. Other geometry
		# keeps the MaterialX nodes.

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		material = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface" ),
				"texcoord" : IECoreScene.Shader( "ND_texcoord_vector2", "shader" ),
				"image" : IECoreScene.Shader(
					"ND_image_color3", "shader",
					{ "file" : "albedo.png", "file_colorspace" : IECore.InternedStringData( "srgb_texture" ), "uaddressmode" : "clamp", "vaddressmode" : "clamp" }
				),
				"roughness" : IECoreScene.Shader( "ND_image_float", "shader", { "file" : "roughness.png" } ),
				"texcoord1" : IECoreScene.Shader( "ND_texcoord_vector2", "shader", { "index" : 1 } ),
				"ramp" : IECoreScene.Shader( "ND_ramplr_float", "shader" ),
				"texcoordForCoat" : IECoreScene.Shader( "ND_texcoord_vector2", "shader" ),
				"extract" : IECoreScene.Shader( "ND_extract_vector2", "shader", { "index" : 1 } ),
			},
			connections = [
				( ( "texcoord", "out" ), ( "image", "texcoord" ) ),
				( ( "image", "out" ), ( "surface", "base_color" ) ),
				( ( "roughness", "out" ), ( "surface", "specular_roughness" ) ),
				# An image looked up with other texture coordinates is left as it is.
				( ( "texcoord1", "out" ), ( "roughness", "texcoord" ) ),
				( ( "ramp", "out" ), ( "surface", "specular" ) ),
				( ( "texcoordForCoat", "out" ), ( "extract", "in" ) ),
				( ( "extract", "out" ), ( "surface", "coat" ) ),
			],
			output = ( "surface", "out" )
		)
		plain = IECoreScene.ShaderNetwork(
			shaders = { "surface" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface", { "base" : 0.5 } ) },
			output = ( "surface", "out" )
		)

		curves = IECoreScene.CurvesPrimitive( IECore.IntVectorData( [ 2 ] ), IECore.CubicBasisf.linear(), False, IECore.V3fVectorData( [ imath.V3f( 0 ), imath.V3f( 0, 1, 0 ) ] ) )
		for name, primitive, network in (
			( "sphere", IECoreScene.SpherePrimitive( 1 ), material ),
			( "curves", curves, material ),
			( "plainCurves", curves, plain ),
		) :
			renderer.object( "/" + name, primitive, renderer.attributes( IECore.CompoundObject( { "mtlx:surface" : network } ) ) )

		renderer.render()
		del renderer

		rdla = fileName.read_text()

		def assignment( name ) :
			return re.search( r'Geometry\("geometry:/{}"\), "", DwaBaseMaterial\("(shader:[0-9a-f]+)/surface"\)'.format( name ), rdla ).group( 1 )

		def block( objectName ) :
			start = rdla.index( '("{}") {{'.format( objectName ) )
			return rdla[start:rdla.index( "\n}", start )]

		sphere = assignment( "sphere" )
		curvesPrefix = assignment( "curves" )
		self.assertNotEqual( sphere, curvesPrefix )
		self.assertIn( 'ND_image_color3("{}/image")'.format( sphere ), rdla )
		self.assertIn( 'ND_image_float("{}/roughness")'.format( sphere ), rdla )

		image = block( curvesPrefix + "/image" )
		self.assertTrue( rdla[:rdla.index( '("{}/image") {{'.format( curvesPrefix ) )].endswith( "ImageMap" ) )
		self.assertIn( '["texture"] = "albedo.png"', image )
		self.assertIn( '["gamma"] = "on"', image )
		self.assertIn( '["texture_coordinates"] = "hair surface"', image )
		self.assertIn( '["wrap_around"] = false', image )
		self.assertIn( 'ND_image_float("{}/roughness")'.format( curvesPrefix ), rdla )
		self.assertIn( 'ND_texcoord_vector2("{}/texcoord1")'.format( curvesPrefix ), rdla )

		surfaceST = r'bind\(ND_geompropvalue_vector2\("{}/[\w.]+"\)'.format( curvesPrefix )
		self.assertRegex( block( curvesPrefix + "/ramp" ), r'\["texcoord"\] = ' + surfaceST )
		self.assertIn( '["geomprop"] = "surface_st"', block( curvesPrefix + "/texcoordForCoat" ) )
		self.assertTrue( rdla[:rdla.index( '("{}/texcoordForCoat") {{'.format( curvesPrefix ) )].endswith( "ND_geompropvalue_vector2" ) )
		self.assertNotIn( "texcoord", block( sphere + "/ramp" ) )
		self.assertIn( 'ND_texcoord_vector2("{}/texcoordForCoat")'.format( sphere ), rdla )

		# Without images, curves share the material.
		self.assertEqual( rdla.count( 'Geometry("geometry:/plainCurves"), "", DwaBaseMaterial("{}/surface")'.format( assignment( "plainCurves" ) ) ), 1 )
		self.assertEqual( rdla.count( "DwaBaseMaterial(\"" + assignment( "plainCurves" ) + "/surface\") {" ), 1 )

	def testMaterialXSeparate( self ) :

		# MoonRay has no `separate` classes : each output becomes an `extract`.

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		material = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader( "ND_open_pbr_surface_surfaceshader", "surface" ),
				"separate" : IECoreScene.Shader( "ND_separate3_color3", "shader", { "in" : imath.Color3f( 0.1, 0.2, 0.3 ) } ),
				"combine" : IECoreScene.Shader( "ND_combine3_color3", "shader" ),
			},
			connections = [
				( ( "separate", "outb" ), ( "combine", "in1" ) ),
				( ( "separate", "outr" ), ( "combine", "in3" ) ),
				( ( "combine", "out" ), ( "surface", "base_color" ) ),
			],
			output = ( "surface", "out" )
		)
		renderer.object(
			"/sphere", IECoreScene.SpherePrimitive( 1 ),
			renderer.attributes( IECore.CompoundObject( { "mtlx:surface" : material } ) )
		)
		renderer.render()
		del renderer

		rdla = fileName.read_text()
		self.assertRegex( rdla, r'\["in1"\] = bind\(ND_extract_color3\("shader:[0-9a-f]+/separate.outb"\)' )
		self.assertRegex( rdla, r'\["in3"\] = bind\(ND_extract_color3\("shader:[0-9a-f]+/separate.outr"\)' )
		self.assertRegex( rdla, r'ND_extract_color3\("shader:[0-9a-f]+/separate.outb"\) \{[^}]*\["index"\] = 2' )
		self.assertRegex( rdla, r'ND_extract_color3\("shader:[0-9a-f]+/separate.outr"\) \{[^}]*\["in"\] = Rgb\(0.1000.*, 0.2000.*, 0.3000.*\)' )
		self.assertNotIn( "separate3", rdla )

	@unittest.skipIf( MaterialX.getVersionIntegers() < ( 1, 39, 5 ), "MaterialX before 1.39.5 has the old ramp order" )
	def testMaterialXTopBottomRamps( self ) :

		# MaterialX 1.39.5 put the top values of `ramptb`, `splittb` and `ramp4`
		# at the top; MoonRay's classes keep the old order, so the top and
		# bottom inputs are swapped, values and connections alike.

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		material = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader( "ND_open_pbr_surface_surfaceshader", "surface" ),
				"ramptb" : IECoreScene.Shader( "ND_ramptb_color3", "shader", { "valuet" : imath.Color3f( 1, 0, 0 ), "valueb" : imath.Color3f( 0, 0, 1 ) } ),
				"constant" : IECoreScene.Shader( "ND_constant_color3", "shader", { "value" : imath.Color3f( 0, 1, 0 ) } ),
				"splittb" : IECoreScene.Shader( "ND_splittb_color3", "shader", { "valueb" : imath.Color3f( 0.25 ), "center" : 0.3 } ),
				"ramp4" : IECoreScene.Shader(
					"ND_ramp4_color3", "shader",
					{
						"valuetl" : imath.Color3f( 0.1 ), "valuetr" : imath.Color3f( 0.2 ),
						"valuebl" : imath.Color3f( 0.3 ), "valuebr" : imath.Color3f( 0.4 ),
					}
				),
				"multiply1" : IECoreScene.Shader( "ND_multiply_color3", "shader" ),
				"multiply2" : IECoreScene.Shader( "ND_multiply_color3", "shader" ),
			},
			connections = [
				( ( "constant", "out" ), ( "splittb", "valuet" ) ),
				( ( "ramptb", "out" ), ( "multiply1", "in1" ) ),
				( ( "splittb", "out" ), ( "multiply1", "in2" ) ),
				( ( "multiply1", "out" ), ( "multiply2", "in1" ) ),
				( ( "ramp4", "out" ), ( "multiply2", "in2" ) ),
				( ( "multiply2", "out" ), ( "surface", "base_color" ) ),
			],
			output = ( "surface", "out" )
		)
		renderer.object(
			"/sphere", IECoreScene.SpherePrimitive( 1 ),
			renderer.attributes( IECore.CompoundObject( { "mtlx:surface" : material } ) )
		)
		renderer.render()
		del renderer

		rdla = fileName.read_text()

		def block( className, handle ) :
			m = re.search( r'^{}\("[^"]*/{}"\) \{{[^}}]*\}}'.format( className, handle ), rdla, re.MULTILINE )
			self.assertIsNotNone( m, className )
			return m.group( 0 )

		def grey( value ) :
			return r'Rgb\({0}\d*, {0}\d*, {0}\d*\)'.format( re.escape( value ) )

		ramptb = block( "ND_ramptb_color3", "ramptb" )
		self.assertRegex( ramptb, r'\["valuet"\] = Rgb\(0, 0, 1\)' )
		self.assertRegex( ramptb, r'\["valueb"\] = Rgb\(1, 0, 0\)' )

		splittb = block( "ND_splittb_color3", "splittb" )
		self.assertRegex( splittb, r'\["valuet"\] = ' + grey( "0.25" ) )
		self.assertRegex( splittb, r'\["valueb"\] = bind\(ND_constant_color3\("[^"]*/constant"\)' )
		self.assertRegex( splittb, r'\["center"\] = 0.3' )

		ramp4 = block( "ND_ramp4_color3", "ramp4" )
		self.assertRegex( ramp4, r'\["valuetl"\] = ' + grey( "0.3" ) )
		self.assertRegex( ramp4, r'\["valuetr"\] = ' + grey( "0.4" ) )
		self.assertRegex( ramp4, r'\["valuebl"\] = ' + grey( "0.1" ) )
		self.assertRegex( ramp4, r'\["valuebr"\] = ' + grey( "0.2" ) )

	def testUSDPreviewSurfaceDisplacement( self ) :

		# Gaffer gives a UsdPreviewSurface's `displacement` output the whole
		# network as a `displacement` attribute : it becomes a NormalDisplacement
		# of the surface's `displacement` input, and the surface goes.

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		def surface( **parameters ) :
			return IECoreScene.Shader( "UsdPreviewSurface", "surface", parameters )

		networks = {
			"constant" : IECoreScene.ShaderNetwork(
				shaders = { "s" : surface( displacement = 0.25, diffuseColor = imath.Color3f( 1, 0, 0 ) ) },
				output = ( "s", "displacement" )
			),
			"texture" : IECoreScene.ShaderNetwork(
				shaders = {
					"s" : surface(),
					"tex" : IECoreScene.Shader( "UsdUVTexture", "shader", { "file" : "height.exr" } ),
					"color" : IECoreScene.Shader( "UsdUVTexture", "shader", { "file" : "color.exr" } ),
					"st" : IECoreScene.Shader( "UsdPrimvarReader_float2", "shader", { "varname" : "uv" } ),
				},
				connections = [
					( ( "st", "result" ), ( "tex", "st" ) ),
					( ( "tex", "r" ), ( "s", "displacement" ) ),
					( ( "color", "rgb" ), ( "s", "diffuseColor" ) ),
				],
				output = ( "s", "displacement" )
			),
			# No displacement : none.
			"none" : IECoreScene.ShaderNetwork(
				shaders = { "s" : surface( diffuseColor = imath.Color3f( 1, 0, 0 ) ) },
				output = ( "s", "displacement" )
			),
		}

		mesh = IECoreScene.MeshPrimitive.createPlane( imath.Box2f( imath.V2f( -1 ), imath.V2f( 1 ) ) )
		with IECore.CapturingMessageHandler() as mh :
			for name, network in networks.items() :
				renderer.object(
					"/" + name, mesh,
					renderer.attributes( IECore.CompoundObject( { "displacement" : network } ) )
				)
			renderer.render()
			del renderer
		self.assertEqual( [ m.message for m in mh.messages if m.level <= IECore.Msg.Level.Warning ], [] )

		rdla = fileName.read_text()
		displacements = re.findall( r'^NormalDisplacement\("[^"]*"\) \{[^}]*\}', rdla, re.MULTILINE )
		self.assertEqual( len( displacements ), 2 )
		self.assertTrue( any( '["height"] = 0.25' in d for d in displacements ) )
		self.assertTrue( any( re.search( r'\["height"\] = bind\(UsdUVTexture\("[^"]*/tex"\)', d ) for d in displacements ) )
		self.assertNotIn( "UsdPreviewSurface(", rdla )
		self.assertNotIn( "color.exr", rdla )
		# Gaffer's `uv` is MoonRay's `st`.
		self.assertRegex( rdla, r'UsdPrimvarReader_float2\("[^"]*/st"\) \{\s*\["varname"\] = "st"' )

	def testMaterialXDisplacement( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		networks = {
			"constant" : IECoreScene.ShaderNetwork(
				shaders = { "d" : IECoreScene.Shader( "ND_displacement_float", "displacement", { "displacement" : 0.25, "scale" : 2.0 } ) },
				output = ( "d", "out" )
			),
			"connected" : IECoreScene.ShaderNetwork(
				shaders = {
					"d" : IECoreScene.Shader( "ND_displacement_float", "displacement" ),
					"image" : IECoreScene.Shader( "ND_image_float", "shader", { "file" : "height.exr" } ),
					"scale" : IECoreScene.Shader( "ND_constant_float", "shader", { "value" : 0.5 } ),
				},
				connections = [ ( ( "image", "out" ), ( "d", "displacement" ) ), ( ( "scale", "out" ), ( "d", "scale" ) ) ],
				output = ( "d", "out" )
			),
			"vector" : IECoreScene.ShaderNetwork(
				shaders = { "d" : IECoreScene.Shader( "ND_displacement_vector3", "displacement", { "displacement" : imath.V3f( 0.1, 0.2, 0.3 ), "scale" : 0.5 } ) },
				output = ( "d", "out" )
			),
			"vectorScaled" : IECoreScene.ShaderNetwork(
				shaders = {
					"d" : IECoreScene.Shader( "ND_displacement_vector3", "displacement", { "displacement" : imath.V3f( 0, 0, 1 ) } ),
					"scale" : IECoreScene.Shader( "ND_constant_float", "shader", { "value" : 0.5 } ),
				},
				connections = [ ( ( "scale", "out" ), ( "d", "scale" ) ) ],
				output = ( "d", "out" )
			),
		}

		mesh = IECoreScene.MeshPrimitive.createPlane( imath.Box2f( imath.V2f( -1 ), imath.V2f( 1 ) ) )
		with IECore.CapturingMessageHandler() as mh :
			for name, network in networks.items() :
				renderer.object(
					"/" + name, mesh,
					renderer.attributes( IECore.CompoundObject( { "mtlx:displacement" : network } ) )
				)
			# Not a displacement : ignored, with a warning.
			renderer.object(
				"/surface", mesh,
				renderer.attributes( IECore.CompoundObject( { "mtlx:displacement" : IECoreScene.ShaderNetwork(
					shaders = { "s" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface" ) },
					output = ( "s", "out" )
				) } ) )
			)
			renderer.render()
			del renderer
		self.assertEqual(
			[ m.message for m in mh.messages ],
			[ 'MaterialX displacement "ND_standard_surface_surfaceshader" isn\'t supported by MoonRay, ignoring the network' ]
		)

		rdla = fileName.read_text()

		def displacement( name ) :
			# The displacement assigned to the object's prototype in the layer.
			prototype = self.__prototype( rdla, "/" + name )
			# { geometry, part, material, light set, displacement, ... }
			m = re.search( r'\{{ *RdlMeshGeometry\("{}"\), *"[^"]*", *\w+\("[^"]*"\), *\w+\("[^"]*"\), *\w+\("([^"]*)"\)'.format( prototype ), rdla )
			self.assertIsNotNone( m, name )
			return m.group( 1 ), self.__block( rdla, m.group( 1 ) )

		handle, block = displacement( "constant" )
		self.assertIn( 'NormalDisplacement("{}")'.format( handle ), rdla )
		self.assertIn( '["height"] = 0.25', block )
		self.assertIn( '["height_multiplier"] = 2', block )

		handle, block = displacement( "connected" )
		self.assertRegex( block, r'\["height"\] = bind\(\w+\("[^"]*image[^"]*"\)' )
		self.assertRegex( block, r'\["height_multiplier"\] = bind\(\w+\("[^"]*scale[^"]*"\)' )

		handle, block = displacement( "vector" )
		self.assertIn( 'VectorDisplacement("{}")'.format( handle ), rdla )
		self.assertIn( '["vector"] = Vec3(0.100000001, 0.200000003, 0.300000012)', block )
		self.assertIn( '["factor"] = 0.5', block )
		self.assertIn( '["tangent_space_style"] = "tbn"', block )

		# `factor` can't be bound : the vector is multiplied by the scale.
		handle, block = displacement( "vectorScaled" )
		self.assertRegex( block, r'\["vector"\] = bind\(\w+\("[^"]*\.scale"\)' )
		self.assertNotIn( '["factor"]', block )

	def testMaterialXSubsurface( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		standard = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader(
					"ND_standard_surface_surfaceshader", "surface",
					{
						"base_color" : imath.Color3f( 0.2, 0.4, 0.6 ), "subsurface" : 0.5,
						"subsurface_color" : imath.Color3f( 0.6, 0.4, 0.2 ),
						"subsurface_radius" : imath.Color3f( 0.5, 0.25, 0.125 ), "subsurface_scale" : 0.2,
					}
				),
			},
			output = ( "surface", "out" )
		)
		openPBR = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader( "ND_open_pbr_surface_surfaceshader", "surface", { "subsurface_weight" : 1.0, "subsurface_radius" : 0.5 } ),
				"image" : IECoreScene.Shader( "ND_image_color3", "shader", { "file" : "albedo.png" } ),
			},
			connections = [ ( ( "image", "out" ), ( "surface", "subsurface_color" ) ) ],
			output = ( "surface", "out" )
		)
		plain = IECoreScene.ShaderNetwork(
			shaders = { "surface" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface" ) },
			output = ( "surface", "out" )
		)
		with IECore.CapturingMessageHandler() as mh :
			for name, material in [ ( "standard", standard ), ( "openPBR", openPBR ), ( "plain", plain ) ] :
				renderer.object(
					"/" + name, IECoreScene.SpherePrimitive( 1 ),
					renderer.attributes( IECore.CompoundObject( { "mtlx:surface" : material } ) )
				)
			renderer.render()
			del renderer
		self.assertEqual( mh.messages, [] )

		rdla = fileName.read_text()
		def material( name ) :
			handle = re.search( r'Geometry\("geometry:/{}"\), "", DwaBaseMaterial\("(shader:[0-9a-f]+)/surface"\)'.format( name ), rdla ).group( 1 )
			return rdla.split( 'DwaBaseMaterial("{}/surface") {{'.format( handle ) )[1].split( "\n}" )[0]

		# A partial weight mixes the albedos and scales the scattering distance.
		m = material( "standard" )
		self.assertRegex( m, r'\["bssrdf"\] = "random walk"' )
		self.assertRegex( m, r'\["albedo"\] = Rgb\(0.4000.*, 0.4000.*, 0.4000.*\)' )
		self.assertRegex( m, r'\["scattering_color"\] = Rgb\(1, 0.5, 0.25\)' )
		self.assertRegex( m, r'\["scattering_radius"\] = 0.0500' )

		# A connected subsurface colour is the albedo. OpenPBR's radius scale
		# defaults to ( 1, 0.5, 0.25 ).
		m = material( "openPBR" )
		self.assertRegex( m, r'\["albedo"\] = bind\(ND_image_color3\("shader:[0-9a-f]+/image"\)' )
		self.assertRegex( m, r'\["scattering_color"\] = Rgb\(1, 0.5, 0.25\)' )
		self.assertRegex( m, r'\["scattering_radius"\] = 0.5' )

		# No subsurface : no scattering.
		self.assertNotIn( "scattering_radius", material( "plain" ) )

	def __bsdfGraphRDLA( self, shaders, connections ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		shaders["surface"] = IECoreScene.Shader( "ND_surface", "surface" )
		material = IECoreScene.ShaderNetwork(
			shaders = shaders,
			connections = connections + [ ( ( "bsdf", "out" ), ( "surface", "bsdf" ) ) ],
			output = ( "surface", "out" )
		)
		with IECore.CapturingMessageHandler() as mh :
			renderer.object(
				"/sphere", IECoreScene.SpherePrimitive( 1 ),
				renderer.attributes( IECore.CompoundObject( { "mtlx:surface" : material } ) )
			)
			renderer.render()
			del renderer

		return fileName.read_text(), mh.messages

	def testMaterialXBSDFLayer( self ) :

		# A dielectric over a diffuse is one DwaBaseMaterial.

		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader( "ND_layer_bsdf", "surface" ),
				"top" : IECoreScene.Shader( "ND_dielectric_bsdf", "surface", { "ior" : 1.4, "roughness" : imath.V2f( 0.04 ) } ),
				"base" : IECoreScene.Shader( "ND_oren_nayar_diffuse_bsdf", "surface", { "color" : imath.Color3f( 0.8, 0.3, 0.1 ), "roughness" : 0.5 } ),
			},
			[
				( ( "top", "out" ), ( "bsdf", "top" ) ),
				( ( "base", "out" ), ( "bsdf", "base" ) ),
			]
		)
		self.assertEqual( messages, [] )
		self.assertNotIn( "DwaLayerMaterial", rdla )
		self.assertEqual( rdla.count( "DwaBaseMaterial(\"shader:" ), 2 ) # The assignment and the definition.
		material = re.search( r'DwaBaseMaterial\("shader:[0-9a-f]+/surface.material"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertRegex( material, r'\["albedo"\] = Rgb\(0.8000.*, 0.3000.*, 0.1000.*\)' )
		self.assertRegex( material, r'\["diffuse_roughness"\] = 0.5' )
		self.assertRegex( material, r'\["refractive_index"\] = 1.39999' )
		self.assertRegex( material, r'\["roughness"\] = 0.2000' )
		self.assertNotRegex( material, r'\["specular"\]' ) # On, its default.

	def testMaterialXSpecularTint( self ) :

		# A dielectric's `specular_color` tints its reflection alone : DwaBase's
		# `specular_tint`. Metals still take it as their edge colour.

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		for name, shader in [
			( "standard", IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface", { "specular_color" : imath.Color3f( 0.5, 0.75, 1 ) } ) ),
			( "openPBR", IECoreScene.Shader( "ND_open_pbr_surface_surfaceshader", "surface", { "specular_color" : imath.Color3f( 0.5, 0.75, 1 ) } ) ),
		] :
			renderer.object(
				"/" + name, IECoreScene.SpherePrimitive( 1 ),
				renderer.attributes( IECore.CompoundObject( {
					"mtlx:surface" : IECoreScene.ShaderNetwork( shaders = { "surface" : shader }, output = ( "surface", "out" ) )
				} ) )
			)
		renderer.render()
		del renderer

		rdla = fileName.read_text()
		materials = re.findall( r'DwaBaseMaterial\("shader:[0-9a-f]+/surface"\) \{([^}]*)\}', rdla )
		self.assertEqual( len( materials ), 2 )
		for material in materials :
			self.assertRegex( material, r'\["specular_tint"\] = Rgb\(0.5, 0.75, 1\)' )
			self.assertRegex( material, r'\["metallic_edge_color"\] = Rgb\(0.5, 0.75, 1\)' )

		# MaterialX's `dielectric_bsdf` tint, in a reflection layer.

		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader( "ND_layer_bsdf", "surface" ),
				"top" : IECoreScene.Shader( "ND_dielectric_bsdf", "surface", { "tint" : imath.Color3f( 1, 0.5, 0.25 ) } ),
				"base" : IECoreScene.Shader( "ND_oren_nayar_diffuse_bsdf", "surface" ),
			},
			[
				( ( "top", "out" ), ( "bsdf", "top" ) ),
				( ( "base", "out" ), ( "bsdf", "base" ) ),
			]
		)
		self.assertEqual( messages, [] )
		material = re.search( r'DwaBaseMaterial\("shader:[0-9a-f]+/surface.material"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertRegex( material, r'\["specular_tint"\] = Rgb\(1, 0.5, 0.25\)' )
		self.assertNotRegex( material, r'\["transmission_color"\]' )

		# A second, tinted, dielectric layer becomes the clearcoat, which has no tint.

		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader( "ND_layer_bsdf", "surface" ),
				"coat" : IECoreScene.Shader( "ND_dielectric_bsdf", "surface", { "tint" : imath.Color3f( 1, 0.5, 0.25 ) } ),
				"inner" : IECoreScene.Shader( "ND_layer_bsdf", "surface" ),
				"specular" : IECoreScene.Shader( "ND_dielectric_bsdf", "surface" ),
				"base" : IECoreScene.Shader( "ND_oren_nayar_diffuse_bsdf", "surface" ),
			},
			[
				( ( "coat", "out" ), ( "bsdf", "top" ) ),
				( ( "inner", "out" ), ( "bsdf", "base" ) ),
				( ( "specular", "out" ), ( "inner", "top" ) ),
				( ( "base", "out" ), ( "inner", "base" ) ),
			]
		)
		self.assertTrue( any( "dielectric_bsdf tint in a coat layer" in m.message for m in messages ), [ m.message for m in messages ] )

	def testMaterialXCoatDarkening( self ) :

		# OpenPBR darkens the base under a coat by `( 1 - K ) / ( 1 - E K )`, mixed
		# in by `coat_weight * coat_darkening`. DwaBase's clearcoat doesn't, so the
		# colours under it are multiplied by the factor.

		def rgb( material, name ) :
			m = re.search( r'\["{}"\] = Rgb\(([^,]+), ([^,]+), ([^)]+)\)'.format( name ), material )
			return imath.Color3f( *[ float( x ) for x in m.groups() ] ) if m else imath.Color3f( 1 )

		red = imath.Color3f( 0.8, 0.1, 0.1 )
		ior = 1.6
		f0 = ( ( ior - 1 ) / ( ior + 1 ) ) ** 2
		k = 1 - ( 1 - f0 ) / ior ** 2

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		cases = [
			( "full", { "base_color" : red, "coat_weight" : 1.0 }, 1.0 ),
			( "half", { "base_color" : red, "coat_weight" : 1.0, "coat_darkening" : 0.5 }, 0.5 ),
			( "none", { "base_color" : red, "coat_weight" : 1.0, "coat_darkening" : 0.0 }, 0.0 ),
			( "noCoat", { "base_color" : red }, 0.0 ),
		]
		with IECore.CapturingMessageHandler() as mh :
			for name, parameters, amount in cases :
				renderer.object(
					"/" + name, IECoreScene.SpherePrimitive( 1 ),
					renderer.attributes( IECore.CompoundObject( {
						"mtlx:surface" : IECoreScene.ShaderNetwork(
							shaders = { "surface" : IECoreScene.Shader( "ND_open_pbr_surface_surfaceshader", "surface", parameters ) },
							output = ( "surface", "out" )
						)
					} ) )
				)

			# A connected base colour gets MaterialX nodes for the factor.
			renderer.object(
				"/connected", IECoreScene.SpherePrimitive( 1 ),
				renderer.attributes( IECore.CompoundObject( {
					"mtlx:surface" : IECoreScene.ShaderNetwork(
						shaders = {
							"surface" : IECoreScene.Shader( "ND_open_pbr_surface_surfaceshader", "surface", { "coat_weight" : 1.0 } ),
							"combine" : IECoreScene.Shader( "ND_combine3_color3", "shader", { "in1" : 0.8, "in2" : 0.1, "in3" : 0.1 } ),
						},
						connections = [ ( ( "combine", "out" ), ( "surface", "base_color" ) ) ],
						output = ( "surface", "out" )
					)
				} ) )
			)
			renderer.render()
			del renderer

		self.assertEqual( mh.messages, [] )
		rdla = fileName.read_text()
		materials = dict( re.findall( r'DwaBaseMaterial\("(shader:[0-9a-f]+/surface)"\) \{([^}]*)\}', rdla ) )
		self.assertEqual( len( materials ), 5 )

		for name, parameters, amount in cases :
			factor = imath.Color3f( *[ 1 + amount * ( ( 1 - k ) / ( 1 - c * k ) - 1 ) for c in red ] )
			matches = [ m for m in materials.values() if abs( rgb( m, "albedo" )[0] - 0.8 * factor[0] ) < 1e-4 and abs( rgb( m, "specular_tint" )[0] - factor[0] ) < 1e-4 ]
			# Without darkening, "none" and "noCoat" have the same colours.
			self.assertEqual( len( matches ), 2 if amount == 0 else 1, name )
			for parameter, expected in [
				( "albedo", red * factor ), ( "metallic_color", red * factor ), ( "metallic_edge_color", factor ),
				( "specular_tint", factor ), ( "transmission_color", factor ),
			] :
				for i in range( 3 ) :
					self.assertAlmostEqual( rgb( matches[0], parameter )[i], expected[i], places = 4, msg = f"{name} {parameter}" )

		connected = [ m for m in materials.values() if re.search( r'\["albedo"\] = bind\(', m ) ]
		self.assertEqual( len( connected ), 1 )
		for parameter in ( "albedo", "metallic_color" ) :
			self.assertRegex( connected[0], r'\["{}"\] = bind\(ND_multiply_color3\("shader:[0-9a-f]+/surface.coatDarkening.{}"'.format( parameter, parameter ) )
		# White ones take the factor itself.
		for parameter in ( "metallic_edge_color", "specular_tint", "transmission_color" ) :
			self.assertRegex( connected[0], r'\["{}"\] = bind\(ND_multiply_color3FA\("shader:[0-9a-f]+/surface.coatDarkeningFactor"'.format( parameter ) )
		self.assertRegex( rdla, r'ND_divide_color3\("shader:[0-9a-f]+/surface.coatDarkeningReciprocal"' )

	def testMaterialXBSDFSubsurface( self ) :

		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader(
					"ND_subsurface_bsdf", "surface",
					{ "color" : imath.Color3f( 0.8, 0.5, 0.4 ), "radius" : imath.Color3f( 0.2, 0.1, 0.05 ) }
				),
			},
			[]
		)
		self.assertEqual( messages, [] )
		material = re.search( r'DwaBaseMaterial\("shader:[0-9a-f]+/surface.material"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertRegex( material, r'\["albedo"\] = Rgb\(0.8000.*, 0.5, 0.4000.*\)' )
		self.assertRegex( material, r'\["bssrdf"\] = "random walk"' )
		self.assertRegex( material, r'\["scattering_color"\] = Rgb\(1, 0.5, 0.25\)' )
		self.assertRegex( material, r'\["scattering_radius"\] = 0.2000' )

	def testMaterialXBSDFMix( self ) :

		# A mix is a DwaLayerMaterial, whose mask can be bound. A conductor takes
		# the colours of its `artistic_ior`.

		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader( "ND_mix_bsdf", "surface" ),
				"mask" : IECoreScene.Shader( "ND_image_float", "shader", { "file" : "mask.png" } ),
				"metal" : IECoreScene.Shader( "ND_conductor_bsdf", "surface", { "roughness" : imath.V2f( 0.09 ) } ),
				"ior" : IECoreScene.Shader( "ND_artistic_ior", "shader", { "reflectivity" : imath.Color3f( 0.9, 0.6, 0.2 ), "edge_color" : imath.Color3f( 1, 0.9, 0.5 ) } ),
				"diffuse" : IECoreScene.Shader( "ND_oren_nayar_diffuse_bsdf", "surface", { "color" : imath.Color3f( 0.5 ) } ),
			},
			[
				( ( "metal", "out" ), ( "bsdf", "fg" ) ),
				( ( "diffuse", "out" ), ( "bsdf", "bg" ) ),
				( ( "mask", "out" ), ( "bsdf", "mix" ) ),
				( ( "ior", "ior" ), ( "metal", "ior" ) ),
				( ( "ior", "extinction" ), ( "metal", "extinction" ) ),
			]
		)
		self.assertEqual( messages, [] )
		layer = re.search( r'DwaLayerMaterial\("shader:[0-9a-f]+/surface.layer"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertRegex( layer, r'\["material_A"\] = DwaBaseMaterial\("shader:[0-9a-f]+/surface.material"\)' )
		self.assertRegex( layer, r'\["material_B"\] = DwaBaseMaterial\("shader:[0-9a-f]+/surface.material1"\)' )
		self.assertRegex( layer, r'\["mask"\] = bind\(ND_image_float\("shader:[0-9a-f]+/mask"\)' )

		metal = re.search( r'DwaBaseMaterial\("shader:[0-9a-f]+/surface.material"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertRegex( metal, r'\["metallic"\] = 1' )
		self.assertRegex( metal, r'\["metallic_color"\] = Rgb\(0.8999.*, 0.6000.*, 0.2000.*\)' )
		self.assertRegex( metal, r'\["metallic_edge_color"\] = Rgb\(1, 0.8999.*, 0.5\)' )
		self.assertRegex( metal, r'\["roughness"\] = 0.3000' )
		self.assertNotIn( "artistic_ior", rdla )

		# Mixed with a metal, the diffuse keeps `specular` on, with an index of one.
		diffuse = re.search( r'DwaBaseMaterial\("shader:[0-9a-f]+/surface.material1"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertRegex( diffuse, r'\["albedo"\] = Rgb\(0.5, 0.5, 0.5\)' )
		self.assertRegex( diffuse, r'\["refractive_index"\] = 1\b' )
		self.assertNotRegex( diffuse, r'\["specular"\]' )

	def testMaterialXGeneralizedSchlick( self ) :

		# A metal (as OpenPBR's) : Dwa's metal, `color0` its reflectivity and
		# `color82` its edge colour.
		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader( "ND_generalized_schlick_bsdf", "surface", {
					"weight" : 0.5, "color0" : imath.Color3f( 1, 0.75, 0.25 ), "color82" : imath.Color3f( 0.5, 0.75, 1 ),
					"roughness" : imath.V2f( 0.09 ),
				} ),
			},
			[]
		)
		self.assertEqual( messages, [] )
		metal = re.search( r'DwaBaseMaterial\("shader:[0-9a-f]+/surface.material"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertRegex( metal, r'\["metallic"\] = 1' )
		self.assertRegex( metal, r'\["metallic_color"\] = Rgb\(0.5, 0.375, 0.125\)' )
		self.assertRegex( metal, r'\["metallic_edge_color"\] = Rgb\(0.5, 0.75, 1\)' )
		self.assertRegex( metal, r'\["roughness"\] = 0.3000' )

		# A grey dielectric one layered over a diffuse : the specular, its index
		# from `color0`. Other `color90` and `exponent` values are reported.
		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader( "ND_layer_bsdf", "surface" ),
				"coat" : IECoreScene.Shader( "ND_generalized_schlick_bsdf", "surface", {
					"color0" : imath.Color3f( 0.0277778 ), "scatter_mode" : "R", "color90" : imath.Color3f( 0.5 ), "exponent" : 4.0,
				} ),
				"diffuse" : IECoreScene.Shader( "ND_oren_nayar_diffuse_bsdf", "surface", { "color" : imath.Color3f( 0.5 ) } ),
			},
			[
				( ( "coat", "out" ), ( "bsdf", "top" ) ),
				( ( "diffuse", "out" ), ( "bsdf", "base" ) ),
			]
		)
		material = re.search( r'DwaBaseMaterial\("shader:[0-9a-f]+/surface.material"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertRegex( material, r'\["albedo"\] = Rgb\(0.5, 0.5, 0.5\)' )
		self.assertRegex( material, r'\["refractive_index"\] = 1.(39999|4\b|40000)' )
		self.assertNotRegex( material, r'\["metallic"\]' )
		self.assertEqual( len( messages ), 1 )
		self.assertIn( "generalized_schlick_bsdf color90 other than white", messages[0].message )
		self.assertIn( "generalized_schlick_bsdf exponent other than 5", messages[0].message )

	def testMaterialXBSDFLayerOverMix( self ) :

		# A sheen masked by a mix with nothing (a dielectric of weight 0), over
		# a diffuse : the mask moves above the layer.

		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader( "ND_layer_bsdf", "surface" ),
				"topMix" : IECoreScene.Shader( "ND_mix_bsdf", "surface", { "mix" : 0.25 } ),
				"sheen" : IECoreScene.Shader( "ND_sheen_bsdf", "surface", { "color" : imath.Color3f( 1, 0, 0 ) } ),
				"nothing" : IECoreScene.Shader( "ND_dielectric_bsdf", "surface", { "weight" : 0.0, "ior" : 1.0 } ),
				"base" : IECoreScene.Shader( "ND_oren_nayar_diffuse_bsdf", "surface" ),
			},
			[
				( ( "sheen", "out" ), ( "topMix", "fg" ) ),
				( ( "nothing", "out" ), ( "topMix", "bg" ) ),
				( ( "topMix", "out" ), ( "bsdf", "top" ) ),
				( ( "base", "out" ), ( "bsdf", "base" ) ),
			]
		)
		self.assertEqual( messages, [] )
		layer = re.search( r'DwaLayerMaterial\("shader:[0-9a-f]+/surface.layer"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertRegex( layer, r'\["mask"\] = 0.25' )
		withSheen = re.search( r'DwaBaseMaterial\("shader:[0-9a-f]+/surface.material"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertRegex( withSheen, r'\["show_fuzz"\] = true' )
		self.assertRegex( withSheen, r'\["fuzz_albedo"\] = Rgb\(1, 0, 0\)' )
		self.assertRegex( withSheen, r'\["albedo"\] = Rgb\(0.1800.*, 0.1800.*, 0.1800.*\)' )
		without = re.search( r'DwaBaseMaterial\("shader:[0-9a-f]+/surface.material1"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertNotIn( "fuzz", without )
		self.assertRegex( without, r'\["albedo"\] = Rgb\(0.1800.*, 0.1800.*, 0.1800.*\)' )

	def testMaterialXTransparentShadowsMix( self ) :

		# Indirect rays on a transmissive mix see a copy of the whole mix, each
		# material of it without direct light on its specular lobes.

		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader( "ND_mix_bsdf", "surface", { "mix" : 0.5 } ),
				"glass" : IECoreScene.Shader( "ND_dielectric_bsdf", "surface", { "scatter_mode" : "RT", "roughness" : imath.V2f( 0 ) } ),
				"diffuse" : IECoreScene.Shader( "ND_oren_nayar_diffuse_bsdf", "surface" ),
			},
			[
				( ( "glass", "out" ), ( "bsdf", "fg" ) ),
				( ( "diffuse", "out" ), ( "bsdf", "bg" ) ),
			]
		)
		self.assertEqual( messages, [] )

		def block( objectName ) :
			start = re.search( r'\("shader:[0-9a-f]+/{}"\) \{{'.format( re.escape( objectName ) ), rdla ).start()
			return rdla[start:rdla.index( "\n}", start )]

		self.assertRegex( rdla, r'SphereGeometry\("geometry:/sphere"\), "", RaySwitchMaterial\(' )
		switch = block( "shadowSwitch" )
		self.assertRegex( switch, r'\["camera_ray_material"\] = DwaLayerMaterial\("shader:[0-9a-f]+/surface.layer"\)' )
		for ray in ( "indirect_mirror_ray_material", "indirect_glossy_ray_material", "indirect_diffuse_ray_material" ) :
			self.assertRegex( switch, r'\["{}"\] = DwaLayerMaterial\("shader:[0-9a-f]+/surface.layerIndirect"\)'.format( ray ) )

		layer = block( "surface.layerIndirect" )
		self.assertRegex( layer, r'\["mask"\] = 0.5' )
		for input, material in ( ( "material_A", "surface.material" ), ( "material_B", "surface.material1" ) ) :
			self.assertRegex( layer, r'\["{}"\] = DwaBaseMaterial\("shader:[0-9a-f]+/{}Indirect"\)'.format( input, re.escape( material ) ) )
			indirect = block( material + "Indirect" )
			self.assertRegex( indirect, r'\["transmission_lightset"\] = LightSet\("shader:[0-9a-f]+/noDirectLights"\)' )
			self.assertEqual(
				re.sub( r'\s*\["transmission_lightset"\].*', "", indirect.split( "{", 1 )[1] ),
				block( material ).split( "{", 1 )[1]
			)
		# The camera's mix is left as it is.
		self.assertNotIn( "transmission_lightset", block( "surface.material" ) )

	def testMaterialXSheenToFuzz( self ) :

		# Dwa's fuzz is broader than MaterialX's sheens : its roughness and weight
		# are fitted to each `sheen_bsdf` mode (`checks/moonray_sheen_fit.py`).

		def fuzz( rdla, handle = "surface.material" ) :
			material = re.search( r'DwaBaseMaterial\("shader:[0-9a-f]+/{}"\) \{{([^}}]*)\}}'.format( re.escape( handle ) ), rdla ).group( 1 )
			return tuple(
				float( re.search( r'\["{}"\] = ([-0-9.e]+)'.format( name ), material ).group( 1 ) )
				for name in ( "fuzz", "fuzz_roughness" )
			)

		for parameters, expected in [
			( {}, ( 0.7204, 0.1532 ) ),
			( { "weight" : 0.5 }, ( 0.3602, 0.1532 ) ),
			( { "mode" : "zeltner", "roughness" : 0.5 }, ( 0.6000, 0.0630 ) ),
			( { "mode" : "zeltner", "weight" : 0.5, "roughness" : 0.2 }, ( 0.1901, 0.0 ) ),
		] :
			with self.subTest( parameters = parameters ) :
				rdla, messages = self.__bsdfGraphRDLA( { "bsdf" : IECoreScene.Shader( "ND_sheen_bsdf", "surface", parameters ) }, [] )
				self.assertEqual( messages, [] )
				for value, e in zip( fuzz( rdla ), expected ) :
					self.assertAlmostEqual( value, e, places = 3 )

		# The surface models use their `sheen_bsdf`'s mode : Conty-Kulla for
		# standard_surface, Zeltner for OpenPBR.

		fileName = self.temporaryDirectory() / "surfaces.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		for name, shader in {
			"standard" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface", { "sheen" : 0.5 } ),
			"openPBR" : IECoreScene.Shader( "ND_open_pbr_surface_surfaceshader", "surface", { "fuzz_weight" : 1.0 } ),
		}.items() :
			renderer.object(
				"/" + name, IECoreScene.SpherePrimitive( 1 ),
				renderer.attributes( IECore.CompoundObject( { "mtlx:surface" : IECoreScene.ShaderNetwork( shaders = { name : shader }, output = ( name, "out" ) ) } ) )
			)
		renderer.render()
		del renderer
		rdla = fileName.read_text()
		for value, e in zip( fuzz( rdla, "standard" ), ( 0.3602, 0.1532 ) ) :
			self.assertAlmostEqual( value, e, places = 3 )
		for value, e in zip( fuzz( rdla, "openPBR" ), ( 0.6000, 0.0630 ) ) :
			self.assertAlmostEqual( value, e, places = 3 )

		# A connected roughness gets the same curves as MaterialX nodes.

		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader( "ND_sheen_bsdf", "surface" ),
				"roughness" : IECoreScene.Shader( "ND_image_float", "shader", { "file" : "roughness.png" } ),
			},
			[ ( ( "roughness", "out" ), ( "bsdf", "roughness" ) ) ]
		)
		self.assertEqual( messages, [] )
		material = re.search( r'DwaBaseMaterial\("shader:[0-9a-f]+/surface.material"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertRegex( material, r'\["fuzz"\] = bind\(ND_min_float\(' )
		self.assertRegex( material, r'\["fuzz_roughness"\] = bind\(ND_min_float\(' )
		self.assertRegex( rdla, r'ND_max_float\("shader:[0-9a-f]+/bsdf.fuzz.max"\) \{\s*\["in1"\] = bind\(ND_image_float' )

	def testMaterialXBSDFUnsupported( self ) :

		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader( "ND_translucent_bsdf", "surface" ),
			},
			[]
		)
		self.assertEqual( len( messages ), 1 )
		self.assertEqual( messages[0].level, IECore.Msg.Level.Warning )
		self.assertIn( "no equivalent for ND_translucent_bsdf", messages[0].message )

	def testMaterialXChiangHair( self ) :

		# `chiang_hair_bsdf` becomes a HairMaterial_v3, which takes the
		# artist-facing roughnesses and the hair colour.

		def hair( rdla, handle = "surface.material" ) :
			block = re.search( r'HairMaterial_v3\("shader:[0-9a-f]+/{}"\) \{{([^}}]*)\}}'.format( re.escape( handle ) ), rdla ).group( 1 )
			return dict( re.findall( r'\["(\w+)"\] = ([^\n]*?),?\n', block + "\n" ) )

		def assertValues( values, expected ) :
			for name, value in expected.items() :
				if isinstance( value, float ) :
					self.assertAlmostEqual( float( values[name] ), value, places = 3, msg = name )
				elif isinstance( value, imath.Color3f ) :
					c = [ float( x ) for x in re.match( r"Rgb\((.*)\)", values[name] ).group( 1 ).split( "," ) ]
					for i in range( 3 ) :
						self.assertAlmostEqual( c[i], value[i], places = 3, msg = name )
				else :
					self.assertEqual( values[name], value, msg = name )

		# Defaults : the variances and azimuthal scales are converted back to
		# roughnesses (Chiang et al. 2016, equations 7 and 8). No absorption is
		# a white hair, HairMaterial_v3's default.

		rdla, messages = self.__bsdfGraphRDLA( { "bsdf" : IECoreScene.Shader( "ND_chiang_hair_bsdf", "surface" ) }, [] )
		self.assertEqual( messages, [] )
		values = hair( rdla )
		self.assertNotIn( "hair_color", values )
		assertValues( values, {
			"primary_specular_roughness" : 0.3206,
			"use_independent_transmission_roughness" : "true",
			"independent_transmission_roughness" : 0.2423,
			"use_independent_secondary_specular_roughness" : "true",
			"independent_secondary_specular_roughness" : 0.4193,
			"transmission_azimuthal_roughness" : 0.1218,
			"refractive_index" : 1.55,
			"primary_specular_offset" : 0.0,
			"transmission_offset" : 0.0,
			"secondary_specular_offset" : 0.0,
		} )

		# The usual helpers, with constant inputs : `chiang_hair_roughness` passes
		# its roughnesses through (TT and TRT with their scaled variances), and the
		# melanin's absorption becomes the colour MoonRay converts back to it.
		# `cuticle_angle` shifts the R, TT and TRT lobes by 2, -1 and -4 times its tilt.

		shaders = {
			"bsdf" : IECoreScene.Shader( "ND_chiang_hair_bsdf", "surface", { "cuticle_angle" : 0.511 } ),
			"melanin" : IECoreScene.Shader( "ND_deon_hair_absorption_from_melanin", "shader", { "melanin_concentration" : 0.4 } ),
			"roughness" : IECoreScene.Shader( "ND_chiang_hair_roughness", "shader", { "longitudinal" : 0.2, "azimuthal" : 0.3 } ),
		}
		connections = [ ( ( "melanin", "absorption" ), ( "bsdf", "absorption_coefficient" ) ) ] + [
			( ( "roughness", lobe ), ( "bsdf", lobe ) ) for lobe in ( "roughness_R", "roughness_TT", "roughness_TRT" )
		]
		rdla, messages = self.__bsdfGraphRDLA( shaders, connections )
		self.assertEqual( messages, [] )

		melanin = -math.log( 1 - 0.4 )
		eumelanin = [ -math.log( c ) for c in ( 0.657704, 0.498077, 0.254107 ) ]
		pheomelanin = [ -math.log( c ) for c in ( 0.829444, 0.67032, 0.349938 ) ]
		b = 0.3
		factor = 5.969 - 0.215 * b + 2.532 * b ** 2 - 10.73 * b ** 3 + 5.574 * b ** 4 + 0.245 * b ** 5
		color = imath.Color3f( *[
			math.exp( -math.sqrt( melanin * 0.5 * e + melanin * 0.5 * p ) * factor ) for e, p in zip( eumelanin, pheomelanin )
		] )
		assertValues( hair( rdla ), {
			"hair_color" : color,
			"primary_specular_roughness" : 0.2,
			"independent_transmission_roughness" : 0.1091,
			"independent_secondary_specular_roughness" : 0.3514,
			"transmission_azimuthal_roughness" : 0.3,
			"primary_specular_offset" : 3.96,
			"transmission_offset" : -1.98,
			"secondary_specular_offset" : -7.92,
		} )

		# A connected melanin concentration : the absorption and colour are made
		# from MaterialX nodes, as MoonRay has no class for the hair helpers.

		shaders["texture"] = IECoreScene.Shader( "ND_image_float", "shader", { "file" : "melanin.png" } )
		rdla, messages = self.__bsdfGraphRDLA( shaders, connections + [ ( ( "texture", "out" ), ( "melanin", "melanin_concentration" ) ) ] )
		self.assertEqual( messages, [] )
		self.assertRegex( hair( rdla )["hair_color"], r'bind\(ND_convert_vector3_color3\(' )
		self.assertRegex( rdla, r'ND_ln_float\(' )
		self.assertRegex( rdla, r'ND_exp_vector3\(' )
		self.assertNotIn( "deon_hair_absorption_from_melanin", rdla )
		self.assertNotIn( "chiang_hair_roughness", rdla )

		# `chiang_hair_absorption_from_color` with MoonRay's azimuthal roughness
		# is MoonRay's colour itself; with another, a power of it.

		for azimuthal, connectColor, expected in [
			( 0.3, False, imath.Color3f( 0.5, 0.25, 0.1 ) ),
			( 0.6, False, None ),
			( 0.3, True, "bind(ND_image_color3" ),
			( 0.6, True, "bind(ND_power_color3FA" ),
		] :
			with self.subTest( azimuthal = azimuthal, connectColor = connectColor ) :
				shaders = {
					"bsdf" : IECoreScene.Shader( "ND_chiang_hair_bsdf", "surface" ),
					"fromColor" : IECoreScene.Shader( "ND_chiang_hair_absorption_from_color", "shader", { "color" : imath.Color3f( 0.5, 0.25, 0.1 ), "azimuthal_roughness" : azimuthal } ),
					"roughness" : IECoreScene.Shader( "ND_chiang_hair_roughness", "shader", { "azimuthal" : 0.3 } ),
					"texture" : IECoreScene.Shader( "ND_image_color3", "shader", { "file" : "color.png" } ),
				}
				connections = [
					( ( "fromColor", "absorption" ), ( "bsdf", "absorption_coefficient" ) ),
					( ( "roughness", "roughness_TT" ), ( "bsdf", "roughness_TT" ) ),
				]
				if connectColor :
					connections.append( ( ( "texture", "out" ), ( "fromColor", "color" ) ) )
				rdla, messages = self.__bsdfGraphRDLA( shaders, connections )
				self.assertEqual( messages, [] )
				values = hair( rdla )
				if expected is None :
					b = 0.6
					sourceFactor = 5.969 - 0.215 * b + 2.532 * b ** 2 - 10.73 * b ** 3 + 5.574 * b ** 4 + 0.245 * b ** 5
					expected = imath.Color3f( *[ c ** ( factor / sourceFactor ) for c in ( 0.5, 0.25, 0.1 ) ] )
				if isinstance( expected, str ) :
					self.assertTrue( values["hair_color"].startswith( expected ), values["hair_color"] )
				else :
					assertValues( values, { "hair_color" : expected } )

		# Hair mixes with hair through a HairLayerMaterial. MoonRay can't mix
		# hair with other materials : the hair is rendered alone, with a warning.

		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader( "ND_mix_bsdf", "surface", { "mix" : 0.25 } ),
				"fg" : IECoreScene.Shader( "ND_chiang_hair_bsdf", "surface", { "absorption_coefficient" : imath.V3f( 0.1, 0.2, 0.4 ) } ),
				"bg" : IECoreScene.Shader( "ND_chiang_hair_bsdf", "surface" ),
			},
			[ ( ( "fg", "out" ), ( "bsdf", "fg" ) ), ( ( "bg", "out" ), ( "bsdf", "bg" ) ) ]
		)
		self.assertEqual( messages, [] )
		layer = re.search( r'HairLayerMaterial\("shader:[0-9a-f]+/surface.layer"\) \{([^}]*)\}', rdla ).group( 1 )
		self.assertRegex( layer, r'\["hair_material_A"\] = HairMaterial_v3\(' )
		self.assertRegex( layer, r'\["hair_material_B"\] = HairMaterial_v3\(' )
		self.assertRegex( layer, r'\["mask"\] = 0.25' )

		for bsdf, connections, warning in [
			(
				IECoreScene.Shader( "ND_mix_bsdf", "surface", { "mix" : 0.25 } ),
				[ ( ( "hair", "out" ), ( "bsdf", "fg" ) ), ( ( "other", "out" ), ( "bsdf", "bg" ) ) ],
				"chiang_hair_bsdf mixed with another BSDF",
			),
			(
				IECoreScene.Shader( "ND_layer_bsdf", "surface" ),
				[ ( ( "other", "out" ), ( "bsdf", "top" ) ), ( ( "hair", "out" ), ( "bsdf", "base" ) ) ],
				"a layer over chiang_hair_bsdf",
			),
		] :
			with self.subTest( bsdf = bsdf.name ) :
				rdla, messages = self.__bsdfGraphRDLA(
					{
						"bsdf" : bsdf,
						"hair" : IECoreScene.Shader( "ND_chiang_hair_bsdf", "surface" ),
						"other" : IECoreScene.Shader( "ND_dielectric_bsdf", "surface" ),
					},
					connections
				)
				self.assertEqual( len( messages ), 1 )
				self.assertIn( warning, messages[0].message )
				self.assertIn( "HairMaterial_v3", rdla )
				self.assertNotIn( "DwaLayerMaterial", rdla )

		# Inputs HairMaterial_v3 can't take warn.

		rdla, messages = self.__bsdfGraphRDLA(
			{
				"bsdf" : IECoreScene.Shader( "ND_chiang_hair_bsdf", "surface", { "cuticle_angle" : 0.6 } ),
				"roughness" : IECoreScene.Shader( "ND_image_vector2", "shader", { "file" : "roughness.png" } ),
			},
			[ ( ( "roughness", "out" ), ( "bsdf", "roughness_R" ) ) ]
		)
		self.assertEqual( len( messages ), 1 )
		self.assertIn( "roughness_R from another node than chiang_hair_roughness", messages[0].message )
		self.assertIn( "cuticle_angle outside", messages[0].message )
		assertValues( hair( rdla ), { "primary_specular_roughness" : 0.3206, "primary_specular_offset" : 10.0, "secondary_specular_offset" : -10.0 } )

	def testMaterialXMissingInputs( self ) :

		# MoonRay's worley noise has no `style` : the default is dropped silently,
		# another value with a warning.

		for style, warnings in [ ( 0, 0 ), ( 1, 1 ) ] :
			fileName = self.temporaryDirectory() / "test{}.rdla".format( style )
			renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
			material = IECoreScene.ShaderNetwork(
				shaders = {
					"surface" : IECoreScene.Shader( "ND_open_pbr_surface_surfaceshader", "surface" ),
					"worley" : IECoreScene.Shader( "ND_worleynoise3d_float", "shader", { "style" : style, "jitter" : 0.5 } ),
				},
				connections = [ ( ( "worley", "out" ), ( "surface", "base_weight" ) ) ],
				output = ( "surface", "out" )
			)
			with IECore.CapturingMessageHandler() as mh :
				renderer.object(
					"/sphere", IECoreScene.SpherePrimitive( 1 ),
					renderer.attributes( IECore.CompoundObject( { "mtlx:surface" : material } ) )
				)
				renderer.render()
				del renderer

			self.assertEqual( len( mh.messages ), warnings )
			if warnings :
				self.assertIn( "has no \"style\" input", mh.messages[0].message )
			rdla = fileName.read_text()
			self.assertRegex( rdla, r'ND_worleynoise3d_float\("shader:[0-9a-f]+/worley"\) \{[^}]*\["jitter"\] = 0.5' )
			self.assertNotIn( "style", rdla )

	def testUSDPreviewSurface( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		material = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader( "UsdPreviewSurface", "surface" ),
				"tex" : IECoreScene.Shader( "UsdUVTexture", "shader", { "file" : "a.png", "file_colorspace" : IECore.InternedStringData( "raw" ) } ),
				"st" : IECoreScene.Shader( "UsdPrimvarReader_float2", "shader", { "varname" : "st" } ),
			},
			connections = [
				( ( "st", "result" ), ( "tex", "st" ) ),
				( ( "tex", "rgb" ), ( "surface", "diffuseColor" ) ),
				( ( "tex", "a" ), ( "surface", "opacity" ) ),
			],
			output = ( "surface", "surface" )
		)
		with IECore.CapturingMessageHandler() as mh :
			renderer.object(
				"/sphere", IECoreScene.SpherePrimitive( 1 ),
				renderer.attributes( IECore.CompoundObject( { "surface" : material } ) )
			)
			renderer.render()
			del renderer
		self.assertEqual( [ m.message for m in mh.messages if m.level <= IECore.Msg.Level.Warning ], [] )

		rdla = fileName.read_text()
		# One texture per output, each with its own `output_mode`.
		self.assertRegex( rdla, r'\["diffuseColor"\] = bind\(UsdUVTexture\("shader:[0-9a-f]+/tex"\)' )
		self.assertRegex( rdla, r'\["opacity"\] = bind\(UsdUVTexture\("shader:[0-9a-f]+/tex.a"\)' )
		# `rgb` is the default, which the rdla leaves out.
		self.assertNotRegex( rdla, r'UsdUVTexture\("shader:[0-9a-f]+/tex"\) \{[^}]*\["output_mode"\]' )
		self.assertRegex( rdla, r'UsdUVTexture\("shader:[0-9a-f]+/tex.a"\) \{[^}]*\["output_mode"\] = "a"' )
		for texture in ( "tex", "tex.a" ) :
			self.assertRegex( rdla, r'UsdUVTexture\("shader:[0-9a-f]+/' + re.escape( texture ) + r'"\) \{[^}]*\["sourceColorSpace"\] = "raw"' )
			self.assertRegex( rdla, r'UsdUVTexture\("shader:[0-9a-f]+/' + re.escape( texture ) + r'"\) \{[^}]*\["st"\] = bind\(UsdPrimvarReader_float2' )
		self.assertNotIn( "file_colorspace", rdla )

	def testSurfaceAttributePriority( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		def network( name ) :
			return IECoreScene.ShaderNetwork( shaders = { "s" : IECoreScene.Shader( name, "surface" ) }, output = ( "s", "out" ) )

		moonray = network( "DwaMetalMaterial" )
		mtlx = network( "ND_open_pbr_surface_surfaceshader" )
		unsupported = network( "ND_surface_unlit" )
		usd = network( "UsdPreviewSurface" )

		with IECore.CapturingMessageHandler() as mh :
			for name, attributes in {
				"moonray" : { "moonray:surface" : moonray, "mtlx:surface" : mtlx, "surface" : usd },
				"mtlx" : { "mtlx:surface" : mtlx, "surface" : usd },
				# A MaterialX network MoonRay can't render gives way to the next one.
				"fallback" : { "mtlx:surface" : unsupported, "surface" : usd },
				"none" : { "mtlx:surface" : unsupported },
			}.items() :
				renderer.object( "/" + name, IECoreScene.SpherePrimitive( 1 ), renderer.attributes( IECore.CompoundObject( attributes ) ) )
			renderer.render()
			del renderer

		rdla = fileName.read_text()
		self.assertRegex( rdla, r'SphereGeometry\("geometry:/moonray"\), "", DwaMetalMaterial\(' )
		self.assertRegex( rdla, r'SphereGeometry\("geometry:/mtlx"\), "", DwaBaseMaterial\(' )
		self.assertRegex( rdla, r'SphereGeometry\("geometry:/fallback"\), "", UsdPreviewSurface\(' )
		self.assertRegex( rdla, r'SphereGeometry\("geometry:/none"\), "", DwaBaseMaterial\("__defaultMaterial"\)' )
		self.assertIn( "\"ND_surface_unlit\" isn't supported by MoonRay", " ".join( m.message for m in mh.messages ) )

	def testUSDLights( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		def usdLight( type, **parameters ) :
			return IECore.CompoundObject( {
				"light" : IECoreScene.ShaderNetwork(
					shaders = { "l" : IECoreScene.Shader( type, "light", parameters ) },
					output = ( "l", "out" )
				)
			} )

		renderer.light( "/rect", None, renderer.attributes( usdLight( "RectLight", width = 2.0, height = 3.0, intensity = 4.0, exposure = 1.0 ) ) )
		renderer.light( "/dome", None, renderer.attributes( usdLight( "DomeLight", **{ "texture:file" : "sky.exr" } ) ) )
		renderer.light( "/spot", None, renderer.attributes( usdLight( "DiskLight", radius = 0.25, **{ "shaping:cone:angle" : 20.0, "shaping:cone:softness" : 0.5 } ) ) )
		renderer.light( "/wide", None, renderer.attributes( usdLight( "DiskLight", radius = 0.25, **{ "shaping:cone:angle" : 90.0 } ) ) )
		renderer.light( "/warm", None, renderer.attributes( usdLight( "SphereLight", enableColorTemperature = True, colorTemperature = 3000.0 ) ) )
		cylinder = renderer.light( "/cylinder", None, renderer.attributes( usdLight( "CylinderLight", length = 5.0 ) ) )
		cylinder.transform( imath.M44f().translate( imath.V3f( 1, 2, 3 ) ) )
		renderer.light( "/sun", None, renderer.attributes( usdLight( "DistantLight", intensity = 3.0, angle = 2.0 ) ) )
		renderer.light( "/sunNormalized", None, renderer.attributes( usdLight( "DistantLight", intensity = 3.0, angle = 2.0, normalize = True ) ) )

		renderer.render()
		del renderer
		rdla = fileName.read_text()

		def block( name ) :
			start = rdla.index( name )
			return rdla[start:rdla.index( "}", start )]

		rect = block( 'RectLight("light:/rect")' )
		for expected in [ '["width"] = 2', '["height"] = 3', '["intensity"] = 4', '["exposure"] = 1', '["normalized"] = false', '["apply_scene_scale"] = false' ] :
			self.assertIn( expected, rect )

		dome = block( 'EnvLight("light:/dome")' )
		self.assertIn( '["texture"] = "sky.exr"', dome )
		self.assertIn( '["visible_in_camera"] = "force on"', dome )

		# Cone angles are full angles in MoonRay; softness 0.5 halves the inner one.
		spot = block( 'SpotLight("light:/spot")' )
		for expected in [ '["outer_cone_angle"] = 40', '["inner_cone_angle"] = 20', '["lens_radius"] = 0.25' ] :
			self.assertIn( expected, spot )
		self.assertIn( 'DiskLight("light:/wide")', rdla )

		# Warm, with the luminance of white.
		warm = block( 'SphereLight("light:/warm")' )
		r, g, b = [ float( x ) for x in re.search( r'\["color"\] = Rgb\(([^)]*)\)', warm ).group( 1 ).split( "," ) ]
		self.assertGreater( r, g )
		self.assertGreater( g, b )
		self.assertAlmostEqual( 0.2126 * r + 0.7152 * g + 0.0722 * b, 1, places = 4 )

		# USD's cylinder lies along X, MoonRay's along Y.
		cylinder = block( 'CylinderLight("light:/cylinder")' )
		self.assertIn( '["height"] = 5', cylinder )
		self.assertIn( '["node_xform"] = Mat4(0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 1, 2, 3, 1)', cylinder )

		# UsdLux's normalised distant light has an illuminance of `intensity`, so its
		# radiance is intensity / ( pi sin^2( angle / 2 ) ). MoonRay's own normalisation
		# differs, so the radiance is computed and the light left unnormalised.
		for name, intensity in [ ( "sun", 3.0 ), ( "sunNormalized", 3.0 / ( math.pi * math.sin( math.radians( 1.0 ) ) ** 2 ) ) ] :
			sun = block( 'DistantLight("light:/{}")'.format( name ) )
			self.assertIn( '["normalized"] = false', sun )
			self.assertIn( '["angular_extent"] = 2', sun )
			self.assertAlmostEqual( float( re.search( r'\["intensity"\] = ([0-9.e+]+)', sun ).group( 1 ) ) / intensity, 1, places = 5 )

	def testLightAttributeEdits( self ) :

		# Lights and light filters keep their object while they keep their type :
		# parameters an edit drops go back to their defaults, and muting sets `on`.

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
			"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, str( fileName )
		)

		def attributes( type, parameters, mute = False ) :
			return renderer.attributes( IECore.CompoundObject( {
				"light" : IECoreScene.ShaderNetwork(
					shaders = { "l" : IECoreScene.Shader( type, "light", parameters ) },
					output = ( "l", "out" )
				),
				"light:mute" : IECore.BoolData( mute ),
			} ) )

		light = renderer.light( "/light", None, attributes( "DistantLight", { "intensity" : 5.0, "exposure" : 1.0 } ) )
		light.transform( imath.M44f().translate( imath.V3f( 1, 2, 3 ) ) )

		self.assertTrue( light.attributes( attributes( "DistantLight", { "intensity" : 3.0 } ) ) )
		self.assertTrue( light.attributes( attributes( "DistantLight", { "intensity" : 3.0 }, mute = True ) ) )
		# Another type needs a new light.
		self.assertFalse( light.attributes( attributes( "SphereLight", { "intensity" : 3.0 } ) ) )

		renderer.render()
		del light
		del renderer

		rdla = fileName.read_text()
		start = rdla.index( 'DistantLight("light:/light") {' )
		block = rdla[start:rdla.index( "\n}", start )]
		self.assertIn( '["intensity"] = 3', block )
		self.assertNotIn( "exposure", block )
		self.assertIn( '["on"] = false', block )
		# The transform set before the edits stays.
		self.assertIn( "node_xform", block )
		# The same object : no second light was made.
		self.assertEqual( rdla.count( 'DistantLight("light:/light' ), rdla.count( 'DistantLight("light:/light")' ) )

	@unittest.skipIf( os.name == "nt", "MoonRay has no viewer on Windows" )
	def testInteractive( self ) :

		# A stand-in for moonray_gui : records its arguments and process id,
		# prints an error, and waits to be killed.
		directory = self.temporaryDirectory()
		viewer = directory / "viewer.sh"
		viewer.write_text( "#!/bin/sh\necho \"$@\" > {0}/args\necho $$ > {0}/pid\necho 'Error: viewer error'\nexec sleep 60\n".format( directory ) )
		viewer.chmod( 0o755 )

		oldViewer = os.environ.get( "GAFFERMOONRAY_MOONRAY_GUI" )
		os.environ["GAFFERMOONRAY_MOONRAY_GUI"] = str( viewer )
		self.addCleanup( lambda : os.environ.__setitem__( "GAFFERMOONRAY_MOONRAY_GUI", oldViewer ) if oldViewer is not None else os.environ.pop( "GAFFERMOONRAY_MOONRAY_GUI" ) )

		def waitFor( path ) :
			for i in range( 100 ) :
				if path.exists() and path.read_text() :
					return
				time.sleep( 0.05 )
			self.fail( "{} not written".format( path ) )

		def light( intensity ) :
			return renderer.light(
				"/light", None,
				renderer.attributes( IECore.CompoundObject( { "light" : IECoreScene.ShaderNetwork(
					shaders = { "l" : IECoreScene.Shader( "DistantLight", "light", { "intensity" : intensity } ) },
					output = ( "l", "out" )
				) } ) )
			)

		messageHandler = IECore.CapturingMessageHandler()
		renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
			"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Interactive, "", messageHandler
		)
		renderer.output( "beauty", IECoreScene.Output( str( directory / "beauty.exr" ), "exr", "rgba", {} ) )
		sphere = renderer.object( "/sphere", IECoreScene.SpherePrimitive( 1 ), renderer.attributes( IECore.CompoundObject() ) )
		sun = light( 2.0 )
		renderer.render()

		waitFor( directory / "args" )
		args = ( directory / "args" ).read_text().split()
		scene = pathlib.Path( args[args.index( "-in" ) + 1] )
		deltas = pathlib.Path( args[args.index( "-deltas" ) + 1] )
		self.assertEqual( scene.suffix, ".rdlb" )
		self.assertIn( b"geometry:/sphere", scene.read_bytes() )
		self.assertEqual( deltas.read_text(), "" )
		# Outputs aren't written : the image is in the viewer.
		self.assertNotIn( b"beauty.exr", scene.read_bytes() )

		# A light edit only sends the light.
		sceneTime = scene.stat().st_mtime_ns
		renderer.pause()
		del sun
		sun = light( 5.0 )
		renderer.render()
		self.assertEqual( scene.stat().st_mtime_ns, sceneTime )
		self.assertRegex( deltas.read_text(), r'DistantLight\("light:/light"\) \{[^}]*\["intensity"\] = 5' )
		self.assertNotIn( "geometry:/sphere", deltas.read_text() )
		self.assertNotIn( "Layer", deltas.read_text() )
		self.assertNotIn( "LightSet", deltas.read_text() )

		# A geometry edit rewrites the scene, with no deltas left to replay.
		renderer.pause()
		sphere.transform( imath.M44f().translate( imath.V3f( 1, 0, 0 ) ) )
		renderer.render()
		self.assertNotEqual( scene.stat().st_mtime_ns, sceneTime )
		self.assertEqual( deltas.read_text(), "" )

		# A removed object leaves the sets and layer, and is hidden : rdl2
		# objects can't be deleted.
		renderer.pause()
		del sphere
		renderer.render()
		self.assertRegex( deltas.read_text(), r'GeometrySet\("__geometrySet"\) \{\s*\}' )
		self.assertRegex( deltas.read_text(), r'Geometry\("geometry:/sphere"\) \{[^}]*\["visible_in_camera"\] = false' )

		# Closing the render stops the viewer.
		pid = int( ( directory / "pid" ).read_text() )
		os.kill( pid, 0 )
		del sun
		del renderer
		with self.assertRaises( ProcessLookupError ) :
			os.kill( pid, 0 )

		errors = [ m.message for m in messageHandler.messages if m.level == IECore.Msg.Level.Error ]
		self.assertEqual( errors, [ "viewer error" ] )

	@unittest.skipIf( os.name != "nt", "Only Windows has no viewer" )
	def testInteractiveWithoutDisplayIsReportedOnWindows( self ) :

		messageHandler = IECore.CapturingMessageHandler()
		renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
			"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Interactive, "", messageHandler
		)
		sphere = renderer.object( "/sphere", IECoreScene.SpherePrimitive( 1 ), renderer.attributes( IECore.CompoundObject() ) )
		renderer.render()
		renderer.pause()
		sphere.transform( imath.M44f().translate( imath.V3f( 1, 0, 0 ) ) )
		renderer.render()
		del sphere, renderer

		# Once, not for each edit.
		warnings = [ m.message for m in messageHandler.messages if m.level <= IECore.Msg.Level.Warning ]
		self.assertEqual( len( warnings ), 1 )
		self.assertIn( "ieDisplay", warnings[0] )

	@unittest.skipIf( not IECoreMoonRayTest.canRenderInteractively(), "MoonRay can't render interactively here" )
	def testInteractiveArras( self ) :

		# With `ieDisplay` outputs, the render runs in an Arras session and
		# its frames go to the display drivers.

		def light( intensity ) :
			return renderer.light(
				"/light", None,
				renderer.attributes( IECore.CompoundObject( { "light" : IECoreScene.ShaderNetwork(
					shaders = { "l" : IECoreScene.Shader( "DistantLight", "light", { "intensity" : intensity, "normalize" : True } ) },
					output = ( "l", "out" )
				) } ) )
			)

		def centre( handle, previous = None ) :
			# The centre pixel once it has moved off `previous` (the value
			# before an edit) and then stopped changing for long enough that a
			# busy machine pausing between frames doesn't pass for convergence.
			last = None
			stableSince = time.time()
			start = time.time()
			while time.time() - start < 60 :
				time.sleep( 0.1 )
				image = IECoreImage.ImageDisplayDriver.storedImage( handle )
				if image is None :
					continue
				size = image.dataWindow.size() + imath.V2i( 1 )
				i = ( size.y // 2 ) * size.x + size.x // 2
				value = [ image[c][i] for c in image.channelNames() if c in "RGBAZ" ]
				if previous is not None and value == previous :
					stableSince = time.time()
					continue
				previous = None
				if value != last :
					last = value
					stableSince = time.time()
				elif time.time() - stableSince > 3 :
					return value
			self.fail( "No stable image" )

		messageHandler = IECore.CapturingMessageHandler()
		renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
			"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Interactive, "", messageHandler
		)
		for name, data in [ ( "beauty", "rgba" ), ( "depth", "float Z" ) ] :
			renderer.output(
				name,
				IECoreScene.Output(
					name, "ieDisplay", data,
					{ "driverType" : "ImageDisplayDriver", "handle" : "moonRayArrasTest:" + name, "updateInteractively" : True }
				)
			)

		camera = IECoreScene.Camera()
		camera.setResolution( imath.V2i( 64, 48 ) )
		renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) ).transform(
			imath.M44f().translate( imath.V3f( 0, 0, 5 ) )
		)
		renderer.option( "camera", IECore.StringData( "/camera" ) )

		sphere = renderer.object( "/sphere", IECoreScene.MeshPrimitive.createSphere( 1, divisions = imath.V2i( 32 ) ), renderer.attributes( IECore.CompoundObject() ) )
		sun = light( 2.0 )
		renderer.render()

		beauty = centre( "moonRayArrasTest:beauty" )
		image = IECoreImage.ImageDisplayDriver.storedImage( "moonRayArrasTest:beauty" )
		self.assertEqual( image.displayWindow, imath.Box2i( imath.V2i( 0 ), imath.V2i( 63, 47 ) ) )
		self.assertGreater( beauty[3], 0.1 ) # Red, the channels are sorted.
		self.assertAlmostEqual( beauty[0], 1, places = 5 ) # Alpha
		depth = centre( "moonRayArrasTest:depth" )
		self.assertAlmostEqual( depth[0], 4, delta = 0.05 )

		# Light edits are sent as deltas.
		renderer.pause()
		del sun
		sun = light( 6.0 )
		renderer.render()
		lit = centre( "moonRayArrasTest:beauty", beauty )
		self.assertAlmostEqual( lit[3] / beauty[3], 3, delta = 0.05 )

		# Removed objects are hidden.
		renderer.pause()
		del sphere
		renderer.render()
		self.assertEqual( centre( "moonRayArrasTest:beauty", lit ), [ 0, 0, 0, 0 ] )

		del sun
		del renderer

		errors = [ m.message for m in messageHandler.messages if m.level <= IECore.Msg.Level.Warning ]
		self.assertEqual( errors, [] )

	@unittest.skipIf( not IECoreMoonRayTest.canRenderInteractively(), "MoonRay can't render interactively here" )
	def testInteractiveArrasBackground( self ) :

		# The Viewer hides a USD DomeLight from the camera by default, and can
		# show it with an opaque image instead. A light edit, which sets the
		# light's `visible_in_camera` again, keeps it hidden.

		handle = "moonRayArrasBackgroundTest:beauty"

		def pixels( previous = None ) :
			# The corner and centre pixels, once they have moved off `previous`
			# and then stopped changing.
			last = None
			stableSince = time.time()
			start = time.time()
			while time.time() - start < 60 :
				time.sleep( 0.1 )
				image = IECoreImage.ImageDisplayDriver.storedImage( handle )
				if image is None :
					continue
				size = image.dataWindow.size() + imath.V2i( 1 )
				value = [
					[ image[c][i] for c in ( "R", "A" ) ]
					for i in ( 0, ( size.y // 2 ) * size.x + size.x // 2 )
				]
				if previous is not None and value == previous :
					stableSince = time.time()
					continue
				previous = None
				if value != last :
					last = value
					stableSince = time.time()
				elif time.time() - stableSince > 3 :
					return value
			self.fail( "No stable image" )

		def dome( intensity ) :
			return renderer.light(
				"/dome", None,
				renderer.attributes( IECore.CompoundObject( { "light" : IECoreScene.ShaderNetwork(
					shaders = { "l" : IECoreScene.Shader( "DomeLight", "light", { "intensity" : intensity } ) },
					output = ( "l", "out" )
				) } ) )
			)

		messageHandler = IECore.CapturingMessageHandler()
		renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
			"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Interactive, "", messageHandler
		)
		renderer.output(
			"beauty",
			IECoreScene.Output(
				"beauty", "ieDisplay", "rgba",
				{ "driverType" : "ImageDisplayDriver", "handle" : handle, "updateInteractively" : True }
			)
		)
		camera = IECoreScene.Camera()
		camera.setResolution( imath.V2i( 64, 48 ) )
		renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) ).transform(
			imath.M44f().translate( imath.V3f( 0, 0, 5 ) )
		)
		renderer.option( "camera", IECore.StringData( "/camera" ) )
		renderer.option( "moonray:background", IECore.StringData( "hidden" ) )

		sphere = renderer.object( "/sphere", IECoreScene.MeshPrimitive.createSphere( 1, divisions = imath.V2i( 32 ) ), renderer.attributes( IECore.CompoundObject() ) )
		light = dome( 0.5 )
		renderer.render()

		( corner, centre ) = pixels()
		self.assertEqual( corner, [ 0, 0 ] )
		self.assertGreater( centre[0], 0.05 )
		self.assertAlmostEqual( centre[1], 1, places = 5 )

		renderer.pause()
		renderer.option( "moonray:background", IECore.StringData( "opaque" ) )
		renderer.render()
		( corner, centre ) = pixels( [ corner, centre ] )
		self.assertAlmostEqual( corner[0], 0.5, delta = 0.01 )
		self.assertEqual( corner[1], 1 )

		renderer.pause()
		renderer.option( "moonray:background", IECore.StringData( "hidden" ) )
		del light
		light = dome( 1.0 )
		renderer.render()
		( corner, centre ) = pixels( [ corner, centre ] )
		self.assertEqual( corner, [ 0, 0 ] )

		del sphere, light
		del renderer

		errors = [ m.message for m in messageHandler.messages if m.level <= IECore.Msg.Level.Warning ]
		self.assertEqual( errors, [] )

	@unittest.skipIf( not IECoreMoonRayTest.canRenderInteractively(), "MoonRay can't render interactively here" )
	def testInteractiveArrasInstancing( self ) :

		def centre( expected ) :
			# The centre pixel's RGBA once it is as expected and has stopped
			# changing, or at the end : a busy machine can take a while to show
			# an edit.
			last = None
			stableSince = time.time()
			start = time.time()
			while time.time() - start < 60 :
				time.sleep( 0.1 )
				image = IECoreImage.ImageDisplayDriver.storedImage( "moonRayArrasInstancingTest:beauty" )
				if image is None :
					continue
				size = image.dataWindow.size() + imath.V2i( 1 )
				value = [ image[c][( size.y // 2 ) * size.x + size.x // 2] for c in "RGBA" ]
				if value != last :
					last = value
					stableSince = time.time()
				elif time.time() - stableSince > 1.5 and expected( value ) :
					return value
			if last is None :
				self.fail( "No image" )
			return last

		messageHandler = IECore.CapturingMessageHandler()
		renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
			"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Interactive, "", messageHandler
		)
		renderer.output(
			"beauty",
			IECoreScene.Output(
				"beauty", "ieDisplay", "rgba",
				{ "driverType" : "ImageDisplayDriver", "handle" : "moonRayArrasInstancingTest:beauty", "updateInteractively" : True }
			)
		)
		camera = IECoreScene.Camera()
		camera.setResolution( imath.V2i( 64, 48 ) )
		renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) ).transform(
			imath.M44f().translate( imath.V3f( 0, 0, 5 ) )
		)
		renderer.option( "camera", IECore.StringData( "/camera" ) )
		light = renderer.light(
			"/light", None,
			renderer.attributes( IECore.CompoundObject( { "moonray:light" : IECoreScene.ShaderNetwork(
				shaders = { "l" : IECoreScene.Shader( "EnvLight", "moonray:light", {} ) },
				output = ( "l", "out" )
			) } ) )
		)

		def assertAlpha( alpha ) :
			self.assertAlmostEqual( centre( lambda c : abs( c[3] - alpha ) < 1e-5 )[3], alpha, places = 5 )

		def assertRed() :
			# The colour comes from a primitive variable, which MoonRay only
			# loads when the material asks for it.
			red = lambda c : c[0] > 0.1 and c[2] < 0.01
			self.assertTrue( red( centre( red ) ) )

		# Two instances of one prototype, one in view.
		mesh = IECoreScene.MeshPrimitive.createSphere( 1, divisions = imath.V2i( 16 ) )
		mesh["Cd"] = IECoreScene.PrimitiveVariable( IECoreScene.PrimitiveVariable.Interpolation.Constant, IECore.Color3fData( imath.Color3f( 1, 0, 0 ) ) )
		attributes = renderer.attributes( IECore.CompoundObject( { "mtlx:surface" : IECoreScene.ShaderNetwork(
			shaders = {
				"g" : IECoreScene.Shader( "ND_geompropvalue_color3", "osl:shader", { "geomprop" : "Cd" } ),
				"s" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "osl:surface", { "specular" : 0.0 } ),
			},
			connections = [ ( ( "g", "out" ), ( "s", "base_color" ) ) ],
			output = ( "s", "out" )
		) } ) )
		a = renderer.object( "/a", mesh, attributes )
		b = renderer.object( "/b", mesh, attributes )
		b.transform( imath.M44f().translate( imath.V3f( 20, 0, 0 ) ) )
		renderer.render()
		assertAlpha( 1 )
		assertRed()

		# Removing one instance leaves the other.
		renderer.pause()
		del a
		renderer.render()
		assertAlpha( 0 )

		# Instances move, and keep the primitive variables their material reads.
		renderer.pause()
		b.transform( imath.M44f() )
		renderer.render()
		assertAlpha( 1 )
		assertRed()

		# Unlinked from the light, the instance moves to a prototype of its own
		# and goes dark; linked again, it is lit.
		renderer.pause()
		b.link( "lights", set() )
		renderer.render()
		assertAlpha( 1 )
		self.assertLess( centre( lambda c : c[0] < 0.01 )[0], 0.01 )

		renderer.pause()
		b.link( "lights", None )
		renderer.render()
		assertRed()

		# With no instances left, the prototype leaves the scene; a new
		# instance brings it back.
		renderer.pause()
		del b
		renderer.render()
		assertAlpha( 0 )

		renderer.pause()
		c = renderer.object( "/c", mesh, attributes )
		renderer.render()
		assertAlpha( 1 )

		del c, light, renderer

		errors = [ m.message for m in messageHandler.messages if m.level <= IECore.Msg.Level.Warning ]
		self.assertEqual( errors, [] )

	@unittest.skipIf( not os.environ.get( "GAFFERMOONRAY_MOONRAY" ), "GAFFERMOONRAY_MOONRAY not set" )
	def testBatchRender( self ) :

		imageFileName = self.temporaryDirectory() / "test.exr"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "" )
		self.__addScene( renderer, imageFileName )
		renderer.render()
		del renderer

		image = IECore.Reader.create( str( imageFileName ) ).read()
		dimensions = image.dataWindow.size() + imath.V2i( 1 )
		self.assertEqual( dimensions, imath.V2i( 64, 48 ) )

		def pixel( x, y ) :
			i = y * dimensions.x + x
			return [ image[c][i] for c in "RGBA" ]

		# Red sphere in the middle, empty corner.
		centre = pixel( 32, 24 )
		self.assertEqual( centre[3], 1 )
		self.assertGreater( centre[0], 0.05 )
		self.assertLess( centre[1], centre[0] * 0.1 )
		self.assertEqual( pixel( 0, 0 ), [ 0, 0, 0, 0 ] )

	def testDenoiseSceneDescription( self ) :

		# The beauty is denoised by MoonRay before it's written, guided by the albedo and normal
		# RenderOutputs, which write next to it in scene descriptions.

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		self.__addScene( renderer, self.temporaryDirectory() / "test.exr" )
		renderer.option( "moonray:denoise:enabled", IECore.BoolData( True ) )
		renderer.option( "moonray:denoise:engine", IECore.StringData( "oidn" ) )
		renderer.render()
		del renderer

		rdla = fileName.read_text()
		self.assertIn( '["denoise"] = true', self.__block( rdla, "output:beauty:beauty" ) )
		self.assertNotIn( '["denoise"]', self.__block( rdla, "output:beauty:alpha" ) )
		guides = str( self.temporaryDirectory() / "test_denoiseGuides.exr" )
		for name, expected in [
			( "output:beauty:denoiseAlbedo", [ '["denoiser_input"] = "as albedo"', '["material_aov"] = "albedo"' ] ),
			( "output:beauty:denoiseNormal", [ '["denoiser_input"] = "as normal"', '["result"] = "state variable"' ] ),
		] :
			block = self.__block( rdla, name )
			self.assertIn( '["file_name"] = {}'.format( self.__quoted( guides ) ), block )
			for e in expected :
				self.assertIn( e, block )
		# Denoising options aren't SceneVariables, which would reject them.
		self.assertNotIn( "denoise:", rdla )

		# Guides can be left out, and without denoising nothing is added.
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		self.__addScene( renderer, self.temporaryDirectory() / "test.exr" )
		renderer.option( "moonray:denoise:enabled", IECore.BoolData( True ) )
		renderer.option( "moonray:denoise:guides", IECore.StringData( "albedo" ) )
		renderer.render()
		del renderer
		rdla = fileName.read_text()
		self.assertIn( "output:beauty:denoiseAlbedo", rdla )
		self.assertNotIn( "output:beauty:denoiseNormal", rdla )

		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		self.__addScene( renderer, self.temporaryDirectory() / "test.exr" )
		renderer.render()
		del renderer
		rdla = fileName.read_text()
		self.assertNotIn( "denoise", rdla )

	@unittest.skipIf( not os.environ.get( "GAFFERMOONRAY_MOONRAY" ), "GAFFERMOONRAY_MOONRAY not set" )
	@unittest.skipIf( not IECoreMoonRayTest.canDenoise(), "MoonRay is built without Open Image Denoise" )
	def testBatchDenoise( self ) :

		def render( denoise ) :
			imageFileName = self.temporaryDirectory() / "test{}.exr".format( denoise )
			messageHandler = IECore.CapturingMessageHandler()
			renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
				"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "", messageHandler
			)
			self.__addScene( renderer, imageFileName )
			renderer.option( "moonray:pixel_samples", IECore.IntData( 1 ) )
			renderer.option( "moonray:denoise:enabled", IECore.BoolData( denoise ) )
			renderer.option( "moonray:denoise:engine", IECore.StringData( "oidnCPU" ) )
			renderer.render()
			del renderer
			self.assertEqual( [ m.message for m in messageHandler.messages if m.level <= IECore.Msg.Level.Warning ], [] )
			return IECore.Reader.create( str( imageFileName ) ).read(), [ m.message for m in messageHandler.messages ]

		tempFiles = set( glob.glob( os.path.join( tempfile.gettempdir(), "gaffermoonray-*denoise*" ) ) )
		noisy, messages = render( False )
		self.assertFalse( any( "denoised render output" in m for m in messages ) )
		denoised, messages = render( True )
		self.assertTrue( any( "denoised render output output:beauty:beauty with oidn_cpu (albedo and normal inputs)" in m for m in messages ) )
		# The guides' file is removed, and isn't reported as written.
		self.assertEqual( set( glob.glob( os.path.join( tempfile.gettempdir(), "gaffermoonray-*denoise*" ) ) ), tempFiles )
		self.assertFalse( any( "denoise-" in m and "Wrote" in m for m in messages ) )
		self.assertEqual( sorted( denoised.keys() ), [ "A", "B", "G", "R" ] )

		# Alpha is kept, the colour is smoother and as bright.
		self.assertEqual( list( denoised["A"] ), list( noisy["A"] ) )
		def roughness( image ) :
			r = image["R"]
			return sum( abs( r[y*64+x] - r[y*64+x+1] ) for y in range( 16, 32 ) for x in range( 24, 40 ) )
		self.assertLess( roughness( denoised ), roughness( noisy ) * 0.5 )
		self.assertAlmostEqual( sum( denoised["R"] ), sum( noisy["R"] ), delta = sum( noisy["R"] ) * 0.03 )

	@unittest.skipIf( not IECoreMoonRayTest.canRenderOnGPU(), "MoonRay can't render on a GPU here" )
	def testBatchGPU( self ) :

		# Rays are traced on the GPU, and the image is the CPU's.

		def render( execMode, presenceShadows ) :
			imageFileName = self.temporaryDirectory() / "test{}{}.exr".format( execMode, presenceShadows )
			messageHandler = IECore.CapturingMessageHandler()
			renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
				"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "", messageHandler
			)
			self.__addScene( renderer, imageFileName )
			renderer.option( "moonray:process:execMode", IECore.StringData( execMode ) )
			renderer.option( "moonray:enable_presence_shadows", IECore.BoolData( presenceShadows ) )
			renderer.render()
			del renderer
			self.assertEqual( [ m.message for m in messageHandler.messages if m.level <= IECore.Msg.Level.Warning ], [] )
			utilization = [ m.message for m in messageHandler.messages if "GPU bundled intersection ray utilization" in m.message ]
			self.assertEqual( len( utilization ), 1 )
			return IECore.Reader.create( str( imageFileName ) ).read(), float( utilization[0].split( "=" )[1].strip( " %\r\n" ) )

		for presenceShadows in ( True, False ) :
			with self.subTest( presenceShadows = presenceShadows ) :
				cpu, cpuUtilization = render( "vector", presenceShadows )
				gpu, gpuUtilization = render( "xpu", presenceShadows )
				self.assertEqual( cpuUtilization, 0 )
				self.assertGreater( gpuUtilization, 0 )
				self.assertGreater( sum( cpu["R"] ), 0 )
				for channel in "RGBA" :
					difference = sum( abs( a - b ) for a, b in zip( cpu[channel], gpu[channel] ) )
					self.assertLess( difference, sum( cpu[channel] ) * 0.01 )

	@unittest.skipIf( not os.environ.get( "GAFFERMOONRAY_MOONRAY" ), "GAFFERMOONRAY_MOONRAY not set" )
	def testBatchAOVs( self ) :

		imageFileName = self.temporaryDirectory() / "test.exr"
		messageHandler = IECore.CapturingMessageHandler()
		renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
			"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "", messageHandler
		)
		for name, data in [
			( "beauty", "rgba" ),
			( "depth", "float Z" ),
			( "diffuse", "lpe C<RD>.*[LO]" ),
			( "N", "normal N" ),
			( "albedo", "color shader:albedo" ),
			( "id", "float id" ),
			( "crypto", "cryptomatte object" ),
			( "unsupported", "color nothing" ),
		] :
			renderer.output( name, IECoreScene.Output( str( imageFileName ), "exr", data, {} ) )

		renderer.option( "camera", IECore.StringData( "/camera" ) )
		camera = IECoreScene.Camera()
		camera.setResolution( imath.V2i( 64, 48 ) )
		renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) ).transform(
			imath.M44f().translate( imath.V3f( 0, 0, 5 ) )
		)

		material = IECoreScene.ShaderNetwork(
			shaders = { "m" : IECoreScene.Shader( "DwaBaseMaterial", "moonray:surface", { "albedo" : imath.Color3f( 1, 0, 0 ), "specular" : 0.0 } ) },
			output = ( "m", "out" )
		)
		sphere = renderer.object(
			"/sphere", IECoreScene.MeshPrimitive.createSphere( 1, divisions = imath.V2i( 32 ) ),
			renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material } ) )
		)
		sphere.assignID( 42 )
		light = renderer.light(
			"/light", None,
			renderer.attributes( IECore.CompoundObject( { "moonray:light" : IECoreScene.ShaderNetwork(
				shaders = { "l" : IECoreScene.Shader( "EnvLight", "moonray:light", { "intensity" : 0.5 } ) },
				output = ( "l", "out" )
			) } ) )
		)
		renderer.render()
		del sphere, light, renderer

		self.assertEqual(
			[ m.message for m in messageHandler.messages if m.level <= IECore.Msg.Level.Warning ],
			[ 'Output "unsupported" : data "color nothing" is not supported' ]
		)

		image = IECore.Reader.create( str( imageFileName ) ).read()
		self.assertEqual(
			set( image.keys() ),
			{
				"R", "G", "B", "A", "Z", "diffuse.R", "diffuse.G", "diffuse.B", "N.R", "N.G", "N.B",
				"albedo.R", "albedo.G", "albedo.B", "id", "cryptomatte_object"
			} | { "Cryptomatte{:02d}.{}".format( i, c ) for i in range( 3 ) for c in "RGBA" }
		)

		size = image.dataWindow.size() + imath.V2i( 1 )
		centre = ( size.y // 2 ) * size.x + size.x // 2
		pixel = lambda c, i = centre : image[c][i]

		self.assertAlmostEqual( pixel( "Z" ), 4, delta = 0.05 )
		# Diffuse is all of the light on a diffuse sphere.
		self.assertGreater( pixel( "diffuse.R" ), 0.1 )
		self.assertAlmostEqual( pixel( "diffuse.R" ), pixel( "R" ), delta = 0.01 )
		self.assertEqual( pixel( "diffuse.G" ), 0 )
		# Camera space normal, facing the camera.
		self.assertAlmostEqual( pixel( "N.B" ), 1, delta = 0.01 )
		self.assertAlmostEqual( pixel( "albedo.R" ), 1, delta = 0.01 )
		self.assertEqual( pixel( "albedo.G" ), 0 )
		# IDs are the bits of Gaffer's `uint32_t`, zero where empty.
		idBits = lambda v : struct.unpack( "I", struct.pack( "f", v ) )[0]
		self.assertEqual( idBits( pixel( "id" ) ), 42 )
		self.assertEqual( idBits( pixel( "id", 0 ) ), 0 )

		# Cryptomatte, matching its manifest.
		blindData = image.blindData()
		self.assertEqual( blindData["cryptomatte/c469f99/name"].value, "Cryptomatte" )
		self.assertEqual( blindData["cryptomatte/c469f99/hash"].value, "MurmurHash3_32" )
		self.assertEqual( blindData["cryptomatte/c469f99/conversion"].value, "uint32_to_float32" )
		manifest = json.loads( blindData["cryptomatte/c469f99/manifest"].value )
		self.assertEqual( list( manifest.keys() ), [ "/sphere" ] )
		self.assertEqual( "{:08x}".format( struct.unpack( "I", struct.pack( "f", pixel( "Cryptomatte00.R" ) ) )[0] ), manifest["/sphere"] )
		self.assertAlmostEqual( pixel( "Cryptomatte00.G" ), 1, delta = 0.01 )
		self.assertEqual( pixel( "Cryptomatte00.G", 0 ), 0 )

	def __primitiveVariablesPlane( self ) :

		# Two faces, left and right.
		mesh = IECoreScene.MeshPrimitive.createPlane( imath.Box2f( imath.V2f( -1 ), imath.V2f( 1 ) ), imath.V2i( 2, 1 ) )
		vertex = IECoreScene.PrimitiveVariable.Interpolation.Vertex
		mesh["Cd"] = IECoreScene.PrimitiveVariable(
			vertex, IECore.Color3fVectorData( [ imath.Color3f( 1, 0, 0 ) if p.x < 0.5 else imath.Color3f( 0, 0, 1 ) for p in mesh["P"].data ] )
		)
		mesh["f"] = IECoreScene.PrimitiveVariable( IECoreScene.PrimitiveVariable.Interpolation.Uniform, IECore.FloatVectorData( [ 0.25, 0.75 ] ) )
		mesh["fv"] = IECoreScene.PrimitiveVariable(
			IECoreScene.PrimitiveVariable.Interpolation.FaceVarying,
			IECore.V3fVectorData( [ imath.V3f( 0.5, 0.25, 0.125 ) ] * mesh.variableSize( IECoreScene.PrimitiveVariable.Interpolation.FaceVarying ) )
		)
		mesh["k"] = IECoreScene.PrimitiveVariable( IECoreScene.PrimitiveVariable.Interpolation.Constant, IECore.Color3fData( imath.Color3f( 0.1, 0.2, 0.3 ) ) )
		mesh["c4"] = IECoreScene.PrimitiveVariable( IECoreScene.PrimitiveVariable.Interpolation.Constant, IECore.Color4fData( imath.Color4f( 1 ) ) )
		return mesh

	def testPrimitiveVariables( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		plane = renderer.object( "/plane", self.__primitiveVariablesPlane(), renderer.attributes( IECore.CompoundObject() ) )
		plane.assignID( 5 )
		renderer.render()
		del plane, renderer

		rdla = fileName.read_text()
		# Primitive variables belong to the mesh, the prototype of the plane's
		# instance; the ID to the instance.
		prototype = self.__prototype( rdla, "/plane" )
		self.assertIn(
			'["primitive_attributes"] = {{ UserData("primvar:{0}:Cd"), UserData("primvar:{0}:f"), UserData("primvar:{0}:fv"), UserData("primvar:{0}:k")}}'.format( prototype ),
			self.__block( rdla, prototype )
		)
		self.assertIn( '["primitive_attributes"] = { UserData("id:geometry:/plane")}', self.__block( rdla, "geometry:/plane" ) )
		for name, key, rate in [ ( "Cd", "color_key", "vertex" ), ( "f", "float_key", "uniform" ), ( "fv", "vec3f_key", "face varying" ), ( "k", "color_key", "constant" ) ] :
			block = self.__block( rdla, "primvar:{}:{}".format( prototype, name ) )
			self.assertIn( '["{}"] = "{}",'.format( key, name ), block )
			self.assertIn( '["rate"] = "{}",'.format( rate ), block )
		# P and uv go to the mesh itself, and Color4f has no UserData equivalent.
		for name in [ "P", "uv", "c4" ] :
			self.assertNotIn( 'UserData("primvar:{}:{}")'.format( prototype, name ), rdla )

	def testDepthOfField( self ) :

		def cameraBlock( depthOfField, projection = "perspective", sceneScale = None ) :

			fileName = self.temporaryDirectory() / "test.rdla"
			renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
			camera = IECoreScene.Camera()
			camera.setProjection( projection )
			camera.setFocalLength( 35 )
			camera.setFStop( 2 )
			camera.setFocusDistance( 5 )
			camera.parameters()["depthOfField"] = IECore.BoolData( depthOfField )
			renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) )
			renderer.option( "camera", IECore.StringData( "/camera" ) )
			if sceneScale is not None :
				renderer.option( "moonray:scene_scale", IECore.FloatData( sceneScale ) )
			renderer.render()
			del renderer
			rdla = fileName.read_text()
			return self.__block( rdla, "camera:/camera" )

		# The lens radius is Gaffer's ( 0.5 * 35 mm * 0.1 world units per mm / 2 ),
		# and MoonRay's is `focal / dof_aperture / 2` mm, at 10 mm per unit by
		# default.
		block = cameraBlock( True )
		self.assertIn( '["dof"] = true', block )
		self.assertIn( '["dof_focus_distance"] = 5', block )
		aperture = float( re.search( r'\["dof_aperture"\] = ([0-9.e-]+)', block ).group( 1 ) )
		focal = 50.0
		lensRadius = 0.5 * 35 * 0.1 / 2
		self.assertAlmostEqual( focal / aperture / 2 / 10, lensRadius, places = 5 )

		# A metre to a unit.
		block = cameraBlock( True, sceneScale = 1.0 )
		aperture = float( re.search( r'\["dof_aperture"\] = ([0-9.e-]+)', block ).group( 1 ) )
		self.assertAlmostEqual( focal / aperture / 2 / 1000, lensRadius, places = 5 )

		for block in ( cameraBlock( False ), cameraBlock( True, "orthographic" ) ) :
			self.assertNotIn( '"dof"', block )
			self.assertNotIn( '"dof_aperture"', block )

	def testMotionBlur( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		renderer.option( "frame", IECore.IntData( 10 ) )

		# Gaffer's camera shutter is absolute; MoonRay's is relative to the frame,
		# as are its motion steps.
		camera = IECoreScene.Camera()
		camera.setShutter( imath.V2f( 9.6, 10.4 ) )
		renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) )
		renderer.option( "camera", IECore.StringData( "/camera" ) )

		attributes = renderer.attributes( IECore.CompoundObject() )
		times = [ 9.6, 10.0, 10.4 ]

		# Deformation : the last sample's points at the second motion step.
		mesh = IECoreScene.MeshPrimitive.createPlane( imath.Box2f( imath.V2f( -1 ), imath.V2f( 1 ) ) )
		moved = mesh.copy()
		moved["P"] = IECoreScene.PrimitiveVariable(
			IECoreScene.PrimitiveVariable.Interpolation.Vertex,
			IECore.V3fVectorData( [ p + imath.V3f( 0, 0, 1 ) for p in mesh["P"].data ] )
		)
		deforming = renderer.object( "/deforming", [ mesh, mesh, moved ], times, attributes )

		# Transform : the first and last samples.
		moving = renderer.object( "/moving", mesh, attributes )
		moving.transform( [ imath.M44f().translate( imath.V3f( x, 0, 0 ) ) for x in ( 1, 5, 2 ) ], times )

		# Points : velocities from the first sample to the last, in units a
		# second at 24 fps.
		pointInstancer = IECoreScene.PointInstancer( 1 )
		pointInstancer.setPosition( IECore.V3fVectorData( [ imath.V3f( 0 ) ] ) )
		pointInstancer.setPrototypeIndex( IECore.IntVectorData( [ 0 ] ) )
		endInstancer = pointInstancer.copy()
		endInstancer.setPosition( IECore.V3fVectorData( [ imath.V3f( 0, 0.8, 0 ) ] ) )
		prototype = GafferScene.Private.IECoreScenePreview.Renderer.Prototype( [ mesh ], [], attributes )
		instancer = renderer.pointInstancer( "/instancer", [ pointInstancer, endInstancer ], [ 9.6, 10.4 ], [ prototype ], attributes )

		renderer.render()
		del deforming, moving, instancer, attributes
		del renderer

		rdla = fileName.read_text()
		def floats( text, attribute ) :
			value = re.search( r'\["{}"\] = \{{?([^}}\n]*)\}}?,'.format( attribute ), text ).group( 1 )
			value = value.replace( "Vec3(", "" ).replace( ")", "" )
			return [ round( float( v ), 4 ) for v in value.split( "," ) ]

		self.assertEqual( floats( rdla, "motion_steps" ), [ -0.4, 0.4 ] )
		camera = self.__block( rdla, "camera:/camera" )
		self.assertEqual( floats( camera, "mb_shutter_open" ), [ -0.4 ] )
		self.assertEqual( floats( camera, "mb_shutter_close" ), [ 0.4 ] )

		block = self.__block( rdla, "geometry:/deforming" )
		self.assertIn( '["vertex_list_1"] = { Vec3(-1, -1, 1), Vec3(1, -1, 1), Vec3(-1, 1, 1), Vec3(1, 1, 1)}', block )
		self.assertNotIn( "RdlInstancerGeometry(\"geometry:/deforming\")", rdla )

		self.assertIn(
			'["node_xform"] = blur(Mat4(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 1, 0, 0, 1), Mat4(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 2, 0, 0, 1))',
			self.__block( rdla, "geometry:/moving" )
		)

		block = self.__block( rdla, "geometry:/instancer" )
		self.assertEqual( [ round( v, 2 ) for v in floats( block, "velocities" ) ], [ 0, 24, 0 ] )
		self.assertEqual( floats( block, "evaluation_frame" ), [ -0.4 ] )

	def testLightFilters( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		def filterAttributes( className, parameters = {} ) :
			return renderer.attributes( IECore.CompoundObject( { "moonray:lightFilter:filter" : IECoreScene.ShaderNetwork(
				shaders = { "f" : IECoreScene.Shader( className, "moonray:lightFilter", parameters ) }, output = ( "f", "out" )
			) } ) )

		rod = renderer.lightFilter( "/rod", None, filterAttributes( "RodLightFilter", { "width" : IECore.FloatData( 3 ) } ) )
		rod.transform( imath.M44f().translate( imath.V3f( -2, 0, 0 ) ) )
		# No `node_xform` : works in its light's space.
		decay = renderer.lightFilter( "/decay", None, filterAttributes( "DecayLightFilter" ) )
		decay.transform( imath.M44f().translate( imath.V3f( 1, 0, 0 ) ) )
		# Filters for other renderers are ignored.
		self.assertIsNone( renderer.lightFilter( "/other", None, renderer.attributes( IECore.CompoundObject() ) ) )

		lights = {}
		for name in ( "/filtered", "/unfiltered", "/unlinked" ) :
			lights[name] = renderer.light(
				name, None,
				renderer.attributes( IECore.CompoundObject( { "moonray:light" : IECoreScene.ShaderNetwork(
					shaders = { "l" : IECoreScene.Shader( "RectLight", "moonray:light" ) }, output = ( "l", "out" )
				) } ) )
			)
		lights["/filtered"].link( "lightFilters", { decay, rod } )
		lights["/unlinked"].link( "lightFilters", { rod } )
		lights["/unlinked"].link( "lightFilters", None )

		renderer.render()
		del rod, decay, lights
		del renderer

		rdla = fileName.read_text()
		block = self.__block( rdla, "lightFilter:/rod" )
		self.assertIn( '["width"] = 3', block )
		self.assertIn( '["node_xform"] = Mat4(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -2, 0, 0, 1)', block )
		self.assertNotIn( '"on"', block )
		self.assertNotIn( "node_xform", self.__block( rdla, "lightFilter:/decay" ) )

		self.assertRegex(
			self.__block( rdla, "light:/filtered" ),
			r'\["light_filters"\] = \{ ?DecayLightFilter\("lightFilter:/decay"\), RodLightFilter\("lightFilter:/rod"\)\}'
		)
		self.assertNotIn( "light_filters", self.__block( rdla, "light:/unfiltered" ) )
		self.assertNotIn( "light_filters", self.__block( rdla, "light:/unlinked" ) )

	def testOutputHeaders( self ) :

		# `header:` parameters become EXR header attributes. MoonRay skips outputs
		# writing to one file with different Metadata : the file's outputs share
		# one, with all their headers. `float instanceID` renders the instance IDs.

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		renderer.output( "beauty", IECoreScene.Output( "/tmp/a.exr", "exr", "rgba", {
			"header:test:int" : IECore.IntData( 1 ),
			"header:test:string" : IECore.StringData( "a b" ),
		} ) )
		renderer.output( "instanceID", IECoreScene.Output( "/tmp/a.exr", "exr", "float instanceID", {
			"header:test:matrix" : IECore.M44fData( imath.M44f( *range( 1, 17 ) ) ),
		} ) )
		renderer.output( "other", IECoreScene.Output( "/tmp/b.exr", "exr", "rgba", {} ) )
		renderer.render()
		del renderer

		rdla = fileName.read_text()
		metadata = self.__block( rdla, "file:/tmp/a.exr:metadata" )
		self.assertIn( '{"test:int", "int", "1"}', metadata )
		self.assertIn( '{"test:string", "string", "a b"}', metadata )
		self.assertIn( '{"test:matrix", "m44f", "1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16"}', metadata )
		for output in ( "beauty:beauty", "beauty:alpha", "instanceID" ) :
			self.assertIn( '["exr_header_attributes"] = Metadata("file:/tmp/a.exr:metadata")', self.__block( rdla, "output:" + output ) )
		self.assertNotIn( "exr_header_attributes", self.__block( rdla, "output:other:beauty" ) )

		block = self.__block( rdla, "output:instanceID" )
		self.assertIn( '["primitive_attribute"] = "gaffer_instance_id"', block )
		self.assertIn( '["channel_name"] = "instanceID"', block )

	def testPartialSpheres( self ) :

		# Cortex's `zMin` and `zMax` are fractions of the radius, MoonRay's
		# `zmin` and `zmax` lengths, whose defaults would clip spheres of radius
		# over one.

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		attributes = renderer.attributes( IECore.CompoundObject( { "gaffer:automaticInstancing" : IECore.BoolData( False ) } ) )
		with IECore.CapturingMessageHandler() as mh :
			partial = renderer.object( "/partial", IECoreScene.SpherePrimitive( 2, -0.25, 0.75, 270 ), attributes )
			full = renderer.object( "/full", IECoreScene.SpherePrimitive( 3 ), attributes )
		self.assertEqual( mh.messages, [] )
		renderer.render()
		del partial, full, attributes
		del renderer

		rdla = fileName.read_text()
		block = self.__block( rdla, "geometry:/partial" )
		self.assertIn( '["radius"] = 2', block )
		self.assertIn( '["zmin"] = -0.5', block )
		self.assertIn( '["zmax"] = 1.5', block )
		self.assertIn( '["phi_max"] = 270', block )
		block = self.__block( rdla, "geometry:/full" )
		self.assertIn( '["zmin"] = -3', block )
		self.assertIn( '["zmax"] = 3', block )

	def testUserAttributes( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		def attributes( colour, instanced = True ) :
			return renderer.attributes( IECore.CompoundObject( {
				"user:myColor" : IECore.Color3fData( colour ),
				"user:myFloat" : IECore.FloatData( colour[0] ),
				"gaffer:automaticInstancing" : IECore.BoolData( instanced ),
			} ) )

		mesh = IECoreScene.MeshPrimitive.createPlane( imath.Box2f( imath.V2f( -1 ), imath.V2f( 1 ) ) )
		red = renderer.object( "/red", mesh, attributes( imath.Color3f( 1, 0, 0 ) ) )
		green = renderer.object( "/green", mesh, attributes( imath.Color3f( 0, 1, 0 ) ) )
		blue = renderer.object( "/blue", mesh, attributes( imath.Color3f( 0, 0, 1 ), instanced = False ) )
		# An edit : the instance keeps its prototype, and takes the new value.
		self.assertTrue( green.attributes( attributes( imath.Color3f( 0, 0.5, 0 ) ) ) )

		renderer.render()
		del red, green, blue
		del renderer

		rdla = fileName.read_text()

		# Instances share a prototype, and carry their own values, one per instance.
		self.assertEqual( self.__prototype( rdla, "/red" ), self.__prototype( rdla, "/green" ) )
		for name, colour in ( ( "/red", "Rgb(1, 0, 0)" ), ( "/green", "Rgb(0, 0.5, 0)" ) ) :
			block = self.__block( rdla, "geometry:" + name )
			self.assertIn( 'UserData("attribute:geometry:{}:user:myColor")'.format( name ), block )
			userData = self.__block( rdla, "attribute:geometry:{}:user:myColor".format( name ) )
			self.assertIn( '["color_key"] = "user:myColor"', userData )
			self.assertRegex( userData, r'\["color_values_0"\] = \{\s*' + re.escape( colour ) + r',?\s*\}' )
		self.assertIn( '["float_key"] = "user:myFloat"', self.__block( rdla, "attribute:geometry:/red:user:myFloat" ) )

		# Not instanced : a constant on the geometry.
		self.assertIn( 'RdlMeshGeometry("geometry:/blue")', rdla )
		self.assertIn( 'UserData("attribute:geometry:/blue:user:myColor")', self.__block( rdla, "geometry:/blue" ) )
		self.assertIn( '["rate"] = "constant"', self.__block( rdla, "attribute:geometry:/blue:user:myColor" ) )

	def testUSDLightExtras( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		def usdLight( type, parameters = {}, extra = {} ) :
			members = { "light" : IECoreScene.ShaderNetwork(
				shaders = { "l" : IECoreScene.Shader( type, "light", parameters ) }, output = "l"
			) }
			members.update( extra )
			return renderer.attributes( IECore.CompoundObject( members ) )

		lights = []
		lights.append( renderer.light( "/point", None, usdLight( "SphereLight", { "treatAsPoint" : True, "shadow:distance" : 2.0 } ) ) )
		lights.append( renderer.light( "/shadowless", None, usdLight( "SphereLight", { "shadow:enable" : False } ) ) )
		lights.append( renderer.light( "/dome", None, usdLight( "DomeLight" ) ) )
		lights.append( renderer.light( "/portal", None, usdLight( "PortalLight", { "width" : 2.0, "height" : 3.0 } ) ) )

		# A mesh light : the mesh is rendered with its material, to the camera only,
		# and lights the scene through a MeshLight of its own copy, its colour
		# multiplied by the material's emission.
		surface = IECoreScene.ShaderNetwork(
			shaders = { "s" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface", {
				"base" : 0.0, "emission" : 0.5, "emission_color" : imath.Color3f( 1, 1, 0 )
			} ) },
			output = ( "s", "out" )
		)
		mesh = IECoreScene.MeshPrimitive.createPlane( imath.Box2f( imath.V2f( -1 ), imath.V2f( 1 ) ) )
		meshLight = renderer.light( "/meshLight", mesh, usdLight( "MeshLight", { "color" : imath.Color3f( 0, 1, 1 ) }, { "mtlx:surface" : surface } ) )
		meshLight.transform( imath.M44f().translate( imath.V3f( 0, 3, 0 ) ) )
		lights.append( meshLight )
		# Not on a mesh : ignored.
		with IECore.CapturingMessageHandler() as mh :
			self.assertIsNone( renderer.light( "/meshLightSphere", IECoreScene.SpherePrimitive(), usdLight( "MeshLight" ) ) )
		self.assertEqual( [ m.message for m in mh.messages ], [ 'Light "/meshLightSphere" : MeshLight needs a mesh' ] )

		geometry = renderer.object( "/geometry", mesh, renderer.attributes( IECore.CompoundObject() ) )

		renderer.render()
		del lights, meshLight, geometry
		del renderer

		rdla = fileName.read_text()

		block = self.__block( rdla, "light:/point" )
		self.assertIn( '["radius"] = 9.99999975e-05', block )
		# Normalised : MoonRay's default, so not written.
		self.assertNotIn( '["normalized"] = false', block )
		self.assertIn( '["max_shadow_distance"] = 2', block )

		self.assertIn( '["light"] = EnvLight("light:/dome")', self.__block( rdla, "light:/portal" ) )
		self.assertIn( '["width"] = 2', self.__block( rdla, "light:/portal" ) )

		# The shadowless light is in every geometry's ShadowSet.
		prototype = self.__prototype( rdla, "/geometry" )
		shadowSet = re.search( r'\{\s*\w+\("' + prototype + r'"\)[^}]*?(ShadowSet\("[^"]*"\))', rdla )
		self.assertIsNotNone( shadowSet )
		self.assertRegex( rdla, re.escape( shadowSet.group( 1 ) ) + r' \{\s*SphereLight\("light:/shadowless"\),\s*\}' )

		block = self.__block( rdla, "light:/meshLight" )
		self.assertIn( '["geometry"] = RdlMeshGeometry("meshLight:/meshLight")', block )
		self.assertIn( '["color"] = Rgb(0, 0.5, 0)', block )
		self.assertIn( '["node_xform"] = Mat4(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 3, 0, 1)', block )
		block = self.__block( rdla, "geometry:/meshLight" )
		self.assertIn( '["visible_shadow"] = false', block )
		self.assertNotIn( '["visible_in_camera"] = false', block )
		self.assertIn( 'RdlMeshGeometry("geometry:/meshLight")', self.__block( rdla, "__layer" ) )
		self.assertNotIn( "meshLight:/meshLight", self.__block( rdla, "__layer" ) )

	def testUSDLightMoonRayParameters( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		# `moonray:` parameters of a USD light (USD's `inputs:moonray:<name>`) are
		# set on the MoonRay light as they are : `moonray:label` names it in light
		# path expressions (light groups).
		lights = []
		for name, type, parameters in [
			( "/key", "RectLight", { "moonray:label" : "key", "moonray:max_shadow_distance" : 5.0 } ),
			( "/dome", "DomeLight", { "moonray:label" : "dome" } ),
			( "/plain", "SphereLight", {} ),
		] :
			attributes = renderer.attributes( IECore.CompoundObject( { "light" : IECoreScene.ShaderNetwork(
				shaders = { "l" : IECoreScene.Shader( type, "light", parameters ) }, output = "l"
			) } ) )
			lights.append( renderer.light( name, None, attributes ) )

		renderer.render()
		del lights
		del renderer

		rdla = fileName.read_text()
		block = self.__block( rdla, "light:/key" )
		self.assertIn( '["label"] = "key"', block )
		self.assertIn( '["max_shadow_distance"] = 5', block )
		self.assertIn( '["label"] = "dome"', self.__block( rdla, "light:/dome" ) )
		self.assertNotIn( '["label"]', self.__block( rdla, "light:/plain" ) )

	def testLightLinking( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		lights = {}
		for name in ( "/red", "/green" ) :
			lights[name] = renderer.light(
				name, None,
				renderer.attributes( IECore.CompoundObject( { "moonray:light" : IECoreScene.ShaderNetwork(
					shaders = { "l" : IECoreScene.Shader( "DistantLight", "moonray:light" ) }, output = ( "l", "out" )
				) } ) )
			)

		attributes = renderer.attributes( IECore.CompoundObject() )
		mesh = IECoreScene.MeshPrimitive.createPlane( imath.Box2f( imath.V2f( -1 ), imath.V2f( 1 ) ) )
		objects = { name : renderer.object( name, mesh, attributes ) for name in ( "/all", "/redA", "/redB", "/noShadows", "/greenShadow" ) }
		sphere = renderer.object( "/sphere", IECoreScene.SpherePrimitive(), attributes )

		red = { lights["/red"] }
		objects["/redA"].link( "lights", red )
		objects["/redB"].link( "lights", red )
		objects["/noShadows"].link( "shadowedLights", set() )
		objects["/greenShadow"].link( "shadowedLights", { lights["/green"] } )
		sphere.link( "lights", red )

		renderer.render()
		del objects, sphere, lights, attributes
		del renderer

		rdla = fileName.read_text()
		def assignment( geometry ) :
			m = re.search( r'\{{ *\w+\("{}"\), *"[^"]*", *\w+\("[^"]*"\), *(\w+\("[^"]*"\)|undef\(\)), *(\w+\("[^"]*"\)|undef\(\)), *(\w+\("[^"]*"\)|undef\(\)), *(\w+\("[^"]*"\)|undef\(\)), *(\w+\("[^"]*"\)|undef\(\))'.format( re.escape( geometry ) ), rdla )
			self.assertIsNotNone( m, geometry )
			# Light set and shadow set.
			return m.group( 1 ), m.group( 5 )

		prototypes = { name : self.__prototype( rdla, name ) for name in ( "/all", "/redA", "/redB", "/noShadows", "/greenShadow" ) }
		# Objects linked alike share a prototype; others get their own.
		self.assertEqual( prototypes["/redA"], prototypes["/redB"] )
		self.assertEqual( len( set( prototypes.values() ) ), 4 )

		self.assertEqual( assignment( prototypes["/all"] ), ( 'LightSet("__lightSet")', "undef()" ) )

		lightSet, shadowSet = assignment( prototypes["/redA"] )
		self.assertEqual( shadowSet, "undef()" )
		self.assertRegex( rdla, re.escape( lightSet ) + r' \{\s*DistantLight\("light:/red"\),\s*\}' )
		self.assertEqual( assignment( "geometry:/sphere" )[0], lightSet )

		# The shadow set lists the lights an object casts no shadow from.
		lightSet, shadowSet = assignment( prototypes["/noShadows"] )
		self.assertEqual( lightSet, 'LightSet("__lightSet")' )
		self.assertRegex( rdla, re.escape( shadowSet ) + r' \{\s*DistantLight\("light:/green"\),\s*DistantLight\("light:/red"\),\s*\}' )
		lightSet, shadowSet = assignment( prototypes["/greenShadow"] )
		self.assertRegex( rdla, re.escape( shadowSet ) + r' \{\s*DistantLight\("light:/red"\),\s*\}' )

	def testPointInstancer( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		pointInstancer = IECoreScene.PointInstancer( 4 )
		pointInstancer.setPosition( IECore.V3fVectorData( [ imath.V3f( i, 0, 0 ) for i in range( 4 ) ] ) )
		pointInstancer.setPrototypeIndex( IECore.IntVectorData( [ 0, 1, 0, 2 ] ) )
		pointInstancer.setID( IECore.Int64VectorData( [ 10, 11, 12, 13 ] ) )
		pointInstancer["invisibleIds"] = IECoreScene.PrimitiveVariable(
			IECoreScene.PrimitiveVariable.Interpolation.Constant, IECore.Int64VectorData( [ 12 ] )
		)
		pointInstancer["myColor"] = IECoreScene.PrimitiveVariable(
			IECoreScene.PrimitiveVariable.Interpolation.Vertex,
			IECore.Color3fVectorData( [ imath.Color3f( i, 0, 0 ) for i in range( 4 ) ] )
		)

		attributes = renderer.attributes( IECore.CompoundObject() )
		mesh = IECoreScene.MeshPrimitive.createPlane( imath.Box2f( imath.V2f( -0.4 ), imath.V2f( 0.4 ) ) )
		Prototype = GafferScene.Private.IECoreScenePreview.Renderer.Prototype
		with IECore.CapturingMessageHandler() as mh :
			instancer = renderer.pointInstancer(
				"/instancer", [ pointInstancer ], [ 0.0 ],
				[
					Prototype( [ mesh ], [ 0.0 ], attributes ),
					Prototype( [ IECoreScene.SpherePrimitive( 0.4 ) ], [ 0.0 ], attributes ),
					# Not instanceable : its point is left out.
					Prototype( [ IECoreScene.Camera() ], [ 0.0 ], attributes ),
				],
				attributes
			)
		self.assertEqual( [ m.message for m in mh.messages ], [ '"/instancer" : prototype 2 is a Camera, which can\'t be instanced : its points are not rendered' ] )
		self.assertIsNotNone( instancer )
		instancer.assignID( 5 )
		# An automatic instance shares the mesh prototype.
		plane = renderer.object( "/plane", mesh, attributes )

		renderer.render()
		del instancer, plane, attributes
		del renderer

		rdla = fileName.read_text()
		block = self.__block( rdla, "geometry:/instancer" )
		self.assertIn( 'RdlInstancerGeometry("geometry:/instancer")', rdla )
		references = re.search( r'\["references"\] = \{([^}]*)\}', block ).group( 1 )
		prototypes = re.findall( r'\w+\("([^"]+)"\)', references )
		self.assertEqual( len( prototypes ), 2 )
		self.assertIn( 'RdlMeshGeometry("{}")'.format( prototypes[0] ), rdla )
		self.assertIn( 'SphereGeometry("{}")'.format( prototypes[1] ), rdla )
		self.assertEqual( self.__prototype( rdla, "/plane" ), prototypes[0] )

		self.assertEqual( len( re.findall( r"Mat4\(", re.search( r'\["xform_list"\] = \{([^}]*)\}', block ).group( 1 ) ) ), 4 )
		self.assertIn( '["ref_indices"] = { 0, 1, 0, 0}', block )
		# The hidden point, and the one whose prototype can't be instanced.
		self.assertIn( '["disable_indices"] = { 2, 3}', block )

		# A value for each instance.
		self.assertRegex( rdla, r'UserData\("primvar:geometry:/instancer:myColor"\) \{[^}]*"color_key"\] = "myColor"' )
		self.assertRegex( rdla, r'UserData\("id:geometry:/instancer"\) \{[^}]*\["float_values_0"\] = \{ 5, 5, 5, 5\}' )

	def testInstancing( self ) :

		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )

		def material( r ) :
			return IECoreScene.ShaderNetwork(
				shaders = { "m" : IECoreScene.Shader( "DwaBaseMaterial", "moonray:surface", { "albedo" : imath.Color3f( r, 0, 0 ) } ) },
				output = ( "m", "out" )
			)

		mesh = IECoreScene.MeshPrimitive.createPlane( imath.Box2f( imath.V2f( -1 ), imath.V2f( 1 ) ) )
		red = renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material( 1 ) } ) )
		objects = {}
		for name, object, attributes in [
			( "/a", mesh, red ),
			( "/b", mesh.copy(), renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material( 1 ) } ) ) ),
			( "/c", mesh, red ),
			# Another material : another prototype.
			( "/d", mesh, renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material( 0.5 ) } ) ) ),
			# Another geometry attribute : another prototype.
			( "/e", mesh, renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material( 1 ), "moonray:visible_shadow" : IECore.BoolData( False ) } ) ) ),
			# Not instanced.
			( "/f", mesh, renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material( 1 ), "gaffer:automaticInstancing" : IECore.BoolData( False ) } ) ) ),
			( "/sphere", IECoreScene.SpherePrimitive( 1 ), red ),
		] :
			objects[name] = renderer.object( name, object, attributes )
			objects[name].transform( imath.M44f().translate( imath.V3f( len( objects ), 0, 0 ) ) )

		# An edit an instance can take keeps it; one that changes what the
		# prototype holds needs a new object.
		self.assertTrue( objects["/a"].attributes( renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material( 1 ) } ) ) ) )
		self.assertFalse( objects["/c"].attributes( renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material( 0.25 ) } ) ) ) )
		self.assertFalse( objects["/a"].attributes( renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material( 1 ), "gaffer:automaticInstancing" : IECore.BoolData( False ) } ) ) ) )
		self.assertFalse( objects["/f"].attributes( red ) )
		self.assertTrue( objects["/sphere"].attributes( red ) )

		renderer.render()
		del objects, renderer

		rdla = fileName.read_text()
		prototypes = { n : self.__prototype( rdla, n ) for n in [ "/a", "/b", "/c", "/d", "/e" ] }
		self.assertEqual( prototypes["/a"], prototypes["/b"] )
		self.assertEqual( prototypes["/a"], prototypes["/c"] )
		self.assertEqual( len( set( prototypes.values() ) ), 3 )
		# Definition, set and layer for each prototype, and five references.
		self.assertEqual( rdla.count( 'RdlMeshGeometry("prototype:' ), 3 * 3 + 5 )

		instancer = self.__block( rdla, "geometry:/b" )
		self.assertIn( '["node_xform"] = Mat4(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 2, 0, 0, 1)', instancer )
		self.assertIn( '["method"] = "xform list"', instancer )
		self.assertIn( '["xform_list"] = { Mat4(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)}', instancer )
		# The prototype is at the origin, and holds the geometry attributes.
		self.assertNotIn( "node_xform", self.__block( rdla, prototypes["/a"] ) )
		self.assertIn( '["visible_shadow"] = false', self.__block( rdla, prototypes["/e"] ) )

		# The prototypes carry the materials.
		self.assertRegex( rdla, r'RdlMeshGeometry\("{}"\), "", DwaBaseMaterial\("shader:[0-9a-f]+/m"\)'.format( prototypes["/a"] ) )
		materialOf = lambda n : re.search( r'RdlMeshGeometry\("{}"\), "", DwaBaseMaterial\("(shader:[0-9a-f]+)/m"\)'.format( prototypes[n] ), rdla ).group( 1 )
		self.assertNotEqual( materialOf( "/a" ), materialOf( "/d" ) )
		self.assertEqual( materialOf( "/a" ), materialOf( "/e" ) )

		self.assertIn( 'RdlMeshGeometry("geometry:/f")', rdla )
		self.assertIn( 'SphereGeometry("geometry:/sphere")', rdla )

	@unittest.skipIf( not os.environ.get( "GAFFERMOONRAY_MOONRAY" ), "GAFFERMOONRAY_MOONRAY not set" )
	def testBatchInstancing( self ) :

		imageFileName = self.temporaryDirectory() / "test.exr"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "" )
		renderer.output( "beauty", IECoreScene.Output( str( imageFileName ), "exr", "rgba", {} ) )
		renderer.output( "id", IECoreScene.Output( str( imageFileName ), "exr", "float id", { "filter" : "closest" } ) )
		renderer.option( "camera", IECore.StringData( "/camera" ) )
		camera = IECoreScene.Camera()
		camera.setProjection( "perspective" )
		camera.setResolution( imath.V2i( 96, 32 ) )
		renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) ).transform(
			imath.M44f().translate( imath.V3f( 0, 0, 4 ) )
		)

		def attributes( r, g, b ) :
			return renderer.attributes( IECore.CompoundObject( { "moonray:surface" : IECoreScene.ShaderNetwork(
				shaders = { "m" : IECoreScene.Shader( "DwaBaseMaterial", "moonray:surface", { "albedo" : imath.Color3f( r, g, b ), "specular" : 0.0 } ) },
				output = ( "m", "out" )
			) } ) )

		# Two instances of one red plane, and a blue one of the same mesh.
		mesh = IECoreScene.MeshPrimitive.createPlane( imath.Box2f( imath.V2f( -0.4 ), imath.V2f( 0.4 ) ) )
		red = attributes( 1, 0, 0 )
		planes = []
		for i, ( x, a ) in enumerate( [ ( -1.2, red ), ( 0, red ), ( 1.2, attributes( 0, 0, 1 ) ) ] ) :
			plane = renderer.object( "/plane{}".format( i ), mesh, a )
			plane.transform( imath.M44f().translate( imath.V3f( x, 0, 0 ) ) )
			plane.assignID( i + 1 )
			planes.append( plane )
		light = renderer.light(
			"/light", None,
			renderer.attributes( IECore.CompoundObject( { "moonray:light" : IECoreScene.ShaderNetwork(
				shaders = { "l" : IECoreScene.Shader( "EnvLight", "moonray:light", {} ) },
				output = ( "l", "out" )
			) } ) )
		)
		renderer.render()
		del planes, light, renderer

		image = IECore.Reader.create( str( imageFileName ) ).read()
		width = image.dataWindow.size().x + 1
		pixel = lambda c, x : image[c][16 * width + x]
		# The planes cover pixels 29-37, 43-52 and 58-66.
		left, middle, right = 33, 48, 62
		for x, plane in [ ( left, 1 ), ( middle, 2 ), ( right, 3 ) ] :
			self.assertEqual( pixel( "A", x ), 1 )
			self.assertEqual( struct.unpack( "I", struct.pack( "f", pixel( "id", x ) ) )[0], plane )
		for x in ( left, middle ) :
			self.assertGreater( pixel( "R", x ), 0.5 )
			self.assertLess( pixel( "B", x ), 0.05 )
		self.assertGreater( pixel( "B", right ), 0.5 )
		self.assertLess( pixel( "R", right ), 0.05 )
		# Nothing at the origin of the prototypes but the middle instance.
		self.assertEqual( pixel( "A", 40 ), 0 )

	@unittest.skipIf( not os.environ.get( "GAFFERMOONRAY_MOONRAY" ), "GAFFERMOONRAY_MOONRAY not set" )
	def testBatchPrimitiveVariables( self ) :

		imageFileName = self.temporaryDirectory() / "test.exr"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "" )
		renderer.output( "beauty", IECoreScene.Output( str( imageFileName ), "exr", "rgba", {} ) )
		for name, data in [ ( "Cd", "color primvar:Cd" ), ( "f", "float primvar:f" ), ( "fv", "vector primvar:fv" ), ( "k", "color primvar:k" ) ] :
			renderer.output( name, IECoreScene.Output( str( imageFileName ), "exr", data, { "filter" : "closest" } ) )
		renderer.option( "camera", IECore.StringData( "/camera" ) )
		camera = IECoreScene.Camera()
		camera.setProjection( "perspective" )
		camera.setResolution( imath.V2i( 64, 64 ) )
		renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) ).transform(
			imath.M44f().translate( imath.V3f( 0, 0, 3 ) )
		)

		# A MaterialX graph reading "Cd".
		material = IECoreScene.ShaderNetwork(
			shaders = {
				"g" : IECoreScene.Shader( "ND_geompropvalue_color3", "osl:shader", { "geomprop" : "Cd" } ),
				"s" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "osl:surface", { "specular" : 0.0 } ),
			},
			connections = [ ( ( "g", "out" ), ( "s", "base_color" ) ) ],
			output = ( "s", "out" )
		)
		plane = renderer.object( "/plane", self.__primitiveVariablesPlane(), renderer.attributes( IECore.CompoundObject( { "mtlx:surface" : material } ) ) )
		light = renderer.light(
			"/light", None,
			renderer.attributes( IECore.CompoundObject( { "moonray:light" : IECoreScene.ShaderNetwork(
				shaders = { "l" : IECoreScene.Shader( "EnvLight", "moonray:light", {} ) },
				output = ( "l", "out" )
			) } ) )
		)
		renderer.render()
		del plane, light, renderer

		image = IECore.Reader.create( str( imageFileName ) ).read()
		width = image.dataWindow.size().x + 1
		left = 32 * width + 26
		right = 32 * width + 38

		self.assertEqual( [ image["Cd." + c][left] for c in "RGB" ], [ 1, 0, 0 ] )
		self.assertGreater( image["Cd.B"][right], 0.5 ) # Interpolated towards blue.
		self.assertEqual( image["f"][left], 0.25 )
		self.assertEqual( image["f"][right], 0.75 )
		for c, v in zip( "RGB", ( 0.5, 0.25, 0.125 ) ) :
			self.assertAlmostEqual( image["fv." + c][right], v, places = 5 )
		self.assertEqual( [ round( image["k." + c][left], 5 ) for c in "RGB" ], [ 0.1, 0.2, 0.3 ] )
		# The MaterialX graph sees "Cd" : a red left face.
		self.assertGreater( image["R"][left], 0.5 )
		self.assertLess( image["B"][left], 0.05 )
		self.assertGreater( image["B"][right], image["B"][left] )

	@unittest.skipIf( not IECoreMoonRayTest.canRenderInteractively(), "MoonRay can't render interactively here" )
	def testInteractiveArrasAOVs( self ) :

		def stable( handle, channel, previous = None ) :
			# The centre pixel once it is no longer `previous`, and has stopped changing.
			last = None
			stableSince = time.time()
			start = time.time()
			while time.time() - start < 60 :
				time.sleep( 0.1 )
				image = IECoreImage.ImageDisplayDriver.storedImage( handle )
				if image is None or channel not in image :
					continue
				size = image.dataWindow.size() + imath.V2i( 1 )
				value = image[channel][( size.y // 2 ) * size.x + size.x // 2]
				if value == previous :
					continue
				if value != last :
					last = value
					stableSince = time.time()
				elif time.time() - stableSince > 1.5 :
					return value
			self.fail( "No stable image for {}".format( handle ) )

		def output( name, data, parameters = {} ) :
			renderer.output(
				name,
				IECoreScene.Output(
					name, "ieDisplay", data,
					dict( { "driverType" : "ImageDisplayDriver", "handle" : "moonRayArrasAOVTest:" + name, "updateInteractively" : True }, **parameters )
				)
			)

		messageHandler = IECore.CapturingMessageHandler()
		renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
			"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Interactive, "", messageHandler
		)
		output( "beauty", "rgba" )
		output( "diffuse", "lpe C<RD>.*[LO]", { "layerName" : "diffuseLayer" } )
		output( "N", "normal N" )
		output( "id", "float id" )

		camera = IECoreScene.Camera()
		camera.setResolution( imath.V2i( 64, 48 ) )
		renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) ).transform(
			imath.M44f().translate( imath.V3f( 0, 0, 5 ) )
		)
		renderer.option( "camera", IECore.StringData( "/camera" ) )

		sphere = renderer.object( "/sphere", IECoreScene.MeshPrimitive.createSphere( 1, divisions = imath.V2i( 32 ) ), renderer.attributes( IECore.CompoundObject() ) )
		sphere.assignID( 42 )
		light = renderer.light(
			"/light", None,
			renderer.attributes( IECore.CompoundObject( { "light" : IECoreScene.ShaderNetwork(
				shaders = { "l" : IECoreScene.Shader( "DistantLight", "light", { "intensity" : 2.0, "normalize" : True } ) },
				output = ( "l", "out" )
			) } ) )
		)
		renderer.render()

		self.assertGreater( stable( "moonRayArrasAOVTest:diffuse", "diffuseLayer.R" ), 0.1 )
		self.assertAlmostEqual( stable( "moonRayArrasAOVTest:N", "N.B" ), 1, delta = 0.01 )
		# The Viewer reads IDs as the bits of a `uint32_t`.
		self.assertEqual( struct.unpack( "I", struct.pack( "f", stable( "moonRayArrasAOVTest:id", "id" ) ) )[0], 42 )
		image = IECoreImage.ImageDisplayDriver.storedImage( "moonRayArrasAOVTest:id" )
		self.assertEqual( image["id"][0], 0 )

		# Outputs can be added while rendering.
		renderer.pause()
		output( "P", "point P" )
		renderer.render()
		self.assertAlmostEqual( stable( "moonRayArrasAOVTest:P", "P.B", previous = 0 ), -4, delta = 0.05 )

		del sphere, light, renderer

		self.assertEqual( [ m.message for m in messageHandler.messages if m.level <= IECore.Msg.Level.Warning ], [] )

	def __writeTextures( self, directoryName = "textures" ) :

		import OpenImageIO

		directory = self.temporaryDirectory() / directoryName
		directory.mkdir()

		def write( name, colour, texture = False ) :
			image = OpenImageIO.ImageBuf( OpenImageIO.ImageSpec( 16, 8, 3, "uint8" ) )
			OpenImageIO.ImageBufAlgo.fill( image, colour )
			if texture :
				config = OpenImageIO.ImageSpec()
				config.attribute( "maketx:oiio_options", 1 )
				self.assertTrue( OpenImageIO.ImageBufAlgo.make_texture( OpenImageIO.MakeTxTexture, image, str( directory / name ), config ) )
			else :
				self.assertTrue( image.write( str( directory / name ) ) )

		write( "green.png", ( 0, 1, 0 ) )
		write( "tile.1001.png", ( 1, 0, 0 ) )
		write( "tile.1002.png", ( 0, 0, 1 ) )
		write( "tiled.tif", ( 1, 1, 1 ), texture = True )

		return directory

	def __textureScene( self, renderer, imageFileName, textures ) :

		renderer.output( "beauty", IECoreScene.Output( str( imageFileName ), "exr", "rgba", {} ) )
		renderer.option( "camera", IECore.StringData( "/camera" ) )
		renderer.option( "moonray:pixel_samples", IECore.IntData( 1 ) )

		camera = IECoreScene.Camera()
		camera.setResolution( imath.V2i( 32, 24 ) )
		renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) ).transform(
			imath.M44f().translate( imath.V3f( 0, 0, 5 ) )
		)

		# A UDIM texture on the sphere, through an ImageMap.
		material = IECoreScene.ShaderNetwork(
			shaders = {
				"m" : IECoreScene.Shader( "DwaBaseMaterial", "moonray:surface", {} ),
				"t" : IECoreScene.Shader( "ImageMap", "moonray:shader", { "texture" : str( textures / "tile.<UDIM>.png" ) } ),
			},
			connections = [ ( ( "t", "" ), ( "m", "albedo" ) ) ],
			output = ( "m", "out" )
		)
		renderer.object( "/sphere", IECoreScene.SpherePrimitive( 0.5 ), renderer.attributes( IECore.CompoundObject( { "moonray:surface" : material } ) ) )

		def light( name, type, **parameters ) :
			network = IECoreScene.ShaderNetwork( shaders = { "l" : IECoreScene.Shader( type, "moonray:light", parameters ) }, output = ( "l", "out" ) )
			renderer.light( name, None, renderer.attributes( IECore.CompoundObject( { "moonray:light" : network } ) ) )

		# The green background shows the `.tx` copy is read.
		light( "/dome", "EnvLight", texture = str( textures / "green.png" ), visible_in_camera = 1 )
		# Already a texture : used as it is.
		light( "/tiled", "RectLight", texture = str( textures / "tiled.tif" ) )
		# Missing : warns, and keeps its path.
		light( "/missing", "RectLight", texture = str( textures / "missing.png" ) )

	@unittest.skipIf( not os.environ.get( "GAFFERMOONRAY_MOONRAY" ), "GAFFERMOONRAY_MOONRAY not set" )
	def testTextureCache( self ) :

		import OpenImageIO

		textures = self.__writeTextures()
		cache = self.temporaryDirectory() / "txCache"
		imageFileName = self.temporaryDirectory() / "test.exr"

		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "" )
		renderer.option( "moonray:process:txCachePath", IECore.StringData( str( cache ) ) )
		self.__textureScene( renderer, imageFileName, textures )
		with IECore.CapturingMessageHandler() as mh :
			renderer.render()
		del renderer

		def cached( name ) :
			return cache / ( textures / name ).relative_to( textures.anchor ).with_name( name + ".tx" )

		for name in [ "green.png", "tile.1001.png", "tile.1002.png" ] :
			tx = cached( name )
			self.assertTrue( tx.exists(), tx )
			# Tiled and MIP-mapped, with the source's modification time.
			i = OpenImageIO.ImageInput.open( str( tx ) )
			self.assertEqual( i.spec().tile_width, 64 )
			self.assertTrue( i.seek_subimage( 0, 1 ) )
			i.close()
			self.assertEqual( os.path.getmtime( tx ), os.path.getmtime( textures / name ) )

		self.assertFalse( cached( "tiled.tif" ).exists() )
		self.assertFalse( cached( "missing.png" ).exists() )

		# MoonRay warns about the missing file too.
		warnings = [ m.message for m in mh.messages if m.level <= IECore.Msg.Level.Warning and "missing.png" not in m.message ]
		self.assertEqual( warnings, [] )
		cacheWarnings = [ m.message for m in mh.messages if m.context == "IECoreMoonRay::TextureCache" ]
		self.assertEqual( len( cacheWarnings ), 2, cacheWarnings ) # The missing file, and "Made 3"
		self.assertTrue( any( "Can't make a .tx texture" in m and "missing.png" in m for m in cacheWarnings ) )
		self.assertTrue( any( "Made 3 .tx textures" in m.message for m in mh.messages ) )

		image = IECore.Reader.create( str( imageFileName ) ).read()
		corner = [ image[c][0] for c in "RGB" ]
		self.assertGreater( corner[1], 0.5 )
		self.assertLess( corner[0], 0.01 )

		# A second render reuses the copies.
		mtime = os.path.getmtime( cached( "green.png" ) )
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "" )
		renderer.option( "moonray:process:txCachePath", IECore.StringData( str( cache ) ) )
		self.__textureScene( renderer, imageFileName, textures )
		with IECore.CapturingMessageHandler() as mh :
			renderer.render()
		del renderer
		self.assertFalse( any( "Made" in m.message for m in mh.messages ) )
		self.assertEqual( os.path.getmtime( cached( "green.png" ) ), mtime )

	@unittest.skipIf( not os.environ.get( "GAFFERMOONRAY_MOONRAY" ), "GAFFERMOONRAY_MOONRAY not set" )
	def testNonASCIIFileNames( self ) :

		for name in ( "ünï cödé", "Жук", "日本語" ) :
			with self.subTest( name = name ) :

				textures = self.__writeTextures( name )
				imageFileName = textures / ( name + ".exr" )
				renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "" )
				renderer.option( "moonray:process:txCachePath", IECore.StringData( str( self.temporaryDirectory() / "cache" / name ) ) )
				self.__textureScene( renderer, imageFileName, textures )
				with IECore.CapturingMessageHandler() as mh :
					renderer.render()
				del renderer

				# The scene has a missing texture, which is the only one to warn about.
				warnings = [ m.message for m in mh.messages if m.level <= IECore.Msg.Level.Warning and "missing.png" not in m.message ]
				self.assertEqual( warnings, [] )

				# Green, from the background's texture.
				self.assertTrue( imageFileName.is_file() )
				image = IECore.Reader.create( str( imageFileName ) ).read()
				self.assertGreater( image["G"][0], 0.5 )
				self.assertLess( image["R"][0], 0.01 )

	def testTextureCacheDisabled( self ) :

		textures = self.__writeTextures()
		cache = self.temporaryDirectory() / "txCache"
		fileName = self.temporaryDirectory() / "test.rdla"

		# Scene descriptions keep the authored paths.
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		renderer.option( "moonray:process:txCachePath", IECore.StringData( str( cache ) ) )
		self.__textureScene( renderer, self.temporaryDirectory() / "test.exr", textures )
		renderer.render()
		del renderer
		self.assertIn( self.__quoted( textures / "green.png" ), fileName.read_text() )
		self.assertFalse( cache.exists() )

		# So do renders with `autoTx` off.
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "" )
		renderer.option( "moonray:process:txCachePath", IECore.StringData( str( cache ) ) )
		renderer.option( "moonray:process:autoTx", IECore.BoolData( False ) )
		self.__textureScene( renderer, self.temporaryDirectory() / "test.exr", textures )
		with IECore.CapturingMessageHandler() as mh :
			renderer.render()
		del renderer
		self.assertFalse( cache.exists() )
		self.assertEqual( [ m.message for m in mh.messages if m.context == "IECoreMoonRay::TextureCache" ], [] )

	@staticmethod
	def __smokeVolume( absorption = imath.V3f( 0.1 ), scattering = imath.V3f( 0.4, 0.3, 0.2 ), emission = None ) :

		# A MaterialX volume reading the VDB's density, as USD exports from Houdini do.
		shaders = {
			"volume" : IECoreScene.Shader( "ND_volume", "volume" ),
			"vdf" : IECoreScene.Shader( "ND_anisotropic_vdf", "shader", { "absorption" : absorption, "anisotropy" : 0.3 } ),
			"density" : IECoreScene.Shader( "ND_geompropvalue_float", "shader", { "geomprop" : "density", "default" : 0.0 } ),
			"scattering" : IECoreScene.Shader( "ND_multiply_vector3FA", "shader", { "in1" : scattering } ),
		}
		connections = [
			( ( "vdf", "out" ), ( "volume", "vdf" ) ),
			( ( "density", "out" ), ( "scattering", "in2" ) ),
			( ( "scattering", "out" ), ( "vdf", "scattering" ) ),
		]
		if emission is not None :
			shaders["edf"] = IECoreScene.Shader( "ND_uniform_edf", "shader", { "color" : emission } )
			connections.append( ( ( "edf", "out" ), ( "volume", "edf" ) ) )
		return IECoreScene.ShaderNetwork( shaders = shaders, connections = connections, output = ( "volume", "out" ) )

	def testVDBMaterialXVolume( self ) :

		# A VDB is a VdbGeometry reading its file. Its MaterialX volume becomes a BaseVolume
		# whose extinction is divided by the density grid, which MoonRay multiplies it by,
		# and the `geompropvalue` reading the grid an OpenVdbMap on the geometry.

		import IECoreVDB

		vdbFileName = pathlib.Path( os.environ["GAFFER_ROOT"] ) / "python" / "GafferVDBTest" / "data" / "smoke.vdb"
		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		with IECore.CapturingMessageHandler() as mh :
			renderer.object(
				"/smoke", IECoreVDB.VDBObject( str( vdbFileName ) ),
				renderer.attributes( IECore.CompoundObject( { "mtlx:volume" : self.__smokeVolume( emission = imath.Color3f( 0.5, 0, 0 ) ) } ) )
			)
			renderer.render()
			del renderer

		self.assertEqual( mh.messages, [] )
		rdla = fileName.read_text()

		geometry = self.__block( rdla, "geometry:/smoke" )
		self.assertIn( 'VdbGeometry("geometry:/smoke")', rdla )
		self.assertIn( '["model"] = {}'.format( self.__quoted( vdbFileName ) ), geometry )
		# "density", the default, which the file leaves out.
		self.assertNotIn( '["density_grid"]', geometry )

		volumeName = re.search( r'BaseVolume\("(volume:[0-9a-f]+/volume)"\)', rdla ).group( 1 )
		volume = self.__block( rdla, volumeName )
		self.assertIn( '["anisotropy"] = 0.3', volume )
		self.assertIn( '["emission_color"] = Rgb(0.5, 0, 0)', volume )
		self.assertIn( 'ND_divide_color3("{}.attenuation")'.format( volumeName ), volume )
		self.assertIn( 'ND_divide_color3("{}.albedo")'.format( volumeName ), volume )

		# The extinction is divided by the density grid.
		attenuation = self.__block( rdla, volumeName + ".attenuation" )
		self.assertIn( 'ND_max_color3FA("{}.densityNonZero")'.format( volumeName ), attenuation )
		maps = re.findall( r'OpenVdbMap\("([^"]+)"\)', rdla )
		self.assertEqual( len( set( maps ) ), 2 )
		for m in set( maps ) :
			block = self.__block( rdla, m )
			self.assertIn( '["grid_name"] = "density"', block )
			self.assertIn( '["openvdb_geometry"] = VdbGeometry("geometry:/smoke")', block )
			self.assertIn( '["vdb_source"] = "from OpenVdbGeometry"', block )

		# The volume is assigned to the geometry.
		# With the volume, and no material : MoonRay would render the VDB's bounds as a surface.
		layer = self.__block( rdla, "__layer" )
		self.assertIn( '{{VdbGeometry("geometry:/smoke"), "", undef(), LightSet("__lightSet"), undef(), BaseVolume("{}")'.format( volumeName ), layer )

	def testVDBUnsupportedVolume( self ) :

		import IECoreVDB

		vdbFileName = pathlib.Path( os.environ["GAFFER_ROOT"] ) / "python" / "GafferVDBTest" / "data" / "smoke.vdb"
		fileName = self.temporaryDirectory() / "test.rdla"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.SceneDescription, fileName )
		with IECore.CapturingMessageHandler() as mh :
			renderer.object(
				"/smoke", IECoreVDB.VDBObject( str( vdbFileName ) ),
				renderer.attributes( IECore.CompoundObject( { "mtlx:volume" : IECoreScene.ShaderNetwork(
					shaders = {
						"volume" : IECoreScene.Shader( "ND_volume", "volume" ),
						"vdf" : IECoreScene.Shader( "ND_mix_vdf", "shader" ),
					},
					connections = [ ( ( "vdf", "out" ), ( "volume", "vdf" ) ) ],
					output = ( "volume", "out" )
				) } ) )
			)
			renderer.render()
			del renderer

		self.assertEqual( len( mh.messages ), 1 )
		self.assertIn( '"ND_mix_vdf" isn\'t supported by MoonRay', mh.messages[0].message )
		self.assertNotIn( "BaseVolume(", fileName.read_text() )

	@unittest.skipIf( not os.environ.get( "GAFFERMOONRAY_MOONRAY" ), "GAFFERMOONRAY_MOONRAY not set" )
	def testBatchRenderVDBVolume( self ) :

		import IECoreVDB

		vdbFileName = pathlib.Path( os.environ["GAFFER_ROOT"] ) / "python" / "GafferVDBTest" / "data" / "smoke.vdb"
		imageFileName = self.temporaryDirectory() / "test.exr"
		renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "" )
		renderer.output( "beauty", IECoreScene.Output( str( imageFileName ), "exr", "rgba", {} ) )
		renderer.option( "camera", IECore.StringData( "/camera" ) )
		renderer.option( "moonray:pixel_samples", IECore.IntData( 2 ) )

		camera = IECoreScene.Camera()
		camera.setProjection( "perspective" )
		camera.setFocalLength( 35 )
		camera.setAperture( imath.V2f( 36, 24 ) )
		camera.setResolution( imath.V2i( 64, 48 ) )
		camera.setClippingPlanes( imath.V2f( 0.1, 1000 ) )
		renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) ).transform(
			imath.M44f().translate( imath.V3f( 0, 0, 5 ) )
		)

		# The smoke is about 100 units high : scale it into view.
		renderer.object(
			"/smoke", IECoreVDB.VDBObject( str( vdbFileName ) ),
			renderer.attributes( IECore.CompoundObject( { "mtlx:volume" : self.__smokeVolume( emission = imath.Color3f( 2, 0, 0 ) ) } ) )
		).transform( imath.M44f().translate( imath.V3f( 0.3, -1.6, 0 ) ) * imath.M44f().scale( imath.V3f( 0.04 ) ) )

		light = IECoreScene.ShaderNetwork(
			shaders = { "l" : IECoreScene.Shader( "EnvLight", "moonray:light", { "intensity" : 0.5 } ) },
			output = ( "l", "out" )
		)
		renderer.light( "/light", None, renderer.attributes( IECore.CompoundObject( { "moonray:light" : light } ) ) )

		with IECore.CapturingMessageHandler() as mh :
			renderer.render()
			del renderer
		self.assertEqual( [ m.message for m in mh.messages if m.level <= IECore.Msg.Level.Warning ], [] )

		image = IECore.Reader.create( str( imageFileName ) ).read()
		dimensions = image.dataWindow.size() + imath.V2i( 1 )
		alpha = image["A"]
		red = image["R"]
		green = image["G"]
		# The smoke covers part of the image, glowing red, and the corners are empty.
		covered = [ i for i in range( len( alpha ) ) if alpha[i] > 0.05 ]
		self.assertGreater( len( covered ), len( alpha ) // 20 )
		self.assertLess( len( covered ), len( alpha ) )
		self.assertTrue( any( red[i] > green[i] + 0.01 for i in covered ) )
		self.assertEqual( alpha[0], 0 )

	@unittest.skipIf( not os.environ.get( "GAFFERMOONRAY_MOONRAY" ), "GAFFERMOONRAY_MOONRAY not set" )
	def testBackground( self ) :

		# `moonray:background` "hidden" keeps the lights at infinity out of the
		# camera's view, so the background is empty, and they still light the
		# scene. "opaque" only changes interactive displays.

		results = {}
		for background in ( None, "visible", "hidden", "opaque" ) :
			with self.subTest( background = background ) :
				imageFileName = self.temporaryDirectory() / "test{}.exr".format( background )
				renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "" )
				self.__addScene( renderer, imageFileName )
				if background is not None :
					renderer.option( "moonray:background", IECore.StringData( background ) )
				light = IECoreScene.ShaderNetwork(
					shaders = { "l" : IECoreScene.Shader( "EnvLight", "moonray:light", { "intensity" : 0.5, "visible_in_camera" : True } ) },
					output = ( "l", "out" )
				)
				renderer.light( "/visibleLight", None, renderer.attributes( IECore.CompoundObject( { "moonray:light" : light } ) ) )
				with IECore.CapturingMessageHandler() as mh :
					renderer.render()
					del renderer
				self.assertEqual( [ m.message for m in mh.messages if m.level <= IECore.Msg.Level.Warning ], [] )

				image = IECore.Reader.create( str( imageFileName ) ).read()
				size = image.dataWindow.size() + imath.V2i( 1 )
				centre = ( size.y // 2 ) * size.x + size.x // 2
				results[background] = ( image["R"][0], image["A"][0], image["R"][centre], image["A"][centre] )

		for background in ( None, "visible", "opaque" ) :
			corner, cornerAlpha, centre, centreAlpha = results[background]
			self.assertAlmostEqual( corner, 0.5, delta = 0.01 )
			self.assertEqual( cornerAlpha, 0 )

		corner, cornerAlpha, centre, centreAlpha = results["hidden"]
		self.assertEqual( ( corner, cornerAlpha ), ( 0, 0 ) )
		self.assertEqual( centreAlpha, 1 )
		# The sphere is lit by both lights as before.
		self.assertAlmostEqual( centre, results["visible"][2], delta = 0.05 * results["visible"][2] )

	@unittest.skipIf( not os.environ.get( "GAFFERMOONRAY_MOONRAY" ), "GAFFERMOONRAY_MOONRAY not set" )
	def testCameraVisibleLightInLPEs( self ) :

		# In vector mode, MoonRay left lights seen by camera rays out of
		# the light path AOVs.

		for execMode in ( "scalar", "vector" ) :
			with self.subTest( execMode = execMode ) :
				imageFileName = self.temporaryDirectory() / "test{}.exr".format( execMode )
				renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "" )
				self.__addScene( renderer, imageFileName )
				renderer.output( "emission", IECoreScene.Output( str( imageFileName ), "exr", "lpe C[LO]", {} ) )
				renderer.option( "moonray:process:execMode", IECore.StringData( execMode ) )
				light = IECoreScene.ShaderNetwork(
					shaders = { "l" : IECoreScene.Shader( "EnvLight", "moonray:light", { "intensity" : 0.5, "visible_in_camera" : True } ) },
					output = ( "l", "out" )
				)
				renderer.light( "/visibleLight", None, renderer.attributes( IECore.CompoundObject( { "moonray:light" : light } ) ) )
				renderer.render()
				del renderer

				image = IECore.Reader.create( str( imageFileName ) ).read()
				channel = [ c for c in image.keys() if c.startswith( "emission" ) and c.endswith( "R" ) ][0]
				# The light, seen in the corner, is all of it.
				self.assertAlmostEqual( image["R"][0], 0.5, delta = 0.01 )
				self.assertAlmostEqual( image[channel][0], image["R"][0], delta = 1e-4 )

	@unittest.skipIf( not os.environ.get( "GAFFERMOONRAY_MOONRAY" ), "GAFFERMOONRAY_MOONRAY not set" )
	def testLightSeenThroughVolumeInLPEs( self ) :

		# A light seen through a volume is in `C[LO]` without the volume's own
		# light, which `CV.*[LO]` has : MoonRay added the volume's radiance to the
		# light's paths too, counting it twice.

		import IECoreVDB

		vdbFileName = pathlib.Path( os.environ["GAFFER_ROOT"] ) / "python" / "GafferVDBTest" / "data" / "smoke.vdb"
		for execMode in ( "scalar", "vector" ) :
			with self.subTest( execMode = execMode ) :
				imageFileName = self.temporaryDirectory() / "test{}.exr".format( execMode )
				renderer = self.__renderer( GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "" )
				renderer.output( "beauty", IECoreScene.Output( str( imageFileName ), "exr", "rgba", {} ) )
				renderer.output( "seen", IECoreScene.Output( str( imageFileName ), "exr", "lpe C[LO]", {} ) )
				renderer.output( "volume", IECoreScene.Output( str( imageFileName ), "exr", "lpe CV.*[LO]", {} ) )
				renderer.option( "camera", IECore.StringData( "/camera" ) )
				renderer.option( "moonray:pixel_samples", IECore.IntData( 2 ) )
				renderer.option( "moonray:process:execMode", IECore.StringData( execMode ) )

				camera = IECoreScene.Camera()
				camera.setProjection( "perspective" )
				camera.setFocalLength( 35 )
				camera.setAperture( imath.V2f( 36, 24 ) )
				camera.setResolution( imath.V2i( 32, 24 ) )
				camera.setClippingPlanes( imath.V2f( 0.1, 1000 ) )
				renderer.camera( "/camera", camera, renderer.attributes( IECore.CompoundObject() ) ).transform(
					imath.M44f().translate( imath.V3f( 0, 0, 5 ) )
				)

				renderer.object(
					"/smoke", IECoreVDB.VDBObject( str( vdbFileName ) ),
					renderer.attributes( IECore.CompoundObject( { "mtlx:volume" : self.__smokeVolume() } ) )
				).transform( imath.M44f().translate( imath.V3f( 0.3, -1.6, 0 ) ) * imath.M44f().scale( imath.V3f( 0.04 ) ) )

				light = IECoreScene.ShaderNetwork(
					shaders = { "l" : IECoreScene.Shader( "EnvLight", "moonray:light", { "intensity" : 0.5, "visible_in_camera" : True } ) },
					output = ( "l", "out" )
				)
				renderer.light( "/light", None, renderer.attributes( IECore.CompoundObject( { "moonray:light" : light } ) ) )
				renderer.render()
				del renderer

				image = IECore.Reader.create( str( imageFileName ) ).read()
				seen = image[ [ c for c in image.keys() if c.startswith( "seen" ) and c.endswith( "R" ) ][0] ]
				volume = image[ [ c for c in image.keys() if c.startswith( "volume" ) and c.endswith( "R" ) ][0] ]
				beauty = image["R"]
				# There is smoke, and nothing else : the light seen and the
				# volume's light add up to the beauty.
				self.assertGreater( max( volume ), 0.01 )
				for i in range( len( beauty ) ) :
					self.assertAlmostEqual( seen[i] + volume[i], beauty[i], delta = 1e-3 + 1e-3 * beauty[i] )

	def testFailureOutputIsReported( self ) :

		# What MoonRay printed last is shown as an error when it fails.

		if os.name == "nt" :
			script = self.temporaryDirectory() / "failing MoonRay.cmd"
			script.write_text( "@echo off\necho terminate called after throwing an instance of std::runtime_error\necho   what():  something broke>&2\nexit 3\n" )
			end = "exited with status 3"
		else :
			script = self.temporaryDirectory() / "failingMoonRay.sh"
			script.write_text( "#!/bin/sh\necho 'terminate called after throwing an instance of std::runtime_error'\necho '  what():  something broke'\nkill -ABRT $$\n" )
			script.chmod( 0o755 )
			end = "was stopped by signal 6"

		previous = os.environ.get( "GAFFERMOONRAY_MOONRAY" )
		os.environ["GAFFERMOONRAY_MOONRAY"] = str( script )
		try :
			messageHandler = IECore.CapturingMessageHandler()
			renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
				"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "", messageHandler
			)
			renderer.output( "beauty", IECoreScene.Output( str( self.temporaryDirectory() / "test.exr" ), "exr", "rgba", {} ) )
			with self.assertRaisesRegex( Exception, "MoonRay failed" ) :
				renderer.render()
			del renderer
		finally :
			if previous is None :
				del os.environ["GAFFERMOONRAY_MOONRAY"]
			else :
				os.environ["GAFFERMOONRAY_MOONRAY"] = previous

		errors = [ m.message for m in messageHandler.messages if m.level == IECore.Msg.Level.Error ]
		self.assertEqual( len( errors ), 1 )
		self.assertIn( end, errors[0] )
		self.assertIn( "what():  something broke", errors[0] )
		self.assertIn( "terminate called after throwing", errors[0] )

	@unittest.skipIf( os.name != "nt", "Tests how MoonRay is run on Windows" )
	def testRunOnWindows( self ) :

		# A stand-in for MoonRay, which records its arguments and environment.

		directory = self.temporaryDirectory() / "with spaces & more"
		directory.mkdir()
		script = directory / "standIn.py"
		script.write_text( "import json, os, sys\nprint( 'Error: ' + json.dumps( [ sys.argv[1:], { k : os.environ.get( k ) for k in ( 'OCIO', 'PYTHONPATH', 'PATH' ) } ] ) )\n" )
		launcher = directory / "standIn.cmd"
		python = pathlib.Path( os.environ["GAFFER_ROOT"] ) / "bin" / "python.exe"
		launcher.write_text( '@"{}" "%~dp0standIn.py" %*\n'.format( python ) )

		previous = os.environ.get( "GAFFERMOONRAY_MOONRAY" )
		os.environ["GAFFERMOONRAY_MOONRAY"] = str( launcher )
		try :
			messageHandler = IECore.CapturingMessageHandler()
			renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
				"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Batch, "", messageHandler
			)
			renderer.output( "beauty", IECoreScene.Output( str( directory / "test.exr" ), "exr", "rgba", {} ) )
			renderer.option( "moonray:process:execMode", IECore.StringData( "scalar" ) )
			renderer.option( "moonray:process:threads", IECore.IntData( 2 ) )
			renderer.render()
			del renderer
		finally :
			if previous is None :
				del os.environ["GAFFERMOONRAY_MOONRAY"]
			else :
				os.environ["GAFFERMOONRAY_MOONRAY"] = previous

		errors = [ m.message for m in messageHandler.messages if m.level == IECore.Msg.Level.Error ]
		self.assertEqual( len( errors ), 1, errors )
		arguments, environment = json.loads( errors[0] )
		self.assertEqual( arguments[0], "-in" )
		self.assertEqual( pathlib.Path( arguments[1] ).suffix, ".rdlb" )
		self.assertEqual( arguments[4:], [ "-info", "-exec_mode", "scalar", "-threads", "2" ] )
		# The temporary scene is removed.
		self.assertFalse( pathlib.Path( arguments[1] ).exists() )
		self.assertIsNone( environment["OCIO"] )
		self.assertIsNone( environment["PYTHONPATH"] )
		self.assertEqual( environment["PATH"], os.environ["PATH"] )

if __name__ == "__main__":
	unittest.main()
