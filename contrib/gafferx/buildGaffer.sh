#!/usr/bin/env bash
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Builds Gaffer[X] (this checkout) in the box, into $GAFFERX_BUILD (the unpacked dependency bundle),
# with MaterialX, Cycles, and the MoonRay, Arnold and RenderMan modules when their SDKs are given
# ($GAFFERX_MOONRAY_CLIENT if it has been built, ARNOLD_ROOT, RENDERMAN_ROOT). Extra arguments go to
# SCons, eg `buildGaffer.sh MOONRAY_ROOT=` to build without MoonRay.
set -euo pipefail
here=$( dirname "$( readlink -f "$0" )" )
source "$here/config.sh"
gafferxEnterBox "$@"

B=$GAFFERX_BUILD
[ -d "$B/lib" ] || { echo "No dependency bundle in $B : run installDependencies.sh first" ; exit 1 ; }
python=$( gafferxPython "$B" )
source "$here/sconsSetup.sh" "$B"

moonray=
[ -d "$GAFFERX_MOONRAY_CLIENT/lib" ] && moonray=$GAFFERX_MOONRAY_CLIENT

export LD_LIBRARY_PATH=$B/lib
export PYTHONPATH=$B/python:$PYTHONPATH
export PXR_MTLX_STDLIB_SEARCH_PATHS=$B/materialX
# The build runs Gaffer once. A jemalloc rebuilt on the host (buildJemalloc.sh) needs the host's
# newer glibc and doesn't load in the box, so that run goes without it.
export GAFFER_JEMALLOC=0

cd "$GAFFERX_GAFFER_SOURCE"
exec "$B/bin/$python" "$GAFFERX_SCONS/bin/scons" -j "$GAFFERX_JOBS" build \
	OPTIONS="$here/gafferOptions.py" \
	BUILD_DIR="$B" \
	MATERIALX_ROOT="$B/materialX" \
	MOONRAY_ROOT="$moonray" \
	ARNOLD_ROOT="$ARNOLD_ROOT" \
	RENDERMAN_ROOT="$RENDERMAN_ROOT" \
	"$@"
