##########################################################################
#
#  Copyright (c) 2017, Image Engine Design Inc. All rights reserved.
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

import getpass
import hashlib
import os
import re
import subprocess
import tempfile
import threading
import time

import IECore

import Gaffer
import GafferUI
from GafferUI._ASCIIFileName import _asciiFileName, _shortFileName

import GafferImage

class ImageReaderPathPreview( GafferUI.PathPreviewWidget ) :

	def __init__( self, path ) :

		column = GafferUI.SplitContainer( GafferUI.SplitContainer.Orientation.Vertical )

		GafferUI.PathPreviewWidget.__init__( self, column, path )

		self.__script = Gaffer.ScriptNode( "imagePreview" )
		self.__script["ImageReader"] = GafferImage.ImageReader()

		with column :
			self.__viewer = GafferUI.Viewer( self.__script )
			GafferUI.Timeline( self.__script )

		self._updateFromPath()

	def isValid( self ) :

		return _isImage( self.getPath() )

	def _updateFromPath( self ) :

		if not self.isValid() :
			self.__script.selection().clear()
			return

		fileName, frames = _fileNameAndFrames( self.getPath() )
		if fileName is None :
			return

		try :
			fileName = _readableFileName( fileName )
		except RuntimeError :
			# The ImageReader reports the failure in the Viewer.
			pass

		self.__script["ImageReader"]["fileName"].setValue( fileName )

		if frames :
			self.__script.context().setFrame( frames[0] )
			self.__script["frameRange"]["start"].setValue( frames[0] )
			self.__script["frameRange"]["end"].setValue( frames[-1] )
			GafferUI.Playback.acquire( self.__script.context() ).setFrameRange( frames[0], frames[-1] )

		self.__script.selection().add( self.__script["ImageReader"] )

		with self.__script.context() :
			viewport = self.__viewer.viewGadgetWidget().getViewportGadget()
			if viewport.getPrimaryChild() is not None :
				viewport.frame( viewport.getPrimaryChild().bound() )

## Returns True if `path` is an image that the ImageReader can load.
def _isImage( path ) :

	if not isinstance( path, ( Gaffer.FileSystemPath, Gaffer.SequencePath ) ) or not path.isLeaf() :
		return False

	if isinstance( path, Gaffer.SequencePath ) :

		try :
			sequence = IECore.FileSequence( str( path ) )
			ext = sequence.fileName.split( "." )[-1]
		except :
			return False

	else :
		ext = str(path).split( "." )[-1]

	# RenderMan's `.tex` files are previewed through `_readableFileName()`.
	return ext in GafferImage.ImageReader.supportedExtensions() or ext == "tex"

## Raised by `_readableFileName()` when RenderMan's `txmake` isn't available.
class _NeedsTxmake( RuntimeError ) :

	pass

## Returns True if `fileName` is a `.tex` file in RenderMan's own texture
# format, which OpenImageIO can't read. A `.tex` file that is really a TIFF
# or OpenEXR file (as `txmake -format` can make) is read as it is.
def _isRenderManTexture( fileName ) :

	if not fileName.lower().endswith( ".tex" ) :
		return False

	try :
		with open( fileName, "rb" ) as f :
			magic = f.read( 2 )
	except OSError :
		return False

	return magic in ( b"\xce\xfa", b"\xfa\xce" )

def _txmake() :

	rmanTree = os.environ.get( "RMANTREE" )
	if not rmanTree :
		return None

	txmake = os.path.join( rmanTree, "bin", "txmake.exe" if os.name == "nt" else "txmake" )
	return txmake if os.path.isfile( txmake ) else None

## The folder where the TIFF copies of RenderMan `.tex` files are kept.
def previewCacheDirectory() :

	return os.path.join( tempfile.gettempdir(), "gafferTexPreview-" + getpass.getuser() )

## The most space the copies take : the least recently used are deleted
# beyond it.
previewCacheLimit = 1024 ** 3

# Copies are named by a hash of their source, and written under a name of
# their own first (with a process and thread id).
__previewName = re.compile( r"^[0-9a-f]{40}(\.\d+\.\d+)?\.tif$" )

## The files in the preview cache, as `( path, stat )` pairs. Only files
# named as `_readableFileName()` names them are included.
def previewCacheFiles() :

	directory = previewCacheDirectory()
	try :
		names = os.listdir( directory )
	except OSError :
		return []

	result = []
	for name in names :
		if not __previewName.match( name ) :
			continue
		path = os.path.join( directory, name )
		try :
			stat = os.lstat( path )
		except OSError :
			continue
		if os.path.isfile( path ) and not os.path.islink( path ) :
			result.append( ( path, stat ) )

	return result

