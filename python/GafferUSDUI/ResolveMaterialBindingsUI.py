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
import GafferScene
import GafferUSD

Gaffer.Metadata.registerNode(

	GafferUSD.ResolveMaterialBindings,

	"description",
	"""
	Updates material bindings after materials have been moved or renamed. The
	`usd:material:binding` attributes (and their `:full` and `:preview`
	variants) store the path of a Material location, which is what is written to
	USD. When the materials move, such as when a MaterialX Library's Asset Root
	is set, or with Rename, SubTree or CollectScenes, the bindings keep the old
	paths and the exported USD binds no material. Renders in Gaffer are not
	affected, since the shaders themselves stay assigned.

	Each remap replaces the start of a binding path : `/mtl` to `/asset/mtl`
	turns `/mtl/rock` into `/asset/mtl/rock`. Paths match by whole names, so
	`/mtl` doesn't match `/mtl2/rock`, and the first matching remap is used.
	Put this node after the nodes that move the materials, before the USD
	Layer Writer. The USD Layer Writer warns about bindings to materials that
	aren't in its scene.
	""",

	"layout:customWidget:missing:widgetType", "GafferUSDUI.ResolveMaterialBindingsUI._MissingMaterialsWidget",
	"layout:customWidget:missing:section", "Settings",
	"layout:customWidget:missing:index", -1,

	plugs = {

		"filter" : [

			"description",
			"""
			The locations whose bindings are remapped. Unconnected, all
			locations are, since moving materials affects every binding to
			them.
			""",

		],

		"remaps" : [

			"description",
			"""
			The remaps, applied in order : the first whose From path matches the
			start of a binding is used, so put specific remaps above general
			ones.
			""",

			"plugValueWidget:type", "GafferUI.LayoutPlugValueWidget",
			"layout:section", "Settings",
			"layout:customWidget:addButton:widgetType", "GafferUSDUI.ResolveMaterialBindingsUI._AddRemapWidget",
			"layout:customWidget:addButton:index", -1,

		],

		"remaps.*" : [

			"description",
			"""
			Replaces the From path at the start of a binding with the To path.
			Turn it off to skip it.
			""",

			"plugValueWidget:type", "GafferUSDUI.ResolveMaterialBindingsUI._RemapPlugValueWidget",
		],

		"remaps.*.name" : [

			"description",
			"""
			The material path to replace, such as `/mtl`. It matches that
			location and everything under it.
			""",

			"stringPlugValueWidget:placeholderText", "From, such as /mtl",

		],

		"remaps.*.value" : [

			"description",
			"""
			The path that replaces From, such as `/asset/mtl`.
			""",

			"stringPlugValueWidget:placeholderText", "To, such as /asset/mtl",

		],

		"remaps.*.enabled" : [

			"description",
			"""
			Turns the remap on or off.
			""",

		],

	}

)

## Adds a remap row to `node`, returning it.
def addRemap( node, fromPath = "", toPath = "" ) :

	plug = Gaffer.NameValuePlug(
		fromPath, Gaffer.StringPlug( "value", defaultValue = "" ), True, "remap1",
		flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic
	)
	plug["value"].setValue( toPath )
	node["remaps"].addChild( plug )
	return plug

