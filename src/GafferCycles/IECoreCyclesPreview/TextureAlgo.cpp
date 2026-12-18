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

#include "OpenImageIO/imagebufalgo.h"
#include "OpenImageIO/imageio.h"

#include "boost/algorithm/string/case_conv.hpp"
#include "boost/algorithm/string/predicate.hpp"

#include "fmt/format.h"

#include "tbb/blocked_range.h"
#include "tbb/parallel_for.h"

#include <algorithm>
#include <atomic>
#include <filesystem>
#include <memory>
#include <mutex>
#include <random>
#include <unordered_map>
#include <unordered_set>

using namespace std;
namespace fs = std::filesystem;

namespace
{

const string g_udimToken = "<UDIM>";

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
	if( const char *c = getenv( "GAFFERCYCLES_TEXTURE_CACHE" ) )
	{
		return fs::path( c );
	}
	return fs::temp_directory_path() / "gafferCyclesTextures";
}

// True if the image is already tiled and MIP-mapped, so converting it would
// gain nothing.
bool isTexture( const fs::path &path )
{
	auto input = OIIO::ImageInput::open( path.string() );
	if( !input )
	{
		return false;
	}
	const bool tiled = input->spec().tile_width > 0;
	const bool mipMapped = input->seek_subimage( 0, 1 );
	input->close();
	return tiled && mipMapped;
}

std::mutex g_mutex;
// Guarded by `g_mutex`.
unordered_map<string, shared_ptr<std::mutex>> g_fileMutexes;
// Destination -> source for every conversion made, for `refreshTextures()`.
// Guarded by `g_mutex`.
unordered_map<string, fs::path> g_conversions;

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

string uniqueSuffix()
{
	static std::mutex m;
	static std::mt19937_64 generator( std::random_device{}() );
	std::lock_guard lock( m );
	return fmt::format( "{:016x}", generator() );
}

// Converts `source` to `destination` unless `destination` is already up to
// date. Returns true on success.
bool convert( const fs::path &source, const fs::path &destination )
{
	shared_ptr<std::mutex> m = fileMutex( destination.string() );
	std::lock_guard lock( *m );

	std::error_code ec;
	const auto sourceTime = fs::last_write_time( source, ec );
	if( ec )
	{
		// Missing file. Leave it to Cycles to report, as it would for any
		// other missing texture.
		return false;
	}

	{
		std::lock_guard conversionsLock( g_mutex );
		g_conversions[destination.string()] = source;
	}

	// Converted textures are given the modification time of their source, so
	// any change of the source, even to an older file, is converted again.
	if( fs::exists( destination, ec ) && fs::last_write_time( destination, ec ) == sourceTime && !ec )
	{
		return true;
	}

	fs::create_directories( destination.parent_path(), ec );
	// Write to a temporary file and rename, so that other processes sharing the
	// cache never see a partially written texture. The temporary keeps the
	// extension so that OIIO writes the right format.
	const fs::path temporary = destination.parent_path() / ( destination.stem().string() + "." + uniqueSuffix() + ".tmp" + destination.extension().string() );

	// Pixel values are left as they are : no colour conversion, so the
	// MaterialX colour transforms apply as they would to the source.
	OIIO::ImageSpec config;
	config.attribute( "maketx:filtername", "box" );
	config.attribute( "maketx:fixnan", "none" );

	if( !OIIO::ImageBufAlgo::make_texture( OIIO::ImageBufAlgo::MakeTxTexture, source.string(), temporary.string(), config ) )
	{
		fs::remove( temporary, ec );
		IECore::msg( IECore::Msg::Warning, "IECoreCycles", fmt::format( "Unable to convert texture \"{}\" : {}", source.string(), OIIO::geterror() ) );
		return false;
	}

	fs::last_write_time( temporary, sourceTime, ec );
	fs::rename( temporary, destination, ec );
	if( ec )
	{
		// Before `remove()` reuses `ec`.
		const string error = ec.message();
		fs::remove( temporary, ec );
		IECore::msg( IECore::Msg::Warning, "IECoreCycles", fmt::format( "Unable to write texture \"{}\" : {}", destination.string(), error ) );
		return false;
	}

	return true;
}

} // namespace

string IECoreCycles::TextureAlgo::textureFileName( const string &fileName )
{
	if( fileName.empty() )
	{
		return fileName;
	}

	std::error_code ec;
	const fs::path path = fs::absolute( fs::path( fileName ), ec );
	if( ec || !convertible( path ) )
	{
		return fileName;
	}

	const fs::path cache = cacheDirectory();
	if( cache.empty() )
	{
		return fileName;
	}

	// Textures from each source directory go in a directory of their own, keeping
	// their file names (plus `.tx`) so that `<UDIM>` still works.
	IECore::MurmurHash h;
	h.append( path.parent_path().string() );
	const fs::path destinationDirectory = cache / h.toString();
	const string sourceName = path.filename().string();

	const size_t udimPosition = sourceName.find( g_udimToken );
	if( udimPosition == string::npos )
	{
		if( !fs::exists( path, ec ) || isTexture( path ) )
		{
			return fileName;
		}
		const fs::path destination = destinationDirectory / ( sourceName + ".tx" );
		return convert( path, destination ) ? destination.string() : fileName;
	}

	// Convert every tile matching the `<UDIM>` pattern. All tiles are converted, or
	// none, so a texture isn't a mix of the two.
	const string prefix = sourceName.substr( 0, udimPosition );
	const string suffix = sourceName.substr( udimPosition + g_udimToken.size() );
	vector<fs::path> tiles;
	for( fs::directory_iterator it( path.parent_path(), ec ), eIt; !ec && it != eIt; it.increment( ec ) )
	{
		const string name = it->path().filename().string();
		if(
			name.size() == prefix.size() + 4 + suffix.size() &&
			boost::starts_with( name, prefix ) && boost::ends_with( name, suffix ) &&
			std::all_of( name.begin() + prefix.size(), name.begin() + prefix.size() + 4, ::isdigit )
		)
		{
			tiles.push_back( it->path() );
		}
	}

	if( tiles.empty() || std::all_of( tiles.begin(), tiles.end(), isTexture ) )
	{
		return fileName;
	}

	std::atomic_bool success = true;
	tbb::parallel_for(
		tbb::blocked_range<size_t>( 0, tiles.size(), 1 ),
		[&]( const tbb::blocked_range<size_t> &range ) {
			for( size_t i = range.begin(); i != range.end(); ++i )
			{
				if( !convert( tiles[i], destinationDirectory / ( tiles[i].filename().string() + ".tx" ) ) )
				{
					success = false;
				}
			}
		}
	);

	if( !success )
	{
		return fileName;
	}

	return ( destinationDirectory / ( sourceName + ".tx" ) ).string();
}

void IECoreCycles::TextureAlgo::refreshTextures()
{
	vector<pair<fs::path, fs::path>> conversions;
	{
		std::lock_guard lock( g_mutex );
		for( const auto &[destination, source] : g_conversions )
		{
			conversions.push_back( { source, fs::path( destination ) } );
		}
	}

	// `convert()` only converts the textures whose source is newer.
	tbb::parallel_for(
		tbb::blocked_range<size_t>( 0, conversions.size(), 1 ),
		[&]( const tbb::blocked_range<size_t> &range ) {
			for( size_t i = range.begin(); i != range.end(); ++i )
			{
				convert( conversions[i].first, conversions[i].second );
			}
		}
	);
}
