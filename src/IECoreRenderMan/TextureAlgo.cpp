//////////////////////////////////////////////////////////////////////////
//
//  Copyright (c) 2026, Gaffer[X] contributors. All rights reserved.
//
//  Redistribution and use in source and binary forms, with or without
//  modification, are permitted provided that the following conditions are
//  met:
//
//      * Redistributions of source code must retain the above
//        copyright notice, this list of conditions and the following
//        disclaimer.
//
//      * Redistributions in binary form must reproduce the above
//        copyright notice, this list of conditions and the following
//        disclaimer in the documentation and/or other materials provided with
//        the distribution.
//
//      * Neither the name of John Haddon nor the names of
//        any other contributors to this software may be used to endorse or
//        promote products derived from this software without specific prior
//        written permission.
//
//  THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS
//  IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
//  THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
//  PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR
//  CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
//  EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
//  PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
//  PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
//  LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
//  NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
//  SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
//
//////////////////////////////////////////////////////////////////////////

#include "TextureAlgo.h"

#include "IECore/MessageHandler.h"
#include "IECore/MurmurHash.h"

#include "boost/algorithm/string/case_conv.hpp"
#include "boost/algorithm/string/predicate.hpp"
#include "boost/filesystem.hpp"
#include "boost/version.hpp"
// Boost 1.88 made Process v2 the default; `txmake` is run with the v1 API.
#if BOOST_VERSION >= 108800
#include "boost/process/v1/args.hpp"
#include "boost/process/v1/child.hpp"
#include "boost/process/v1/io.hpp"
#include "boost/process/v1/pipe.hpp"
#else
#include "boost/process.hpp"
#endif

#include "fmt/format.h"

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <Windows.h>
#endif

#include <algorithm>
#include <memory>
#include <mutex>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace std;
namespace fs = boost::filesystem;
#if BOOST_VERSION >= 108800
namespace bp = boost::process::v1;
#else
namespace bp = boost::process;
#endif

