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

import Gaffer

# Register metadata for the attributes MoonRay's Geometry classes have in
# common, which populates the MoonRayAttributes node and the AttributeEditor.
# The Renderer sets each `moonray:<name>` attribute on the rdl2 Geometry that
# has an attribute of that name.

with IECore.IgnoredExceptions( ImportError ) :

	import IECoreMoonRay
	# Import the submodule directly : these files run while `GafferScene` is first
	# imported, which may be from within `GafferMoonRay`'s own `__init__`.
	import GafferMoonRay.ClassMetadata

	classes = [ "RdlMeshGeometry", "RdlCurveGeometry", "RdlPointGeometry", "SphereGeometry" ]
	common = set( IECoreMoonRay.ClassAlgo.describe( classes[0] )["attributeNames"] )
	for c in classes[1:] :
		common &= set( IECoreMoonRay.ClassAlgo.describe( c )["attributeNames"] )

	ordered = [ n for n in IECoreMoonRay.ClassAlgo.describe( classes[0] )["attributeNames"] if n in common ]

	GafferMoonRay.ClassMetadata.registerMetadata(
		"RdlMeshGeometry", "attribute:moonray:", attributes = ordered,
		ignore = {
			# Set by the Renderer.
			"node_xform", "references",
			# Gaffer's standard `doubleSided` attribute covers this.
			"side_type",
			# Need extra plumbing.
			"contains_camera", "dicing_camera", "use_local_motion_blur", "use_local_camera_motion_blur",
		},
	)

	# Mesh tessellation.
	GafferMoonRay.ClassMetadata.registerMetadata(
		"RdlMeshGeometry", "attribute:moonray:", attributes = [ "mesh_resolution", "adaptive_error" ],
		sectionOverride = "Subdivision",
	)
