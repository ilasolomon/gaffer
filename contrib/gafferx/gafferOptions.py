# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# SCons options for building Gaffer[X] against Gaffer's dependency bundle, in the Rocky Linux 9 box with
# GCC 14 (used by buildGaffer.sh, which passes BUILD_DIR, MATERIALX_ROOT, MOONRAY_ROOT, ARNOLD_ROOT and
# RENDERMAN_ROOT on the command line).

CXXFLAGS = [ "-pipe", "-Wall", "-Wextra" ]
BUILD_TYPE = "RELEASE"
# Upstream's CI builds with warnings as errors; keep them visible without stopping on them.
WARNINGS_AS_ERRORS = False
# Inkscape draws the icons; without them the GUI doesn't open a window.
INKSCAPE = "/usr/bin/inkscape"
# GCC 14 by its path : the bundle was built with it. Rocky's system g++ (GCC 11) would build the
# Python bindings with another pybind11 ABI key, which crashes OCIO conversions in GafferImage.
CXX = "/opt/rh/gcc-toolset-14/root/usr/bin/g++"
# SCons doesn't pass the shell's environment on. GAFFER_JEMALLOC reaches the step that runs Gaffer
# during the build (exporting the .gfr extension nodes), which goes without jemalloc in the box.
ENV_VARS_TO_IMPORT = "PATH GAFFER_JEMALLOC"
