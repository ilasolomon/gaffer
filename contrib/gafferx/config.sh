# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Settings shared by the Gaffer[X] build scripts, sourced by each of them. Every setting can be
# overridden in the environment, or in $GAFFERX_ROOT/config.local.sh (sourced first, if it exists).
# Paths must not contain spaces. Everything must be under $HOME : the build box only sees the home
# directory (and the host's / at /run/host).

_gafferxScripts=$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )

# The folder holding everything : the sources, the builds and MoonRay. By default the folder holding
# this Gaffer checkout (<root>/gaffer/contrib/gafferx).
: "${GAFFERX_ROOT:=$( cd "$_gafferxScripts/../../.." && pwd )}"
if [ -f "$GAFFERX_ROOT/config.local.sh" ] ; then
	source "$GAFFERX_ROOT/config.local.sh"
fi

# Sources.
: "${GAFFERX_GAFFER_SOURCE:=$GAFFERX_ROOT/gaffer}"          # ilasolomon/gaffer, branch materialx-main
: "${GAFFERX_CORTEX_SOURCE:=$GAFFERX_ROOT/cortex}"          # ilasolomon/cortex, branch mtlx-usd-10.8
: "${GAFFERX_MOONRAY_SOURCE:=$GAFFERX_ROOT/openmoonray}"    # ilasolomon/openmoonray, branch gaffer_moonray-2026.51

# Builds.
: "${GAFFERX_BUILD:=$GAFFERX_ROOT/build/gaffer}"                    # Gaffer : the dependency bundle plus Gaffer
: "${GAFFERX_CORTEX_BUILD:=$GAFFERX_ROOT/build/cortex}"             # a second copy of the bundle, for Cortex
: "${GAFFERX_MOONRAY_CLIENT:=$GAFFERX_ROOT/build/moonray-client}"   # the MoonRay client kit (MOONRAY_ROOT)
: "${GAFFERX_MOONRAY_CLIENT_SRC:=$GAFFERX_MOONRAY_CLIENT-src}"      # its dependencies' downloads and builds
: "${GAFFERX_MOONRAY_CLIENT_BUILD:=$GAFFERX_MOONRAY_CLIENT-build}"  # its own build trees
: "${GAFFERX_DOWNLOADS:=$GAFFERX_ROOT/build/downloads}"
: "${GAFFERX_SCONS:=$GAFFERX_ROOT/build/scons}"

# MoonRay, built by its own superbuild : downloads, dependency builds and installs.
: "${GAFFERX_MOONRAY_WORK:=$GAFFERX_ROOT/moonray-work}"
# The CUDA/OptiX (XPU) profile needs the OptiX 7.6 SDK headers (OPTIX_ROOT, the folder holding
# include/optix.h; NVIDIA developer login) and CUDA 12.8. Without OPTIX_ROOT, MoonRay is CPU only.
: "${OPTIX_ROOT:=}"
: "${CUDA_ROOT:=/usr/local/cuda-12.8}"
if [ -n "$OPTIX_ROOT" ] ; then
	: "${GAFFERX_MOONRAY_PROFILE:=rocky9-vfx2026-xpu}"
else
	: "${GAFFERX_MOONRAY_PROFILE:=rocky9-vfx2026}"
fi
: "${GAFFERX_MOONRAY_INSTALL:=$GAFFERX_MOONRAY_WORK/install/$GAFFERX_MOONRAY_PROFILE-moonray-release}"
: "${GAFFERX_MOONRAY_DEPS:=$GAFFERX_MOONRAY_WORK/install/$GAFFERX_MOONRAY_PROFILE-deps}"

# Optional renderers : leave empty to build without them.
: "${ARNOLD_ROOT:=}"        # eg /opt/Arnold-7.5.3.0-linux
: "${RENDERMAN_ROOT:=}"     # eg /opt/pixar/RenderManProServer-27.3

