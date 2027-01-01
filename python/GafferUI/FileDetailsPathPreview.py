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


import datetime
import os
import re

import imath

import Gaffer
import GafferUI

from ._ASCIIFileName import _asciiFileName

## Shows the details of a file : its type, size and modification time, plus
# what can be read cheaply from its contents. That is the resolution and
# tiling of images, the materials in MaterialX documents and the default
# prim of USD layers.
class FileDetailsPathPreview( GafferUI.DeferredPathPreview ) :

	def __init__( self, path ) :

		self.__column = GafferUI.ListContainer( spacing = 4, borderWidth = 4 )

		GafferUI.DeferredPathPreview.__init__( self, self.__column, path )

		self._updateFromPath()

	def isValid( self ) :

		path = self.getPath()
		return isinstance( path, Gaffer.FileSystemPath ) and path.isValid() and path.isLeaf()

	def _load( self ) :

		path = self.getPath()
		fileName = path.nativeString()
		extension = os.path.splitext( fileName )[1].lower()

		result = [ ( "Name", path[-1] if len( path ) else str( path ) ) ]
		result.append( ( "Type", _typeNames.get( extension, extension[1:].upper() + " file" if extension else "File" ) ) )

		frameRange = path.property( "fileSystem:frameRange" )
		if frameRange :
			result.append( ( "Frames", frameRange ) )

		udimTiles = path.property( "fileSystem:udimTiles" ) if "<UDIM>" in fileName else None
		if udimTiles :
			result.append( ( "UDIM tiles", "{} ({} tiles)".format( udimTiles, _countTiles( udimTiles ) ) ) )
			# Read the rest of the details from the first tile.
			fileName = _firstTile( fileName ) or fileName

		size = path.property( "fileSystem:size" )
		if size is not None :
			result.append( ( "Size", _formatSize( size ) ) )

		modified = path.property( "fileSystem:modificationTime" )
		if modified is not None :
			# FileSystemPath gives the time in UTC.
			if modified.tzinfo is None :
				modified = modified.replace( tzinfo = datetime.timezone.utc )
			result.append( ( "Modified", modified.astimezone().strftime( "%d %b %Y, %H:%M" ) ) )

		owner = path.property( "fileSystem:owner" )
		if owner :
			result.append( ( "Owner", owner ) )

		if not frameRange :
			try :
				reader = _readers.get( extension )
				if reader is not None :
					result.extend( reader( fileName ) )
			except Exception as e :
				result.append( ( "Error", str( e ) ) )

		return result

	def _deferredUpdate( self, details ) :

		del self.__column[:]
		if not details :
			return

		with self.__column :
			for name, value in details :
				with GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 4 ) :
					label = GafferUI.Label( name, horizontalAlignment = GafferUI.Label.HorizontalAlignment.Right )
					label._qtWidget().setFixedWidth( 80 )
					GafferUI.TextWidget( str( value ), editable = False )
			GafferUI.Spacer( size = imath.V2i( 0 ), parenting = { "expand" : True } )

GafferUI.PathPreviewWidget.registerType( "Details", FileDetailsPathPreview )

_typeNames = {
	".gfr" : "Gaffer script",
	".grf" : "Gaffer reference",
	".exr" : "OpenEXR image",
	".tx" : "Tiled texture",
	".tex" : "Tiled texture",
	".png" : "PNG image",
	".jpg" : "JPEG image",
	".jpeg" : "JPEG image",
	".tif" : "TIFF image",
	".tiff" : "TIFF image",
	".hdr" : "HDR image",
	".usd" : "USD layer",
	".usda" : "USD layer (text)",
	".usdc" : "USD layer (binary)",
	".usdz" : "USD package",
	".abc" : "Alembic archive",
	".mtlx" : "MaterialX document",
	".osl" : "OSL source",
	".oso" : "OSL shader",
	".vdb" : "OpenVDB volume",
	".txt" : "Text",
	".md" : "Markdown",
}

def _formatSize( size ) :

	for unit in ( "B", "KB", "MB", "GB" ) :
		if size < 1024 :
			return "{} {}".format( size, unit ) if unit == "B" else "{:.1f} {}".format( size, unit )
		size /= 1024.0

	return "{:.1f} TB".format( size )

def _countTiles( tileList ) :

	count = 0
	for part in tileList.split( "," ) :
		first, _, last = part.strip().partition( "-" )
		count += int( last ) - int( first ) + 1 if last else 1
	return count

def _firstTile( fileName ) :

	directory, _, name = fileName.replace( "\\", "/" ).rpartition( "/" )
	prefix, _, suffix = name.partition( "<UDIM>" )
	pattern = re.compile( re.escape( prefix ) + r"(\d{4})" + re.escape( suffix ) + "$" )
	try :
		tiles = sorted( n for n in os.listdir( directory or "." ) if pattern.match( n ) )
	except OSError :
		return None

	return os.path.join( directory, tiles[0] ) if tiles else None

