##########################################################################
#
#  Copyright (c) 2026, Alex Fuller. All rights reserved.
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

menuShaders = {

	"adjustment" : [

		"colorcorrect",
		"contrast",
		"hsvadjust",
		"hsvtorgb",
		"luminance",
		"range",
		"remap",
		"rgbtohsv",
		"saturate",
		"smoothstep",

	],

	"application" : [

		"frame",
		"time",

	],

	"channel" : [

		"combine2",
		"combine3",
		"combine4",
		"convert",
		"extract",
		"separate2",
		"separate3",
		"separate4",

	],

	"colortransform" : [

		"acescg_to_lin_rec709",
		"adobergb_to_lin_rec709",
		"g18_rec709_to_lin_rec709",
		"g22_ap1_to_lin_rec709",
		"g22_rec709_to_lin_rec709",
		"lin_adobergb_to_lin_rec709",
		"lin_displayp3_to_lin_rec709",
		"rec709_display_to_lin_rec709",
		"srgb_displayp3_to_lin_rec709",
		"srgb_texture_to_lin_rec709",

	],

	"compositing" : [

		"burn",
		"difference",
		"disjointover",
		"dodge",
		"in",
		"inside",
		"mask",
		"matte",
		"minus",
		"mix",
		"out",
		"outside",
		"over",
		"overlay",
		"plus",
		"premult",
		"screen",
		"unpremult",

	],

	"conditional" : [

		"ifequal",
		"ifgreater",
		"ifgreatereq",
		"switch",
		"logical_and",
		"logical_or",
		"logical_not",
		"logical_xor",

	],

	"convolution2d" : [

		"blur",
		"heighttonormal",

	],

	"geometric" : [

		"bitangent",
		"bump",
		"geomcolor",
		"geompropvalue",
		"normal",
		"position",
		"tangent",
		"texcoord",
		"geompropvalueuniform",

	],

	"math" : [

		"clamp",
		"crossproduct",
		"determinant",
		"distance",
		"dotproduct",
		"invert",
		"invertmatrix",
		"magnitude",
		"normalize",
		"normalmap",
		"absval",
		"acos",
		"asin",
		"ceil",
		"cos",
		"exp",
		"floor",
		"ln",
		"round",
		"sign",
		"sin",
		"sqrt",
		"tan",
		"place2d",
		"reflect",
		"refract",
		"rotate2d",
		"rotate3d",
		"transformnormal",
		"transformpoint",
		"transformvector",
		"transformmatrix",
		"transpose",
		"add",
		"atan2",
		"divide",
		"max",
		"min",
		"modulo",
		"multiply",
		"power",
		"safepower",
		"subtract",
		"fract",

	],

	"npr" : [

		"facingratio",
		"gooch_shade",
		"viewdirection",

	],

	"organization" : [

		"dot",

	],

	"pbr" : [

		"glossiness_anisotropy",
		"roughness_anisotropy",
		"roughness_dual",
		"lama_add",
		"lama_conductor",
		"lama_dielectric",
		"lama_diffuse",
		"lama_emission",
		"lama_generalized_schlick",
		"lama_iridescence",
		"lama_layer",
		"lama_mix",
		"lama_sss",
		"lama_sheen",
		"lama_surface",
		"lama_translucent",
		"open_pbr_surface",
		"standard_surface",
		"surface",
		"disney_principled",
		"gltf_pbr",
		"open_pbr_anisotropy",
		"surface_unlit",
		"displacement",
		"layer",
		"volume",
		"artistic_ior",
		"blackbody",

	],

	"pbr_bsdf" : [

		"burley_diffuse_bsdf",
		"chiang_hair_bsdf",
		"conductor_bsdf",
		"dielectric_bsdf",
		"generalized_schlick_bsdf",
		"oren_nayar_diffuse_bsdf",
		"sheen_bsdf",
		"subsurface_bsdf",
		"translucent_bsdf",

	],

	"pbr_edf" : [

		"generalized_schlick_edf",
		"uniform_edf",

	],

	"pbr_vdf" : [

		"absorption_vdf",
		"anisotropic",

	],

	"pbr_hair" : [

		"chiang_hair_absorption_from_color",
		"chiang_hair_roughness",
		"deon_hair_absorption_from_melanin",

	],

	"procedural" : [

		"constant",
		"randomfloat",

	],

	"procedural2d" : [

		"cellnoise2d",
		"checkerboard",
		"circle",
		"cloverleaf",
		"crosshatch",
		"fractal3d",
		"grid",
		"hexagon",
		"line",
		"noise2d",
		"ramp4",
		"ramplr",
		"ramptb",
		"splitlr",
		"splittb",
		"tiledcircles",
		"tiledcloverleafs",
		"tiledhexagons",
		"trianglewave",
		"unifiednoise2d",
		"worleynoise2d",
		"fractal2d",
		"ramp",
		"ramp_gradient",

	],

	"procedural3d" : [

		"cellnoise3d",
		"noise3d",
		"randomcolor",
		"unifiednoise3d",
		"worleynoise3d",

	],

	"texture" : [

		"hextiledimage",
		"hextilednormalmap",
		"image",
		"tiledimage",
		"latlongimage",
		"triplanarprojection",

	],

	"texture_gltf" : [

		"gltf_anisotropy_image",
		"gltf_colorimage",
		"gltf_image",
		"gltf_iridescence_thickness",
		"gltf_normalmap",

	],

}

