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

import os
import pathlib
import re
import zlib

import imath

import IECore
import IECoreScene

import Gaffer
import GafferScene
import GafferUSD

## Creates an editable Box for defining a USD-style material library : a Scope
# location (`name`, under `parent`) holding a Material location per material
# built inside the Box. Each material is a Group named after the material, with
# a ShaderAssignment of its shader network, connected to the `Library` Group.
# Written to USD, the locations become `Scope` and `Material` prims, and
# GafferUSD.MaterialXAssign assigns from them.
#
# The Box is loaded from `startup/gui/materialXLibrary.gfr`, which can be edited
# in Gaffer : open it, change the Box and save it with the same name.
def create( name = "MaterialXLibrary" ) :

	script = Gaffer.ScriptNode()
	script.executeFile( templateFileName(), parent = script, continueOnError = False )
	box = script["MaterialXLibrary"]
	script.removeChild( box )
	box.setName( name )
	return box

def templateFileName() :

	return os.path.join( os.environ["GAFFER_ROOT"], "startup", "gui", "materialXLibrary.gfr" )

## Loads the materials of the file named by the `fileName` plug of `box`, a
# Box made by `create()` : a `.mtlx` file, or any file SceneReader reads, such
# as a USD material library. Each material becomes a Box of its own, with its
# shader nodes, connected to the `Library` Group. Materials loaded from the
# same file before are replaced; those from other files, and those made by
# hand, are kept. Returns the new Boxes.
def loadFromFile( box ) :

	fileName = box["fileName"].getValue()
	if not fileName :
		raise RuntimeError( "No file name" )
	if not os.path.isfile( fileName ) :
		raise RuntimeError( 'File "{}" does not exist'.format( fileName ) )

	materials = __readMaterials( fileName )
	if not materials :
		raise RuntimeError( 'File "{}" has no MaterialX materials'.format( fileName ) )
	__warnAboutLooks( fileName )

	library = box["Library"]
	origin = library["__uiPosition"].getValue() if "__uiPosition" in library else imath.V2f( 0 )

	# A row of Boxes per file, above the Library Group. A file loaded again
	# keeps its row, and a new one goes above the others.
	def y( node ) :
		return node["__uiPosition"].getValue().y if "__uiPosition" in node else origin.y
	replaced = loadedMaterials( box, fileName )
	others = [ b for b in loadedMaterials( box ) if b not in replaced ]
	if replaced :
		rowY = y( replaced[0] )
	elif others :
		rowY = max( y( b ) for b in others ) + 10
	else :
		rowY = origin.y + 14

	inputs = [ p.getInput() for p in library["in"] if p.getInput() is not None ]
	for node in replaced :
		inputs = [ i for i in inputs if not i.node().isSame( node ) ]
		box.removeChild( node )

	result = []
	for path, networks in materials :
		result.append( __materialBox( box, path, networks, fileName ) )

	for p in library["in"] :
		p.setInput( None )
	for i, plug in enumerate( inputs + [ b["out"] for b in result ] ) :
		library["in"][i].setInput( plug )

	for i, b in enumerate( result ) :
		GafferUSD.USDShaderAlgo.setPosition( b, imath.V2f( origin.x + 16 * ( i - 0.5 * ( len( result ) - 1 ) ), rowY ) )

	return result

## The Boxes made by `loadFromFile()`, from `fileName` or from any file.
def loadedMaterials( box, fileName = None ) :

	return [
		b for b in box.children( Gaffer.Box )
		if Gaffer.Metadata.value( b, "materialXLibrary:fileName" ) and (
			fileName is None or Gaffer.Metadata.value( b, "materialXLibrary:fileName" ) == fileName
		)
	]

## Returns a new library Box with the materials of `fileName`, without the
# starter material. Without `fileName`, asks for a file, and returns None if
# cancelled.
def importFile( fileName = None, parentWindow = None ) :

	if fileName is None :

		import GafferUI

		path = Gaffer.FileSystemPath(
			os.getcwd(),
			filter = Gaffer.FileSystemPath.createStandardFilter( [ "mtlx" ], "Show only MaterialX files" )
		)
		dialogue = GafferUI.PathChooserDialogue(
			path, title = "Import MaterialX File", confirmLabel = "Import", valid = True, leaf = True,
			bookmarks = GafferUI.Bookmarks.acquire( parentWindow, category = "materialX" ) if parentWindow is not None else None
		)
		chosen = dialogue.waitForPath( parentWindow = parentWindow )
		if chosen is None :
			return None
		fileName = str( chosen )

	box = create( __nodeName( pathlib.Path( fileName ).stem ) )
	for name in ( "material1", "material1Assignment", "material1Surface" ) :
		box.removeChild( box[name] )
	box["fileName"].setValue( fileName )
	loadFromFile( box )
	return box

def _loadFromFileClicked( box, button ) :

	import GafferUI

	loaded = loadedMaterials( box, box["fileName"].getValue() )
	if loaded :
		confirm = GafferUI.ConfirmationDialogue(
			"Load from File",
			"Replace the {} materials loaded from this file before ? Edits to them are lost (Undo restores them).".format( len( loaded ) ),
			confirmLabel = "Replace",
		)
		if not confirm.waitForConfirmation( parentWindow = button.ancestor( GafferUI.Window ) ) :
			return

	loadFromFile( box )

