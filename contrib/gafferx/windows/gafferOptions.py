# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# SCons options for building Gaffer[X] against Gaffer's dependency bundle on Windows (used by
# buildGaffer.bat, which sets the environment variables). Based on Gaffer's own CI options
# (.github/workflows/main/sconsOptions).

import os

BUILD_DIR = os.environ["GAFFERX_BUILD"]
BUILD_CACHEDIR = os.path.join( os.environ["GAFFERX_SCONS_CACHE"], "gaffer" )
BUILD_TYPE = "RELEASE"

LOCATE_DEPENDENCY_LIBPATH = os.path.join( BUILD_DIR, "lib" )
LOCATE_DEPENDENCY_PYTHONPATH = os.path.join( BUILD_DIR, "python" )
GLEW_LIB_SUFFIX = "32"

MATERIALX_ROOT = os.path.join( BUILD_DIR, "materialX" )

# Empty for a build without them. The extensions are installed by version (renderMan\28.0,
# arnold\7.4...), so building again with another version adds it beside the first.
ARNOLD_ROOT = os.environ.get( "ARNOLD_ROOT", "" )
RENDERMAN_ROOT = os.environ.get( "RENDERMAN_ROOT", "" )
# A MoonRay install built against this dependency bundle. With forward slashes, as it goes into a
# C++ string.
MOONRAY_ROOT = os.environ.get( "MOONRAY_ROOT", "" ).replace( "\\", "/" )
DELIGHT_ROOT = ""
ONNX_ROOT = ""

INKSCAPE = os.environ["INKSCAPE"]

ENV_VARS_TO_IMPORT = "PATH"
