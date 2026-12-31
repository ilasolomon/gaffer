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

def canRenderInteractively() :

	# Renders shown in Gaffer run in an Arras session, or on Windows in
	# `moonray_live`, which is beside MoonRay's `moonray`.
	if os.name == "nt" :
		moonRay = os.environ.get( "GAFFERMOONRAY_MOONRAY" )
		return bool( moonRay ) and ( pathlib.Path( moonRay ).parent / "moonray_live.exe" ).is_file()
	return bool( os.environ.get( "GAFFERMOONRAY_ARRAS_PATH" ) )

def canDenoise() :

	# Only our Windows builds may lack Open Image Denoise.
	moonRay = os.environ.get( "GAFFERMOONRAY_MOONRAY" )
	return os.name != "nt" or bool( moonRay ) and ( pathlib.Path( moonRay ).parent / "OpenImageDenoise.dll" ).is_file()

def canRenderOnGPU() :

	# Our Windows builds have the GPU's programs beside MoonRay's `bin`, when
	# they are built with OptiX. An NVIDIA driver is needed too.
	moonRay = os.environ.get( "GAFFERMOONRAY_MOONRAY" )
	return (
		os.name == "nt" and bool( moonRay ) and
		( pathlib.Path( moonRay ).parents[1] / "shaders" / "OptixGPUPrograms.ptx" ).is_file() and
		( pathlib.Path( os.environ["SystemRoot"] ) / "System32" / "nvcuda.dll" ).is_file()
	)

from .ClassAlgoTest import ClassAlgoTest
from .RendererTest import RendererTest

if __name__ == "__main__":
	import unittest
	unittest.main()
