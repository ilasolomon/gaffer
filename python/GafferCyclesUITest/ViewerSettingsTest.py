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
import pathlib
import unittest

import IECore

import Gaffer
import GafferScene
import GafferCycles
import GafferUITest

class ViewerSettingsTest( GafferUITest.TestCase ) :

	def __viewerSettings( self ) :

		# As `startup/gui/viewer.py` loads them.

		script = Gaffer.ScriptNode()
		script["fileName"].setValue( pathlib.Path( os.environ["GAFFER_ROOT"] ) / "startup" / "gui" / "cyclesViewerSettings.gfr" )
		script.load()

		script["Processor"] = GafferScene.SceneProcessor()
		script.execute( script.serialise( parent = script["ViewerSettings"] ), parent = script["Processor"] )
		script["Processor"]["BoxIn"]["__in"].setInput( script["Processor"]["in"] )
		script["Processor"]["out"].setInput( script["Processor"]["BoxOut"]["__out"] )
		for plug in Gaffer.ValuePlug.InputRange( script["Processor"] ) :
			plug.setToDefault()

		return script

	def testLighting( self ) :

		script = self.__viewerSettings()
		settings = script["Processor"]

		script["options"] = GafferCycles.CyclesOptions()
		options = script["options"]["options"]
		options["cycles:integrator:max_bounce"]["enabled"].setValue( True )
		options["cycles:integrator:max_bounce"]["value"].setValue( 9 )
		for name in ( "caustics_reflective", "caustics_refractive" ) :
			options["cycles:integrator:" + name]["enabled"].setValue( True )
			options["cycles:integrator:" + name]["value"].setValue( True )
		settings["in"].setInput( script["options"]["out"] )

		self.assertEqual( settings["lighting"].getValue(), "direct" )
		self.assertEqual( settings["maxBounces"].getValue(), -1 )

		# Direct and One Bounce limit the bounces and turn off caustics, for speed.
		# Full uses the scene's own options, so that refractive materials such as
		# glass look as they do in a final render. Max Bounces overrides the scene's
		# bounces for Full only.

		for lighting, maxBounces, expectedMaxBounce, expectedCaustics in [
			( "direct", -1, 0, False ),
			( "oneBounce", -1, 1, False ),
			( "full", -1, 9, True ),
			( "full", 4, 4, True ),
			( "direct", 4, 0, False ),
		] :
			with self.subTest( lighting = lighting, maxBounces = maxBounces ) :
				settings["lighting"].setValue( lighting )
				settings["maxBounces"].setValue( maxBounces )
				g = settings["out"].globals()
				self.assertEqual( g["option:cycles:integrator:max_bounce"].value, expectedMaxBounce )
				self.assertEqual( g["option:cycles:integrator:caustics_reflective"].value, expectedCaustics )
				self.assertEqual( g["option:cycles:integrator:caustics_refractive"].value, expectedCaustics )

if __name__ == "__main__":
	unittest.main()
