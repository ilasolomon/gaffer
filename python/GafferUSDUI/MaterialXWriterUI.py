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
import GafferUI
import GafferSceneUI
import GafferUSD

Gaffer.Metadata.registerNode(

	GafferUSD.MaterialXWriter,

	"description",
	"""
	Writes the MaterialX materials of the scene to `.mtlx` files. Each Material
	location becomes a `surfacematerial` named after it, with its shaders at
	the top of the document and the nodes feeding them in a `nodegraph`
	(`NG_<material>`). Only inputs that differ from the MaterialX node
	definitions are written. Materials with other shaders, such as
	UsdPreviewSurface, are skipped with a warning, and each document is
	checked with MaterialX's validation.
	""",

	plugs = {

		"in" : [

			"description",
			"""
			The scene holding the materials, such as a MaterialX Library's
			output.
			""",

			"nodule:type", "GafferUI::StandardNodule",

		],

		"filter" : [

			"description",
			"""
			The Material locations to write. Unconnected, every location of
			type Material is written.
			""",

			"plugValueWidget:type", "GafferSceneUI.FilterPlugValueWidget",
			"nodule:type", "GafferUI::StandardNodule",
			"noduleLayout:section", "right",
			"layout:section", "Filter",
			"layout:index", -3, # After the settings, as for FilteredSceneProcessors.

		],

		"fileName" : [

			"description",
			"""
			The `.mtlx` file to write. All the materials go in this file, unless
			it contains `${material}` : then each material gets its own file,
			such as `/looks/${material}.mtlx` making `/looks/gold.mtlx`.
			""",

			"layout:section", "Settings",
			"plugValueWidget:type", "GafferUI.FileSystemPathPlugValueWidget",
			"path:leaf", True,
			"path:bookmarks", "materialX",
			"fileSystemPath:extensions", "mtlx",
			"fileSystemPath:extensionsLabel", "Show only MaterialX files",

		],

		"textures" : [

			"description",
			"""
			How texture (`filename`) paths are written. Relative paths are
			relative to the `.mtlx` file, so the files can be moved together.
			Absolute paths keep pointing at the same files wherever the
			`.mtlx` file goes.
			""",

			"layout:section", "Settings",
			"preset:Relative", GafferUSD.MaterialXWriter.TextureMode.Relative,
			"preset:Absolute", GafferUSD.MaterialXWriter.TextureMode.Absolute,
			"plugValueWidget:type", "GafferUI.PresetsPlugValueWidget",

		],

		"includeLooks" : [

			"description",
			"""
			Also writes a `look` named `default`, with a `materialassign` for
			each location bound to a written material (by its
			`usd:material:binding`), using the location as the `geom`.
			""",

			"label", "Include Looks",
			"layout:section", "Settings",

		],

		"out" : [

			"description",
			"""
			A direct pass-through of the input scene.
			""",

		],

	}

)
