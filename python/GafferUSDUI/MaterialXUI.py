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

## The look of Gaffer[X]'s MaterialX nodes in the UI : the help pages their
# Node Editor info button opens, the MaterialX icon on their Boxes, and a dark
# MaterialX blue in the Graph Editor. MaterialX shader nodes get the same blue,
# a description from their node definition, and a link to the MaterialX
# specification.

import functools
import os
import pathlib

import imath

import IECore

import Gaffer
import GafferUI
import GafferUSD

## The Graph Editor colour : a darker version of the MaterialX logo's blue.
color = imath.Color3f( 0.05, 0.28, 0.36 )
## The Box icon : the MaterialX logo's emblem, from `python/GafferUSDUI/images`.
icon = "materialXNode.png"

__imagesDir = os.path.join( os.path.dirname( __file__ ), "images" )
if __imagesDir not in os.environ.get( "GAFFERUI_IMAGE_PATHS", "" ).split( os.pathsep ) :
	os.environ["GAFFERUI_IMAGE_PATHS"] = os.pathsep.join( p for p in ( os.environ.get( "GAFFERUI_IMAGE_PATHS" ), __imagesDir ) if p )

__helpPageKey = "materialX:helpPage"

## A `file://` URL for a page of `python/GafferUSDUI/help`, eg. "MaterialXLibrary",
# or "" if it isn't installed.
def helpURL( page ) :

	fileName = pathlib.Path( __file__ ).parent / "help" / ( page + ".html" )
	# `as_uri()` rather than "file://" + fileName, which isn't a URL on Windows.
	return fileName.as_uri() if fileName.is_file() else ""

## Gives `box` the MaterialX icon and colour, `page` of the help as its
# documentation, and `typeLabel` as the type the Node Editor shows for it in
# place of "Box".
def registerBox( box, page, typeLabel ) :

	Gaffer.Metadata.registerValue( box, __helpPageKey, page )
	Gaffer.Metadata.registerValue( box, "typeLabel", typeLabel )
	Gaffer.Metadata.registerValue( box, "icon", icon )
	Gaffer.Metadata.registerValue( box, "nodeGadget:color", color )

def __defaultDocumentationURL( node ) :

	# As registered for `Gaffer.Node` by GafferUI.NodeUI.
	fileName = os.path.expandvars( "$GAFFER_ROOT/doc/gaffer/html/Reference/NodeReference/" + node.typeName().replace( "::", "/" ) + ".html" )
	return "file://" + fileName if os.path.isfile( fileName ) else ""

# The Boxes made by the MaterialX Library and Container : `{ helpPage : typeLabel }`.
__typeLabels = {
	"MaterialXLibrary" : "MaterialX Library",
	"LibraryNode" : "MaterialX Library Scope",
	"MaterialXContainer" : "MaterialX Container",
	"LoadedFile" : "MaterialX File",
	"LoadedMaterial" : "MaterialX Material",
}

def __isLibrary( box ) :

	return isinstance( box, Gaffer.Box ) and all( n in box for n in ( "Library", "name", "parent", "out" ) ) and (
		"files" in box or "fileName" in box or Gaffer.Metadata.value( box, __helpPageKey ) == "MaterialXLibrary"
	)

## The help page of `box` if it is one of the MaterialX Boxes, or None.
# Boxes made before they were registered by `registerBox()` are recognised
# by their contents, so scripts saved earlier get their UI too.
def _helpPage( box ) :

	page = Gaffer.Metadata.value( box, __helpPageKey )
	if page :
		return page

	if Gaffer.Metadata.value( box, "materialXLibrary:fileRow" ) :
		return "LoadedFile"
	if Gaffer.Metadata.value( box, "materialXLibrary:fileName" ) :
		# A material loaded by an earlier version, without a Box per file.
		return "LoadedMaterial"
	parent = box.parent()
	if isinstance( parent, Gaffer.Box ) and Gaffer.Metadata.value( parent, "materialXLibrary:fileRow" ) :
		return "LoadedMaterial"
	if box.getName() == "Library" and __isLibrary( parent ) :
		return "LibraryNode"
	if all( n in box for n in ( "Material", "Surface", "SurfaceAssignment", "MaterialLocationFilter", "out" ) ) :
		return "MaterialXContainer"
	if __isLibrary( box ) :
		return "MaterialXLibrary"

	return None

def __boxDocumentationURL( node ) :

	page = _helpPage( node )
	return ( helpURL( page ) if page else "" ) or __defaultDocumentationURL( node )

def __boxTypeLabel( node ) :

	return __typeLabels.get( _helpPage( node ) )

