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

	def testAssetRoot( self ) :

		script = Gaffer.ScriptNode()
		script["sphere"] = GafferScene.Sphere()
		script["library"] = GafferUSDUI.MaterialXLibrary.create()
		library = script["library"]
		library["in"].setInput( script["sphere"]["out"] )
		self.assertEqual( Gaffer.Metadata.value( library["parent"], "label" ), "Asset Root" )

		# A root that isn't in the input is created.
		library["parent"].setValue( "/model_high_root" )
		self.assertEqual( library["out"].childNames( "/" ), IECore.InternedStringVectorData( [ "sphere", "model_high_root" ] ) )
		self.assertEqual( library["out"].childNames( "/model_high_root" ), IECore.InternedStringVectorData( [ "mtl" ] ) )
		self.assertEqual( library["out"].attributes( "/model_high_root/mtl" )["usd:schemaType"], IECore.StringData( "Scope" ) )
		self.assertEqual( library["out"].attributes( "/model_high_root/mtl/material1" )["usd:schemaType"], IECore.StringData( "Material" ) )

		# Nested, and with surrounding slashes.
		library["parent"].setValue( "/asset/looks/" )
		self.assertEqual( library["out"].childNames( "/asset/looks" ), IECore.InternedStringVectorData( [ "mtl" ] ) )
		self.assertIn( "mtlx:surface", library["out"].attributes( "/asset/looks/mtl/material1" ) )

		# An existing root keeps its children, transform and attributes.
		script["group"] = GafferScene.Group()
		script["group"]["in"][0].setInput( script["sphere"]["out"] )
		script["group"]["name"].setValue( "asset" )
		script["group"]["transform"]["translate"].setValue( imath.V3f( 1, 2, 3 ) )
		script["groupFilter"] = GafferScene.PathFilter()
		script["groupFilter"]["paths"].setValue( IECore.StringVectorData( [ "/asset" ] ) )
		script["attributes"] = GafferScene.CustomAttributes()
		script["attributes"]["in"].setInput( script["group"]["out"] )
		script["attributes"]["filter"].setInput( script["groupFilter"]["out"] )
		script["attributes"]["attributes"].addChild( Gaffer.NameValuePlug( "user:test", 10 ) )
		library["in"].setInput( script["attributes"]["out"] )
		library["parent"].setValue( "/asset" )
		self.assertEqual( library["out"].childNames( "/asset" ), IECore.InternedStringVectorData( [ "sphere", "mtl" ] ) )
		self.assertEqual( library["out"].transform( "/asset" ), script["group"]["out"].transform( "/asset" ) )
		self.assertEqual( library["out"].attributes( "/asset" )["user:test"], IECore.IntData( 10 ) )
		self.assertEqual( library["out"].object( "/asset/sphere" ), script["sphere"]["out"].object( "/sphere" ) )

		# Written to USD and referenced into another stage, the asset brings its
		# materials and bindings.
		script["filter"] = GafferScene.PathFilter()
		script["filter"]["paths"].setValue( IECore.StringVectorData( [ "/asset/sphere" ] ) )
		script["assign"] = GafferUSD.MaterialXAssign()
		script["assign"]["in"].setInput( library["out"] )
		script["assign"]["filter"].setInput( script["filter"]["out"] )
		script["assign"]["materialSource"].setValue( "/asset/mtl/material1" )
		script["writer"] = GafferScene.SceneWriter()
		script["writer"]["in"].setInput( script["assign"]["out"] )
		script["writer"]["fileName"].setValue( self.temporaryDirectory() / "asset.usda" )
		script["writer"]["task"].execute()

		import pxr.Usd, pxr.UsdShade
		stage = pxr.Usd.Stage.CreateInMemory()
		# The asset root is the file's default prim, so no prim path is needed.
		self.assertEqual( pxr.Usd.Stage.Open( str( script["writer"]["fileName"].getValue() ) ).GetDefaultPrim().GetPath(), "/asset" )
		stage.DefinePrim( "/set/chair" ).GetReferences().AddReference( str( script["writer"]["fileName"].getValue() ) )
		self.assertTrue( stage.GetPrimAtPath( "/set/chair/mtl/material1" ).IsA( pxr.UsdShade.Material ) )
		material = pxr.UsdShade.MaterialBindingAPI( stage.GetPrimAtPath( "/set/chair/sphere" ) ).ComputeBoundMaterial()[0]
		self.assertEqual( material.GetPath(), "/set/chair/mtl/material1" )

		# The root `/` puts the library at the top, as before.
		library["parent"].setValue( "/" )
		self.assertEqual( library["out"].childNames( "/" ), IECore.InternedStringVectorData( [ "asset", "mtl" ] ) )

if __name__ == "__main__":
	unittest.main()
