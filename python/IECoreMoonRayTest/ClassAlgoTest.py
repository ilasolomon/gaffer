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

import IECore

import GafferTest

import IECoreMoonRay

class ClassAlgoTest( GafferTest.TestCase ) :

	def testDsoPath( self ) :

		self.assertTrue( os.path.isdir( IECoreMoonRay.ClassAlgo.dsoPath() ) )

	def testClassNames( self ) :

		names = IECoreMoonRay.ClassAlgo.classNames()
		for name in [ "DwaBaseMaterial", "ImageMap", "RectLight", "RdlMeshGeometry", "PerspectiveCamera" ] :
			self.assertIn( name, names )
		self.assertEqual( list( names ), sorted( names ) )

	def testClassExists( self ) :

		self.assertTrue( IECoreMoonRay.ClassAlgo.classExists( "DwaBaseMaterial" ) )
		self.assertTrue( IECoreMoonRay.ClassAlgo.classExists( "SceneVariables" ) )
		self.assertFalse( IECoreMoonRay.ClassAlgo.classExists( "NotAClass" ) )

	def testDescribe( self ) :

		d = IECoreMoonRay.ClassAlgo.describe( "DwaBaseMaterial" )
		self.assertIn( "Material", d["interfaces"] )
		self.assertIn( "albedo", d["attributeNames"] )

		albedo = d["attributes"]["albedo"]
		self.assertEqual( albedo["type"], IECore.StringData( "Rgb" ) )
		self.assertIsInstance( albedo["defaultValue"], IECore.Color3fData )
		self.assertTrue( albedo["bindable"].value )

		d = IECoreMoonRay.ClassAlgo.describe( "RdlCurveGeometry" )
		curveType = d["attributes"]["curve_type"]
		self.assertEqual( list( curveType["enumNames"] ), [ "linear", "bezier", "bspline" ] )
		self.assertEqual( list( curveType["enumValues"] ), [ 0, 1, 2 ] )

		self.assertIn( "Light", IECoreMoonRay.ClassAlgo.describe( "RectLight" )["interfaces"] )
		self.assertIn( "Map", IECoreMoonRay.ClassAlgo.describe( "ImageMap" )["interfaces"] )

		with self.assertRaisesRegex( Exception, "not found" ) :
			IECoreMoonRay.ClassAlgo.describe( "NotAClass" )

if __name__ == "__main__":
	unittest.main()