def __boxIcon( node ) :

	# Otherwise as registered for `Gaffer.Box` by GafferUI.BoxUI.
	return icon if _helpPage( node ) else "boxNode.png"

@functools.cache
def __subGraphColor() :

	# As registered for `Gaffer.SubGraph` by `startup/gui/graphEditor.py`.
	return Gaffer.Metadata.value( Gaffer.SubGraph(), "nodeGadget:color" )

def __boxColor( node ) :

	return color if _helpPage( node ) else __subGraphColor()

Gaffer.Metadata.registerValue( Gaffer.Box, "documentation:url", __boxDocumentationURL )
Gaffer.Metadata.registerValue( Gaffer.Box, "typeLabel", __boxTypeLabel )
Gaffer.Metadata.registerValue( Gaffer.Box, "icon", __boxIcon )
Gaffer.Metadata.registerValue( Gaffer.Box, "nodeGadget:color", __boxColor )

def __boxAddButtonWidgetType( node ) :

	# Our Boxes hide the Node Editor's plug creator, as they hide the Graph
	# Editor's. Otherwise as registered for `Gaffer.Box` by GafferUI.BoxUI.
	return "" if _helpPage( node ) else "GafferUI.PlugCreationWidget"

Gaffer.Metadata.registerValue( Gaffer.Box, "layout:customWidget:addButton:widgetType", __boxAddButtonWidgetType )

for nodeType, page in (
	( GafferUSD.MaterialXAssign, "MaterialXAssign" ),
	( GafferUSD.EditMaterial, "EditMaterial" ),
	( GafferUSD.EditMaterials, "EditMaterials" ),
	( GafferUSD.ResolveMaterialBindings, "ResolveMaterialBindings" ),
	( GafferUSD.MaterialXWriter, "MaterialXWriter" ),
) :
	Gaffer.Metadata.registerValue( nodeType, "documentation:url", functools.partial( lambda node, page : helpURL( page ), page = page ) )
	Gaffer.Metadata.registerValue( nodeType, "nodeGadget:color", color )

for nodeType in ( GafferUSD.EditMaterial, GafferUSD.EditMaterials ) :
	Gaffer.Metadata.registerValue( nodeType, "icon", icon )

##########################################################################
# MaterialX shader nodes
##########################################################################

# Nodes the MaterialX specification documents outside its Standard Nodes
# page, with an anchor : `{ node : page }`. From MaterialX v1.39.4.
__specPages = {
	"surface" : "PBRSpec",
	"volume" : "PBRSpec",
	"light" : "PBRSpec",
	"layer" : "PBRSpec",
	"blackbody" : "PBRSpec",
	"surfacematerial" : "Specification",
	"volumematerial" : "Specification",
	"lightmaterial" : "Specification",
	"viewdirection" : "NPRSpec",
	"facingratio" : "NPRSpec",
}
# Nodes with an anchor on the Standard Nodes page.
__standardNodes = {
	"absval", "acos", "add", "and", "asin", "atan2", "bitangent", "blur", "bump", "burn", "ceil",
	"cellnoise2d", "cellnoise3d", "checkerboard", "circle", "clamp", "cloverleaf", "colorcorrect",
	"combine2", "combine3", "combine4", "constant", "contrast", "convert", "cos", "creatematrix",
	"crosshatch", "crossproduct", "determinant", "difference", "disjointover", "displacement",
	"distance", "divide", "dodge", "dot", "dotproduct", "exp", "extract", "floor", "fract",
	"fractal2d", "fractal3d", "frame", "geomcolor", "geompropvalue", "geompropvalueuniform", "grid",
	"heighttonormal", "hexagon", "hsvadjust", "hsvtorgb", "ifequal", "ifgreater", "ifgreatereq",
	"image", "in", "inside", "invert", "invertmatrix", "latlongimage", "line", "ln", "luminance",
	"magnitude", "mask", "matte", "max", "min", "minus", "mix", "modulo", "multiply", "noise2d",
	"noise3d", "normal", "normalize", "normalmap", "not", "or", "out", "outside", "over", "overlay",
	"place2d", "plus", "position", "power", "premult", "ramp4", "ramplr", "ramptb", "randomcolor",
	"randomfloat", "range", "reflect", "refract", "remap", "rgbtohsv", "rotate2d", "rotate3d",
	"round", "safepower", "saturate", "screen", "separate2", "separate3", "separate4", "sign", "sin",
	"smoothstep", "splitlr", "splittb", "sqrt", "subtract", "switch", "tan", "tangent", "texcoord",
	"tiledcircles", "tiledcloverleafs", "tiledhexagons", "tiledimage", "time", "transformmatrix",
	"transformnormal", "transformpoint", "transformvector", "transpose", "trianglewave",
	"triplanarprojection", "unifiednoise2d", "unifiednoise3d", "unpremult", "worleynoise2d",
	"worleynoise3d", "xor",
}

