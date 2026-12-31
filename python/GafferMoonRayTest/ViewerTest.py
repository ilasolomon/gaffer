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
import struct
import time
import unittest

import imath

import IECore
import IECoreScene
import IECoreImage

import Gaffer
import GafferTest
import GafferScene
import GafferUSD
import GafferMoonRay
import IECoreMoonRayTest

# MoonRay in Gaffer's Viewer : its settings (`startup/gui/moonrayViewerSettings.gfr`) and
# picking objects in the rendered image.
class ViewerTest( GafferTest.TestCase ) :

	def __viewerSettings( self ) :

		# As `startup/gui/viewer.py` loads them.

		script = Gaffer.ScriptNode()
		script["fileName"].setValue( pathlib.Path( os.environ["GAFFER_ROOT"] ) / "startup" / "gui" / "moonrayViewerSettings.gfr" )
		script.load()

		script["Processor"] = GafferScene.SceneProcessor()
		script.execute( script.serialise( parent = script["ViewerSettings"] ), parent = script["Processor"] )
		script["Processor"]["BoxIn"]["__in"].setInput( script["Processor"]["in"] )
		script["Processor"]["out"].setInput( script["Processor"]["BoxOut"]["__out"] )
		for plug in Gaffer.ValuePlug.InputRange( script["Processor"] ) :
			plug.setToDefault()

		return script

	def testSettings( self ) :

		script = self.__viewerSettings()
		settings = script["Processor"]

		script["options"] = GafferMoonRay.MoonRayOptions()
		options = script["options"]["options"]
		for name, value in [ ( "moonray:pixel_samples", 3 ), ( "moonray:max_depth", 7 ), ( "moonray:process:execMode", "scalar" ) ] :
			options[name]["enabled"].setValue( True )
			options[name]["value"].setValue( value )
		settings["in"].setInput( script["options"]["out"] )

		def moonRayOptions() :
			# Without the background, which the Viewer always sets (checked below).
			return {
				k[len("option:moonray:"):] : v.value for k, v in settings["out"].globals().items()
				if k.startswith( "option:moonray:" ) and k != "option:moonray:background"
			}

		# "From Scene" by default : the scene's own options pass through.
		self.assertEqual( settings["pixelSamples"].getValue(), -1 )
		self.assertEqual( settings["maxDepth"].getValue(), -1 )
		self.assertEqual( settings["execMode"].getValue(), "fromScene" )
		self.assertEqual( moonRayOptions(), { "pixel_samples" : 3, "max_depth" : 7, "process:execMode" : "scalar" } )

		settings["pixelSamples"].setValue( 2 )
		settings["maxDepth"].setValue( 0 )
		settings["execMode"].setValue( "xpu" )
		self.assertEqual( moonRayOptions(), { "pixel_samples" : 2, "max_depth" : 0, "process:execMode" : "xpu" } )

		# Auto is MoonRay's own choice, the empty mode.
		settings["execMode"].setValue( "" )
		self.assertEqual( moonRayOptions()["process:execMode"], "" )

		# Denoising : "From Scene" passes the scene's options through, Off and the
		# denoisers set them.
		settings["execMode"].setValue( "fromScene" )
		self.assertEqual( settings["denoise"].getValue(), "fromScene" )
		self.assertNotIn( "denoise:enabled", moonRayOptions() )
		options["moonray:denoise:enabled"]["enabled"].setValue( True )
		options["moonray:denoise:enabled"]["value"].setValue( True )
		self.assertEqual( moonRayOptions()["denoise:enabled"], True )
		settings["denoise"].setValue( "off" )
		self.assertEqual( moonRayOptions()["denoise:enabled"], False )
		self.assertNotIn( "denoise:engine", moonRayOptions() )
		for engine in ( "oidn", "optix" ) :
			settings["denoise"].setValue( engine )
			self.assertEqual( moonRayOptions()["denoise:enabled"], True )
			self.assertEqual( moonRayOptions()["denoise:engine"], engine )

		# Background : hidden by default, and shown as an opaque image, whatever
		# the scene says.
		def background() :
			return settings["out"].globals()["option:moonray:background"].value

		self.assertEqual( settings["background"].getValue(), "hidden" )
		self.assertEqual( background(), "hidden" )
		options["moonray:background"]["enabled"].setValue( True )
		options["moonray:background"]["value"].setValue( "visible" )
		self.assertEqual( background(), "hidden" )
		settings["background"].setValue( "opaque" )
		self.assertEqual( background(), "opaque" )
		self.assertEqual( Gaffer.Metadata.value( settings["background"], "preset:Shown" ), "opaque" )
		self.assertEqual( Gaffer.Metadata.value( settings["background"], "preset:Hidden" ), "hidden" )

		for name in ( "pixelSamples", "maxDepth", "execMode", "denoise", "background" ) :
			self.assertEqual( Gaffer.Metadata.value( settings[name], "layout:section" ), "Settings" )
			self.assertEqual( Gaffer.Metadata.value( settings[name], "plugValueWidget:type" ), "GafferUI.PresetsPlugValueWidget" )

	@unittest.skipIf( not IECoreMoonRayTest.canRenderInteractively(), "MoonRay can't render interactively here" )
	def testPicking( self ) :

		# The Viewer's picking without the GUI : a RenderController with the outputs
		# GafferSceneUI's OutputBuffer declares, and the ID at a pixel read as the bits
		# of a `uint32_t` and looked up in the controller's manifest, as
		# `SceneGadget::objectAt()` does.

		s = Gaffer.ScriptNode()
		s["sphere"] = GafferScene.Sphere()
		s["sphere"]["transform"]["translate"].setValue( imath.V3f( -1.2, 0, 0 ) )
		s["cube"] = GafferScene.Cube()
		s["cube"]["transform"]["translate"].setValue( imath.V3f( 1.2, 0, 0 ) )
		s["plane"] = GafferScene.Plane()
		s["plane"]["dimensions"].setValue( imath.V2f( 20 ) )
		s["plane"]["transform"]["translate"].setValue( imath.V3f( 0, 0, -3 ) )
		s["light"] = GafferUSD.USDLight()
		s["light"].loadShader( "DistantLight" )
		s["camera"] = GafferScene.Camera()
		s["camera"]["transform"]["translate"].setValue( imath.V3f( 0, 0, 6 ) )
		s["group"] = GafferScene.Group()
		for i, name in enumerate( [ "sphere", "cube", "plane", "light", "camera" ] ) :
			s["group"]["in"][i].setInput( s[name]["out"] )
		s["options"] = GafferScene.StandardOptions()
		s["options"]["in"].setInput( s["group"]["out"] )
		s["options"]["options"]["render:camera"]["enabled"].setValue( True )
		s["options"]["options"]["render:camera"]["value"].setValue( "/group/camera" )
		s["options"]["options"]["render:resolution"]["enabled"].setValue( True )
		s["options"]["options"]["render:resolution"]["value"].setValue( imath.V2i( 200, 100 ) )

		messageHandler = IECore.CapturingMessageHandler()
		renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
			"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Interactive, "", messageHandler
		)
		for name, data, filter in [ ( "beauty", "rgba", None ), ( "depth", "float Z", "box" ), ( "id", "float id", "closest" ) ] :
			output = IECoreScene.Output(
				name, "ieDisplay", data,
				{ "driverType" : "ImageDisplayDriver", "handle" : "moonRayPickingTest:" + name, "updateInteractively" : True }
			)
			if filter :
				output.parameters()["filter"] = IECore.StringData( filter )
			renderer.output( "__outputBuffer:" + name, output )

		controller = GafferScene.RenderController( s["options"]["out"], Gaffer.Context(), renderer )
		controller.setMinimumExpansionDepth( 3 )
		controller.setManifestRequired( True )
		controller.update()
		renderer.render()

		def pixel( name, channel, x, y ) :
			# Once it has stopped changing.
			last = None
			stableSince = time.time()
			start = time.time()
			while time.time() - start < 60 :
				time.sleep( 0.1 )
				image = IECoreImage.ImageDisplayDriver.storedImage( "moonRayPickingTest:" + name )
				if image is None :
					continue
				value = image[channel][y * 200 + x]
				if value != last :
					last = value
					stableSince = time.time()
				elif time.time() - stableSince > 1.5 :
					return value
			self.fail( "No stable {} image".format( name ) )

		manifest = controller.renderManifest()
		for path, x, y, depth in [
			( "/group/sphere", 59, 50, 5.03 ),
			( "/group/cube", 141, 50, 5.5 ),
			( "/group/plane", 100, 10, 9 ),
			( "/group/plane", 100, 50, 9 ),
		] :
			with self.subTest( path = path, x = x, y = y ) :
				id = struct.unpack( "I", struct.pack( "f", pixel( "id", "id", x, y ) ) )[0]
				self.assertNotEqual( id, 0 )
				self.assertEqual( manifest.pathForID( id ), path )
				self.assertAlmostEqual( pixel( "depth", "Z", x, y ), depth, delta = 0.01 )

		renderer.pause()
		del controller, renderer

		self.assertEqual( [ m.message for m in messageHandler.messages if m.level <= IECore.Msg.Level.Warning ], [] )

	@unittest.skipIf( not IECoreMoonRayTest.canRenderInteractively(), "MoonRay can't render interactively here" )
	@unittest.skipIf( not IECoreMoonRayTest.canDenoise(), "MoonRay is built without Open Image Denoise" )
	def testDenoise( self ) :

		# The Viewer's beauty is denoised (by the Arras client or `moonray_live`), guided by the
		# albedo and normal RenderOutputs the renderer adds.

		s = Gaffer.ScriptNode()
		s["sphere"] = GafferScene.Sphere()
		s["plane"] = GafferScene.Plane()
		s["plane"]["dimensions"].setValue( imath.V2f( 20 ) )
		s["plane"]["transform"]["translate"].setValue( imath.V3f( 0, 0, -3 ) )
		s["light"] = GafferUSD.USDLight()
		s["light"].loadShader( "SphereLight" )
		s["light"]["parameters"]["radius"].setValue( 1.5 )
		s["light"]["parameters"]["intensity"].setValue( 5 )
		s["light"]["transform"]["translate"].setValue( imath.V3f( 2, 3, 3 ) )
		s["camera"] = GafferScene.Camera()
		s["camera"]["transform"]["translate"].setValue( imath.V3f( 0, 0, 6 ) )
		s["group"] = GafferScene.Group()
		for i, name in enumerate( [ "sphere", "plane", "light", "camera" ] ) :
			s["group"]["in"][i].setInput( s[name]["out"] )
		s["options"] = GafferScene.StandardOptions()
		s["options"]["in"].setInput( s["group"]["out"] )
		s["options"]["options"]["render:camera"]["enabled"].setValue( True )
		s["options"]["options"]["render:camera"]["value"].setValue( "/group/camera" )
		s["options"]["options"]["render:resolution"]["enabled"].setValue( True )
		s["options"]["options"]["render:resolution"]["value"].setValue( imath.V2i( 160, 80 ) )
		s["moonRayOptions"] = GafferMoonRay.MoonRayOptions()
		s["moonRayOptions"]["in"].setInput( s["options"]["out"] )
		options = s["moonRayOptions"]["options"]
		options["moonray:pixel_samples"]["enabled"].setValue( True )
		options["moonray:pixel_samples"]["value"].setValue( 2 )
		options["moonray:denoise:enabled"]["enabled"].setValue( True )

		def render( denoise ) :

			options["moonray:denoise:enabled"]["value"].setValue( denoise )
			handle = "moonRayDenoiseTest:{}".format( denoise )
			messageHandler = IECore.CapturingMessageHandler()
			renderer = GafferScene.Private.IECoreScenePreview.Renderer.create(
				"MoonRay", GafferScene.Private.IECoreScenePreview.Renderer.RenderType.Interactive, "", messageHandler
			)
			renderer.output(
				"__outputBuffer:beauty",
				IECoreScene.Output( "beauty", "ieDisplay", "rgba", { "driverType" : "ImageDisplayDriver", "handle" : handle, "updateInteractively" : True } )
			)
			controller = GafferScene.RenderController( s["moonRayOptions"]["out"], Gaffer.Context(), renderer )
			controller.setMinimumExpansionDepth( 3 )
			controller.update()
			renderer.render()

			# The last image, once it has stopped changing.
			image, last, stableSince, start = None, None, time.time(), time.time()
			while time.time() - start < 60 :
				time.sleep( 0.1 )
				image = IECoreImage.ImageDisplayDriver.storedImage( handle )
				if image is None :
					continue
				values = list( image["R"] )
				if values != last :
					last, stableSince = values, time.time()
				elif time.time() - stableSince > 2 :
					break

			renderer.pause()
			del controller, renderer
			self.assertEqual( [ m.message for m in messageHandler.messages if m.level <= IECore.Msg.Level.Warning ], [] )
			self.assertIsNotNone( image )
			return image

		def noise( image ) :
			# Mean difference between neighbours on the plane above the sphere.
			r = image["R"]
			pairs = [ ( r[y*160+x], r[y*160+x+1] ) for y in range( 2, 14 ) for x in range( 10, 150 ) ]
			return sum( abs( a - b ) for a, b in pairs ) / len( pairs ), sum( a for a, b in pairs ) / len( pairs )

		noisy, noisyMean = noise( render( False ) )
		denoised, denoisedMean = noise( render( True ) )
		self.assertLess( denoised, noisy * 0.3 )
		self.assertAlmostEqual( denoisedMean, noisyMean, delta = noisyMean * 0.03 )

if __name__ == "__main__":
	unittest.main()
