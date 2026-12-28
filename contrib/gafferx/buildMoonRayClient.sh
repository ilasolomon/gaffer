#!/usr/bin/env bash
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Builds the MoonRay *client kit* in the box, against Gaffer's dependency bundle (its Boost, oneTBB and
# Python), into $GAFFERX_MOONRAY_CLIENT, which Gaffer's MoonRay modules are built with (MOONRAY_ROOT).
# The kit is the part of MoonRay that runs in Gaffer's process : scene_rdl2 (MoonRay's scene library),
# the proxy DSOs (shader and object declarations without rendering code), the Arras client libraries,
# mcrt_messages, mcrt_denoise and mcrt_dataio's client receiver. The renderer itself runs as its own
# process, from the MoonRay install (buildMoonRay.sh).
#
#   buildMoonRayClient.sh [component...]
#     components : deps scene_rdl2 proxies arras4_core mcrt_messages mcrt_denoise mcrt_dataio
#     (default : all, in this order)
#
# Needs the dependency bundle (installDependencies.sh) and the MoonRay build (buildMoonRay.sh) : its
# ISPC compilers, and its install's list of proxy DSOs.
# With OPTIX_ROOT set (config.sh), mcrt_denoise and mcrt_dataio are built with OptiX, for the Viewer's
# Denoise > OptiX; the denoiser then links CUDA's libcudart.so.12, which Gaffer finds through the host's
# CUDA 12 install (ldconfig). Without it the Viewer denoises with OIDN only.
# deps : small libraries neither the bundle nor Rocky provide in a usable form, from their own sites :
#   Lua 5.4.6, log4cplus 2.0.8, JsonCpp 1.9.5, libmicrohttpd 0.9.77, CppUnit 1.15.1, OpenImageDenoise 2.3.3 (CPU).
set -euo pipefail
here=$( dirname "$( readlink -f "$0" )" )
source "$here/config.sh"
gafferxEnterBox "$@"

OMR=$GAFFERX_MOONRAY_SOURCE
GB=$GAFFERX_BUILD                          # the dependency bundle (headers and libraries)
P=$GAFFERX_MOONRAY_CLIENT                  # install prefix (deps and kit)
S=$GAFFERX_MOONRAY_CLIENT_SRC            # downloads and dependency build trees
B=$GAFFERX_MOONRAY_CLIENT_BUILD          # kit build trees
J=$GAFFERX_JOBS
ISPC=$GAFFERX_MOONRAY_DEPS/bin/ispc                 # the version MoonRay pins (1.20)
ISPC_OIDN=$GAFFERX_MOONRAY_DEPS/tools/ispc-oidn/ispc  # OIDN needs >= 1.21
python=$( gafferxPython "$GB" )

[ -d "$GB/lib" ] || { echo "No dependency bundle in $GB : run installDependencies.sh first" ; exit 1 ; }
[ -x "$ISPC" ] && [ -x "$ISPC_OIDN" ] || { echo "No ISPC in $GAFFERX_MOONRAY_DEPS : run buildMoonRay.sh deps first" ; exit 1 ; }

mkdir -p "$P" "$S" "$B"
export LD_LIBRARY_PATH=$P/lib:$GB/lib

fetch() { # url file
	[ -f "$S/$2" ] && return
	curl -fL --retry 3 -o "$S/$2.part" "$1"
	mv "$S/$2.part" "$S/$2"
}

