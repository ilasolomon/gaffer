##########################################################################
#
#  Copyright (c) 2025, Alex Fuller. All rights reserved.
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

import pathlib
import unittest

import imath

import IECore
import IECoreScene

import GafferTest
import IECoreMaterialX

class ShaderNetworkAlgoTest( GafferTest.TestCase ) :

	@staticmethod
	def __shaderName( network, handle ) :

		# Converted shaders are named by the path to their `.oso` file, whose
		# name has a `__` prefix.
		return network.getShader( handle ).name.split( "/" )[-1].lstrip( "_" )

	def __imageNetwork( self, name, colorSpace ) :

		parameters = { "file" : "test.png" }
		if colorSpace is not None :
			parameters["file_colorspace"] = IECore.InternedStringData( colorSpace )

		return IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface" ),
				"image" : IECoreScene.Shader( name, "shader", parameters ),
			},
			connections = [ ( ( "image", "out" ), ( "surface", "base_color" ) ) ],
			output = "surface",
		)

	def testImageColorSpace( self ) :

		for imageName, transformName in [
			( "ND_image_color3", "ND_srgb_texture_to_lin_rec709_color3" ),
			( "ND_tiledimage_color3", "ND_srgb_texture_to_lin_rec709_color3" ),
			( "ND_image_color4", "ND_srgb_texture_to_lin_rec709_color4" ),
		] :
			with self.subTest( imageName = imageName ) :

				network = self.__imageNetwork( imageName, "srgb_texture" )
				if imageName.endswith( "color4" ) :
					network.removeConnection( ( ( "image", "out" ), ( "surface", "base_color" ) ) )
					network.addShader( "convert", IECoreScene.Shader( "ND_convert_color4_color3", "shader" ) )
					network.addConnection( ( ( "image", "out" ), ( "convert", "in" ) ) )
					network.addConnection( ( ( "convert", "out" ), ( "surface", "base_color" ) ) )
					consumer = "convert"
				else :
					consumer = "surface"

				IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( network, "cycles", True, True )

				# Struct (color4) connections are made per member, so there may be
				# several connections from the transform.
				transform = list( { c.source.shader for c in network.inputConnections( consumer ) } )
				self.assertEqual( len( transform ), 1 )
				self.assertEqual( self.__shaderName( network, transform[0] ), transformName )
				self.assertEqual(
					{ c.source.shader for c in network.inputConnections( transform[0] ) }, { "image" }
				)
				self.assertEqual( { c.destination.shader for c in network.outputConnections( "image" ) }, { transform[0] } )
				# The OSL image shaders also pass `file_colorspace` to `texture()`, which
				# Arnold applies, so it must be removed to convert only once.
				self.assertNotIn( "file_colorspace", network.getShader( "image" ).parameters )

	def testImageWithoutColorConversion( self ) :

		for colorSpace in [ None, "", "raw", "Raw", "lin_rec709", "auto" ] :
			with self.subTest( colorSpace = colorSpace ) :
				network = self.__imageNetwork( "ND_image_color3", colorSpace )
				IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( network, "cycles", True, True )
				self.assertFalse( any( "_to_lin_rec709" in s.name for s in network.shaders().values() ) )
				self.assertEqual( network.input( ( "surface", "base_color" ) ).shader, "image" )

	def testImageColorSpaceCase( self ) :

		# Files often use OCIO's capitalisation of the MaterialX names.
		for colorSpace, transformName in [
			( "ACEScg", "ND_acescg_to_lin_rec709_color3" ),
			( "sRGB", "ND_srgb_texture_to_lin_rec709_color3" ),
		] :
			with self.subTest( colorSpace = colorSpace ) :
				network = self.__imageNetwork( "ND_image_color3", colorSpace )
				IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( network, "cycles", True, True )
				transform = network.input( ( "surface", "base_color" ) ).shader
				self.assertEqual( self.__shaderName( network, transform ), transformName )

	def testNonColorImageIgnoresColorSpace( self ) :

		# MaterialX only applies colour spaces to colour images.
		network = IECoreScene.ShaderNetwork(
			shaders = {
				"surface" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface" ),
				"image" : IECoreScene.Shader( "ND_image_float", "shader", { "file" : "test.png", "file_colorspace" : IECore.InternedStringData( "srgb_texture" ) } ),
			},
			connections = [ ( ( "image", "out" ), ( "surface", "base" ) ) ],
			output = "surface",
		)
		IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( network, "cycles", True, True )
		self.assertEqual( network.input( ( "surface", "base" ) ).shader, "image" )

	def testUnsupportedImageColorSpace( self ) :

		network = self.__imageNetwork( "ND_image_color3", "notAColorSpace" )
		with IECore.CapturingMessageHandler() as mh :
			IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( network, "cycles", True, True )

		self.assertEqual( network.input( ( "surface", "base_color" ) ).shader, "image" )
		self.assertIn(
			'Unsupported colour space "notAColorSpace" on shader "image". The texture will not be converted.',
			[ m.message for m in mh.messages ]
		)

	def testUSDUVTextureWrapModes( self ) :

		# MaterialX's `UsdUVTexture` passes its wrap modes to OSL's `texture()`, which
		# knows neither "repeat" nor "useMetadata" (the USD default). Its "default"
		# reads the mode from the file's metadata, and is black without it, as
		# UsdPreviewSurface specifies for "useMetadata".

		for wrapS, wrapT, expected in [
			( "repeat", "repeat", ( "periodic", "periodic" ) ),
			( "useMetadata", "clamp", ( "default", "clamp" ) ),
			( "black", "mirror", ( "black", "mirror" ) ),
			( None, None, ( "default", "default" ) ),
		] :
			with self.subTest( wrapS = wrapS, wrapT = wrapT ) :
				parameters = { "file" : "test.png" }
				for name, value in ( ( "wrapS", wrapS ), ( "wrapT", wrapT ) ) :
					if value is not None :
						parameters[name] = IECore.InternedStringData( value )
				n = IECoreScene.ShaderNetwork(
					shaders = {
						"surface" : IECoreScene.Shader( "UsdPreviewSurface", "surface" ),
						"texture" : IECoreScene.Shader( "UsdUVTexture", "shader", parameters ),
					},
					connections = [ ( ( "texture", "rgb" ), ( "surface", "diffuseColor" ) ) ],
					output = "surface",
				)
				IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( n, "cycles", True, True )
				texture = n.getShader( "texture" )
				self.assertEqual( ( texture.parameters["wrapS"].value, texture.parameters["wrapT"].value ), expected )

	def testUSDUVTextureColorSpace( self ) :

		def network( sourceColorSpace, fileColorSpace = None ) :
			parameters = { "file" : "test.png", "sourceColorSpace" : sourceColorSpace }
			if fileColorSpace is not None :
				parameters["file_colorspace"] = IECore.InternedStringData( fileColorSpace )
			return IECoreScene.ShaderNetwork(
				shaders = {
					"surface" : IECoreScene.Shader( "UsdPreviewSurface", "surface" ),
					"texture" : IECoreScene.Shader( "UsdUVTexture", "shader", parameters ),
				},
				connections = [
					( ( "texture", "rgb" ), ( "surface", "diffuseColor" ) ),
					( ( "texture", "g" ), ( "surface", "roughness" ) ),
					( ( "texture", "a" ), ( "surface", "opacity" ) ),
				],
				output = "surface",
			)

		for sourceColorSpace, fileColorSpace, converted in [
			( "sRGB", None, True ),
			( "auto", "srgb_texture", True ),
			( "auto", "sRGB", True ),
			( "raw", "srgb_texture", False ),
			( "auto", None, False ),
		] :
			with self.subTest( sourceColorSpace = sourceColorSpace, fileColorSpace = fileColorSpace ) :

				n = network( sourceColorSpace, fileColorSpace )
				IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( n, "cycles", True, True )

				diffuse = n.input( ( "surface", "diffuseColor" ) )
				roughness = n.input( ( "surface", "roughness" ) )
				opacity = n.input( ( "surface", "opacity" ) )
				# Alpha is never converted.
				self.assertEqual( opacity.shader, "texture" )

				if converted :
					self.assertEqual( self.__shaderName( n, diffuse.shader ), "ND_srgb_texture_to_lin_rec709_color3" )
					self.assertEqual( n.input( ( diffuse.shader, "in" ) ).shader, "texture" )
					self.assertEqual( self.__shaderName( n, roughness.shader ), "ND_extract_color3" )
					self.assertEqual( n.getShader( roughness.shader ).parameters["index"].value, 1 )
					self.assertEqual( n.input( ( roughness.shader, "in" ) ).shader, diffuse.shader )
					# Converted once only : not by `texture()` too.
					self.assertEqual( n.getShader( "texture" ).parameters["file_colorspace"].value, "raw" )
				else :
					self.assertEqual( diffuse.shader, "texture" )
					self.assertEqual( roughness.shader, "texture" )

	def testColor4ConnectionsFromAnySource( self ) :

		# Cycles and RenderMan split color4 and vector4 inputs into their components, which
		# needs the type of the source's output. That used to be guessed from the nodedef
		# name ending in `color4` or `vector4`, so connections from nodes such as
		# `ND_multiply_color4FA` or `ND_ifgreater_color4I` were dropped.

		for sourceName, sourceParameters, destinationName in (
			( "ND_multiply_color4FA", { "in2" : 0.5 }, "ND_convert_color4_color3" ),
			( "ND_ifgreater_color4I", {}, "ND_convert_color4_color3" ),
			( "ND_combine2_color4CF", {}, "ND_convert_color4_color3" ),
			( "ND_multiply_vector4FA", { "in2" : 0.5 }, "ND_convert_vector4_color3" ),
			( "ND_combine2_vector4VF", {}, "ND_convert_vector4_color3" ),
			( "ND_multiply_color4FA", { "in2" : 0.5 }, "ND_convert_vector4_color3" ),
			( "ND_multiply_vector4FA", { "in2" : 0.5 }, "ND_convert_color4_color3" ),
		) :
			for renderer in ( "cycles", "renderman" ) :
				with self.subTest( source = sourceName, destination = destinationName, renderer = renderer ) :

					network = IECoreScene.ShaderNetwork(
						shaders = {
							"source" : IECoreScene.Shader( sourceName, "shader", sourceParameters ),
							"convert" : IECoreScene.Shader( destinationName, "shader" ),
							"surface" : IECoreScene.Shader( "ND_surface_unlit", "surface" ),
						},
						connections = [
							( ( "source", "out" ), ( "convert", "in" ) ),
							( ( "convert", "out" ), ( "surface", "emission_color" ) ),
						],
						output = ( "surface", "out" ),
					)

					with IECore.CapturingMessageHandler() as mh :
						IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( network, renderer, True, True )
					self.assertEqual( [ m.message for m in mh.messages if m.level <= IECore.Msg.Level.Warning ], [] )

					# Every component of `convert.in` comes from the source, directly or through
					# a separate or combine node.
					inputs = network.inputConnections( "convert" )
					self.assertIn( len( inputs ), ( 2, 4 ) )
					for c in inputs :
						self.assertTrue( c.destination.name.startswith( "in." ) )
						source = c.source.shader
						if source != "source" :
							self.assertEqual( { i.source.shader for i in network.inputConnections( source ) }, { "source" } )

	def testUsdMtlxOutputNames( self ) :

		# USD's MaterialX file format plugin names the outputs of shader nodes
		# after their type, eg. `surface`, where MaterialX uses `out`.

		# The shaders feeding `mix` are converted before it when their handles sort first,
		# and after it otherwise. Both orders must give the same result.
		for surface1, surface2, mix in (
			( "surface1", "surface2", "mix" ),
			( "a_surface", "b_surface", "z_mix" ),
		) :
			for renderer in ( "cycles", "arnold", "renderman" ) :
				with self.subTest( renderer = renderer, mix = mix ) :

					network = IECoreScene.ShaderNetwork(
						shaders = {
							surface1 : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface" ),
							surface2 : IECoreScene.Shader( "ND_surface_unlit", "surface" ),
							mix : IECoreScene.Shader( "ND_mix_surfaceshader", "surface", { "mix" : 0.5 } ),
						},
						connections = [
							( ( surface1, "surface" ), ( mix, "fg" ) ),
							( ( surface2, "surface" ), ( mix, "bg" ) ),
						],
						output = ( mix, "surface" ),
					)
					IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( network, renderer, True, True )

					self.assertEqual( network.getOutput(), IECoreScene.ShaderNetwork.Parameter( mix, "out" ) )
					# Cycles and RenderMan connect to the components of the `fg` and `bg` structs.
					self.assertEqual(
						sorted( ( c.destination.name.split( "." )[0], c.source ) for c in network.inputConnections( mix ) ),
						[
							( "bg", IECoreScene.ShaderNetwork.Parameter( surface2, "out" ) ),
							( "fg", IECoreScene.ShaderNetwork.Parameter( surface1, "out" ) ),
						]
					)

		# Outputs that exist are left alone.

		network = IECoreScene.ShaderNetwork(
			shaders = { "surface" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface" ) },
			output = ( "surface", "out" ),
		)
		IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( network, "cycles", True, True )
		self.assertEqual( network.getOutput(), IECoreScene.ShaderNetwork.Parameter( "surface", "out" ) )

	def testCyclesMultiScatterGGX( self ) :

		# Cycles' microfacet closures only compensate the energy of multiple
		# scattering with its `multi_ggx` distribution, so MaterialX shaders
		# calling them are compiled a second time for Cycles, asking for it in
		# place of the `ggx` the MaterialX graphs keep.

		def network() :

			return IECoreScene.ShaderNetwork(
				shaders = {
					"surface" : IECoreScene.Shader( "ND_surface", "surface" ),
					"mix" : IECoreScene.Shader( "ND_mix_bsdf", "shader", { "mix" : 0.5 } ),
					"conductor" : IECoreScene.Shader( "ND_conductor_bsdf", "shader", { "distribution" : "ggx" } ),
					"layer" : IECoreScene.Shader( "ND_layer_bsdf", "shader" ),
					"dielectric" : IECoreScene.Shader( "ND_dielectric_bsdf", "shader" ),
					"schlick" : IECoreScene.Shader( "ND_generalized_schlick_bsdf", "shader" ),
					"diffuse" : IECoreScene.Shader( "ND_oren_nayar_diffuse_bsdf", "shader" ),
					"colour" : IECoreScene.Shader( "ND_constant_color3", "shader", { "value" : imath.Color3f( 1, 0.5, 0 ) } ),
					"standard" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface" ),
				},
				connections = [
					( ( "colour", "out" ), ( "diffuse", "color" ) ),
					( ( "dielectric", "out" ), ( "layer", "top" ) ),
					( ( "schlick", "out" ), ( "layer", "base" ) ),
					( ( "conductor", "out" ), ( "mix", "fg" ) ),
					( ( "layer", "out" ), ( "mix", "bg" ) ),
					( ( "mix", "out" ), ( "surface", "bsdf" ) ),
					( ( "colour", "out" ), ( "standard", "base_color" ) ),
				],
				output = ( "surface", "out" ),
			)

		def code( shader ) :

			with open( shader.name + ".oso", encoding = "utf-8" ) as f :
				return f.read()

		cycles = network()
		with IECore.CapturingMessageHandler() as mh :
			IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( cycles, "cycles", True, True )
		self.assertEqual( [ m.message for m in mh.messages if m.level <= IECore.Msg.Level.Warning ], [] )

		for handle in ( "conductor", "dielectric", "schlick", "standard" ) :
			with self.subTest( handle = handle ) :
				shader = cycles.getShader( handle )
				self.assertIn( "_cycles_", pathlib.Path( shader.name ).name )
				self.assertIn( '"multi_ggx"', code( shader ) )
				# The parameter is still MaterialX's.
				self.assertIn( "distribution", [ p for p in code( shader ).split() ] )

		# Cycles 5.1's `dielectric_bsdf()` closure doesn't invert the IOR on back
		# faces, as MaterialX expects it to, so the Cycles version does.
		self.assertIn( "backfacing() ? 1.0 / ior : ior", code( cycles.getShader( "dielectric" ) ) )
		# And a dielectric that only transmits has no Fresnel term : MaterialX
		# layers the reflection over it.
		self.assertIn( "generalized_schlick_bsdf( N, U, color( 0 ), transmission_tint", code( cycles.getShader( "dielectric" ) ) )

		# Shaders without microfacet closures are shared with the other renderers.
		for handle in ( "surface", "mix", "layer", "diffuse", "colour" ) :
			with self.subTest( handle = handle ) :
				self.assertNotIn( "_cycles_", cycles.getShader( handle ).name )

		# The parameter value is passed as it is : the shader maps it.
		self.assertEqual( cycles.getShader( "conductor" ).parameters["distribution"].value, "ggx" )

		# Other renderers are unaffected.
		for renderer in ( "arnold", "renderman" ) :
			with self.subTest( renderer = renderer ) :
				other = network()
				IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( other, renderer, True, True )
				for handle in ( "conductor", "dielectric", "schlick", "standard" ) :
					self.assertNotIn( "_cycles_", other.getShader( handle ).name )
					self.assertNotIn( '"multi_ggx"', code( other.getShader( handle ) ) )
					self.assertNotIn( "backfacing()", code( other.getShader( handle ) ) )

	def testMistypedOutputNames( self ) :

		# Only the UsdMtlx names (and USD's own, like `result`) are mapped to a
		# shader's only output. Other names are mistakes, which are reported
		# rather than connected to whatever the only output is.

		for renderer in ( "cycles", "arnold", "renderman" ) :
			with self.subTest( renderer = renderer ) :

				network = IECoreScene.ShaderNetwork(
					shaders = {
						"constant" : IECoreScene.Shader( "ND_constant_color3", "shader" ),
						"surface" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface" ),
					},
					connections = [ ( ( "constant", "outt" ), ( "surface", "base_color" ) ) ],
					output = ( "surface", "outt" ),
				)
				with IECore.CapturingMessageHandler() as mh :
					IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( network, renderer, True, True )

				self.assertEqual( network.getOutput(), IECoreScene.ShaderNetwork.Parameter( "surface", "outt" ) )
				self.assertEqual( network.input( ( "surface", "base_color" ) ), IECoreScene.ShaderNetwork.Parameter( "constant", "outt" ) )
				self.assertEqual(
					sorted( m.message for m in mh.messages if m.level == IECore.Msg.Level.Warning ),
					[
						'Shader "constant" has no output "outt" for its connection to "surface.base_color". The connection is left as it is.',
						'Shader "surface" has no output "outt" for the network output. The network output is left as it is.',
					]
				)

				# A type name that isn't the output's type is a mistake too.
				network = IECoreScene.ShaderNetwork(
					shaders = {
						"constant" : IECoreScene.Shader( "ND_constant_color3", "shader" ),
						"surface" : IECoreScene.Shader( "ND_standard_surface_surfaceshader", "surface" ),
					},
					connections = [ ( ( "constant", "surface" ), ( "surface", "base_color" ) ) ],
					output = ( "surface", "out" ),
				)
				with IECore.CapturingMessageHandler() as mh :
					IECoreMaterialX.ShaderNetworkAlgo.convertToOSLNodes( network, renderer, True, True )
				self.assertEqual( network.input( ( "surface", "base_color" ) ), IECoreScene.ShaderNetwork.Parameter( "constant", "surface" ) )
				self.assertEqual( len( [ m for m in mh.messages if m.level == IECore.Msg.Level.Warning ] ), 1 )

if __name__ == "__main__":
	unittest.main()
