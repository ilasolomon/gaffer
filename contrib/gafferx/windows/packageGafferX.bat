@echo off
rem Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
rem
rem Makes a Gaffer[X] package that runs from wherever it is unzipped, like Gaffer's own downloads : the
rem Gaffer build (%GAFFERX_BUILD%), with its Visual C++ runtime, as <name>.zip. Run it with
rem bin\gaffer.cmd. RenderMan and Arnold are not in the package, only Gaffer's extensions for the
rem versions it was built with : set RMANTREE / ARNOLD_ROOT to use them.
rem
rem With MOONRAY_ROOT set, the package has MoonRay too, in its "moonray" folder, where Gaffer finds it.
rem GAFFERX_MOONRAY_LICENSES names a folder with the licences of MoonRay and its libraries.
rem
rem   packageGafferX.bat [output folder]     (default : %GAFFERX_PACKAGES%)
rem
rem GAFFERX_PACKAGE_NAME names the package (default gafferx-<Gaffer version>-windows, or
rem gafferx-<Gaffer version>-moonray-windows).
setlocal
call "%~dp0config.bat"
set "OUT=%~f1"
if "%~1"=="" set "OUT=%GAFFERX_PACKAGES%"
if not exist "%GAFFERX_BUILD%\python\Gaffer" echo No Gaffer in %GAFFERX_BUILD% : run buildGaffer.bat first>&2 & exit /b 1
set "SUFFIX=windows"
if defined MOONRAY_ROOT (
	set "SUFFIX=moonray-windows"
	if not exist "%MOONRAY_ROOT%\bin\moonray.exe" echo No MoonRay in %MOONRAY_ROOT%>&2 & exit /b 1
	if not exist "%GAFFERX_BUILD%\python\IECoreMoonRay" echo %GAFFERX_BUILD% was built without MoonRay>&2 & exit /b 1
	if not exist "%GAFFERX_MOONRAY_LICENSES%\" echo Set GAFFERX_MOONRAY_LICENSES to the folder with MoonRay's licences>&2 & exit /b 1
)

rem Keep this machine's Gaffer configs out of the version query.
set GAFFER_STARTUP_PATHS=
set GAFFER_EXTENSION_PATHS=
set PYTHONPATH=
set PYTHONHOME=
if not defined GAFFERX_PACKAGE_NAME (
	for /f "usebackq delims=" %%V in (`call "%GAFFERX_BUILD%\bin\gaffer.cmd" env python -c "import Gaffer; print( Gaffer.About.versionString() )" 2^>nul`) do set "VERSION=%%V"
)
if not defined GAFFERX_PACKAGE_NAME if not defined VERSION echo Gaffer doesn't start from %GAFFERX_BUILD%>&2 & exit /b 1
if not defined GAFFERX_PACKAGE_NAME set "GAFFERX_PACKAGE_NAME=gafferx-%VERSION%-%SUFFIX%"
set "STAGE=%OUT%\%GAFFERX_PACKAGE_NAME%"

echo Packaging %GAFFERX_PACKAGE_NAME% into %OUT%
if not exist "%OUT%" mkdir "%OUT%" || exit /b 1
rem Starts from an empty folder, as running an earlier package leaves Python's caches in it.
if exist "%STAGE%" rmdir /s /q "%STAGE%"
if exist "%STAGE%" echo Can't remove %STAGE%>&2 & exit /b 1
rem Copies the build, without Python's caches. robocopy returns 8 or more for errors.
robocopy "%GAFFERX_BUILD%" "%STAGE%" /E /XD __pycache__ /MT:8 /NFL /NDL /NJH /NJS /NP >nul
if %ERRORLEVEL% GEQ 8 echo Copying failed>&2 & exit /b 1

if not defined MOONRAY_ROOT goto packaged
rem MoonRay's programs, libraries and shaders, without its tests, scripts and development files.
robocopy "%MOONRAY_ROOT%\bin" "%STAGE%\moonray\bin" *.dll moonray.exe moonray_live.exe rdl2_convert.exe rdl2_print.exe /XF pdevunit.dll /MT:8 /NFL /NDL /NJH /NJS /NP >nul
if %ERRORLEVEL% GEQ 8 echo Copying MoonRay failed>&2 & exit /b 1
robocopy "%MOONRAY_ROOT%\rdl2dso" "%STAGE%\moonray\rdl2dso" *.so *.proxy /MT:8 /NFL /NDL /NJH /NJS /NP >nul
if %ERRORLEVEL% GEQ 8 echo Copying MoonRay's shaders failed>&2 & exit /b 1
rem The GPU's programs, if MoonRay was built with OptiX.
if exist "%MOONRAY_ROOT%\shaders" robocopy "%MOONRAY_ROOT%\shaders" "%STAGE%\moonray\shaders" *.ptx /NFL /NDL /NJH /NJS /NP >nul
if %ERRORLEVEL% GEQ 8 echo Copying MoonRay's GPU programs failed>&2 & exit /b 1
robocopy "%GAFFERX_MOONRAY_LICENSES%" "%STAGE%\doc\licenses\moonray" /E /NFL /NDL /NJH /NJS /NP >nul
if %ERRORLEVEL% GEQ 8 echo Copying MoonRay's licences failed>&2 & exit /b 1

:packaged
"%GAFFERX_BUILD%\bin\python.exe" "%~dp0checkLibraries.py" "%STAGE%" || exit /b 1

if exist "%STAGE%.zip" del "%STAGE%.zip"
"%SystemRoot%\System32\tar.exe" -a -cf "%STAGE%.zip" -C "%OUT%" "%GAFFERX_PACKAGE_NAME%" || exit /b 1
for %%Z in ("%STAGE%.zip") do echo %%~fZ : %%~zZ bytes
exit /b 0
