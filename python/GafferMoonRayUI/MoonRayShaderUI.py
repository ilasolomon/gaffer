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

import IECore

import Gaffer
import GafferUI
import GafferMoonRay

import IECoreMoonRay

# Metadata for shader parameters
# ==============================
#
# Looked up on demand from the class description of the node's shader, so
# that it applies to every MoonRay class without registering each one.

def __shaderName( plug ) :

	node = plug.node()
	if isinstance( node, ( GafferMoonRay.MoonRayLight, GafferMoonRay.MoonRayLightFilter ) ) :
		node = node["__shader"]
	return node["name"].getValue()

@functools.lru_cache( maxsize = None )
def __description( shaderName ) :

	try :
		return IECoreMoonRay.ClassAlgo.describe( shaderName )
	except Exception :
		return None

def __attribute( plug ) :

	description = __description( __shaderName( plug ) )
	if description is None :
		return None
	return description["attributes"].get( plug.getName() )

def __label( plug ) :

	attribute = __attribute( plug )
	if attribute is None :
		return None
	label = attribute["metadata"]["label"].value if "label" in attribute["metadata"] else plug.getName()
	return " ".join( w[:1].upper() + w[1:] for w in label.replace( "_", " " ).split() )

def __plugDescription( plug ) :

	attribute = __attribute( plug )
	if attribute is None or "comment" not in attribute["metadata"] :
		return None
	return attribute["metadata"]["comment"].value

def __section( plug ) :

	attribute = __attribute( plug )
	if attribute is None :
		return None
	return attribute["group"].value or None

def __presetNames( plug ) :

	attribute = __attribute( plug )
	if attribute is None or "enumNames" not in attribute :
		return None
	return IECore.StringVectorData( [ n.replace( "_", " " ).title() for n in attribute["enumNames"] ] )

def __presetValues( plug ) :

	attribute = __attribute( plug )
	if attribute is None or "enumValues" not in attribute :
		return None
	return attribute["enumValues"]

def __widgetType( plug ) :

	attribute = __attribute( plug )
	if attribute is None :
		return None
	if "enumNames" in attribute :
		return "GafferUI.PresetsPlugValueWidget"
	if attribute["filename"].value :
		return "GafferUI.FileSystemPathPlugValueWidget"
	return None

def __noduleType( plug ) :

	attribute = __attribute( plug )
	if attribute is None :
		return None
	# Only show nodules for parameters that can take a connection.
	if attribute["bindable"].value or attribute["type"].value == "SceneObject*" :
		return None
	return ""

def __nodeDescription( node ) :

	return "Loads MoonRay shaders. Use the ShaderAssignment node to assign materials to objects in the scene."

for nodeType in ( GafferMoonRay.MoonRayShader, GafferMoonRay.MoonRayLight, GafferMoonRay.MoonRayLightFilter ) :

	Gaffer.Metadata.registerValue( nodeType, "parameters.*", "label", __label )
	Gaffer.Metadata.registerValue( nodeType, "parameters.*", "description", __plugDescription )
	Gaffer.Metadata.registerValue( nodeType, "parameters.*", "layout:section", __section )
	Gaffer.Metadata.registerValue( nodeType, "parameters.*", "presetNames", __presetNames )
	Gaffer.Metadata.registerValue( nodeType, "parameters.*", "presetValues", __presetValues )
	Gaffer.Metadata.registerValue( nodeType, "parameters.*", "plugValueWidget:type", __widgetType )
	Gaffer.Metadata.registerValue( nodeType, "parameters.*", "path:leaf", True )

Gaffer.Metadata.registerValue( GafferMoonRay.MoonRayShader, "description", __nodeDescription )
Gaffer.Metadata.registerValue( GafferMoonRay.MoonRayShader, "parameters.*", "nodule:type", __noduleType )

# Node menu
# =========

def __shaderCreator( className ) :

	node = GafferMoonRay.MoonRayShader( className )
	node.loadShader( className )
	return node

def __lightCreator( className ) :

	node = GafferMoonRay.MoonRayLight( className )
	node.loadShader( className )
	return node

def __lightFilterCreator( className ) :

	node = GafferMoonRay.MoonRayLightFilter( className )
	node.loadShader( className )
	return node

__creators = {
	"moonray:light" : __lightCreator,
	"moonray:lightFilter" : __lightFilterCreator,
}

__menuSections = {
	"moonray:surface" : "Material",
	"moonray:shader" : "Map",
	"moonray:displacement" : "Displacement",
	"moonray:volume" : "Volume",
	"moonray:light" : "Light",
	"moonray:lightFilter" : "Light Filter",
}

# Submenus for the map classes, in order : the first match wins, the rest go
# in "Utility".
__mapSubmenus = [
	( "USD", lambda c : c.startswith( "Usd" ) ),
	( "Normal", lambda c : "Normal" in c ),
	( "Image and Projection", lambda c : c in ( "ImageMap", "UVTransformMap" ) or c.startswith( "Project" ) ),
	( "Color", lambda c : c.startswith( "ColorCorrect" ) or c in (
		"HsvToRgbMap", "RgbToHsvMap", "RgbToLabMap", "FloatToRgbMap", "RgbToFloatMap", "MultiChannelToFloatMap", "ConstantColorMap"
	) ),
	( "Noise and Procedural", lambda c : c.startswith( "Noise" ) or c in (
		"RampMap", "GradientMap", "CheckerboardMap", "RandomMap", "WireframeMap", "CurvatureMap", "DirectionalMap"
	) ),
	( "Hair", lambda c : c.startswith( "Hair" ) ),
	( "Volume", lambda c : c.startswith( "OpenVdb" ) ),
]

def __mapSubmenu( className ) :

	for submenu, match in __mapSubmenus :
		if match( className ) :
			return submenu
	return "Utility"

## Appends a menu item for each MoonRay shader and light class to the node menu.
def appendShaders( menuDefinition, prefix = "/MoonRay" ) :

	for className in IECoreMoonRay.ClassAlgo.classNames() :

		if className.startswith( "Test" ) :
			# MoonRay's unit test classes.
			continue

		if className in ( "CookieLightFilter", "CombineLightFilter" ) :
			# Light filters that take other objects : a map (use CookieLightFilter_v2's
			# `texture` instead) or other filters. Not translated.
			continue

		if className.startswith( "ND_" ) :
			# MoonRay's implementations of MaterialX nodes. Those are authored with
			# the MaterialX menu and converted to these at render time.
			continue

		try :
			shaderType = GafferMoonRay.MoonRayShader.shaderType( className )
		except Exception :
			continue

		section = __menuSections.get( shaderType )
		if section is None :
			continue

		if shaderType == "moonray:shader" :
			section += "/" + __mapSubmenu( className )

		menuDefinition.append(
			"{}/{}/{}".format( prefix, section, className ),
			{
				"command" : GafferUI.NodeMenu.nodeCreatorWrapper(
					functools.partial( __creators.get( shaderType, __shaderCreator ), className )
				),
				"searchText" : "moonray" + className,
			}
		)
