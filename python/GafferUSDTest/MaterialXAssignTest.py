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
import GafferScene
import GafferSceneTest
import GafferUSD

class MaterialXAssignTest( GafferSceneTest.SceneTestCase ) :

	def __scene( self ) :

		# Two meshes bound to two MaterialX materials for the `full` purpose,
		# as DCCs often write them.

		fileName = self.temporaryDirectory() / "materials.usda"
		with open( fileName, "w" ) as f :
			f.write( """#usda 1.0
def Xform "geo"
{
	def Mesh "a" ( prepend apiSchemas = ["MaterialBindingAPI"] )
	{
		int[] faceVertexCounts = [4]
		int[] faceVertexIndices = [0, 1, 2, 3]
		point3f[] points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
		rel material:binding:full = </mtl/red>
	}
	def Mesh "b" ( prepend apiSchemas = ["MaterialBindingAPI"] )
	{
		int[] faceVertexCounts = [4]
		int[] faceVertexIndices = [0, 1, 2, 3]
		point3f[] points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
		rel material:binding:full = </mtl/red>
	}
}
def Scope "mtl"
{
	def Material "red"
	{
		token outputs:mtlx:surface.connect = </mtl/red/unlit.outputs:out>
		def Shader "unlit"
		{
			uniform token info:id = "ND_surface_unlit"
			color3f inputs:emission_color = (1, 0, 0)
			token outputs:out
		}
	}
	def Material "blue"
	{
		token outputs:mtlx:surface.connect = </mtl/blue/unlit.outputs:out>
		def Shader "unlit"
		{
			uniform token info:id = "ND_surface_unlit"
			color3f inputs:emission_color = (0, 0, 1)
			token outputs:out
		}
	}
}
""" )

		script = Gaffer.ScriptNode()
		script["reader"] = GafferScene.SceneReader()
		script["reader"]["fileName"].setValue( fileName )
		script["filter"] = GafferScene.PathFilter()
		script["filter"]["paths"].setValue( IECore.StringVectorData( [ "/geo/a" ] ) )
		script["assign"] = GafferUSD.MaterialXAssign()
		script["assign"]["in"].setInput( script["reader"]["out"] )
		script["assign"]["filter"].setInput( script["filter"]["out"] )
		return script

	def testPurposes( self ) :

		script = self.__scene()
		reader, assign = script["reader"], script["assign"]
		blue = reader["out"].attributes( "/mtl/blue" )["mtlx:surface"]
		red = reader["out"].attributes( "/mtl/red" )["mtlx:surface"]
		self.assertEqual( reader["out"].attributes( "/geo/a" )["mtlx:surface:full"], red )

		assign["materialSource"].setValue( "/mtl/blue" )

		assign["materialPurpose"].setValue( "full" )
		attributes = assign["out"].attributes( "/geo/a" )
		self.assertEqual( attributes["mtlx:surface:full"], blue )
		self.assertEqual( attributes["usd:material:binding:full"], IECore.StringData( "/mtl/blue" ) )
		self.assertNotIn( "mtlx:surface", attributes )

		assign["materialPurpose"].setValue( "preview" )
		attributes = assign["out"].attributes( "/geo/a" )
		self.assertEqual( attributes["mtlx:surface:preview"], blue )
		self.assertEqual( attributes["mtlx:surface:full"], red )
		self.assertEqual( attributes["usd:material:binding:preview"], IECore.StringData( "/mtl/blue" ) )

		# All purpose removes the purpose-specific shaders and bindings, which would
		# otherwise win over it.
		assign["materialPurpose"].setValue( "allPurpose" )
		attributes = assign["out"].attributes( "/geo/a" )
		self.assertEqual( attributes["mtlx:surface"], blue )
		self.assertEqual( attributes["usd:material:binding"], IECore.StringData( "/mtl/blue" ) )
		self.assertEqual( [ k for k in attributes.keys() if k.endswith( ( ":full", ":preview" ) ) ], [] )

		# Unfiltered locations are untouched.
		self.assertEqual( assign["out"].attributes( "/geo/b" ), reader["out"].attributes( "/geo/b" ) )

	def testNoMaterialOrDisabled( self ) :

		script = self.__scene()
		reader, assign = script["reader"], script["assign"]

		for purpose in ( "allPurpose", "full", "preview" ) :
			assign["materialPurpose"].setValue( purpose )
			self.assertEqual( assign["out"].attributes( "/geo/a" ), reader["out"].attributes( "/geo/a" ) )

		assign["materialSource"].setValue( "/mtl/blue" )
		assign["enabled"].setValue( False )
		self.assertScenesEqual( assign["out"], reader["out"] )

	def testUSDRoundTrip( self ) :

		# Assigning for all purposes binds the written meshes to the original material
		# prim. With `full` or `preview`, Cortex doesn't yet match purpose-specific
		# shaders to the material location when writing, and writes new materials.

		script = self.__scene()
		script["filter"]["paths"].setValue( IECore.StringVectorData( [ "/geo/*" ] ) )
		script["assign"]["materialSource"].setValue( "/mtl/blue" )
		script["assign"]["materialPurpose"].setValue( "allPurpose" )

		script["writer"] = GafferScene.SceneWriter()
		script["writer"]["in"].setInput( script["assign"]["out"] )
		script["writer"]["fileName"].setValue( self.temporaryDirectory() / "out.usda" )
		script["writer"]["task"].execute()

		from pxr import Usd, UsdShade
		stage = Usd.Stage.Open( str( script["writer"]["fileName"].getValue() ) )
		for path in ( "/geo/a", "/geo/b" ) :
			for purpose in ( UsdShade.Tokens.allPurpose, UsdShade.Tokens.full, UsdShade.Tokens.preview ) :
				with self.subTest( path = path, purpose = purpose ) :
					material, relationship = UsdShade.MaterialBindingAPI( stage.GetPrimAtPath( path ) ).ComputeBoundMaterial( purpose )
					self.assertEqual( material.GetPath(), "/mtl/blue" )

	def testMaterialFromMaterialXFile( self ) :

		# A `.mtlx` file is read directly by SceneReader, through USD's MaterialX file
		# format plugin, with its materials under `/MaterialX/Materials`. They are the
		# same networks as when the file is referenced from a USD layer, and can be
		# assigned from another scene.

		mtlxFileName = self.temporaryDirectory() / "library.mtlx"
		with open( mtlxFileName, "w" ) as f :
			f.write( """<?xml version="1.0"?>
<materialx version="1.39">
  <image name="tex" type="color3" nodedef="ND_image_color3">
    <input name="file" type="filename" value="texture.png" />
  </image>
  <standard_surface name="green_surface" type="surfaceshader" nodedef="ND_standard_surface_surfaceshader">
    <input name="base_color" type="color3" nodename="tex" />
    <input name="specular_roughness" type="float" value="0.25" />
  </standard_surface>
  <surfacematerial name="green" type="material" nodedef="ND_surfacematerial">
    <input name="surfaceshader" type="surfaceshader" nodename="green_surface" />
  </surfacematerial>
</materialx>
""" )

		usdFileName = self.temporaryDirectory() / "wrapper.usda"
		with open( usdFileName, "w" ) as f :
			f.write( """#usda 1.0
def Scope "lib" ( references = @./library.mtlx@</MaterialX> )
{
}
""" )

		script = self.__scene()
		script["mtlxReader"] = GafferScene.SceneReader()
		script["mtlxReader"]["fileName"].setValue( mtlxFileName )
		script["usdReader"] = GafferScene.SceneReader()
		script["usdReader"]["fileName"].setValue( usdFileName )

		self.assertEqual(
			script["mtlxReader"]["out"].set( "__materials" ).value,
			IECore.PathMatcher( [ "/MaterialX/Materials/green" ] )
		)
		network = script["mtlxReader"]["out"].attributes( "/MaterialX/Materials/green" )["mtlx:surface"]
		self.assertEqual( network.outputShader().name, "ND_standard_surface_surfaceshader" )
		self.assertEqual( network.outputShader().parameters["specular_roughness"], IECore.FloatData( 0.25 ) )
		self.assertEqual( network, script["usdReader"]["out"].attributes( "/lib/Materials/green" )["mtlx:surface"] )

		script["parent"] = GafferScene.Parent()
		script["parent"]["in"].setInput( script["reader"]["out"] )
		script["parent"]["parent"].setValue( "/" )
		script["parent"]["children"][0].setInput( script["mtlxReader"]["out"] )
		script["assign"]["in"].setInput( script["parent"]["out"] )
		script["assign"]["materialSource"].setValue( "/MaterialX/Materials/green" )
		script["assign"]["materialPurpose"].setValue( "allPurpose" )

		attributes = script["assign"]["out"].attributes( "/geo/a" )
		self.assertEqual( attributes["mtlx:surface"], network )
		self.assertEqual( attributes["usd:material:binding"], IECore.StringData( "/MaterialX/Materials/green" ) )

if __name__ == "__main__":
	unittest.main()
