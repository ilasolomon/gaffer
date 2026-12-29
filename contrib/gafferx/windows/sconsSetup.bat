@echo off
rem Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
rem
rem Called by buildCortex.bat and buildGaffer.bat, with a dependency bundle as argument : sets up Visual
rem Studio 2022's compiler, and installs SCons into %GAFFERX_SCONS% (once). SCons runs under the bundle's
rem Python because Gaffer's SConstruct imports MaterialX's Python bindings (the bundle's) to generate OSL
rem shaders.
if not exist "%~1\lib" echo No dependency bundle in %~1 : run installDependencies.bat first>&2 & exit /b 1

rem PYTHONPATH and PYTHONHOME from other software would mix its modules into the build.
set PYTHONPATH=
set PYTHONHOME=

if not exist "%GAFFERX_SCONS%\SCons" "%~1\bin\python.exe" -m pip install --quiet --disable-pip-version-check --target "%GAFFERX_SCONS%" scons==4.11.1 || exit /b 1

rem Run from its own folder : `for` can't take a quoted program with quoted arguments.
if not defined VSCMD_VER (
	set VS=
	pushd "%ProgramFiles(x86)%\Microsoft Visual Studio\Installer" || exit /b 1
	for /f "usebackq delims=" %%V in (`.\vswhere.exe -products * -version "[17.0,18.0)" -latest -property installationPath`) do set "VS=%%V"
	popd
)
if not defined VSCMD_VER if not defined VS echo Visual Studio 2022 or its Build Tools were not found>&2 & exit /b 1
if not defined VSCMD_VER call "%VS%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1

if not exist "%GAFFERX_SCONS_CACHE%" mkdir "%GAFFERX_SCONS_CACHE%"
rem Gaffer's build files hold characters outside the Windows code pages.
set PYTHONUTF8=1
set "PATH=%~1\bin;%~1\lib;%PATH%"
set "PYTHONPATH=%~1\python;%GAFFERX_SCONS%"
exit /b 0
