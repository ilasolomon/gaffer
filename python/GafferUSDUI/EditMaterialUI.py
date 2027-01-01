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


import imath

import Gaffer
import GafferUI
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
	# And the Node Editor's, as on the other MaterialX Boxes.
	"layout:customWidget:addButton:widgetType", "",

	"layout:customWidget:upstreamChanged:widgetType", "GafferUSDUI.EditMaterialUI._UpstreamChangedWidget",
	"layout:customWidget:upstreamChanged:index", 3,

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

## Shows a warning when the upstream material has changed since it was
# loaded, for EditMaterial and EditMaterials nodes, which have an
# `upstreamChanged()` method. Hidden otherwise.
class _UpstreamChangedWidget( GafferUI.PlugValueWidget ) :

	def __init__( self, node, **kw ) :

		# Only the row inside is hidden, as hidden widgets aren't updated.
		column = GafferUI.ListContainer()

		# The output depends on the input and on everything inside, so it is
		# dirtied by upstream changes and by loading.
		GafferUI.PlugValueWidget.__init__( self, column, node["out"], **kw )

		with column :
			self.__row = GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 4 )
			with self.__row :
				GafferUI.Spacer( imath.V2i( GafferUI.PlugWidget.labelWidth() - 20, 1 ), imath.V2i( GafferUI.PlugWidget.labelWidth() - 20, 1 ) )
				GafferUI.Image( "warningSmall.png" )
				self.__label = GafferUI.Label()

		self.__row.setVisible( False )

	## The warning shown, or "" if there is none.
	def text( self ) :

		return self.__label.getText() if self.__row.getVisible() else ""

	def _auxiliaryPlugs( self, plug ) :

		node = plug.node()
		return [ node["location"] ] if "location" in node else []

	@staticmethod
	def _valuesForUpdate( plugs, auxiliaryPlugs ) :

		node = next( iter( plugs ) ).node()
		return [ node.upstreamChanged() ]

	def _updateFromValues( self, values, exception ) :

		if not values and exception is None :
			# A background update has started : keep showing the last result
			# until it is done, rather than hiding the warning meanwhile.
			return

		changed = values[0] if values and exception is None else False
		if isinstance( changed, list ) :
			text = "Changed upstream since loaded : {}. Reload them to update (edits are lost).".format(
				", ".join( n.getName() for n in changed )
			)
		else :
			text = "Changed upstream since loaded. Load from Upstream to update (edits are lost)."

		self.__label.setText( text )
		self.__row.setVisible( bool( changed ) )
