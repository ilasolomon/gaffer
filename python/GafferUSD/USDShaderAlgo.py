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

import Gaffer

from ._GafferUSD import USDShader

## Utilities for rebuilding shader networks, such as the MaterialX networks
# read from USD or `.mtlx` files, as USDShader nodes, used by EditMaterial and
# the MaterialX Material Library.

## Creates a USDShader node in `parent` for each shader of `networks`
# (`{ attributeName : ShaderNetwork }`), and connects them. Networks share
# nodes where they share handles. Returns `{ handle : node }`. Problems are
# reported as warnings from `messageContext`.
def createShaderNodes( parent, networks, messageContext = "USDShaderAlgo" ) :

	nodes = collections.OrderedDict()
	for network in networks.values() :
		for handle, shader in network.shaders().items() :
			if handle not in nodes :
				nodes[handle] = _shaderNode( parent, handle, shader, messageContext )

	for network in networks.values() :
		for handle in network.shaders().keys() :
			for connection in network.inputConnections( handle ) :
				_connect( nodes, connection, messageContext )

	return nodes

## The output plug of a node made by `createShaderNodes()` for the output
# `outputName` of the shader.
def outputPlug( node, outputName ) :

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

## Lays out nodes made by `createShaderNodes()`, right to left from the
# network outputs at x = 0, with each node graph in rows of its own framed by
# a Backdrop added to `parent`. Names that mostly share a suffix are shown
# without it, through `nodeGadget:label` metadata.
def layoutShaderNodes( parent, networks, nodes ) :

	labels = _labels( nodes )
	for handle, node in nodes.items() :
		if labels[handle] != node.getName() :
			Gaffer.Metadata.registerValue( node, "nodeGadget:label", labels[handle] )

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

	# Each column as wide as its widest label, as an estimate of the width
	# of the node.

	def width( handle ) :
		return max( 8.0, 0.5 * len( labels[handle] ) + 3.0 )

	columnWidths = collections.defaultdict( float )
	for handle in nodes.keys() :
		d = depth.get( handle, 0 )
		columnWidths[d] = max( columnWidths[d], width( handle ) )

	columnX = { 0 : 0.0 }
	for d in range( 1, max( columnWidths.keys(), default = 0 ) + 1 ) :
		columnX[d] = columnX[d-1] - 0.5 * ( columnWidths[d-1] + columnWidths[d] ) - 4

	# The nodes of each node graph in a band of rows of their own, below
	# the nodes outside node graphs, framed by a Backdrop.

	groups = collections.OrderedDict( [ ( "", [] ) ] )
	for handle in nodes.keys() :
		groups.setdefault( _nodeGraph( handle ), [] ).append( handle )

	rowHeight = 12
	bandTop = 0.0
	for group, handles in groups.items() :

		if not handles :
			continue

		rows = collections.defaultdict( int )
		for handle in sorted( handles, key = lambda h : depth.get( h, 0 ) ) :
			d = depth.get( handle, 0 )
			setPosition( nodes[handle], imath.V2f( columnX[d], bandTop - rowHeight * rows[d] ) )
			rows[d] += 1

		bandHeight = rowHeight * max( rows.values() )
		if group :
			xs = [ ( columnX[depth.get( h, 0 )], width( h ) ) for h in handles ]
			left = min( x - 0.5 * w for x, w in xs ) - 2
			right = max( x + 0.5 * w for x, w in xs ) + 2
			top = bandTop + 0.5 * rowHeight + 4
			bottom = bandTop - bandHeight + 0.5 * rowHeight - 2
			backdrop = Gaffer.Backdrop( re.sub( r"\W", "_", group.replace( "/", "_" ) ) + "_backdrop" )
			parent.addChild( backdrop )
			backdrop["title"].setValue( group.rpartition( "/" )[2] )
			backdrop["description"].setValue( "Node graph `{}` of the material.".format( group ) )
			centre = imath.V2f( 0.5 * ( left + right ), 0.5 * ( top + bottom ) )
			setPosition( backdrop, centre )
			backdrop["__uiBound"] = Gaffer.Box2fPlug( defaultValue = imath.Box2f( imath.V2f( -10 ), imath.V2f( 10 ) ), flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
			backdrop["__uiBound"].setValue( imath.Box2f( imath.V2f( left, bottom ) - centre, imath.V2f( right, top ) - centre ) )

		bandTop -= bandHeight + ( 10 if group else 4 )

## Sets the position of `node` in the Graph Editor.
def setPosition( node, position ) :

	if "__uiPosition" not in node :
		node["__uiPosition"] = Gaffer.V2fPlug( defaultValue = imath.V2f( 0 ), flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
	node["__uiPosition"].setValue( position )

def _shaderNode( parent, handle, shader, messageContext ) :

	name = re.sub( r"\W", "_", handle.rpartition( "/" )[2] ) or "shader"
	if name[0].isdigit() :
		name = "_" + name

	node = USDShader( name )
	parent.addChild( node )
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
				IECore.Msg.Level.Warning, messageContext,
				'Unable to set "{}.{}" ({}) on {}'.format( handle, parameterName, value.typeName(), shader.name )
			)

	return node

def _connect( nodes, connection, messageContext ) :

	destination = nodes[connection.destination.shader]["parameters"].descendant( str( connection.destination.name ) )
	source = outputPlug( nodes[connection.source.shader], connection.source.name )
	if destination is None or source is None or not destination.acceptsInput( source ) :
		IECore.msg(
			IECore.Msg.Level.Warning, messageContext,
			'Unable to connect "{}.{}" to "{}.{}"'.format(
				connection.source.shader, connection.source.name,
				connection.destination.shader, connection.destination.name
			)
		)
		return

	destination.setInput( source )

## The node graph a shader handle belongs to, or "" for none. Handles of
# shaders in USD NodeGraph prims are prefixed by the prim's path within the
# material. USD's MaterialX file format plugin puts a `.mtlx` file's nodes
# that aren't in a node graph in a `NodeGraphs` scope, which isn't one.
def _nodeGraph( handle ) :

	parts = handle.split( "/" )[:-1]
	if parts and parts[0] == "NodeGraphs" :
		parts = parts[1:]
	return "/".join( parts )

## Labels for the nodes : their names without a suffix that most of them
# share, such as the material name that DCCs append (`_teapot_ceramic`).
def _labels( nodes ) :

	names = { handle : node.getName() for handle, node in nodes.items() }
	counts = collections.Counter()
	for name in set( names.values() ) :
		for i, c in enumerate( name ) :
			if c == "_" and i > 0 :
				counts[name[i:]] += 1

	suffix = ""
	threshold = max( 3, len( names ) // 2 )
	for candidate, count in counts.items() :
		if count >= threshold and len( candidate ) > len( suffix ) :
			suffix = candidate

	if len( suffix ) < 3 :
		return names

	return {
		handle : name[:-len( suffix )] if name.endswith( suffix ) else name
		for handle, name in names.items()
	}