# The Rocky Linux 9 container everything is compiled in (made by createBox.sh).
: "${GAFFERX_BOX:=gafferx-rocky9}"

# Compilers run at once. Each C++ compiler can take 1-2 GB : with 32 GB, 12 to 16 is safe.
: "${GAFFERX_JOBS:=12}"

_gafferxVars="GAFFERX_ROOT GAFFERX_GAFFER_SOURCE GAFFERX_CORTEX_SOURCE GAFFERX_MOONRAY_SOURCE GAFFERX_BUILD
GAFFERX_CORTEX_BUILD GAFFERX_MOONRAY_CLIENT GAFFERX_MOONRAY_CLIENT_SRC GAFFERX_MOONRAY_CLIENT_BUILD GAFFERX_DOWNLOADS GAFFERX_SCONS GAFFERX_MOONRAY_WORK OPTIX_ROOT CUDA_ROOT
GAFFERX_MOONRAY_PROFILE GAFFERX_MOONRAY_INSTALL GAFFERX_MOONRAY_DEPS ARNOLD_ROOT RENDERMAN_ROOT GAFFERX_BOX GAFFERX_JOBS"

# Runs the calling script again inside the box (with the same settings), unless it is already there.
# Call it as : gafferxEnterBox "$@"
gafferxEnterBox() {
	if [ -n "${GAFFERX_IN_BOX:-}" ] ; then
		if [ ! -f /opt/rh/gcc-toolset-14/enable ] ; then
			echo "No GCC 14 in the box $GAFFERX_BOX : run createBox.sh" >&2
			exit 1
		fi
		source /opt/rh/gcc-toolset-14/enable
		export CC=gcc CXX=g++
		_gafferxLinkHostPaths
		return
	fi
	local vars=( GAFFERX_IN_BOX=1 ) v
	for v in $_gafferxVars ; do
		vars+=( "$v=${!v}" )
	done
	exec distrobox enter "$GAFFERX_BOX" -- env "${vars[@]}" bash "$( readlink -f "$0" )" "$@"
}

# Inside the box, the host's folders outside $HOME are under /run/host. Renderer SDKs are linked
# at their host paths, so that the paths compiled into the build are the ones the host has.
# The dependency bundle's CMake files name the folder it was built in on Gaffer's CI : that is
# linked to the Gaffer build, for the CMake projects (the MoonRay client kit) that use them.
_gafferxLinkHostPaths() {
	local p
	for p in "$ARNOLD_ROOT" "$RENDERMAN_ROOT" "$OPTIX_ROOT" ; do
		if [ -n "$p" ] && [ ! -e "$p" ] && [ -e "/run/host$p" ] ; then
			sudo mkdir -p "$( dirname "$p" )"
			sudo ln -s "/run/host$p" "$p"
		fi
	done
	local ci=/__w/dependencies/dependencies/build/$( gafferxDependenciesName )
	if [ -d "$GAFFERX_BUILD/lib" ] && [ "$( readlink "$ci" )" != "$GAFFERX_BUILD" ] ; then
		sudo mkdir -p "$( dirname "$ci" )"
		sudo ln -sfn "$GAFFERX_BUILD" "$ci"
	fi
}

# The dependency bundle this Gaffer version builds with, eg gafferDependencies-12.0.0a5-linux-platform26.
gafferxDependenciesURL() {
	local url
	url=$( sed -n 's/^defaultURL = "\(.*\)"/\1/p' "$GAFFERX_GAFFER_SOURCE/.github/workflows/main/installDependencies.py" )
	url=${url//\{platform\}/linux}
	url=${url//\{vfxPlatform\}/platform26}
	echo "${url//\{extension\}/tar.gz}"
}
gafferxDependenciesName() {
	basename "$( gafferxDependenciesURL )" .tar.gz
}

# The bundle's Python, eg python3.13.
gafferxPython() {
	basename "$( ls "$1"/bin/python3.[0-9]* | grep -E 'python3\.[0-9]+$' | sort -V | tail -1 )"
}
