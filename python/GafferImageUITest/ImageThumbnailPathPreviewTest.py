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
import subprocess
import tempfile
import time
import unittest
import unittest.mock

import OpenImageIO

import Gaffer
import GafferUI
import GafferUITest
import GafferImageUI

from GafferImageUI import ImageThumbnailPathPreview as _Preview
from GafferUI import _ASCIIFileName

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

	def __writeRenderManTexture( self, fileName, width, height, values ) :

		source = fileName.with_suffix( ".tif" )
		self.__writeImage( source, width, height, values )
		subprocess.check_call(
			[ os.path.join( os.environ["RMANTREE"], "bin", "txmake" ), "-format", "pixar", source.as_posix(), fileName.as_posix() ],
			stdout = subprocess.DEVNULL
		)
		source.unlink()
		with open( fileName, "rb" ) as f :
			self.assertIn( f.read( 2 ), ( b"\xce\xfa", b"\xfa\xce" ) )

	def __useTemporaryPreviewCache( self ) :

		# So that tests never touch the user's own preview cache.
		directory = self.temporaryDirectory() / "temp"
		directory.mkdir()
		self.addCleanup( setattr, tempfile, "tempdir", tempfile.tempdir )
		tempfile.tempdir = directory.as_posix()
		self.assertTrue( GafferImageUI.ImageReaderPathPreview.previewCacheDirectory().startswith( directory.as_posix() ) )

	def testTrimPreviewCache( self ) :

		self.__useTemporaryPreviewCache()
		previews = GafferImageUI.ImageReaderPathPreview
		directory = previews.previewCacheDirectory()
		os.makedirs( directory )

		def write( name, size, age ) :
			path = os.path.join( directory, name )
			with open( path, "wb" ) as f :
				f.write( b"x" * size )
			t = time.time() - age
			os.utime( path, ( t, t ) )
			return path

		oldest = write( "a" * 40 + ".tif", 100, 300 )
		middle = write( "b" * 40 + ".tif", 100, 200 )
		newest = write( "c" * 40 + ".tif", 100, 100 )
		# Being written : left alone.
		partial = write( "d" * 40 + ".123.456.tif", 10, 400 )
		# Not ours : left alone and not counted.
		other = write( "notes.tif", 1000, 500 )

		self.assertEqual( sorted( f[0] for f in previews.previewCacheFiles() ), sorted( [ oldest, middle, newest, partial ] ) )

		# The least recently used go first.
		self.assertEqual( previews.trimPreviewCache( 150 ), 2 )
		self.assertEqual( sorted( os.listdir( directory ) ), sorted( os.path.basename( p ) for p in ( newest, partial, other ) ) )

		self.assertEqual( previews.trimPreviewCache( 0, keep = newest ), 0 )
		self.assertTrue( os.path.exists( newest ) )
		self.assertEqual( previews.trimPreviewCache( 0 ), 1 )
		self.assertEqual( sorted( os.listdir( directory ) ), sorted( os.path.basename( p ) for p in ( partial, other ) ) )

		# An old partial file was left by a process that stopped.
		t = time.time() - 7200
		os.utime( partial, ( t, t ) )
		self.assertEqual( previews.trimPreviewCache( 0 ), 1 )
		self.assertEqual( os.listdir( directory ), [ os.path.basename( other ) ] )

	@unittest.skipIf( not os.environ.get( "RMANTREE" ), "RMANTREE not set" )
	def testRenderManTexture( self ) :

		# RenderMan's own `.tex` format is previewed through a TIFF made by `txmake`.

		self.__useTemporaryPreviewCache()

		fileName = self.temporaryDirectory() / "orange.tex"
		self.__writeRenderManTexture( fileName, 128, 64, ( 1.0, 0.5, 0.0 ) )

		self.assertTrue( _Preview._isImage( Gaffer.FileSystemPath( fileName ) ) )

		image, info = _Preview._computeThumbnail( fileName.as_posix(), 64, withInfo = True )
		self.assertEqual( ( image.width(), image.height() ), ( 64, 32 ) )
		colour = image.pixelColor( 32, 16 )
		self.assertEqual( colour.red(), 255 )
		self.assertAlmostEqual( colour.green(), 128, delta = 2 )
		self.assertEqual( colour.blue(), 0 )
		self.assertTrue( info.startswith( "128 x 64" ), info )

		# The conversion is kept, and made again when the file changes.

		converted = _Preview._readableFileName( fileName.as_posix() )
		self.assertEqual( _Preview._readableFileName( fileName.as_posix() ), converted )

		# The cache is kept within its limit, but the copy just made stays.
		limit = GafferImageUI.ImageReaderPathPreview.previewCacheLimit
		self.addCleanup( setattr, GafferImageUI.ImageReaderPathPreview, "previewCacheLimit", limit )
		GafferImageUI.ImageReaderPathPreview.previewCacheLimit = 0
		other = self.temporaryDirectory() / "other.tex"
		self.__writeRenderManTexture( other, 16, 16, ( 0.0, 1.0, 0.0 ) )
		otherConverted = _Preview._readableFileName( other.as_posix() )
		self.assertTrue( os.path.exists( otherConverted ) )
		self.assertFalse( os.path.exists( converted ) )
		GafferImageUI.ImageReaderPathPreview.previewCacheLimit = limit
		converted = _Preview._readableFileName( fileName.as_posix() )
		self.__writeRenderManTexture( fileName, 32, 32, ( 0.0, 0.0, 1.0 ) )
		os.utime( fileName, ns = ( os.stat( converted ).st_mtime_ns + 10 ** 9, ) * 2 )
		self.assertNotEqual( _Preview._readableFileName( fileName.as_posix() ), converted )
		image, info = _Preview._computeThumbnail( fileName.as_posix(), 64, withInfo = False )
		self.assertEqual( image.pixelColor( 16, 16 ).blue(), 255 )

		# Without `txmake`, previews say what's needed.

		rmanTree = os.environ.pop( "RMANTREE" )
		try :
			with self.assertRaisesRegex( _Preview._NeedsTxmake, "RMANTREE" ) :
				_Preview._readableFileName( fileName.as_posix() )
		finally :
			os.environ["RMANTREE"] = rmanTree

		# A `.tex` file that is really a TIFF, as `txmake` makes by default, is
		# read as it is.

		tiff = self.temporaryDirectory() / "plain.tex"
		subprocess.check_call(
			[ os.path.join( os.environ["RMANTREE"], "bin", "txmake" ), converted, tiff.as_posix() ],
			stdout = subprocess.DEVNULL
		)
		self.assertEqual( _Preview._readableFileName( tiff.as_posix() ), tiff.as_posix() )
		image, info = _Preview._computeThumbnail( tiff.as_posix(), 64, withInfo = True )
		self.assertEqual( image.pixelColor( 32, 16 ).red(), 255 )
		self.assertTrue( info.startswith( "128 x 64" ), info )
		details = self.__fileDetails( tiff )
		self.assertEqual( details["Resolution"], "128 × 64" )

	def __fileDetails( self, fileName ) :

		preview = GafferUI.FileDetailsPathPreview( Gaffer.FileSystemPath( fileName ) )
		# Wait for the preview's own background load, so that it doesn't
		# outlive the test on its loading thread.
		column = preview._FileDetailsPathPreview__column
		self.__waitFor( lambda : len( column ) > 0 )
		return dict( preview._load() )

	@unittest.skipIf( not os.environ.get( "RMANTREE" ), "RMANTREE not set" )
	def testRenderManTextureDetails( self ) :

		self.__useTemporaryPreviewCache()

		fileName = self.temporaryDirectory() / "orange.tex"
		self.__writeRenderManTexture( fileName, 128, 64, ( 1.0, 0.5, 0.0 ) )

		details = self.__fileDetails( fileName )
		self.assertEqual( details["Format"], "RenderMan texture (pixar)" )
		self.assertEqual( details["Resolution"], "128 × 64" )
		self.assertEqual( details["Channels"], "3" )
		self.assertIn( "MIP levels", details["Layout"] )
		self.assertNotIn( "Error", details )

	@unittest.skipIf( not os.environ.get( "RMANTREE" ), "RMANTREE not set" )
	def testRenderManTextureNonASCIIName( self ) :

		self.__useTemporaryPreviewCache()

		# RenderMan's tools can't open such files themselves on Windows. They are
		# given a short name, or a copy on drives that don't have those.

		shortFileName = _ASCIIFileName._shortFileName
		for name, short in (
			( "日本語", shortFileName ),
			( "ünï", lambda f : f if f.isascii() else None ),
		) :
			with self.subTest( name = name ) :

				plain = self.temporaryDirectory() / "orange.tex"
				self.__writeRenderManTexture( plain, 128, 64, ( 1.0, 0.5, 0.0 ) )
				fileName = self.temporaryDirectory() / ( name + ".tex" )
				plain.rename( fileName )

				with unittest.mock.patch.object( _ASCIIFileName, "_shortFileName", short ) :
					image, info = _Preview._computeThumbnail( fileName.as_posix(), 64, withInfo = True )
					details = self.__fileDetails( fileName )

				self.assertEqual( ( image.width(), image.height() ), ( 64, 32 ) )
				self.assertEqual( image.pixelColor( 32, 16 ).red(), 255 )
				self.assertEqual( details["Resolution"], "128 × 64" )
				self.assertNotIn( "Error", details )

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
