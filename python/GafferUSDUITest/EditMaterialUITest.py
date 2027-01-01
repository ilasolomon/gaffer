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


import time
import unittest

import imath

import IECore

import Gaffer
import GafferScene
import GafferUI
import GafferUITest
import GafferUSD
import GafferUSDUI

class EditMaterialUITest( GafferUITest.TestCase ) :

	def testPlugCreatorsHidden( self ) :

		# The plug creators Box adds around the node are hidden, but can be
		# turned on per node, as the UI Editor does.

		node = GafferUSD.EditMaterial()

		def visible( side ) :
			gadget = GafferUI.NoduleLayout( node, side.lower() ).customGadget( "addButton" + side )
			return gadget is not None and gadget.getVisible()

		for side in ( "Top", "Bottom", "Left", "Right" ) :
			self.assertFalse( visible( side ), side )

		Gaffer.Metadata.registerValue( node, "noduleLayout:customGadget:addButtonLeft:visible", True )
		self.assertTrue( visible( "Left" ) )

	def testNodeEditorPlugCreatorHidden( self ) :

		# Box's Node Editor plug creator (the `+` in the Settings tab) is hidden too.

		for node in ( GafferUSD.EditMaterial(), GafferUSD.EditMaterials() ) :
			self.assertEqual( Gaffer.Metadata.value( node, "layout:customWidget:addButton:widgetType" ), "", type( node ).__name__ )

		self.assertEqual( Gaffer.Metadata.value( Gaffer.Box(), "layout:customWidget:addButton:widgetType" ), "GafferUI.PlugCreationWidget" )

	def testUpstreamChangedWidget( self ) :

		fileName = self.temporaryDirectory() / "material.usda"
		with open( fileName, "w" ) as f :
			f.write( """#usda 1.0
def Material "red"
{
	token outputs:mtlx:surface.connect = </red/unlit.outputs:out>
	def Shader "unlit"
	{
		uniform token info:id = "ND_surface_unlit"
		token outputs:out
	}
}
""" )

		script = Gaffer.ScriptNode()
		script["reader"] = GafferScene.SceneReader()
		script["reader"]["fileName"].setValue( fileName )
		script["filter"] = GafferScene.PathFilter()
		script["filter"]["paths"].setValue( IECore.StringVectorData( [ "/red" ] ) )
		script["tweaks"] = GafferScene.ShaderTweaks()
		script["tweaks"]["in"].setInput( script["reader"]["out"] )
		script["tweaks"]["filter"].setInput( script["filter"]["out"] )
		script["tweaks"]["shader"].setValue( "mtlx:surface" )
		script["tweaks"]["tweaks"].addChild( Gaffer.TweakPlug( "unlit.emission", 0.5, mode = Gaffer.TweakPlug.Mode.Create ) )
		script["tweaks"]["enabled"].setValue( False )
		script["edit"] = GafferUSD.EditMaterial()
		script["edit"]["in"].setInput( script["tweaks"]["out"] )
		script["edit"]["location"].setValue( "/red" )
		script["edit"].loadFromUpstream()

		with GafferUI.Window() as window :
			widget = GafferUSDUI.EditMaterialUI._UpstreamChangedWidget( script["edit"] )
		window.setVisible( True )

		def waitForText( expected ) :
			deadline = time.time() + 5
			while time.time() < deadline :
				self.waitForIdle( 100 )
				if expected( widget.text() ) :
					return
			self.fail( "Unexpected text : {}".format( widget.text() ) )

		waitForText( lambda t : t == "" )
		script["tweaks"]["enabled"].setValue( True )
		waitForText( lambda t : t.startswith( "Changed upstream since loaded" ) )
		script["edit"].loadFromUpstream()
		waitForText( lambda t : t == "" )

if __name__ == "__main__":
	unittest.main()
