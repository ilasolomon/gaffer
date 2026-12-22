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

import imath

import IECore
import IECoreScene

import Gaffer
import GafferDispatch
import GafferScene

import MaterialX

## Writes the MaterialX materials of a scene to `.mtlx` files : a
# `surfacematerial` per Material location, its shaders at the top of the
# document and the nodes feeding them in a `nodegraph`. Only MaterialX
# networks are written, with the inputs that differ from the node
# definitions. Optionally, the material bindings are written as a `look`.
class MaterialXWriter( GafferDispatch.TaskNode ) :

	# Values of the `textures` plug.
	class TextureMode :
		Relative = 0
		Absolute = 1

	def __init__( self, name = "MaterialXWriter" ) :

		GafferDispatch.TaskNode.__init__( self, name )

		self["in"] = GafferScene.ScenePlug()
		self["filter"] = GafferScene.FilterPlug()
		self["fileName"] = Gaffer.StringPlug()
		self["textures"] = Gaffer.IntPlug( defaultValue = self.TextureMode.Relative, minValue = 0, maxValue = 1 )
		self["includeLooks"] = Gaffer.BoolPlug()
		self["out"] = GafferScene.ScenePlug( direction = Gaffer.Plug.Direction.Out )
		self["out"].setInput( self["in"] )

	def hash( self, context ) :

		scene = self["in"].source()
		if not self["fileName"].getValue() or scene.isSame( self["in"] ) :
			return IECore.MurmurHash()

		h = GafferDispatch.TaskNode.hash( self, context )
		h.append( self["fileName"].hash() )
		h.append( self["filter"].hash() )
		h.append( self["textures"].hash() )
		h.append( self["includeLooks"].hash() )
		# As SceneWriter, which can't hash the whole scene either.
		h.append( scene.fullName() )
		h.append( context.hash() )
		return h

	def execute( self ) :

		if not self["fileName"].getValue() :
			return

		documents = writeDocuments(
			self["in"], self.__materialPaths(),
			lambda material : self.__fileName( material ),
			absoluteTextures = self["textures"].getValue() == self.TextureMode.Absolute,
			includeLooks = self["includeLooks"].getValue(),
			messageContext = self.fullName(),
		)

		writeFiles( documents )

	def __fileName( self, material ) :

		with Gaffer.Context( Gaffer.Context.current() ) as context :
			context["material"] = material
			return self["fileName"].getValue()

	def __materialPaths( self ) :

		if self["filter"].getInput() is None :
			paths = GafferScene.SceneAlgo.findAllWithAttribute( self["in"], "usd:schemaType", IECore.StringData( "Material" ) )
		else :
			paths = IECore.PathMatcher()
			GafferScene.SceneAlgo.matchingPaths( self["filter"], self["in"], paths )
		return paths.paths()

IECore.registerRunTimeTyped( MaterialXWriter, typeName = "GafferUSD::MaterialXWriter" )

##########################################################################
# Conversion
##########################################################################

__outputs = ( ( "mtlx:surface", "surfaceshader" ), ( "mtlx:displacement", "displacementshader" ), ( "mtlx:volume", "volumeshader" ) )
# The nodes written at the top of the document : the others go in the
# material's nodegraph.
__shaderTypes = { "surfaceshader", "displacementshader", "volumeshader", "lightshader", "material" }
__bindingAttributes = ( "usd:material:binding", "usd:material:binding:full" )

@functools.cache
def _libraries() :

	result = MaterialX.createDocument()
	searchPath = MaterialX.FileSearchPath( os.environ.get( "PXR_MTLX_STDLIB_SEARCH_PATHS", "" ) )
	MaterialX.loadLibraries( [ "libraries" ], searchPath, result )
	return result

def __componentCount( mxType ) :

	return {
		"vector2" : 2, "vector3" : 3, "vector4" : 4, "color3" : 3, "color4" : 4,
		"matrix33" : 9, "matrix44" : 16,
	}.get( mxType, 1 )

## Returns `value` (IECore Data) as a MaterialX value string of type `mxType`,
# or None if it can't be written as that type.
def _valueString( value, mxType ) :

	v = value.value if hasattr( value, "value" ) else None
	if v is None :
		return None

	if mxType in ( "string", "filename" ) :
		return str( v )
	elif mxType == "boolean" :
		return "true" if v else "false"
	elif mxType == "integer" :
		return str( int( v ) )
	elif mxType == "float" :
		return "{:.7g}".format( float( v ) )

	n = __componentCount( mxType )
	if n == 1 :
		return None
	if isinstance( v, ( imath.M33f, imath.M44f, imath.M33d, imath.M44d ) ) :
		size = 3 if n == 9 else 4
		components = [ v[i][j] for i in range( size ) for j in range( size ) ]
	else :
		try :
			components = [ v[i] for i in range( n ) ]
		except Exception :
			return None
	return ", ".join( "{:.7g}".format( float( c ) ) for c in components )

