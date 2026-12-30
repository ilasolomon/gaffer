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

#include "TextureCache.h"

#include "IECore/MessageHandler.h"

#include "OpenImageIO/imagebufalgo.h"
#include "OpenImageIO/imageio.h"

#include "boost/algorithm/string/case_conv.hpp"

#include "tbb/parallel_for.h"
#include "tbb/task_arena.h"

#include "fmt/format.h"

#include <atomic>
#include <chrono>
#include <cstdlib>
#include <regex>
#include <thread>
#include <unordered_set>

using namespace std;
using namespace IECore;
using namespace IECoreMoonRay;
namespace rdl2 = scene_rdl2::rdl2;
namespace fs = std::filesystem;

namespace
{

const char *g_context = "IECoreMoonRay::TextureCache";
const string g_udimToken = "<UDIM>";

// 2D image formats worth converting. Others (`.tx` and `.tex` textures,
// VDBs, and anything unknown) keep their path.
const unordered_set<string> g_imageExtensions = {
	".png", ".jpg", ".jpeg", ".tif", ".tiff", ".exr", ".hdr", ".tga", ".bmp",
	".psd", ".dpx", ".cin", ".webp", ".jp2", ".j2k", ".gif", ".ppm", ".pgm", ".sgi", ".rgb", ".iff"
};

fs::path defaultDirectory()
{
	if( const char *d = getenv( "GAFFERMOONRAY_TX_CACHE" ) )
	{
		if( *d )
		{
			return d;
		}
	}
	fs::path base;
	if( const char *x = getenv( "XDG_CACHE_HOME" ); x && *x )
	{
		base = x;
	}
#ifdef _WIN32
	else if( const char *a = getenv( "LOCALAPPDATA" ); a && *a )
	{
		base = a;
	}
#endif
	else if( const char *h = getenv( "HOME" ); h && *h )
	{
		base = fs::path( h ) / ".cache";
	}
	else
	{
		base = fs::temp_directory_path();
	}
	return base / "gaffermoonray" / "tx";
}

// True if `file` is already tiled and MIP-mapped.
bool isTexture( const fs::path &file )
{
	auto input = OIIO::ImageInput::open( file.string() );
	if( !input )
	{
		OIIO::geterror(); // Clear it
		return false;
	}
	const bool tiled = input->spec().tile_width > 0;
	const bool mipMapped = input->seek_subimage( 0, 1 );
	input->close();
	return tiled && mipMapped;
}

// The files matching a path with `<UDIM>` tokens.
vector<fs::path> udimFiles( const string &source )
{
	const fs::path path( source );
	const string name = path.filename().string();
	if( path.parent_path().string().find( g_udimToken ) != string::npos )
	{
		return {};
	}

	string pattern;
	size_t start = 0;
	while( true )
	{
		const size_t token = name.find( g_udimToken, start );
		const string literal = name.substr( start, token == string::npos ? string::npos : token - start );
		pattern += std::regex_replace( literal, std::regex( R"([.^$|()\[\]{}*+?\\])" ), R"(\$&)" );
		if( token == string::npos )
		{
			break;
		}
		pattern += "1[0-9]{3}";
		start = token + g_udimToken.size();
	}

	vector<fs::path> result;
	const std::regex regex( pattern );
	std::error_code ec;
	for( const auto &entry : fs::directory_iterator( path.parent_path(), ec ) )
	{
		if( std::regex_match( entry.path().filename().string(), regex ) )
		{
			result.push_back( entry.path() );
		}
	}
	std::sort( result.begin(), result.end() );
	return result;
}

enum class Outcome
{
	Converted,
	Source,
	Failed
};

} // namespace

TextureCache::TextureCache()
	:	m_enabled( true ), m_directory( defaultDirectory() )
{
}

void TextureCache::setEnabled( bool enabled )
{
	std::lock_guard<std::mutex> lock( m_mutex );
	m_enabled = enabled;
}

void TextureCache::setDirectory( const std::string &directory )
{
	std::lock_guard<std::mutex> lock( m_mutex );
	m_directory = directory.empty() ? defaultDirectory() : fs::path( directory );
}

bool TextureCache::isTextureAttribute( const rdl2::SceneObject *object, const rdl2::Attribute &attribute )
{
	if( attribute.getType() != rdl2::TYPE_STRING )
	{
		return false;
	}
	if( attribute.isFilename() )
	{
		return true;
	}
	const string &className = object->getSceneClass().getName();
	return className.compare( 0, 3, "ND_" ) == 0 && attribute.getName() == "file";
}

fs::path TextureCache::cachePath( const std::string &source ) const
{
	fs::path result = m_directory / fs::path( source ).relative_path();
	result += ".tx";
	return result;
}