labelNames = {

	"roles" : {

		"adjustment" : "Adjustment",
		"application" : "Application",
		"channel" : "Channel",
		"colortransform" : "Color Transform",
		"compositing" : "Compositing",
		"conditional" : "Conditional",
		"convolution2d" : "Convolution 2D",
		"geometric" : "Geometric",
		"global" : "Global",
		"math" : "Math",
		"pbr" : "Physically-Based Rendering",
		"procedural" : "Procedural",
		"procedural2d" : "Procedural 2D",
		"procedural3d" : "Procedural 3D",
		"texture" : "Texture",
		"npr" : "NPR",
		"organization" : "Organization",
		"pbr_bsdf" : "Physically-Based Rendering/BSDF",
		"pbr_edf" : "Physically-Based Rendering/EDF",
		"pbr_vdf" : "Physically-Based Rendering/VDF",
		"pbr_hair" : "Physically-Based Rendering/Hair",
		"texture_gltf" : "Texture/glTF",

	},

	"labels" : {

		"open_pbr_surface" : "OpenPBR Surface",
		"standard_surface" : "Standard Surface",
		"lama_add" : "Lama Add",
		"lama_conductor" : "Lama Conductor",
		"lama_dielectric" : "Lama Dielectric",
		"lama_diffuse" : "Lama Diffuse",
		"lama_emission" : "Lama Emission",
		"lama_generalized_schlick" : "Lama Generalized Schlick",
		"lama_iridescence" : "Lama Iridescence",
		"lama_layer" : "Lama Layer",
		"lama_mix" : "Lama Mix",
		"lama_sss" : "Lama SSS",
		"lama_sheen" : "Lama Sheen",
		"lama_surface" : "Lama Surface",
		"lama_translucent" : "Lama Translucent",

		"colorcorrect" : "Color Correct",
		"hsvadjust" : "HSV Adjust",
		"hsvtorgb" : "HSV to RGB",
		"rgbtohsv" : "RGB to HSV",
		"smoothstep" : "Smooth Step",

		"combine2" : "Combine 2",
		"combine3": "Combine 3",
		"combine4" : "Combine 4",

		"acescg_to_lin_rec709" : "AcesCG to Linear Rec709",
		"adobergb_to_lin_rec709" : "AdobeRGB To Linear Rec709",
		"g18_rec709_to_lin_rec709" : "Gamma18 Rec709 To Linear Rec709",
		"g22_ap1_to_lin_rec709" : "Gamma22 AP1 To Linear Rec709",
		"g22_rec709_to_lin_rec709" : "Gamma22 Rec709 To Linear Rec709",
		"lin_adobergb_to_lin_rec709" : "Linear AdobeRGB To Linear Rec709",
		"lin_displayp3_to_lin_rec709" : "Linear DisplayP3 To Linear Rec709",
		"rec709_display_to_lin_rec709": "Rec709 Display To Linear Rec709",
		"srgb_displayp3_to_lin_rec709": "sRGB DisplayP3 To Linear Rec709",
		"srgb_texture_to_lin_rec709": "sRGB Texture To Linear Rec709",

		"disjointover" : "Disjoint Over",

		"ifequal": "If Equal",
		"ifgreater": "If Greater",
		"ifgreatereq": "If Greater Or Equal",

		"heighttonormal" : "Height To Normal",

		"bitangent" : "BiTangent",
		"geomcolor" : "Geometry Color",
		"geompropvalue" : "Geometry Property Value",
		"texcoord" : "Texture Coordinate",

		"crossproduct" : "Cross Product",
		"dotproduct" : "Dot Product",
		"invertmatrix" : "Invert Matrix",
		"normalmap" : "Normal Map",
		"absval" : "Absolute Value",
		"acos" : "Arc Cosine",
		"asin" : "Arc Sine",
		"cos" : "Cosine",
		"exp" : "Exponential",
		"ln" : "Natural Logarithm",
		"sin" : "Sine",
		"sqrt" : "Square Root",
		"tan" : "Math Tangent",
		"place2d" : "Place 2D",
		"rotate2d" : "Rotate 2D",
		"rotate3d" : "Rotate 3D",
		"transformnormal" : "Transform Normal",
		"transformpoint" : "Transform Point",
		"transformvector" : "Transform Vector",
		"transformmatrix" : "Transform Matrix",
		"atan2" : "Arc Tangent 2",
		"safepower" : "Safe Power",

		"glossiness_anisotropy" : "Glossiness Anisotropy",
		"roughness_anisotropy" : 'Roughness Anisotropy',
		"roughness_dual" : "Roughness Dual",

		"randomfloat" : "Random Float",

		"cellnoise2d" : "Cell Noise 2D",
		"cloverleaf" : "Clover Leaf",
		"crosshatch" : "Cross Hatch",
		"fractal3d" : "Fractal 3D",
		"noise2d" : "Noise 2D",
		"ramp4" : "Ramp 4 Directions",
		"ramplr" : "Ramp Left Right",
		"ramptb" : "Ramp Top Bottom",
		"splitlr" : "Split Left Right",
		"splittb" : "Split Top Bottom",
		"tiledcircles" : "Tiled Circles",
		"tiledcloverleafs" : "Tiled Clover Leafs",
		"tiledhexagons" : "Tiled Hexagons",
		"trianglewave" : "Triangle Wave",
		"unifiednoise2d" : "Unified Noise 2D",
		"worleynoise2d" : "Worley Noise 2D",

		"cellnoise3d" : "Cell Noise 3D",
		"noise3d" : "Noise 3D",
		"randomcolor" : "Random Color",
		"unifiednoise3d" : "Unified Noise 3D",
		"worleynoise3d" : "Worley Noise 3D",

		"hextiledimage" : "Hex Tiled Image",
		"hextilednormalmap" : "Hex Tiled Normal Map",
		"tiledimage" : "Tiled Image",

		"separate2" : "Separate 2",
		"separate3" : "Separate 3",
		"separate4" : "Separate 4",
		"logical_and" : "And",
		"logical_or" : "Or",
		"logical_not" : "Not",
		"logical_xor" : "Xor",
		"geompropvalueuniform" : "Geometry Property Value Uniform",
		"facingratio" : "Facing Ratio",
		"gooch_shade" : "Gooch Shade",
		"viewdirection" : "View Direction",
		"disney_principled" : "Disney Principled",
		"gltf_pbr" : "glTF PBR",
		"open_pbr_anisotropy" : "OpenPBR Anisotropy",
		"surface_unlit" : "Surface Unlit",
		"artistic_ior" : "Artistic IOR",
		"burley_diffuse_bsdf" : "Burley Diffuse BSDF",
		"chiang_hair_bsdf" : "Chiang Hair BSDF",
		"conductor_bsdf" : "Conductor BSDF",
		"dielectric_bsdf" : "Dielectric BSDF",
		"generalized_schlick_bsdf" : "Generalized Schlick BSDF",
		"oren_nayar_diffuse_bsdf" : "Oren Nayar Diffuse BSDF",
		"sheen_bsdf" : "Sheen BSDF",
		"subsurface_bsdf" : "Subsurface BSDF",
		"translucent_bsdf" : "Translucent BSDF",
		"generalized_schlick_edf" : "Generalized Schlick EDF",
		"uniform_edf" : "Uniform EDF",
		"absorption_vdf" : "Absorption VDF",
		"anisotropic" : "Anisotropic VDF",
		"chiang_hair_absorption_from_color" : "Chiang Hair Absorption From Color",
		"chiang_hair_roughness" : "Chiang Hair Roughness",
		"deon_hair_absorption_from_melanin" : "d'Eon Hair Absorption From Melanin",
		"fractal2d" : "Fractal 2D",
		"ramp_gradient" : "Ramp Gradient",
		"latlongimage" : "LatLong Image",
		"triplanarprojection" : "Triplanar Projection",
		"gltf_anisotropy_image" : "glTF Anisotropy Image",
		"gltf_colorimage" : "glTF Color Image",
		"gltf_image" : "glTF Image",
		"gltf_iridescence_thickness" : "glTF Iridescence Thickness",
		"gltf_normalmap" : "glTF Normal Map",


	},

}

