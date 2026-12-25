#!/usr/bin/env bash
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Runs one of MoonRay's programs (`moonray`, or MOONRAY_PROGRAM : moonray_gui, execComp) in MoonRay's
# own environment, with any arguments. Gaffer's MoonRay backend calls it (GAFFERMOONRAY_MOONRAY, set by
# gafferx). MOONRAY_SETUP names the install's scripts/setup.sh.
#
# MoonRay is built in the box but runs on the host as it is : its libraries resolve through their run
# paths and the host's system libraries. Gaffer's library and Python paths and its OCIO config break
# it, so they are cleared first. `exec` keeps the process id, so a cancelled render's SIGTERM reaches
# MoonRay.
#
# moonray_gui's window is kept above Gaffer's windows if wmctrl is installed (MOONRAY_GUI_ON_TOP=0 : not).

[ -r "${MOONRAY_SETUP:-}" ] || { echo "moonray.sh : MOONRAY_SETUP (MoonRay's setup.sh) isn't set or readable" >&2 ; exit 1 ; }

if [ "${MOONRAY_PROGRAM:-}" = moonray_gui ] && [ "${MOONRAY_GUI_ON_TOP:-1}" != 0 ] && command -v wmctrl > /dev/null ; then
	(
		pid=$$
		for i in $( seq 1 600 ) ; do
			sleep 0.2
			kill -0 "$pid" 2> /dev/null || exit 0
			window=$( wmctrl -lp | awk -v pid="$pid" '$3 == pid { print $1; exit }' )
			if [ -n "$window" ] ; then
				wmctrl -i -r "$window" -b add,above
				exit 0
			fi
		done
	) &
fi

unset LD_LIBRARY_PATH PYTHONPATH PYTHONHOME OCIO
source "$MOONRAY_SETUP" > /dev/null || exit 1
exec "${MOONRAY_PROGRAM:-moonray}" "$@"
