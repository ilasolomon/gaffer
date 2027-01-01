##########################################################################
#
#  Copyright (c) 2023, Cinesite VFX Ltd. All rights reserved.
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

from pxr import Sdr
from pxr import Usd

import IECore

import Gaffer
import GafferUI
import GafferSceneUI
import GafferUSD

def __shaderName( plug ) :

	node = plug.node()
	if isinstance( node, GafferUSD.USDLight ) :
		return plug.node()["__shader"]["name"].getValue()
	else :
		return plug.node()["name"].getValue()

def __primProperty( plug ) :

	if isinstance( plug.parent(), Gaffer.OptionalValuePlug ) :
		plug = plug.parent()

	plugName = plug.getName()

	if plugName.startswith( "shaping:" ) :
		primDefinition = Usd.SchemaRegistry().FindAppliedAPIPrimDefinition( "ShapingAPI" )
	elif plugName.startswith( "shadow:" ) :
		primDefinition = Usd.SchemaRegistry().FindAppliedAPIPrimDefinition( "ShadowAPI" )
	else :
		shaderName = __shaderName( plug )
		if shaderName == "MeshLight" :
			primDefinition = Usd.SchemaRegistry().FindAppliedAPIPrimDefinition( "MeshLightAPI" )
		else :
			primDefinition = Usd.SchemaRegistry().FindConcretePrimDefinition( shaderName )

	if primDefinition :
		return primDefinition.GetPropertyDefinition( "inputs:" + plug.getName() )
	else :
		return None

# Returns `None` for plugs that aren't Sdr properties, such as the dynamic
# `<name>_colorspace` plugs that EditMaterial adds.
def __sdrProperty( plug ) :

	# By identifier first, as in `USDShader::loadShader()`.
	sdrNode = Sdr.Registry().GetShaderNodeByIdentifier( __shaderName( plug ) ) or Sdr.Registry().GetShaderNodeByName( __shaderName( plug ) )
	if sdrNode is None :
		return None
	if plug.direction() == Gaffer.Plug.Direction.In :
		return sdrNode.GetShaderInput( plug.getName() )
	else :
		return sdrNode.GetShaderOutput( plug.getName() )

def __sdrMetadata( plug, name ) :

	property = __sdrProperty( plug )
	return property.GetMetadata().get( name ) if property else None

def __layoutIndex( plug ) :

	# Usd carefully defines shader inputs in a sensible order
	# in `shaderDefs.usda`, and then completely discards it
	# during parsing, leaving us with parameters in a useless
	# alphabetical order. Until that is sorted out, we manually
	# match the intended order with our own metadata.
	#
	# See https://github.com/PixarAnimationStudios/OpenUSD/pull/2497.

	shaderName = __shaderName( plug )
	order = __propertyOrder.get( shaderName )
	if order is None :
		return None

	return order.get( plug.getName() )

def __layoutSection( plug ) :

	property = __primProperty( plug )
	if property :
		return property.GetMetadata( "displayGroup" )

	property = __sdrProperty( plug )
	return property.GetPage() if property else None

def __label( plug ) :

	property = __primProperty( plug )
	if property :
		return property.GetMetadata( "displayName" )

	property = __sdrProperty( plug )
	return ( property.GetLabel() or None ) if property else None

def __description( plug ) :

	property = __primProperty( plug )
	if property :
		return property.GetDocumentation()

	## \todo Get USD to actually provide help metadata. It's defined in a `doc`
	# attribute in `shaderDefs.usda`, but not actually converted to Sdr by
	# UsdShadeShaderDefUtils.
	return __sdrMetadata( plug, "help" )

