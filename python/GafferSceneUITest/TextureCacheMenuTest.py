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

import sys
import unittest
import unittest.mock

import Gaffer
import GafferUI
import GafferScene
import GafferUITest
import GafferSceneUI

class TextureCacheMenuTest( GafferUITest.TestCase ) :

	def testDeleteFiles( self ) :

		root = self.temporaryDirectory() / "cache"
		deep = root / "home" / "user" / "textures"
		deep.mkdir( parents = True )
		( deep / "a.png.tx" ).write_text( "" )
		( deep / "b.png.tx" ).write_text( "" )
		kept = root / "home" / "other"
		kept.mkdir()
		( kept / "c.png.tx" ).write_text( "" )

		files = [ deep / "a.png.tx", deep / "b.png.tx" ]
		self.assertEqual( GafferSceneUI.TextureCacheMenu.deleteFiles( files, root ), 2 )

		# Emptied folders go, up to the root. Others stay.
		self.assertFalse( ( root / "home" / "user" ).exists() )
		self.assertTrue( ( kept / "c.png.tx" ).exists() )
		self.assertTrue( root.is_dir() )

		GafferSceneUI.TextureCacheMenu.deleteFiles( [ kept / "c.png.tx" ], root )
		self.assertEqual( list( root.iterdir() ), [] )
		self.assertTrue( root.is_dir() )

	def testDeleteFilesThatCannotBeDeleted( self ) :

		root = self.temporaryDirectory() / "cache"
		folder = root / "textures"
		folder.mkdir( parents = True )
		files = [ folder / "{}.png.tx".format( n ) for n in "abcd" ]
		files[0].write_text( "" )
		# Deleting a folder as if it was a file fails on all platforms.
		files[1].mkdir()
		# `files[2]` is already gone.
		files[3].write_text( "" )

		# The others are still deleted, and only they are counted.
		self.assertEqual( GafferSceneUI.TextureCacheMenu.deleteFiles( files, root ), 2 )
		self.assertEqual( list( folder.iterdir() ), [ files[1] ] )

	@unittest.skipUnless( sys.platform == "win32", "Open files can be deleted on other platforms" )
	def testDeleteOpenFiles( self ) :

		root = self.temporaryDirectory() / "cache"
		root.mkdir()
		files = [ root / "{}.png.tx".format( n ) for n in "abc" ]
		for f in files :
			f.write_text( "" )

		with open( files[0] ) :
			self.assertEqual( GafferSceneUI.TextureCacheMenu.deleteFiles( files, root ), 2 )
			self.assertEqual( list( root.iterdir() ), [ files[0] ] )

		self.assertEqual( GafferSceneUI.TextureCacheMenu.deleteFiles( files, root ), 1 )
		self.assertEqual( list( root.iterdir() ), [] )

	def testPurgeReportsFilesLeft( self ) :

		root = self.temporaryDirectory() / "cache"
		root.mkdir()
		files = [ root / "a.png.tx", root / "b.png.tx" ]

		script = Gaffer.ScriptNode()
		scriptWindow = unittest.mock.Mock()
		scriptWindow.scriptNode.return_value = script

		for blocked in ( False, True ) :
			with self.subTest( blocked = blocked ) :

				files[0].write_text( "" )
				if blocked :
					files[1].mkdir()
				else :
					files[1].write_text( "" )

				with unittest.mock.patch.object( GafferUI, "ConfirmationDialogue" ) as dialogue :
					dialogue.return_value.waitForConfirmation.return_value = True
					self.assertTrue(
						GafferSceneUI.TextureCacheMenu.purge(
							scriptWindow, "Test", files, [ root ],
							lambda : GafferSceneUI.TextureCacheMenu.deleteFiles( files, root )
						)
					)

				messages = [ c.args[1] for c in dialogue.call_args_list ]
				self.assertIn( "Delete 2 Test converted textures", messages[0] )
				if blocked :
					self.assertEqual( len( messages ), 2 )
					self.assertIn( "1 of the 2 converted textures couldn't be deleted", messages[1] )
				else :
					self.assertEqual( len( messages ), 1 )

	def testRunningRenders( self ) :

		script = Gaffer.ScriptNode()
		script["render"] = GafferScene.InteractiveRender()
		self.assertEqual( GafferSceneUI.TextureCacheMenu.runningRenders( script ), [] )

if __name__ == "__main__":
	unittest.main()
