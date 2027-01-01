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

import collections
import concurrent.futures
import functools
import os
import re
import weakref

import tempfile

import IECore

import Gaffer
import GafferUI

import OpenImageIO

from Qt import QtCore
from Qt import QtGui
from Qt import QtWidgets

from .ImageReaderPathPreview import _isImage, _fileNameAndFrames, _udimTiles, _readableFileName, _NeedsTxmake

# Lightweight image previews for file browsers, drawn without OpenGL. Use the
# "Image" preview when a full Viewer is wanted. Thumbnails are read with
# OpenImageIO directly, which reads a whole scanline file such as a PNG
# much faster than the ImageReader node, and uses the smaller mipmap levels
# of a tiled texture.

##########################################################################
# Thumbnail
##########################################################################

class ImageThumbnailPathPreview( GafferUI.PathPreviewWidget ) :

	## Images larger than this are resized before display.
	thumbnailSize = 512

	def __init__( self, path ) :

		column = GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Vertical, spacing = 4, borderWidth = 4 )

		GafferUI.PathPreviewWidget.__init__( self, column, path )

		self.__fileName = None
		self.__backgroundScript = _backgroundScript()

		with column :
			self.__thumbnail = _ThumbnailWidget( parenting = { "expand" : True } )
			self.__info = GafferUI.Label( parenting = { "horizontalAlignment" : GafferUI.HorizontalAlignment.Center } )

		self._updateFromPath()

	def isValid( self ) :

		return _isImage( self.getPath() )

	def _updateFromPath( self ) :

		self.__fileName = None
		if self.isValid() :
			fileName, frames = _fileNameAndFrames( self.getPath() )
			if fileName is not None and frames :
				fileName = _fileNameForFrame( fileName, frames[0] )
			self.__fileName = fileName

		if self.__fileName is None :
			self.__thumbnail.setPixmap( None )
			self.__thumbnail.setMessage( "" )
			self.__info.setText( "" )
			return

		self.__updateLazily()

	@GafferUI.LazyMethod()
	def __updateLazily( self ) :

		if self.__fileName is None :
			return

		cached = _thumbnailCache.get( _cacheKey( self.__fileName, self.thumbnailSize ) )
		if cached is not None :
			self.__display( cached )
			return

		self.__computeThumbnail( self.__fileName )

	@GafferUI.BackgroundMethod()
	def __computeThumbnail( self, fileName ) :

		result = _computeThumbnail( fileName, self.thumbnailSize, withInfo = True )
		_thumbnailCache.set( _cacheKey( fileName, self.thumbnailSize ), result )
		return fileName, result

	@__computeThumbnail.plug
	def __computeThumbnailPlug( self ) :

		return self.__backgroundScript["plug"]

	@__computeThumbnail.preCall
	def __computeThumbnailPreCall( self ) :

		self.__thumbnail.setPixmap( None )
		self.__thumbnail.setMessage( "Loading..." )
		self.__info.setText( "" )

	@__computeThumbnail.postCall
	def __computeThumbnailPostCall( self, result ) :

		if isinstance( result, IECore.Cancelled ) :
			# Hidden, or superceded by a new path. LazyMethod takes care
			# of running again once we're visible.
			self.__updateLazily()
		elif isinstance( result, Exception ) :
			self.__thumbnail.setPixmap( None )
			self.__thumbnail.setMessage( str( result ) if isinstance( result, _NeedsTxmake ) else "Unable to read image" )
			self.__info.setText( "" )
		elif result[0] == self.__fileName :
			self.__display( result[1] )

	def __display( self, result ) :

		image, info = result
		self.__thumbnail.setPixmap( _qtPixmap( image ) )
		self.__thumbnail.setMessage( "" if image is not None else "No preview" )
		self.__info.setText( info )

GafferUI.PathPreviewWidget.registerType( "Thumbnail", ImageThumbnailPathPreview )

##########################################################################
# UDIM tiles
##########################################################################

