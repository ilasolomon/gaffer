#!/usr/bin/env bash
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Makes a Gaffer[X] package that runs from wherever it is unpacked, like Gaffer's own downloads :
#
#   <name>/            the Gaffer build ($GAFFERX_BUILD), plus the MoonRay client kit's libraries in lib/
#   <name>/moonray/    MoonRay : install/ (the renderer), deps/ (its run-time libraries), client/rdl2dso
#                      (the kit's shader declarations), bin/ (moonray.sh, moonray_gui.sh, arras/execComp)
#                      and setup.sh, which sets MoonRay up from its own location
#   <name>/startup/Gaffer/gafferxMoonRay.py
#                      points Gaffer's MoonRay backend at moonray/ (any setting already in the
#                      environment wins)
#
# and archives it as <name>.tar.gz. Run with `bin/gaffer`, as Gaffer : RenderMan and Arnold are not in
# the package; set RMANTREE / ARNOLD_ROOT to use them.
#
#   packageGafferX.sh [output folder]     (default : $GAFFERX_ROOT/build/package)
#
# Settings (config.sh) : GAFFERX_BUILD, GAFFERX_MOONRAY_CLIENT, GAFFERX_MOONRAY_INSTALL,
# GAFFERX_MOONRAY_DEPS, GAFFERX_MOONRAY_SOURCE (for MoonRay's licence). GAFFERX_PACKAGE_NAME names the
# package (default gafferx-<Gaffer version>-moonray-linux). GAFFERX_CUDART names CUDA's libcudart.so.12
# (default : the host's, from ldconfig or /usr/local/cuda), which MoonRay's XPU mode and the OptiX
# denoiser link; NVIDIA lets it be redistributed. GAFFERX_JEMALLOC names a libjemalloc.so.1 to put in
# the package's lib/ instead of the build's : buildJemalloc.sh builds the build's on the host, against
# the host's glibc, so it only loads where glibc is as new; one built the same way in the box (glibc 2.34)
# loads everywhere the package does. GAFFERX_PACKAGE_ARCHIVE=0 skips the archive.
#
# Needs glibc 2.34 or later where it runs (Rocky / RHEL 9, Ubuntu 22.04, Debian 12 and later).
set -euo pipefail
here=$( dirname "$( readlink -f "$0" )" )
source "$here/config.sh"

out=${1:-$GAFFERX_ROOT/build/package}
G=$GAFFERX_BUILD
K=$GAFFERX_MOONRAY_CLIENT
M=$GAFFERX_MOONRAY_INSTALL
D=$GAFFERX_MOONRAY_DEPS

for d in "$G/bin" "$K/lib" "$K/rdl2dso" "$M/bin" "$D/lib" ; do
	[ -d "$d" ] || { echo "packageGafferX.sh : no $d" >&2 ; exit 1 ; }
done

version=$( "$G/bin/gaffer" env python -c "import Gaffer; print( Gaffer.About.versionString() )" 2> /dev/null | tail -n 1 )
name=${GAFFERX_PACKAGE_NAME:-gafferx-$version-moonray-linux}
stage=$out/$name

cudart=${GAFFERX_CUDART:-}
if [ -z "$cudart" ] ; then
	cudart=$( ldconfig -p | awk '/libcudart\.so\.12 / { print $NF ; exit }' )
	[ -n "$cudart" ] || cudart=/usr/local/cuda/lib64/libcudart.so.12
fi

echo "Packaging $name into $out"
rm -rf "$stage"
mkdir -p "$stage"

# Gaffer.
rsync -a --exclude __pycache__ "$G/" "$stage/"

rm -f "$stage/lib/libjemalloc.so.1.bundle"
if [ -n "${GAFFERX_JEMALLOC:-}" ] ; then
	cp -L "$GAFFERX_JEMALLOC" "$stage/lib/libjemalloc.so.1"
fi

# The client kit's libraries go beside Gaffer's, where Gaffer's library path finds them (none of
# them has a Gaffer library's name). Its run paths name the kit's folder, which the package doesn't need.
find "$K/lib" -maxdepth 1 \( -name "*.so" -o -name "*.so.*" \) ! -name "*.oidn-only*" -exec cp -a {} "$stage/lib/" \;

# MoonRay.
mkdir -p "$stage/moonray/deps/lib" "$stage/moonray/client" "$stage/moonray/bin"
rsync -a --exclude include --exclude __pycache__ "$M/" "$stage/moonray/install/"
rm -f "$stage/moonray/install/scripts/setup.sh"  # names the build machine's folders : setup.sh below replaces it
# Only the dependencies' shared libraries (no static libraries, headers, tools or Python), plus USD's
# plugins and their data.
find "$D/lib" -maxdepth 1 \( -name "*.so" -o -name "*.so.*" \) -exec cp -a {} "$stage/moonray/deps/lib/" \;
for d in lib/usd plugin share ; do
	[ -d "$D/$d" ] && rsync -a "$D/$d/" "$stage/moonray/deps/$d/"
done
rsync -a "$K/rdl2dso/" "$stage/moonray/client/rdl2dso/"

