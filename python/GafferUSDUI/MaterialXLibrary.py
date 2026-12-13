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

import Gaffer

## Creates an editable Box for defining a USD-style material library : a Scope
# location (`name`, under `parent`) holding a Material location per material
# built inside the Box. Each material is a Group named after the material, with
# a ShaderAssignment of its shader network, connected to the `Library` Group.
# Written to USD, the locations become `Scope` and `Material` prims, and
# GafferUSD.MaterialXAssign assigns from them.
#
# The Box is loaded from `startup/gui/materialXLibrary.gfr`, which can be edited
# in Gaffer : open it, change the Box and save it with the same name.
def create( name = "MaterialXLibrary" ) :

	script = Gaffer.ScriptNode()
	script.executeFile( templateFileName(), parent = script, continueOnError = False )
	box = script["MaterialXLibrary"]
	script.removeChild( box )
	box.setName( name )
	return box

def templateFileName() :

	return os.path.join( os.environ["GAFFER_ROOT"], "startup", "gui", "materialXLibrary.gfr" )