## Guesses remaps for the missing materials of `scene`, from
# `GafferUSD.ResolveMaterialBindings.missingMaterials()`. A missing material is
# looked for under the same name elsewhere in the scene : if `/mtl/rock` is
# missing and `/asset/mtl/rock` exists, `/mtl` -> `/asset/mtl` is suggested.
# When the name is in several places, the one whose path ends most like the
# missing one is used. Returns `( remaps, unresolved )`, the list of
# `( from, to )` pairs and the missing materials that matched no single
# location.
def suggestRemaps( scene, missingMaterials = None ) :

	if missingMaterials is None :
		missingMaterials = GafferUSD.ResolveMaterialBindings.missingMaterials( scene )

	split = lambda path : [ n for n in path.split( "/" ) if n ]
	join = lambda names : "/" + "/".join( names )

	missing = sorted( split( m ) for m in missingMaterials.keys() )
	missing = [ m for m in missing if m ]
	names = { m[-1] for m in missing }
	candidates = [
		split( c ) for c in GafferScene.SceneAlgo.findAll(
			scene, lambda scene, path : path.rpartition( "/" )[2] in names
		).paths()
	]

	def commonSuffix( a, b ) :
		n = 0
		while n < min( len( a ), len( b ) ) and a[-1-n] == b[-1-n] :
			n += 1
		return n

	# Missing material -> the location found for it.
	found = {}
	unresolved = []
	for m in missing :
		scored = sorted( ( ( commonSuffix( m, c ), c ) for c in candidates if c[-1] == m[-1] ), reverse = True )
		if not scored or ( len( scored ) > 1 and scored[0][0] == scored[1][0] ) :
			unresolved.append( join( m ) )
		else :
			found[join( m )] = scored[0][1]

	# Remap the parents, so that one remap covers all the materials moved
	# together. A parent is remapped only when all its missing materials went
	# to the same place, and it is gone itself : otherwise the remap could
	# break bindings to materials still under it. The others are remapped
	# one by one.
	parentTargets = {}
	for m, c in found.items() :
		parentTargets.setdefault( join( split( m )[:-1] ), set() ).add( join( c[:-1] ) )
	for m in unresolved :
		parentTargets.setdefault( join( split( m )[:-1] ), set() ).add( None )

	remaps = []
	for m, c in found.items() :
		parent = join( split( m )[:-1] )
		if len( parentTargets[parent] ) == 1 and parent != "/" and not GafferScene.SceneAlgo.exists( scene, parent ) :
			remap = ( parent, join( c[:-1] ) )
		else :
			remap = ( m, join( c ) )
		if remap not in remaps :
			remaps.append( remap )

	# Specific remaps first, since the first match wins.
	remaps.sort( key = lambda r : -len( split( r[0] ) ) )

	return remaps, unresolved

##########################################################################
# Widgets
##########################################################################

class _RemapPlugValueWidget( GafferUI.PlugValueWidget ) :

	def __init__( self, plug, **kw ) :

		self.__row = GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 4 )
		GafferUI.PlugValueWidget.__init__( self, self.__row, plug, **kw )

		with self.__row :
			GafferUI.BoolPlugValueWidget( plug["enabled"] )
			self.__from = GafferUI.StringPlugValueWidget( plug["name"] )
			GafferUI.Image( "arrowRight10.png" )
			self.__to = GafferUI.StringPlugValueWidget( plug["value"] )
			self.__deleteButton = GafferUI.Button( image = "deleteSmall.png", hasFrame = False, toolTip = "Remove this remap." )
			self.__deleteButton.clickedSignal().connect( Gaffer.WeakMethod( self.__deleteClicked ) )

	def hasLabel( self ) :

		return True

	def childPlugValueWidget( self, childPlug ) :

		for w in self.__row :
			if isinstance( w, GafferUI.PlugValueWidget ) and childPlug in w.getPlugs() :
				return w

		return None

	@staticmethod
	def _valuesForUpdate( plugs, auxiliaryPlugs ) :

		return [ p["enabled"].getValue() for p in plugs ]

	def _updateFromValues( self, values, exception ) :

		enabled = all( values )
		self.__from.setEnabled( enabled )
		self.__to.setEnabled( enabled )

	def _updateFromEditable( self ) :

		self.__deleteButton.setEnabled( not any( Gaffer.MetadataAlgo.readOnly( p ) for p in self.getPlugs() ) )

	def __deleteClicked( self, button ) :

		with Gaffer.UndoScope( self.scriptNode() ) :
			for plug in self.getPlugs() :
				plug.parent().removeChild( plug )

