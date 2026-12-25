#!/usr/bin/env bash
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Clones the patched Cortex and OpenMoonRay next to this Gaffer checkout (into $GAFFERX_ROOT),
# on the branches this Gaffer branch is built with. Existing checkouts are left as they are.
# Needs git and git-lfs on the host (MoonRay's test data uses LFS).
set -euo pipefail
source "$( dirname "$( readlink -f "$0" )" )/config.sh"

if [ ! -d "$GAFFERX_CORTEX_SOURCE/.git" ] ; then
	git clone --branch mtlx-usd-10.8 https://github.com/ilasolomon/cortex.git "$GAFFERX_CORTEX_SOURCE"
fi

if [ ! -d "$GAFFERX_MOONRAY_SOURCE/.git" ] ; then
	git lfs install --skip-repo
	# The branch's .gitmodules names the forked submodules (moonray, scene_rdl2, arras4_core,
	# moonshine, materialx_shaders) and OpenMoonRay's own repositories for the others.
	git clone --recurse-submodules --branch gaffer_moonray-2026.51 \
		https://github.com/ilasolomon/openmoonray.git "$GAFFERX_MOONRAY_SOURCE"
fi

echo "Gaffer      : $GAFFERX_GAFFER_SOURCE ($( git -C "$GAFFERX_GAFFER_SOURCE" branch --show-current ))"
echo "Cortex      : $GAFFERX_CORTEX_SOURCE ($( git -C "$GAFFERX_CORTEX_SOURCE" branch --show-current ))"
echo "OpenMoonRay : $GAFFERX_MOONRAY_SOURCE ($( git -C "$GAFFERX_MOONRAY_SOURCE" branch --show-current ))"
