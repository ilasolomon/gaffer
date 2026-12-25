#!/usr/bin/env bash
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Builds OpenMoonRay 2026.51 (the patched fork) in the box, with MoonRay's own superbuild
# (openmoonray/building/README.md), into $GAFFERX_MOONRAY_WORK.
#
#   buildMoonRay.sh deps      downloads and builds MoonRay's dependencies (USD, OIIO, Embree...; hours)
#   buildMoonRay.sh moonray   builds and installs MoonRay, with its MaterialX shaders
#   buildMoonRay.sh test      renders MoonRay's smoke-test scenes into $GAFFERX_MOONRAY_WORK/smoke-test
#
# MoonRay is built through the root preset, because the superbuild's MoonRay recipe doesn't offer
# BUILD_MATERIALX_SHADERS, which Gaffer's MaterialX translation needs. The root preset reuses the
# superbuild's dependencies and installs to the same place.
set -euo pipefail
source "$( dirname "$( readlink -f "$0" )" )/config.sh"
gafferxEnterBox "$@"

src=$GAFFERX_MOONRAY_SOURCE
profile=$GAFFERX_MOONRAY_PROFILE
export MOONRAY_WORK_ROOT=$GAFFERX_MOONRAY_WORK
cd "$src"

xpu=()
if [ -n "$OPTIX_ROOT" ] ; then
	xpu=( -DCUDAToolkit_ROOT="$CUDA_ROOT" -DOPTIX_ROOT="$OPTIX_ROOT" )
fi

case "${1:-}" in
deps)
	mkdir -p "$MOONRAY_WORK_ROOT"
	# The superbuild runs dependency builds side by side, each at -j<all CPUs> : that can run out of
	# memory. One at a time (-j 1 outside), GAFFERX_JOBS compilers each.
	cmake -S building --preset "$profile" -B "$MOONRAY_WORK_ROOT/build/$profile" \
		-DMOONRAY_WORK_ROOT="$MOONRAY_WORK_ROOT" -DMOONRAY_JOBS="$GAFFERX_JOBS" "${xpu[@]}"
	cmake --build "$MOONRAY_WORK_ROOT/build/$profile" --target dependencies -- -j 1
	;;
moonray)
	cuda=()
	if [ -n "$OPTIX_ROOT" ] ; then
		cuda=( -DCUDAToolkit_ROOT="$CUDA_ROOT" -DCMAKE_CUDA_COMPILER="$CUDA_ROOT/bin/nvcc" )
	fi
	cmake --preset "$profile-release" -DBUILD_MATERIALX_SHADERS=ON "${cuda[@]}"
	cmake --build --preset "$profile-release" --target install -- -j "$GAFFERX_JOBS"
	;;
test)
	modes="scalar vectorized auto"
	[ -n "$OPTIX_ROOT" ] && modes="$modes xpu"
	bash building/scripts/smoke-test.sh "$GAFFERX_MOONRAY_INSTALL" "$MOONRAY_WORK_ROOT/smoke-test" $modes
	;;
*)
	sed -n '4,13p' "$0" ; exit 1 ;;
esac
