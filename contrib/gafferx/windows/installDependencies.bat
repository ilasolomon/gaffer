@echo off
rem Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
rem
rem Downloads Gaffer's prebuilt dependency bundle (the version this Gaffer source names, from
rem github.com/GafferHQ/dependencies) and unpacks it twice : into %GAFFERX_BUILD%, which Gaffer is then
rem built into, and into %GAFFERX_CORTEX_BUILD%, which the patched Cortex is built into. Folders that
rem already exist are left as they are : remove one to unpack it again.
setlocal
call "%~dp0config.bat"

set URL=
for /f "tokens=2 delims== " %%U in ('findstr /b /c:"defaultURL = " "%GAFFERX_GAFFER_SOURCE%\.github\workflows\main\installDependencies.py"') do set "URL=%%~U"
if not defined URL echo No defaultURL in installDependencies.py>&2 & exit /b 1
set "URL=%URL:{platform}=windows%"
set "URL=%URL:{vfxPlatform}=platform26%"
set "URL=%URL:{extension}=zip%"
for %%F in ("%URL%") do set "ARCHIVE=%GAFFERX_DOWNLOADS%\%%~nxF"

if not exist "%GAFFERX_DOWNLOADS%" mkdir "%GAFFERX_DOWNLOADS%"
if not exist "%ARCHIVE%" (
	echo Downloading %URL%
	"%SystemRoot%\System32\curl.exe" -fL --retry 3 -o "%ARCHIVE%.part" "%URL%" || exit /b 1
	move /y "%ARCHIVE%.part" "%ARCHIVE%" >nul || exit /b 1
)
call :unpack "%GAFFERX_BUILD%" || exit /b 1
call :unpack "%GAFFERX_CORTEX_BUILD%" || exit /b 1
exit /b 0

:unpack
if exist "%~1\lib" echo %~1 exists, left as it is& exit /b 0
echo Unpacking into %~1
mkdir "%~1" || exit /b 1
rem Windows' own tar, which reads zips : another one first on the PATH (Git's) doesn't.
"%SystemRoot%\System32\tar.exe" -xf "%ARCHIVE%" -C "%~1" --strip-components 1
exit /b %ERRORLEVEL%
