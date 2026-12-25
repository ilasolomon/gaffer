# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# SCons options for building Cortex against Gaffer's dependency bundle (used by buildCortex.sh, which
# sets GAFFERX_DEPENDENCIES and GAFFERX_PYTHON_VERSION). Based on Cortex's own CI options
# (.github/workflows/main/options.posix). Installs into the bundle copy itself.

import os

deps = os.environ["GAFFERX_DEPENDENCIES"]
includes = deps + "/include"
libs = deps + "/lib"

INSTALL_PREFIX = deps
INSTALL_DOC_DIR = deps + "/doc"
INSTALL_PYTHON_DIR = deps + "/python"
INSTALL_IECORE_OPS = ""

LIBPATH = libs

PYTHON = deps + "/bin/python"
pythonABIVersion = os.environ["GAFFERX_PYTHON_VERSION"]
PYTHON_LINK_FLAGS = "-lpython" + pythonABIVersion
PYTHON_INCLUDE_PATH = includes + "/python" + pythonABIVersion
PYTHONPATH = deps + "/python"

BOOST_INCLUDE_PATH = includes
BOOST_LIB_SUFFIX = ""
OPENEXR_INCLUDE_PATH = includes
OIIO_INCLUDE_PATH = includes
OIIO_LIB_PATH = ""
OSL_INCLUDE_PATH = includes
BLOSC_INCLUDE_PATH = includes
FREETYPE_INCLUDE_PATH = includes + "/freetype2"
VDB_INCLUDE_PATH = includes
ALEMBIC_INCLUDE_PATH = includes
HDF5_INCLUDE_PATH = includes
NANOBIND_INCLUDE_PATH = includes
TBB_INCLUDE_PATH = includes
USD_INCLUDE_PATH = includes
USD_LIB_PREFIX = "usd_"

# SCons doesn't pass the shell's PATH on : this one has GCC 14 first (gcc-toolset-14).
ENV_VARS_TO_IMPORT = "PATH"

BUILD_TYPE = "RELEASE"

# GCC 14.2.1, the compiler the bundle was built with. Warnings stay warnings.
WARNINGS_AS_ERRORS = False
CXXFLAGS = [ "-pipe", "-Wall", "-Wextra", "-Wsuggest-override" ]