# CUDA's run-time library, for MoonRay (deps) and the Viewer's OptiX denoiser (Gaffer's lib).
if [ -e "$cudart" ] ; then
	for d in "$stage/moonray/deps/lib" "$stage/lib" ; do
		cp -L "$cudart" "$d/libcudart.so.12"
	done
else
	echo "packageGafferX.sh : no libcudart.so.12 ($cudart) : MoonRay's XPU mode and OptiX won't load" >&2
fi

# GCC's libatomic, which MoonRay links and minimal systems (Rocky 9's container image) lack. GCC's
# run-time library exception lets it be redistributed; it only needs glibc 2.14.
atomic=$( ldconfig -p | awk '/libatomic\.so\.1 / && /x86-64/ { print $NF ; exit }' )
if [ -n "$atomic" ] ; then
	cp -L "$atomic" "$stage/moonray/deps/lib/libatomic.so.1"
else
	echo "packageGafferX.sh : no libatomic.so.1 on this system : MoonRay will need the one where it runs" >&2
fi

# Scripts.
cp -a "$here/bin/moonray.sh" "$here/bin/moonray_gui.sh" "$stage/moonray/bin/"
mkdir -p "$stage/moonray/bin/arras"
cp -a "$here/bin/arras/execComp" "$stage/moonray/bin/arras/"

cat > "$stage/moonray/setup.sh" << 'EOF'
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Sets up the environment for this package's MoonRay, from this file's location (MoonRay's own
# scripts/setup.sh names the folders it was built in). Sourced by bin/moonray.sh (MOONRAY_SETUP).
omr_package=$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )
omr_root=$omr_package/install
export PATH="$omr_root/bin${PATH:+:$PATH}"
export LD_LIBRARY_PATH="$omr_root/lib64:$omr_package/deps/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export RDL2_DSO_PATH="$omr_root/rdl2dso"
export REZ_MOONRAY_ROOT="$omr_root"
export ARRAS_SESSION_PATH="$omr_root/sessions"
export MOONRAY_CLASS_PATH="$omr_root/shader_json"
export PXR_PLUGINPATH_NAME="$omr_root/plugin/pxr${PXR_PLUGINPATH_NAME:+:$PXR_PLUGINPATH_NAME}"
unset omr_package omr_root
EOF

mkdir -p "$stage/startup/Gaffer"
cat > "$stage/startup/Gaffer/gafferxMoonRay.py" << 'EOF'
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Points Gaffer's MoonRay backend at this package's MoonRay (made by contrib/gafferx/packageGafferX.sh).
# Settings already in the environment win.

import os

root = os.path.join( os.environ["GAFFER_ROOT"], "moonray" )
if os.path.isfile( os.path.join( root, "setup.sh" ) ) :
	for name, value in (
		( "MOONRAY_SETUP", "setup.sh" ),
		( "GAFFERMOONRAY_MOONRAY", "bin/moonray.sh" ),
		( "GAFFERMOONRAY_MOONRAY_GUI", "bin/moonray_gui.sh" ),
		( "GAFFERMOONRAY_ARRAS_PATH", "bin/arras" ),
		( "GAFFERMOONRAY_DSO_PATH", "client/rdl2dso" ),
	) :
		os.environ.setdefault( name, os.path.join( root, value ) )

del root
EOF

# Licences : Gaffer's (and its dependencies') are in doc/licenses already.
mkdir -p "$stage/doc/licenses/moonray"
for f in LICENSE NOTICE README.md ; do
	[ -f "$GAFFERX_MOONRAY_SOURCE/$f" ] && cp "$GAFFERX_MOONRAY_SOURCE/$f" "$stage/doc/licenses/moonray/"
done
cat > "$stage/doc/licenses/moonray/PACKAGE.txt" << EOF
moonray/install : OpenMoonRay (Apache 2.0, LICENSE here), the Gaffer[X] fork
  (github.com/ilasolomon/openmoonray, branch gaffer_moonray-2026.51).
moonray/deps : the libraries OpenMoonRay's superbuild builds, each under its own licence
  (OpenImageIO, OpenEXR, OpenVDB, OpenUSD, Embree, OpenImageDenoise, oneTBB, Boost, ...).
libcudart.so.12 (lib/ and moonray/deps/lib) : NVIDIA CUDA run-time, redistributed under the
  CUDA Toolkit EULA (Attachment A lists it as redistributable).
EOF

# Every library must load with glibc 2.34 (Rocky 9).
newest=$( find "$stage" -type f \( -name "*.so" -o -name "*.so.*" \) -exec objdump -T {} + 2> /dev/null |
	grep -o "GLIBC_2\.[0-9]*" | sort -uV | tail -n 1 )
echo "Newest glibc version needed : $newest"
case "$newest" in
	GLIBC_2.3[5-9]|GLIBC_2.[4-9]*) echo "packageGafferX.sh : $newest is newer than Rocky 9's 2.34 (see GAFFERX_JEMALLOC)" >&2 ;;
esac

du -sh "$stage"
if [ "${GAFFERX_PACKAGE_ARCHIVE:-1}" != 0 ] ; then
	tar -C "$out" -czf "$out/$name.tar.gz" "$name"
	ls -la "$out/$name.tar.gz"
fi
