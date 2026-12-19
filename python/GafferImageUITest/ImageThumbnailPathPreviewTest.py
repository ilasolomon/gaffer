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

import time
import unittest

import OpenImageIO

import Gaffer
import GafferUI
import GafferUITest
import GafferImageUI

from GafferImageUI import ImageThumbnailPathPreview as _Preview

class ImageThumbnailPathPreviewTest( GafferUITest.TestCase ) :

	def __writeImage( self, fileName, width, height, values, format = OpenImageIO.UINT8 ) :

		spec = OpenImageIO.ImageSpec( width, height, len( values ), format )
		buffer = OpenImageIO.ImageBuf( spec )
		OpenImageIO.ImageBufAlgo.fill( buffer, values )
		self.assertTrue( buffer.write( str( fileName ), format ), buffer.geterror() )

	def __waitFor( self, condition, timeout = 10 ) :

		start = time.time()
		while not condition() :
			self.assertLess( time.time() - start, timeout )
			self.waitForIdle( 100 )

	def testComputeThumbnail( self ) :

		fileName = self.temporaryDirectory() / "wide.png"
		self.__writeImage( fileName, 1024, 512, ( 1.0, 0.5, 0.0 ) )

		image, info = _Preview._computeThumbnail( fileName.as_posix(), 256, withInfo = True )
		self.assertEqual( ( image.width(), image.height() ), ( 256, 128 ) )
		colour = image.pixelColor( 128, 64 )
		self.assertEqual( colour.red(), 255 )
		self.assertAlmostEqual( colour.green(), 128, delta = 1 )
		self.assertEqual( colour.blue(), 0 )
		self.assertEqual( info, "1024 x 512  \u00b7  RGB  \u00b7  uint8" )

		# Small images aren't enlarged.

		image, info = _Preview._computeThumbnail( fileName.as_posix(), 2048, withInfo = False )
		self.assertEqual( ( image.width(), image.height() ), ( 1024, 512 ) )
		self.assertEqual( info, "" )

	def testFloatingPointThumbnail( self ) :

		# Floating point images are linear, and get a gamma for display.

		fileName = self.temporaryDirectory() / "linear.exr"
		self.__writeImage( fileName, 64, 64, ( 0.18, 0.18, 0.18, 1.0 ), OpenImageIO.HALF )

		image, info = _Preview._computeThumbnail( fileName.as_posix(), 32, withInfo = True )
		self.assertEqual( ( image.width(), image.height() ), ( 32, 32 ) )
		self.assertAlmostEqual( image.pixelColor( 16, 16 ).red(), round( 255 * 0.18 ** ( 1 / 2.2 ) ), delta = 2 )
		self.assertEqual( info, "64 x 64  \u00b7  RGBA  \u00b7  half" )

	def testThumbnailPreview( self ) :

		directory = self.temporaryDirectory()
		self.__writeImage( directory / "a.png", 64, 32, ( 0.0, 1.0, 0.0 ) )
		( directory / "notes.txt" ).write_text( "not an image" )

		path = Gaffer.FileSystemPath( directory / "a.png" )
		with GafferUI.Window() as window :
			preview = _Preview.ImageThumbnailPathPreview( path )
		window.setVisible( True )

		self.assertTrue( preview.isValid() )
		thumbnail = preview._ImageThumbnailPathPreview__thumbnail
		self.__waitFor( lambda : thumbnail.getPixmap() is not None )
		self.assertEqual( thumbnail.getPixmap().size().width(), 64 )

		path.setFromString( ( directory / "notes.txt" ).as_posix() )
		self.assertFalse( preview.isValid() )
		self.assertIsNone( thumbnail.getPixmap() )

		path.setFromString( directory.as_posix() )
		self.assertFalse( preview.isValid() )

	def testUDIMPreview( self ) :

		directory = self.temporaryDirectory()
		for tile in ( 1001, 1002, 1012 ) :
			self.__writeImage( directory / "albedo.{}.png".format( tile ), 32, 32, ( 0.5, 0.5, 0.5 ) )

		path = Gaffer.FileSystemPath( ( directory / "albedo.<UDIM>.png" ).as_posix() )
		with GafferUI.Window() as window :
			preview = _Preview.UDIMTilesPathPreview( path )
		window.setVisible( True )

		self.assertTrue( preview.isValid() )
		chart = preview._UDIMTilesPathPreview__chart
		self.assertEqual( chart.getTiles(), [ 1001, 1002, 1012 ] )
		self.assertEqual( preview._UDIMTilesPathPreview__info.getText(), "3 tiles  \u00b7  1001 - 1012" )
		self.__waitFor( lambda : all( chart.getTilePixmap( t ) is not None for t in ( 1001, 1002, 1012 ) ) )
		# The tiles arrive before the background call finishes, and the call
		# keeps the preview alive until it does. Wait for it, so the preview
		# can be destroyed at the end of the test.
		self.__waitFor( lambda : not preview._UDIMTilesPathPreview__computeTiles.running( preview ) )

		# Only `<UDIM>` names are shown.

		path.setFromString( ( directory / "albedo.1001.png" ).as_posix() )
		self.assertFalse( preview.isValid() )
		self.assertEqual( chart.getTiles(), [] )

		path.setFromString( ( directory / "missing.<UDIM>.png" ).as_posix() )
		self.assertFalse( preview.isValid() )

	def testDialoguePreviews( self ) :

		dialogue = GafferUI.PathChooserDialogue( Gaffer.FileSystemPath( self.temporaryDirectory() ) )
		preview = dialogue.pathChooserWidget()._PathChooserWidget__previewWidget
		labels = [ label for label, tab in preview._CompoundPathPreview__labelsAndTabs ]
		self.assertEqual( labels, [ "Details", "Thumbnail", "UDIMs" ] )

if __name__ == "__main__":
	unittest.main()
