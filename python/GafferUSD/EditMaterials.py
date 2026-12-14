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

import re

import imath

import IECore

import Gaffer
import GafferScene

from .EditMaterial import EditMaterial

## Edits several materials, with one EditMaterial per material inside,
# chained in order. Each can be loaded, disabled or deleted on its own.
class EditMaterials( Gaffer.Box ) :

	def __init__( self, name = "EditMaterials" ) :

		Gaffer.Box.__init__( self, name )

		self["in"] = GafferScene.ScenePlug()
		self["enabled"] = Gaffer.BoolPlug( defaultValue = True )
		self["addSelectedMaterials"] = Gaffer.Plug()
		self["reloadAll"] = Gaffer.Plug()
		self["out"] = GafferScene.ScenePlug( direction = Gaffer.Plug.Direction.Out )

		self["out"].setInput( self["in"] )

	## The EditMaterial nodes inside, in the order they are applied.
	def editMaterials( self ) :

		result = []
		if "Bypass" not in self :
			return result

		plug = self["Bypass"]["in"][1].getInput()
		while plug is not None :
			node = plug.node()
			if not isinstance( node, EditMaterial ) or not node.parent().isSame( self ) or node in result :
				break
			result.insert( 0, node )
			plug = node["in"].getInput()

		return result

	## The material locations being edited, in order.
	def locations( self ) :

		return [ n["location"].getValue() for n in self.editMaterials() ]

	## Adds an EditMaterial for each of `locations` that isn't edited yet,
	# at the end of the chain, and loads it. Locations that can't be loaded
	# (they aren't material locations, for instance) are skipped with a
	# warning. Returns the new nodes.
	def addMaterials( self, locations ) :

		existing = set( self.locations() )
		result = []

		if "Bypass" not in self :
			# Output through a Switch driven by `enabled`, as EditMaterial does,
			# so that the node can be disabled like any other. It is made here
			# rather than in the constructor, so that it is serialised like the
			# EditMaterials.
			self["Bypass"] = Gaffer.Switch()
			self["Bypass"].setup( GafferScene.ScenePlug() )
			self["Bypass"]["in"][0].setInput( self["in"] )
			self["Bypass"]["in"][1].setInput( self["in"] )
			self["Bypass"]["index"].setValue( 1 )
			self["Bypass"]["enabled"].setInput( self["enabled"] )
			self["out"].setInput( self["Bypass"]["out"] )

		for location in locations :

			if location in existing :
				continue

			chain = self.editMaterials()
			node = EditMaterial( self.__nodeName( location ) )
			self.addChild( node )
			node["location"].setValue( location )
			node["in"].setInput( chain[-1]["out"] if chain else self["in"] )
			try :
				node.loadFromUpstream()
			except RuntimeError as e :
				self.removeChild( node )
				IECore.msg( IECore.Msg.Level.Warning, "EditMaterials", str( e ) )
				continue

			self["Bypass"]["in"][1].setInput( node["out"] )
			existing.add( location )
			result.append( node )

		self.__layout()
		return result

	## The EditMaterial nodes whose upstream materials changed since they
	# were loaded.
	def upstreamChanged( self ) :

		return [ n for n in self.editMaterials() if n.upstreamChanged() ]

	## Loads every material from upstream again, discarding the edits.
	def reloadAll( self ) :

		for node in self.editMaterials() :
			node.loadFromUpstream()

	def __nodeName( self, location ) :

		name = re.sub( r"\W", "_", location.rpartition( "/" )[2] ) or "material"
		if name[0].isdigit() :
			name = "_" + name
		if name in ( "in", "out", "enabled", "addSelectedMaterials", "reloadAll", "user", "Bypass" ) :
			name += "1"
		return name

	def __layout( self ) :

		if "Bypass" not in self :
			return

		chain = self.editMaterials()
		for i, node in enumerate( chain ) :
			self.__setPosition( node, imath.V2f( 0, -8 * i ) )
		self.__setPosition( self["Bypass"], imath.V2f( 0, -8 * len( chain ) ) )

	@staticmethod
	def __setPosition( node, position ) :

		if "__uiPosition" not in node :
			node["__uiPosition"] = Gaffer.V2fPlug( defaultValue = imath.V2f( 0 ), flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
		node["__uiPosition"].setValue( position )

IECore.registerRunTimeTyped( EditMaterials, typeName = "GafferUSD::EditMaterials" )
