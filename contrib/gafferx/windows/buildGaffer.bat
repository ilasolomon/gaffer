@echo off
rem Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
rem
rem Builds Gaffer[X] (this checkout) into %GAFFERX_BUILD% (the unpacked dependency bundle), with
rem MaterialX and Cycles, and the Arnold, RenderMan and MoonRay extensions when ARNOLD_ROOT,
rem RENDERMAN_ROOT and MOONRAY_ROOT are set. Extra arguments go to SCons.
setlocal
call "%~dp0config.bat"
if not exist "%INKSCAPE%" echo No Inkscape at %INKSCAPE% : set INKSCAPE>&2 & exit /b 1
call "%~dp0sconsSetup.bat" "%GAFFERX_BUILD%" || exit /b 1

rem The build runs Gaffer once : keep other Gaffer configs on this machine out of it.
set GAFFER_STARTUP_PATHS=
set GAFFER_EXTENSION_PATHS=
set "PXR_MTLX_STDLIB_SEARCH_PATHS=%GAFFERX_BUILD%\materialX"

cd /d "%GAFFERX_GAFFER_SOURCE%" || exit /b 1
"%GAFFERX_BUILD%\bin\python.exe" -m SCons -j %GAFFERX_JOBS% build "OPTIONS=%~dp0gafferOptions.py" %*
exit /b %ERRORLEVEL%
