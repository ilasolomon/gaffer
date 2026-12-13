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


import Gaffer
import GafferUSD

Gaffer.Metadata.registerNode(

	GafferUSD.EditMaterial,

	"description",
	"""
	Edits the MaterialX shading network of a material location, such
	as a USD Material prim read by SceneReader. "Load from Upstream"
	rebuilds the network inside this node as MaterialX shader nodes,
	which can then be edited like any others : enter the node to change
	values, connections, or add and delete nodes. The edited network is
	assigned back to the material location, and to the locations bound
	to it.

	The network is a snapshot : later changes upstream are ignored until
	"Load from Upstream" is used again, which discards the edits. The
	bound locations are part of the snapshot too.
	""",

	"icon", "boxNode.png",

	# Hide the plug creators that Box adds around the node. Users can turn
	# them back on in the UI Editor ("Plug Creators").
	"noduleLayout:customGadget:addButtonTop:visible", False,
	"noduleLayout:customGadget:addButtonBottom:visible", False,
	"noduleLayout:customGadget:addButtonLeft:visible", False,
	"noduleLayout:customGadget:addButtonRight:visible", False,

	plugs = {

		"*" : {

			"deletable" : False,
			"renameable" : False,

		},

		"in" : {

			"description" :
			"""
			The input scene.
			""",

		},

		"out" : {

			"description" :
			"""
			The input scene, with the edited material.
			""",

		},

		"location" : {

			"description" :
			"""
			The material location to edit. It must be written to USD as a
			`Material` prim (its `usd:schemaType` attribute is "Material"),
			and have MaterialX shaders : `mtlx:surface`, `mtlx:displacement`
			or `mtlx:volume`. Changing it has no effect until "Load from
			Upstream" is used.
			""",

			"plugValueWidget:type" : "GafferSceneUI.ScenePathPlugValueWidget",
			"scenePathPlugValueWidget:scene" : "in",
			"nodule:type" : "",

		},

		"loadFromUpstream" : {

			"description" :
			"""
			Replaces the nodes inside with the networks at `location` in
			the input scene, and finds the locations bound to it. Edits
			made since the last load are lost, but can be undone.
			""",

			"label" : "Load from Upstream",
			"plugValueWidget:type" : "GafferUI.ButtonPlugValueWidget",
			"buttonPlugValueWidget:clicked" : "plug.node().loadFromUpstream()",
			"layout:label" : "",
			"nodule:type" : "",

		},

	}

)
