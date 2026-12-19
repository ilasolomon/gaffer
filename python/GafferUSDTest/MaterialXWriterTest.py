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
import unittest

import imath

import IECore

import Gaffer
import GafferTest
import GafferScene
import GafferSceneTest
import GafferUSD

import MaterialX

class MaterialXWriterTest( GafferSceneTest.SceneTestCase ) :

	def __material( self, script, name, color, texture = None ) :

		# A location typed Material at `/mtl/<name>`, with a standard_surface,
		# optionally reading `texture` through an image node.

		script[name + "Surface"] = GafferUSD.USDShader()
		script[name + "Surface"].loadShader( "ND_standard_surface_surfaceshader" )
		script[name + "Surface"]["parameters"]["base_color"].setValue( color )
		script[name + "Surface"]["parameters"]["specular_roughness"].setValue( 0.25 )
		if texture :
			script[name + "Image"] = GafferUSD.USDShader()
			script[name + "Image"].loadShader( "ND_image_color3" )
			script[name + "Image"]["parameters"]["file"].setValue( texture )
			script[name + "Surface"]["parameters"]["base_color"].setInput( script[name + "Image"]["out"]["out"] )

		script[name] = GafferScene.Group()
		script[name]["name"].setValue( name )
		script[name + "Filter"] = GafferScene.PathFilter()
		script[name + "Filter"]["paths"].setValue( IECore.StringVectorData( [ "/" + name ] ) )
		script[name + "Assign"] = GafferScene.ShaderAssignment()
		script[name + "Assign"]["in"].setInput( script[name]["out"] )
		script[name + "Assign"]["filter"].setInput( script[name + "Filter"]["out"] )
		script[name + "Assign"]["shader"].setInput( script[name + "Surface"]["out"]["out"] )
		script[name + "Type"] = GafferScene.CustomAttributes()
		script[name + "Type"]["in"].setInput( script[name + "Assign"]["out"] )
		script[name + "Type"]["filter"].setInput( script[name + "Filter"]["out"] )
		script[name + "Type"]["attributes"].addChild( Gaffer.NameValuePlug( "usd:schemaType", "Material" ) )
		return script[name + "Type"]["out"]

	def __scene( self, texture = None ) :

		# `/mtl/gold` and `/mtl/rock`, and `/plane` bound to `/mtl/gold`.

		script = Gaffer.ScriptNode()
		script["mtl"] = GafferScene.Group()
		script["mtl"]["name"].setValue( "mtl" )
		script["mtl"]["in"][0].setInput( self.__material( script, "gold", imath.Color3f( 1, 0.8, 0.4 ) ) )
		script["mtl"]["in"][1].setInput( self.__material( script, "rock", imath.Color3f( 0.2 ), texture = texture ) )

		script["plane"] = GafferScene.Plane()
		script["parent"] = GafferScene.Parent()
		script["parent"]["in"].setInput( script["plane"]["out"] )
		script["parent"]["parent"].setValue( "/" )
		script["parent"]["children"][0].setInput( script["mtl"]["out"] )

		script["planeFilter"] = GafferScene.PathFilter()
		script["planeFilter"]["paths"].setValue( IECore.StringVectorData( [ "/plane" ] ) )
		script["binding"] = GafferScene.CustomAttributes()
		script["binding"]["in"].setInput( script["parent"]["out"] )
		script["binding"]["filter"].setInput( script["planeFilter"]["out"] )
		script["binding"]["attributes"].addChild( Gaffer.NameValuePlug( "usd:material:binding", "/mtl/gold" ) )

		script["writer"] = GafferUSD.MaterialXWriter()
		script["writer"]["in"].setInput( script["binding"]["out"] )
		return script

	def __read( self, fileName ) :

		document = MaterialX.createDocument()
		MaterialX.readFromXmlFile( document, str( fileName ) )
		return document

	def __validate( self, document ) :

		check = MaterialX.createDocument()
		check.copyContentFrom( document )
		check.importLibrary( sys.modules["GafferUSD.MaterialXWriter"]._libraries() )
		valid, problems = check.validate()
		self.assertTrue( valid, problems )

	def test( self ) :

		script = self.__scene( texture = ( self.temporaryDirectory() / "textures" / "rock.exr" ).as_posix() )
		fileName = self.temporaryDirectory() / "looks" / "library.mtlx"
		script["writer"]["fileName"].setValue( fileName )

		with IECore.CapturingMessageHandler() as mh :
			script["writer"]["task"].execute()
		self.assertEqual( [ m.message for m in mh.messages ], [] )

		document = self.__read( fileName )
		self.__validate( document )
		self.assertEqual( document.getColorSpace(), "lin_rec709" )
		self.assertEqual( sorted( m.getName() for m in document.getMaterialNodes() ), [ "gold", "rock" ] )

		gold = document.getNode( "gold" )
		self.assertEqual( gold.getCategory(), "surfacematerial" )
		self.assertEqual( gold.getInput( "surfaceshader" ).getNodeName(), "gold_goldSurface" )

		# Only the inputs that differ from the defaults.
		surface = document.getNode( "gold_goldSurface" )
		self.assertEqual( surface.getCategory(), "standard_surface" )
		self.assertEqual( surface.getNodeDefString(), "ND_standard_surface_surfaceshader" )
		self.assertEqual( sorted( i.getName() for i in surface.getInputs() ), [ "base_color", "specular_roughness" ] )
		self.assertEqual( surface.getInput( "base_color" ).getValueString(), "1, 0.8, 0.4" )
		self.assertEqual( surface.getInput( "specular_roughness" ).getValueString(), "0.25" )
		self.assertIsNone( document.getNodeGraph( "NG_gold" ) )

		# The image in the nodegraph, with a path relative to the file, and its
		# `texcoord` left to the geometry.
		graph = document.getNodeGraph( "NG_rock" )
		image = graph.getNode( "rockImage" )
		self.assertEqual( image.getCategory(), "image" )
		self.assertEqual( [ i.getName() for i in image.getInputs() ], [ "file" ] )
		self.assertEqual( image.getInput( "file" ).getValueString(), "../textures/rock.exr" )
		output = graph.getOutputs()[0]
		self.assertEqual( output.getNodeName(), "rockImage" )
		baseColor = document.getNode( "rock_rockSurface" ).getInput( "base_color" )
		self.assertEqual( baseColor.getNodeGraphString(), "NG_rock" )
		self.assertEqual( baseColor.getOutputString(), output.getName() )
		self.assertFalse( baseColor.hasValueString() )

		# No looks by default.
		self.assertEqual( document.getLooks(), [] )

	def testRoundTrip( self ) :

		script = self.__scene( texture = ( self.temporaryDirectory() / "rock.exr" ).as_posix() )
		fileName = self.temporaryDirectory() / "library.mtlx"
		script["writer"]["fileName"].setValue( fileName )
		script["writer"]["task"].execute()

		# Read back, the networks are the same, but for the inputs at their
		# defaults, which aren't written.
		script["reader"] = GafferScene.SceneReader()
		script["reader"]["fileName"].setValue( fileName )
		for name in ( "gold", "rock" ) :
			original = script["writer"]["in"].attributes( "/mtl/" + name )["mtlx:surface"]
			read = script["reader"]["out"].attributes( "/MaterialX/Materials/" + name )["mtlx:surface"]
			self.assertEqual( len( read.shaders() ), len( original.shaders() ) )
			for handle, shader in read.shaders().items() :
				originalShader = original.getShader( handle.rpartition( "/" )[2].replace( name + "_", "", 1 ) )
				self.assertEqual( shader.name, originalShader.name )
				for parameter, value in shader.parameters.items() :
					if parameter == "file" :
						continue
					self.assertEqual( value, originalShader.parameters[parameter], parameter )
			self.assertEqual( len( read.inputConnections( read.getOutput().shader ) ), len( original.inputConnections( original.getOutput().shader ) ) )

		# Writing what was read gives the same document.
		script["writer2"] = GafferUSD.MaterialXWriter()
		script["writer2"]["in"].setInput( script["reader"]["out"] )
		script["writer2"]["fileName"].setValue( self.temporaryDirectory() / "library2.mtlx" )
		script["writer2"]["task"].execute()
		self.__validate( self.__read( self.temporaryDirectory() / "library2.mtlx" ) )
		self.assertEqual(
			sorted( m.getName() for m in self.__read( self.temporaryDirectory() / "library2.mtlx" ).getMaterialNodes() ),
			[ "gold", "rock" ]
		)

	def testFilePerMaterial( self ) :

		script = self.__scene()
		script["writer"]["fileName"].setValue( self.temporaryDirectory() / "${material}.mtlx" )
		script["writer"]["task"].execute()

		for name in ( "gold", "rock" ) :
			document = self.__read( self.temporaryDirectory() / ( name + ".mtlx" ) )
			self.assertEqual( [ m.getName() for m in document.getMaterialNodes() ], [ name ] )

	def testAbsoluteTextures( self ) :

		texture = ( self.temporaryDirectory() / "textures" / "rock.exr" ).as_posix()
		script = self.__scene( texture = texture )
		script["writer"]["fileName"].setValue( self.temporaryDirectory() / "library.mtlx" )
		script["writer"]["textures"].setValue( GafferUSD.MaterialXWriter.TextureMode.Absolute )
		script["writer"]["task"].execute()

		image = self.__read( self.temporaryDirectory() / "library.mtlx" ).getNodeGraph( "NG_rock" ).getNode( "rockImage" )
		self.assertEqual( image.getInput( "file" ).getValueString(), texture )

	def testLooks( self ) :

		script = self.__scene()
		script["writer"]["fileName"].setValue( self.temporaryDirectory() / "library.mtlx" )
		script["writer"]["includeLooks"].setValue( True )
		script["writer"]["task"].execute()

		document = self.__read( self.temporaryDirectory() / "library.mtlx" )
		self.__validate( document )
		looks = document.getLooks()
		self.assertEqual( [ l.getName() for l in looks ], [ "default" ] )
		assigns = looks[0].getMaterialAssigns()
		self.assertEqual( len( assigns ), 1 )
		self.assertEqual( assigns[0].getMaterial(), "gold" )
		self.assertEqual( assigns[0].getGeom(), "/plane" )

	def testFilter( self ) :

		script = self.__scene()
		script["filter"] = GafferScene.PathFilter()
		script["filter"]["paths"].setValue( IECore.StringVectorData( [ "/mtl/rock" ] ) )
		script["writer"]["filter"].setInput( script["filter"]["out"] )
		script["writer"]["fileName"].setValue( self.temporaryDirectory() / "library.mtlx" )
		script["writer"]["task"].execute()

		document = self.__read( self.temporaryDirectory() / "library.mtlx" )
		self.assertEqual( [ m.getName() for m in document.getMaterialNodes() ], [ "rock" ] )

	def testSkipsOtherShaders( self ) :

		script = self.__scene()
		script["preview"] = GafferUSD.USDShader()
		script["preview"].loadShader( "UsdPreviewSurface" )
		script["previewFilter"] = GafferScene.PathFilter()
		script["previewFilter"]["paths"].setValue( IECore.StringVectorData( [ "/mtl/gold" ] ) )
		script["previewAssign"] = GafferScene.ShaderAssignment()
		script["previewAssign"]["in"].setInput( script["binding"]["out"] )
		script["previewAssign"]["filter"].setInput( script["previewFilter"]["out"] )
		script["previewAssign"]["shader"].setInput( script["preview"]["out"]["surface"] )
		script["delete"] = GafferScene.DeleteAttributes()
		script["delete"]["in"].setInput( script["previewAssign"]["out"] )
		script["delete"]["filter"].setInput( script["previewFilter"]["out"] )
		script["delete"]["names"].setValue( "mtlx:surface" )
		script["writer"]["in"].setInput( script["delete"]["out"] )
		script["writer"]["fileName"].setValue( self.temporaryDirectory() / "library.mtlx" )

		with IECore.CapturingMessageHandler() as mh :
			script["writer"]["task"].execute()

		self.assertEqual( len( mh.messages ), 1 )
		self.assertEqual( mh.messages[0].level, IECore.Msg.Level.Warning )
		self.assertIn( 'Skipping "/mtl/gold"', mh.messages[0].message )

		document = self.__read( self.temporaryDirectory() / "library.mtlx" )
		self.assertEqual( [ m.getName() for m in document.getMaterialNodes() ], [ "rock" ] )

	def testNameClash( self ) :

		script = self.__scene()
		script["other"] = GafferScene.Group()
		script["other"]["name"].setValue( "other" )
		script["other"]["in"][0].setInput( script["goldType"]["out"] )
		script["parent"]["children"][1].setInput( script["other"]["out"] )
		script["writer"]["fileName"].setValue( self.temporaryDirectory() / "library.mtlx" )

		with IECore.CapturingMessageHandler() as mh :
			script["writer"]["task"].execute()
		self.assertEqual( len( mh.messages ), 1 )
		self.assertIn( "is named like another", mh.messages[0].message )

		document = self.__read( self.temporaryDirectory() / "library.mtlx" )
		self.__validate( document )
		self.assertEqual( sorted( m.getName() for m in document.getMaterialNodes() ), [ "gold", "gold1", "rock" ] )

	def testHash( self ) :

		script = self.__scene()
		writer = script["writer"]
		self.assertEqual( writer["task"].hash(), IECore.MurmurHash() )

		writer["fileName"].setValue( "/tmp/a.mtlx" )
		h = writer["task"].hash()
		self.assertNotEqual( h, IECore.MurmurHash() )
		writer["includeLooks"].setValue( True )
		self.assertNotEqual( writer["task"].hash(), h )

	def testSerialisation( self ) :

		script = Gaffer.ScriptNode()
		script["writer"] = GafferUSD.MaterialXWriter()
		script["writer"]["fileName"].setValue( "/tmp/${material}.mtlx" )
		script["writer"]["textures"].setValue( GafferUSD.MaterialXWriter.TextureMode.Absolute )

		script2 = Gaffer.ScriptNode()
		script2.execute( script.serialise() )
		self.assertIsInstance( script2["writer"], GafferUSD.MaterialXWriter )
		self.assertEqual( script2["writer"]["fileName"].getValue(), "/tmp/${material}.mtlx" )
		self.assertEqual( script2["writer"]["textures"].getValue(), GafferUSD.MaterialXWriter.TextureMode.Absolute )

if __name__ == "__main__":
	unittest.main()
