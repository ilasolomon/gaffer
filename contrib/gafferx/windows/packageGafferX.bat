@echo off
rem Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
rem
rem Makes a Gaffer[X] package that runs from wherever it is unzipped, like Gaffer's own downloads : the
rem Gaffer build (%GAFFERX_BUILD%), with its Visual C++ runtime, as <name>.zip. Run it with
rem bin\gaffer.cmd. RenderMan and Arnold are not in the package, only Gaffer's extensions for the
rem versions it was built with : set RMANTREE / ARNOLD_ROOT to use them.
rem
rem   packageGafferX.bat [output folder]     (default : %GAFFERX_PACKAGES%)
rem
rem GAFFERX_PACKAGE_NAME names the package (default gafferx-<Gaffer version>-windows).
setlocal
call "%~dp0config.bat"
set "OUT=%~f1"
if "%~1"=="" set "OUT=%GAFFERX_PACKAGES%"
if not exist "%GAFFERX_BUILD%\python\Gaffer" echo No Gaffer in %GAFFERX_BUILD% : run buildGaffer.bat first>&2 & exit /b 1

rem Keep this machine's Gaffer configs out of the version query.
set GAFFER_STARTUP_PATHS=
set GAFFER_EXTENSION_PATHS=
set PYTHONPATH=
set PYTHONHOME=
if not defined GAFFERX_PACKAGE_NAME (
	for /f "usebackq delims=" %%V in (`call "%GAFFERX_BUILD%\bin\gaffer.cmd" env python -c "import Gaffer; print( Gaffer.About.versionString() )" 2^>nul`) do set "VERSION=%%V"
)
if not defined GAFFERX_PACKAGE_NAME if not defined VERSION echo Gaffer doesn't start from %GAFFERX_BUILD%>&2 & exit /b 1
if not defined GAFFERX_PACKAGE_NAME set "GAFFERX_PACKAGE_NAME=gafferx-%VERSION%-windows"
set "STAGE=%OUT%\%GAFFERX_PACKAGE_NAME%"

echo Packaging %GAFFERX_PACKAGE_NAME% into %OUT%
if not exist "%OUT%" mkdir "%OUT%" || exit /b 1
rem Mirrors the build, without Python's caches. robocopy returns 8 or more for errors.
robocopy "%GAFFERX_BUILD%" "%STAGE%" /MIR /XD __pycache__ /MT:8 /NFL /NDL /NJH /NJS /NP >nul
if %ERRORLEVEL% GEQ 8 echo Copying failed>&2 & exit /b 1

"%GAFFERX_BUILD%\bin\python.exe" "%~dp0checkLibraries.py" "%STAGE%" || exit /b 1

if exist "%STAGE%.zip" del "%STAGE%.zip"
"%SystemRoot%\System32\tar.exe" -a -cf "%STAGE%.zip" -C "%OUT%" "%GAFFERX_PACKAGE_NAME%" || exit /b 1
for %%Z in ("%STAGE%.zip") do echo %%~fZ : %%~zZ bytes
exit /b 0
