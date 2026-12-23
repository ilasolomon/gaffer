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

import Gaffer
import GafferTest
import GafferMoonRay

class MoonRayLightFilterTest( GafferTest.TestCase ) :

	def test( self ) :

		f = GafferMoonRay.MoonRayLightFilter()
		f.loadShader( "RodLightFilter" )
		f["parameters"]["width"].setValue( 3 )
		f["filteredLights"].setValue( "/light" )

		# Positioned by the node's transform, not a parameter.
		self.assertNotIn( "node_xform", f["parameters"] )

		attributes = f["out"].attributes( "/lightFilter" )
		network = attributes["moonray:lightFilter:filter"]
		self.assertEqual( network.outputShader().name, "RodLightFilter" )
		self.assertEqual( network.outputShader().type, "moonray:lightFilter" )
		self.assertEqual( network.outputShader().parameters["width"].value, 3 )
		self.assertEqual( attributes["filteredLights"].value, "/light" )
		self.assertEqual( f["out"].set( "__lightFilters" ).value.paths(), [ "/lightFilter" ] )

	def testSerialisation( self ) :

		s = Gaffer.ScriptNode()
		s["filter"] = GafferMoonRay.MoonRayLightFilter()
		s["filter"].loadShader( "IntensityLightFilter" )
		s["filter"]["parameters"]["intensity"].setValue( 0.5 )

		s2 = Gaffer.ScriptNode()
		s2.execute( s.serialise() )
		self.assertEqual( s2["filter"]["parameters"]["intensity"].getValue(), 0.5 )
		self.assertEqual( s2["filter"]["out"].attributes( "/lightFilter" )["moonray:lightFilter:filter"].outputShader().name, "IntensityLightFilter" )

if __name__ == "__main__":
	unittest.main()
