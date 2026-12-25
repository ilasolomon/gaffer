# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Sourced by buildCortex.sh and buildGaffer.sh, with a dependency bundle as argument : installs SCons
# into $GAFFERX_SCONS (once) with the bundle's Python, and puts it on PYTHONPATH. SCons runs under the
# bundle's Python because Gaffer's SConstruct imports MaterialX's Python bindings (the bundle's) to
# generate OSL shaders.

_bundle=$1
_python=$_bundle/bin/$( gafferxPython "$_bundle" )
if [ ! -x "$GAFFERX_SCONS/bin/scons" ] ; then
	LD_LIBRARY_PATH=$_bundle/lib "$_python" -m pip install --no-warn-script-location --target "$GAFFERX_SCONS" "scons==4.11.1"
fi
export PYTHONPATH=$GAFFERX_SCONS${PYTHONPATH:+:$PYTHONPATH}
