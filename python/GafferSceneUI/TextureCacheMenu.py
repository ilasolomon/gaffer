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

## Shared by the renderers' "Tools > <Renderer> > Cache > Purge Converted
# Textures..." commands : each finds the files it made in its own cache, and
# this deletes them, once the user has agreed.

import os
import pathlib

import GafferUI
import GafferScene

## The interactive renders in `scriptNode` that aren't stopped.
def runningRenders( scriptNode ) :

	return [
		node for node in GafferScene.InteractiveRender.RecursiveRange( scriptNode )
		if node["state"].getValue() != node.State.Stopped
	]

## Deletes `files`, then the folders that are left empty, up to but not
# including `root` (a folder or list of folders). Files that can't be deleted,
# as on Windows when another program has them open, are left. Returns how
# many files were deleted.
def deleteFiles( files, root ) :

	roots = { pathlib.Path( r ) for r in ( root if isinstance( root, ( list, tuple, set ) ) else [ root ] ) }
	deleted = 0
	for f in files :
		try :
			f.unlink()
			deleted += 1
		except OSError :
			# In use, not ours to delete, or already gone.
			pass

	for d in sorted( { f.parent for f in files }, key = lambda p : len( p.parts ), reverse = True ) :
		while d not in roots and any( d.is_relative_to( r ) for r in roots ) :
			try :
				d.rmdir()
			except OSError :
				# Not empty.
				break
			d = d.parent

	return deleted

## Asks the user whether to delete `files`, the converted textures that
# `rendererName` made in `directories`, and deletes them with
# `deleteFunction()` if they agree. `notes` adds to the question.
def purge( scriptWindow, rendererName, files, directories, deleteFunction, notes = "" ) :

	directoryNames = "\n".join( "    " + str( d ) for d in directories ) or "    (none)"
	if not files :
		GafferUI.ConfirmationDialogue(
			"Converted Textures",
			"There are no {} converted textures in :\n\n{}".format( rendererName, directoryNames ),
			cancelLabel = None,
		).waitForConfirmation( parentWindow = scriptWindow )
		return False

	if runningRenders( scriptWindow.scriptNode() ) :
		GafferUI.ConfirmationDialogue(
			"Converted Textures",
			"Stop the running renders first : they may still be reading the converted textures.",
			cancelLabel = None,
		).waitForConfirmation( parentWindow = scriptWindow )
		return False

	size = sum( f.stat().st_size for f in files )
	dialogue = GafferUI.ConfirmationDialogue(
		"Purge Converted Textures",
		"Delete {} {} converted textures ({:.1f} GB) from :\n\n{}\n\n"
		"They can't be recovered, but {} makes them again when they are next rendered.{}".format(
			len( files ), rendererName, size / 1e9, directoryNames, rendererName,
			"\n\n" + notes if notes else ""
		),
		confirmLabel = "Purge",
	)
	if dialogue.waitForConfirmation( parentWindow = scriptWindow ) :
		deleteFunction()
		remaining = sum( 1 for f in files if f.exists() )
		if remaining :
			GafferUI.ConfirmationDialogue(
				"Converted Textures",
				"{} of the {} converted textures couldn't be deleted. They may be in use by "
				"another program, or by a render that was stopped a moment ago.".format( remaining, len( files ) ),
				cancelLabel = None,
			).waitForConfirmation( parentWindow = scriptWindow )
		return True

	return False
