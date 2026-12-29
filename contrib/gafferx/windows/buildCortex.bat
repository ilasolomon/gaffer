@echo off
rem Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
rem
rem Builds the patched Cortex (branch mtlx-usd-10.8 : MaterialX shader ids, USD materials, texture colour
rem spaces, GeomSubsets...) into the second copy of the dependency bundle (%GAFFERX_CORTEX_BUILD%), with
rem the options of Cortex's own CI, then copies its USD module into the Gaffer build. Only IECoreUSD
rem differs from the bundle's own Cortex. Extra arguments go to SCons.
setlocal
call "%~dp0config.bat"
call "%~dp0sconsSetup.bat" "%GAFFERX_CORTEX_BUILD%" || exit /b 1

set "CORTEX_BUILD_NAME=%GAFFERX_CORTEX_BUILD%"
cd /d "%GAFFERX_CORTEX_SOURCE%" || exit /b 1
"%GAFFERX_CORTEX_BUILD%\bin\python.exe" -m SCons -j %GAFFERX_JOBS% installCore installScene installUSD BUILD_TYPE=RELEASE OPTIONS=.github/workflows/main/options.windows "BUILD_CACHEDIR=%GAFFERX_SCONS_CACHE%\cortex" %* || exit /b 1

if not exist "%GAFFERX_BUILD%\lib" exit /b 0
for %%F in (lib\IECoreUSD.dll lib\IECoreUSD.lib python\IECoreUSD\_IECoreUSD.pyd python\IECoreUSD\__init__.py) do (
	copy /y "%GAFFERX_CORTEX_BUILD%\%%F" "%GAFFERX_BUILD%\%%F" >nul || exit /b 1
)
echo Copied IECoreUSD into %GAFFERX_BUILD%
