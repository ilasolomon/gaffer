#!/usr/bin/env bash
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Builds the patched Cortex (branch mtlx-usd-10.8 : MaterialX shader ids, USD materials, texture
# colour spaces, GeomSubsets...) in the box, into the second copy of the dependency bundle
# ($GAFFERX_CORTEX_BUILD), then copies its USD module into the Gaffer build. Only IECoreUSD differs
# from the bundle's own Cortex. Extra arguments are SCons targets (default : installCore installScene
# installUSD).
set -euo pipefail
here=$( dirname "$( readlink -f "$0" )" )
source "$here/config.sh"
gafferxEnterBox "$@"

D=$GAFFERX_CORTEX_BUILD
[ -d "$D/lib" ] || { echo "No dependency bundle in $D : run installDependencies.sh first" ; exit 1 ; }
python=$( gafferxPython "$D" )
source "$here/sconsSetup.sh" "$D"

export GAFFERX_DEPENDENCIES=$D GAFFERX_PYTHON_VERSION=${python#python}
export LD_LIBRARY_PATH=$D/lib
cd "$GAFFERX_CORTEX_SOURCE"
targets=( "$@" )
[ $# -eq 0 ] && targets=( installCore installScene installUSD )
"$D/bin/$python" "$GAFFERX_SCONS/bin/scons" -j "$GAFFERX_JOBS" OPTIONS="$here/cortexOptions.py" "${targets[@]}"

if [ -d "$GAFFERX_BUILD/lib" ] ; then
	cp "$D/lib/libIECoreUSD.so" "$GAFFERX_BUILD/lib/"
	cp "$D/python/IECoreUSD/_IECoreUSD.so" "$D/python/IECoreUSD/__init__.py" "$GAFFERX_BUILD/python/IECoreUSD/"
	echo "Copied IECoreUSD into $GAFFERX_BUILD"
fi
