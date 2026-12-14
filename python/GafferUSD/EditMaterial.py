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


import collections
import re

import imath

import IECore
import IECoreScene

import Gaffer
import GafferScene

from ._GafferUSD import USDShader

## Rebuilds the MaterialX shader networks of a material location as
# editable USDShader nodes inside the node, and assigns the result back to
# the location. The networks are a snapshot : `loadFromUpstream()` copies
# them, and later upstream changes are ignored until it is called again,
# which discards any edits.
class EditMaterial( Gaffer.Box ) :

	def __init__( self, name = "EditMaterial" ) :

		Gaffer.Box.__init__( self, name )

		self["in"] = GafferScene.ScenePlug()
		self["enabled"] = Gaffer.BoolPlug( defaultValue = True )
		self["location"] = Gaffer.StringPlug()
		self["loadFromUpstream"] = Gaffer.Plug()
		self["out"] = GafferScene.ScenePlug( direction = Gaffer.Plug.Direction.Out )
		self["out"].setInput( self["in"] )

	## The MaterialX shader network attributes at `location` in the input
	# scene, as `{ attributeName : ShaderNetwork }`. Raises if the location is
	# not a material location with MaterialX networks.
	def upstreamNetworks( self ) :

		location = self["location"].getValue()
		if not location or not self["in"].exists( location ) :
			raise RuntimeError( 'Location "{}" does not exist'.format( location ) )

		# Material locations are those written to USD as `Material` prims, as
		# read by SceneReader or made by MaterialXLibrary. Other locations
		# can carry MaterialX networks too, assigned to them or inherited
		# through a binding, but editing those isn't supported.
		attributes = self["in"].attributes( location )
		if not self.__isMaterial( GafferScene.ScenePlug.stringToPath( location ) ) :
			raise RuntimeError( 'Location "{}" is not a material location (`usd:schemaType` is not "Material")'.format( location ) )

		networks = collections.OrderedDict(
			( name, attributes[name] ) for name in sorted( attributes.keys() )
			if name.startswith( "mtlx:" ) and isinstance( attributes[name], IECoreScene.ShaderNetwork )
		)
		if not networks :
			raise RuntimeError( 'Location "{}" has no MaterialX shaders'.format( location ) )

		return networks

	## Replaces the nodes inside with a copy of the upstream networks at
	# `location`. Edits made since the last call are lost.
	def loadFromUpstream( self ) :

		networks = self.upstreamNetworks()

		for child in list( self.children( Gaffer.Node ) ) :
			self.removeChild( child )
		self["out"].setInput( self["in"] )

		# Shader nodes, one per handle. Networks for the same material share
		# handles where they share USD shader prims.

		nodes = collections.OrderedDict()
		for network in networks.values() :
			for handle, shader in network.shaders().items() :
				if handle not in nodes :
					nodes[handle] = self.__shaderNode( handle, shader )

		for network in networks.values() :
			for handle in network.shaders().keys() :
				for connection in network.inputConnections( handle ) :
					self.__connect( nodes, connection )

		# One assignment per network.

		self["Filter"] = GafferScene.PathFilter()
		self["Filter"]["paths"].setValue( IECore.StringVectorData( [ self["location"].getValue() ] ) )

		scene = self["in"]
		assignments = []
		for attributeName, network in networks.items() :
			assignment = GafferScene.ShaderAssignment( "Assign_" + re.sub( r"\W", "_", attributeName.partition( ":" )[2] ) )
			self.addChild( assignment )
			assignment["in"].setInput( scene )
			assignment["filter"].setInput( self["Filter"]["out"] )
			assignment["shader"].setInput( self.__outputPlug( nodes[network.getOutput().shader], network.getOutput().name ) )
			assigned = assignment["shader"].attributes().keys()
			if assigned != [ attributeName ] :
				raise RuntimeError(
					'Shader "{}" assigns as {} rather than "{}"'.format(
						network.getOutput().shader, assigned, attributeName
					)
				)
			scene = assignment["out"]
			assignments.append( assignment )

		# SceneReader resolves USD material bindings into copies of the
		# networks on the bound locations, so the edits must be copied there
		# too. The bound locations are part of the snapshot.

		copies = []
		for purpose, paths in self.__boundLocations( networks ).items() :

			suffix = "_" + purpose if purpose else ""
			pathFilter = GafferScene.PathFilter( "BoundFilter" + suffix )
			self.addChild( pathFilter )
			pathFilter["paths"].setValue( IECore.StringVectorData( sorted( paths ) ) )

			source = scene
			attributeNames = list( networks.keys() )
			if purpose :
				# Purpose-specific bindings carry the networks as
				# `<name>:<purpose>`. Rename them on the material location, on
				# a side branch, so only those names are copied.
				shuffle = GafferScene.ShuffleAttributes( "PurposeShuffle" + suffix )
				self.addChild( shuffle )
				shuffle["in"].setInput( scene )
				shuffle["filter"].setInput( self["Filter"]["out"] )
				for name in attributeNames :
					shuffle["shuffles"].addChild( Gaffer.ShufflePlug( name, name + ":" + purpose, deleteSource = True ) )
				source = shuffle["out"]
				attributeNames = [ name + ":" + purpose for name in attributeNames ]

			copy = GafferScene.CopyAttributes( "CopyToBound" + suffix )
			self.addChild( copy )
			copy["in"].setInput( scene )
			copy["source"].setInput( source )
			copy["filter"].setInput( pathFilter["out"] )
			copy["sourceLocation"].setValue( self["location"].getValue() )
			copy["attributes"].setValue( " ".join( attributeNames ) )
			scene = copy["out"]
			copies.append( ( copy, pathFilter, shuffle if purpose else None ) )

		# Output through a Switch driven by `enabled`, which outputs the input
		# scene when the node is disabled. This is the pass-through a BoxOut
		# would make, and lets the UI disable the node and follow the bypass.

		self["Bypass"] = Gaffer.Switch()
		self["Bypass"].setup( GafferScene.ScenePlug() )
		self["Bypass"]["in"][0].setInput( self["in"] )
		self["Bypass"]["in"][1].setInput( scene )
		self["Bypass"]["index"].setValue( 1 )
		self["Bypass"]["enabled"].setInput( self["enabled"] )
		self["out"].setInput( self["Bypass"]["out"] )

		self.__layout( networks, nodes, assignments, copies )

	## Locations using the material's networks, as `{ purpose : set( paths ) }`,
	# with "" for bindings for all purposes. A location uses them if it carries
	# an equal network, and the nearest binding at or above it is to this
	# material. SceneReader puts the binding attribute only where the binding
	# was authored, but the networks on every location it applies to.
	def __boundLocations( self, networks ) :

		location = self["location"].getValue()
		materialPath = GafferScene.ScenePlug.stringToPath( location )

		bindingCache = {}
		def boundMaterial( path, purpose ) :
			key = ( tuple( path ), purpose )
			if key not in bindingCache :
				attributes = self["in"].attributes( path )
				binding = None
				for name in ( [ "usd:material:binding:" + purpose ] if purpose else [] ) + [ "usd:material:binding" ] :
					if isinstance( attributes.get( name ), IECore.StringData ) :
						binding = attributes[name].value
						break
				if binding is None and len( path ) :
					binding = boundMaterial( path[:-1], purpose )
				bindingCache[key] = binding
			return bindingCache[key]

		result = collections.OrderedDict()
		for purpose in ( "", "full", "preview" ) :
			for attributeName, network in networks.items() :
				name = attributeName + ( ":" + purpose if purpose else "" )
				matches = GafferScene.SceneAlgo.findAllWithAttribute( self["in"], name, network )
				for path in matches.paths() :
					scenePath = GafferScene.ScenePlug.stringToPath( path )
					if scenePath == materialPath or self.__isMaterial( scenePath ) :
						# Other materials can have equal networks, but they aren't
						# bound to this one.
						continue
					if boundMaterial( scenePath, purpose ) == location :
						result.setdefault( purpose, set() ).add( path )

		return result

	def __isMaterial( self, path ) :

		schemaType = self["in"].attributes( path ).get( "usd:schemaType" )
		return isinstance( schemaType, IECore.StringData ) and schemaType.value == "Material"

	def __shaderNode( self, handle, shader ) :

		name = re.sub( r"\W", "_", handle.rpartition( "/" )[2] ) or "shader"
		if name[0].isdigit() :
			name = "_" + name

		node = USDShader( name )
		self.addChild( node )
		node.loadShader( shader.name )

		for parameterName, value in shader.parameters.items() :
			plug = node["parameters"].getChild( parameterName )
			if plug is None and parameterName.endswith( "_colorspace" ) :
				# IECoreUSD reads the `colorSpace` metadata of a `<name>` input
				# into a `<name>_colorspace` parameter, as MaterialX stores it.
				# USDShader has no plug for it, so we add one.
				plug = Gaffer.StringPlug( parameterName, flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
				node["parameters"].addChild( plug )
				plug.setValue( str( value.value ) )
				inputName = parameterName[:-len( "_colorspace" )]
				Gaffer.Metadata.registerValue( plug, "label", "{} Color Space".format( IECore.CamelCase.toSpaced( inputName ) ) )
				Gaffer.Metadata.registerValue(
					plug, "description",
					"The colour space of `{}`, written to USD as its `colorSpace` metadata.".format( inputName )
				)
				Gaffer.Metadata.registerValue( plug, "nodule:type", "" )
				continue
			if plug is None or not Gaffer.PlugAlgo.setValueFromData( plug, value ) :
				IECore.msg(
					IECore.Msg.Level.Warning, "EditMaterial",
					'Unable to set "{}.{}" ({}) on {}'.format( handle, parameterName, value.typeName(), shader.name )
				)

		return node

	@staticmethod
	def __outputPlug( node, outputName ) :

		out = node["out"]
		if not len( out ) :
			return out

		result = out.descendant( str( outputName ) ) if outputName else None
		if result is None and len( out ) == 1 :
			# USD names a shader's output after its type (`outputs:surface`)
			# when it comes from a `.mtlx` file through `usdMtlx`, but the node
			# definition calls it `out`.
			result = out[0]

		return result

	def __connect( self, nodes, connection ) :

		destination = nodes[connection.destination.shader]["parameters"].descendant( str( connection.destination.name ) )
		source = self.__outputPlug( nodes[connection.source.shader], connection.source.name )
		if destination is None or source is None or not destination.acceptsInput( source ) :
			IECore.msg(
				IECore.Msg.Level.Warning, "EditMaterial",
				'Unable to connect "{}.{}" to "{}.{}"'.format(
					connection.source.shader, connection.source.name,
					connection.destination.shader, connection.destination.name
				)
			)
			return

		destination.setInput( source )

	def __layout( self, networks, nodes, assignments, copies ) :

		# Columns right to left by longest distance to a network output, so
		# that every node sits left of the nodes it feeds.

		depth = { network.getOutput().shader : 0 for network in networks.values() }
		changed = True
		while changed :
			changed = False
			for network in networks.values() :
				for handle in network.shaders().keys() :
					if handle not in depth :
						continue
					for connection in network.inputConnections( handle ) :
						d = depth[handle] + 1
						if depth.get( connection.source.shader, -1 ) < d and d <= len( nodes ) :
							depth[connection.source.shader] = d
							changed = True

		rows = collections.defaultdict( int )
		for handle, node in nodes.items() :
			d = depth.get( handle, 0 )
			self.__setPosition( node, imath.V2f( -30 * d, -12 * rows[d] ) )
			rows[d] += 1

		for i, assignment in enumerate( assignments ) :
			self.__setPosition( assignment, imath.V2f( 30, -12 * i ) )
		self.__setPosition( self["Filter"], imath.V2f( 30, 12 ) )
		for i, ( copy, pathFilter, shuffle ) in enumerate( copies ) :
			self.__setPosition( copy, imath.V2f( 60, -12 * i ) )
			self.__setPosition( pathFilter, imath.V2f( 75, -12 * i + 6 ) )
			if shuffle is not None :
				self.__setPosition( shuffle, imath.V2f( 45, -12 * i + 6 ) )
		self.__setPosition( self["Bypass"], imath.V2f( 90, 0 ) )

	@staticmethod
	def __setPosition( node, position ) :

		if "__uiPosition" not in node :
			node["__uiPosition"] = Gaffer.V2fPlug( defaultValue = imath.V2f( 0 ), flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
		node["__uiPosition"].setValue( position )

IECore.registerRunTimeTyped( EditMaterial, typeName = "GafferUSD::EditMaterial" )