def __isEmptyValue( valueString, mxType ) :

	if mxType in ( "string", "filename" ) :
		return valueString == ""
	try :
		return all( float( c ) == 0 for c in valueString.split( "," ) )
	except ValueError :
		return valueString in ( "", "false" )

## True if `valueString` is the default of `nodeDefInput`. Inputs without a
# default, such as those MaterialX fills in from the geometry (`texcoord`,
# `normal`), compare with the empty value of their type : that is what Gaffer
# gives them when nothing was authored, and writing it would turn a
# geometric property into a constant.
def __isDefault( valueString, nodeDefInput ) :

	mxType = nodeDefInput.getType()
	default = nodeDefInput.getValueString()
	if not default :
		return __isEmptyValue( valueString, mxType )
	if mxType in ( "string", "filename" ) :
		return valueString == default
	try :
		value = MaterialX.createValueFromStrings( valueString, mxType )
		value = value.getData() if hasattr( value, "getData" ) else value
		return value == nodeDefInput.getValue()
	except Exception :
		return valueString == default

def __message( context, text ) :

	IECore.msg( IECore.Msg.Level.Warning, context, text )

## Builds the MaterialX documents for the materials at `materialPaths` of
# `scene`. `fileNameFunction( materialName )` gives the file each is written
# to. Returns `{ fileName : document }`. Materials that aren't MaterialX are
# skipped with a warning, as are invalid documents' problems reported.
def writeDocuments( scene, materialPaths, fileNameFunction, absoluteTextures = False, includeLooks = False, messageContext = "MaterialXWriter" ) :

	documents = {}
	# Material path -> ( fileName, document, materialName ).
	written = {}
	takenNames = {}

	for path in sorted( materialPaths ) :

		attributes = scene.attributes( path )
		networks = [ ( attributes[a], mxType ) for a, mxType in __outputs if isinstance( attributes.get( a ), IECoreScene.ShaderNetwork ) ]
		if not networks :
			__message( messageContext, 'Skipping "{}" : it has no MaterialX shaders'.format( path ) )
			continue

		baseName = MaterialX.createValidName( path.rpartition( "/" )[2] )
		fileName = fileNameFunction( baseName )
		document = documents.get( fileName )
		if document is None :
			document = MaterialX.createDocument()
			document.setColorSpace( "lin_rec709" )
			documents[fileName] = document

		name = baseName
		taken = takenNames.setdefault( fileName, set() )
		if name in taken :
			i = 1
			while name in taken or document.getChild( name ) :
				name = "{}{}".format( baseName, i )
				i += 1
			__message( messageContext, 'Material "{}" is named like another in "{}" : written as "{}"'.format( path, fileName, name ) )
		taken.add( name )

		try :
			material = __writeMaterial( document, name, networks, os.path.dirname( fileName ), absoluteTextures, messageContext, path )
		except _NotMaterialX as e :
			__message( messageContext, 'Skipping "{}" : {}'.format( path, e ) )
			taken.discard( name )
			continue

		written[path] = ( fileName, document, material.getName() )

	if includeLooks and written :
		__writeLooks( scene, written )

	for fileName, document in list( documents.items() ) :
		if not document.getMaterialNodes() :
			del documents[fileName]
			continue
		check = MaterialX.createDocument()
		check.copyContentFrom( document )
		check.importLibrary( _libraries() )
		valid, problems = check.validate()
		if not valid :
			__message( messageContext, 'The MaterialX document for "{}" is not valid :\n{}'.format( fileName, problems.strip() ) )

	return documents

## Writes the documents returned by `writeDocuments()`, creating directories
# as needed. Returns the file names written, sorted.
def writeFiles( documents ) :

	for fileName, document in documents.items() :
		os.makedirs( os.path.dirname( fileName ) or ".", exist_ok = True )
		MaterialX.writeToXmlFile( document, fileName )
	return sorted( documents.keys() )

class _NotMaterialX( Exception ) :

	pass