def __imageDetails( fileName ) :

	import OpenImageIO

	imageInput = OpenImageIO.ImageInput.open( fileName )
	if imageInput is None :
		error = OpenImageIO.geterror()
		if fileName.lower().endswith( ".tex" ) :
			# RenderMan's own format, which OpenImageIO can't read.
			return __renderManTextureDetails( fileName )
		return [ ( "Error", error ) ]

	try :
		spec = imageInput.spec()
		mipLevels = 1
		while imageInput.seek_subimage( 0, mipLevels ) :
			mipLevels += 1
	finally :
		imageInput.close()

	result = [
		( "Resolution", "{} × {}".format( spec.width, spec.height ) ),
		( "Channels", "{} ({})".format( spec.nchannels, ", ".join( spec.channelnames ) ) ),
		( "Data type", str( spec.format ) ),
	]

	if spec.tile_width :
		tiling = "Tiled {} × {}".format( spec.tile_width, spec.tile_height )
	else :
		tiling = "Scanline"
	tiling += ", {} MIP levels".format( mipLevels ) if mipLevels > 1 else ", no MIP levels"
	result.append( ( "Layout", tiling ) )

	colorSpace = spec.getattribute( "oiio:ColorSpace" )
	if colorSpace :
		result.append( ( "Colour space", colorSpace ) )

	return result

## The details of a RenderMan `.tex` file, as RenderMan's `txinfo` gives them.
def __renderManTextureDetails( fileName ) :

	import subprocess

	rmanTree = os.environ.get( "RMANTREE" )
	txinfo = os.path.join( rmanTree, "bin", "txinfo.exe" if os.name == "nt" else "txinfo" ) if rmanTree else None
	if not txinfo or not os.path.isfile( txinfo ) :
		return [ ( "Format", "RenderMan texture" ), ( "Details", "Set RMANTREE to read them with RenderMan's txinfo" ) ]

	with _asciiFileName( fileName ) as readableName :
		process = subprocess.run(
			[ txinfo, readableName ],
			stdout = subprocess.PIPE, stderr = subprocess.STDOUT, text = True, errors = "replace", timeout = 30,
			creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
		)
	text = process.stdout

	def field( name ) :
		m = re.search( r"^{}:\s*(.+?)\s*$".format( re.escape( name ) ), text, re.MULTILINE )
		return m.group( 1 ) if m else None

	result = [ ( "Format", "RenderMan texture ({})".format( field( "Format" ) or "unknown" ) ) ]

	resolutions = re.search( r"^Resolutions:\s*\[(\d+) x (\d+)\] to \[(\d+) x (\d+)\]", text, re.MULTILINE )
	if resolutions :
		minWidth, minHeight, width, height = ( int( v ) for v in resolutions.groups() )
		result.append( ( "Resolution", "{} × {}".format( width, height ) ) )
	channels = field( "Channels" )
	if channels :
		result.append( ( "Channels", channels ) )
	textureType = field( "Type" )
	if textureType :
		result.append( ( "Texture", textureType ) )
	if resolutions :
		levels = max( width, height ).bit_length() - max( minWidth, minHeight ).bit_length() + 1
		result.append( ( "Layout", "Tiled, {} MIP levels".format( levels ) if levels > 1 else "Tiled, no MIP levels" ) )
	wrap = [ field( "s mode" ), field( "t mode" ) ]
	if all( wrap ) :
		result.append( ( "Wrap", ", ".join( w.lower() for w in wrap ) ) )

	if len( result ) == 1 :
		result.append( ( "Error", text.strip() or "txinfo could not read the file" ) )

	return result

def __readText( fileName, maxBytes ) :

	with open( fileName, "r", encoding = "utf-8", errors = "replace" ) as f :
		return f.read( maxBytes )

def __materialXDetails( fileName ) :

	text = __readText( fileName, 4 * 1024 * 1024 )

	result = []
	version = re.search( r'<materialx[^>]*\sversion="([^"]+)"', text )
	if version :
		result.append( ( "MaterialX", version.group( 1 ) ) )

	materials = re.findall( r'<surfacematerial[^>]*\sname="([^"]+)"', text )
	if materials :
		result.append( ( "Materials", ", ".join( materials ) ) )

	return result

def __usdDetails( fileName ) :

	# Only text layers can be read without loading USD. Their header comes first.
	with open( fileName, "rb" ) as f :
		head = f.read( 8192 )

	if not head.startswith( b"#usda" ) :
		return []

	text = head.decode( "utf-8", errors = "replace" )
	result = []

	defaultPrim = re.search( r'defaultPrim\s*=\s*"([^"]+)"', text )
	if defaultPrim :
		result.append( ( "Default prim", defaultPrim.group( 1 ) ) )

	upAxis = re.search( r'upAxis\s*=\s*"([^"]+)"', text )
	if upAxis :
		result.append( ( "Up axis", upAxis.group( 1 ) ) )

	return result

_readers = {
	".mtlx" : __materialXDetails,
	".usd" : __usdDetails,
	".usda" : __usdDetails,
}
for _extension in ( ".exr", ".tx", ".tex", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".hdr" ) :
	_readers[_extension] = __imageDetails