## `[ ( path, { attributeName : ShaderNetwork } ) ]` for the material
# locations in the file, in hierarchy order.
def __readMaterials( fileName ) :

	# Read the file as it is now. USD keeps the layers of open files in a
	# registry, and gives open layers to new readers rather than reading the
	# file again, so a file changed since a SceneReader read it would load
	# unchanged. A layer opened with file format arguments is a separate
	# entry, read afresh, and keeps the file's path to resolve relative paths
	# (such as textures) from.
	from pxr import Sdf, Usd
	import IECoreUSD

	with open( fileName, "rb" ) as f :
		checksum = zlib.crc32( f.read() )
	layer = Sdf.Layer.FindOrOpen( fileName, { "gafferMaterialXLibrary" : str( checksum ) } )
	if layer is None :
		raise RuntimeError( 'Unable to read "{}"'.format( fileName ) )
	scene = IECoreUSD.StageAlgo.sceneInterface( Usd.Stage.Open( layer ) )
	time = Gaffer.Context.current().getTime()
	materialPaths = scene.readSet( "__materials" )

	# USD's MaterialX file format plugin puts a `.mtlx` file's materials under
	# `/MaterialX/Materials`, and makes a Material for each material assignment
	# of a look, under `/MaterialX/Looks`, which we don't want.
	root = [ "MaterialX", "Materials" ] if fileName.endswith( ".mtlx" ) else []

	result = []
	def walk( location, path ) :
		if path[:len( root )] != root[:len( path )] :
			return
		match = materialPaths.match( path )
		if match & IECore.PathMatcher.Result.ExactMatch and len( path ) > len( root ) :
			networks = {}
			for name in sorted( location.attributeNames() ) :
				if name.startswith( "mtlx:" ) :
					value = location.readAttribute( name, time )
					if isinstance( value, IECoreScene.ShaderNetwork ) :
						networks[str( name )] = value
			if networks :
				result.append( ( GafferScene.ScenePlug.pathToString( path ), networks ) )
			else :
				IECore.msg( IECore.Msg.Level.Warning, "MaterialXLibrary", 'Skipping "{}", which has no MaterialX shaders'.format( GafferScene.ScenePlug.pathToString( path ) ) )
		if match & IECore.PathMatcher.Result.DescendantMatch :
			for name in location.childNames() :
				walk( location.child( name ), path + [ str( name ) ] )

	walk( scene, [] )
	return result

def __warnAboutLooks( fileName ) :

	if not fileName.endswith( ".mtlx" ) :
		return

	try :
		import MaterialX
		document = MaterialX.createDocument()
		MaterialX.readFromXmlFile( document, fileName )
	except Exception :
		return

	looks = document.getLooks()
	if looks :
		IECore.msg(
			IECore.Msg.Level.Warning, "MaterialXLibrary",
			'The material assignments of the looks in "{}" ({}) are not loaded. Use MaterialXAssign to assign the materials.'.format(
				fileName, ", ".join( l.getName() for l in looks )
			)
		)

def __materialBox( box, path, networks, fileName ) :

	materialName = path.rpartition( "/" )[2]

	result = Gaffer.Box( __nodeName( materialName ) )
	box.addChild( result )
	Gaffer.Metadata.registerValue( result, "materialXLibrary:fileName", fileName )
	Gaffer.Metadata.registerValue( result, "description", "Material `{}` loaded from `{}`.".format( path, fileName ) )
	for side in ( "Top", "Bottom", "Left", "Right" ) :
		Gaffer.Metadata.registerValue( result, "noduleLayout:customGadget:addButton{}:visible".format( side ), False )

	result["Group"] = GafferScene.Group()
	result["Group"]["name"].setValue( materialName )
	result["MaterialLocationFilter"] = GafferScene.PathFilter()
	result["MaterialLocationFilter"]["paths"].setValue( IECore.StringVectorData( [ "/*" ] ) )

	nodes = GafferUSD.USDShaderAlgo.createShaderNodes( result, networks, "MaterialXLibrary" )

	scene = result["Group"]["out"]
	assignments = []
	for attributeName, network in networks.items() :
		assignment = GafferScene.ShaderAssignment( "Assign_" + re.sub( r"\W", "_", attributeName.partition( ":" )[2] ) )
		result.addChild( assignment )
		assignment["in"].setInput( scene )
		assignment["filter"].setInput( result["MaterialLocationFilter"]["out"] )
		output = network.getOutput()
		assignment["shader"].setInput( GafferUSD.USDShaderAlgo.outputPlug( nodes[output.shader], output.name ) )
		assigned = list( assignment["shader"].attributes().keys() )
		if assigned != [ attributeName ] :
			IECore.msg(
				IECore.Msg.Level.Warning, "MaterialXLibrary",
				'Shader "{}" of "{}" assigns as {} rather than "{}"'.format( output.shader, path, assigned, attributeName )
			)
		scene = assignment["out"]
		assignments.append( assignment )

	result["out"] = GafferScene.ScenePlug( direction = Gaffer.Plug.Direction.Out, flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
	result["out"].setInput( scene )

	GafferUSD.USDShaderAlgo.layoutShaderNodes( result, networks, nodes )
	GafferUSD.USDShaderAlgo.setPosition( result["Group"], imath.V2f( 30, 12 ) )
	GafferUSD.USDShaderAlgo.setPosition( result["MaterialLocationFilter"], imath.V2f( 45, 6 ) )
	for i, assignment in enumerate( assignments ) :
		GafferUSD.USDShaderAlgo.setPosition( assignment, imath.V2f( 30, -12 * i ) )

	return result

def __nodeName( name ) :

	name = re.sub( r"\W", "_", name ) or "material"
	return "_" + name if name[0].isdigit() else name
