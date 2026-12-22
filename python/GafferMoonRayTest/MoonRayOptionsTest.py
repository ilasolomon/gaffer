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

import unittest

import IECore

import Gaffer
import GafferTest
import GafferScene
import GafferMoonRay

class MoonRayOptionsTest( GafferTest.TestCase ) :

	def test( self ) :

		o = GafferMoonRay.MoonRayOptions()
		for name in [ "moonray:pixel_samples", "moonray:max_depth", "moonray:process:execMode", "moonray:process:threads", "moonray:process:autoTx", "moonray:process:txCachePath" ] :
			self.assertIn( name, o["options"] )
		for name in [ "moonray:camera", "moonray:image_width", "moonray:layer" ] :
			# Set by the Renderer, or Gaffer's standard options.
			self.assertNotIn( name, o["options"] )

		o["options"]["moonray:pixel_samples"]["enabled"].setValue( True )
		o["options"]["moonray:pixel_samples"]["value"].setValue( 3 )
		self.assertEqual( o["out"].globals()["option:moonray:pixel_samples"], IECore.IntData( 3 ) )

		self.assertEqual( Gaffer.Metadata.value( "option:moonray:pixel_samples", "label" ), "Pixel Samples" )

if __name__ == "__main__":
	unittest.main()
