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

# Add standard MoonRay outputs. This is loaded by GafferMoonRay itself, so MoonRay is available.

# Light path expressions are in MoonRay's syntax : events R(eflection),
# T(ransmission), V(olume), L(ight), O (emission), B(ackground), and
# scattering D(iffuse), G(lossy), S (mirror) and s (straight). `Light_Group`
# is a template : it collects the light reaching the camera from the lights
# whose `moonray:label` parameter is `lightgroup`. Set the same label on a
# group of lights (with a ShaderTweaks on their `light` shader, for instance)
# and rename it in the LPE.
#
# Data outputs are named as MoonRay names them : `P`, `N` and the material
# `normal` are in camera space, `Wp` is the world position. Material outputs
# (`shader:`) select lobes by category : D(iffuse), G(lossy), M(irror), and by
# side : R(eflection, diffuse included), T(ransmission). Without a selector
# they sum all lobes, so `Color` may exceed 1. `PBR_Validity` is a diagnostic :
# green is in DWA's physically plausible ranges, red is not.
moonRayOutputs = [
	# Light paths
	( "Diffuse", "diffuse", "lpe C<RD>.*[LO]" ),
	( "Diffuse_Direct", "diffuseDirect", "lpe C<RD>[LO]" ),
	( "Diffuse_Indirect", "diffuseIndirect", "lpe C<RD>.+[LO]" ),
	( "Specular", "specular", "lpe C<R[GS]>.*[LO]" ),
	( "Specular_Direct", "specularDirect", "lpe C<R[GS]>[LO]" ),
	( "Specular_Indirect", "specularIndirect", "lpe C<R[GS]>.+[LO]" ),
	( "Transmission", "transmission", "lpe C<T.>.*[LO]" ),
	( "Transmission_Direct", "transmissionDirect", "lpe C<T.>[LO]" ),
	( "Transmission_Indirect", "transmissionIndirect", "lpe C<T.>.+[LO]" ),
	( "Emission", "emission", "lpe C[LO]" ),
	( "Light_Group", "lightGroup", "lpe C.*<L.'lightgroup'>" ),
	# Material
	( "Albedo", "albedo", "color shader:albedo" ),
	( "Color", "color", "color shader:color" ),
	( "Diffuse_Color", "diffuseColor", "color shader:D.color" ),
	( "Glossy_Color", "glossyColor", "color shader:G.color" ),
	( "Transmission_Color", "transmissionColor", "color shader:T.color" ),
	( "Roughness", "roughness", "uv shader:roughness" ),
	( "Shading_Normal", "shadingNormal", "vector shader:normal" ),
	( "Material_Emission", "materialEmission", "color shader:emission" ),
	( "Fresnel_Color", "fresnelColor", "color shader:fresnel.color" ),
	( "Subsurface_Radius", "subsurfaceRadius", "color shader:SS.radius" ),
	( "Matte", "matte", "float shader:matte" ),
	( "PBR_Validity", "pbrValidity", "color shader:pbr_validity" ),
	# Geometry
	( "Depth", "depth", "float depth" ),
	( "Normal_Camera", "normalCamera", "normal N" ),
	( "Normal_Geometric", "normalGeometric", "normal Ng" ),
	( "Position_Camera", "positionCamera", "point P" ),
	( "Position_World", "positionWorld", "point Wp" ),
	( "UV", "uv", "uv St" ),
	( "Motion_Vector", "motionVector", "uv motionvec" ),
	# Render
	( "Alpha", "alpha", "float alpha" ),
	( "Sample_Count", "sampleCount", "float weight" ),
	( "Heat_Map", "heatMap", "float heat_map" ),
	( "Wireframe", "wireframe", "float wireframe" ),
]

for label, name, data in moonRayOutputs :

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
