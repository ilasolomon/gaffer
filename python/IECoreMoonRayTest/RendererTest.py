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

import os
import re
import pathlib
import unittest

import imath

import IECore
import IECoreScene
import IECoreImage

import GafferTest
import GafferScene

import IECoreMoonRay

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
			'RdlMeshGeometry("geometry:/plane")',
			'RdlCurveGeometry("geometry:/curves")',
			'RdlPointGeometry("geometry:/points")',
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
		self.assertIn( 'RdlMeshGeometry("geometry:/plane"), "", DwaBaseMaterial("__defaultMaterial")', rdla )
		# 36mm aperture with a 35mm lens, expressed with MoonRay's fixed 50mm focal length.
		self.assertRegex( rdla, r'\["film_width_aperture"\] = 51\.428' )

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
		bsdfGraph = network( "ND_surface" )
		usd = network( "UsdPreviewSurface" )

		with IECore.CapturingMessageHandler() as mh :
			for name, attributes in {
				"moonray" : { "moonray:surface" : moonray, "mtlx:surface" : mtlx, "surface" : usd },
				"mtlx" : { "mtlx:surface" : mtlx, "surface" : usd },
				# A MaterialX network MoonRay can't render gives way to the next one.
				"fallback" : { "mtlx:surface" : bsdfGraph, "surface" : usd },
				"none" : { "mtlx:surface" : bsdfGraph },
			}.items() :
				renderer.object( "/" + name, IECoreScene.SpherePrimitive( 1 ), renderer.attributes( IECore.CompoundObject( attributes ) ) )
			renderer.render()
			del renderer

		rdla = fileName.read_text()
		self.assertRegex( rdla, r'SphereGeometry\("geometry:/moonray"\), "", DwaMetalMaterial\(' )
		self.assertRegex( rdla, r'SphereGeometry\("geometry:/mtlx"\), "", DwaBaseMaterial\(' )
		self.assertRegex( rdla, r'SphereGeometry\("geometry:/fallback"\), "", UsdPreviewSurface\(' )
		self.assertRegex( rdla, r'SphereGeometry\("geometry:/none"\), "", DwaBaseMaterial\("__defaultMaterial"\)' )
		self.assertIn( "BSDF graphs", " ".join( m.message for m in mh.messages ) )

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

		renderer.render()
		del renderer
		rdla = fileName.read_text()

		def block( name ) :
			start = rdla.index( name )
			return rdla[start:rdla.index( "}", start )]

		rect = block( 'RectLight("light:/rect")' )
		for expected in [ '["width"] = 2', '["height"] = 3', '["intensity"] = 4', '["exposure"] = 1', '["normalized"] = false', '["apply_scene_scale"] = false' ] :
			self.assertIn( expected, rect )

		self.assertIn( '["texture"] = "sky.exr"', block( 'EnvLight("light:/dome")' ) )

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

if __name__ == "__main__":
	unittest.main()