## Shows the tiles of a `<UDIM>` texture set laid out in UV space, each
# with a thumbnail.
class UDIMTilesPathPreview( GafferUI.PathPreviewWidget ) :

	thumbnailSize = 160

	def __init__( self, path ) :

		column = GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Vertical, spacing = 4, borderWidth = 4 )

		GafferUI.PathPreviewWidget.__init__( self, column, path )

		self.__backgroundScript = _backgroundScript()
		self.__tiles = []
		self.__generation = 0

		with column :
			self.__chart = _UDIMChartWidget( parenting = { "expand" : True } )
			self.__info = GafferUI.Label( parenting = { "horizontalAlignment" : GafferUI.HorizontalAlignment.Center } )

		self._updateFromPath()

	def isValid( self ) :

		path = self.getPath()
		if not isinstance( path, Gaffer.FileSystemPath ) or not len( path ) or "<UDIM>" not in path[-1] :
			return False

		return _isImage( path ) and bool( _udimTiles( str( path ) ) )

	def _updateFromPath( self ) :

		self.__generation += 1
		self.__tiles = _udimTiles( str( self.getPath() ) ) if self.isValid() else []
		self.__chart.setTiles( [ t for t, f in self.__tiles ] )

		if self.__tiles :
			first, last = self.__tiles[0][0], self.__tiles[-1][0]
			self.__info.setText(
				"{} tile{}  \u00b7  {}".format(
					len( self.__tiles ), "" if len( self.__tiles ) == 1 else "s",
					first if first == last else "{} - {}".format( first, last )
				)
			)
			self.__updateLazily()
		else :
			self.__info.setText( "" )

	@GafferUI.LazyMethod()
	def __updateLazily( self ) :

		pending = []
		for tile, fileName in self.__tiles :
			cached = _thumbnailCache.get( _cacheKey( fileName, self.thumbnailSize ) )
			if cached is not None :
				self.__chart.setTilePixmap( tile, _qtPixmap( cached[0] ) )
			else :
				pending.append( ( tile, fileName ) )

		if pending :
			self.__computeTiles( self.__generation, pending )

	@GafferUI.BackgroundMethod()
	def __computeTiles( self, generation, tiles ) :

		size = self.thumbnailSize
		canceller = Gaffer.Context.current().canceller()
		selfRef = weakref.ref( self )

		def compute( fileName ) :
			IECore.Canceller.check( canceller )
			return _computeThumbnail( fileName, size, withInfo = False )

		with concurrent.futures.ThreadPoolExecutor( max_workers = min( 4, len( tiles ) ) ) as executor :
			futures = { executor.submit( compute, fileName ) : ( tile, fileName ) for tile, fileName in tiles }
			for future in concurrent.futures.as_completed( futures ) :
				tile, fileName = futures[future]
				try :
					result = future.result()
				except IECore.Cancelled :
					raise
				except Exception :
					continue
				_thumbnailCache.set( _cacheKey( fileName, size ), result )
				Gaffer.ParallelAlgo.callOnUIThread(
					functools.partial( UDIMTilesPathPreview.__tileReady, selfRef, generation, tile, result[0] )
				)

	@__computeTiles.plug
	def __computeTilesPlug( self ) :

		return self.__backgroundScript["plug"]

	@__computeTiles.postCall
	def __computeTilesPostCall( self, result ) :

		if isinstance( result, IECore.Cancelled ) :
			self.__updateLazily()

	@staticmethod
	def __tileReady( selfRef, generation, tile, image ) :

		self = selfRef()
		if self is None or not GafferUI._qtObjectIsValid( self._qtWidget() ) or generation != self.__generation :
			return

		self.__chart.setTilePixmap( tile, _qtPixmap( image ) )

GafferUI.PathPreviewWidget.registerType( "UDIMs", UDIMTilesPathPreview )

##########################################################################
# Thumbnail computation
##########################################################################

