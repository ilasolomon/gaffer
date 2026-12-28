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

import functools
import os
import pathlib
import re
import zlib

import imath

import IECore
import IECoreScene

import Gaffer
import GafferScene
import GafferUI
import GafferUSD

from . import MaterialXUI

## Creates an editable Box for defining a USD-style material library : a Scope
# location (`name`, under `parent`) holding a Material location per material
# connected to the `Library` node inside the Box. Each material is a
# MaterialXContainer (see `createContainer()`); with `starter`, one is
# included. Written to USD, the locations become `Scope` and `Material` prims,
# and GafferUSD.MaterialXAssign assigns from them.
#
# The Box is loaded from `startup/gui/materialXLibrary.gfr`, which can be edited
# in Gaffer : open it, change the Box and save it with the same name.
def create( name = "MaterialXLibrary", starter = True ) :

	box = __loadTemplate( templateFileName(), "MaterialXLibrary" )
	box.setName( name )
	MaterialXUI.registerBox( box, "MaterialXLibrary", "MaterialX Library" )
	MaterialXUI.registerBox( box["Library"], "LibraryNode", "MaterialX Library Scope" )

	if starter :
		container = createContainer()
		box.addChild( container )
		box["Library"]["in"][0].setInput( container["out"] )
		# In the row above `Library`, left of where loaded files go.
		origin = box["Library"]["__uiPosition"].getValue()
		GafferUSD.USDShaderAlgo.setPosition( container, imath.V2f( origin.x - 20, origin.y + 14 ) )

	return box

def templateFileName() :

	return os.path.join( os.environ["GAFFER_ROOT"], "startup", "gui", "materialXLibrary.gfr" )

## Creates a Box for one MaterialX material, to connect to the `Library` node
# of a library made by `create()` : a location named by its `name` plug, with
# a `standard_surface` assigned as `mtlx:surface` and a displacement shader
# assigned as `mtlx:displacement`, off until `DisplacementAssignment` is
# enabled.
#
# The Box is loaded from `startup/gui/materialXContainer.gfr`, which can be
# edited in Gaffer like the library's.
def createContainer( name = "MaterialXContainer" ) :

	box = __loadTemplate( containerTemplateFileName(), "MaterialXContainer" )
	box.setName( name )
	MaterialXUI.registerBox( box, "MaterialXContainer", "MaterialX Container" )
	return box

def containerTemplateFileName() :

	return os.path.join( os.environ["GAFFER_ROOT"], "startup", "gui", "materialXContainer.gfr" )

def __loadTemplate( fileName, nodeName ) :

	script = Gaffer.ScriptNode()
	script.executeFile( fileName, parent = script, continueOnError = False )
	box = script[nodeName]
	script.removeChild( box )
	return box

