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