buildDeps() {
	cd "$S"
	# Lua 5.4.6 : its makefile only builds a static library, so a shared one is linked from PIC objects.
	if [ ! -f "$P/lib/liblua.so" ] ; then
		fetch https://www.lua.org/ftp/lua-5.4.6.tar.gz lua-5.4.6.tar.gz
		rm -rf lua-5.4.6 && tar xzf lua-5.4.6.tar.gz
		make -C lua-5.4.6/src -j"$J" MYCFLAGS=-fPIC linux-noreadline
		gcc -shared -o lua-5.4.6/src/liblua.so.5.4 -Wl,-soname,liblua.so.5.4 \
			$( ls lua-5.4.6/src/*.o | grep -vE '/(lua|luac)\.o$' ) -lm -ldl
		mkdir -p "$P/lib" "$P/include" "$P/bin"
		cp lua-5.4.6/src/liblua.so.5.4 "$P/lib/" && ln -sf liblua.so.5.4 "$P/lib/liblua.so"
		cp lua-5.4.6/src/{lua.h,luaconf.h,lualib.h,lauxlib.h,lua.hpp} "$P/include/"
		cp lua-5.4.6/src/lua "$P/bin/"
	fi
	if [ ! -f "$P/lib/liblog4cplus.so" ] ; then
		fetch https://github.com/log4cplus/log4cplus/releases/download/REL_2_0_8/log4cplus-2.0.8.tar.xz log4cplus-2.0.8.tar.xz
		rm -rf log4cplus-2.0.8 && tar xJf log4cplus-2.0.8.tar.xz
		cmake -S log4cplus-2.0.8 -B log4cplus-build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$P" -DCMAKE_INSTALL_LIBDIR=lib \
			-DLOG4CPLUS_BUILD_TESTING=OFF -DLOG4CPLUS_BUILD_LOGGINGSERVER=OFF -DLOG4CPLUS_ENABLE_DECORATED_LIBRARY_NAME=OFF \
			-DUNICODE=OFF -DBUILD_SHARED_LIBS=ON
		cmake --build log4cplus-build -j"$J" --target install
	fi
	if [ ! -f "$P/lib/libjsoncpp.so" ] ; then
		fetch https://github.com/open-source-parsers/jsoncpp/archive/refs/tags/1.9.5.tar.gz jsoncpp-1.9.5.tar.gz
		rm -rf jsoncpp-1.9.5 && tar xzf jsoncpp-1.9.5.tar.gz
		cmake -S jsoncpp-1.9.5 -B jsoncpp-build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$P" \
			-DCMAKE_INSTALL_LIBDIR=lib -DJSONCPP_WITH_TESTS=OFF -DJSONCPP_WITH_POST_BUILD_UNITTEST=OFF \
			-DBUILD_SHARED_LIBS=ON -DBUILD_STATIC_LIBS=OFF -DBUILD_OBJECT_LIBS=OFF
		cmake --build jsoncpp-build -j"$J" --target install
	fi
	if [ ! -f "$P/lib/libmicrohttpd.so" ] ; then
		fetch https://ftp.gnu.org/gnu/libmicrohttpd/libmicrohttpd-0.9.77.tar.gz libmicrohttpd-0.9.77.tar.gz
		rm -rf libmicrohttpd-0.9.77 && tar xzf libmicrohttpd-0.9.77.tar.gz
		( cd libmicrohttpd-0.9.77 && ./configure --prefix="$P" --libdir="$P/lib" --disable-doc --disable-examples \
			--disable-curl --without-gnutls --disable-https && make -j"$J" && make install )
	fi
	# CppUnit : only for the kit's own tests, but its CMake projects require it.
	if [ ! -f "$P/lib/libcppunit.so" ] ; then
		fetch https://dev-www.libreoffice.org/src/cppunit-1.15.1.tar.gz cppunit-1.15.1.tar.gz
		rm -rf cppunit-1.15.1 && tar xzf cppunit-1.15.1.tar.gz
		( cd cppunit-1.15.1 && ./configure --prefix="$P" --libdir="$P/lib" --disable-doxygen --disable-html-docs \
			&& make -j"$J" && make install )
	fi
	# OpenImageDenoise : CPU device only, against the bundle's oneTBB (mcrt_dataio's receiver links mcrt_denoise).
	if [ ! -f "$P/lib/libOpenImageDenoise.so" ] ; then
		fetch https://github.com/OpenImageDenoise/oidn/releases/download/v2.3.3/oidn-2.3.3.src.tar.gz oidn-2.3.3.src.tar.gz
		rm -rf oidn-2.3.3 && tar xzf oidn-2.3.3.src.tar.gz
		cmake -S oidn-2.3.3 -B oidn-build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$P" -DCMAKE_INSTALL_LIBDIR=lib \
			-DTBB_ROOT="$GB" -DISPC_EXECUTABLE="$ISPC_OIDN" \
			-DOIDN_DEVICE_CPU=ON -DOIDN_DEVICE_CUDA=OFF -DOIDN_DEVICE_HIP=OFF -DOIDN_DEVICE_SYCL=OFF -DOIDN_DEVICE_METAL=OFF \
			-DOIDN_APPS=OFF
		cmake --build oidn-build -j"$J" --target install
	fi
}

optix=( -DMOONRAY_USE_OPTIX=NO )
if [ -n "$OPTIX_ROOT" ] ; then
	optix=( -DMOONRAY_USE_OPTIX=YES -DCUDAToolkit_ROOT="$CUDA_ROOT" -DOptiX_INCLUDE_DIRS="$OPTIX_ROOT/include" )
fi

export Boost_ROOT=$GB TBB_ROOT=$GB JsonCpp_ROOT=$P Log4cplus_ROOT=$P CppUnit_ROOT=$P \
	LIBMICROHTTPD_ROOT=$P LUA_DIR=$P

common=(
	-DCMAKE_BUILD_TYPE=Release
	-DCMAKE_INSTALL_PREFIX="$P"
	-DCMAKE_INSTALL_LIBDIR=lib  # Rocky's default is lib64; Gaffer links $P/lib
	-DCMAKE_PREFIX_PATH="$P;$GB"
	-DCMAKE_MODULE_PATH="$OMR/cmake_modules/cmake"
	-DCMAKE_ISPC_COMPILER="$ISPC"
	-DPython_ROOT_DIR="$GB"
	-DPython_EXECUTABLE="$GB/bin/$python"
	-DBoost_NO_SYSTEM_PATHS=ON
	-DBUILD_TESTING=OFF
)

build() { # name srcdir [extra cmake args...]
	local name=$1 src=$2
	shift 2
	echo "=== $name"
	cmake -S "$src" -B "$B/$name" "${common[@]}" "$@"
	cmake --build "$B/$name" -j"$J" --target install
}

comps=( "$@" )
[ $# -eq 0 ] && comps=( deps scene_rdl2 proxies arras4_core mcrt_messages mcrt_denoise mcrt_dataio )
for c in "${comps[@]}" ; do
	case $c in
	deps) buildDeps ;;
	scene_rdl2) build scene_rdl2 "$OMR/moonray/scene_rdl2" -DSCENE_RDL2_BUILD_TESTING=NO ;;
	proxies)
		# The proxies the full MoonRay build installs.
		names=$B/proxy_names.txt
		ls "$GAFFERX_MOONRAY_INSTALL/rdl2dso" | sed -n 's/\.so\.proxy$//p' > "$names"
		[ -s "$names" ] || { echo "No proxy DSOs in $GAFFERX_MOONRAY_INSTALL/rdl2dso : run buildMoonRay.sh moonray first" ; exit 1 ; }
		python3 "$here/moonrayProxies.py" "$OMR" "$names" "$B/proxies-src"
		build proxies "$B/proxies-src" ;;
	arras4_core)   build arras4_core   "$OMR/arras/arras4_core" -DARRAS4_CORE_BUILD_TESTING=NO ;;
	mcrt_messages) build mcrt_messages "$OMR/moonray/moonray_arras/mcrt_messages" -DMCRT_MESSAGES_BUILD_TESTING=NO ;;
	mcrt_denoise)  build mcrt_denoise  "$OMR/moonray/mcrt_denoise" -DMCRT_DENOISE_BUILD_TESTING=NO "${optix[@]}" ;;
	mcrt_dataio)   build mcrt_dataio   "$OMR/moonray/moonray_arras/mcrt_dataio" -DMCRT_DATAIO_BUILD_TESTING=NO "${optix[@]}" ;;
	*) echo "Unknown component $c" ; exit 1 ;;
	esac
done
