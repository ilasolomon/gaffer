#!/usr/bin/env bash
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Rebuilds the dependency bundle's jemalloc 3.6.0 with every thread-local variable in the initial-exec
# model, and puts it in the Gaffer build (the bundle's own is kept as lib/libjemalloc.so.1.bundle).
#
# Why : the bundle's jemalloc reaches its thread-local variables through __tls_get_addr. With glibc
# 2.39 (Ubuntu 24.04, Linux Mint 22...) that recurses (_dl_update_slotinfo -> realloc ->
# __tls_get_addr) when a running thread's TLS table has to grow, until the stack overflows : Gaffer
# crashes, eg when the Viewer compiles its first OpenGL shader, or once MoonRay's libraries are loaded.
#
# Runs on the HOST, not in the box : it must link against the glibc Gaffer runs with. (So it doesn't
# load inside the box, where glibc is older : buildGaffer.sh turns jemalloc off there.)
# Needs a C compiler and make on the host (eg Debian/Ubuntu : build-essential).
set -euo pipefail
source "$( dirname "$( readlink -f "$0" )" )/config.sh"
[ -z "${GAFFERX_IN_BOX:-}" ] || { echo "Run buildJemalloc.sh on the host, not in the box" ; exit 1 ; }
[ -d "$GAFFERX_BUILD/lib" ] || { echo "No dependency bundle in $GAFFERX_BUILD : run installDependencies.sh first" ; exit 1 ; }

version=3.6.0
archive=$GAFFERX_DOWNLOADS/jemalloc-$version.tar.bz2
work=$GAFFERX_ROOT/build/jemalloc
mkdir -p "$GAFFERX_DOWNLOADS" "$work"
if [ ! -f "$archive" ] ; then
	curl -fL --retry 3 -o "$archive.part" https://github.com/jemalloc/jemalloc/releases/download/$version/jemalloc-$version.tar.bz2
	mv "$archive.part" "$archive"
fi

cd "$work"
rm -rf "jemalloc-$version" install
tar xjf "$archive"
cd "jemalloc-$version"
CFLAGS="-O2 -g -ftls-model=initial-exec" ./configure --prefix="$work/install" > ../configure.log
make -j"$GAFFERX_JOBS" > ../make.log 2>&1
make install_lib_shared install_include > ../install.log 2>&1

lib=$work/install/lib/libjemalloc.so.1
calls=$( objdump -d "$lib" | grep -c '__tls_get_addr' || true )
[ "$calls" = 0 ] || { echo "$lib still calls __tls_get_addr ($calls)" ; exit 1 ; }

target=$GAFFERX_BUILD/lib/libjemalloc.so.1
if [ ! -e "$target.bundle" ] ; then
	cp -p "$target" "$target.bundle"
fi
cp "$lib" "$target"
echo "Installed $target (initial-exec TLS, no __tls_get_addr calls)"
