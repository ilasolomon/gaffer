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
import sys
import pathlib
import unittest

import Gaffer
import GafferUITest
import GafferMoonRay
import GafferMoonRayUI

class CacheMenuTest( GafferUITest.TestCase ) :

	def __setEnv( self, name, value ) :

		previous = os.environ.get( name )
		if value is None :
			os.environ.pop( name, None )
		else :
			os.environ[name] = value
		if previous is None :
			self.addCleanup( os.environ.pop, name, None )
		else :
			self.addCleanup( os.environ.__setitem__, name, previous )

	def testCacheDirectories( self ) :

		self.__setEnv( "GAFFERMOONRAY_TX_CACHE", None )
		self.__setEnv( "XDG_CACHE_HOME", None )
		self.__setEnv( "LOCALAPPDATA", None )
		self.__setEnv( "HOME", "/home/someone" )
		self.assertEqual( GafferMoonRayUI.CacheMenu.txCacheDirectory(), pathlib.Path( "/home/someone/.cache/gaffermoonray/tx" ) )
		self.assertEqual( GafferMoonRayUI.CacheMenu.domeCacheDirectory(), pathlib.Path( "/home/someone/.cache/gaffermoonray/dome" ) )

		# LOCALAPPDATA is used on Windows only, before HOME.
		self.__setEnv( "LOCALAPPDATA", "/local" )
		base = pathlib.Path( "/local" if sys.platform == "win32" else "/home/someone/.cache" )
		self.assertEqual( GafferMoonRayUI.CacheMenu.txCacheDirectory(), base / "gaffermoonray" / "tx" )
		self.assertEqual( GafferMoonRayUI.CacheMenu.domeCacheDirectory(), base / "gaffermoonray" / "dome" )

		self.__setEnv( "XDG_CACHE_HOME", "/caches" )
		self.assertEqual( GafferMoonRayUI.CacheMenu.txCacheDirectory(), pathlib.Path( "/caches/gaffermoonray/tx" ) )
		self.assertEqual( GafferMoonRayUI.CacheMenu.domeCacheDirectory(), pathlib.Path( "/caches/gaffermoonray/dome" ) )

		# GAFFERMOONRAY_TX_CACHE moves the .tx textures only, and empty means the default.
		self.__setEnv( "GAFFERMOONRAY_TX_CACHE", "/some/tx" )
		self.assertEqual( GafferMoonRayUI.CacheMenu.txCacheDirectory(), pathlib.Path( "/some/tx" ) )
		self.assertEqual( GafferMoonRayUI.CacheMenu.domeCacheDirectory(), pathlib.Path( "/caches/gaffermoonray/dome" ) )
		self.__setEnv( "GAFFERMOONRAY_TX_CACHE", "" )
		self.assertEqual( GafferMoonRayUI.CacheMenu.txCacheDirectory(), pathlib.Path( "/caches/gaffermoonray/tx" ) )

	def testDeleteConvertedTextures( self ) :

		cache = self.temporaryDirectory() / "tx"
		converted = cache / "home" / "user" / "textures"
		converted.mkdir( parents = True )
		( converted / "albedo.png.tx" ).write_text( "" )
		( converted / "rough.1001.EXR.tx" ).write_text( "" )
		# `.tx` files that the cache didn't make from an image are left alone.
		( converted / "handmade.tx" ).write_text( "" )
		( converted / "notes.txt" ).write_text( "" )
		other = cache / "tmp" / "x"
		other.mkdir( parents = True )
		( other / "y.jpg.tx" ).write_text( "" )

		self.assertEqual( len( GafferMoonRayUI.CacheMenu.convertedTextures( cache ) ), 3 )
		self.assertEqual( GafferMoonRayUI.CacheMenu.deleteConvertedTextures( cache ), 3 )

		self.assertEqual( sorted( f.name for f in converted.iterdir() ), [ "handmade.tx", "notes.txt" ] )
		self.assertFalse( ( cache / "tmp" ).exists() )
		self.assertTrue( cache.is_dir() )

		self.assertEqual( GafferMoonRayUI.CacheMenu.deleteConvertedTextures( cache ), 0 )
		self.assertEqual( GafferMoonRayUI.CacheMenu.deleteConvertedTextures( self.temporaryDirectory() / "missing" ), 0 )

	def testDeleteDomeTextures( self ) :

		cache = self.temporaryDirectory() / "dome"
		d = cache / "home" / "user" / "hdri"
		d.mkdir( parents = True )
		( d / "ball.exr.latlong2.exr" ).write_text( "" )
		( d / "ball.exr.latlong.exr" ).write_text( "" )
		( d / "ball.exr" ).write_text( "" )

		self.assertEqual( GafferMoonRayUI.CacheMenu.deleteDomeTextures( cache ), 2 )
		self.assertEqual( [ f.name for f in d.iterdir() ], [ "ball.exr" ] )

	def testOptionsTxCacheDirectories( self ) :

		script = Gaffer.ScriptNode()
		script["options"] = GafferMoonRay.MoonRayOptions()
		self.assertEqual( GafferMoonRayUI.CacheMenu.optionsTxCacheDirectories( script ), [] )

		plug = script["options"]["options"]["moonray:process:txCachePath"]
		plug["value"].setValue( "/project/tx" )
		self.assertEqual( GafferMoonRayUI.CacheMenu.optionsTxCacheDirectories( script ), [] )
		plug["enabled"].setValue( True )
		self.assertEqual( GafferMoonRayUI.CacheMenu.optionsTxCacheDirectories( script ), [ pathlib.Path( "/project/tx" ) ] )

if __name__ == "__main__":
	unittest.main()
