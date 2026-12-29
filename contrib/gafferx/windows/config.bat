@echo off
rem Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
rem
rem Settings shared by the Windows build scripts, called by each of them. Every setting can be given in
rem the environment, or in %GAFFERX_ROOT%\config.local.bat (called first, if it exists).

rem The folder holding everything : the sources and the builds. By default the folder holding this
rem Gaffer checkout (<root>\gaffer\contrib\gafferx\windows).
if not defined GAFFERX_ROOT for %%I in ("%~dp0..\..\..\..") do set "GAFFERX_ROOT=%%~fI"
if exist "%GAFFERX_ROOT%\config.local.bat" call "%GAFFERX_ROOT%\config.local.bat"

rem Sources : ilasolomon/gaffer, branch materialx-main (this checkout), and ilasolomon/cortex, branch
rem mtlx-usd-10.8.
for %%I in ("%~dp0..\..\..") do set "GAFFERX_GAFFER_SOURCE=%%~fI"
if not defined GAFFERX_CORTEX_SOURCE set "GAFFERX_CORTEX_SOURCE=%GAFFERX_ROOT%\cortex"

rem Builds : Gaffer (the dependency bundle plus Gaffer), and a second copy of the bundle, for Cortex.
if not defined GAFFERX_BUILD set "GAFFERX_BUILD=%GAFFERX_ROOT%\build\gaffer"
if not defined GAFFERX_CORTEX_BUILD set "GAFFERX_CORTEX_BUILD=%GAFFERX_ROOT%\build\cortex"
if not defined GAFFERX_DOWNLOADS set "GAFFERX_DOWNLOADS=%GAFFERX_ROOT%\build\downloads"
if not defined GAFFERX_SCONS set "GAFFERX_SCONS=%GAFFERX_ROOT%\build\scons"
if not defined GAFFERX_SCONS_CACHE set "GAFFERX_SCONS_CACHE=%GAFFERX_ROOT%\build\sconsCache"
if not defined GAFFERX_PACKAGES set "GAFFERX_PACKAGES=%GAFFERX_ROOT%\build\package"

rem Optional renderers : leave undefined to build without them. RMANTREE, which RenderMan's own
rem installer sets, is used if RENDERMAN_ROOT isn't.
if not defined RENDERMAN_ROOT if defined RMANTREE set "RENDERMAN_ROOT=%RMANTREE%"

rem Compilers run at once.
if not defined GAFFERX_JOBS set "GAFFERX_JOBS=%NUMBER_OF_PROCESSORS%"

rem Inkscape draws the icons; without them the GUI doesn't open a window.
if not defined INKSCAPE set "INKSCAPE=%ProgramFiles%\Inkscape\bin\inkscape.exe"