## BackgroundMethod needs a plug in a ScriptNode, which it uses to cancel the background
# call when the graph is edited. Our calls don't use the graph.
def _backgroundScript() :

	node = Gaffer.ScriptNode( "thumbnail" )
	node["plug"] = Gaffer.Plug()

	return node

## Reads `fileName` and returns `( image, info )`, where `image` is a
# QImage at most `size` pixels wide and high, or None, and `info` describes
# the file. May be called on any thread.
def _computeThumbnail( fileName, size, withInfo ) :

	fileName = _readableFileName( fileName )
	imageInput = OpenImageIO.ImageInput.open( fileName )
	if imageInput is None :
		raise RuntimeError( OpenImageIO.geterror() )

	spec = imageInput.spec()

	# Use the smallest mipmap level that is still at least `size`.
	mipLevel = 0
	while imageInput.seek_subimage( 0, mipLevel + 1 ) :
		mipSpec = imageInput.spec()
		if max( mipSpec.width, mipSpec.height ) < size :
			break
		mipLevel += 1
	imageInput.close()

	info = ""
	if withInfo :
		info = "{} x {}".format( spec.width, spec.height )
		if spec.channelnames :
			info += "  \u00b7  " + _channelSummary( list( spec.channelnames ) )
		info += "  \u00b7  " + str( spec.format )

	floatingPoint = spec.format.basetype in ( OpenImageIO.HALF, OpenImageIO.FLOAT, OpenImageIO.DOUBLE )

	buffer = OpenImageIO.ImageBuf( fileName, 0, mipLevel )
	if not buffer.read( 0, mipLevel, True, OpenImageIO.FLOAT if floatingPoint else OpenImageIO.UINT8 ) :
		raise RuntimeError( buffer.geterror() )

	names = list( buffer.spec().channelnames )
	if all( c in names for c in "RGB" ) :
		channels = ( "R", "G", "B" )
	elif "Y" in names :
		channels = ( "Y", "Y", "Y" )
	elif len( names ) >= 3 :
		channels = ( 0, 1, 2 )
	elif names :
		channels = ( 0, 0, 0 )
	else :
		return None, info

	buffer = OpenImageIO.ImageBufAlgo.channels( buffer, channels )

	bufferSpec = buffer.spec()
	scale = min( 1.0, size / max( bufferSpec.width, bufferSpec.height, 1 ) )
	width = max( 1, round( bufferSpec.width * scale ) )
	height = max( 1, round( bufferSpec.height * scale ) )
	if scale < 1.0 :
		buffer = OpenImageIO.ImageBufAlgo.resize( buffer, "triangle", 0, OpenImageIO.ROI( 0, width, 0, height, 0, 1, 0, 3 ) )

	if floatingPoint :
		# Floating point images are assumed linear, and given an sRGB-like
		# gamma for display. The full colour management of the Viewer is
		# more than a thumbnail needs.
		buffer = OpenImageIO.ImageBufAlgo.clamp( buffer, 0.0, 1.0 )
		buffer = OpenImageIO.ImageBufAlgo.pow( buffer, 1.0 / 2.2 )

	# There is no way to get the pixels out of an ImageBuf without numpy,
	# so we pass them to Qt as a small temporary file.
	handle, temporaryFileName = tempfile.mkstemp( suffix = ".png", prefix = "gafferThumbnail" )
	os.close( handle )
	try :
		if not buffer.write( temporaryFileName, OpenImageIO.UINT8 ) :
			raise RuntimeError( buffer.geterror() )
		image = QtGui.QImage( temporaryFileName )
	finally :
		os.remove( temporaryFileName )

	return ( image if not image.isNull() else None ), info

def _fileNameForFrame( fileName, frame ) :

	return re.sub( r"#+", lambda m : str( frame ).zfill( len( m.group( 0 ) ) ), fileName )

def _channelSummary( channelNames ) :

	for summary in ( "RGBA", "RGB", "Y" ) :
		if set( summary ) == set( channelNames ) :
			return summary

	if len( channelNames ) <= 4 :
		return " ".join( channelNames )

	return "{} channels".format( len( channelNames ) )

