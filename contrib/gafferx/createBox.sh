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
# its prerequisite installer is used.
set -euo pipefail
source "$( dirname "$( readlink -f "$0" )" )/config.sh"

gpu=0
[ "${1:-}" = --gpu ] && gpu=1

if ! distrobox list | awk -F'|' '{ gsub( / /, "", $2 ); print $2 }' | grep -qx "$GAFFERX_BOX" ; then
	args=( --name "$GAFFERX_BOX" --image quay.io/rockylinux/rockylinux:9 --yes )
	[ $gpu = 1 ] && args+=( --nvidia )
	distrobox create "${args[@]}"
fi

prerequisites=$GAFFERX_MOONRAY_SOURCE/building/scripts/install-rocky9-prerequisites.sh
[ -f "$prerequisites" ] || { echo "No $prerequisites : run getSources.sh first" ; exit 1 ; }

distrobox enter "$GAFFERX_BOX" -- bash -c "
set -e
# MoonRay's build tools : GCC 14, CMake, Git LFS, X11/GL headers...
sudo bash '$prerequisites'
# Gaffer's build : Inkscape draws its icons. The MoonRay client kit : libcurl.
sudo dnf install -y inkscape libcurl-devel which
# System TBB and OpenVDB headers would be picked up in place of the bundle's ones.
sudo dnf remove -y tbb-devel openvdb-devel 2> /dev/null || true
if [ $gpu = 1 ] ; then
	# The toolkit only : the driver is the host's (distrobox create --nvidia). The CUDA runtime
	# packages would pull in driver packages.
	sudo dnf config-manager --add-repo https://developer.download.nvidia.com/compute/cuda/repos/rhel9/x86_64/cuda-rhel9.repo
	sudo dnf install -y cuda-toolkit-12-8
fi
"
echo "Box $GAFFERX_BOX is ready."
