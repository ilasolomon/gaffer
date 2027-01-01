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
import GafferUI
import GafferUSD
import GafferUSDUI
import GafferUI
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

	def testMaterialXMenu( self ) :

		from GafferMaterialX import _MaterialXUtils

		menu = IECore.MenuDefinition()
		GafferUSDUI.MaterialXShaderMenu.appendShaders( menu, prefix = "/MaterialX" )
		paths = { path for path, item in menu.items() }

		for path in (
			"/MaterialX/Physically-Based Rendering/BSDF/Dielectric BSDF",
			"/MaterialX/Physically-Based Rendering/EDF/Uniform EDF",
			"/MaterialX/Physically-Based Rendering/VDF/Anisotropic VDF",
			"/MaterialX/Physically-Based Rendering/Hair/Chiang Hair Roughness",
			"/MaterialX/Physically-Based Rendering/Layer",
			"/MaterialX/Physically-Based Rendering/Surface Unlit",
			"/MaterialX/Channel/Separate 3",
			"/MaterialX/Conditional/And",
			"/MaterialX/Math/Fract",
			"/MaterialX/NPR/Facing Ratio",
			"/MaterialX/Organization/Dot",
			"/MaterialX/Procedural 2D/Fractal 2D",
			"/MaterialX/Texture/Triplanar Projection",
			"/MaterialX/Texture/glTF/glTF Image",
		) :
			self.assertIn( path, paths )

		# Every entry creates a node (named after the label, which must make a valid
		# name : "d'Eon Hair Absorption From Melanin" didn't), loading a MaterialX
		# shader with parameters or outputs. USDShader can't load matrix parameters
		# yet, so nodes with only matrix parameters load empty.
		matrixOnly = { "ND_invertmatrix_matrix33", "ND_transpose_matrix33" }
		menuItems = GafferUSDUI.MaterialXShaderMenu._menuItems()
		self.assertEqual( len( menuItems ), sum( len( labels ) for labels in _MaterialXUtils.menuShaders.values() ) )
		for menuItem in menuItems :
			with self.subTest( menuPath = menuItem.menuPath ) :
				with IECore.CapturingMessageHandler() as mh :
					node = menuItem.nodeCreator()
				for m in mh.messages :
					self.assertRegex( m.message, r'Unable to load parameter ".*" of type "matrix[34]d"' )
				self.assertIsInstance( node, GafferUSD.USDShader )
				self.assertEqual( node.getName(), "".join( c for c in menuItem.menuPath.rpartition( "/" )[2] if c.isalnum() or c == "_" ) )
				shaderName = node["name"].getValue()
				self.assertTrue( shaderName.startswith( "ND_" ) )
				if shaderName not in matrixOnly :
					self.assertTrue( len( node["parameters"] ) or len( node["out"] ) )

		deon = [ m for m in menuItems if m.menuPath.endswith( "/d'Eon Hair Absorption From Melanin" ) ]
		self.assertEqual( len( deon ), 1 )
		node = deon[0].nodeCreator()
		self.assertEqual( node.getName(), "dEonHairAbsorptionFromMelanin" )
		self.assertEqual( node["name"].getValue(), "ND_deon_hair_absorption_from_melanin" )

	def testColorUpdatesWhenNameIsSet( self ) :

		# A duplicated node gets its shader name after its gadget is made, so the
		# gadget must hear that its colour may have changed.

		script = Gaffer.ScriptNode()
		script["shader"] = GafferUSD.USDShader()
		script["shader"].loadShader( "ND_image_color3" )

		graphGadget = GafferUI.GraphGadget( script )
		self.assertIsNotNone( Gaffer.Metadata.value( script["shader"], "nodeGadget:color" ) )

		script.execute( script.serialise( filter = Gaffer.StandardSet( [ script["shader"] ] ) ) )
		duplicate = script["shader1"]
		self.assertIsNotNone( graphGadget.nodeGadget( duplicate ) )
		self.assertEqual(
			Gaffer.Metadata.value( duplicate, "nodeGadget:color" ),
			Gaffer.Metadata.value( script["shader"], "nodeGadget:color" )
		)

		changes = []
		connection = Gaffer.Metadata.nodeValueChangedSignal( duplicate ).connect(
			lambda node, key, reason : changes.append( key ), scoped = True
		)
		duplicate.loadShader( "UsdPreviewSurface" )
		count = changes.count( "nodeGadget:color" )
		self.assertGreater( count, 0 )

		# Making the gadget again doesn't connect the node twice, and the flag
		# that says so isn't saved.
		GafferUI.NodeGadget.create( duplicate )
		del changes[:]
		duplicate.loadShader( "ND_image_color3" )
		self.assertEqual( changes.count( "nodeGadget:color" ), count )
		self.assertNotIn( "materialXUI:colorUpdates", script.serialise() )

		# Other plugs don't count.
		del changes[:]
		duplicate["parameters"]["file"].setValue( "x.png" )
		self.assertNotIn( "nodeGadget:color", changes )

	def testMaterialXSignaturePresets( self ) :

		# Signatures containing "_" switch too.
		for shaderName, expected in (
			( "ND_gltf_image_float_float_1_0", [ "ND_gltf_image_color3_color3_1_0", "ND_gltf_image_color4_color4_1_0", "ND_gltf_image_float_float_1_0", "ND_gltf_image_vector3_vector3_1_0" ] ),
			( "ND_layer_vdf", [ "ND_layer_bsdf", "ND_layer_vdf" ] ),
			( "ND_convert_float_color3", None ),
			( "ND_add_color3", None ),
		) :
			node = GafferUSD.USDShader()
			node.loadShader( shaderName )
			values = Gaffer.Metadata.value( node["name"], "presetValues" )
			self.assertIn( shaderName, values )
			if expected is not None :
				self.assertEqual( list( values ), expected )
			self.assertFalse( Gaffer.Metadata.value( node["name"], "readOnly" ) )

		# Nodes with only one signature can't be switched.
		node = GafferUSD.USDShader()
		node.loadShader( "ND_dielectric_bsdf" )
		self.assertIsNone( Gaffer.Metadata.value( node["name"], "presetValues" ) )
		self.assertTrue( Gaffer.Metadata.value( node["name"], "readOnly" ) )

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

	def testTextureFileBrowser( self ) :

		# A Python subclass, so that finding the application from a plug gives
		# the same Python object, which the bookmarks hold a weak reference to.
		class TestApplicationRoot( Gaffer.ApplicationRoot ) :
			pass

		application = TestApplicationRoot( "testApp" )
		application["scripts"]["script"] = Gaffer.ScriptNode()
		script = application["scripts"]["script"]

		bookmarks = GafferUI.Bookmarks.acquire( application, Gaffer.FileSystemPath, "texture" )
		bookmarks.add( "Textures", self.temporaryDirectory().as_posix() )

		for shaderName, plugName in [
			( "ND_image_color3", "file" ),
			( "ND_tiledimage_float", "file" ),
			( "UsdUVTexture", "file" ),
		] :
			with self.subTest( shader = shaderName ) :

				script["shader"] = GafferUSD.USDShader()
				script["shader"].loadShader( shaderName )
				plug = script["shader"]["parameters"][plugName]

				self.assertEqual( Gaffer.Metadata.value( plug, "path:bookmarks" ), "texture" )
				self.assertTrue( Gaffer.Metadata.value( plug, "path:leaf" ) )
				self.assertIn( "exr", Gaffer.Metadata.value( plug, "fileSystemPath:extensions" ).split() )
				self.assertIn( "tex", Gaffer.Metadata.value( plug, "fileSystemPath:extensions" ).split() )

				widget = GafferUI.PlugValueWidget.create( plug )
				self.assertIsInstance( widget, GafferUI.FileSystemPathPlugValueWidget )
				dialogue = widget._pathChooserDialogue()
				self.assertIn( "Textures", dialogue.pathChooserWidget()._PathChooserWidget__bookmarks.names() )

		# Other parameters get no file browser settings.
		script["shader"] = GafferUSD.USDShader()
		script["shader"].loadShader( "ND_image_color3" )
		self.assertIsNone( Gaffer.Metadata.value( script["shader"]["parameters"]["default"], "path:bookmarks" ) )

if __name__ == "__main__":
	unittest.main()