## Must be called on the UI thread.
def _qtPixmap( image ) :

	return QtGui.QPixmap.fromImage( image ) if image is not None else None

def _cacheKey( fileName, size ) :

	try :
		modificationTime = os.path.getmtime( fileName )
	except OSError :
		modificationTime = None

	return ( fileName, size, modificationTime )

class _ThumbnailCache( object ) :

	def __init__( self, maxEntries ) :

		self.__entries = collections.OrderedDict()
		self.__maxEntries = maxEntries

	def get( self, key ) :

		result = self.__entries.get( key )
		if result is not None :
			self.__entries.move_to_end( key )

		return result

	def set( self, key, value ) :

		self.__entries[key] = value
		self.__entries.move_to_end( key )
		while len( self.__entries ) > self.__maxEntries :
			self.__entries.popitem( last = False )

_thumbnailCache = _ThumbnailCache( 128 )

##########################################################################
# Widgets
##########################################################################

## Draws a pixmap scaled to fit, or a message when there is none.
class _ThumbnailWidget( GafferUI.Widget ) :

	def __init__( self, **kw ) :

		GafferUI.Widget.__init__( self, _ThumbnailQWidget(), **kw )

	def setPixmap( self, pixmap ) :

		self._qtWidget().pixmap = pixmap
		self._qtWidget().update()

	def getPixmap( self ) :

		return self._qtWidget().pixmap

	def setMessage( self, message ) :

		self._qtWidget().message = message
		self._qtWidget().update()

class _ThumbnailQWidget( QtWidgets.QWidget ) :

	def __init__( self ) :

		QtWidgets.QWidget.__init__( self )

		self.pixmap = None
		self.message = ""
		self.setSizePolicy( QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding )

	def sizeHint( self ) :

		return QtCore.QSize( 200, 200 )

	def minimumSizeHint( self ) :

		return QtCore.QSize( 32, 32 )

	def paintEvent( self, event ) :

		painter = QtGui.QPainter( self )
		painter.setRenderHint( QtGui.QPainter.SmoothPixmapTransform )

		if self.pixmap is None :
			painter.setPen( self.palette().color( QtGui.QPalette.WindowText ) )
			painter.drawText( self.rect(), QtCore.Qt.AlignCenter, self.message )
			return

		size = self.pixmap.size().scaled( self.size(), QtCore.Qt.KeepAspectRatio )
		target = QtCore.QRect( QtCore.QPoint( 0, 0 ), size )
		target.moveCenter( self.rect().center() )
		painter.drawPixmap( target, self.pixmap )

## Draws UDIM tiles in UV space : 1001 at the bottom left, ten tiles to a row.
class _UDIMChartWidget( GafferUI.Widget ) :

	def __init__( self, **kw ) :

		GafferUI.Widget.__init__( self, _UDIMChartQWidget(), **kw )

	def setTiles( self, tiles ) :

		self._qtWidget().setTiles( tiles )

	def getTiles( self ) :

		return list( self._qtWidget().tiles )

	def setTilePixmap( self, tile, pixmap ) :

		self._qtWidget().pixmaps[tile] = pixmap
		self._qtWidget().update()

	def getTilePixmap( self, tile ) :

		return self._qtWidget().pixmaps.get( tile )

