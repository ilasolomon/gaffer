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

import GafferUSD
import GafferMoonRay
import GafferSceneTest

# Gaffer's tests for every renderer. Features the backend doesn't have yet are
# skipped, with the reason.
class MoonRayRenderTest( GafferSceneTest.RenderTest ) :

	renderer = "MoonRay"
	sceneDescriptionSuffix = ".rdla"
	pointInstancerSupported = True

	@unittest.skip( "Crop windows are not translated yet" )
	def testCropWindow( self ) :
		pass

	@unittest.skip( "MoonRay's log reaches the message handler as Debug messages" )
	def testIDOutput( self ) :
		pass

	@unittest.skip( "`instanceID` outputs are not supported" )
	def testInstanceIDOutput( self ) :
		pass

	@unittest.skip( "`instanceID` outputs are not supported" )
	def testPointInstancerIDOutputs( self ) :
		pass

	@unittest.skip( "`user:` attributes are not given to shaders yet" )
	def testPointInstancerPrototypeAttributes( self ) :
		pass

	@unittest.skip( "`header:` metadata is not written to outputs yet" )
	def testOutputMetadata( self ) :
		pass

	# An emissive standard_surface : MaterialX's `surface_unlit` is not translated.
	def _createConstantShader( self ) :

		shader = GafferUSD.USDShader()
		shader.loadShader( "ND_standard_surface_surfaceshader" )
		shader["parameters"]["base"].setValue( 0 )
		shader["parameters"]["specular"].setValue( 0 )
		shader["parameters"]["emission"].setValue( 1 )
		return shader, shader["parameters"]["emission_color"], shader["out"]["out"]

	def _createEmissiveShader( self ) :

		return self._createConstantShader()

	def _createCheckerShader( self ) :

		shader = GafferUSD.USDShader()
		shader.loadShader( "ND_checkerboard_color3" )
		return shader, shader["parameters"]["color1"], shader["parameters"]["color2"], shader["out"]["out"]

	def _createOptions( self ) :

		# No indirect light, which would lighten shadows.
		options = GafferMoonRay.MoonRayOptions()
		options["options"]["moonray:max_depth"]["enabled"].setValue( True )
		options["options"]["moonray:max_depth"]["value"].setValue( 0 )
		return options

	def _cameraVisibilityAttribute( self ) :

		return "moonray:visible_in_camera"

	def _createDiffuseShader( self ) :

		shader = GafferUSD.USDShader()
		shader.loadShader( "ND_standard_surface_surfaceshader" )
		shader["parameters"]["base"].setValue( 1 )
		shader["parameters"]["specular"].setValue( 0 )
		return shader, shader["parameters"]["base_color"], shader["out"]["out"]

	def _createPointLight( self ) :

		light = GafferUSD.USDLight()
		light.loadShader( "SphereLight" )
		light["parameters"]["radius"].setValue( 0.01 )
		# USD lights are area lights : a small sphere needs a high intensity.
		light["parameters"]["intensity"].setValue( 1000 )
		return light, light["parameters"]["color"]

	def _createDistantLight( self ) :

		light = GafferUSD.USDLight()
		light.loadShader( "DistantLight" )
		return light, light["parameters"]["color"]

	def _createColorAttributeReader( self, attributeName ) :

		shader = GafferUSD.USDShader()
		shader.loadShader( "ND_geompropvalue_color3" )
		shader["parameters"]["geomprop"].setValue( attributeName )
		return shader, shader["out"]["out"]

if __name__ == "__main__":
	unittest.main()
