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

import imath

import IECore
import IECoreScene

import Gaffer
import GafferTest
import GafferScene
import GafferMoonRay

class MoonRayShaderTest( GafferTest.TestCase ) :

	def testMaterial( self ) :

		s = GafferMoonRay.MoonRayShader()
		s.loadShader( "DwaBaseMaterial" )

		self.assertEqual( s["name"].getValue(), "DwaBaseMaterial" )
		self.assertEqual( s["type"].getValue(), "moonray:surface" )
		self.assertIsInstance( s["parameters"]["albedo"], Gaffer.Color3fPlug )
		self.assertEqual( type( s["out"] ), Gaffer.Plug )

		s["parameters"]["albedo"].setValue( imath.Color3f( 1, 0, 0 ) )
		network = s.attributes()["moonray:surface"]
		self.assertEqual( network.outputShader().name, "DwaBaseMaterial" )
		self.assertEqual( network.outputShader().parameters["albedo"].value, imath.Color3f( 1, 0, 0 ) )

	def testMapConnection( self ) :

		m = GafferMoonRay.MoonRayShader()
		m.loadShader( "CheckerboardMap" )
		self.assertEqual( m["type"].getValue(), "moonray:shader" )
		self.assertIsInstance( m["out"], Gaffer.Color3fPlug )

		s = GafferMoonRay.MoonRayShader()
		s.loadShader( "DwaBaseMaterial" )
		s["parameters"]["albedo"].setInput( m["out"] )

		network = s.attributes()["moonray:surface"]
		self.assertEqual( len( network ), 2 )
		connections = network.inputConnections( network.getOutput().shader )
		self.assertEqual( len( connections ), 1 )
		self.assertEqual( connections[0].destination.name, "albedo" )

	def testShaderTypes( self ) :

		for className, shaderType in [
			( "DwaBaseMaterial", "moonray:surface" ),
			( "ImageMap", "moonray:shader" ),
			( "NormalDisplacement", "moonray:displacement" ),
			( "RectLight", "moonray:light" ),
			( "PerspectiveCamera", "" ),
		] :
			self.assertEqual( GafferMoonRay.MoonRayShader.shaderType( className ), shaderType )

	def testReload( self ) :

		s = GafferMoonRay.MoonRayShader()
		s.loadShader( "DwaBaseMaterial" )
		s["parameters"]["albedo"].setValue( imath.Color3f( 0, 1, 0 ) )
		s.loadShader( "DwaBaseMaterial", keepExistingValues = True )
		self.assertEqual( s["parameters"]["albedo"].getValue(), imath.Color3f( 0, 1, 0 ) )

		s.loadShader( "ImageMap" )
		self.assertNotIn( "albedo", s["parameters"] )
		self.assertIsInstance( s["out"], Gaffer.Color3fPlug )

	def testSerialisation( self ) :

		s = Gaffer.ScriptNode()
		s["shader"] = GafferMoonRay.MoonRayShader()
		s["shader"].loadShader( "DwaBaseMaterial" )
		s["shader"]["parameters"]["albedo"].setValue( imath.Color3f( 0.25, 0.5, 0.75 ) )

		s2 = Gaffer.ScriptNode()
		s2.execute( s.serialise() )
		self.assertEqual( s2["shader"]["parameters"]["albedo"].getValue(), imath.Color3f( 0.25, 0.5, 0.75 ) )
		self.assertEqual( s2["shader"]["type"].getValue(), "moonray:surface" )

if __name__ == "__main__":
	unittest.main()