signatures = {

	"colorcorrect" : [ "color3", "color4" ],
	"contrast" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA"
	],
	"hsvadjust" : [ "color3", "color4" ],
	"hsvtorgb" : [ "color3", "color4" ],
	"luminance" : [ "color3", "color4" ],
	"range" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA"
	],
	"remap" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA"
	],
	"rgbtohsv" : [ "color3", "color4" ],
	"saturate" : [ "color3", "color4" ],
	"smoothstep" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA"
	],

	"frame" : [ "float" ],
	"time" : [ "float" ],

	"combine2" : [ "color4CF", "vector2", "vector4VF", "vector4VV" ],
	"combine3" : [ "color3", "vector3" ],
	"combine4" : [ "color4", "vector4" ],
	# Not necessarily in the menu, but IECoreMaterialX::ShaderNetworkAlgo uses separate3
	# as a component adapter (eg. native Cycles UVs into vector2 texcoord inputs).
	"separate2" : [ "vector2" ],
	"separate3" : [ "color3", "vector3" ],
	"separate4" : [ "color4", "vector4" ],
	"convert" : [ 
		"boolean_float",
		"color3_color4",
		"color3_vector2",
		"color3_vector3",
		"color3_vector4",
		"color4_color3",
		"color4_vector2",
		"color4_vector3",
		"color4_vector4",
		"float_color3",
		"float_color4",
		"float_vector2",
		"float_vector3",
		"float_vector4",
		"integer_float",
		"vector2_color3",
		"vector2_color4",
		"vector2_vector3",
		"vector2_vector4",
		"vector3_color3",
		"vector3_color4",
		"vector3_vector2",
		"vector3_vector4",
		"vector4_color3",
		"vector4_color4",
		"vector4_vector2",
		"vector4_vector3",
		"boolean_color3",
		"boolean_color4",
		"boolean_integer",
		"boolean_surfaceshader",
		"boolean_vector2",
		"boolean_vector3",
		"boolean_vector4",
		"color3_surfaceshader",
		"color4_surfaceshader",
		"float_surfaceshader",
		"integer_boolean",
		"integer_color3",
		"integer_color4",
		"integer_surfaceshader",
		"integer_vector2",
		"integer_vector3",
		"integer_vector4",
		"vector2_surfaceshader",
		"vector3_surfaceshader",
		"vector4_surfaceshader",
	],
	"extract" : [ "color3", "color4", "vector2", "vector3", "vector4" ],

	"acescg_to_lin_rec709" : [ "color3", "color4" ],
	"adobergb_to_lin_rec709" : [ "color3", "color4" ],
	"g18_rec709_to_lin_rec709" : [ "color3", "color4" ],
	"g22_ap1_to_lin_rec709" : [ "color3", "color4" ],
	"g22_rec709_to_lin_rec709" : [ "color3", "color4" ],
	"lin_adobergb_to_lin_rec709" : [ "color3", "color4" ],
	"lin_displayp3_to_lin_rec709" : [ "color3", "color4" ],
	"rec709_display_to_lin_rec709" : [ "color3", "color4" ],
	"srgb_displayp3_to_lin_rec709" : [ "color3", "color4" ],
	"srgb_texture_to_lin_rec709" : [ "color3", "color4" ],

	"burn" : [ "color3", "color4", "float" ],
	"difference" : [ "color3", "color4", "float" ],
	"disjointover" : [ "color4" ],
	"dodge" : [ "color3", "color4", "float" ],
	"in" : [ "color4" ],
	"inside" : [ "color3", "color4", "float" ],
	"mask" : [ "color4" ],
	"matte" : [ "color4" ],
	"minus" : [ "color3", "color4", "float" ],
	"mix" : [
		"color3",
		"color3_color3",
		"color4",
		"color4_color4",
		"float",
		"vector2",
		"vector2_vector2",
		"vector3",
		"vector3_vector3",
		"vector4",
		"vector4_vector4",
		"surfaceshader",
		"bsdf",
		"edf",
	],
	"out" : [ "color4" ],
	"outside" : [ "color3", "color4", "float" ],
	"over" : [ "color4" ],
	"overlay" : [ "color3", "color4", "float" ],
	"plus" : [ "color3", "color4", "float" ],
	"premult" : [ "color4" ],
	"screen" : [ "color3", "color4", "float" ],
	"unpremult" : [ "color4" ],

	"ifequal" : [
		"color3",
		"color3B",
		"color3I",
		"color4",
		"color4B",
		"color4I",
		"float",
		"floatB",
		"floatI",
		"vector2",
		"vector2B",
		"vector2I",
		"vector3",
		"vector3B",
		"vector3I",
		"vector4",
		"vector4B",
		"vector4I",
		"boolean",
		"booleanB",
		"booleanI",
		"integer",
		"integerB",
		"integerI",
		"matrix33",
		"matrix33B",
		"matrix33I",
		"matrix44",
		"matrix44B",
		"matrix44I",
	],
	"ifgreater" : [
		"color3",
		"color3I",
		"color4",
		"color4I",
		"float",
		"floatI",
		"vector2",
		"vector2I",
		"vector3",
		"vector3I",
		"vector4",
		"vector4I",
		"boolean",
		"booleanI",
		"integer",
		"integerI",
		"matrix33",
		"matrix33I",
		"matrix44",
		"matrix44I",
	],
	"ifgreatereq" : [
		"color3",
		"color3I",
		"color4",
		"color4I",
		"float",
		"floatI",
		"vector2",
		"vector2I",
		"vector3",
		"vector3I",
		"vector4",
		"vector4I",
		"boolean",
		"booleanI",
		"integer",
		"integerI",
		"matrix33",
		"matrix33I",
		"matrix44",
		"matrix44I",
	],
	"switch" : [
		"color3",
		"color3I",
		"color4",
		"color4I",
		"float",
		"floatI",
		"vector2",
		"vector2I",
		"vector3",
		"vector3I",
		"vector4",
		"vector4I",
		"matrix33",
		"matrix33I",
		"matrix44",
		"matrix44I",
	],

	"blur" : [ "color3", "color4", "float", "vector2", "vector3", "vector4" ],
	"heighttonormal" : [ "vector3" ],

	"bitangent" : [ "vector3" ],
	"bump" : [ "vector3" ],
	"geomcolor" : [ "color3", "color4", "float" ],
	"geompropvalue" : [
		"boolean",
		"color3",
		"color4",
		"float",
		"integer",
		"vector2",
		"vector3",
		"vector4",
	],
	"normal" : [ "vector3" ],
	"position" : [ "vector3" ],
	"tangent" : [ "vector3" ],
	"texcoord" : [ "vector2", "vector3" ],

	"clamp" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
	],
	"crossproduct" : [ "vector3" ],
	"determinant" : [ "matrix33", "matrix44" ],
	"distance" : [ "vector2", "vector3", "vector4" ],
	"dotproduct" : [ "vector2", "vector3", "vector4" ],
	"invert" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
	],
	"invertmatrix" : [ "matrix33", "matrix44" ],
	"magnitude" : [ "vector2", "vector3", "vector4" ],
	"normalize" : [ "vector2", "vector3", "vector4" ],
	"normalmap" : [ "float", "vector2" ],
	"absval" : [ "color3", "color4", "float", "vector2", "vector3", "vector4" ],
	"acos" : [ "float", "vector2", "vector3", "vector4" ],
	"asin" : [ "float", "vector2", "vector3", "vector4" ],
	"ceil" : [ "color3", "color4", "float", "integer", "vector2", "vector3", "vector4" ],
	"cos" : [ "float", "vector2", "vector3", "vector4" ],
	"exp" : [ "float", "vector2", "vector3", "vector4" ],
	"ln" : [ "float", "vector2", "vector3", "vector4" ],
	"floor" : [ "color3", "color4", "float", "integer", "vector2", "vector3", "vector4" ],
	"round" : [ "color3", "color4", "float", "integer", "vector2", "vector3", "vector4" ],
	"sign" : [ "color3", "color4", "float", "vector2", "vector3", "vector4" ],
	"sin" : [ "float", "vector2", "vector3", "vector4" ],
	"sqrt" : [ "float", "vector2", "vector3", "vector4" ],
	"tan" : [ "float", "vector2", "vector3", "vector4" ],
	"place2d" : [ "vector2" ],
	"reflect" : [ "vector3" ],
	"refract" : [ "vector3" ],
	"rotate2d" : [ "vector2" ],
	"rotate3d" : [ "vector3" ],
	"transformnormal" : [ "vector3" ],
	"transformpoint" : [ "vector3" ],
	"transformvector" : [ "vector3" ],
	"transformmatrix" : [ "vector2M3", "vector3", "vector3M4", "vector4" ],
	"transpose" : [ "matrix33", "matrix44" ],
	"add" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"matrix33",
		"matrix33FA",
		"matrix44",
		"matrix44FA",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
		"integer",
		"bsdf",
		"edf",
	],
	"atan2" : [ "float", "vector2", "vector3", "vector4" ],
	"divide" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"matrix33",
		"matrix44",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
	],
	"max" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
	],
	"min" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
	],
	"modulo" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
	],
	"multiply" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"matrix33",
		"matrix44",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
		"bsdfC",
		"bsdfF",
		"edfC",
		"edfF",
	],
	"power" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
	],
	"safepower" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
	],
	"subtract" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"matrix33",
		"matrix33FA",
		"matrix44",
		"matrix44FA",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
		"integer",
	],

	"glossiness_anisotropy" : None,
	"roughness_anisotropy" : None,
	"roughness_dual" : None,
	"lama_add" : [ "bsdf", "edf" ],
	"lama_conductor" : None,
	"lama_dielectric" : None,
	"lama_diffuse" : None,
	"lama_emission" : None,
	"lama_generalized_schlick" : None,
	"lama_iridescence" : None,
	"lama_layer" : [ "bsdf" ],
	"lama_mix" : [ "bsdf", "edf" ],
	"lama_sss" : None,
	"lama_sheen" : None,
	"lama_surface" : None,
	"lama_translucent" : None,
	"open_pbr_surface" : [ "surfaceshader" ],
	"standard_surface" : [ "surfaceshader" ],
	"surface" : None,

	"constant" : [
		"boolean",
		"color3",
		"color4",
		"float",
		"integer",
		"matrix33",
		"matrix44",
		"vector2",
		"vector3",
		"vector4",
		"string",
	],
	"randomfloat" : [ "float", "integer" ],

	"cellnoise2d" : [ "float" ],
	"checkerboard" : [ "color3" ],
	"circle" : [ "float" ],
	"cloverleaf" : [ "float" ],
	"crosshatch" : [ "color3" ],
	"fractal3d" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
	],
	"grid" : [ "color3" ],
	"hexagon" : [ "float" ],
	"line" : [ "float" ],
	"noise2d" : [
		"color3",
		"color3FA",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
		"color4",
	],
	"ramp4" : [ "color3", "color4", "float", "vector2", "vector3", "vector4" ],
	"ramplr" : [ "color3", "color4", "float", "vector2", "vector3", "vector4" ],
	"ramptb" : [ "color3", "color4", "float", "vector2", "vector3", "vector4" ],
	"splitlr" : [ "color3", "color4", "float", "vector2", "vector3", "vector4" ],
	"splittb" : [ "color3", "color4", "float", "vector2", "vector3", "vector4" ],
	"tiledcircles" : [ "color3" ],
	"tiledcloverleafs" : [ "color3" ],
	"tiledhexagons" : [ "color3" ],
	"trianglewave" : [ "float" ],
	"unifiednoise2d" : [ "float" ],
	"worleynoise2d" : [ "float", "vector2", "vector3" ],

	"cellnoise3d" : [ "float" ],
	"noise3d" : [
		"color3",
		"color3FA",
		"color4",
		"color4FA",
		"float",
		"vector2",
		"vector2FA",
		"vector3",
		"vector3FA",
		"vector4",
		"vector4FA",
	],
	"randomcolor" : [ "float", "integer" ],
	"unifiednoise3d" : [ "float" ],
	"worleynoise3d" : [ "float", "vector2", "vector3" ],

	"hextiledimage" : [ "color3", "color4" ],
	"hextilednormalmap" : [ "vector3" ],
	"image" : [ "color3", "color4", "float", "vector2", "vector3", "vector4" ],
	"tiledimage" : [ "color3", "color4", "float", "vector2", "vector3", "vector4" ],

	"logical_and" : None,
	"logical_or" : None,
	"logical_not" : None,
	"logical_xor" : None,
	# Not `filename`, whose generated OSL doesn't compile.
	"geompropvalueuniform" : [ "string" ],
	"fract" : [ "color3", "color4", "float", "vector2", "vector3", "vector4" ],

	"facingratio" : [ "float" ],
	"gooch_shade" : None,
	"viewdirection" : [ "vector3" ],

	# Not `filename` (its OSL doesn't compile) or `lightshader`.
	"dot" : [
		"boolean", "color3", "color4", "float", "integer", "matrix33", "matrix44", "string",
		"vector2", "vector3", "vector4", "surfaceshader", "displacementshader", "volumeshader",
	],

	"disney_principled" : None,
	"gltf_pbr" : [ "surfaceshader" ],
	"open_pbr_anisotropy" : None,
	"surface_unlit" : None,
	"displacement" : [ "float", "vector3" ],
	"layer" : [ "bsdf", "vdf" ],
	# MaterialX has no OSL implementation : Cycles converts it to its own nodes.
	"volume" : None,
	"artistic_ior" : None,
	"blackbody" : None,
	"burley_diffuse_bsdf" : None,
	"chiang_hair_bsdf" : None,
	"conductor_bsdf" : None,
	"dielectric_bsdf" : None,
	"generalized_schlick_bsdf" : None,
	"oren_nayar_diffuse_bsdf" : None,
	"sheen_bsdf" : None,
	"subsurface_bsdf" : None,
	"translucent_bsdf" : None,
	"generalized_schlick_edf" : None,
	"uniform_edf" : None,
	# As `volume`.
	"absorption_vdf" : None,
	"chiang_hair_absorption_from_color" : None,
	"chiang_hair_roughness" : None,
	"deon_hair_absorption_from_melanin" : None,

	"fractal2d" : [
		"color3", "color3FA", "color4", "color4FA", "float", "vector2", "vector2FA",
		"vector3", "vector3FA", "vector4", "vector4FA",
	],
	"ramp" : None,
	"ramp_gradient" : None,

	"latlongimage" : None,
	"triplanarprojection" : [ "color3", "color4", "float", "vector2", "vector3", "vector4" ],
	"gltf_anisotropy_image" : None,
	"gltf_colorimage" : None,
	"gltf_image" : [ "color3_color3_1_0", "color4_color4_1_0", "float_float_1_0", "vector3_vector3_1_0" ],
	"gltf_iridescence_thickness" : [ "float_1_0" ],
	"gltf_normalmap" : [ "vector3_1_0" ],

	# Not in the menu but needed for some renderer backends
	"UsdPreviewSurface" : [ "surfaceshader" ],
	"UsdTransform2d" : None,
	"UsdUVTexture" : None,
	# MaterialX nodedef signatures (ND_UsdPrimvarReader_<type>), not USD type names.
	# IECoreMaterialX::ShaderNetworkAlgo maps the USD names onto these.
	"UsdPrimvarReader" : [
		"float", "vector2", "vector3", "vector4", "integer", "string"
	],
	"anisotropic" : [ "vdf" ],

}

