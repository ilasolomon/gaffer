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

import IECore

import Gaffer

# Register metadata for MoonRay's SceneVariables, which populates the
# MoonRayOptions node and the RenderPassEditor etc.

with IECore.IgnoredExceptions( ImportError ) :

	# Import the submodule directly : these files run while `GafferScene` is first
	# imported, which may be from within `GafferMoonRay`'s own `__init__`.
	import GafferMoonRay.ClassMetadata

	GafferMoonRay.ClassMetadata.registerMetadata(
		"SceneVariables", "option:moonray:",
		ignore = {
			# Gaffer handles these in a renderer-agnostic manner, or the
			# Renderer sets them itself.
			"camera", "dicing_camera", "layer", "frame", "image_width", "image_height",
			"res", "aperture_window", "region_window", "sub_viewport", "min_frame", "max_frame",
			"output_file", "tmp_dir", "machine_id", "num_machines", "task_distribution_type",
			# Debugging switches that make no sense from Gaffer.
			"fatal_bool", "fatal_color", "fatal_int", "fatal_mat3f", "fatal_mat4f", "fatal_rgba", "fatal_vec4f",
			"athena_debug", "debug_console", "debug_pixel", "debug_rays_file", "debug_rays_primary_range",
			"debug_rays_depth_range", "validate_geometry", "info", "log_debug", "log_info",
		},
	)

	# Gaffer's defaults, where they differ from MoonRay's (set by the Renderer too).

	Gaffer.Metadata.registerValue( "option:moonray:enable_presence_shadows", "defaultValue", True )
	Gaffer.Metadata.registerValue(
		"option:moonray:enable_presence_shadows", "description",
		"Whether shadow rays respect a material's presence. On by default in Gaffer (MoonRay's own default is off) : "
		"cutouts cast cut-out shadows, and transmissive MaterialX surfaces cast transparent shadows, as in Arnold "
		"and RenderMan, so that light reaches surfaces behind glass. Off may render faster."
	)

	# Options handled by the Renderer, which become `moonray` command line arguments.

	Gaffer.Metadata.registerValue( "option:moonray:process:execMode", "defaultValue", "" )
	Gaffer.Metadata.registerValue( "option:moonray:process:execMode", "label", "Execution Mode" )
	Gaffer.Metadata.registerValue( "option:moonray:process:execMode", "description", "Whether MoonRay renders on the CPU (scalar or vectorized) or on the CPU and GPU together (XPU). Auto lets MoonRay choose." )
	Gaffer.Metadata.registerValue( "option:moonray:process:execMode", "layout:section", "Process" )
	Gaffer.Metadata.registerValue( "option:moonray:process:execMode", "presetNames", IECore.StringVectorData( [ "Auto", "Scalar", "Vector", "XPU" ] ) )
	Gaffer.Metadata.registerValue( "option:moonray:process:execMode", "presetValues", IECore.StringVectorData( [ "", "scalar", "vector", "xpu" ] ) )
	Gaffer.Metadata.registerValue( "option:moonray:process:execMode", "plugValueWidget:type", "GafferUI.PresetsPlugValueWidget" )

	Gaffer.Metadata.registerValue( "option:moonray:process:threads", "defaultValue", 0 )
	Gaffer.Metadata.registerValue( "option:moonray:process:threads", "label", "Threads" )
	Gaffer.Metadata.registerValue( "option:moonray:process:threads", "description", "The number of render threads. 0 uses all cores." )
	Gaffer.Metadata.registerValue( "option:moonray:process:threads", "layout:section", "Process" )

	Gaffer.Metadata.registerValue( "option:moonray:process:autoTx", "defaultValue", True )
	Gaffer.Metadata.registerValue( "option:moonray:process:autoTx", "label", "Make .tx Textures" )
	Gaffer.Metadata.registerValue(
		"option:moonray:process:autoTx", "description",
		"""
		Gives MoonRay tiled, MIP-mapped `.tx` copies of the image textures it reads (as `maketx --oiio`
		makes them), made before rendering in the cache directory below and remade when a source file
		changes. Untiled textures without MIP maps, such as PNGs and JPEGs, make MoonRay's texture reads
		very slow. The scene and its shaders keep their own paths : only the paths given to MoonRay change.
		Textures that are already tiled and MIP-mapped are used as they are.
		"""
	)
	Gaffer.Metadata.registerValue( "option:moonray:process:autoTx", "layout:section", "Process" )

	Gaffer.Metadata.registerValue( "option:moonray:process:txCachePath", "defaultValue", "" )
	Gaffer.Metadata.registerValue( "option:moonray:process:txCachePath", "label", ".tx Cache Directory" )
	Gaffer.Metadata.registerValue(
		"option:moonray:process:txCachePath", "description",
		"""
		Where the `.tx` textures are made, under each source's absolute path. Empty uses
		`$GAFFERMOONRAY_TX_CACHE`, or `~/.cache/gaffermoonray/tx` (`%LOCALAPPDATA%\\gaffermoonray\\tx`
		on Windows). *Tools > MoonRay > Cache > Purge Converted Textures...* deletes them, in the
		default directory and in those set here in the open script.

		> Caution : Choose a directory used only for this cache. The purge can't tell your own files
		> with names like `albedo.png.tx` from the ones made here, and would delete them too.
		"""
	)
	Gaffer.Metadata.registerValue( "option:moonray:process:txCachePath", "layout:section", "Process" )
	Gaffer.Metadata.registerValue( "option:moonray:process:txCachePath", "plugValueWidget:type", "GafferUI.PathPlugValueWidget" )
	Gaffer.Metadata.registerValue( "option:moonray:process:txCachePath", "path:leaf", False )

	Gaffer.Metadata.registerValue( "option:moonray:background", "defaultValue", "visible" )
	Gaffer.Metadata.registerValue( "option:moonray:background", "label", "Background" )
	Gaffer.Metadata.registerValue(
		"option:moonray:background", "description",
		"""
		How the camera sees the lights at infinity (EnvLight, DistantLight), whose colour MoonRay leaves
		out of the alpha. Visible : as MoonRay renders them. Hidden : not seen directly (they still light
		the scene and show in reflections), so the background is empty and the alpha matches the colour,
		as with Cycles' transparent film. Opaque : seen, and interactive renders (the Viewer, the
		Catalogue) get an alpha of 1, as a final render looks; batch renders write the alpha as Visible
		does. The Viewer's own MoonRay settings choose Hidden or Opaque.
		"""
	)
	Gaffer.Metadata.registerValue( "option:moonray:background", "layout:section", "Global Toggles" )
	Gaffer.Metadata.registerValue( "option:moonray:background", "presetNames", IECore.StringVectorData( [ "Visible", "Hidden", "Opaque" ] ) )
	Gaffer.Metadata.registerValue( "option:moonray:background", "presetValues", IECore.StringVectorData( [ "visible", "hidden", "opaque" ] ) )
	Gaffer.Metadata.registerValue( "option:moonray:background", "plugValueWidget:type", "GafferUI.PresetsPlugValueWidget" )

	# Denoising, handled by the Renderer.

	Gaffer.Metadata.registerValue( "option:moonray:denoise:enabled", "defaultValue", False )
	Gaffer.Metadata.registerValue( "option:moonray:denoise:enabled", "label", "Denoise" )
	Gaffer.Metadata.registerValue(
		"option:moonray:denoise:enabled", "description",
		"""
		Denoises the beauty with MoonRay's denoiser (OptiX or Intel Open Image Denoise). Interactive
		renders denoise the image the Viewer shows, as it refines; batch renders denoise the beauty
		before writing it. AOVs aren't denoised.
		"""
	)
	Gaffer.Metadata.registerValue( "option:moonray:denoise:enabled", "layout:section", "Denoising" )

	Gaffer.Metadata.registerValue( "option:moonray:denoise:engine", "defaultValue", "oidn" )
	Gaffer.Metadata.registerValue( "option:moonray:denoise:engine", "label", "Denoiser" )
	Gaffer.Metadata.registerValue(
		"option:moonray:denoise:engine", "description",
		"""
		OIDN uses its best device. OptiX needs an NVIDIA GPU and a MoonRay built with OptiX. The Viewer's
		denoiser (in Gaffer's MoonRay client) treats the OIDN choices alike.
		"""
	)
	Gaffer.Metadata.registerValue( "option:moonray:denoise:engine", "layout:section", "Denoising" )
	Gaffer.Metadata.registerValue( "option:moonray:denoise:engine", "presetNames", IECore.StringVectorData( [ "OIDN", "OIDN (CPU)", "OIDN (CUDA)", "OptiX" ] ) )
	Gaffer.Metadata.registerValue( "option:moonray:denoise:engine", "presetValues", IECore.StringVectorData( [ "oidn", "oidnCPU", "oidnCUDA", "optix" ] ) )
	Gaffer.Metadata.registerValue( "option:moonray:denoise:engine", "plugValueWidget:type", "GafferUI.PresetsPlugValueWidget" )

	Gaffer.Metadata.registerValue( "option:moonray:denoise:guides", "defaultValue", "albedoNormal" )
	Gaffer.Metadata.registerValue( "option:moonray:denoise:guides", "label", "Guides" )
	Gaffer.Metadata.registerValue(
		"option:moonray:denoise:guides", "description",
		"""
		The images that guide the denoiser, rendered for it : the albedo and the normals keep textures and
		fine detail (fur, hair) that the denoiser would smooth away without them.
		"""
	)
	Gaffer.Metadata.registerValue( "option:moonray:denoise:guides", "layout:section", "Denoising" )
	Gaffer.Metadata.registerValue( "option:moonray:denoise:guides", "presetNames", IECore.StringVectorData( [ "Albedo and Normal", "Albedo", "Normal", "None" ] ) )
	Gaffer.Metadata.registerValue( "option:moonray:denoise:guides", "presetValues", IECore.StringVectorData( [ "albedoNormal", "albedo", "normal", "none" ] ) )
	Gaffer.Metadata.registerValue( "option:moonray:denoise:guides", "plugValueWidget:type", "GafferUI.PresetsPlugValueWidget" )