def __writeMaterial( document, name, networks, directory, absoluteTextures, messageContext, path ) :

	libraries = _libraries()
	material = document.addMaterialNode( name )
	nodeGraph = None

	for network, mxOutputType in networks :

		# Handle -> ( node definition, node, isShader ).
		nodes = {}
		handles = list( network.shaders().keys() )
		shortNames = [ h.rpartition( "/" )[2] for h in handles ]

		for handle, shortName in zip( handles, shortNames ) :
			shader = network.getShader( handle )
			nodeDef = libraries.getNodeDef( shader.name )
			if nodeDef is None :
				raise _NotMaterialX( 'shader "{}" ("{}") is not a MaterialX node'.format( handle, shader.name ) )
			isShader = nodeDef.getType() in __shaderTypes
			if isShader :
				parent = document
				nodeName = "{}_{}".format( name, shortName if shortNames.count( shortName ) == 1 else handle )
			else :
				if nodeGraph is None :
					nodeGraph = document.addNodeGraph( document.createValidChildName( "NG_" + name ) )
				parent = nodeGraph
				nodeName = shortName if shortNames.count( shortName ) == 1 else handle
			nodeName = parent.createValidChildName( MaterialX.createValidName( nodeName ) )
			node = parent.addNode( nodeDef.getNodeString(), nodeName, nodeDef.getType() )
			node.setNodeDefString( nodeDef.getName() )
			nodes[handle] = ( nodeDef, node, isShader )

		for handle, ( nodeDef, node, isShader ) in nodes.items() :
			shader = network.getShader( handle )
			connections = { str( c.destination.name ) : c.source for c in network.inputConnections( handle ) }

			for inputName in sorted( set( list( shader.parameters.keys() ) + list( connections.keys() ) ) ) :
				if inputName.endswith( "_colorspace" ) :
					continue
				nodeDefInput = nodeDef.getActiveInput( inputName )
				if nodeDefInput is None :
					__message( messageContext, 'Skipping input "{}" of "{}" in "{}" : "{}" has no such input'.format( inputName, handle, path, nodeDef.getName() ) )
					continue
				mxType = nodeDefInput.getType()

				source = connections.get( inputName )
				if source is not None :
					sourceDef, sourceNode, sourceIsShader = nodes[source.shader]
					input = node.addInput( inputName, mxType )
					outputName = str( source.name )
					multiOutput = len( sourceDef.getActiveOutputs() ) > 1
					if sourceIsShader or not isShader :
						# Both at the top, or both in the nodegraph.
						input.setNodeName( sourceNode.getName() )
						if multiOutput :
							input.setOutputString( outputName )
					else :
						# A shader reading from the nodegraph, through one of its outputs.
						graphOutput = __nodeGraphOutput( nodeGraph, sourceNode, outputName if multiOutput else "", mxType )
						input.setNodeGraphString( nodeGraph.getName() )
						input.setOutputString( graphOutput.getName() )
					continue

				value = shader.parameters[inputName]
				valueString = _valueString( value, mxType )
				if valueString is None :
					__message( messageContext, 'Skipping input "{}" of "{}" in "{}" : can\'t write {} as "{}"'.format( inputName, handle, path, type( value ).__name__, mxType ) )
					continue

				colorSpace = shader.parameters.get( inputName + "_colorspace" )
				if colorSpace is None and __isDefault( valueString, nodeDefInput ) :
					continue

				if mxType == "filename" and valueString :
					valueString = __texturePath( valueString, directory, absoluteTextures )

				input = node.addInput( inputName, mxType )
				input.setValueString( valueString )
				if colorSpace is not None and str( colorSpace.value ) :
					input.setColorSpace( str( colorSpace.value ) )

		output = network.getOutput()
		outputNode = nodes[output.shader]
		if not outputNode[2] :
			raise _NotMaterialX( 'the output of its "{}" network, "{}", is not a shader'.format( mxOutputType, output.shader ) )
		materialInput = material.addInput( mxOutputType, mxOutputType )
		materialInput.setNodeName( outputNode[1].getName() )

	return material

def __nodeGraphOutput( nodeGraph, sourceNode, outputName, mxType ) :

	for output in nodeGraph.getOutputs() :
		if output.getNodeName() == sourceNode.getName() and output.getOutputString() == outputName :
			return output

	result = nodeGraph.addOutput( nodeGraph.createValidChildName( "out_" + sourceNode.getName() + ( "_" + outputName if outputName else "" ) ), mxType )
	result.setNodeName( sourceNode.getName() )
	if outputName :
		result.setOutputString( outputName )
	return result

def __texturePath( path, directory, absolute ) :

	if absolute :
		result = os.path.abspath( os.path.join( directory, path ) ) if directory and not os.path.isabs( path ) else path
	elif os.path.isabs( path ) and directory :
		try :
			result = os.path.relpath( path, os.path.abspath( directory ) )
		except ValueError :
			# On another drive, on Windows.
			result = path
	else :
		result = path

	# MaterialX documents use "/" separators on every platform.
	return result.replace( os.sep, "/" ) if os.sep != "/" else result

def __writeLooks( scene, written ) :

	# Bound location -> material path, for the materials written.
	bindings = {}
	def bound( scene, path ) :
		attributes = scene["attributes"].getValue()
		for name in __bindingAttributes :
			binding = attributes.get( name )
			if binding is not None and binding.value in written :
				bindings[path] = binding.value
				return True
		return False

	GafferScene.SceneAlgo.findAll( scene, bound )

	looks = {}
	for location, materialPath in sorted( bindings.items() ) :
		fileName, document, materialName = written[materialPath]
		look = looks.get( fileName )
		if look is None :
			look = looks[fileName] = document.addLook( "default" )
		assign = look.addMaterialAssign( look.createValidChildName( "MA_" + MaterialX.createValidName( location.strip( "/" ) ) ), materialName )
		assign.setGeom( location )

# For writing without a node, as the MaterialX Library's "Export Materials..." does.
MaterialXWriter.writeDocuments = staticmethod( writeDocuments )
MaterialXWriter.writeFiles = staticmethod( writeFiles )
