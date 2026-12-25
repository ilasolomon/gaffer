#!/usr/bin/env bash
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Makes the Rocky Linux 9 container (distrobox) that Cortex, the MoonRay client kit, Gaffer and MoonRay
# are compiled in, with GCC 14 (the compiler Gaffer's dependency bundle and MoonRay's CY2026 profile
# are built with). The programs it builds run on the host as they are.
#
#   createBox.sh          CPU only
#   createBox.sh --gpu    also the CUDA 12.8 toolkit, and the host's NVIDIA driver inside (for MoonRay XPU)
#
# Needs distrobox and podman (or docker) on the host, and the OpenMoonRay checkout (getSources.sh) :
# its prerequisite installer is used. Running it again installs what is missing.
set -euo pipefail
source "$( dirname "$( readlink -f "$0" )" )/config.sh"

gpu=${GAFFERX_GPU:-0}
[ "${1:-}" = --gpu ] && gpu=1

prerequisites=$GAFFERX_MOONRAY_SOURCE/building/scripts/install-rocky9-prerequisites.sh
[ -f "$prerequisites" ] || { echo "No $prerequisites : run getSources.sh first" ; exit 1 ; }

if [ -z "${GAFFERX_IN_BOX:-}" ] ; then
	if ! distrobox list | awk -F'|' '{ gsub( / /, "", $2 ); print $2 }' | grep -qx "$GAFFERX_BOX" ; then
		args=( --name "$GAFFERX_BOX" --image quay.io/rockylinux/rockylinux:9 --yes )
		[ $gpu = 1 ] && args+=( --nvidia )
		distrobox create "${args[@]}"
	fi
	# The rest runs in the box : this script again. (distrobox evaluates a command line given to it
	# again, so commands are kept in this file rather than passed as a string.)
	exec distrobox enter "$GAFFERX_BOX" -- env GAFFERX_IN_BOX=1 GAFFERX_GPU=$gpu \
		GAFFERX_ROOT="$GAFFERX_ROOT" GAFFERX_MOONRAY_SOURCE="$GAFFERX_MOONRAY_SOURCE" bash "$( readlink -f "$0" )"
fi

# MoonRay's build tools : GCC 14, CMake, Git LFS, X11 and OpenGL headers...
sudo bash "$prerequisites"
# Gaffer's build : Inkscape draws its icons, and GLU (GLEW includes its header). The MoonRay client kit : libcurl.
sudo dnf install -y inkscape mesa-libGLU-devel libcurl-devel which
# System TBB and OpenVDB headers would be picked up in place of the bundle's ones.
for p in tbb-devel openvdb-devel ; do
	if rpm -q "$p" > /dev/null ; then
		sudo dnf remove -y "$p"
	fi
done
if [ $gpu = 1 ] ; then
	# The toolkit only : the driver is the host's (distrobox create --nvidia). The CUDA runtime
	# packages would pull in driver packages.
	sudo dnf config-manager --add-repo https://developer.download.nvidia.com/compute/cuda/repos/rhel9/x86_64/cuda-rhel9.repo
	sudo dnf install -y cuda-toolkit-12-8
fi
source /opt/rh/gcc-toolset-14/enable
echo "Box $GAFFERX_BOX is ready : $( g++ --version | head -1 ), $( cmake --version | head -1 ), Inkscape $( inkscape --version 2> /dev/null | awk '{ print $2 }' )."
