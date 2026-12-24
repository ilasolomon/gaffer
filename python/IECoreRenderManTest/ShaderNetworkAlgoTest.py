##########################################################################
#
#  Copyright (c) 2025, Cinesite VFX Ltd. All rights reserved.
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

import math
import os
import pathlib
import tempfile
import unittest

import imath
import OpenImageIO

import IECore
import IECoreScene
import IECoreRenderMan

class ShaderNetworkAlgoTest( unittest.TestCase ) :

	def testUSDPreviewSurface( self ) :

		parameters = {
			"diffuseColor" : IECore.Color3fData( imath.Color3f( 0.1, 0.2, 0.3 ) ),
			"emissiveColor" : IECore.Color3fData( imath.Color3f( 0.4, 0.5, 0.6 ) ),
			"useSpecularWorkflow" : 1,
			"specularColor" : IECore.Color3fData( imath.Color3f( 0.7, 0.8, 0.9 ) ),
			"metallic" : 0.5,
			"roughness" : 0.375,
			"clearcoat" : 0.25,
			"clearcoatRoughness" : 0.75,
			"opacity" : 0.625,
			"opacityThreshold" : 0.875,
			"ior" : 1.25,
			"normal" : IECore.V3fData( imath.V3f( 0.1, 0.2, 0.3 ) ),
			"occlusion" : 0.5625,
		}

		network = IECoreScene.ShaderNetwork(
			shaders = {
				"previewSurface" : IECoreScene.Shader(
					"UsdPreviewSurface", "surface", parameters
				)
			},
			output = "previewSurface"
		)

		IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

		self.assertEqual( len( network ), 2 )

		convertedShader = network.getShader( "previewSurface" )
		self.assertEqual( convertedShader.name, "__usd/__UsdPreviewSurfaceParameters" )
		self.assertEqual( convertedShader.type, "osl:shader" )

		self.assertEqual( convertedShader.parameters["diffuseColor"].value, imath.Color3f( 0.1, 0.2, 0.3 ) )
		self.assertEqual( convertedShader.parameters["emissiveColor"].value, imath.Color3f( 0.4, 0.5, 0.6 ) )
		self.assertEqual( convertedShader.parameters["useSpecularWorkflow"].value, 1 )
		self.assertEqual( convertedShader.parameters["specularColor"].value, imath.Color3f( 0.7, 0.8, 0.9 ) )
		self.assertEqual( convertedShader.parameters["metallic"].value, 0.5 )
		self.assertEqual( convertedShader.parameters["roughness"].value, 0.375 )
		self.assertEqual( convertedShader.parameters["clearcoat"].value, 0.25 )
		self.assertEqual( convertedShader.parameters["clearcoatRoughness"].value, 0.75 )
		self.assertEqual( convertedShader.parameters["opacity"].value, 0.625 )
		self.assertEqual( convertedShader.parameters["opacityThreshold"].value, 0.875 )
		self.assertEqual( convertedShader.parameters["ior"].value, 1.25 )
		self.assertNotIn( "normal", convertedShader.parameters )
		self.assertEqual( convertedShader.parameters["normalIn"].value, imath.V3f( 0.1, 0.2, 0.3 ) )
		self.assertEqual( convertedShader.parameters["occlusion"].value, 0.5625 )

		convertedSurface = network.getShader( "previewSurfacePxrSurface" )
		self.assertEqual( convertedSurface.name, "PxrSurface" )
		self.assertEqual( convertedSurface.type, "ri:surface" )

		self.assertEqual( convertedSurface.parameters["specularModelType"].value, 1 )
		self.assertEqual( convertedSurface.parameters["diffuseDoubleSided"].value, 1 )
		self.assertEqual( convertedSurface.parameters["specularDoubleSided"].value, 1 )
		self.assertEqual( convertedSurface.parameters["roughSpecularDoubleSided"].value, 1 )
		self.assertEqual( convertedSurface.parameters["clearcoatDoubleSided"].value, 1 )

		for pxrSurfaceIn in [
			"diffuseGain",
			"diffuseColor",
			"specularFaceColor",
			"specularEdgeColor",
			"specularRoughness",
			"specularIor",
			"clearcoatFaceColor",
			"clearcoatEdgeColor",
			"clearcoatRoughness",
			"glowGain",
			"glowColor",
			"bumpNormal",
			"glassIor",
			"glassRoughness",
			"refractionGain",
			"presence",
		] :
			self.assertEqual( network.input( ( "previewSurfacePxrSurface", pxrSurfaceIn ) ), ( "previewSurface", pxrSurfaceIn + "Out" ) )

		self.assertEqual( network.getOutput(), ( "previewSurfacePxrSurface", "" ) )

	def testConvertUSDPrimvarReader( self ) :

		for usdDataType, fallback, riType, riDefaultParameter, riDefault, readerOut, surfaceIn in [
			( "float", 2.0, "float", "defaultFloat", 2.0, "resultF", "metallic" ),
			( "float2", imath.V2f( 1, 2 ), "float2", "defaultFloat3", imath.Color3f( 1, 2, 0 ), "resultRGB", "diffuseColor" ),
			( "float3", imath.V3f( 1, 2, 3 ), "vector", "defaultFloat3", imath.Color3f( 1, 2, 3 ), "resultRGB", "diffuseColor" ),
			( "normal", imath.V3f( 1, 2, 3 ), "normal", "defaultFloat3", imath.Color3f( 1, 2, 3 ), "resultRGB", "diffuseColor" ),
			( "point", imath.V3f( 1, 2, 3 ), "point", "defaultFloat3", imath.Color3f( 1, 2, 3 ), "resultRGB", "diffuseColor" ),
			( "vector", imath.V3f( 1, 2, 3 ), "vector", "defaultFloat3", imath.Color3f( 1, 2, 3 ), "resultRGB", "diffuseColor" ),
			( "int", 10, "int", "defaultInt", 10, "resultI", "metallic" ),
		] :
			with self.subTest( usdDataType = usdDataType, fallback = fallback, riType = riType, riDefaultParameter = riDefaultParameter, riDefault = riDefault, readerOut = readerOut, surfaceIn = surfaceIn ) :
				network = IECoreScene.ShaderNetwork(
					shaders = {
						"previewSurface" : IECoreScene.Shader( "UsdPreviewSurface" ),
						"reader" : IECoreScene.Shader(
							"UsdPrimvarReader_{}".format( usdDataType ), "shader",
							{
								"varname" : "test",
								"fallback" : fallback,
							}
						),
					},
					connections = [
						( ( "reader", readerOut ), ( "previewSurface", surfaceIn ) ),
					],
					output = "previewSurface",
				)

				IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

				reader = network.getShader( "reader" )
				self.assertEqual( reader.name, "PxrAttribute" )
				self.assertEqual( len( reader.parameters ), 3 )
				self.assertEqual( reader.parameters["varname"].value, "test" )
				self.assertEqual( reader.parameters["type"].value, riType )
				if riDefaultParameter is not None :
					self.assertEqual( reader.parameters[riDefaultParameter].value, riDefault )

				self.assertEqual( network.input( ( "previewSurface", surfaceIn ) ), ( "reader", readerOut ) )

	def testConvertTextureFloatOutputs( self ) :

		# Float outputs of USD and MaterialX textures must map to real `PxrTexture` outputs.
		for textureName, textureOutput, expectedOutput in [
			( "UsdUVTexture", "r", "resultR" ),
			( "UsdUVTexture", "a", "resultA" ),
			( "ND_image_float", "out", "resultR" ),
		] :
			with self.subTest( textureName = textureName, textureOutput = textureOutput ) :
				network = IECoreScene.ShaderNetwork(
					shaders = {
						"previewSurface" : IECoreScene.Shader( "UsdPreviewSurface" ),
						"texture" : IECoreScene.Shader( textureName, "shader", { "file" : "test.tex" } ),
					},
					connections = [
						( ( "texture", textureOutput ), ( "previewSurface", "metallic" ) ),
					],
					output = "previewSurface",
				)

				IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

				self.assertEqual( network.getShader( "texture" ).name, "PxrTexture" )
				self.assertEqual( network.input( ( "previewSurface", "metallic" ) ), ( "texture", expectedOutput ) )

	def testConvertMaterialXTexcoord( self ) :

		# `PxrTexture` has a `manifold` input rather than `texcoord`.

		network = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface" ),
				"image" : IECoreScene.Shader( "ND_image_color3", "shader", { "file" : "test.tex" } ),
				"texcoord" : IECoreScene.Shader( "ND_texcoord_vector2", "shader" ),
			},
			connections = [
				( ( "texcoord", "out" ), ( "image", "texcoord" ) ),
				( ( "image", "out" ), ( "surface", "base_color" ) ),
			],
			output = "surface",
		)

		IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

		self.assertEqual( network.getShader( "image" ).name, "PxrTexture" )
		self.assertEqual( network.getShader( "texcoord" ).name, "PxrManifold2D" )
		self.assertEqual( network.input( ( "image", "texcoord" ) ), IECoreScene.ShaderNetwork.Parameter() )
		for member in ( "Q", "QN", "Qradius" ) :
			self.assertEqual( network.input( ( "image", "manifold." + member ) ), ( "texcoord", "result." + member ) )

	def testConvertMaterialXDisplacement( self ) :

		network = IECoreScene.ShaderNetwork(
			shaders = {
				"displacement" : IECoreScene.Shader( "ND_displacement_float", "displacement", { "scale" : 0.5 } ),
				"range" : IECoreScene.Shader( "ND_range_float", "shader" ),
			},
			connections = [
				( ( "range", "out" ), ( "displacement", "displacement" ) ),
			],
			output = "displacement",
		)

		IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

		displace = network.getShader( "displacement" )
		self.assertEqual( displace.name, "PxrDisplace" )
		self.assertEqual( displace.parameters["dispAmount"].value, 0.5 )
		self.assertEqual( network.input( ( "displacement", "dispScalar" ) ), ( "range", "out" ) )
		self.assertEqual( network.input( ( "displacement", "displacement" ) ), IECoreScene.ShaderNetwork.Parameter() )

	def testConvertMaterialXVectorDisplacement( self ) :

		# MaterialX's vector is along (dPdu, dPdv, N). It goes through a
		# `PxrDispTransform` in tangent space, whose ZBrush type has x and y the
		# other way.

		for connected in ( False, True ) :

			vector = imath.V3f( 0.1, 0.2, 0.3 )
			shaders = { "displacement" : IECoreScene.Shader( "ND_displacement_vector3", "displacement", { "scale" : 0.5 } ) }
			connections = []
			if connected :
				shaders["constant"] = IECoreScene.Shader( "ND_constant_vector3", "shader", { "value" : vector } )
				connections.append( ( ( "constant", "out" ), ( "displacement", "displacement" ) ) )
			else :
				shaders["displacement"].parameters["displacement"] = IECore.V3fData( vector )

			network = IECoreScene.ShaderNetwork( shaders = shaders, connections = connections, output = "displacement" )
			IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

			displace = network.getShader( "displacement" )
			self.assertEqual( displace.name, "PxrDisplace" )
			self.assertEqual( displace.parameters["dispAmount"].value, 0.5 )
			self.assertNotIn( "displacement", displace.parameters )

			transformInput = network.input( ( "displacement", "dispVector" ) )
			self.assertEqual( transformInput.name, "resultXYZ" )
			transform = network.getShader( transformInput.shader )
			self.assertEqual( transform.name, "PxrDispTransform" )
			self.assertEqual( transform.parameters["dispType"].value, 4 ) # ZBrush Vector
			self.assertEqual( transform.parameters["vectorSpace"].value, 3 ) # Tangent
			self.assertEqual( transform.parameters["dispRemapMode"].value, 1 ) # None

			if connected :
				signInput = network.input( ( transformInput.shader, "dispVector" ) )
				sign = network.getShader( signInput.shader )
				self.assertEqual( sign.name, "ND_multiply_vector3" )
				self.assertEqual( sign.parameters["in2"].value, imath.V3f( -1, -1, 1 ) )
				self.assertEqual( network.input( ( signInput.shader, "in1" ) ), ( "constant", "out" ) )
			else :
				self.assertEqual( transform.parameters["dispVector"].value, imath.V3f( -0.1, -0.2, 0.3 ) )
				self.assertFalse( network.input( ( transformInput.shader, "dispVector" ) ) )

	def testConvertMaterialXImageColor4( self ) :

		# `PxrTexture` has no four channel output, so a `combine2` node puts
		# `resultRGB` and `resultA` back together for `color4` and `vector4`
		# images. Component connections are made from `PxrTexture` directly.

		# The file must exist : for a missing one, `resultA` is undefined, and the
		# combine node takes `default`'s alpha instead.
		temporaryDirectory = tempfile.TemporaryDirectory()
		self.addCleanup( temporaryDirectory.cleanup )
		imageFile = str( pathlib.Path( temporaryDirectory.name ) / "test.exr" )
		OpenImageIO.ImageBuf( OpenImageIO.ImageSpec( 4, 4, 4, OpenImageIO.FLOAT ) ).write( imageFile )

		for imageType, combineName in [ ( "color4", "ND_combine2_color4CF" ), ( "vector4", "ND_combine2_vector4VF" ) ] :
			for fileName in ( imageFile, imageFile + ".missing.exr" ) :
				with self.subTest( imageType = imageType, fileName = fileName ) :

					network = IECoreScene.ShaderNetwork(
						shaders = {
							"image" : IECoreScene.Shader( "ND_image_" + imageType, "shader", { "file" : fileName } ),
							"multiply" : IECoreScene.Shader( "ND_multiply_{}FA".format( imageType ), "shader" ),
							"alpha" : IECoreScene.Shader( "ND_multiply_float", "shader" ),
							"add" : IECoreScene.Shader( "ND_add_{}FA".format( imageType ), "shader" ),
						},
						connections = [
							( ( "image", "out" ), ( "multiply", "in1" ) ),
							( ( "image", "out.a" if imageType == "color4" else "out.w" ), ( "alpha", "in1" ) ),
							( ( "multiply", "out" ), ( "add", "in1" ) ),
							( ( "alpha", "out" ), ( "add", "in2" ) ),
						],
						output = "add",
					)

					IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

					self.assertEqual( network.getShader( "image" ).name, "PxrTexture" )
					combineInput = network.input( ( "multiply", "in1" ) )
					self.assertEqual( combineInput.name, "out" )
					combine = network.getShader( combineInput.shader )
					self.assertEqual( combine.name, combineName )
					self.assertEqual( network.input( ( combineInput.shader, "in1" ) ), ( "image", "resultRGB" ) )
					if fileName == imageFile :
						self.assertEqual( network.input( ( combineInput.shader, "in2" ) ), ( "image", "resultA" ) )
					else :
						self.assertFalse( network.input( ( combineInput.shader, "in2" ) ) )
						self.assertEqual( combine.parameters["in2"].value, 0.0 )
					self.assertEqual( network.input( ( "alpha", "in1" ) ), ( "image", "resultA" ) )

	def testConvertMaterialXImageDefault( self ) :

		# `PxrTexture.missingColor` is a colour whatever the type of the image.

		for imageType, default, missingColor, missingAlpha in [
			( "float", IECore.FloatData( 0.5 ), imath.Color3f( 0.5 ), None ),
			( "color3", IECore.Color3fData( imath.Color3f( 0.1, 0.2, 0.3 ) ), imath.Color3f( 0.1, 0.2, 0.3 ), None ),
			( "color4", IECore.Color4fData( imath.Color4f( 0.1, 0.2, 0.3, 0.4 ) ), imath.Color3f( 0.1, 0.2, 0.3 ), 0.4 ),
			( "color4", None, imath.Color3f( 0 ), 0.0 ),
			( "vector2", IECore.V2fData( imath.V2f( 0.1, 0.2 ) ), imath.Color3f( 0.1, 0.2, 0 ), None ),
			( "vector3", IECore.V3fData( imath.V3f( 0.1, 0.2, 0.3 ) ), imath.Color3f( 0.1, 0.2, 0.3 ), None ),
		] :
			with self.subTest( imageType = imageType, default = default ) :
				parameters = { "file" : IECore.StringData( "test.exr" ) }
				if default is not None :
					parameters["default"] = default
				network = IECoreScene.ShaderNetwork(
					shaders = { "image" : IECoreScene.Shader( "ND_image_" + imageType, "shader", parameters ) },
					output = "image",
				)
				IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )
				texture = network.getShader( "image" )
				self.assertEqual( texture.parameters["missingColor"].value, missingColor )
				if missingAlpha is not None :
					self.assertAlmostEqual( texture.parameters["missingAlpha"].value, missingAlpha, places = 6 )

	def testConvertTextureWrapModes( self ) :

		# `PxrTexture` has no wrap modes : `txmake` stores them in the texture.
		# `clamp` in t also needs a manifold that flips t only once.

		temporaryDirectory = tempfile.TemporaryDirectory()
		self.addCleanup( temporaryDirectory.cleanup )
		directory = pathlib.Path( temporaryDirectory.name )
		previousCache = os.environ.get( "GAFFERRENDERMAN_TEXTURE_CACHE" )
		def restoreCache() :
			if previousCache is None :
				os.environ.pop( "GAFFERRENDERMAN_TEXTURE_CACHE", None )
			else :
				os.environ["GAFFERRENDERMAN_TEXTURE_CACHE"] = previousCache
		self.addCleanup( restoreCache )
		os.environ["GAFFERRENDERMAN_TEXTURE_CACHE"] = str( directory / "textureCache" )

		imageFile = directory / "test.exr"
		OpenImageIO.ImageBuf( OpenImageIO.ImageSpec( 4, 4, 3, OpenImageIO.FLOAT ) ).write( str( imageFile ) )

		def convert( shaderName, parameters, texcoord = None ) :

			shaders = { "image" : IECoreScene.Shader( shaderName, "shader", dict( parameters, file = IECore.StringData( str( imageFile ) ) ) ) }
			connections = []
			if texcoord is not None :
				shaders["texcoord"] = texcoord
				connections.append( ( ( "texcoord", "out" if texcoord.name.startswith( "ND_" ) else "result" ), ( "image", "texcoord" if texcoord.name.startswith( "ND_" ) else "st" ) ) )
			network = IECoreScene.ShaderNetwork( shaders = shaders, connections = connections, output = "image" )
			IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )
			return network

		def wrapModes( network ) :
			texture = pathlib.Path( network.getShader( "image" ).parameters["filename"].value )
			self.assertEqual( texture.suffix, ".tex" )
			image = OpenImageIO.ImageBuf( str( texture ) )
			return image.spec().get_string_attribute( "wrapmodes" )

		def manifold( network ) :
			input = network.input( ( "image", "manifold.Q" ) )
			return network.getShader( input.shader ) if input else None

		texcoord = IECoreScene.Shader( "ND_texcoord_vector2", "shader" )
		primvarReader = IECoreScene.Shader( "UsdPrimvarReader_float2", "shader", { "varname" : IECore.InternedStringData( "st" ) } )

		for shaderName, parameters, expectedModes, flipped, texcoordShader in [
			( "ND_image_color3", { "uaddressmode" : "clamp", "vaddressmode" : "constant" }, "clamp,black", False, texcoord ),
			( "ND_image_color3", { "uaddressmode" : "constant", "vaddressmode" : "clamp" }, "black,clamp", True, texcoord ),
			( "ND_image_color3", { "uaddressmode" : "periodic", "vaddressmode" : "clamp" }, "periodic,clamp", True, None ),
			( "UsdUVTexture", { "wrapS" : IECore.InternedStringData( "clamp" ), "wrapT" : IECore.InternedStringData( "clamp" ) }, "clamp,clamp", True, primvarReader ),
			( "UsdUVTexture", { "wrapS" : IECore.InternedStringData( "black" ), "wrapT" : IECore.InternedStringData( "repeat" ) }, "black,periodic", False, primvarReader ),
		] :
			with self.subTest( shaderName = shaderName, parameters = parameters ) :
				network = convert( shaderName, parameters, texcoordShader )
				self.assertEqual( wrapModes( network ), expectedModes )
				m = manifold( network )
				if flipped :
					self.assertEqual( m.name, "PxrManifold2D" )
					self.assertEqual( m.parameters["invertT"].value, 0 )
					self.assertEqual( m.parameters["scaleT"].value, -1 )
					self.assertEqual( m.parameters["offsetT"].value, 1 )
				elif m is not None :
					self.assertNotIn( "invertT", m.parameters )

		# Periodic textures are left to the conversion at render time.
		network = convert( "ND_image_color3", {} )
		self.assertEqual( network.getShader( "image" ).parameters["filename"].value, str( imageFile ) )

		# Mirror isn't supported.
		with IECore.CapturingMessageHandler() as mh :
			network = convert( "ND_image_color3", { "uaddressmode" : "mirror" } )
		self.assertEqual( [ m.message for m in mh.messages ], [ 'Unsupported wrap mode "mirror" on shader "image". Using "periodic" instead.' ] )

	def testConvertTextureColorSpace( self ) :

		# `PxrTexture` returns texels as stored, so sRGB textures must be linearized.
		for textureName, parameters, linearize in [
			( "ND_image_color3", {}, False ),
			( "ND_image_color3", { "file_colorspace" : IECore.InternedStringData( "srgb_texture" ) }, True ),
			( "ND_image_color4", { "file_colorspace" : IECore.StringData( "sRGB - Texture" ) }, True ),
			( "ND_image_color3", { "file_colorspace" : IECore.InternedStringData( "raw" ) }, False ),
			( "ND_image_color3", { "file_colorspace" : IECore.InternedStringData( "lin_rec709" ) }, False ),
			# MaterialX only applies colour spaces to colour images.
			( "ND_image_float", { "file_colorspace" : IECore.InternedStringData( "srgb_texture" ) }, False ),
			( "ND_image_vector3", { "file_colorspace" : IECore.InternedStringData( "srgb_texture" ) }, False ),
			( "UsdUVTexture", { "sourceColorSpace" : IECore.InternedStringData( "sRGB" ) }, True ),
			( "UsdUVTexture", { "sourceColorSpace" : IECore.InternedStringData( "raw" ) }, False ),
			( "UsdUVTexture", { "sourceColorSpace" : IECore.InternedStringData( "auto" ) }, False ),
			# `sourceColorSpace` takes precedence over `file_colorspace` unless it is `auto`.
			( "UsdUVTexture", { "sourceColorSpace" : IECore.InternedStringData( "auto" ), "file_colorspace" : IECore.InternedStringData( "srgb_texture" ) }, True ),
			( "UsdUVTexture", { "sourceColorSpace" : IECore.InternedStringData( "raw" ), "file_colorspace" : IECore.InternedStringData( "srgb_texture" ) }, False ),
		] :
			with self.subTest( textureName = textureName, parameters = parameters ) :
				parameters = dict( parameters, file = IECore.StringData( "test.tex" ) )
				network = IECoreScene.ShaderNetwork(
					shaders = {
						"texture" : IECoreScene.Shader( textureName, "shader", parameters ),
					},
					output = ( "texture", "rgb" if textureName == "UsdUVTexture" else "out" ),
				)

				IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

				texture = network.getShader( "texture" )
				self.assertEqual( texture.name, "PxrTexture" )
				if linearize :
					self.assertEqual( texture.parameters["linearize"].value, 1 )
				else :
					self.assertNotIn( "linearize", texture.parameters )

	def testConvertTextureUnsupportedColorSpace( self ) :

		network = IECoreScene.ShaderNetwork(
			shaders = {
				"texture" : IECoreScene.Shader( "ND_image_color3", "shader", { "file" : "test.tex", "file_colorspace" : IECore.InternedStringData( "acescg" ) } ),
			},
			output = ( "texture", "out" ),
		)

		with IECore.CapturingMessageHandler() as mh :
			IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

		self.assertEqual( len( mh.messages ), 1 )
		self.assertEqual( mh.messages[0].level, IECore.Msg.Level.Warning )
		self.assertIn( "Unsupported colour space \"acescg\"", mh.messages[0].message )
		self.assertNotIn( "linearize", network.getShader( "texture" ).parameters )

	def testConvertMaterialXLama( self ) :

		network = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader( "ND_lama_surface", "surface" ),
				"layer" : IECoreScene.Shader( "ND_lama_layer_bsdf", "shader", { "topMix" : 0.25 } ),
				"conductor" : IECoreScene.Shader( "ND_lama_conductor", "shader" ),
				"add" : IECoreScene.Shader( "ND_lama_add_bsdf", "shader", { "weight1" : 0.5 } ),
				"diffuse" : IECoreScene.Shader( "ND_lama_diffuse", "shader" ),
				"mix" : IECoreScene.Shader( "ND_lama_mix_bsdf", "shader", { "mix" : 0.75 } ),
				"sheen" : IECoreScene.Shader( "ND_lama_sheen", "shader" ),
				"emissionMix" : IECoreScene.Shader( "ND_lama_mix_edf", "shader" ),
				"emissionAdd" : IECoreScene.Shader( "ND_lama_add_edf", "shader" ),
				"emission" : IECoreScene.Shader( "ND_lama_emission", "shader" ),
			},
			connections = [
				( ( "conductor", "out" ), ( "layer", "materialTop" ) ),
				( ( "add", "out" ), ( "layer", "materialBase" ) ),
				( ( "diffuse", "out" ), ( "add", "material1" ) ),
				( ( "mix", "out" ), ( "add", "material2" ) ),
				( ( "sheen", "out" ), ( "mix", "material1" ) ),
				( ( "emissionMix", "out" ), ( "mix", "material2" ) ),
				( ( "emissionAdd", "out" ), ( "emissionMix", "material1" ) ),
				( ( "emission", "out" ), ( "emissionAdd", "material1" ) ),
				( ( "layer", "out" ), ( "surface", "materialFront" ) ),
			],
			output = ( "surface", "out" ),
		)

		IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

		for handle, name in [
			( "surface", "LamaSurface" ),
			( "layer", "LamaLayer" ),
			( "add", "LamaAdd" ),
			( "mix", "LamaMix" ),
			( "emissionMix", "LamaMix" ),
			( "emissionAdd", "LamaAdd" ),
		] :
			shader = network.getShader( handle )
			self.assertEqual( shader.name, name )
			self.assertEqual( shader.type, "ri:surface" )

		self.assertEqual( network.getShader( "layer" ).parameters["topMix"].value, 0.25 )
		self.assertEqual( network.getShader( "add" ).parameters["weight1"].value, 0.5 )
		self.assertEqual( network.getShader( "mix" ).parameters["mix"].value, 0.75 )
		self.assertEqual( network.input( ( "layer", "materialBase" ) ), ( "add", "out" ) )
		self.assertEqual( network.input( ( "emissionAdd", "material1" ) ), ( "emission", "out" ) )

	def testConvertMaterialXLamaParameterNames( self ) :

		# RenderMan's Lama shaders list MaterialX's `color` and `normal` names as
		# hidden parameters, but ignore them. They must be renamed.

		network = IECoreScene.ShaderNetwork(
			shaders = {
				"diffuse" : IECoreScene.Shader( "ND_lama_diffuse", "shader", { "color" : imath.Color3f( 1, 0, 0 ), "roughness" : 0.5 } ),
				"normal" : IECoreScene.Shader( "ND_normal_vector3", "shader" ),
				"dielectric" : IECoreScene.Shader( "ND_lama_dielectric", "shader", { "rotation" : 0.25 } ),
				"mix" : IECoreScene.Shader( "ND_lama_mix_bsdf", "shader" ),
			},
			connections = [
				( ( "normal", "out" ), ( "diffuse", "normal" ) ),
				( ( "normal", "out" ), ( "dielectric", "normal" ) ),
				( ( "diffuse", "out" ), ( "mix", "material1" ) ),
				( ( "dielectric", "out" ), ( "mix", "material2" ) ),
			],
			output = ( "mix", "out" ),
		)

		IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

		diffuse = network.getShader( "diffuse" )
		self.assertEqual( diffuse.parameters["diffuseColor"].value, imath.Color3f( 1, 0, 0 ) )
		self.assertEqual( diffuse.parameters["roughness"].value, 0.5 )
		self.assertNotIn( "color", diffuse.parameters )
		self.assertEqual( network.input( ( "diffuse", "diffuseNormal" ) ), ( "normal", "out" ) )
		self.assertFalse( network.input( ( "diffuse", "normal" ) ) )

		dielectric = network.getShader( "dielectric" )
		self.assertEqual( dielectric.parameters["anisotropyRotation"].value, 0.25 )
		self.assertEqual( network.input( ( "dielectric", "dielectricNormal" ) ), ( "normal", "out" ) )

	def testConvertMaterialXBSDFsToLama( self ) :

		network = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader( "ND_surface", "surface", { "opacity" : 0.5, "thin_walled" : True } ),
				"layer" : IECoreScene.Shader( "ND_layer_bsdf", "shader" ),
				"sheen" : IECoreScene.Shader( "ND_sheen_bsdf", "shader", { "color" : imath.Color3f( 0.5 ), "roughness" : 0.3025, "weight" : 0.0 } ),
				"mix" : IECoreScene.Shader( "ND_mix_bsdf", "shader", { "mix" : 0.25 } ),
				"diffuse" : IECoreScene.Shader( "ND_oren_nayar_diffuse_bsdf", "shader", { "color" : imath.Color3f( 1, 0, 0 ), "roughness" : 0.08, "weight" : 0.5 } ),
				"conductor" : IECoreScene.Shader( "ND_conductor_bsdf", "shader", { "roughness" : imath.V2f( 0.04 ) } ),
				"dielectric" : IECoreScene.Shader( "ND_dielectric_bsdf", "shader", { "ior" : 1.33, "tint" : imath.Color3f( 0.5 ) } ),
				"roughness" : IECoreScene.Shader( "ND_constant_vector2", "shader" ),
				"normal" : IECoreScene.Shader( "ND_normal_vector3", "shader" ),
			},
			connections = [
				( ( "layer", "out" ), ( "surface", "bsdf" ) ),
				( ( "sheen", "out" ), ( "layer", "top" ) ),
				( ( "mix", "out" ), ( "layer", "base" ) ),
				( ( "diffuse", "out" ), ( "mix", "fg" ) ),
				( ( "conductor", "out" ), ( "mix", "bg" ) ),
				( ( "dielectric", "out" ), ( "conductor", "tangent" ) ),
				( ( "roughness", "out" ), ( "conductor", "roughness" ) ),
				( ( "normal", "out" ), ( "diffuse", "normal" ) ),
			],
			output = ( "surface", "out" ),
		)
		# Not connected to the output, so not converted.
		network.addShader( "unused", IECoreScene.Shader( "ND_dielectric_bsdf", "shader" ) )

		IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

		surface = network.getShader( "surface" )
		self.assertEqual( surface.name, "LamaSurface" )
		self.assertEqual( surface.type, "ri:surface" )
		self.assertEqual( surface.parameters["presence"].value, 0.5 )
		self.assertEqual( surface.parameters["computePresence"].value, 1 )
		self.assertEqual( surface.parameters["materialSides"].value, 2 )
		self.assertEqual( network.input( ( "surface", "materialFront" ) ), ( "layer", "out" ) )

		layer = network.getShader( "layer" )
		self.assertEqual( layer.name, "LamaLayer" )
		self.assertEqual( layer.parameters["layerMode"].value, 3 )
		self.assertEqual( network.input( ( "layer", "materialBase" ) ), ( "mix", "out" ) )

		# A weighted node in the top of a layer is mixed with a clear dielectric,
		# so that what it doesn't reflect reaches the base.

		sheenWeight = network.input( ( "layer", "materialTop" ) ).shader
		self.assertEqual( network.getShader( sheenWeight ).name, "LamaMix" )
		self.assertEqual( network.getShader( sheenWeight ).parameters["mix"].value, 0.0 )
		self.assertEqual( network.input( ( sheenWeight, "material2" ) ), ( "sheen", "out" ) )
		clear = network.getShader( network.input( ( sheenWeight, "material1" ) ).shader )
		self.assertEqual( clear.name, "LamaDielectric" )
		self.assertEqual( clear.parameters["IOR"].value, 1.0 )

		sheen = network.getShader( "sheen" )
		self.assertEqual( sheen.name, "LamaSheen" )
		self.assertEqual( sheen.parameters["sheenColor"].value, imath.Color3f( 0.5 ) )
		self.assertAlmostEqual( sheen.parameters["roughness"].value, 0.5, places = 5 )

		# MaterialX `mix` takes `fg` over `bg`, Lama `material2` over `material1`.

		mix = network.getShader( "mix" )
		self.assertEqual( mix.name, "LamaMix" )
		self.assertEqual( mix.parameters["mix"].value, 0.25 )
		self.assertEqual( network.input( ( "mix", "material1" ) ), ( "conductor", "out" ) )

		# Weighted elsewhere, with `LamaAdd`.

		diffuseWeight = network.input( ( "mix", "material2" ) ).shader
		self.assertEqual( network.getShader( diffuseWeight ).name, "LamaAdd" )
		self.assertEqual( network.getShader( diffuseWeight ).parameters["weight1"].value, 0.5 )
		self.assertEqual( network.getShader( diffuseWeight ).parameters["weight2"].value, 0.0 )
		self.assertEqual( network.input( ( diffuseWeight, "material1" ) ), ( "diffuse", "out" ) )

		diffuse = network.getShader( "diffuse" )
		self.assertEqual( diffuse.name, "LamaDiffuse" )
		self.assertEqual( diffuse.parameters["diffuseColor"].value, imath.Color3f( 1, 0, 0 ) )
		self.assertAlmostEqual( diffuse.parameters["roughness"].value, 0.4, places = 5 )
		self.assertEqual( diffuse.parameters["energyCompensation"].value, 0.0 )
		self.assertEqual( network.input( ( "diffuse", "diffuseNormal" ) ), ( "normal", "out" ) )

		# A connected roughness is converted by MaterialX nodes.

		conductor = network.getShader( "conductor" )
		self.assertEqual( conductor.name, "LamaConductor" )
		self.assertEqual( conductor.parameters["fresnelMode"].value, 1 )
		self.assertAlmostEqual( conductor.parameters["roughness"].value, 0.2, places = 5 )
		sqrt = network.input( ( "conductor", "roughness" ) )
		self.assertEqual( network.getShader( sqrt.shader ).name, "ND_sqrt_float" )
		separate = network.input( ( sqrt.shader, "in" ) )
		self.assertEqual( network.getShader( separate.shader ).name, "ND_separate2_vector2" )
		self.assertEqual( separate.name, "outx" )
		self.assertEqual( network.input( ( separate.shader, "in" ) ), ( "roughness", "out" ) )
		# MaterialX inputs with no Lama equivalent are not connected.
		self.assertEqual( network.inputConnections( "conductor" ), [ IECoreScene.ShaderNetwork.Connection( ( sqrt.shader, "out" ), ( "conductor", "roughness" ) ) ] )

		self.assertFalse( "unused" in network.shaders() )

	def testConvertMaterialXDielectricTints( self ) :

		for scatterMode, inLayerTop, reflectionTint, transmissionTint in [
			( "R", False, imath.Color3f( 0.5 ), imath.Color3f( 0 ) ),
			( "R", True, imath.Color3f( 0.5 ), imath.Color3f( 1 ) ),
			( "T", False, imath.Color3f( 0 ), imath.Color3f( 0.5 ) ),
			( "RT", False, imath.Color3f( 0.5 ), imath.Color3f( 0.5 ) ),
		] :
			with self.subTest( scatterMode = scatterMode, inLayerTop = inLayerTop ) :

				network = IECoreScene.ShaderNetwork(
					shaders = {
						"surface" : IECoreScene.Shader( "ND_surface", "surface" ),
						"dielectric" : IECoreScene.Shader(
							"ND_dielectric_bsdf", "shader",
							{ "tint" : imath.Color3f( 0.5 ), "scatter_mode" : scatterMode, "roughness" : imath.V2f( 0.09 ) }
						),
					},
					connections = [
						( ( "dielectric", "out" ), ( "surface", "bsdf" ) ),
					],
					output = ( "surface", "out" ),
				)
				if inLayerTop :
					network.addShader( "layer", IECoreScene.Shader( "ND_layer_bsdf", "shader" ) )
					network.addShader( "base", IECoreScene.Shader( "ND_oren_nayar_diffuse_bsdf", "shader" ) )
					network.removeConnection( ( ( "dielectric", "out" ), ( "surface", "bsdf" ) ) )
					network.addConnection( ( ( "dielectric", "out" ), ( "layer", "top" ) ) )
					network.addConnection( ( ( "base", "out" ), ( "layer", "base" ) ) )
					network.addConnection( ( ( "layer", "out" ), ( "surface", "bsdf" ) ) )

				IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

				dielectric = network.getShader( "dielectric" )
				self.assertEqual( dielectric.name, "LamaDielectric" )
				self.assertEqual( dielectric.parameters["reflectionTint"].value, reflectionTint )
				self.assertEqual( dielectric.parameters["transmissionTint"].value, transmissionTint )
				self.assertAlmostEqual( dielectric.parameters["roughness"].value, 0.3, places = 5 )

	def testConvertMaterialXHairToLama( self ) :

		# Chiang et al. 2016, equations 7 and 9, which `chiang_hair_roughness` and
		# `chiang_hair_absorption_from_color` use.
		def variance( roughness ) :
			return ( 0.726 * roughness + 0.812 * roughness ** 2 + 3.7 * roughness ** 20 ) ** 2
		def colorFactor( b ) :
			return 5.969 - 0.215 * b + 2.532 * b ** 2 - 10.73 * b ** 3 + 5.574 * b ** 4 + 0.245 * b ** 5

		def network( absorption, cuticleAngle = 0.511, tintTRT = imath.Color3f( 0.5, 0.5, 1 ) ) :

			result = IECoreScene.ShaderNetwork(
				shaders = {
					"surface" : IECoreScene.Shader( "ND_surface", "surface" ),
					"hair" : IECoreScene.Shader(
						"ND_chiang_hair_bsdf", "shader",
						{
							"tint_R" : imath.Color3f( 1, 0.5, 0.5 ), "tint_TT" : imath.Color3f( 0.5, 0.5, 1 ), "tint_TRT" : tintTRT,
							"ior" : 1.6, "cuticle_angle" : cuticleAngle,
						}
					),
					"roughness" : IECoreScene.Shader( "ND_chiang_hair_roughness", "shader", { "longitudinal" : 0.2, "azimuthal" : 0.3 } ),
				},
				connections = [ ( ( "hair", "out" ), ( "surface", "bsdf" ) ) ] + [
					( ( "roughness", "roughness_" + lobe ), ( "hair", "roughness_" + lobe ) ) for lobe in ( "R", "TT", "TRT" )
				],
				output = ( "surface", "out" ),
			)
			if isinstance( absorption, IECoreScene.Shader ) :
				result.addShader( "absorption", absorption )
				result.addConnection( ( ( "absorption", "absorption" ), ( "hair", "absorption_coefficient" ) ) )
			else :
				hair = result.getShader( "hair" ).copy()
				hair.parameters["absorption_coefficient"] = IECore.V3fData( absorption )
				result.setShader( "hair", hair )
			return result

		absorption = imath.V3f( 0.5, 1.0, 2.0 )
		n = network( absorption )
		with IECore.CapturingMessageHandler() as mh :
			IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( n )
		self.assertEqual( [ m.message for m in mh.messages ], [] )

		self.assertEqual( n.input( ( "surface", "materialFront" ) ), ( "hair", "out" ) )
		hair = n.getShader( "hair" )
		self.assertEqual( hair.name, "LamaHairChiang" )

		# Lama takes the roughnesses `chiang_hair_roughness` maps to variances, per lobe
		# with its scales of 0.5 (TT) and 2 (TRT).
		self.assertAlmostEqual( hair.parameters["ltRoughnessR"].value, 0.2, places = 4 )
		self.assertAlmostEqual( variance( hair.parameters["ltRoughnessTT"].value ), variance( 0.2 ) * 0.25, places = 5 )
		self.assertAlmostEqual( variance( hair.parameters["ltRoughnessTRT"].value ), variance( 0.2 ) * 4, places = 5 )
		self.assertAlmostEqual( hair.parameters["azRoughness"].value, 0.3, places = 4 )
		self.assertNotIn( "roughness", n.shaders() )

		self.assertEqual( hair.parameters["colorR"].value, imath.Color3f( 1, 0.5, 0.5 ) )
		self.assertEqual( hair.parameters["colorTintTT"].value, imath.Color3f( 0.5, 0.5, 1 ) )
		self.assertAlmostEqual( hair.parameters["IOR"].value, 1.6, places = 5 )
		# A tilt of 0.011 * 180 = 1.98 degrees, which Lama gives the other way.
		self.assertAlmostEqual( hair.parameters["offset"].value, -1.98, places = 4 )

		# Lama remaps the colour to absorption, as `chiang_hair_absorption_from_color` does.
		self.assertEqual( hair.parameters["remapColorTT"].value, 1 )
		for i in range( 3 ) :
			self.assertAlmostEqual(
				hair.parameters["colorTT"].value[i], math.exp( -math.sqrt( absorption[i] ) * colorFactor( 0.3 ) ), places = 5
			)

		# A connected absorption is converted to the colour by MaterialX nodes.

		n = network( IECoreScene.Shader( "ND_deon_hair_absorption_from_melanin", "shader", { "melanin_concentration" : 0.6 } ) )
		IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( n )
		convert = n.input( ( "hair", "colorTT" ) )
		self.assertEqual( n.getShader( convert.shader ).name, "ND_convert_vector3_color3" )
		exp = n.input( ( convert.shader, "in" ) )
		self.assertEqual( n.getShader( exp.shader ).name, "ND_exp_vector3" )
		multiply = n.input( ( exp.shader, "in" ) )
		self.assertEqual( n.getShader( multiply.shader ).name, "ND_multiply_vector3FA" )
		self.assertAlmostEqual( n.getShader( multiply.shader ).parameters["in2"].value, -colorFactor( 0.3 ), places = 4 )
		sqrt = n.input( ( multiply.shader, "in1" ) )
		self.assertEqual( n.getShader( sqrt.shader ).name, "ND_sqrt_vector3" )
		self.assertEqual( n.input( ( sqrt.shader, "in" ) ), ( "absorption", "absorption" ) )

		# What Lama can't represent is reported : a tilt over its limit of 10 degrees
		# (which is clamped), and a TRT tint other than the TT one.

		n = network( absorption, cuticleAngle = 0.7, tintTRT = imath.Color3f( 1 ) )
		with IECore.CapturingMessageHandler() as mh :
			IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( n )
		self.assertEqual( len( mh.messages ), 2, [ m.message for m in mh.messages ] )
		self.assertIn( "`tint_TRT` other than `tint_TT`", mh.messages[0].message )
		self.assertIn( "`cuticle_angle` outside", mh.messages[1].message )
		self.assertEqual( n.getShader( "hair" ).parameters["offset"].value, -10.0 )

	def testConvertMaterialXOpenPBR( self ) :

		# `open_pbr_surface` is translated to `standard_surface` by MaterialX's
		# translation node, and rendered with `PxrSurface`.

		network = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader(
					"ND_open_pbr_surface_surfaceshader", "surface",
					{
						"base_color" : imath.Color3f( 0.5, 0.25, 0.125 ),
						"specular_weight" : 0.0,
						"geometry_coat_tangent" : imath.V3f( 1, 0, 0 ),
					}
				),
				"coatColor" : IECoreScene.Shader( "ND_constant_color3", "shader", { "value" : imath.Color3f( 1, 0, 0 ) } ),
				"normal" : IECoreScene.Shader( "ND_constant_vector3", "shader", { "value" : imath.V3f( 0, 1, 0 ) } ),
			},
			connections = [
				( ( "coatColor", "out" ), ( "surface", "coat_color" ) ),
				( ( "normal", "out" ), ( "surface", "geometry_normal" ) ),
			],
			output = ( "surface", "out" ),
		)

		IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

		self.assertEqual( network.getShader( network.getOutput().shader ).name, "PxrSurface" )
		self.assertEqual( network.getShader( "surface" ).name, "__renderman/__StandardSurfaceParameters.oso" )

		translation = network.getShader( "surfaceToStandardSurface" )
		self.assertEqual( translation.name, "ND_open_pbr_surface_to_standard_surface" )
		self.assertEqual( translation.parameters["base_color"].value, imath.Color3f( 0.5, 0.25, 0.125 ) )
		self.assertEqual( translation.parameters["specular_weight"].value, 0.0 )
		self.assertNotIn( "geometry_coat_tangent", translation.parameters )
		self.assertNotIn( "geometry_normal", translation.parameters )
		self.assertEqual( network.input( ( "surfaceToStandardSurface", "coat_color" ) ), ( "coatColor", "out" ) )

		self.assertEqual( network.input( ( "surface", "base_color" ) ), ( "surfaceToStandardSurface", "base_color_out" ) )
		self.assertEqual( network.input( ( "surface", "thin_walled" ) ), ( "surfaceToStandardSurface", "thin_walled_out" ) )
		self.assertEqual( network.input( ( "surface", "normalIn" ) ), ( "normal", "out" ) )

	def testConvertMaterialXUnsupportedBSDF( self ) :

		network = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader( "ND_surface", "surface" ),
				"burley" : IECoreScene.Shader( "ND_burley_diffuse_bsdf", "shader" ),
			},
			connections = [
				( ( "burley", "out" ), ( "surface", "bsdf" ) ),
			],
			output = ( "surface", "out" ),
		)

		with IECore.CapturingMessageHandler() as mh :
			IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

		self.assertEqual( len( mh.messages ), 1 )
		self.assertIn( "has no Lama equivalent", mh.messages[0].message )
		self.assertEqual( network.getShader( "surface" ).name, "LamaSurface" )
		self.assertFalse( network.input( ( "surface", "materialFront" ) ) )

	def testConvertUSDLights( self ) :

		def expectedLightParameters( parameters ) :

			# Start with defaults
			result = {
				"intensity" : 1.0,
				"exposure" : 0.0,
				"lightColor" : imath.Color3f( 1.0, 1.0, 1.0 ),
				"diffuse" : 1.0,
				"specular" : 1.0,
				"areaNormalize" : False,  # Common to all lights except DomeLight
				"enableTemperature" : False,
				"temperature" : 6500.0,
				"enableShadows" : True,
				"shadowColor" : imath.Color3f( 0.0, 0.0, 0.0 ),
				"shadowDistance" : -1.0,
				"shadowFalloff" : -1.0,
				"shadowFalloffGamma" : 1.0,
			}
			result.update( parameters )
			return result

		for testName, shaders in {

			# Basic SphereLight -> point_light conversion, testing default values

			"defaultParameters" : [

				IECoreScene.Shader( "SphereLight", "light", {} ),

				IECoreScene.Shader(
					"PxrSphereLight", "light",
					expectedLightParameters( {} )
				)

			],

			# Basic SphereLight -> PxrSphereLight conversion

			"sphereLightToPointLight" : [

				IECoreScene.Shader(
					"SphereLight", "light",
					{
						"intensity" : 2.5,
						"exposure" : 1.1,
						"color" : imath.Color3f( 1, 2, 3 ),
						"diffuse" : 0.5,
						"specular" : 0.75,
						"radius" : 0.5,
						"normalize" : True,
						"enableColorTemperature" : True,
						"colorTemperature" : 5500.0,
						"ri:light:thinShadow" : False,
					}
				),

				IECoreScene.Shader(
					"PxrSphereLight", "light",
					expectedLightParameters( {
						"intensity" : 2.5,
						"exposure" : 1.1,
						"lightColor" : imath.Color3f( 1, 2, 3 ),
						"diffuse" : 0.5,
						"specular" : 0.75,
						"areaNormalize" : True,
						"enableTemperature" : True,
						"temperature" : 5500.0,
						"thinShadow" : False,
					} )
				),

			],

			"shadowAPI" : [

				IECoreScene.Shader(
					"SphereLight", "light",
					{
						"shadow:enable" : False,
						"shadow:color" : imath.V3f( 1.0, 0.0, 0.0 ),
						"shadow:distance" : 2.0,
						"shadow:falloff" : 3.0,
						"shadow:falloffGamma" : 0.5,
					}
				),

				IECoreScene.Shader(
					"PxrSphereLight", "light",
					expectedLightParameters( {
						"enableShadows" : False,
						"shadowColor" : imath.Color3f( 1.0, 0.0, 0.0 ),
						"shadowDistance" : 2.0,
						"shadowFalloff" : 3.0,
						"shadowFalloffGamma" : 0.5,
					} )
				),

			],

			"diskLight" : [

				IECoreScene.Shader(
					"DiskLight", "light",
					{
						"radius" : 2.0,
					}
				),

				IECoreScene.Shader( "PxrDiskLight", "light", expectedLightParameters( {} ) )

			],

			"rectLight" : [

				IECoreScene.Shader(
					"RectLight", "light",
					{
						"width" : 20.0,
						"height" : 60.0,
						"texture:file" : "test.tex",
					}
				),

				IECoreScene.Shader(
					"PxrRectLight", "light",
					expectedLightParameters( {
						"lightColorMap" : "test.tex",
					} )
				),

			],

			"rectLightNoTexture" : [

				IECoreScene.Shader(
					"RectLight", "light",
					{
						"width" : 20.0,
						"height" : 60.0,
					}
				),

				IECoreScene.Shader( "PxrRectLight", "light", expectedLightParameters( {} ) ),

			],

			"distantLightDefault" : [

				IECoreScene.Shader( "DistantLight", "light", {} ),

				IECoreScene.Shader(
					"PxrDistantLight", "light",
					expectedLightParameters( {
						"intensity" : 50000.0,
						"angleExtent" : 0.53,
					} )
				),
			],

			"distantLight" : [

				IECoreScene.Shader(
					"DistantLight", "light",
					{
						"intensity" : 11.0,
						"angle" : 2.0,
					}
				),

				IECoreScene.Shader(
					"PxrDistantLight", "light",
					expectedLightParameters( {
						"intensity" : 11.0,
						"angleExtent" : 2.0,
					} )
				)

			],

			"domeLight" : [

				IECoreScene.Shader(
					"DomeLight", "light",
					{
						"texture:file" : "test.tex",
						"texture:format" : "automatic",
					}
				),

				IECoreScene.Shader(
					"PxrDomeLight", "light",
					{
						k : v for k, v in expectedLightParameters( {
							"lightColorMap" : "test.tex"
						} ).items() if k != "areaNormalize"
					}
				),
			],

			"cylinderLight" : [

				IECoreScene.Shader(
					"CylinderLight", "light",
					{
						"length" : 2.0,
						"radius" : 4.0,
					}
				),

				IECoreScene.Shader(
					"PxrCylinderLight", "light",
					expectedLightParameters( {} )
				)
			],

			"treatAsPoint" : [

				IECoreScene.Shader(
					"SphereLight", "light",
					{
						"treatAsPoint" : True,
					}
				),

				IECoreScene.Shader(
					"PxrSphereLight", "light",
					expectedLightParameters( {} )
				),

			],

			"treatAsLine" : [

				IECoreScene.Shader(
					"CylinderLight", "light",
					{
						"treatAsLine" : True,
					}
				),

				IECoreScene.Shader(
					"PxrCylinderLight", "light",
					expectedLightParameters( {} )
				),

			],

			"sphereLightToPhotometricLight" : [

				IECoreScene.Shader(
					"SphereLight", "light",
					{
						"shaping:ies:file" : "photometric.ies",
						"shaping:ies:angleScale" : 2.0,
						"shaping:ies:normalize" : True
					}
				),

				IECoreScene.Shader(
					"PxrSphereLight", "light",
					expectedLightParameters( {
						"iesProfile" : "photometric.ies",
						"iesProfileScale" : 2.0,
						"iesProfileNormalize" : True,
					} )
				),

			],

			"sphereLightToPhotometricLightEmptyProfile" : [

				IECoreScene.Shader(
					"SphereLight", "light",
					{
						"shaping:ies:file" : "",
						"shaping:ies:angleScale" : 2.0,
						"shaping:ies:normalize" : True,
					}
				),

				IECoreScene.Shader( "PxrSphereLight", "light", expectedLightParameters( {} ) ),

			],

			"sphereLightToSpotLight" : [

				IECoreScene.Shader(
					"SphereLight", "light",
					{
						"shaping:cone:angle" : 20.0,
						"shaping:cone:softness" : 0.5,
					}
				),

				IECoreScene.Shader(
					"PxrSphereLight", "light",
					expectedLightParameters( {
						"coneAngle" : 20.0,
						"coneSoftness" : 0.5,
					} )
				),

			],

			"sphereLightToPhotoMetricAndSpot" : [

				IECoreScene.Shader(
					"SphereLight", "light",
					{
						"shaping:ies:file" : "photometric.ies",
						"shaping:ies:angleScale" : 2.0,
						"shaping:ies:normalize" : True,
						"shaping:cone:angle" : 20.0,
						"shaping:cone:softness" : 0.5,
					}
				),

				IECoreScene.Shader(
					"PxrSphereLight", "light",
					expectedLightParameters( {
						"iesProfile" : "photometric.ies",
						"iesProfileScale" : 2.0,
						"iesProfileNormalize" : True,
						"coneAngle" : 20.0,
						"coneSoftness" : 0.5,
					} )
				),

			],

			"emissionFocus" : [

				IECoreScene.Shader(
					"RectLight", "light",
					{
						"shaping:focus" : 0.5,
						"shaping:focusTint" : imath.Color3f( 0.1, 0.2, 0.3 ),
					}
				),

				IECoreScene.Shader(
					"PxrRectLight", "light",
					expectedLightParameters( {
						"emissionFocus" : 0.5,
						"emissionFocusTint" : imath.Color3f( 0.1, 0.2, 0.3 ),
					} )
				),

			],

		}.items() :
			with self.subTest( testName = testName ) :

				network = IECoreScene.ShaderNetwork(
					shaders = {
						"light" : shaders[0],
					},
					output = "light"
				)

				IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )

				self.__assertShadersEqual( network.getShader( "light" ), shaders[1], "Testing {}".format( testName ) )

	def testUSDLightTransform( self ) :

		for shader, transform in {

			IECoreScene.Shader( "SphereLight", "light", { "radius" : 2.0 } ) : imath.M44f().scale( imath.V3f( 4.0 ) ),
			IECoreScene.Shader( "RectLight", "light", { "width" : 20.0, "height" : 60.0 } ) : imath.M44f().scale( imath.V3f( 20.0, 60.0, 1.0 ) ),
			IECoreScene.Shader( "DiskLight", "light", { "radius" : 2.0 } ) : imath.M44f().scale( imath.V3f( 4.0 ) ),
			IECoreScene.Shader( "DistantLight", "light", { "angle" : 2.0 } ) : imath.M44f(),
			IECoreScene.Shader( "DomeLight", "light", {} ) : imath.M44f(),
			IECoreScene.Shader( "CylinderLight", "light", { "length" : 2.0, "radius" : 4.0 } ) : imath.M44f().scale( imath.V3f( 2.0, 8.0, 8.0 ) ),
			IECoreScene.Shader( "SphereLight", "light", { "treatAsPoint" : True } ) : imath.M44f().scale( imath.V3f( 1.0 ) ),
			IECoreScene.Shader( "CylinderLight", "light", { "treatAsLine" : True } ) : imath.M44f().scale( imath.V3f( 1.0 ) ),

		}.items() :
			with self.subTest() :

				self.assertEqual(
					IECoreRenderMan.ShaderNetworkAlgo.usdLightTransform( shader ),
					transform,
					"Testing {}".format( shader.name )
				)

	def testDomeLightNotAutomatic( self ) :

		shaderNetwork = IECoreScene.ShaderNetwork(
			shaders = {
				"light" : IECoreScene.Shader(
					"DomeLight", "light",
					{
						"texture:format" : "latlong",
					}
				)
			},
			output = "light",
		)

		with IECore.CapturingMessageHandler() as mh :
			IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( shaderNetwork )
			self.assertEqual( len( mh.messages ), 1 )
			self.assertEqual( mh.messages[0].level, mh.Level.Warning )
			self.assertEqual(
				mh.messages[0].message,
				"Unsupported value \"latlong\" for DomeLight.format. Only \"automatic\" is supported. Format will be read from texture file."
			)

	def testVStructConditionalParameterComparison( self ) :

		Type = IECoreRenderMan.ShaderNetworkAlgo.VStructAction.Type

		for expression, parameters, expectedType in [
			( "connect if enableRoughSpecular == 1", {}, False ),
			( "connect if enableRoughSpecular == 1", { "enableRoughSpecular" : False }, Type.None_ ),
			( "connect if enableRoughSpecular == 1", { "enableRoughSpecular" : True }, Type.Connect ),
			( "connect if enableRoughSpecular==1", { "enableRoughSpecular" : True }, Type.Connect ),
			( "connect if enableRoughSpecular == 1 else set 0", {}, Type.Set ),
			( "connect if enableRoughSpecular == 1 else connect", {}, Type.Connect ),
		] :

			with self.subTest( expression = expression, parameters = parameters ) :

				action = IECoreRenderMan.ShaderNetworkAlgo.evaluateVStructConditional(
					expression, parameters.get, lambda parameterName : False
				)
				self.assertEqual( action.type, expectedType )

	def testVStructConditionalIsConnected( self ) :

		for expression, connections, expectConnection in [
			( "connect if bumpNormal is connected", [], False ),
			( "connect if bumpNormal is connected", [ "bumpNormal" ], True ),
			( "connect if bumpNormal is connected", [ "otherThing" ], False ),
		] :

			with self.subTest( expression = expression, connections = connections ) :

				action = IECoreRenderMan.ShaderNetworkAlgo.evaluateVStructConditional(
					expression, lambda parameterName : None, lambda parameterName : parameterName in connections
				)
				self.assertEqual(
					action.type,
					IECoreRenderMan.ShaderNetworkAlgo.VStructAction.Type.Connect if expectConnection else IECoreRenderMan.ShaderNetworkAlgo.VStructAction.Type.None_
				)

	def testVStructConditionalSetIf( self ) :

		for expression, connections, expectedValue in [
			( "set 1 if ( bumpNormal is connected ) else set 0", [], 0 ),
			( "set 1 if bumpNormal is connected else set 0", [ "bumpNormal" ], 1 ),
			( "set 1 if bumpNormal is connected", [], None ),
		] :

			with self.subTest( expression = expression, connections = connections ) :

				action = IECoreRenderMan.ShaderNetworkAlgo.evaluateVStructConditional(
					expression, lambda parameterName : None, lambda parameterName : parameterName in connections
				)
				if expectedValue is not None :
					self.assertEqual( action.type, IECoreRenderMan.ShaderNetworkAlgo.VStructAction.Type.Set )
					self.assertEqual( action.value, expectedValue )
				else :
					self.assertEqual( action.type, IECoreRenderMan.ShaderNetworkAlgo.VStructAction.Type.None_ )

	def testVStructConditionalBooleanExpression( self ) :

		for expression, connections, parameters, expectConnection in [
			( "connect if foo is connected or bar == 1", [], {}, False ),
			( "connect if foo is connected or bar == 1", [ "foo" ], {}, True ),
			( "connect if foo is connected or bar == 1", [ "foo" ], { "bar" : True }, True ),
			( "connect if foo is connected or bar == 1", [], { "bar" : True }, True ),
			( "connect if foo is connected and bar == 1", [], {}, False ),
			( "connect if foo is connected and bar == 1", [ "foo" ], {}, False ),
			( "connect if foo is connected and bar == 1", [ "foo" ], { "bar" : True }, True ),
			( "connect if foo is connected and bar == 1", [], { "bar" : True }, False ),
		] :

			with self.subTest( expression = expression, parameters = parameters, connections = connections ) :

				action = IECoreRenderMan.ShaderNetworkAlgo.evaluateVStructConditional(
					expression, parameters.get, lambda parameterName : parameterName in connections
				)

	def testVStructConditionalParentheses( self ) :

		for expression, parameters, expectConnection in [
			( "connect if (enableRoughSpecular == 1)", { "enableRoughSpecular" : False }, False ),
			( "connect if (enableRoughSpecular == 1)", { "enableRoughSpecular" : True }, True ),
			( "connect if ( enableRoughSpecular == 1 )", { "enableRoughSpecular" : False }, False ),
			( "connect if ( enableRoughSpecular == 1 )", { "enableRoughSpecular" : True }, True ),
			( "connect if ( x == 1 and y == 1 ) or z == 1", { "x" : True, "y" : True }, True ),
			( "connect if ( x == 1 and y == 1 ) or z == 1", { "x" : True }, False ),
			( "connect if x == 1 and ( y == 1 or z == 1 )", { "x" : True, "z" : True }, True ),
			( "connect if x == 1 and ( y == 1 or z == 1 )", { "z" : True }, False ),
		] :

			with self.subTest( expression = expression, parameters = parameters ) :

				action = IECoreRenderMan.ShaderNetworkAlgo.evaluateVStructConditional(
					expression, parameters.get, lambda parameterName : False
				)
				self.assertEqual(
					action.type,
					IECoreRenderMan.ShaderNetworkAlgo.VStructAction.Type.Connect if expectConnection else IECoreRenderMan.ShaderNetworkAlgo.VStructAction.Type.None_
				)

	def testVStructConditionalUnbalancedParentheses( self ) :

		for expression in [
			"connect if (enableRoughSpecular == 1",
			"connect if ((enableRoughSpecular == 1)",
		] :
			with self.subTest( expression = expression ) :

				with self.assertRaisesRegex( RuntimeError, "Unbalanced parentheses" ) :

					IECoreRenderMan.ShaderNetworkAlgo.evaluateVStructConditional(
						"connect if (enableRoughSpecular == 1", lambda parameterName : None, lambda parameterName : False
					)

	def testVStructConditionalBadValue( self ) :

		for expression in [
			"set 1a",
			"set b",
			"set b",
		] :
			with self.assertRaises( RuntimeError ) :
				IECoreRenderMan.ShaderNetworkAlgo.evaluateVStructConditional(
					expression, lambda parameterName : None, lambda parameterName : False
				)

	def testResolveVStructs( self ) :

		for enableDiffuse in ( True, False, None ) :

			with self.subTest( enableDiffuse = enableDiffuse ) :

				shaderNetwork = IECoreScene.ShaderNetwork(

					shaders = {
						"layer" : IECoreScene.Shader(
							"PxrLayer", "osl:shader",
							{ "enableDiffuse" : enableDiffuse } if enableDiffuse is not None else {}
						),
						"layerMixer" : IECoreScene.Shader(
							"PxrLayerMixer", "osl:shader",
							{
							}
						),
						"surface" : IECoreScene.Shader(
							"PxrSurface", "ri:surface",
							{
							}
						),
					},

					connections = [

						( ( "layer", "pxrMaterialOut" ), ( "layerMixer", "baselayer" ) ),
						( ( "layerMixer", "pxrMaterialOut" ), ( "surface", "inputMaterial" ) ),

					],

					output = "surface",

				)

				IECoreRenderMan.ShaderNetworkAlgo.resolveVStructs( shaderNetwork )

				if enableDiffuse in ( True, None ) : # `None` should fall back to default value, which is `True`.
					self.assertEqual( shaderNetwork.input( ( "layerMixer", "baselayer_diffuseGain" ) ), ( "layer", "pxrMaterialOut_diffuseGain" ) )
					self.assertEqual( shaderNetwork.getShader( "layerMixer" ).parameters["baselayer_enableDiffuse"].value, True )
				else :
					self.assertFalse( shaderNetwork.input( ( "layerMixer", "baselayer_diffuseGain" ) ) )
					self.assertEqual( shaderNetwork.getShader( "layerMixer" ).parameters["baselayer_enableDiffuse"].value, False )

	def testUSDMeshLight( self ) :

		attributes = IECore.CompoundObject(
			{
				"light" : IECoreScene.ShaderNetwork(
					shaders = {
						"light" : IECoreScene.Shader( "MeshLight", "light" )
					},
					output = "light"
				)
			}
		)

		modifiedAttributes = IECoreRenderMan.ShaderNetworkAlgo.convertUSDMeshLightAttributes( attributes )
		lightNetwork = modifiedAttributes["light"]

		self.assertEqual( len( lightNetwork.shaders() ), 1 )
		shader = lightNetwork.getShader( "light" )
		self.assertIsNotNone( shader )
		self.assertEqual( shader.name, "PxrMeshLight" )
		self.assertEqual( shader.type, "ri:light" )
		self.assertNotIn( "textureColor", shader.parameters )
		self.assertFalse( lightNetwork.input( ( "light", "textureColor" ) ) )

		for shaderName, emissionColorParameter in [
			( "PxrSurface", "glowColor" ),
			( "PxrLayerSurface", "glowColor" ),
			( "PxrMarschnerHair", "glowColor" ),
			( "LamaEmission", "emissionColor" ),
			( "PxrConstant", "emitColor" ),
			( "PxrDisney", "emitColor" ),
			( "UsdPreviewSurface", "emissiveColor" ),
		] :
			with self.subTest( shaderName = shaderName ) :

				# Surface color only, light color only (no color inputs)

				for surfaceColor in [ imath.Color3f( 0.0 ), imath.Color3f( 1.0 ) ] :
					with self.subTest( surfaceColor = surfaceColor ) :
						attributes = IECore.CompoundObject(
							{
								"light" : IECoreScene.ShaderNetwork(
									shaders = {
										"light" : IECoreScene.Shader(
											"MeshLight", "light",
											{ "color" : imath.Color3f( 0, 1, 0 ), "intensity" : 2.0, "exposure" : 3.0 }
										)
									},
									output = "light"
								),
								"surface" : IECoreScene.ShaderNetwork(
									shaders = {
										"surface" : IECoreScene.Shader(
											shaderName, "ri:surface",
											{ emissionColorParameter : surfaceColor }
										),
									},
									output = "surface"
								)
							}
						)

						originalSurfaceNetwork = attributes["surface"].copy()
						modifiedAttributes = IECoreRenderMan.ShaderNetworkAlgo.convertUSDMeshLightAttributes( attributes )
						lightNetwork = modifiedAttributes["light"]
						surfaceNetwork = modifiedAttributes["surface"]

						self.assertEqual( surfaceNetwork, originalSurfaceNetwork )

						self.assertEqual( len( lightNetwork.shaders() ), 1 )
						shader = lightNetwork.getShader( "light" )
						self.assertIsNotNone( shader )
						self.assertEqual( shader.name, "PxrMeshLight" )
						self.assertEqual( shader.type, "ri:light" )
						self.assertEqual( shader.parameters["lightColor"].value, imath.Color3f( 0, 1, 0 ) )
						self.assertEqual( shader.parameters["textureColor"].value, surfaceColor )
						self.assertEqual( shader.parameters["intensity"].value, 2.0 )
						self.assertEqual( shader.parameters["exposure"].value, 3.0 )
						self.assertFalse( lightNetwork.input( ( "light", "textureColor" ) ) )

				# Surface with color input, light with color only
				# We always connect the texture and let PxrMeshLight deal with the tint internally.

				for lightColor in [ imath.Color3f( 0.0 ), imath.Color3f( 0.0, 0.5, 1.0 ), imath.Color3f( 1.0 ) ] :

					with self.subTest( lightColor = lightColor ) :

						attributes = IECore.CompoundObject(
							{
								"light" : IECoreScene.ShaderNetwork(
									shaders = { "light" : IECoreScene.Shader( "MeshLight", "light", { "color" : lightColor } ) },
									output = "light"
								),
								"surface": IECoreScene.ShaderNetwork(
									shaders = {
										"surface" : IECoreScene.Shader(
											shaderName, "ri:surface",
											{ emissionColorParameter : imath.Color3f( 0.25, 0.5, 0.75 ) }
										),
										"correct" : IECoreScene.Shader(
											"PxrColorCorrect", "ri:shader",
											{ "rgbGain" : 2 }
										),
										"texture" : IECoreScene.Shader(
											"PxrTexture", "ri:shader",
											{ "filename" : "testFile.tex" }
										),
									},
									connections = [
										( ( "texture", "resultRGB" ), ( "correct", "inputRGB" ) ),
										( ( "correct", "resultRGB" ), ( "surface", emissionColorParameter ) ),
									],
									output = "surface"
								)
							}
						)

						if shaderName == "LamaEmission" :
							attributes["surface"].addShader( "lamaSurface", IECoreScene.Shader( "LamaSurface", "ri:surface" ) )
							attributes["surface"].setOutput( "lamaSurface" )
							attributes["surface"].addConnection( ( ( "surface", "bxdf_out"), ( "lamaSurface", "materialFront" ) ) )

						originalSurfaceNetwork = attributes["surface"].copy()
						modifiedAttributes = IECoreRenderMan.ShaderNetworkAlgo.convertUSDMeshLightAttributes( attributes )
						lightNetwork = modifiedAttributes["light"]
						surfaceNetwork = modifiedAttributes["surface"]

						self.assertEqual( surfaceNetwork, originalSurfaceNetwork )

						self.assertEqual( len( lightNetwork.shaders() ), 3 )

						light = lightNetwork.getShader( "light" )
						self.assertIsNotNone( light )
						self.assertEqual( light.name, "PxrMeshLight" )
						self.assertEqual( light.type, "ri:light" )
						self.assertEqual( light.parameters["lightColor"].value, lightColor )
						self.assertEqual( light.parameters["textureColor"].value, imath.Color3f( 0.25, 0.5, 0.75 ) )
						self.assertEqual( lightNetwork.input( ( "light", "textureColor" ) ), ( "correct", "resultRGB" ) )
						self.assertEqual( lightNetwork.input( ( "correct", "inputRGB" ) ), ( "texture", "resultRGB" ) )

						shader = lightNetwork.getShader( "correct" )
						self.assertIsNotNone( shader )
						self.assertEqual( shader.parameters["rgbGain"].value, 2 )

						shader = lightNetwork.getShader( "texture" )
						self.assertIsNotNone( shader )
						self.assertEqual( shader.parameters["filename"].value, "testFile.tex" )


	def testConvertUSDNormalizedDistantLight( self ) :

		# UsdLux's normalised DistantLight has an illuminance of `intensity`. PxrDistantLight's
		# `areaNormalize` keeps that of a 0.53 degree light instead, so the radiance is
		# computed and the light left unnormalised.

		for angle in [ 0.53, 2.0, 10.0 ] :
			network = IECoreScene.ShaderNetwork(
				shaders = { "light" : IECoreScene.Shader( "DistantLight", "light", { "intensity" : 3.0, "angle" : angle, "normalize" : True } ) },
				output = "light"
			)
			IECoreRenderMan.ShaderNetworkAlgo.convertUSDShaders( network )
			light = network.getShader( "light" )
			self.assertEqual( light.name, "PxrDistantLight" )
			self.assertEqual( light.parameters["areaNormalize"], IECore.BoolData( False ) )
			self.assertEqual( light.parameters["angleExtent"], IECore.FloatData( angle ) )
			sizeFactor = math.pi * math.sin( math.radians( angle / 2 ) ) ** 2
			self.assertAlmostEqual( light.parameters["intensity"].value * sizeFactor / 3.0, 1.0, places = 5 )

	def __assertShadersEqual( self, shader1, shader2, message = None ) :

		self.assertEqual( shader1.name, shader2.name, message )
		self.assertEqual( shader1.parameters.keys(), shader2.parameters.keys(), message )
		for k in shader1.parameters.keys() :
			self.assertEqual(
				shader1.parameters[k], shader2.parameters[k],
				"{}(Parameter = {})".format( message or "", k )
			)