## Adds a row to the `files` plug of `box`, a Box made by `create()`, for
# each of `fileNames`, and loads its materials : a `.mtlx` file, or any file
# SceneReader reads, such as a USD material library. Files already listed are
# skipped, with a warning. Returns the new rows.
def addFiles( box, fileNames ) :

	listed = { row["fileName"].getValue() for row in box["files"] }

	result = []
	errors = []
	for fileName in fileNames :

		# With "/" separators, as Gaffer's string plugs take `\` as an escape.
		fileName = pathlib.Path( fileName ).as_posix()
		if fileName in listed :
			IECore.msg( IECore.Msg.Level.Warning, "MaterialXLibrary", '"{}" is already loaded'.format( fileName ) )
			continue

		row = Gaffer.Plug( "file1", flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
		row["enabled"] = Gaffer.BoolPlug( defaultValue = True, flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
		row["fileName"] = Gaffer.StringPlug( flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
		box["files"].addChild( row )
		for key, value in (
			( "plugValueWidget:type", "GafferUI.FileSystemPathPlugValueWidget" ),
			( "path:leaf", True ),
			( "path:valid", True ),
			( "path:bookmarks", "materialX" ),
			( "fileSystemPath:extensions", "mtlx usd usda usdc usdz" ),
			( "fileSystemPath:extensionsLabel", "Show only MaterialX and USD files" ),
		) :
			Gaffer.Metadata.registerValue( row["fileName"], key, value )
		row["fileName"].setValue( fileName )

		try :
			reloadFile( box, row )
		except Exception as e :
			box["files"].removeChild( row )
			errors.append( str( e ) )
			continue

		listed.add( fileName )
		result.append( row )

	if errors :
		raise RuntimeError( "\n".join( errors ) )

	return result

## Loads the materials of the file of `row`, a child of the `files` plug of
# `box`, replacing those it loaded before. Each material becomes a Box with
# its shader nodes, inside a Box for the file, connected to the `Library`
# Group. A material named like one already in the library gets the file's name
# as a suffix, with a warning. Returns the Box for the file.
def reloadFile( box, row ) :

	fileName = row["fileName"].getValue()
	if not fileName :
		raise RuntimeError( "No file name" )
	if not os.path.isfile( fileName ) :
		raise RuntimeError( 'File "{}" does not exist'.format( fileName ) )

	checksum, materials = __readMaterials( fileName )
	if not materials :
		raise RuntimeError( 'File "{}" has no MaterialX materials'.format( fileName ) )
	__warnAboutLooks( fileName )

	library = box["Library"]
	inputs = [ p.getInput() for p in library["in"] if p.getInput() is not None ]

	# Replace the Box loaded before, keeping its place.

	position = None
	index = len( inputs )
	old = fileBox( box, row )
	if old is not None :
		if "__uiPosition" in old :
			position = old["__uiPosition"].getValue()
		index = next( ( i for i, p in enumerate( inputs ) if p.node().isSame( old ) ), index )
		inputs = [ p for p in inputs if not p.node().isSame( old ) ]
		box.removeChild( old )

	# Names in use by the rest of the library.

	others = fileBoxes( box )
	taken = set()
	for b in others :
		taken.update( m["Group"]["name"].getValue() for m in b.children( Gaffer.Box ) )
	for p in inputs :
		if not any( p.node().isSame( b ) for b in others ) :
			taken.update( str( n ) for n in p.childNames( "/" ) )

	stem = __nodeName( pathlib.Path( fileName ).stem )
	result = Gaffer.Box( stem )
	box.addChild( result )
	Gaffer.Metadata.registerValue( result, "materialXLibrary:fileRow", row.getName() )
	Gaffer.Metadata.registerValue( result, "materialXLibrary:fileName", fileName )
	Gaffer.Metadata.registerValue( result, "materialXLibrary:checksum", checksum )
	Gaffer.Metadata.registerValue(
		result, "description",
		"The materials of `{}`, loaded by the MaterialX Library : a Box per material, merged. "
		"Use the library's file row to turn them off, reload or remove them : reloading replaces "
		"this Box, losing edits made inside.".format( fileName )
	)
	MaterialXUI.registerBox( result, "LoadedFile", "MaterialX File" )
	for side in ( "Top", "Bottom", "Left", "Right" ) :
		Gaffer.Metadata.registerValue( result, "noduleLayout:customGadget:addButton{}:visible".format( side ), False )

	result["enabled"] = Gaffer.BoolPlug( defaultValue = True, flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
	result["enabled"].setInput( row["enabled"] )
	Gaffer.Metadata.registerValue( result["enabled"], "description", "Driven by the checkbox of the file's row in the library's Node Editor." )

	result["Merge"] = GafferScene.MergeScenes()
	materialBoxes = []
	for i, ( path, networks ) in enumerate( materials ) :
		name = path.rpartition( "/" )[2]
		if name in taken :
			newName = "{}_{}".format( name, stem )
			IECore.msg(
				IECore.Msg.Level.Warning, "MaterialXLibrary",
				'Material "{}" of "{}" is named like another in the library : renamed "{}"'.format( name, fileName, newName )
			)
			name = newName
		taken.add( name )
		materialBox = __materialBox( result, path, networks, fileName, name )
		if len( result["Merge"]["in"] ) <= i :
			result["Merge"]["in"].resize( i + 1 )
		result["Merge"]["in"][i].setInput( materialBox["out"] )
		materialBoxes.append( materialBox )

	# Disabled, the Switch outputs its unconnected first input : nothing.
	result["Switch"] = Gaffer.Switch()
	result["Switch"].setup( GafferScene.ScenePlug() )
	result["Switch"]["in"].resize( 2 )
	result["Switch"]["in"][1].setInput( result["Merge"]["out"] )
	result["Switch"]["index"].setValue( 1 )
	result["Switch"]["enabled"].setInput( result["enabled"] )

	result["out"] = GafferScene.ScenePlug( direction = Gaffer.Plug.Direction.Out, flags = Gaffer.Plug.Flags.Default | Gaffer.Plug.Flags.Dynamic )
	result["out"].setInput( result["Switch"]["out"] )
	Gaffer.Metadata.registerValue( result["out"], "description", "The file's materials, one location each, for the `Library` node." )

	for i, b in enumerate( materialBoxes ) :
		GafferUSD.USDShaderAlgo.setPosition( b, imath.V2f( 16 * ( i - 0.5 * ( len( materialBoxes ) - 1 ) ), 12 ) )
	GafferUSD.USDShaderAlgo.setPosition( result["Merge"], imath.V2f( 0, 0 ) )
	GafferUSD.USDShaderAlgo.setPosition( result["Switch"], imath.V2f( 0, -8 ) )

	# Connect to the Library Group, in the place of the Box replaced.

	inputs.insert( index, result["out"] )
	__setInputs( library, inputs )

	# Above the Library Group, in a row.

	if position is None :
		origin = library["__uiPosition"].getValue() if "__uiPosition" in library else imath.V2f( 0 )
		xs = [ b["__uiPosition"].getValue().x for b in others if "__uiPosition" in b ]
		position = imath.V2f( max( xs ) + 20 if xs else origin.x, origin.y + 14 )
	GafferUSD.USDShaderAlgo.setPosition( result, position )

	return result

## Removes `row` from the `files` plug of `box`, and the materials loaded from
# its file.
def removeFile( box, row ) :

	old = fileBox( box, row )
	if old is not None :
		library = box["Library"]
		inputs = [ p.getInput() for p in library["in"] if p.getInput() is not None and not p.getInput().node().isSame( old ) ]
		box.removeChild( old )
		__setInputs( library, inputs )

	box["files"].removeChild( row )

## Points the materials loaded for `row` at the file its row names now,
# keeping the edits made to them : for when the asset folder has moved.
# Absolute paths in their string parameters (textures, mostly) that point
# where the old file was are changed to the same place relative to the new
# file, where that exists. Returns `( relinked, missing )`, the paths changed
# and those that exist neither where they were nor at the new place, each a
# list of `( plug, oldValue, newValue )`.
def relinkFile( box, row ) :

	loaded = fileBox( box, row )
	if loaded is None :
		raise RuntimeError( "The file isn't loaded yet. Reload it instead." )

	oldFileName = Gaffer.Metadata.value( loaded, "materialXLibrary:fileName" )
	newFileName = row["fileName"].getValue()
	if not os.path.isfile( newFileName ) :
		raise RuntimeError( 'File "{}" does not exist'.format( newFileName ) )

	oldDirectory = os.path.dirname( oldFileName )
	newDirectory = os.path.dirname( newFileName )

	relinked = []
	missing = []
	plugs = [ p for node in Gaffer.Node.RecursiveRange( loaded ) for p in Gaffer.StringPlug.RecursiveRange( node ) ]
	for plug in plugs :
		if plug.direction() != Gaffer.Plug.Direction.In or plug.getInput() is not None or Gaffer.MetadataAlgo.readOnly( plug ) :
			continue
		value = plug.getValue()
		if not value or not os.path.isabs( value ) :
			continue
		newValue = pathlib.Path( os.path.normpath( os.path.join( newDirectory, os.path.relpath( value, oldDirectory ) ) ) ).as_posix()
		if newValue == value :
			continue
		if __pathExists( newValue ) :
			plug.setValue( newValue )
			relinked.append( ( plug, value, newValue ) )
		elif not __pathExists( value ) :
			missing.append( ( plug, value, newValue ) )

	Gaffer.Metadata.registerValue( loaded, "materialXLibrary:fileName", newFileName )
	for b in [ loaded ] + list( loaded.children( Gaffer.Box ) ) :
		description = Gaffer.Metadata.value( b, "description" )
		if description :
			Gaffer.Metadata.registerValue( b, "description", description.replace( "`{}`".format( oldFileName ), "`{}`".format( newFileName ) ) )

	for plug, value, newValue in missing :
		IECore.msg(
			IECore.Msg.Level.Warning, "MaterialXLibrary",
			'{} : "{}" not found, nor "{}"'.format( plug.relativeName( box ), value, newValue )
		)

	return relinked, missing

## True if `path` exists, or for a texture path with a UDIM or UV tile token,
# if a tile does.
def __pathExists( path ) :

	if re.search( r"<UDIM>|<UVTILE>|<u>|<v>|<U>|<V>|%\(UDIM\)d", path ) :
		import glob
		pattern = re.sub( r"<UDIM>|<UVTILE>|<u>|<v>|<U>|<V>|%\(UDIM\)d", "*", glob.escape( path ) )
		return bool( glob.glob( pattern ) )

	return os.path.exists( path )

## Loads every file again.
def reloadAll( box ) :

	for row in box["files"] :
		reloadFile( box, row )

## The Box with the materials loaded for `row`, or None.
def fileBox( box, row ) :

	for b in fileBoxes( box ) :
		if Gaffer.Metadata.value( b, "materialXLibrary:fileRow" ) == row.getName() :
			return b

	return None

## The Boxes made by `reloadFile()`, one per file.
def fileBoxes( box ) :

	return [ b for b in box.children( Gaffer.Box ) if Gaffer.Metadata.value( b, "materialXLibrary:fileRow" ) ]

## The Boxes for the materials loaded from files, in order.
def loadedMaterials( box ) :

	return [ m for b in fileBoxes( box ) for m in b.children( Gaffer.Box ) ]

## A message for the state of `row` when it needs attention, or "" : not
# loaded yet, its path changed, or its file changed on disk since loaded.
def fileStatus( box, row ) :

	fileName = row["fileName"].getValue()
	loaded = fileBox( box, row )
	if loaded is None :
		return "Not loaded. Reload to load it."
	if Gaffer.Metadata.value( loaded, "materialXLibrary:fileName" ) != fileName :
		return (
			"The path changed since loaded. Relink to point the materials' textures at the new folder, "
			"keeping the edits, or Reload to load the new file (edits are lost)."
		)
	if not os.path.isfile( fileName ) :
		return "The file no longer exists."
	if __checksum( fileName ) != Gaffer.Metadata.value( loaded, "materialXLibrary:checksum" ) :
		return "The file changed on disk since loaded. Reload to update (edits are lost)."

	return ""

## Returns a new library Box with the materials of `fileNames`, without the
# starter material. Without `fileNames`, asks for files, and returns None if
# cancelled.
def importFiles( fileNames = None, parentWindow = None ) :

	if fileNames is None :
		fileNames = _chooseFiles( parentWindow )
		if not fileNames :
			return None

	box = create( starter = False )
	addFiles( box, fileNames )
	return box

# The "Load from File" button of libraries made before the `files` rows.
def _loadFromFileClicked( box, button ) :

	raise RuntimeError(
		"This library was made by an earlier version, with a single MaterialX File. "
		"Its loaded materials still work. To load files, make a new MaterialX Library and use \"Add Files...\"."
	)

## Writes the materials of the library `box` to `.mtlx` files, as the
# MaterialX Writer does : all in `fileName`, or one per material when it
# contains `${material}`. Only the library's own materials are written, not
# those of its input. Returns the files written. The file name is kept, to
# be offered by the next export.
def exportMaterials( box, fileName, absoluteTextures = False ) :

	# With "/" separators, as `Context.substitute()` takes `\` as an escape.
	fileName = pathlib.Path( fileName ).as_posix()

	if "Library" not in box :
		raise RuntimeError( "This library was made by an earlier version : make a new MaterialX Library to export its materials." )

	scene = box["Library"]["out"]
	script = box.scriptNode()
	context = Gaffer.Context( script.context() ) if script is not None else Gaffer.Context()

	def materialFileName( material ) :
		c = Gaffer.Context( context )
		c["material"] = material
		return c.substitute( fileName )

	with context :
		paths = GafferScene.SceneAlgo.findAllWithAttribute( scene, "usd:schemaType", IECore.StringData( "Material" ) ).paths()
		if not paths :
			raise RuntimeError( "The library has no materials to export." )
		documents = GafferUSD.MaterialXWriter.writeDocuments(
			scene, paths, materialFileName,
			absoluteTextures = absoluteTextures,
			messageContext = box.relativeName( script ) if script is not None else box.getName(),
		)
		if not documents :
			raise RuntimeError( "None of the library's materials could be exported : see the Messages." )
		result = GafferUSD.MaterialXWriter.writeFiles( documents )

	Gaffer.Metadata.registerValue( box, "materialXLibrary:exportFileName", fileName )
	return result

def _chooseExportFile( box, parentWindow = None ) :

	previous = Gaffer.Metadata.value( box, "materialXLibrary:exportFileName" ) or ""
	path = Gaffer.FileSystemPath(
		previous or os.path.join( os.getcwd(), box.getName() + ".mtlx" ),
		filter = Gaffer.FileSystemPath.createStandardFilter( [ "mtlx" ], "Show only MaterialX files" )
	)
	dialogue = GafferUI.PathChooserDialogue(
		path, title = "Export MaterialX Materials", confirmLabel = "Export", valid = False, leaf = True,
		bookmarks = GafferUI.Bookmarks.acquire( parentWindow, category = "materialX" ) if parentWindow is not None else None
	)
	chosen = dialogue.waitForPath( parentWindow = parentWindow )
	if chosen is None :
		return None
	fileName = str( chosen )
	if not fileName.endswith( ".mtlx" ) :
		fileName += ".mtlx"
	return fileName

def _chooseFiles( parentWindow = None ) :

	path = Gaffer.FileSystemPath(
		os.getcwd(),
		filter = Gaffer.FileSystemPath.createStandardFilter( [ "mtlx", "usd", "usda", "usdc", "usdz" ], "Show only MaterialX and USD files" )
	)
	dialogue = GafferUI.PathChooserDialogue(
		path, title = "Add MaterialX Files", confirmLabel = "Add", allowMultipleSelection = True, valid = True, leaf = True,
		bookmarks = GafferUI.Bookmarks.acquire( parentWindow, category = "materialX" ) if parentWindow is not None else None
	)
	paths = dialogue.waitForPaths( parentWindow = parentWindow )
	return [ str( p ) for p in paths ] if paths else None

## `( checksum, [ ( path, { attributeName : ShaderNetwork } ) ] )` for the
# material locations in the file, in hierarchy order.
def __readMaterials( fileName ) :

	# Read the file as it is now. USD keeps the layers of open files in a
	# registry, and gives open layers to new readers rather than reading the
	# file again, so a file changed since a SceneReader read it would load
	# unchanged. A layer opened with file format arguments is a separate
	# entry, read afresh, and keeps the file's path to resolve relative paths
	# (such as textures) from.
	from pxr import Sdf, Usd
	import IECoreUSD

	checksum = __checksum( fileName )
	layer = Sdf.Layer.FindOrOpen( fileName, { "gafferMaterialXLibrary" : checksum } )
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
	return checksum, result

## Connects `inputs` to the `in` plugs of `node`, in order, and nothing else.
def __setInputs( node, inputs ) :

	for p in node["in"] :
		p.setInput( None )
	for i, plug in enumerate( inputs ) :
		if len( node["in"] ) <= i :
			node["in"].resize( i + 1 )
		node["in"][i].setInput( plug )

def __checksum( fileName ) :

	with open( fileName, "rb" ) as f :
		return str( zlib.crc32( f.read() ) )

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

def __materialBox( parent, path, networks, fileName, materialName ) :

	result = Gaffer.Box( __nodeName( materialName ) )
	parent.addChild( result )
	Gaffer.Metadata.registerValue(
		result, "description",
		"Material `{}` loaded from `{}`. Enter the Box to edit its MaterialX shader nodes; "
		"reloading the file replaces it, losing the edits.".format( path, fileName )
	)
	MaterialXUI.registerBox( result, "LoadedMaterial", "MaterialX Material" )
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
	Gaffer.Metadata.registerValue( result["out"], "description", "The material's location, with its shaders assigned." )

	GafferUSD.USDShaderAlgo.layoutShaderNodes( result, networks, nodes )
	GafferUSD.USDShaderAlgo.setPosition( result["Group"], imath.V2f( 30, 12 ) )
	GafferUSD.USDShaderAlgo.setPosition( result["MaterialLocationFilter"], imath.V2f( 45, 6 ) )
	for i, assignment in enumerate( assignments ) :
		GafferUSD.USDShaderAlgo.setPosition( assignment, imath.V2f( 30, -12 * i ) )

	return result

def __nodeName( name ) :

	name = re.sub( r"\W", "_", name ) or "material"
	return "_" + name if name[0].isdigit() else name

##########################################################################
# Node Editor widget for the `files` plug
##########################################################################

## A row per file : on/off, path, a warning when it needs reloading, Reload
# and Remove buttons, then "Add Files..." and "Reload All".
class _FilesWidget( GafferUI.Widget ) :

	def __init__( self, node, **kw ) :

		self.__column = GafferUI.ListContainer( spacing = 4 )
		GafferUI.Widget.__init__( self, self.__column, **kw )

		self.__node = node
		self.__rows = GafferUI.ListContainer( spacing = 4 )
		self.__column.append( self.__rows )

		with GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 4 ) as buttons :
			GafferUI.Spacer( imath.V2i( 1 ), parenting = { "expand" : True } )
			addButton = GafferUI.Button( "Add Files...", toolTip = "Load MaterialX or USD files, each as a new row." )
			addButton.clickedSignal().connect( Gaffer.WeakMethod( self.__addClicked ) )
			reloadAllButton = GafferUI.Button( "Reload All", toolTip = "Load every file again. Edits to their materials are lost." )
			reloadAllButton.clickedSignal().connect( Gaffer.WeakMethod( self.__reloadAllClicked ) )
		self.__column.append( buttons )

		node["files"].childAddedSignal().connect( Gaffer.WeakMethod( self.__childrenChanged ) )
		node["files"].childRemovedSignal().connect( Gaffer.WeakMethod( self.__childrenChanged ) )
		node.childAddedSignal().connect( Gaffer.WeakMethod( self.__childrenChanged ) )
		node.childRemovedSignal().connect( Gaffer.WeakMethod( self.__childrenChanged ) )
		node.plugSetSignal().connect( Gaffer.WeakMethod( self.__plugSet ) )
		self.visibilityChangedSignal().connect( Gaffer.WeakMethod( self.__visibilityChanged ) )

		self.__statusImages = {}
		self.__relinkButtons = {}
		self.__rebuild()

	## The rows' warnings, `{ rowName : message }`, for testing.
	def _statuses( self ) :

		return { name : image.getToolTip() if image.getVisible() else "" for name, image in self.__statusImages.items() }

	def __childrenChanged( self, parent, child ) :

		self.__rebuild()

	def __plugSet( self, plug ) :

		if self.__node["files"].isAncestorOf( plug ) :
			self.__updateStatuses()

	def __visibilityChanged( self, widget ) :

		if self.visible() :
			# Check the files again, as they may have changed on disk.
			self.__updateStatuses()

	@GafferUI.LazyMethod()
	def __rebuild( self ) :

		self.__statusImages = {}
		self.__relinkButtons = {}
		rows = []
		for row in self.__node["files"] :
			with GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 4 ) as rowWidget :
				GafferUI.BoolPlugValueWidget( row["enabled"] )
				GafferUI.PlugValueWidget.create( row["fileName"] )._qtWidget().setMinimumWidth( 250 )
				self.__statusImages[row.getName()] = GafferUI.Image( "warningSmall.png" )
				relinkButton = GafferUI.Button(
					"Relink", hasFrame = False,
					toolTip = "The path changed since the file was loaded : point the materials' textures at the new folder, keeping the edits."
				)
				relinkButton.clickedSignal().connect( functools.partial( Gaffer.WeakMethod( self.__relinkClicked ), row = row ) )
				self.__relinkButtons[row.getName()] = relinkButton
				reloadButton = GafferUI.Button( image = "refresh.png", hasFrame = False, toolTip = "Load the file again. Edits to its materials are lost." )
				reloadButton.clickedSignal().connect( functools.partial( Gaffer.WeakMethod( self.__reloadClicked ), row = row ) )
				removeButton = GafferUI.Button( image = "deleteSmall.png", hasFrame = False, toolTip = "Remove the file and its materials." )
				removeButton.clickedSignal().connect( functools.partial( Gaffer.WeakMethod( self.__removeClicked ), row = row ) )
			rows.append( rowWidget )

		self.__rows[:] = rows
		self.__updateStatuses()

	def __updateStatuses( self ) :

		for row in self.__node["files"] :
			image = self.__statusImages.get( row.getName() )
			if image is None :
				continue
			status = fileStatus( self.__node, row )
			image.setToolTip( status )
			image.setVisible( bool( status ) )
			loaded = fileBox( self.__node, row )
			self.__relinkButtons[row.getName()].setVisible(
				loaded is not None and Gaffer.Metadata.value( loaded, "materialXLibrary:fileName" ) != row["fileName"].getValue()
			)

	def __scriptNode( self ) :

		return self.__node.scriptNode()

	def __do( self, title, f ) :

		with GafferUI.ErrorDialogue.ErrorHandler( title = title, parentWindow = self.ancestor( GafferUI.Window ) ) :
			with Gaffer.UndoScope( self.__scriptNode() ) :
				f()
		self.__updateStatuses()

	def __addClicked( self, button ) :

		fileNames = _chooseFiles( self.ancestor( GafferUI.Window ) )
		if fileNames :
			self.__do( "Add Files", lambda : addFiles( self.__node, fileNames ) )

	def __reloadClicked( self, button, row ) :

		if fileBox( self.__node, row ) is not None :
			confirm = GafferUI.ConfirmationDialogue(
				"Reload File",
				"Load {} again ? Edits to its materials are lost (Undo restores them).".format( os.path.basename( row["fileName"].getValue() ) ),
				confirmLabel = "Reload",
			)
			if not confirm.waitForConfirmation( parentWindow = self.ancestor( GafferUI.Window ) ) :
				return

		self.__do( "Reload File", lambda : reloadFile( self.__node, row ) )

	def __relinkClicked( self, button, row ) :

		def relink() :
			relinked, missing = relinkFile( self.__node, row )
			if missing :
				raise RuntimeError(
					"Relinked {} paths. {} were found neither where they were nor in the new folder :\n\n{}".format(
						len( relinked ), len( missing ), "\n".join( m[1] for m in missing )
					)
				)

		self.__do( "Relink File", relink )

	def __removeClicked( self, button, row ) :

		self.__do( "Remove File", lambda : removeFile( self.__node, row ) )

	def __reloadAllClicked( self, button ) :

		if not len( self.__node["files"] ) :
			return

		confirm = GafferUI.ConfirmationDialogue(
			"Reload All",
			"Load all {} files again ? Edits to their materials are lost (Undo restores them).".format( len( self.__node["files"] ) ),
			confirmLabel = "Reload All",
		)
		if confirm.waitForConfirmation( parentWindow = self.ancestor( GafferUI.Window ) ) :
			self.__do( "Reload All", lambda : reloadAll( self.__node ) )

##########################################################################
# Node Editor widget for exporting, at the end of the Settings tab
##########################################################################

class _ExportWidget( GafferUI.Widget ) :

	def __init__( self, node, **kw ) :

		column = GafferUI.ListContainer( spacing = 8 )
		GafferUI.Widget.__init__( self, column, **kw )

		self.__node = node
		with column :
			GafferUI.Divider()
			with GafferUI.ListContainer( GafferUI.ListContainer.Orientation.Horizontal, spacing = 4 ) :
				GafferUI.Spacer( imath.V2i( 1 ), imath.V2i( 999999, 1 ), parenting = { "expand" : True } )
				exportButton = GafferUI.Button(
					"Export Materials...",
					toolTip = "Write the library's materials to a `.mtlx` file, or a file per material with `${material}` in its name. Texture paths are written relative to the file."
				)
				exportButton.clickedSignal().connect( Gaffer.WeakMethod( self.__exportClicked ) )

	def __exportClicked( self, button ) :

		window = self.ancestor( GafferUI.Window )
		fileName = _chooseExportFile( self.__node, parentWindow = window )
		if fileName is None :
			return

		with GafferUI.ErrorDialogue.ErrorHandler(
			title = "Export Failed", parentWindow = window,
			handleErrorMessages = False, handleWarningMessages = False
		) :
			with IECore.CapturingMessageHandler() as messages :
				written = exportMaterials( self.__node, fileName )
			# Pass the warnings on to the Messages too.
			for m in messages.messages :
				IECore.msg( m.level, m.context, m.message )
			text = "Wrote :\n\n" + "\n".join( written )
			if messages.messages :
				text += "\n\nWarnings :\n\n" + "\n".join( m.message for m in messages.messages )
			GafferUI.ConfirmationDialogue(
				"MaterialX Materials Exported", text, confirmLabel = "OK", cancelLabel = None
			).waitForConfirmation( parentWindow = window )

# Registered for all Boxes, so that libraries made by earlier versions get it
# too. PlugLayout skips custom widgets with an empty type.
def __exportWidgetType( box ) :

	return "GafferUSDUI.MaterialXLibrary._ExportWidget" if MaterialXUI._helpPage( box ) == "MaterialXLibrary" else ""

Gaffer.Metadata.registerValue( Gaffer.Box, "layout:customWidget:exportMaterials:widgetType", __exportWidgetType )
Gaffer.Metadata.registerValue( Gaffer.Box, "layout:customWidget:exportMaterials:section", "Settings" )
# Last, after the plug creator that Gaffer.BoxUI places at -2 (hidden by MaterialXUI).
Gaffer.Metadata.registerValue( Gaffer.Box, "layout:customWidget:exportMaterials:index", -1 )
