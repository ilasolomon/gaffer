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
import unittest
import urllib.parse
import urllib.request

import imath

import pxr.Usd
import pxr.UsdGeom
import pxr.UsdShade

import MaterialX

import IECore

import Gaffer
import GafferScene
import GafferUSD
import GafferUI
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

		# The starter is a MaterialXContainer. Its displacement assignment is
		# there, off until turned on.
		starter = library["MaterialXContainer"]
		self.assertTrue( library["Library"]["in"][0].getInput().isSame( starter["out"] ) )
		self.assertNotIn( "mtlx:displacement", library["out"].attributes( "/mtl/material1" ) )
		starter["DisplacementAssignment"]["enabled"].setValue( True )
		self.assertEqual( library["out"].attributes( "/mtl/material1" )["mtlx:displacement"].outputShader().name, "ND_displacement_float" )
		starter["DisplacementAssignment"]["enabled"].setValue( False )

		# Materials are added inside the Box, as a user would : from the menu,
		# or built by hand.
		starter["Surface"]["parameters"]["base_color"].setValue( imath.Color3f( 1, 0, 0 ) )
		starter["name"].setValue( "red" )
		library["blue"] = GafferUSDUI.MaterialXLibrary.createContainer()
		library["blue"]["name"].setValue( "blue" )
		library["blue"]["Surface"]["parameters"]["base_color"].setValue( imath.Color3f( 0, 0, 1 ) )
		library["Library"]["in"][1].setInput( library["blue"]["out"] )
		library["green"] = GafferScene.Group()
		library["green"]["name"].setValue( "green" )
		library["greenSurface"] = GafferUSD.USDShader()
		library["greenSurface"].loadShader( "ND_standard_surface_surfaceshader" )
		library["greenSurface"]["parameters"]["base_color"].setValue( imath.Color3f( 0, 1, 0 ) )
		library["greenFilter"] = GafferScene.PathFilter()
		library["greenFilter"]["paths"].setValue( IECore.StringVectorData( [ "/*" ] ) )
		library["greenAssignment"] = GafferScene.ShaderAssignment()
		library["greenAssignment"]["in"].setInput( library["green"]["out"] )
		library["greenAssignment"]["filter"].setInput( library["greenFilter"]["out"] )
		library["greenAssignment"]["shader"].setInput( library["greenSurface"]["out"] )
		library["Library"]["in"][2].setInput( library["greenAssignment"]["out"] )

		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "red", "blue", "green" ] ) )
		for name, color in ( ( "red", imath.Color3f( 1, 0, 0 ) ), ( "blue", imath.Color3f( 0, 0, 1 ) ), ( "green", imath.Color3f( 0, 1, 0 ) ) ) :
			self.assertEqual( library["out"].attributes( "/mtl/" + name )["usd:schemaType"], IECore.StringData( "Material" ) )
			self.assertEqual( self.__color( library["out"], "/mtl/" + name ), color )

		# Parent and name.
		library["parent"].setValue( "/sphere" )
		library["name"].setValue( "materials" )
		self.assertEqual( library["out"].childNames( "/sphere" ), IECore.InternedStringVectorData( [ "materials" ] ) )
		self.assertEqual( library["out"].childNames( "/sphere/materials" ), IECore.InternedStringVectorData( [ "red", "blue", "green" ] ) )
		self.assertEqual( library["out"].attributes( "/sphere/materials" )["usd:schemaType"], IECore.StringData( "Scope" ) )

		# Disabled, the input scene passes through.
		library["enabled"].setValue( False )
		self.assertEqual( library["out"].childNames( "/" ), script["sphere"]["out"].childNames( "/" ) )
		library["enabled"].setValue( True )

		# Saved and loaded with the script.
		script2 = Gaffer.ScriptNode()
		script2.execute( script.serialise() )
		self.assertEqual( script2["library"]["out"].childNames( "/sphere/materials" ), IECore.InternedStringVectorData( [ "red", "blue", "green" ] ) )
		self.assertEqual( script2["library"]["name"].getValue(), "materials" )

		# Assigned with MaterialXAssign.
		script["filter"] = GafferScene.PathFilter()
		script["filter"]["paths"].setValue( IECore.StringVectorData( [ "/sphere" ] ) )
		script["assign"] = GafferUSD.MaterialXAssign()
		script["assign"]["in"].setInput( library["out"] )
		script["assign"]["filter"].setInput( script["filter"]["out"] )
		script["assign"]["materialSource"].setValue( "/sphere/materials/blue" )
		self.assertEqual( self.__color( script["assign"]["out"], "/sphere" ), imath.Color3f( 0, 0, 1 ) )

	def testLocation( self ) :

		script = Gaffer.ScriptNode()
		script["sphere"] = GafferScene.Sphere()
		script["library"] = GafferUSDUI.MaterialXLibrary.create()
		library = script["library"]
		library["in"].setInput( script["sphere"]["out"] )
		self.assertEqual( Gaffer.Metadata.value( library["parent"], "label" ), "Location" )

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

	def __mtlxFile( self, fileName, red = "1, 0, 0", names = ( "red", "green" ), look = True, texture = "texture.png" ) :

		fileName = self.temporaryDirectory() / fileName
		fileName.parent.mkdir( parents = True, exist_ok = True )
		with open( fileName, "w" ) as f :
			f.write( """<?xml version="1.0"?>
<materialx version="1.39">
  <nodegraph name="{a}Graph">
    <image name="tex" type="color3">
      <input name="file" type="filename" value="{texture}" />
    </image>
    <multiply name="tint" type="color3">
      <input name="in1" type="color3" nodename="tex" />
      <input name="in2" type="color3" value="{red}" />
    </multiply>
    <output name="out" type="color3" nodename="tint" />
  </nodegraph>
  <standard_surface name="{a}_surface" type="surfaceshader" nodedef="ND_standard_surface_surfaceshader">
    <input name="base_color" type="color3" nodegraph="{a}Graph" output="out" />
    <input name="specular_roughness" type="float" value="0.25" />
  </standard_surface>
  <surfacematerial name="{a}" type="material" nodedef="ND_surfacematerial">
    <input name="surfaceshader" type="surfaceshader" nodename="{a}_surface" />
  </surfacematerial>
  <standard_surface name="{b}_surface" type="surfaceshader" nodedef="ND_standard_surface_surfaceshader">
    <input name="base_color" type="color3" value="0, 1, 0" />
  </standard_surface>
  <surfacematerial name="{b}" type="material" nodedef="ND_surfacematerial">
    <input name="surfaceshader" type="surfaceshader" nodename="{b}_surface" />
  </surfacematerial>
  {look}
</materialx>
""".format(
				red = red, a = names[0], b = names[1], texture = texture,
				look = '<look name="default"><materialassign name="ma1" material="{}" geom="/a" /></look>'.format( names[0] ) if look else ""
			) )

		return fileName.as_posix()

	def __network( self, scene, path ) :

		return scene.attributes( path )["mtlx:surface"]

	def testFiles( self ) :

		ceramic = self.__mtlxFile( "teapot/ceramic.mtlx" )
		metal = self.__mtlxFile( "other/folder/metal.mtlx", names = ( "steel", "brass" ), look = False )

		script = Gaffer.ScriptNode()
		script["library"] = GafferUSDUI.MaterialXLibrary.create()
		library = script["library"]
		self.assertEqual( len( library["files"] ), 0 )

		# Files from different folders, each a row, in one go.

		with IECore.CapturingMessageHandler() as mh :
			with Gaffer.UndoScope( script ) :
				rows = GafferUSDUI.MaterialXLibrary.addFiles( library, [ ceramic, metal ] )

		# The looks' assignments aren't loaded, with a warning.
		self.assertEqual( [ m.message for m in mh.messages ], [ 'The material assignments of the looks in "{}" (default) are not loaded. Use MaterialXAssign to assign the materials.'.format( ceramic ) ] )

		self.assertEqual( list( library["files"].children() ), rows )
		self.assertEqual( [ r["fileName"].getValue() for r in rows ], [ ceramic, metal ] )
		self.assertEqual( [ GafferUSDUI.MaterialXLibrary.fileStatus( library, r ) for r in rows ], [ "", "" ] )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1", "red", "green", "steel", "brass" ] ) )

		# A Box per file, with a Box per material.
		fileBoxes = GafferUSDUI.MaterialXLibrary.fileBoxes( library )
		self.assertEqual( [ b.getName() for b in fileBoxes ], [ "ceramic", "metal" ] )
		self.assertEqual( [ b.getName() for b in GafferUSDUI.MaterialXLibrary.loadedMaterials( library ) ], [ "red", "green", "steel", "brass" ] )
		self.assertTrue( GafferUSDUI.MaterialXLibrary.fileBox( library, rows[1] ).isSame( library["metal"] ) )
		self.assertEqual( [ b["title"].getValue() for b in library["ceramic"]["red"].children( Gaffer.Backdrop ) ], [ "redGraph" ] )

		reader = GafferScene.SceneReader()
		reader["fileName"].setValue( ceramic )
		for name in ( "red", "green" ) :
			self.assertEqual( library["out"].attributes( "/mtl/" + name )["usd:schemaType"], IECore.StringData( "Material" ) )
			network = self.__network( library["out"], "/mtl/" + name )
			upstream = self.__network( reader["out"], "/MaterialX/Materials/" + name )
			self.assertEqual( network.outputShader().name, "ND_standard_surface_surfaceshader" )
			self.assertEqual( set( network.shaders().keys() ), { h.rpartition( "/" )[2] for h in upstream.shaders().keys() } )

		red = self.__network( library["out"], "/mtl/red" )
		self.assertEqual( red.outputShader().parameters["specular_roughness"].value, 0.25 )
		self.assertEqual( red.getShader( "tint" ).parameters["in2"].value, imath.Color3f( 1, 0, 0 ) )

		# A file already listed is skipped.
		with IECore.CapturingMessageHandler() as mh :
			self.assertEqual( GafferUSDUI.MaterialXLibrary.addFiles( library, [ metal ] ), [] )
		self.assertEqual( [ m.message for m in mh.messages ], [ '"{}" is already loaded'.format( metal ) ] )

		# A missing file raises, and adds no row.
		with self.assertRaisesRegex( RuntimeError, "does not exist" ) :
			GafferUSDUI.MaterialXLibrary.addFiles( library, [ self.temporaryDirectory() / "missing.mtlx" ] )
		self.assertEqual( len( library["files"] ), 2 )

		# A row turned off removes its materials, keeping them.
		rows[0]["enabled"].setValue( False )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1", "steel", "brass" ] ) )
		rows[0]["enabled"].setValue( True )

		# Changed on disk, the row says so, and reloading replaces only its
		# materials, in place.
		library["ceramic"]["red"]["tint"]["parameters"]["in2"].setValue( imath.Color3f( 0.5, 0, 0 ) )
		self.__mtlxFile( "teapot/ceramic.mtlx", red = "0.25, 0, 0" )
		self.assertIn( "changed on disk", GafferUSDUI.MaterialXLibrary.fileStatus( library, rows[0] ) )
		self.assertEqual( GafferUSDUI.MaterialXLibrary.fileStatus( library, rows[1] ), "" )
		with IECore.CapturingMessageHandler() :
			with Gaffer.UndoScope( script ) :
				GafferUSDUI.MaterialXLibrary.reloadFile( library, rows[0] )
		self.assertEqual( GafferUSDUI.MaterialXLibrary.fileStatus( library, rows[0] ), "" )
		self.assertEqual( [ b.getName() for b in GafferUSDUI.MaterialXLibrary.fileBoxes( library ) ], [ "metal", "ceramic" ] )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1", "red", "green", "steel", "brass" ] ) )
		self.assertEqual( self.__network( library["out"], "/mtl/red" ).getShader( "tint" ).parameters["in2"].value, imath.Color3f( 0.25, 0, 0 ) )

		# A changed path says so until reloaded.
		rows[1]["fileName"].setValue( self.__mtlxFile( "other/metal2.mtlx", names = ( "steel", "copper" ), look = False ) )
		self.assertIn( "path changed", GafferUSDUI.MaterialXLibrary.fileStatus( library, rows[1] ) )

		# Saved and loaded with the script.
		script2 = Gaffer.ScriptNode()
		script2.execute( script.serialise() )
		library2 = script2["library"]
		self.assertEqual( [ r["fileName"].getValue() for r in library2["files"] ], [ r["fileName"].getValue() for r in rows ] )
		self.assertEqual( library2["out"].childNames( "/mtl" ), library["out"].childNames( "/mtl" ) )
		self.assertEqual( self.__network( library2["out"], "/mtl/red" ), self.__network( library["out"], "/mtl/red" ) )
		self.assertEqual( GafferUSDUI.MaterialXLibrary.fileStatus( library2, library2["files"][0] ), "" )

		# Removing a row removes its materials.
		with Gaffer.UndoScope( script ) :
			GafferUSDUI.MaterialXLibrary.removeFile( library, rows[0] )
		self.assertEqual( len( library["files"] ), 1 )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1", "steel", "brass" ] ) )
		self.assertNotIn( "ceramic", library )

		# All undoable.
		script.undo()
		self.assertEqual( len( library["files"] ), 2 )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1", "red", "green", "steel", "brass" ] ) )
		script.undo()
		self.assertEqual( self.__network( library["out"], "/mtl/red" ).getShader( "tint" ).parameters["in2"].value, imath.Color3f( 0.5, 0, 0 ) )
		script.undo()
		self.assertEqual( len( library["files"] ), 0 )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "material1" ] ) )

	def testNameClash( self ) :

		# A material named like one already in the library, from another file or
		# made by hand, gets the file's name as a suffix, with a warning.

		library = GafferUSDUI.MaterialXLibrary.create()
		library["MaterialXContainer"]["name"].setValue( "green" )
		a = self.__mtlxFile( "a/lib.mtlx", look = False )
		b = self.__mtlxFile( "b/other.mtlx", names = ( "red", "blue" ), look = False )

		with IECore.CapturingMessageHandler() as mh :
			GafferUSDUI.MaterialXLibrary.addFiles( library, [ a, b ] )

		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "green", "red", "green_lib", "red_other", "blue" ] ) )
		self.assertEqual(
			[ m.message for m in mh.messages ],
			[
				'Material "green" of "{}" is named like another in the library : renamed "green_lib"'.format( a ),
				'Material "red" of "{}" is named like another in the library : renamed "red_other"'.format( b ),
			]
		)

		# Reloading a file doesn't clash with its own materials.
		with IECore.CapturingMessageHandler() as mh :
			GafferUSDUI.MaterialXLibrary.reloadFile( library, library["files"][1] )
		self.assertEqual( [ m.message for m in mh.messages ], [ 'Material "red" of "{}" is named like another in the library : renamed "red_other"'.format( b ) ] )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "green", "red", "green_lib", "red_other", "blue" ] ) )

	def testContainer( self ) :

		container = GafferUSDUI.MaterialXLibrary.createContainer()
		self.assertEqual( container.getName(), "MaterialXContainer" )
		self.assertEqual( container["out"].childNames( "/" ), IECore.InternedStringVectorData( [ "material1" ] ) )
		self.assertEqual( container["out"].attributes( "/material1" ).keys(), [ "mtlx:surface" ] )
		self.assertEqual( container["out"].attributes( "/material1" )["mtlx:surface"].outputShader().name, "ND_standard_surface_surfaceshader" )
		container["name"].setValue( "rock" )
		self.assertEqual( container["out"].childNames( "/" ), IECore.InternedStringVectorData( [ "rock" ] ) )
		# Turned off, it outputs nothing.
		self.assertTrue( container.enabledPlug().isSame( container["enabled"] ) )
		container["enabled"].setValue( False )
		self.assertEqual( container["out"].childNames( "/" ), IECore.InternedStringVectorData() )
		container["enabled"].setValue( True )
		self.assertEqual( container["out"].childNames( "/" ), IECore.InternedStringVectorData( [ "rock" ] ) )

		# In a library, a container turned off leaves the others.
		library = GafferUSDUI.MaterialXLibrary.create()
		library["blue"] = GafferUSDUI.MaterialXLibrary.createContainer()
		library["blue"]["name"].setValue( "blue" )
		library["Library"]["in"][1].setInput( library["blue"]["out"] )
		library["MaterialXContainer"]["enabled"].setValue( False )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "blue" ] ) )

		# The plug creators are hidden.
		for side in ( "Top", "Bottom", "Left", "Right" ) :
			self.assertEqual( Gaffer.Metadata.value( container, "noduleLayout:customGadget:addButton{}:visible".format( side ) ), False )

	def testUI( self ) :

		# Every Box the library makes has its help page, name, icon and colour.

		library = GafferUSDUI.MaterialXLibrary.create()
		GafferUSDUI.MaterialXLibrary.addFiles( library, [ self.__mtlxFile( "lib.mtlx", look = False ) ] )
		fileBox = GafferUSDUI.MaterialXLibrary.fileBoxes( library )[0]

		for node, page, label in (
			( library, "MaterialXLibrary", "MaterialX Library" ),
			( library["Library"], "LibraryNode", "MaterialX Library Scope" ),
			( library["MaterialXContainer"], "MaterialXContainer", "MaterialX Container" ),
			( fileBox, "LoadedFile", "MaterialX File" ),
			( fileBox["red"], "LoadedMaterial", "MaterialX Material" ),
		) :
			url = Gaffer.Metadata.value( node, "documentation:url" )
			self.assertTrue( url.endswith( "/help/{}.html".format( page ) ), url )
			self.assertTrue( os.path.isfile( urllib.request.url2pathname( urllib.parse.urlparse( url ).path ) ), url )
			self.assertEqual( Gaffer.Metadata.value( node, "typeLabel" ), label )
			self.assertEqual( Gaffer.Metadata.value( node, "icon" ), GafferUSDUI.MaterialXUI.icon )
			self.assertEqual( Gaffer.Metadata.value( node, "nodeGadget:color" ), GafferUSDUI.MaterialXUI.color )
			self.assertTrue( Gaffer.Metadata.value( node, "description" ) )
			for plug in node.children( Gaffer.Plug ) :
				if plug.getName() != "user" and not plug.getName().startswith( "__" ) :
					self.assertTrue( Gaffer.Metadata.value( plug, "description" ), plug.fullName() )

		self.assertTrue( GafferUI.ImageGadget( GafferUSDUI.MaterialXUI.icon ).bound().size().x > 0 )

		# The nodes have their pages too, and MaterialX shaders the spec's.
		for node, page in (
			( GafferUSD.MaterialXAssign(), "MaterialXAssign" ),
			( GafferUSD.EditMaterial(), "EditMaterial" ),
			( GafferUSD.EditMaterials(), "EditMaterials" ),
		) :
			self.assertTrue( Gaffer.Metadata.value( node, "documentation:url" ).endswith( "/help/{}.html".format( page ) ) )
			self.assertEqual( Gaffer.Metadata.value( node, "nodeGadget:color" ), GafferUSDUI.MaterialXUI.color )

		image = GafferUSD.USDShader()
		image.loadShader( "ND_image_color3" )
		self.assertEqual( Gaffer.Metadata.value( image, "nodeGadget:color" ), GafferUSDUI.MaterialXUI.color )
		self.assertTrue( Gaffer.Metadata.value( image, "description" ).startswith( "The MaterialX `image` node (`ND_image_color3`)" ) )
		self.assertTrue( Gaffer.Metadata.value( image, "documentation:url" ).endswith( "MaterialX.StandardNodes.md#node-image" ) )

		preview = GafferUSD.USDShader()
		preview.loadShader( "UsdPreviewSurface" )
		self.assertNotEqual( Gaffer.Metadata.value( preview, "nodeGadget:color" ), GafferUSDUI.MaterialXUI.color )
		self.assertTrue( Gaffer.Metadata.value( preview, "description" ).startswith( "Loads shaders from USD" ) )

	def testNamedLikeAnAssetLocation( self ) :

		# An asset's own `/asset/Looks` Xform, and a library named `Looks`
		# under `/asset` : the library's typing must win, or the materials are
		# written to USD without their shaders.

		script = Gaffer.ScriptNode()
		script["sphere"] = GafferScene.Sphere()
		script["looks"] = GafferScene.Group()
		script["looks"]["name"].setValue( "Looks" )
		script["asset"] = GafferScene.Group()
		script["asset"]["name"].setValue( "asset" )
		script["asset"]["in"][0].setInput( script["sphere"]["out"] )
		script["asset"]["in"][1].setInput( script["looks"]["out"] )

		script["library"] = GafferUSDUI.MaterialXLibrary.create()
		script["library"]["in"].setInput( script["asset"]["out"] )
		script["library"]["name"].setValue( "Looks" )
		script["library"]["parent"].setValue( "/asset" )
		out = script["library"]["out"]

		self.assertEqual( out.childNames( "/asset" ), IECore.InternedStringVectorData( [ "sphere", "Looks" ] ) )
		self.assertEqual( out.attributes( "/asset/Looks" )["usd:schemaType"], IECore.StringData( "Scope" ) )
		self.assertEqual( out.attributes( "/asset/Looks/material1" )["usd:schemaType"], IECore.StringData( "Material" ) )

		script["writer"] = GafferScene.SceneWriter()
		script["writer"]["in"].setInput( out )
		script["writer"]["fileName"].setValue( self.temporaryDirectory() / "asset.usda" )
		script["writer"]["task"].execute()

		stage = pxr.Usd.Stage.Open( str( self.temporaryDirectory() / "asset.usda" ) )
		self.assertTrue( stage.GetPrimAtPath( "/asset/Looks" ).IsA( pxr.UsdGeom.Scope ) )
		material = pxr.UsdShade.Material( stage.GetPrimAtPath( "/asset/Looks/material1" ) )
		self.assertTrue( material )
		self.assertTrue( material.GetSurfaceOutput( "mtlx" ).HasConnectedSource() )

	def testUIForEarlierBoxes( self ) :

		# Boxes saved before they were registered by `MaterialXUI.registerBox()`
		# are recognised by their contents.

		library = GafferUSDUI.MaterialXLibrary.create()
		GafferUSDUI.MaterialXLibrary.addFiles( library, [ self.__mtlxFile( "lib.mtlx", look = False ) ] )
		fileBox = GafferUSDUI.MaterialXLibrary.fileBoxes( library )[0]
		boxes = {
			"MaterialX Library" : library,
			"MaterialX Library Scope" : library["Library"],
			"MaterialX Container" : library["MaterialXContainer"],
			"MaterialX File" : fileBox,
			"MaterialX Material" : fileBox["red"],
		}
		for box in boxes.values() :
			for key in ( "materialX:helpPage", "typeLabel", "icon", "nodeGadget:color" ) :
				Gaffer.Metadata.deregisterValue( box, key )

		for label, box in boxes.items() :
			self.assertEqual( Gaffer.Metadata.value( box, "typeLabel" ), label )
			self.assertEqual( Gaffer.Metadata.value( box, "icon" ), GafferUSDUI.MaterialXUI.icon )
			self.assertEqual( Gaffer.Metadata.value( box, "nodeGadget:color" ), GafferUSDUI.MaterialXUI.color )
			self.assertIn( "/help/", Gaffer.Metadata.value( box, "documentation:url" ) )

		# Other Boxes are left alone.
		for box in ( Gaffer.Box(), Gaffer.Box( "Library" ) ) :
			self.assertIsNone( Gaffer.Metadata.value( box, "typeLabel" ) )
			self.assertEqual( Gaffer.Metadata.value( box, "icon" ), "boxNode.png" )
			self.assertNotEqual( Gaffer.Metadata.value( box, "nodeGadget:color" ), GafferUSDUI.MaterialXUI.color )

	def testImportFiles( self ) :

		with IECore.CapturingMessageHandler() as mh :
			library = GafferUSDUI.MaterialXLibrary.importFiles( [ self.__mtlxFile( "library.mtlx" ) ] )
		self.assertEqual( len( mh.messages ), 1 )
		self.assertIn( "looks", mh.messages[0].message )
		self.assertEqual( library.getName(), "MaterialXLibrary" )
		self.assertEqual( library["out"].childNames( "/mtl" ), IECore.InternedStringVectorData( [ "red", "green" ] ) )
		self.assertNotIn( "MaterialXContainer", library )

	def testRelinkFile( self ) :

		import shutil

		fileName = self.__mtlxFile( "asset/materials/library.mtlx", look = False, texture = "../textures/<UDIM>.png" )
		( self.temporaryDirectory() / "asset" / "textures" ).mkdir()
		( self.temporaryDirectory() / "asset" / "textures" / "1001.png" ).touch()

		script = Gaffer.ScriptNode()
		script["library"] = GafferUSDUI.MaterialXLibrary.create()
		library = script["library"]
		row = GafferUSDUI.MaterialXLibrary.addFiles( library, [ fileName ] )[0]
		fileBox = GafferUSDUI.MaterialXLibrary.fileBox( library, row )

		texture = fileBox["red"]["tex"]["parameters"]["file"]
		self.assertEqual( texture.getValue(), ( self.temporaryDirectory() / "asset" / "textures" / "<UDIM>.png" ).as_posix() )

		# Edited, then the asset folder is moved.
		fileBox["red"]["tint"]["parameters"]["in2"].setValue( imath.Color3f( 0.5, 0, 0 ) )
		fileBox["green"]["green_surface"]["parameters"]["coat_affect_color"].setValue( 0.5 )
		shutil.move( self.temporaryDirectory() / "asset", self.temporaryDirectory() / "moved" )
		movedFileName = ( self.temporaryDirectory() / "moved" / "materials" / "library.mtlx" ).as_posix()

		row["fileName"].setValue( movedFileName )
		self.assertIn( "Relink", GafferUSDUI.MaterialXLibrary.fileStatus( library, row ) )

		with Gaffer.UndoScope( script ) :
			relinked, missing = GafferUSDUI.MaterialXLibrary.relinkFile( library, row )
		self.assertEqual( missing, [] )
		self.assertEqual( [ r[0] for r in relinked ], [ texture ] )
		self.assertEqual( texture.getValue(), ( self.temporaryDirectory() / "moved" / "textures" / "<UDIM>.png" ).as_posix() )
		self.assertEqual( GafferUSDUI.MaterialXLibrary.fileStatus( library, row ), "" )
		self.assertIn( movedFileName, Gaffer.Metadata.value( fileBox["red"], "description" ) )

		# The edits are kept : the same nodes, not a reload.
		self.assertTrue( GafferUSDUI.MaterialXLibrary.fileBox( library, row ).isSame( fileBox ) )
		self.assertEqual( fileBox["red"]["tint"]["parameters"]["in2"].getValue(), imath.Color3f( 0.5, 0, 0 ) )
		self.assertEqual( self.__network( library["out"], "/mtl/red" ).getShader( "tex" ).parameters["file"].value, texture.getValue() )

		script.undo()
		self.assertIn( "Relink", GafferUSDUI.MaterialXLibrary.fileStatus( library, row ) )
		script.redo()

		# A texture found nowhere is left alone, and reported.
		texture.setValue( ( self.temporaryDirectory() / "moved" / "materials" / "lost.png" ).as_posix() )
		shutil.move( self.temporaryDirectory() / "moved", self.temporaryDirectory() / "again" )
		row["fileName"].setValue( ( self.temporaryDirectory() / "again" / "materials" / "library.mtlx" ).as_posix() )
		with IECore.CapturingMessageHandler() as mh :
			relinked, missing = GafferUSDUI.MaterialXLibrary.relinkFile( library, row )
		self.assertEqual( relinked, [] )
		self.assertEqual( [ m[0] for m in missing ], [ texture ] )
		self.assertEqual( texture.getValue(), ( self.temporaryDirectory() / "moved" / "materials" / "lost.png" ).as_posix() )
		self.assertEqual( len( mh.messages ), 1 )
		self.assertIn( "lost.png", mh.messages[0].message )

		# Not loaded, there's nothing to relink.
		row2 = Gaffer.Plug()
		with self.assertRaisesRegex( RuntimeError, "isn't loaded" ) :
			GafferUSDUI.MaterialXLibrary.relinkFile( library, row2 )

	def testFilesWidget( self ) :

		script = Gaffer.ScriptNode()
		script["library"] = GafferUSDUI.MaterialXLibrary.create()
		library = script["library"]
		fileName = self.__mtlxFile( "library.mtlx", look = False )

		with GafferUI.Window() as window :
			widget = GafferUSDUI.MaterialXLibrary._FilesWidget( library )
		window.setVisible( True )
		self.waitForIdle( 1000 )
		self.assertEqual( widget._statuses(), {} )

		rows = GafferUSDUI.MaterialXLibrary.addFiles( library, [ fileName ] )
		self.waitForIdle( 1000 )
		self.assertEqual( widget._statuses(), { rows[0].getName() : "" } )

		self.__mtlxFile( "library.mtlx", red = "0, 0, 1", look = False )
		rows[0]["enabled"].setValue( False )
		self.waitForIdle( 1000 )
		self.assertIn( "changed on disk", widget._statuses()[rows[0].getName()] )

	def testExportMaterials( self ) :

		# An asset with a MaterialX material of its own, which isn't the
		# library's and mustn't be exported.
		script = Gaffer.ScriptNode()
		script["asset"] = GafferUSDUI.MaterialXLibrary.create()
		script["asset"]["name"].setValue( "assetLooks" )
		script["asset"]["MaterialXContainer"]["name"].setValue( "assetMaterial" )

		script["library"] = GafferUSDUI.MaterialXLibrary.create()
		library = script["library"]
		library["in"].setInput( script["asset"]["out"] )
		library["MaterialXContainer"]["name"].setValue( "gold" )
		mtlxFile = self.__mtlxFile( "files/library.mtlx", look = False )
		( self.temporaryDirectory() / "files" / "texture.png" ).touch()
		GafferUSDUI.MaterialXLibrary.addFiles( library, [ mtlxFile ] )

		fileName = ( self.temporaryDirectory() / "export" / "library.mtlx" ).as_posix()
		with IECore.CapturingMessageHandler() as mh :
			written = GafferUSDUI.MaterialXLibrary.exportMaterials( library, fileName )
		self.assertEqual( [ m.message for m in mh.messages ], [] )
		self.assertEqual( written, [ fileName ] )
		self.assertEqual( Gaffer.Metadata.value( library, "materialXLibrary:exportFileName" ), fileName )

		document = MaterialX.createDocument()
		MaterialX.readFromXmlFile( document, fileName )
		self.assertEqual( sorted( m.getName() for m in document.getMaterialNodes() ), [ "gold", "green", "red" ] )
		# The texture of the loaded file, relative to the exported file.
		image = document.getNodeGraph( "NG_red" ).getNode( "tex" )
		self.assertEqual( image.getInput( "file" ).getValueString(), "../files/texture.png" )

		# A file per material.
		written = GafferUSDUI.MaterialXLibrary.exportMaterials( library, str( self.temporaryDirectory() / "perMaterial" / "${material}.mtlx" ) )
		self.assertEqual(
			[ os.path.basename( f ) for f in written ],
			[ "gold.mtlx", "green.mtlx", "red.mtlx" ]
		)

		# An empty library.
		script["empty"] = GafferUSDUI.MaterialXLibrary.create( starter = False )
		with self.assertRaisesRegex( RuntimeError, "no materials" ) :
			GafferUSDUI.MaterialXLibrary.exportMaterials( script["empty"], fileName )

	def testExportButton( self ) :

		script = Gaffer.ScriptNode()
		script["library"] = GafferUSDUI.MaterialXLibrary.create()
		script["box"] = Gaffer.Box()

		# Last in the library's Settings, and on no other Box. The library
		# hides the Node Editor's plug creator, which other Boxes keep.
		order = GafferUI.PlugLayout.layoutOrder( script["library"], includeCustomWidgets = True, section = "Settings" )
		self.assertEqual( order[-1], "exportMaterials" )
		self.assertNotIn( "addButton", order )
		boxOrder = GafferUI.PlugLayout.layoutOrder( script["box"], includeCustomWidgets = True, section = "Settings" )
		self.assertNotIn( "exportMaterials", boxOrder )
		self.assertIn( "addButton", boxOrder )

		script["container"] = GafferUSDUI.MaterialXLibrary.createContainer()
		self.assertNotIn( "addButton", GafferUI.PlugLayout.layoutOrder( script["container"], includeCustomWidgets = True ) )

		with GafferUI.Window() as window :
			widget = GafferUSDUI.MaterialXLibrary._ExportWidget( script["library"] )
		window.setVisible( True )
		self.waitForIdle( 1000 )

		from Qt import QtWidgets
		buttons = [ b.text() for b in widget._qtWidget().findChildren( QtWidgets.QPushButton ) ]
		self.assertEqual( buttons, [ "Export Materials..." ] )

if __name__ == "__main__":
	unittest.main()
