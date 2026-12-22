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
import GafferUI
import GafferUITest
import GafferUSD
import GafferUSDUI

class MaterialXAssignUITest( GafferUITest.TestCase ) :

	def __scene( self ) :

		# `/mtl/library` is a material as a MaterialX Library makes it, `/usd/Looks/plastic`
		# one as SceneReader reads a USD Material prim, `/geo/sphere` isn't one.

		s = Gaffer.ScriptNode()

		usdFile = self.temporaryDirectory() / "material.usda"
		usdFile.write_text( '#usda 1.0\ndef Scope "usd"\n{\n\tdef Scope "Looks"\n\t{\n\t\tdef Material "plastic"\n\t\t{\n\t\t}\n\t}\n}\n' )
		s["reader"] = GafferScene.SceneReader()
		s["reader"]["fileName"].setValue( usdFile )

		s["library"] = GafferScene.Group(); s["library"]["name"].setValue( "library" )
		s["mtl"] = GafferScene.Group(); s["mtl"]["name"].setValue( "mtl" )
		s["mtl"]["in"][0].setInput( s["library"]["out"] )
		s["filter"] = GafferScene.PathFilter(); s["filter"]["paths"].setValue( IECore.StringVectorData( [ "/mtl/library" ] ) )
		s["materialType"] = GafferScene.CustomAttributes()
		s["materialType"]["in"].setInput( s["mtl"]["out"] )
		s["materialType"]["filter"].setInput( s["filter"]["out"] )
		s["materialType"]["attributes"].addChild( Gaffer.NameValuePlug( "usd:schemaType", "Material" ) )

		s["sphere"] = GafferScene.Sphere()
		s["geo"] = GafferScene.Group(); s["geo"]["name"].setValue( "geo" )
		s["geo"]["in"][0].setInput( s["sphere"]["out"] )

		s["merge"] = GafferScene.MergeScenes()
		s["merge"]["in"][0].setInput( s["materialType"]["out"] )
		s["merge"]["in"][1].setInput( s["reader"]["out"] )
		s["merge"]["in"][2].setInput( s["geo"]["out"] )

		s["assign"] = GafferUSD.MaterialXAssign()
		s["assign"]["in"].setInput( s["merge"]["out"] )

		return s

	def testMaterialPathFilter( self ) :

		s = self.__scene()
		pathFilter = GafferUSDUI.MaterialPathPlugValueWidget.MaterialPathFilter()
		self.assertEqual( pathFilter.userData()["UI"]["label"].value, "Show only materials" )

		def children( path ) :
			return sorted( c[-1] for c in GafferScene.ScenePath( s["assign"]["in"], Gaffer.Context(), path, filter = pathFilter ).children() )

		# Library materials (by attribute) and USD materials (in the `__materials` set) are
		# kept, with their ancestors.
		self.assertEqual( children( "/" ), [ "mtl", "usd" ] )
		self.assertEqual( children( "/mtl" ), [ "library" ] )
		self.assertEqual( children( "/usd/Looks" ), [ "plastic" ] )

		pathFilter.setEnabled( False )
		self.assertEqual( children( "/" ), [ "geo", "mtl", "usd" ] )

	def testWidget( self ) :

		s = self.__scene()
		widget = GafferUI.PlugValueWidget.create( s["assign"]["materialSource"] )
		self.assertIsInstance( widget, GafferUSDUI.MaterialPathPlugValueWidget.MaterialPathPlugValueWidget )
		self.assertIsInstance( widget.path().getFilter(), GafferUSDUI.MaterialPathPlugValueWidget.MaterialPathFilter )

if __name__ == "__main__":
	unittest.main()
