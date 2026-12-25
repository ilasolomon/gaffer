#!/usr/bin/env bash
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Runs every build step in order (README.md says what each one does). Each step can also be run on its
# own, and steps already done are mostly quick to repeat.
#
#   buildAll.sh            with MoonRay
#   buildAll.sh --no-moonray
set -euo pipefail
here=$( dirname "$( readlink -f "$0" )" )

moonray=1
[ "${1:-}" = --no-moonray ] && moonray=0

step() {
	echo
	echo "=== $*"
	"$@"
}

step "$here/getSources.sh"
step "$here/installDependencies.sh"
if [ $moonray = 1 ] ; then
	step "$here/buildMoonRay.sh" deps
	step "$here/buildMoonRay.sh" moonray
	step "$here/buildMoonRay.sh" test
fi
step "$here/buildCortex.sh"
step "$here/buildJemalloc.sh"
if [ $moonray = 1 ] ; then
	step "$here/buildMoonRayClient.sh"
	step "$here/buildGaffer.sh"
else
	step "$here/buildGaffer.sh" MOONRAY_ROOT=
fi
echo
echo "Done. Run Gaffer[X] with $here/bin/gafferx"
