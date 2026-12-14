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

	def __mtlxFile( self, red = "1, 0, 0" ) :

		fileName = self.temporaryDirectory() / "library.mtlx"
		with open( fileName, "w" ) as f :
			f.write( """<?xml version="1.0"?>
<materialx version="1.39">
  <nodegraph name="redGraph">
    <image name="tex" type="color3">
      <input name="file" type="filename" value="texture.png" />
    </image>
    <multiply name="tint" type="color3">
      <input name="in1" type="color3" nodename="tex" />
      <input name="in2" type="color3" value="{red}" />
    </multiply>
    <output name="out" type="color3" nodename="tint" />
  </nodegraph>
  <standard_surface name="red_surface" type="surfaceshader" nodedef="ND_standard_surface_surfaceshader">
    <input name="base_color" type="color3" nodegraph="redGraph" output="out" />
    <input name="specular_roughness" type="float" value="0.25" />
  </standard_surface>
  <surfacematerial name="red" type="material" nodedef="ND_surfacematerial">
    <input name="surfaceshader" type="surfaceshader" nodename="red_surface" />
  </surfacematerial>
  <standard_surface name="green_surface" type="surfaceshader" nodedef="ND_standard_surface_surfaceshader">
    <input name="base_color" type="color3" value="0, 1, 0" />
  </standard_surface>
  <surfacematerial name="green" type="material" nodedef="ND_surfacematerial">
    <input name="surfaceshader" type="surfaceshader" nodename="green_surface" />
  </surfacematerial>
  <look name="default">
    <materialassign name="ma1" material="red" geom="/a" />
  </look>
</materialx>
""".format( red = red ) )

		return fileName

	def __network( self, scene, path ) :

		return scene.attributes( path )["mtlx:surface"]

	def testLoadFromFile( self ) :

		fileName = self.__mtlxFile()
		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( fileName )

		script = Gaffer.ScriptNode()
		script["library"] = GafferUSDUI.MaterialXLibrary.create()
		library = script["library"]
		self.assertEqual( library["fileName"].getValue(), "" )
		with self.assertRaisesRegex( RuntimeError, "No file name" ) :
			GafferUSDUI.MaterialXLibrary.loadFromFile( library )
		library["fileName"].setValue( self.temporaryDirectory() / "missing.mtlx" )
		with self.assertRaisesRegex( RuntimeError, "does not exist" ) :
			GafferUSDUI.MaterialXLibrary.loadFromFile( library )

		library["fileName"].setValue( fileName )
		with IECore.CapturingMessageHandler() as mh :
			with Gaffer.UndoScope( script ) :
				boxes = GafferUSDUI.MaterialXLibrary.loadFromFile( library )

		# The looks' assignments aren't loaded, with a warning.
		self.assertEqual( [ m.message for m in mh.messages if "looks" in m.message ], [ 'The material assignments of the looks in "{}" (default) are not loaded. Use MaterialXAssign to assign the materials.'.format( fileName ) ] )

		# A Box per material, in file order, after the material made by hand.
		self.assertEqual( [ b.getName() for b in boxes ], [ "red", "green" ] )
		self.assertEqual( GafferUSDUI.MaterialXLibrary.loadedMaterials( library ), boxes )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1", "red", "green" ] ) )

		for name in ( "red", "green" ) :
			self.assertEqual( library["out"].attributes( "/mtl/" + name )["usd:schemaType"], IECore.StringData( "Material" ) )
			network = self.__network( library["out"], "/mtl/" + name )
			upstream = self.__network( reader["out"], "/MaterialX/Materials/" + name )
			self.assertEqual( network.outputShader().name, "ND_standard_surface_surfaceshader" )
			self.assertEqual( set( network.shaders().keys() ), { h.rpartition( "/" )[2] for h in upstream.shaders().keys() } )
			self.assertEqual( len( network.inputConnections( network.getOutput().shader ) ), len( upstream.inputConnections( upstream.getOutput().shader ) ) )

		red = self.__network( library["out"], "/mtl/red" )
		self.assertEqual( red.outputShader().parameters["specular_roughness"].value, 0.25 )
		self.assertEqual( red.getShader( "tint" ).parameters["in2"].value, imath.Color3f( 1, 0, 0 ) )

		# The node graph is framed by a Backdrop.
		self.assertEqual( [ b["title"].getValue() for b in library["red"].children( Gaffer.Backdrop ) ], [ "redGraph" ] )
		self.assertEqual( Gaffer.Metadata.value( library["red"], "noduleLayout:customGadget:addButtonTop:visible" ), False )

		# Loading again replaces the loaded materials, but not those made by hand.
		library["red"]["tint"]["parameters"]["in2"].setValue( imath.Color3f( 0.5, 0, 0 ) )
		self.__mtlxFile( red = "0.25, 0, 0" )
		with IECore.CapturingMessageHandler() as mh :
			with Gaffer.UndoScope( script ) :
				boxes = GafferUSDUI.MaterialXLibrary.loadFromFile( library )
		self.assertEqual( len( mh.messages ), 1 )
		self.assertEqual( [ b.getName() for b in boxes ], [ "red", "green" ] )
		self.assertEqual( len( library.children( Gaffer.Box ) ), 2 )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1", "red", "green" ] ) )
		self.assertEqual( self.__network( library["out"], "/mtl/red" ).getShader( "tint" ).parameters["in2"].value, imath.Color3f( 0.25, 0, 0 ) )

		# Another file adds its materials, keeping those of the first.
		otherFileName = self.temporaryDirectory() / "other.mtlx"
		with open( otherFileName, "w" ) as f :
			f.write( open( fileName ).read().replace( '"red"', '"orange"' ).replace( '"green"', '"blue"' ).replace( "<look", "<!--" ).replace( "</look>", "-->" ) )
		library["fileName"].setValue( otherFileName )
		with Gaffer.UndoScope( script ) :
			otherBoxes = GafferUSDUI.MaterialXLibrary.loadFromFile( library )
		self.assertEqual( [ b.getName() for b in otherBoxes ], [ "orange", "blue" ] )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1", "red", "green", "orange", "blue" ] ) )
		self.assertEqual( GafferUSDUI.MaterialXLibrary.loadedMaterials( library, str( fileName ) ), boxes )
		self.assertEqual( GafferUSDUI.MaterialXLibrary.loadedMaterials( library, str( otherFileName ) ), otherBoxes )
		script.undo()
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1", "red", "green" ] ) )
		library["fileName"].setValue( fileName )

		# Saved and loaded with the script.
		script2 = Gaffer.ScriptNode()
		script2.execute( script.serialise() )
		self.assertEqual( script2["library"]["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1", "red", "green" ] ) )
		self.assertEqual( self.__network( script2["library"]["out"], "/mtl/red" ), self.__network( library["out"], "/mtl/red" ) )
		self.assertEqual( GafferUSDUI.MaterialXLibrary.loadedMaterials( script2["library"] ), [ script2["library"]["red"], script2["library"]["green"] ] )

		# Loads are undoable.
		script.undo()
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1", "red", "green" ] ) )
		self.assertEqual( self.__network( library["out"], "/mtl/red" ).getShader( "tint" ).parameters["in2"].value, imath.Color3f( 0.5, 0, 0 ) )
		script.undo()
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1" ] ) )
		self.assertEqual( len( library.children( Gaffer.Box ) ), 0 )

	def testImportFile( self ) :

		with IECore.CapturingMessageHandler() as mh :
			library = GafferUSDUI.MaterialXLibrary.importFile( str( self.__mtlxFile() ) )
		self.assertEqual( len( mh.messages ), 1 )
		self.assertIn( "looks", mh.messages[0].message )
		self.assertEqual( library.getName(), "library" )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "red", "green" ] ) )
		self.assertNotIn( "material1Surface", library )

if __name__ == "__main__":
	unittest.main()