def __widgetType( plug ) :

	if isinstance( plug, Gaffer.OptionalValuePlug ) :
		# We want the default widget.
		return None

	property = __primProperty( plug )
	if property :

		# As far as I can tell, there isn't yet a convention for
		# specifying widgets on `UsdPrimDefinition.Property`, but
		# we can at least use `allowedTokens` to detect enum-like
		# properties.
		if property.GetMetadata( "allowedTokens" ) is not None :
			return "GafferUI.PresetsPlugValueWidget"

	else :

		property = __sdrProperty( plug )

		if property and property.GetWidget() not in ( "", "default" ) :
			# The UsdPreviewSurface shaders don't provide any useful widget
			# metadata, but we'd love to use it if they did, so alert
			# ourselves if it appears in future.
			IECore.msg(
				IECore.Msg.Level.Warning, "USDShaderUI",
				'Ignoring widget metadata "{}" on "{}"'.format(
					property.GetWidget(), plug.fullName()
				)
			)

		if property and property.GetOptions() :
			return "GafferUI.PresetsPlugValueWidget"

	# Fall back to metadata we provide ourselves.
	return __widgetTypes.get(
		"{}.{}".format( __shaderName( plug ), plug.getName() )
	)

def __presetNames( plug ) :

	property = __primProperty( plug )
	if property :
		allowedTokens = property.GetMetadata( "allowedTokens" )
		return IECore.StringVectorData( allowedTokens ) if allowedTokens else None

	property = __sdrProperty( plug )
	options = property.GetOptions() if property else None
	if options :
		return IECore.StringVectorData( [ o[0] for o in options ] )

def __presetValues( plug ) :

	property = __primProperty( plug )
	if property :
		allowedTokens = property.GetMetadata( "allowedTokens" )
		return IECore.StringVectorData( allowedTokens ) if allowedTokens else None

	property = __sdrProperty( plug )
	options = property.GetOptions() if property else None
	if options :
		if all( o[1] == "" for o in options ) :
			# USD's `_CreateSdrShaderProperty` method in `shaderDefUtils.cpp`
			# always uses an empty string for the option value when converting
			# from `allowedTokens`. Ignore that, and use the names as the values
			# as intended by the author of `allowedTokens`. This includes single
			# options, such as MaterialX's `distribution` enums, which only
			# have `ggx`.
			return IECore.StringVectorData( [ o[0] for o in options ] )
		else :
			return IECore.StringVectorData( [ o[1] for o in options ] )

# MaterialX shaders show only their main inputs in the GraphEditor, like Gaffer's other
# shaders, and the rest can be shown with the "+" button. The main inputs are curated
# for the large surface shaders. For other nodes they are the inputs that MaterialX
# doesn't mark as `uniform` (settings such as file names and modes) or `uiadvanced`.
__mtlxMainInputs = {
	"ND_standard_surface_surfaceshader" : {
		"base_color", "metalness", "specular_roughness", "transmission", "subsurface",
		"coat", "emission_color", "opacity", "normal",
	},
	"ND_open_pbr_surface_surfaceshader" : {
		"base_color", "base_metalness", "specular_roughness", "transmission_weight", "subsurface_weight",
		"coat_weight", "emission_color", "geometry_opacity", "geometry_normal",
	},
	"ND_gltf_pbr_surfaceshader" : {
		"base_color", "metallic", "roughness", "normal", "occlusion", "emissive", "alpha",
	},
	"ND_UsdPreviewSurface_surfaceshader" : {
		"diffuseColor", "metallic", "roughness", "normal", "emissiveColor", "opacity", "displacement",
	},
}

@functools.lru_cache( maxsize = None )
def __mtlxMainInputNames( shaderName ) :

	if shaderName in __mtlxMainInputs :
		return __mtlxMainInputs[shaderName]

	try :
		document = __mtlxDocument()
		nodeDef = document.getNodeDef( shaderName ) if document is not None else None
	except Exception :
		return None

	if nodeDef is None :
		return None

	return {
		i.getName() for i in nodeDef.getActiveInputs()
		if not i.getIsUniform() and i.getAttribute( "uiadvanced" ) != "true"
	}

@functools.lru_cache( maxsize = None )
def __mtlxDocument() :

	import os
	import MaterialX

	document = MaterialX.createDocument()
	MaterialX.loadLibraries(
		[ "libraries" ], MaterialX.FileSearchPath( os.environ.get( "PXR_MTLX_STDLIB_SEARCH_PATHS", "" ) ), document
	)
	return document

