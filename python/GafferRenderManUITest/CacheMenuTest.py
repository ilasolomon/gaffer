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
import pathlib
import tempfile
import unittest

import GafferUITest
import GafferRenderManUI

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

	def testTextureCacheDirectory( self ) :

		self.__setEnv( "GAFFERRENDERMAN_TEXTURE_CACHE", None )
		self.assertEqual( GafferRenderManUI.CacheMenu.textureCacheDirectory(), pathlib.Path( tempfile.gettempdir() ) / "gafferRenderManTextures" )

		self.__setEnv( "GAFFERRENDERMAN_TEXTURE_CACHE", "/some/cache" )
		self.assertEqual( GafferRenderManUI.CacheMenu.textureCacheDirectory(), pathlib.Path( "/some/cache" ) )

		# Empty turns conversion off.
		self.__setEnv( "GAFFERRENDERMAN_TEXTURE_CACHE", "" )
		self.assertIsNone( GafferRenderManUI.CacheMenu.textureCacheDirectory() )

	def testDeleteConvertedTextures( self ) :

		cache = self.temporaryDirectory() / "cache"
		converted = cache / ( "0123456789abcdef" * 2 )
		converted.mkdir( parents = True )
		( converted / "a.png.tex" ).write_text( "" )
		( converted / "b.1001.exr.tex" ).write_text( "" )

		# Files not laid out as the conversion writes them are left alone.
		( cache / "notAHash" ).mkdir()
		( cache / "notAHash" / "c.tex" ).write_text( "" )
		( cache / "other.tex" ).write_text( "" )
		mixed = cache / ( "fedcba9876543210" * 2 )
		mixed.mkdir()
		( mixed / "d.tex" ).write_text( "" )
		( mixed / "keep.txt" ).write_text( "" )

		self.assertEqual( len( GafferRenderManUI.CacheMenu.convertedTextures( cache ) ), 3 )
		self.assertEqual( GafferRenderManUI.CacheMenu.deleteConvertedTextures( cache ), 3 )

		self.assertFalse( converted.exists() )
		self.assertEqual( list( mixed.iterdir() ), [ mixed / "keep.txt" ] )
		self.assertTrue( ( cache / "notAHash" / "c.tex" ).exists() )
		self.assertTrue( ( cache / "other.tex" ).exists() )

		self.assertEqual( GafferRenderManUI.CacheMenu.deleteConvertedTextures( cache ), 0 )
		self.assertEqual( GafferRenderManUI.CacheMenu.deleteConvertedTextures( None ), 0 )
		self.assertEqual( GafferRenderManUI.CacheMenu.deleteConvertedTextures( self.temporaryDirectory() / "missing" ), 0 )

if __name__ == "__main__":
	unittest.main()