def nodeDefNameFromBaseName( baseName, signature = None ) :

	# Will return the first category found if category is None
	if baseName in signatures :
		sigs = signatures.get( baseName, None )
		if not signature and not sigs :
			return "ND_{}".format( baseName )
		if not signature :
			return "ND_{}_{}".format( baseName, sigs[0] )
		if signature in sigs :
			return "ND_{}_{}".format( baseName, signature )
	return None

def collectShaderNodeDefs() :

	shaderNodeDefs = []

	for baseName, sigs in signatures.items() :
		if sigs == None :
			shaderNodeDefs.append( "ND_{}".format( baseName ) )
		else :
			for signature in sigs :
				shaderNodeDefs.append( "ND_{}_{}".format( baseName, signature ) )
	
	return shaderNodeDefs

def generateOSLCode( buildDir ) :

	import os
	import MaterialX as mx
	import MaterialX.PyMaterialXGenShader as mxGenShader
	import MaterialX.PyMaterialXGenOsl as mxGenOsl

	shaderNodeDefs = collectShaderNodeDefs()

	searchPath = mx.FileSearchPath( os.environ.get( "PXR_MTLX_STDLIB_SEARCH_PATHS", "" ) )
	libraryFolders = [ "libraries" ]

	mxDoc = mx.createDocument()
	mx.loadLibraries( libraryFolders, searchPath, mxDoc )

	# Use Gaffer's overrides for some OSL implementations. They backport the upstream
	# MaterialX fix that keeps UDIM tiles when flipping V. See `materialX/gaffer/genosl/README.md`.
	# Keep in sync with `g_gafferOSLImplementations` in `IECoreMaterialX/ShaderNetworkAlgo.cpp`.
	for t in ( "float", "color3", "color4", "vector2", "vector3", "vector4" ) :
		implementation = mxDoc.getImplementation( "IM_image_{}_genosl".format( t ) )
		if implementation is not None :
			implementation.setFile( "gaffer/genosl/mx_image_{}.osl".format( t ) )
	# MaterialX implements these inline. `translucent_bsdf` uses a closure that Cycles
	# doesn't provide, and Cycles crashes on a `layer()` with an empty base.
	# `viewdirection` uses the renderer's `I`, which renderers define differently.
	# MaterialX 1.39.4 has only stubs for the hair helpers in OSL (constant or zero outputs).
	for name in (
		"translucent_bsdf", "layer_bsdf", "layer_vdf", "viewdirection_vector3",
		"deon_hair_absorption_from_melanin", "chiang_hair_absorption_from_color", "chiang_hair_roughness",
	) :
		implementation = mxDoc.getImplementation( "IM_{}_genosl".format( name ) )
		if implementation is not None :
			implementation.removeAttribute( "sourcecode" )
			implementation.setFile( "gaffer/genosl/mx_{}.osl".format( name ) )
			implementation.setFunction( "mx_{}".format( name ) )
	# `anisotropic_vdf` uses a closure that Cycles doesn't provide, for the medium of
	# transmissive surfaces (`open_pbr_surface`, `gltf_pbr`).
	implementation = mxDoc.getImplementation( "IM_anisotropic_vdf_genosl" )
	if implementation is not None :
		implementation.setFile( "gaffer/genosl/mx_anisotropic_vdf.osl" )
	# Backports Cycles 5.2's fix to the `subsurface_bssrdf` closure. Remove with Cycles 5.2.
	implementation = mxDoc.getImplementation( "IM_subsurface_bsdf_genosl" )
	if implementation is not None :
		implementation.setFile( "gaffer/genosl/mx_subsurface_bsdf.osl" )
	# This runs from the source tree at build time, and the installed tree otherwise.
	gafferMaterialXDir = os.path.join( os.path.dirname( os.path.abspath( __file__ ) ), "..", "..", "materialX" )

	generator = mxGenOsl.OslShaderGenerator.create()
	context = mxGenShader.GenContext( generator )
	context.getOptions().addUpstreamDependencies = False
	context.registerSourceCodeSearchPath( mx.FileSearchPath( os.path.normpath( gafferMaterialXDir ) ) )
	context.registerSourceCodeSearchPath( searchPath )
	context.getOptions().fileTextureVerticalFlip = True

	mtlxShaders = []

	for mxNodeDef in mxDoc.getNodeDefs() :
		shaderNodeDef = mxNodeDef.getName()
		if not shaderNodeDef in shaderNodeDefs :
			continue
		if any( o.getType() == "material" for o in mxNodeDef.getActiveOutputs() ) :
			# Nodes that output a `material` (eg. `lama_surface`) can't be
			# generated as standalone OSL shaders : MaterialX skips the
			# `surfacematerial` node inside the function, leaving code that
			# doesn't compile. RenderMan maps `lama_surface` to its native
			# `LamaSurface` instead.
			continue
		uniqueName = shaderNodeDef.removeprefix( "ND_" )
		mxNode = mxDoc.addNodeInstance( mxNodeDef, uniqueName )
		try :
			mxShader = generator.generate( shaderNodeDef, mxNode, context )
			code = mxShader.getSourceCode( "pixel" )
			outFile = os.path.join( buildDir, "__" + shaderNodeDef + ".osl" )
			with open( outFile, "w" ) as f:
				f.write(code)
			mtlxShaders.append( outFile )
		except :
			print( "No MaterialX implementation found for {}".format( shaderNodeDef ) )
	
	return mtlxShaders