def __noduleVisible( plug ) :

	if plug.getInput() is not None :
		# Keep connections visible.
		return True

	node = plug.node()
	if isinstance( node, GafferUSD.USDLight ) :
		return None

	shaderName = __shaderName( plug )
	if not shaderName.startswith( "ND_" ) :
		return None

	mainInputs = __mtlxMainInputNames( shaderName )
	if mainInputs is None :
		return None

	return plug.relativeName( node["parameters"] ).split( "." )[0] in mainInputs

def __noduleType( plug ) :

	property = __primProperty( plug )
	if property :
		## \todo Figure out if there's a way of querying connectability from
		# `UsdPrimDefinition.Property` - at the time of writing, I can't find
		# one.
		return None

	property = __sdrProperty( plug )
	# `None` means "no opinion", so a nodule will be created based
	# on the plug's type. `""` means "no nodule please".
	return None if property and property.IsConnectable() else ""

# The following are for MaterialX and its many signatures to support
# drop-down + refresh to change the underlying shader.
def __getShaderNameHasSignature( plug ) :

	from GafferMaterialX import _MaterialXUtils
	shaderName = __shaderName( plug )
	if not shaderName.startswith( "ND_" ) :
		# Only interested in MaterialX nodes
		return None
	shaderName = shaderName.removeprefix( "ND_" )
	if shaderName in _MaterialXUtils.signatures :
		# Doesn't have node types in the suffix
		return None
	# The longest base name whose signatures include the rest of the name.
	# Signatures can contain "_" themselves, as for `convert` (`float_color3`),
	# `mix` (`color3_color3`) and the glTF nodes (`color3_color3_1_0`).
	_split = shaderName.split( "_" )
	for i in range( len( _split ) - 1, 0, -1 ) :
		baseName = "_".join( _split[:i] )
		signatures = _MaterialXUtils.signatures.get( baseName, None )
		if signatures and "_".join( _split[i:] ) in signatures :
			return baseName
	# A signature we don't list, such as `ND_constant_filename` : offer the
	# ones we do.
	if len( _split ) > 1 and _MaterialXUtils.signatures.get( "_".join( _split[:-1] ), None ) :
		return "_".join( _split[:-1] )
	if _MaterialXUtils.signatures.get( _split[0], None ) :
		return _split[0]
	return None

def __shaderNameReadOnly( plug ) :

	try :
		from GafferMaterialX import _MaterialXUtils
		shaderName = __getShaderNameHasSignature( plug )
		if shaderName :
			return False
	except :
		return True
	return True

def __signatureWidgetType( plug ) :

	try :
		from GafferMaterialX import _MaterialXUtils
		shaderName = __getShaderNameHasSignature( plug )
		if shaderName :
			return "GafferUSDUI.USDShaderUI._ShaderNamePresetsPlugValueWidget"
	except :
		return None
	return None

def __signaturePresetNames( plug ) :

	try :
		from GafferMaterialX import _MaterialXUtils
		shaderName = __getShaderNameHasSignature( plug )
		if shaderName :
			label = _MaterialXUtils.labelNames["labels"].get( shaderName.replace(" ", ""), shaderName.capitalize() )
			return IECore.StringVectorData(
				[ "MaterialX - {} - {}".format( label, signature.capitalize() ) for signature in _MaterialXUtils.signatures[shaderName] ]
			)
	except :
		return None
	return None

def __signaturePresetValues( plug ) :

	try :
		from GafferMaterialX import _MaterialXUtils
		shaderName = __getShaderNameHasSignature( plug )
		if shaderName :
			return IECore.StringVectorData(
				[ "ND_{}_{}".format( shaderName, nodeType ) for nodeType in _MaterialXUtils.signatures[shaderName] ]
			)
	except :
		return None
	return None


Gaffer.Metadata.registerNode(

	GafferUSD.USDShader,

	"description",
	"""
	Loads shaders from USD's `SdrRegistry`. This includes shaders such as `UsdPreviewSurface`
	and `UsdUVTexture`.
	""",

	plugs = {

		"name" : {

			"readOnly" : __shaderNameReadOnly,
			"plugValueWidget:type" : __signatureWidgetType,
			"presetNames" : __signaturePresetNames,
			"presetValues" : __signaturePresetValues,

		},

		"out" : {

			"nodule:type" : "GafferUI::CompoundNodule",

		},

		"parameters.*" : {

			"nodule:type" : __noduleType,
			"noduleLayout:visible" : __noduleVisible,

		},

		"out.*" : {

			"description" : __description,
			"layout:index" : __layoutIndex,
			"noduleLayout:index" : __layoutIndex,

		},

	}
)

