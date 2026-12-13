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

import Gaffer
import GafferScene
import GafferUSD
import GafferUSDUI
import GafferUITest

class MaterialXLibraryTest( GafferUITest.TestCase ) :

	def __color( self, scene, path ) :

		network = scene.attributes( path )["mtlx:surface"]
		return network.getShader( network.getOutput().shader ).parameters["base_color"].value

	def test( self ) :

		script = Gaffer.ScriptNode()
		script["sphere"] = GafferScene.Sphere()
		script["library"] = GafferUSDUI.MaterialXLibrary.create()
		library = script["library"]
		library["in"].setInput( script["sphere"]["out"] )

		# The settings are on the Box, and the starter material is inside.
		self.assertEqual( library["parent"].getValue(), "/" )
		self.assertEqual( library["name"].getValue(), "mtl" )
		self.assertEqual( library["out"].childNames( "/" ), IECore.InternedStringVectorData( [ "sphere", "mtl" ] ) )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1" ] ) )
		self.assertEqual( library["out"].attributes( "/mtl" )["usd:schemaType"], IECore.StringData( "Scope" ) )
		self.assertEqual( library["out"].attributes( "/mtl/material1" )["usd:schemaType"], IECore.StringData( "Material" ) )
		self.assertIn( "mtlx:surface", library["out"].attributes( "/mtl/material1" ) )

		# Materials are added inside the Box, as a user would.
		library["material1Surface"]["parameters"]["base_color"].setValue( imath.Color3f( 1, 0, 0 ) )
		library["material1"]["name"].setValue( "red" )
		library["blue"] = GafferScene.Group()
		library["blue"]["name"].setValue( "blue" )
		library["blueSurface"] = GafferUSD.USDShader()
		library["blueSurface"].loadShader( "ND_standard_surface_surfaceshader" )
		library["blueSurface"]["parameters"]["base_color"].setValue( imath.Color3f( 0, 0, 1 ) )
		library["blueAssignment"] = GafferScene.ShaderAssignment()
		library["blueAssignment"]["in"].setInput( library["blue"]["out"] )
		library["blueAssignment"]["filter"].setInput( library["MaterialLocationFilter"]["out"] )
		library["blueAssignment"]["shader"].setInput( library["blueSurface"]["out"] )
		library["Library"]["in"][1].setInput( library["blueAssignment"]["out"] )

		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "red", "blue" ] ) )
		for name, color in ( ( "red", imath.Color3f( 1, 0, 0 ) ), ( "blue", imath.Color3f( 0, 0, 1 ) ) ) :
			self.assertEqual( library["out"].attributes( "/mtl/" + name )["usd:schemaType"], IECore.StringData( "Material" ) )
			self.assertEqual( self.__color( library["out"], "/mtl/" + name ), color )

		# Parent and name.
		library["parent"].setValue( "/sphere" )
		library["name"].setValue( "materials" )
		self.assertEqual( library["out"].childNames( "/sphere" ), IECore.InternedStringVectorData( [ "materials" ] ) )
		self.assertEqual( library["out"].childNames( "/sphere/materials" ), IECore.InternedStringVectorData( [ "red", "blue" ] ) )
		self.assertEqual( library["out"].attributes( "/sphere/materials" )["usd:schemaType"], IECore.StringData( "Scope" ) )

		# Disabled, the input scene passes through.
		library["enabled"].setValue( False )
		self.assertEqual( library["out"].childNames( "/" ), script["sphere"]["out"].childNames( "/" ) )
		library["enabled"].setValue( True )

		# Saved and loaded with the script.
		script2 = Gaffer.ScriptNode()
		script2.execute( script.serialise() )
		self.assertEqual( script2["library"]["out"].childNames( "/sphere/materials" ), IECore.InternedStringVectorData( [ "red", "blue" ] ) )
		self.assertEqual( script2["library"]["name"].getValue(), "materials" )

		# Assigned with MaterialXAssign.
		script["filter"] = GafferScene.PathFilter()
		script["filter"]["paths"].setValue( IECore.StringVectorData( [ "/sphere" ] ) )
		script["assign"] = GafferUSD.MaterialXAssign()
		script["assign"]["in"].setInput( library["out"] )
		script["assign"]["filter"].setInput( script["filter"]["out"] )
		script["assign"]["materialSource"].setValue( "/sphere/materials/blue" )
		self.assertEqual( self.__color( script["assign"]["out"], "/sphere" ), imath.Color3f( 0, 0, 1 ) )

if __name__ == "__main__":
	unittest.main()