class _AddRemapWidget( GafferUI.Widget ) :

	def __init__( self, remapsPlug, **kw ) :

		row = GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 4 )
		GafferUI.Widget.__init__( self, row, **kw )

		self.__remapsPlug = remapsPlug
		with row :
			self.__button = GafferUI.Button( image = "plus.png", hasFrame = False, toolTip = "Add a remap." )
			self.__button.clickedSignal().connect( Gaffer.WeakMethod( self.__clicked ) )
			GafferUI.Spacer( imath.V2i( 1 ), imath.V2i( 999999, 1 ), parenting = { "expand" : True } )

	def __clicked( self, button ) :

		with Gaffer.UndoScope( self.__remapsPlug.ancestor( Gaffer.ScriptNode ) ) :
			addRemap( self.__remapsPlug.node() )

## Shows the bindings left pointing at missing materials, with a button to
# add guessed remaps for them.
class _MissingMaterialsWidget( GafferUI.Widget ) :

	def __init__( self, node, **kw ) :

		row = GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 4 )
		GafferUI.Widget.__init__( self, row, **kw )

		self.__node = node
		with row :
			self.__image = GafferUI.Image( "warningSmall.png" )
			self.__label = GafferUI.Label( "", parenting = { "expand" : True } )
			self.__label._qtWidget().setWordWrap( False )
			self.__button = GafferUI.Button( "Add Remaps for Missing" )
			self.__button.clickedSignal().connect( Gaffer.WeakMethod( self.__addClicked ) )

		self.__missing = None
		node.plugDirtiedSignal().connect( Gaffer.WeakMethod( self.__plugDirtied ) )
		self.visibilityChangedSignal().connect( Gaffer.WeakMethod( self.__visibilityChanged ) )
		self.__update()

	## The missing materials as shown, for tests.
	def _missing( self ) :

		return self.__missing

	def __context( self ) :

		script = self.__node.scriptNode()
		return Gaffer.Context( script.context() ) if script is not None else Gaffer.Context()

	def __plugDirtied( self, plug ) :

		if plug.isSame( self.__node["out"]["attributes"] ) or plug.isSame( self.__node["out"]["childNames"] ) :
			self.__update()

	def __visibilityChanged( self, widget ) :

		if self.visible() :
			self.__update()

	@GafferUI.LazyMethod()
	def __update( self ) :

		try :
			with self.__context() :
				self.__missing = GafferUSD.ResolveMaterialBindings.missingMaterials( self.__node["out"] )
			error = None
		except Exception as e :
			self.__missing = None
			error = str( e )

		if error is not None :
			text = "Can't check the bindings : {}".format( error )
		elif not self.__missing :
			text = "All bound materials are in the scene."
		else :
			names = sorted( self.__missing.keys() )
			text = "{} bound material{} not in the scene : {}{}".format(
				len( names ), "s are" if len( names ) > 1 else " is",
				", ".join( names[:3] ), ", ..." if len( names ) > 3 else ""
			)
			self.__label.setToolTip(
				"\n".join(
					"{} (bound at {})".format( m, ", ".join( self.__missing[m] ) )
					for m in names
				)
			)

		self.__label.setText( text )
		self.__image.setVisible( bool( error or self.__missing ) )
		self.__button.setVisible( bool( self.__missing ) )
		self.__button.setEnabled( not Gaffer.MetadataAlgo.readOnly( self.__node ) )

	def __addClicked( self, button ) :

		with self.__context() :
			remaps, unresolved = suggestRemaps( self.__node["out"], self.__missing )

		if remaps :
			with Gaffer.UndoScope( self.__node.scriptNode() ) :
				for fromPath, toPath in remaps :
					addRemap( self.__node, fromPath, toPath )

		if unresolved :
			GafferUI.ConfirmationDialogue(
				"Some Materials Not Found",
				"No single location with the same name was found for :\n\n{}\n\nAdd remaps for these by hand.".format(
					"\n".join( unresolved )
				),
				confirmLabel = "OK", cancelLabel = None,
			).waitForConfirmation( parentWindow = self.ancestor( GafferUI.Window ) )
