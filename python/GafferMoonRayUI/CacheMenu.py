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
import re
import sys
import tempfile
import pathlib

import GafferUI
import GafferMoonRay
import GafferSceneUI

def appendDefinitions( menuDefinition, prefix = "" ) :

	menuDefinition.append(
		prefix + "/Cache/Purge Converted Textures...",
		{
			"command" : __purgeConvertedTextures,
			"description" : "Deletes the `.tx` texture copies that Gaffer makes for MoonRay, and the lat-long copies of mirrored ball dome textures, to free disk space.",
		}
	)

def __cacheBase() :

	# As `IECoreMoonRay`'s `TextureCache` and `LightAlgo`.
	base = os.environ.get( "XDG_CACHE_HOME" )
	if not base and sys.platform == "win32" :
		base = os.environ.get( "LOCALAPPDATA" )
	if base :
		return pathlib.Path( base )
	home = os.environ.get( "HOME" )
	return pathlib.Path( home ) / ".cache" if home else pathlib.Path( tempfile.gettempdir() )

## The default directory of MoonRay's `.tx` textures, matching
# `IECoreMoonRay::TextureCache`. MoonRayOptions can choose another.
def txCacheDirectory() :

	return pathlib.Path( os.environ.get( "GAFFERMOONRAY_TX_CACHE" ) or __cacheBase() / "gaffermoonray" / "tx" )

## The directory of the lat-long copies of mirrored ball dome textures.
def domeCacheDirectory() :

	return __cacheBase() / "gaffermoonray" / "dome"

## The `.tx` cache directories chosen by the MoonRayOptions nodes in `scriptNode`.
def optionsTxCacheDirectories( scriptNode ) :

	result = []
	for node in GafferMoonRay.MoonRayOptions.RecursiveRange( scriptNode ) :
		plug = node["options"].getChild( "moonray:process:txCachePath" )
		if plug is None :
			continue
		try :
			with scriptNode.context() :
				if plug["enabled"].getValue() and plug["value"].getValue() :
					result.append( pathlib.Path( plug["value"].getValue() ) )
		except Exception :
			continue
	return result

# The cache keeps each source's file name, plus `.tx`, under its absolute
# path : only images MoonRay's cache converts are matched, so that `.tx` files
# made by hand are never included.
__txName = re.compile(
	r"\.(png|jpe?g|tiff?|exr|hdr|tga|bmp|psd|dpx|cin|webp|jp2|j2k|gif|ppm|pgm|sgi|rgb|iff)\.tx$",
	re.IGNORECASE
)
__domeName = re.compile( r"\.latlong\d*\.exr$" )

def __find( directory, pattern ) :

	result = []
	if directory is None or not directory.is_dir() :
		return result
	for root, dirs, files in os.walk( directory ) :
		root = pathlib.Path( root )
		for f in files :
			if pattern.search( f ) :
				path = root / f
				if path.is_file() and not path.is_symlink() :
					result.append( path )
	return result

## The converted `.tx` textures in `directory`.
def convertedTextures( directory ) :

	return __find( directory, __txName )

## The lat-long dome textures in `directory`.
def domeTextures( directory ) :

	return __find( directory, __domeName )

## Deletes the converted textures in the `.tx` cache `directory`, and
# returns how many were deleted.
def deleteConvertedTextures( directory ) :

	return GafferSceneUI.TextureCacheMenu.deleteFiles( convertedTextures( directory ), directory )

## Deletes the lat-long dome textures in `directory`, and returns how many were deleted.
def deleteDomeTextures( directory ) :

	return GafferSceneUI.TextureCacheMenu.deleteFiles( domeTextures( directory ), directory )

def __purgeConvertedTextures( menu ) :

	scriptWindow = menu.ancestor( GafferUI.ScriptWindow )
	txDirectories = [ txCacheDirectory() ]
	for d in optionsTxCacheDirectories( scriptWindow.scriptNode() ) :
		if d not in txDirectories :
			txDirectories.append( d )
	domeDirectory = domeCacheDirectory()

	# A directory chosen by MoonRayOptions may be inside another.
	files = list( dict.fromkeys( [ f for d in txDirectories for f in convertedTextures( d ) ] + domeTextures( domeDirectory ) ) )

	def delete() :
		for d in txDirectories :
			deleteConvertedTextures( d )
		deleteDomeTextures( domeDirectory )

	GafferSceneUI.TextureCacheMenu.purge(
		scriptWindow, "MoonRay", files, txDirectories + [ domeDirectory ], delete,
		notes = "Cache directories set by MoonRayOptions nodes in other scripts aren't included."
	)