class _UDIMChartQWidget( QtWidgets.QWidget ) :

	def __init__( self ) :

		QtWidgets.QWidget.__init__( self )

		self.tiles = []
		self.pixmaps = {}
		self.setSizePolicy( QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding )
		self.setMouseTracking( True )

	def setTiles( self, tiles ) :

		self.tiles = list( tiles )
		self.pixmaps = {}
		self.update()

	def sizeHint( self ) :

		return QtCore.QSize( 200, 200 )

	def minimumSizeHint( self ) :

		return QtCore.QSize( 32, 32 )

	def __layout( self ) :

		if not self.tiles :
			return None

		columns = max( ( t - 1001 ) % 10 for t in self.tiles ) + 1
		rows = max( ( t - 1001 ) // 10 for t in self.tiles ) + 1
		gap = 2
		cell = min( ( self.width() - gap * ( columns - 1 ) ) / columns, ( self.height() - gap * ( rows - 1 ) ) / rows )
		cell = max( 4, min( cell, 256 ) )
		width = columns * cell + gap * ( columns - 1 )
		height = rows * cell + gap * ( rows - 1 )
		origin = QtCore.QPointF( ( self.width() - width ) / 2, ( self.height() + height ) / 2 )

		return columns, rows, cell, gap, origin

	def __tileRect( self, layout, u, v ) :

		columns, rows, cell, gap, origin = layout
		return QtCore.QRectF(
			origin.x() + u * ( cell + gap ),
			origin.y() - ( v + 1 ) * cell - v * gap,
			cell, cell
		)

	def paintEvent( self, event ) :

		layout = self.__layout()
		if layout is None :
			return

		columns, rows, cell, gap, origin = layout
		painter = QtGui.QPainter( self )
		painter.setRenderHint( QtGui.QPainter.SmoothPixmapTransform )

		textColor = self.palette().color( QtGui.QPalette.WindowText )
		emptyColor = QtGui.QColor( textColor )
		emptyColor.setAlpha( 40 )
		font = painter.font()
		font.setPixelSize( max( 9, min( 13, int( cell / 6 ) ) ) )
		painter.setFont( font )

		present = set( self.tiles )
		for v in range( rows ) :
			for u in range( columns ) :
				tile = 1001 + u + v * 10
				rect = self.__tileRect( layout, u, v )
				if tile not in present :
					painter.setPen( QtGui.QPen( emptyColor, 1, QtCore.Qt.DashLine ) )
					painter.setBrush( QtCore.Qt.NoBrush )
					painter.drawRect( rect.adjusted( 0.5, 0.5, -0.5, -0.5 ) )
					continue

				pixmap = self.pixmaps.get( tile )
				if pixmap is not None :
					size = QtCore.QSizeF( pixmap.size() ).scaled( rect.size(), QtCore.Qt.KeepAspectRatio )
					target = QtCore.QRectF( QtCore.QPointF( 0, 0 ), size )
					target.moveCenter( rect.center() )
					painter.drawPixmap( target, pixmap, QtCore.QRectF( pixmap.rect() ) )
				else :
					painter.setPen( QtCore.Qt.NoPen )
					painter.setBrush( QtGui.QColor( 0, 0, 0, 60 ) )
					painter.drawRect( rect )

				if cell >= 24 :
					label = str( tile )
					metrics = painter.fontMetrics()
					labelRect = QtCore.QRectF( rect.left(), rect.top(), metrics.horizontalAdvance( label ) + 8, metrics.height() + 2 )
					painter.setPen( QtCore.Qt.NoPen )
					painter.setBrush( QtGui.QColor( 0, 0, 0, 140 ) )
					painter.drawRect( labelRect )
					painter.setPen( QtGui.QColor( 255, 255, 255 ) )
					painter.drawText( labelRect, QtCore.Qt.AlignCenter, label )

	def event( self, event ) :

		if event.type() == QtCore.QEvent.ToolTip :
			tile = self.__tileAt( event.pos() )
			if tile is not None :
				QtWidgets.QToolTip.showText( event.globalPos(), str( tile ), self )
			else :
				QtWidgets.QToolTip.hideText()
				event.ignore()
			return True

		return QtWidgets.QWidget.event( self, event )

	def __tileAt( self, pos ) :

		layout = self.__layout()
		if layout is None :
			return None

		columns, rows, cell, gap, origin = layout
		for tile in self.tiles :
			u, v = ( tile - 1001 ) % 10, ( tile - 1001 ) // 10
			if self.__tileRect( layout, u, v ).contains( QtCore.QPointF( pos ) ) :
				return tile

		return None
