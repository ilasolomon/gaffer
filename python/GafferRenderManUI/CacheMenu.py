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
import tempfile
import pathlib

import GafferUI
import GafferSceneUI
import GafferImageUI

def appendDefinitions( menuDefinition, prefix = "" ) :

	menuDefinition.append(
		prefix + "/Cache/Purge Converted Textures...",
		{
			"command" : __purgeConvertedTextures,
			"description" : "Deletes the `.tex` texture copies that RenderMan's `txmake` makes in `GAFFERRENDERMAN_TEXTURE_CACHE`, and the file browser's TIFF previews of `.tex` files, to free disk space.",
		}
	)

## The directory where RenderMan's converted textures are kept, matching
# `IECoreRenderMan::TextureAlgo`, or None if conversion is turned off.
def textureCacheDirectory() :

	directory = os.environ.get( "GAFFERRENDERMAN_TEXTURE_CACHE" )
	if directory is None :
		return pathlib.Path( tempfile.gettempdir() ) / "gafferRenderManTextures"
	return pathlib.Path( directory ) if directory else None

# Converted textures are in directories named by a hash of their source directory.
__hashDirectory = re.compile( r"^[0-9a-f]{32}$" )

## The converted textures in `directory`. Only files laid out as
# `TextureAlgo` writes them are included.
def convertedTextures( directory ) :

	result = []
	if directory is None or not directory.is_dir() :
		return result
	for d in directory.iterdir() :
		if d.is_dir() and not d.is_symlink() and __hashDirectory.match( d.name ) :
			result.extend( f for f in d.iterdir() if f.is_file() and not f.is_symlink() and f.name.endswith( ".tex" ) )
	return result

## Deletes the converted textures in `directory`, and returns how many were deleted.
def deleteConvertedTextures( directory ) :

	return GafferSceneUI.TextureCacheMenu.deleteFiles( convertedTextures( directory ), directory ) if directory is not None else 0

def __purgeConvertedTextures( menu ) :

	scriptWindow = menu.ancestor( GafferUI.ScriptWindow )
	directory = textureCacheDirectory()
	previews = GafferImageUI.ImageReaderPathPreview
	files = convertedTextures( directory ) + [ pathlib.Path( f[0] ) for f in previews.previewCacheFiles() ]
	directories = ( [ directory ] if directory is not None else [] ) + [ pathlib.Path( previews.previewCacheDirectory() ) ]

	def delete() :
		deleteConvertedTextures( directory )
		previews.trimPreviewCache( 0 )

	GafferSceneUI.TextureCacheMenu.purge(
		scriptWindow, "RenderMan", files, directories, delete,
		notes = "The second folder holds the file browser's previews of RenderMan .tex files." + (
			"" if directory is not None else "\nGAFFERRENDERMAN_TEXTURE_CACHE is empty, so textures aren't converted for rendering."
		)
	)
