##########################################################################
#
#  Copyright (c) 2026, Cinesite VFX Ltd. All rights reserved.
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
import GafferUSD
import GafferUSDUI
import GafferUITest

class USDShaderUITest( GafferUITest.TestCase ) :

	def testPresetsMetadata( self ) :

		node = GafferUSD.USDShader()
		node.loadShader( "UsdPreviewSurface" )

		self.assertEqual(
			Gaffer.Metadata.value( node["parameters"]["opacityMode"], "presetNames" ),
			IECore.StringVectorData( [ "transparent", "presence" ] )
		)

	def testMaterialXNoduleVisibility( self ) :

		# Like Gaffer's other shaders, MaterialX shaders show only their main inputs
		# in the GraphEditor. The rest can be shown with the "+" button.

		def visible( node ) :
			return {
				p.getName() for p in node["parameters"].children()
				if Gaffer.Metadata.value( p, "noduleLayout:visible" ) is not False
			}

		surface = GafferUSD.USDShader()
		surface.loadShader( "ND_standard_surface_surfaceshader" )
		self.assertEqual(
			visible( surface ),
			{
				"base_color", "metalness", "specular_roughness", "transmission", "subsurface",
				"coat", "emission_color", "opacity", "normal",
			}
		)
		self.assertEqual(
			Gaffer.Metadata.value( surface["parameters"], "noduleLayout:customGadget:addButton:gadgetType" ),
			"GafferUI.PlugVisibilityGadget"
		)

		# Other nodes hide MaterialX's `uniform` and `uiadvanced` inputs.
		image = GafferUSD.USDShader()
		image.loadShader( "ND_image_color3" )
		self.assertEqual( visible( image ), { "default", "texcoord" } )

		mix = GafferUSD.USDShader()
		mix.loadShader( "ND_mix_color3" )
		self.assertEqual( visible( mix ), { "fg", "bg", "mix" } )

		# Connected inputs stay visible.
		surface["parameters"]["specular_color"].setInput( image["out"]["out"] )
		self.assertTrue( Gaffer.Metadata.value( surface["parameters"]["specular_color"], "noduleLayout:visible" ) )

		# Non-MaterialX shaders are unchanged.
		preview = GafferUSD.USDShader()
		preview.loadShader( "UsdPreviewSurface" )
		self.assertEqual( visible( preview ), { p.getName() for p in preview["parameters"].children() } )

	def testSingleOptionPresets( self ) :

		# USD gives the only option of `distribution` an empty value. The
		# value must be the name, as with several options, so that the
		# default isn't shown as invalid.

		node = GafferUSD.USDShader()
		node.loadShader( "ND_conductor_bsdf" )

		plug = node["parameters"]["distribution"]
		self.assertEqual( plug.getValue(), "ggx" )
		self.assertEqual( Gaffer.Metadata.value( plug, "presetNames" ), IECore.StringVectorData( [ "ggx" ] ) )
		self.assertEqual( Gaffer.Metadata.value( plug, "presetValues" ), IECore.StringVectorData( [ "ggx" ] ) )

	def testDynamicParameterMetadata( self ) :

		# Parameters that aren't Sdr properties, such as the `<name>_colorspace`
		# plugs that EditMaterial adds, have no metadata from Sdr, and no nodule.

		node = GafferUSD.USDShader()
		node.loadShader( "ND_image_color3" )
		node["parameters"]["file_colorspace"] = Gaffer.StringPlug( flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )

		plug = node["parameters"]["file_colorspace"]
		for name in ( "label", "description", "layout:section", "plugValueWidget:type", "presetNames", "presetValues" ) :
			self.assertIsNone( Gaffer.Metadata.value( plug, name ), name )
		self.assertEqual( Gaffer.Metadata.value( plug, "nodule:type" ), "" )

if __name__ == "__main__":
	unittest.main()

