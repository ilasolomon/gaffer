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
import GafferScene

def appendDefinitions( menuDefinition, prefix = "" ) :

	menuDefinition.append(
		prefix + "/Cache/Reload Textures",
		{
			"command" : __reloadTextures,
			"description" : "Rereads the textures of running Cycles renders, so that edits made to them on disk are shown.",
		}
	)
	menuDefinition.append(
		prefix + "/Cache/Purge Converted Textures...",
		{
			"command" : __purgeConvertedTextures,
			"description" : "Deletes the tiled, MIP-mapped texture copies that Cycles makes in `GAFFERCYCLES_TEXTURE_CACHE`, to free disk space.",
		}
	)

## The directory where Cycles keeps its converted textures, matching
# `IECoreCycles::TextureAlgo`, or None if conversion is turned off.
def textureCacheDirectory() :

	directory = os.environ.get( "GAFFERCYCLES_TEXTURE_CACHE" )
	if directory is None :
		return pathlib.Path( tempfile.gettempdir() ) / "gafferCyclesTextures"
	return pathlib.Path( directory ) if directory else None

# Converted textures are in directories named by a hash of their source directory.
__hashDirectory = re.compile( r"^[0-9a-f]{32}$" )

def __convertedTextures( directory ) :

	result = []
	if directory is None or not directory.is_dir() :
		return result
	for d in directory.iterdir() :
		if d.is_dir() and not d.is_symlink() and __hashDirectory.match( d.name ) :
			result.extend( f for f in d.iterdir() if f.is_file() and f.name.endswith( ".tx" ) )
	return result

## Deletes the converted textures in `directory`, and returns how many were
# deleted. Only files laid out as `TextureAlgo` writes them are deleted.
def deleteConvertedTextures( directory ) :

	files = __convertedTextures( directory )
	for f in files :
		f.unlink()
	for d in { f.parent for f in files } :
		if not any( d.iterdir() ) :
			d.rmdir()
	return len( files )

def __runningRenders( scriptNode ) :

	return [
		node for node in GafferScene.InteractiveRender.RecursiveRange( scriptNode )
		if node["state"].getValue() != node.State.Stopped
	]

def __reloadTextures( menu ) :

	scriptNode = menu.ancestor( GafferUI.ScriptWindow ).scriptNode()
	# Renders that aren't Cycles ignore the command. Renders started later
	# read the textures afresh anyway.
	for node in __runningRenders( scriptNode ) :
		node.command( "cycles:reloadTextures" )

def __purgeConvertedTextures( menu ) :

	scriptWindow = menu.ancestor( GafferUI.ScriptWindow )
	directory = textureCacheDirectory()
	files = __convertedTextures( directory )
	if not files :
		GafferUI.ConfirmationDialogue(
			"Converted Textures",
			"There are no converted textures in {}.".format( directory if directory is not None else "the cache : GAFFERCYCLES_TEXTURE_CACHE is empty" ),
			cancelLabel = None,
		).waitForConfirmation( parentWindow = scriptWindow )
		return

	if __runningRenders( scriptWindow.scriptNode() ) :
		GafferUI.ConfirmationDialogue(
			"Converted Textures",
			"Stop the running renders first : they may still be reading the converted textures.",
			cancelLabel = None,
		).waitForConfirmation( parentWindow = scriptWindow )
		return

	size = sum( f.stat().st_size for f in files )
	dialogue = GafferUI.ConfirmationDialogue(
		"Purge Converted Textures",
		"Delete {} converted textures ({:.1f} GB) from {} ?\n\n"
		"They can't be recovered, but Cycles makes them again when they are next rendered.".format(
			len( files ), size / 1e9, directory
		),
		confirmLabel = "Purge",
	)
	if dialogue.waitForConfirmation( parentWindow = scriptWindow ) :
		deleteConvertedTextures( directory )
