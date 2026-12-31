# Copyright (c) 2026, Gaffer[X] contributors. BSD 3-clause licence (see LICENSE in the Gaffer source).
#
# Checks that every program and library in a Gaffer[X] build or package can find the DLLs it is linked
# to on a PC with nothing else installed : each must be in the package, or part of Windows. Used by
# packageGafferX.bat. Python's own standard library is enough to run it.
#
#   python checkLibraries.py <folder>
#
# The Arnold and RenderMan extensions need those renderers' own DLLs, which are listed but expected.

import os
import struct
import sys

# DLLs every Windows 10 / 11 has. The Visual C++ runtime isn't one : it must be in the package.
windowsLibraries = {
	n + ".dll" for n in (
		"advapi32 authz avrt bcrypt bcryptprimitives cabinet cfgmgr32 comctl32 comdlg32 crypt32 cryptbase d2d1 d3d10 d3d11 d3d12 d3d9 "
		"dbgeng dbghelp dcomp dnsapi dsound dwmapi dwrite dxcore dxgi dxva2 evr gdi32 gdiplus glu32 hid imagehlp imm32 iphlpapi kernel32 "
		"kernelbase mf mfplat mfreadwrite mpr msi mswsock msvcrt ncrypt netapi32 ntdll odbc32 ole32 oleacc oleaut32 opengl32 pdh powrprof "
		"propsys psapi rpcrt4 secur32 setupapi shcore shell32 shlwapi synchronization ucrtbase uiautomationcore urlmon user32 userenv usp10 uxtheme "
		"version wer wevtapi winhttp wininet winmm winspool winusb wintrust wlanapi wldap32 ws2_32 wsock32 wtsapi32"
	).split()
} | { "winspool.drv" }

# From the NVIDIA driver. Open Image Denoise tries its CUDA part, and does without it if it doesn't load.
driverLibraries = { "nvcuda.dll" }

rendererLibraries = {
	"arnold" : { "ai.dll" },
	"renderman" : { "libprman.dll", "libpxrcore.dll", "librix.dll", "libloadprman.dll" },
}

# Parts of the dependency bundle that lack a DLL there already, and that Gaffer doesn't use.
unusedFiles = {
	"qsqlpsql.dll", # Qt's PostgreSQL driver
	"_irexampleauthoringcode.pyd", # A USD example
}

def imports( path ) :

	with open( path, "rb" ) as f :
		data = f.read()

	pe = struct.unpack_from( "<I", data, 0x3c )[0]
	if data[:2] != b"MZ" or data[pe:pe+4] != b"PE\0\0" :
		return []

	numSections, optionalSize = struct.unpack_from( "<H12xH", data, pe + 6 )
	optional = pe + 24
	directories = optional + ( 112 if struct.unpack_from( "<H", data, optional )[0] == 0x20b else 96 )

	sections = [
		struct.unpack_from( "<IIII", data, optional + optionalSize + 40 * i + 8 ) for i in range( numSections )
	]

	def offset( rva ) :
		for virtualSize, virtualAddress, rawSize, rawPointer in sections :
			if virtualAddress <= rva < virtualAddress + max( virtualSize, rawSize ) :
				return rva - virtualAddress + rawPointer
		return None

	result = []
	# Only the ordinary import table : delay-loaded DLLs are optional.
	position = offset( struct.unpack_from( "<I", data, directories + 8 )[0] )
	while position is not None :
		name = struct.unpack_from( "<I", data, position + 12 )[0]
		if not name :
			break
		start = offset( name )
		result.append( data[start:data.index( b"\0", start )].decode( "ascii" ).lower() )
		position += 20

	return result

root = sys.argv[1]
binaries = []
for directory, _, files in os.walk( root ) :
	binaries += [ os.path.join( directory, f ) for f in files if f.lower().endswith( ( ".dll", ".exe", ".pyd" ) ) ]

present = { os.path.basename( b ).lower() for b in binaries }

missing = {}
external = {}
for binary in binaries :
	if os.path.basename( binary ).lower() in unusedFiles :
		continue
	relative = os.path.relpath( binary, root )
	renderer = rendererLibraries.get( relative.split( os.sep )[0].lower(), set() )
	for library in imports( binary ) :
		if library in present or library in windowsLibraries or library in driverLibraries or library.startswith( ( "api-ms-win-", "ext-ms-" ) ) :
			continue
		( external if library in renderer else missing ).setdefault( library, [] ).append( relative )

print( "Checked {} programs and libraries".format( len( binaries ) ) )
for library, users in sorted( external.items() ) :
	print( "  from the renderer's own install : {} (needed by {} files)".format( library, len( users ) ) )
for library, users in sorted( missing.items() ) :
	print( "  MISSING : {}, needed by {}".format( library, ", ".join( sorted( users )[:4] ) ) )

sys.exit( 1 if missing or not binaries else 0 )
