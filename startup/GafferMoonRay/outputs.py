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

import IECore
import IECoreScene

import GafferScene

# Add standard MoonRay outputs.

with IECore.IgnoredExceptions( ImportError ) :

	# If MoonRay isn't available for any reason, this will fail
	# and we won't add any unnecessary output definitions.
	import GafferMoonRay

	# Light path expressions are in MoonRay's syntax : events R(eflection),
	# T(ransmission), V(olume), L(ight), O (emission), B(ackground), and
	# scattering D(iffuse), G(lossy), S (mirror) and s (straight).
	# Data outputs are named as MoonRay names them : `P` and `N` are in
	# camera space, `Wp` is the world position.
	moonRayOutputs = [
		( "Diffuse", "lpe C<RD>.*[LO]" ),
		( "Diffuse_Direct", "lpe C<RD>[LO]" ),
		( "Diffuse_Indirect", "lpe C<RD>.+[LO]" ),
		( "Specular", "lpe C<R[GS]>.*[LO]" ),
		( "Specular_Direct", "lpe C<R[GS]>[LO]" ),
		( "Specular_Indirect", "lpe C<R[GS]>.+[LO]" ),
		( "Transmission", "lpe C<T.>.*[LO]" ),
		( "Emission", "lpe C[LO]" ),
		( "Albedo", "color shader:albedo" ),
		( "Normal_Camera", "normal N" ),
		( "Position_Camera", "point P" ),
		( "Position_World", "point Wp" ),
		( "UV", "uv St" ),
		( "Motion_Vector", "uv motionvec" ),
		( "Wireframe", "float wireframe" ),
	]

	for label, data in moonRayOutputs :

		name = "uv" if label == "UV" else label[0].lower() + label[1:].replace( "_", "" )

		GafferScene.Outputs.registerOutput(
			"Interactive/MoonRay/" + label,
			IECoreScene.Output(
				name,
				"ieDisplay",
				data,
				{
					"driverType" : "ClientDisplayDriver",
					"displayHost" : "localhost",
					"displayPort" : "${image:catalogue:port}",
					"remoteDisplayType" : "GafferScene::GafferDisplayDriver",
					"quantize" : IECore.IntVectorData( [ 0, 0, 0, 0 ] ),
					"layerName" : name,
				}
			)
		)

		GafferScene.Outputs.registerOutput(
			"Batch/MoonRay/" + label,
			IECoreScene.Output(
				"${project:rootDirectory}/renders/${script:name}/${renderPass}/%s/%s.####.exr" % ( name, name ),
				"exr",
				data,
				{
					"quantize" : IECore.IntVectorData( [ 0, 0, 0, 0 ] ),
					"layerName" : name,
				}
			)
		)

	# Cryptomatte is batch only : MoonRay doesn't send it to Gaffer's Viewer.
	GafferScene.Outputs.registerOutput(
		"Batch/MoonRay/Cryptomatte_Object",
		IECoreScene.Output(
			"${project:rootDirectory}/renders/${script:name}/${renderPass}/cryptomatte/cryptomatte.####.exr",
			"exr",
			"cryptomatte object",
			{}
		)
	)

# Add standard RenderMan outputs.
