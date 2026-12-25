#!/usr/bin/env bash
# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Runs MoonRay's interactive viewer `moonray_gui`, for Gaffer's interactive MoonRay renders
# (GAFFERMOONRAY_MOONRAY_GUI, set by gafferx). Killing this script closes the viewer.
MOONRAY_PROGRAM=moonray_gui exec "$( dirname "$( readlink -f "$0" )" )/moonray.sh" "$@"