__specURL = "https://github.com/AcademySoftwareFoundation/MaterialX/blob/v1.39.4/documents/Specification/MaterialX.{}.md"

@functools.cache
def __document() :

	import MaterialX

	document = MaterialX.createDocument()
	MaterialX.loadLibraries(
		[ "libraries" ], MaterialX.FileSearchPath( os.environ.get( "PXR_MTLX_STDLIB_SEARCH_PATHS", "" ) ), document
	)
	return document

def __nodeDef( node ) :

	try :
		name = node["name"].getValue()
	except Exception :
		return None

	if not name.startswith( "ND_" ) :
		return None

	try :
		return __document().getNodeDef( name )
	except Exception as e :
		IECore.msg( IECore.Msg.Level.Debug, "MaterialXUI", str( e ) )
		return None

def __isMaterialX( node ) :

	try :
		return node["name"].getValue().startswith( "ND_" )
	except Exception :
		return False

def __shaderColor( node ) :

	if __isMaterialX( node ) :
		return color

	# As registered for `GafferScene.Shader` by GafferSceneUI.ShaderUI.
	try :
		return Gaffer.Metadata.value( "{}:{}".format( node["type"].getValue(), node["name"].getValue() ), "nodeGadget:color" )
	except Exception :
		return None

__usdShaderDescription = Gaffer.Metadata.value( GafferUSD.USDShader(), "description" )

def __shaderDescription( node ) :

	nodeDef = __nodeDef( node )
	if nodeDef is None :
		return __usdShaderDescription

	result = "The MaterialX `{}` node (`{}`)".format( nodeDef.getNodeString(), nodeDef.getName() )
	if nodeDef.getNodeGroup() :
		result += ", from the `{}` group".format( nodeDef.getNodeGroup() )
	result += "."
	if nodeDef.getDocString() :
		result += "\n\n" + nodeDef.getDocString()
	result += "\n\nClick the info button for its definition in the MaterialX specification."
	return result

def __shaderDocumentationURL( node ) :

	nodeDef = __nodeDef( node )
	if nodeDef is None :
		return __defaultDocumentationURL( node )

	name = nodeDef.getNodeString()
	if nodeDef.getType() in ( "BSDF", "EDF", "VDF" ) and name in ( "mix", "add", "multiply" ) :
		return __specURL.format( "PBRSpec" ) + "#node-" + name
	if name in __specPages :
		return __specURL.format( __specPages[name] ) + "#node-" + name
	if name in __standardNodes :
		return __specURL.format( "StandardNodes" ) + "#node-" + name
	if nodeDef.getNodeGroup() == "pbr" or nodeDef.getType() in ( "BSDF", "EDF", "VDF", "surfaceshader", "volumeshader" ) :
		return __specURL.format( "PBRSpec" )
	return __specURL.format( "StandardNodes" )

Gaffer.Metadata.registerValue( GafferUSD.USDShader, "nodeGadget:color", __shaderColor )

# A node gadget reads its colour when it is made, and again only when the node's
# metadata changes. `__shaderColor()` depends on the shader's name, which a pasted
# or duplicated node gets after its gadget is made, so its gadget stayed grey. So
# the node tells its gadget the colour may have changed whenever its name or type
# is set. The connection is made once per node, and holds no gadget, so gadgets
# are freed as usual.
def __shaderPlugSet( plug ) :

	node = plug.node()
	if plug.parent() == node and plug.getName() in ( "name", "type" ) :
		Gaffer.Metadata.nodeValueChangedSignal( node )(
			node, "nodeGadget:color", Gaffer.Metadata.ValueChangedReason.StaticRegistration
		)

def __shaderNodeGadget( node ) :

	if not Gaffer.Metadata.value( node, "materialXUI:colorUpdates" ) :
		Gaffer.Metadata.registerValue( node, "materialXUI:colorUpdates", True, persistent = False )
		node.plugSetSignal().connect( __shaderPlugSet, scoped = False )

	return GafferUI.StandardNodeGadget( node )

GafferUI.NodeGadget.registerNodeGadget( GafferUSD.USDShader, __shaderNodeGadget )
Gaffer.Metadata.registerValue( GafferUSD.USDShader, "description", __shaderDescription )
Gaffer.Metadata.registerValue( GafferUSD.USDShader, "documentation:url", __shaderDocumentationURL )
