# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Sourced by buildCortex.sh and buildGaffer.sh, with a dependency bundle as argument : installs SCons
# into $GAFFERX_SCONS (once) with the bundle's Python, and puts it on PYTHONPATH. SCons runs under the
# bundle's Python because Gaffer's SConstruct imports MaterialX's Python bindings (the bundle's) to
# generate OSL shaders. The bundle's Python has no ssl module, so pip can't download : the wheel is
# downloaded with curl (and checked) and installed from the file.

_bundle=$1
_python=$_bundle/bin/$( gafferxPython "$_bundle" )
if [ ! -x "$GAFFERX_SCONS/bin/scons" ] ; then
	_wheel=$GAFFERX_DOWNLOADS/scons-4.11.1-py3-none-any.whl
	mkdir -p "$GAFFERX_DOWNLOADS"
	if [ ! -f "$_wheel" ] ; then
		curl -fL --retry 3 -o "$_wheel.part" \
			https://files.pythonhosted.org/packages/8e/43/d6285848e893c19682c06e92679dc1a07d37ff7ea148747b1df681ec496c/scons-4.11.1-py3-none-any.whl
		mv "$_wheel.part" "$_wheel"
	fi
	echo "454cef364348053422696e3d2ecb4fa593c96a624f955842eaaea64f95c8d11d  $_wheel" | sha256sum -c --quiet
	LD_LIBRARY_PATH=$_bundle/lib "$_python" -m pip install --no-index --no-warn-script-location --disable-pip-version-check \
		--target "$GAFFERX_SCONS" "$_wheel"
fi
export PYTHONPATH=$GAFFERX_SCONS${PYTHONPATH:+:$PYTHONPATH}