namespace
{

const string g_udimToken = "<UDIM>";

// Images that `txmake` can read. Anything else (`.tex` included) is passed
// through untouched.
const unordered_set<string> g_convertibleExtensions = {
	".exr", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".tga", ".hdr", ".bmp"
};

bool convertible( const fs::path &path )
{
	return g_convertibleExtensions.count( boost::algorithm::to_lower_copy( path.extension().string() ) );
}

// Returns the cache directory, or an empty path if conversion is turned off.
fs::path cacheDirectory()
{
	if( const char *c = getenv( "GAFFERRENDERMAN_TEXTURE_CACHE" ) )
	{
		return fs::path( c );
	}
	return fs::temp_directory_path() / "gafferRenderManTextures";
}

fs::path txmake()
{
	const char *rmanTree = getenv( "RMANTREE" );
	if( !rmanTree )
	{
		return fs::path();
	}
#ifdef _WIN32
	return fs::path( rmanTree ) / "bin" / "txmake.exe";
#else
	return fs::path( rmanTree ) / "bin" / "txmake";
#endif
}

#ifdef _WIN32

// On Windows, `txmake` can't open files whose path has characters outside
// ASCII. Returns a path for an existing file or folder that it can open : the
// same path if it is ASCII, or else its short ("8.3") name. Returns an empty
// path if there isn't one, since not all drives have short names.
fs::path asciiPath( const fs::path &path )
{
	auto isASCII = [] ( const fs::path &p ) {
		return std::all_of( p.native().begin(), p.native().end(), [] ( wchar_t c ) { return c < 128; } );
	};

	if( isASCII( path ) )
	{
		return path;
	}

	vector<wchar_t> buffer( GetShortPathNameW( path.c_str(), nullptr, 0 ) + 1 );
	const DWORD size = GetShortPathNameW( path.c_str(), buffer.data(), (DWORD)buffer.size() );
	if( !size || size >= buffer.size() )
	{
		return fs::path();
	}
	const fs::path result( buffer.data() );
	return isASCII( result ) ? result : fs::path();
}

#endif

std::mutex g_mutex;
// Guarded by `g_mutex`.
unordered_map<string, shared_ptr<std::mutex>> g_fileMutexes;

shared_ptr<std::mutex> fileMutex( const string &fileName )
{
	std::lock_guard lock( g_mutex );
	auto &m = g_fileMutexes[fileName];
	if( !m )
	{
		m = make_shared<std::mutex>();
	}
	return m;
}

// Converts `source` to `destination` unless `destination` is already up to
// date. Returns true on success.
bool convert( const fs::path &source, const fs::path &destination, bool environment, bool udim, const string &sWrap, const string &tWrap )
{
	shared_ptr<std::mutex> m = fileMutex( destination.string() );
	std::lock_guard lock( *m );

	boost::system::error_code ec;
	const std::time_t sourceTime = fs::last_write_time( source, ec );
	if( ec )
	{
		// Missing file. Leave it to RenderMan to report, as it would for any
		// other missing texture.
		return false;
	}

	if( fs::exists( destination ) && fs::last_write_time( destination, ec ) >= sourceTime && !ec )
	{
		return true;
	}

	const fs::path txmakePath = txmake();
	if( txmakePath.empty() || !fs::exists( txmakePath ) )
	{
		IECore::msg( IECore::Msg::Warning, "IECoreRenderMan", fmt::format( "Unable to convert texture \"{}\" because `txmake` was not found. Check that RMANTREE is set.", source.string() ) );
		return false;
	}

	fs::create_directories( destination.parent_path(), ec );
	// Write to a temporary file and rename, so that other processes sharing the
	// cache never see a partially written texture.
	fs::path temporary = destination.parent_path() / fs::unique_path( destination.filename().string() + ".%%%%%%%%.tmp" );
	fs::path readableSource = source;

#ifdef _WIN32
	fs::path sourceCopy;
	const fs::path asciiDirectory = asciiPath( destination.parent_path() );
	if( !asciiDirectory.empty() )
	{
		if( asciiPath( destination ) != destination )
		{
			temporary = asciiDirectory / fs::unique_path( "%%%%%%%%%%%%%%%%.tmp" );
		}
		readableSource = asciiPath( source );
		if( readableSource.empty() )
		{
			readableSource = sourceCopy = asciiDirectory / fs::unique_path( "%%%%%%%%%%%%%%%%.source" + source.extension().string() );
			fs::copy_file( source, sourceCopy, ec );
		}
	}
#endif

	vector<string> arguments;
	if( environment )
	{
		arguments.push_back( "-envlatl" );
	}
	else
	{
		// UDIM tiles are clamped so they don't bleed into each other at the tile
		// edges.
		if( udim || sWrap == tWrap )
		{
			arguments.insert( arguments.end(), { "-mode", udim ? "clamp" : sWrap } );
		}
		else
		{
			arguments.insert( arguments.end(), { "-smode", sWrap, "-tmode", tWrap } );
		}
	}
	arguments.push_back( readableSource.string() );
	arguments.push_back( temporary.string() );

	int exitCode = -1;
	string output;
	try
	{
		bp::ipstream outputStream;
		bp::child child( txmakePath.string(), bp::args( arguments ), ( bp::std_out & bp::std_err ) > outputStream );
		string line;
		while( std::getline( outputStream, line ) )
		{
			output += line + "\n";
		}
		child.wait();
		exitCode = child.exit_code();
	}
	catch( const std::exception &e )
	{
		output = e.what();
	}

#ifdef _WIN32
	if( !sourceCopy.empty() )
	{
		fs::remove( sourceCopy, ec );
	}
	// Not in our code page, so it may not be valid UTF-8.
	std::replace_if( output.begin(), output.end(), [] ( unsigned char c ) { return c > 127; }, '?' );
#endif

	if( exitCode != 0 || !fs::exists( temporary ) )
	{
		fs::remove( temporary, ec );
		IECore::msg( IECore::Msg::Warning, "IECoreRenderMan", fmt::format( "Unable to convert texture \"{}\" with `txmake` : {}", source.string(), output ) );
		return false;
	}

	fs::rename( temporary, destination, ec );
	if( ec )
	{
		fs::remove( temporary, ec );
		IECore::msg( IECore::Msg::Warning, "IECoreRenderMan", fmt::format( "Unable to write texture \"{}\" : {}", destination.string(), ec.message() ) );
		return false;
	}

	return true;
}

string convertedFileName( const string &fileName, bool environment, const string &sWrap, const string &tWrap )
{
	const fs::path path = fs::absolute( fs::path( fileName ) );
	if( !convertible( path ) )
	{
		return fileName;
	}

	const fs::path cache = cacheDirectory();
	if( cache.empty() )
	{
		return fileName;
	}

	// Textures from each source directory go in a directory of their own, keeping
	// their file names (plus `.tex`) so that `<UDIM>` still works.
	IECore::MurmurHash h;
	h.append( path.parent_path().string() );
	h.append( environment );
	// The wrap modes are stored in the texture. Periodic textures keep the
	// directory they had before wrap modes were supported.
	if( !environment && ( sWrap != "periodic" || tWrap != "periodic" ) )
	{
		h.append( sWrap );
		h.append( tWrap );
	}
	const fs::path destinationDirectory = cache / h.toString();
	const string sourceName = path.filename().string();

	const size_t udimPosition = sourceName.find( g_udimToken );
	if( udimPosition == string::npos )
	{
		const fs::path destination = destinationDirectory / ( sourceName + ".tex" );
		return convert( path, destination, environment, /* udim = */ false, sWrap, tWrap ) ? destination.string() : fileName;
	}

	// Convert every tile matching the `<UDIM>` pattern.
	const string prefix = sourceName.substr( 0, udimPosition );
	const string suffix = sourceName.substr( udimPosition + g_udimToken.size() );
	boost::system::error_code ec;
	size_t numTiles = 0;
	for( fs::directory_iterator it( path.parent_path(), ec ), eIt; !ec && it != eIt; it.increment( ec ) )
	{
		const string name = it->path().filename().string();
		if(
			name.size() != prefix.size() + 4 + suffix.size() ||
			!boost::starts_with( name, prefix ) || !boost::ends_with( name, suffix ) ||
			!std::all_of( name.begin() + prefix.size(), name.begin() + prefix.size() + 4, ::isdigit )
		)
		{
			continue;
		}
		if( !convert( it->path(), destinationDirectory / ( name + ".tex" ), environment, /* udim = */ true, sWrap, tWrap ) )
		{
			return fileName;
		}
		numTiles++;
	}

	if( !numTiles )
	{
		return fileName;
	}
	return ( destinationDirectory / ( sourceName + ".tex" ) ).string();
}

} // namespace

string IECoreRenderMan::TextureAlgo::textureFileName( const string &fileName, bool environment, const string &sWrap, const string &tWrap )
{
	if( fileName.empty() )
	{
		return fileName;
	}
	return convertedFileName( fileName, environment, sWrap, tWrap );
}