## Deletes the preview cache's files, least recently used first, until they
# take no more than `limit` bytes. Files being written, and `keep`, stay.
# Returns how many were deleted.
def trimPreviewCache( limit = 0, keep = None ) :

	files = sorted( previewCacheFiles(), key = lambda f : f[1].st_mtime )
	total = sum( f[1].st_size for f in files )
	deleted = 0
	for path, stat in files :
		if total <= limit :
			break
		if path == keep :
			continue
		if __previewName.match( os.path.basename( path ) ).group( 1 ) and time.time() - stat.st_mtime < 3600 :
			# Probably still being written.
			continue
		try :
			os.remove( path )
		except OSError :
			# Open in another preview (on Windows), or already gone.
			continue
		total -= stat.st_size
		deleted += 1

	return deleted

## Returns a file name OpenImageIO can read for `fileName`. That is
# `fileName` itself, except for a RenderMan `.tex` file, which is converted
# to a tiled TIFF by RenderMan's `txmake`. The TIFF is kept in a cache
# folder, and made again when the `.tex` file changes. The cache is kept
# within `previewCacheLimit` by deleting the least recently used copies.
def _readableFileName( fileName ) :

	if not _isRenderManTexture( fileName ) :
		return fileName

	txmake = _txmake()
	if txmake is None :
		raise _NeedsTxmake( "RenderMan .tex files need RenderMan's txmake to preview. Set RMANTREE." )

	stat = os.stat( fileName )
	key = hashlib.sha1(
		"{}:{}:{}".format( os.path.abspath( fileName ), stat.st_mtime_ns, stat.st_size ).encode( "utf-8" )
	).hexdigest()

	directory = previewCacheDirectory()
	result = os.path.join( directory, key + ".tif" )
	if os.path.exists( result ) :
		try :
			# Recently used, for `trimPreviewCache()`.
			os.utime( result )
		except OSError :
			pass
		return result

	os.makedirs( directory, exist_ok = True )
	# Written to a name of its own, so that previews converting the same file
	# at the same time don't read each other's partial files.
	partial = os.path.join( _shortFileName( directory ) or directory, "{}.{}.{}.tif".format( key, os.getpid(), threading.get_ident() ) )
	with _asciiFileName( fileName ) as readableName :
		process = subprocess.run(
			[ txmake, "-format", "tiff", readableName, partial ],
			stdout = subprocess.PIPE, stderr = subprocess.STDOUT, text = True, errors = "replace",
			creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
		)
	if process.returncode != 0 or not os.path.exists( partial ) :
		if os.path.exists( partial ) :
			os.remove( partial )
		raise RuntimeError( "txmake could not convert \"{}\" : {}".format( fileName, process.stdout.strip() ) )

	os.replace( partial, result )
	trimPreviewCache( previewCacheLimit, keep = result )
	return result

## Returns the file name to give an ImageReader for `path`, and the frames
# to show, or `None` if it is not a sequence. UDIM sets give their first tile,
# since the ImageReader reads single images.
def _fileNameAndFrames( path ) :

	if isinstance( path, Gaffer.SequencePath ) :
		try :
			sequence = IECore.FileSequence( str( path ) )
		except :
			return None, None
		return sequence.fileName, sequence.frameList.asList()

	fileName = str( path )
	frames = None
	if "<UDIM>" in fileName :
		fileName = _firstUDIMTile( fileName ) or fileName
	elif "#" in path[-1] :
		# A file sequence, as grouped by the PathChooserWidget.
		try :
			frames = IECore.FrameList.parse( path.property( "fileSystem:frameRange" ) or "" ).asList()
		except Exception :
			frames = None

	return fileName, frames

def _firstUDIMTile( fileName ) :

	tiles = _udimTiles( fileName )
	return tiles[0][1] if tiles else None

## Returns the tiles of a `<UDIM>` file name, as a sorted list of
# `( tile, fileName )` pairs.
def _udimTiles( fileName ) :

	directory, _, name = fileName.rpartition( "/" )
	prefix, _, suffix = name.partition( "<UDIM>" )
	pattern = re.compile( re.escape( prefix ) + r"(\d{4})" + re.escape( suffix ) + "$" )
	try :
		names = os.listdir( directory or "." )
	except OSError :
		return []

	result = []
	for n in names :
		m = pattern.match( n )
		if m and int( m.group( 1 ) ) >= 1001 :
			result.append( ( int( m.group( 1 ) ), directory + "/" + n ) )

	return sorted( result )

GafferUI.PathPreviewWidget.registerType( "Image", ImageReaderPathPreview )