std::string TextureCache::map( const std::string &source, rdl2::SceneObject *object, const rdl2::Attribute &attribute )
{
	if( source.empty() )
	{
		return source;
	}

	const fs::path path( source );
	if( !path.is_absolute() )
	{
		return source;
	}
	const string extension = boost::algorithm::to_lower_copy( path.extension().string() );
	if( !g_imageExtensions.count( extension ) )
	{
		return source;
	}
	// `<UDIM>` is the only token we expand.
	string withoutUDIM = source;
	for( size_t i; ( i = withoutUDIM.find( g_udimToken ) ) != string::npos; )
	{
		withoutUDIM.erase( i, g_udimToken.size() );
	}
	if( withoutUDIM.find( '<' ) != string::npos )
	{
		return source;
	}

	std::lock_guard<std::mutex> lock( m_mutex );
	if( !m_enabled )
	{
		return source;
	}

	Entry &entry = m_entries[source];
	if( entry.cachePath.empty() )
	{
		entry.cachePath = cachePath( source ).string();
	}
	switch( entry.state )
	{
		case State::Source :
			return source;
		case State::Converted :
			return entry.cachePath;
		case State::Pending :
			entry.uses.push_back( { object, &attribute } );
			return entry.cachePath;
	}
	return source;
}

void TextureCache::resolve()
{
	std::lock_guard<std::mutex> lock( m_mutex );

	vector<std::pair<const string *, Entry *>> pending;
	for( auto &[source, entry] : m_entries )
	{
		if( entry.state == State::Pending )
		{
			pending.push_back( { &source, &entry } );
		}
	}
	if( pending.empty() )
	{
		return;
	}

	vector<Outcome> outcomes( pending.size(), Outcome::Converted );
	vector<string> errors( pending.size() );
	std::atomic<int> made( 0 );
	const auto start = std::chrono::steady_clock::now();

	// Each conversion holds a whole image in memory, so limit how many run at once.
	tbb::task_arena arena( std::min( 8, (int)std::max( 1u, std::thread::hardware_concurrency() ) ) );
	arena.execute(
		[&] {
			tbb::parallel_for(
				size_t( 0 ), pending.size(),
				[&] ( size_t i ) {
					const string &source = *pending[i].first;
					vector<fs::path> files;
					if( source.find( g_udimToken ) != string::npos )
					{
						files = udimFiles( source );
					}
					else if( fs::exists( source ) )
					{
						files.push_back( source );
					}
					if( files.empty() )
					{
						outcomes[i] = Outcome::Failed;
						errors[i] = "file not found";
						return;
					}

					for( const auto &file : files )
					{
						const fs::path tx = cachePath( file.string() );
						std::error_code ec;
						if( fs::exists( tx, ec ) && fs::last_write_time( tx, ec ) == fs::last_write_time( file, ec ) && !ec )
						{
							continue;
						}
						if( isTexture( file ) )
						{
							outcomes[i] = Outcome::Source;
							return;
						}

						fs::create_directories( tx.parent_path(), ec );
						OIIO::ImageSpec config;
						// As `maketx --oiio` : 64x64 tiles, contiguous channels,
						// zip compression, black wrap by default.
						config.attribute( "maketx:oiio_options", 1 );
						config.attribute( "compression", "zip" );
						config.attribute( "wrapmodes", "black,black" );
						config.attribute( "maketx:compute_average", 1 );
						config.attribute( "maketx:full_command_line", "gaffermoonray .tx cache" );
						// `make_texture()` writes a temporary file and renames it.
						if( !OIIO::ImageBufAlgo::make_texture( OIIO::ImageBufAlgo::MakeTxTexture, file.string(), tx.string(), config ) )
						{
							outcomes[i] = Outcome::Failed;
							errors[i] = fmt::format( "\"{}\" : {}", file.string(), OIIO::geterror() );
							return;
						}
						// Stamped with the source's modification time, so that
						// a change to the source is seen next time.
						fs::last_write_time( tx, fs::last_write_time( file, ec ), ec );
						made++;
					}
				}
			);
		}
	);

	for( size_t i = 0; i < pending.size(); ++i )
	{
		const string &source = *pending[i].first;
		Entry &entry = *pending[i].second;
		if( outcomes[i] == Outcome::Converted )
		{
			entry.state = State::Converted;
		}
		else
		{
			entry.state = State::Source;
			if( outcomes[i] == Outcome::Failed )
			{
				msg( Msg::Warning, g_context, fmt::format( "Can't make a .tx texture for \"{}\" ({}), using it as it is", source, errors[i] ) );
			}
			for( const auto &use : entry.uses )
			{
				const rdl2::AttributeKey<rdl2::String> key( *use.attribute );
				if( use.object->get( key ) != entry.cachePath )
				{
					// Since set to something else.
					continue;
				}
				rdl2::SceneObject::UpdateGuard guard( use.object );
				use.object->set( key, source );
			}
		}
		entry.uses.clear();
	}

	if( made )
	{
		const double seconds = std::chrono::duration<double>( std::chrono::steady_clock::now() - start ).count();
		msg( Msg::Info, g_context, fmt::format( "Made {} .tx textures in {:.1f}s, in \"{}\"", made.load(), seconds, m_directory.string() ) );
	}
}
