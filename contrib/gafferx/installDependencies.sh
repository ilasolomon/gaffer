#!/usr/bin/env bash
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Downloads Gaffer's prebuilt dependency bundle (the version this Gaffer source names, from
# github.com/GafferHQ/dependencies) and unpacks it twice : into $GAFFERX_BUILD, which Gaffer is then
# built into, and into $GAFFERX_CORTEX_BUILD, which the patched Cortex is built into (so the Cortex
# build can't break the Gaffer one). Folders that already exist are left as they are : remove one
# to unpack it again (and redo buildCortex.sh, buildJemalloc.sh and buildGaffer.sh after that).
set -euo pipefail
source "$( dirname "$( readlink -f "$0" )" )/config.sh"

url=$( gafferxDependenciesURL )
archive=$GAFFERX_DOWNLOADS/$( basename "$url" )
mkdir -p "$GAFFERX_DOWNLOADS"
if [ ! -f "$archive" ] ; then
	echo "Downloading $url"
	curl -fL --retry 3 -o "$archive.part" "$url"
	mv "$archive.part" "$archive"
fi

for dir in "$GAFFERX_BUILD" "$GAFFERX_CORTEX_BUILD" ; do
	if [ -d "$dir/lib" ] ; then
		echo "$dir exists, left as it is"
		continue
	fi
	echo "Unpacking into $dir"
	mkdir -p "$dir"
	tar xf "$archive" -C "$dir" --strip-components=1
done