for nodeType in ( GafferUSD.USDShader, GafferUSD.USDLight ) :

	Gaffer.Metadata.registerNode(

		nodeType,

		plugs = {

			"parameters.*" : {

				"label" : __label,
				"description" : __description,
				"layout:index" : __layoutIndex,
				"layout:section" : __layoutSection,
				"noduleLayout:index" : __layoutIndex,
				"plugValueWidget:type" : __widgetType,
				"presetNames" : __presetNames,
				"presetValues" : __presetValues,

			},

			# Again, but for the `value` plug on OptionalValuePlugs.
			"parameters.*.value" : {

				"plugValueWidget:type" : __widgetType,
				"presetNames" : __presetNames,
				"presetValues" : __presetValues,

			},

		}

	)

## Texture inputs get the same file browser as other texture inputs, such as
# those of Cycles shaders : with "texture" bookmarks, and a filter for images.
def __isTextureFile( plug ) :

	return __widgetTypes.get( "{}.{}".format( __shaderName( plug ), plug.getName() ) ) == "GafferUI.FileSystemPathPlugValueWidget"

def __textureBookmarks( plug ) :

	return "texture" if __isTextureFile( plug ) else None

def __textureLeaf( plug ) :

	return True if __isTextureFile( plug ) else None

def __textureExtensions( plug ) :

	if not __isTextureFile( plug ) :
		return None

	# Plus RenderMan's `.tex` files, which RenderMan renders MaterialX
	# textures from as they are.
	import GafferImage
	return " ".join( GafferImage.OpenImageIOReader.supportedExtensions() + [ "tex" ] )

def __textureExtensionsLabel( plug ) :

	return "Show only image files" if __isTextureFile( plug ) else None

for nodeType in ( GafferUSD.USDShader, GafferUSD.USDLight ) :

	Gaffer.Metadata.registerNode(

		nodeType,

		plugs = {

			"parameters.*" : {

				"path:bookmarks" : __textureBookmarks,
				"path:leaf" : __textureLeaf,
				"path:valid" : __textureLeaf,
				"fileSystemPath:extensions" : __textureExtensions,
				"fileSystemPath:extensionsLabel" : __textureExtensionsLabel,

			},

		}

	)

def __orderDict( names ) :

	return dict( zip( names, range( 0, len( names ) ) ) )

__lightPropertyOrder = [ "color", "intensity", "exposure", "enableColorTemperature", "colorTemperature", "normalize", "diffuse", "specular" ]
__apiPropertyOrder = [
	# ShapingAPI
	"shaping:focus", "shaping:focusTint", "shaping:cone:angle", "shaping:cone:softness", "shaping:ies:file", "shaping:ies:angleScale", "shaping:ies:normalize",
	# ShadowAPI
	"shadow:enable", "shadow:color", "shadow:distance", "shadow:falloff", "shadow:falloffGamma",
]

__propertyOrder = {

	"UsdPreviewSurface" : __orderDict( [ "surface", "displacement", "diffuseColor", "emissiveColor", "useSpecularWorkflow", "specularColor", "metallic", "roughness", "clearcoat", "clearcoatRoughness", "opacity", "opacityThreshold", "ior", "normal", "displacement", "occlusion" ] ),
	"UsdUVTexture" : __orderDict( [ "file", "st", "wrapS", "wrapT", "fallback", "scale", "bias", "sourceColorSpace", "r", "g", "b", "a", "rgb" ] ),
	"UsdTransform2d" : __orderDict( [ "in", "rotation", "scale", "translation", "result" ] ),
	"UsdPrimvarReader_int" : __orderDict( [ "varname", "fallback", "result" ] ),
	"UsdPrimvarReader_float" : __orderDict( [ "varname", "fallback", "result" ] ),
	"UsdPrimvarReader_float2" : __orderDict( [ "varname", "fallback", "result" ] ),
	"UsdPrimvarReader_float3" : __orderDict( [ "varname", "fallback", "result" ] ),
	"UsdPrimvarReader_float4" : __orderDict( [ "varname", "fallback", "result" ] ),
	"UsdPrimvarReader_string" : __orderDict( [ "varname", "fallback", "result" ] ),
	"UsdPrimvarReader_point" : __orderDict( [ "varname", "fallback", "result" ] ),
	"UsdPrimvarReader_vector" : __orderDict( [ "varname", "fallback", "result" ] ),
	"UsdPrimvarReader_normal" : __orderDict( [ "varname", "fallback", "result" ] ),

	"DistantLight" : __orderDict( __lightPropertyOrder + [ "angle" ] + __apiPropertyOrder ),
	"DiskLight" : __orderDict( __lightPropertyOrder + [ "radius" ] + __apiPropertyOrder ),
	"DomeLight" : __orderDict( __lightPropertyOrder + [ "texture:file", "texture:format" ] + __apiPropertyOrder ),
	"RectLight" : __orderDict( __lightPropertyOrder + [ "width", "height", "texture:file" ] + __apiPropertyOrder ),
	"SphereLight" : __orderDict( __lightPropertyOrder + [ "radius" ] + __apiPropertyOrder ),
	"CylinderLight" : __orderDict( __lightPropertyOrder + [ "length", "radius" ] + __apiPropertyOrder ),
	"MeshLight" : __orderDict( __lightPropertyOrder + __apiPropertyOrder ),

}

__widgetTypes = {

	"UsdPreviewSurface.useSpecularWorkflow" : "GafferUI.BoolPlugValueWidget",
	"UsdUVTexture.file" : "GafferUI.FileSystemPathPlugValueWidget",

	"DomeLight.texture:file" : "GafferUI.FileSystemPathPlugValueWidget",
	"RectLight.texture:file" : "GafferUI.FileSystemPathPlugValueWidget",

	"ND_image_color3.file" : "GafferUI.FileSystemPathPlugValueWidget",
	"ND_image_color4.file" : "GafferUI.FileSystemPathPlugValueWidget",
	"ND_image_float.file" : "GafferUI.FileSystemPathPlugValueWidget",
	"ND_image_vector2.file" : "GafferUI.FileSystemPathPlugValueWidget",
	"ND_image_vector3.file" : "GafferUI.FileSystemPathPlugValueWidget",
	"ND_image_vector4.file" : "GafferUI.FileSystemPathPlugValueWidget",

	"ND_tiledimage_color3.file" : "GafferUI.FileSystemPathPlugValueWidget",
	"ND_tiledimage_color4.file" : "GafferUI.FileSystemPathPlugValueWidget",
	"ND_tiledimage_float.file" : "GafferUI.FileSystemPathPlugValueWidget",
	"ND_tiledimage_vector2.file" : "GafferUI.FileSystemPathPlugValueWidget",
	"ND_tiledimage_vector3.file" : "GafferUI.FileSystemPathPlugValueWidget",
	"ND_tiledimage_vector4.file" : "GafferUI.FileSystemPathPlugValueWidget",

	"ND_hextiledimage_color3.file" : "GafferUI.FileSystemPathPlugValueWidget",
	"ND_hextiledimage_color4.file" : "GafferUI.FileSystemPathPlugValueWidget",

	"ND_hextilednormalmap_vector3.file" : "GafferUI.FileSystemPathPlugValueWidget",

}

##########################################################################
# PlugValueWidgets
##########################################################################

class _ShaderNamePresetsPlugValueWidget( GafferUI.PresetsPlugValueWidget ) :

	def __init__( self, plugs, **kw ) :

		GafferUI.PresetsPlugValueWidget.__init__( self, plugs, **kw )

		self.getPlug().node().plugSetSignal().connect( Gaffer.WeakMethod( self.__plugSet ) )

	def __plugSet( self, plug ) :

		if plug != self.getPlug() :
			return

		with Gaffer.UndoScope( self.scriptNode() ) :
			plug.node().reloadShader()
