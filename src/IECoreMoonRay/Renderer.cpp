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

#include "DataAlgo.h"
#include "GeometryAlgo.h"
#include "LightAlgo.h"
#include "MaterialXAlgo.h"
#include "OutputAlgo.h"
#include "ShaderNetworkAlgo.h"
#include "TextureCache.h"
#include "WindowsProcess.h"

#include "IECoreMoonRay/ClassAlgo.h"

#include "GafferScene/Private/IECoreScenePreview/Procedural.h"
#include "GafferScene/Private/IECoreScenePreview/Renderer.h"

#include "IECoreVDB/VDBObject.h"

#include "IECoreScene/Camera.h"
#include "IECoreScene/CurvesPrimitive.h"
#include "IECoreScene/MeshPrimitive.h"
#include "IECoreScene/PointInstancer.h"
#include "IECoreScene/PointsPrimitive.h"
#include "IECoreScene/Output.h"
#include "IECoreScene/ShaderNetwork.h"
#include "IECoreScene/SpherePrimitive.h"

#include "IECoreImage/DisplayDriver.h"

#include "IECore/MessageHandler.h"
#include "IECore/SimpleTypedData.h"

#include "scene_rdl2/scene/rdl2/BinaryWriter.h"
#include "scene_rdl2/scene/rdl2/rdl2.h"
#include "scene_rdl2/scene/rdl2/RenderOutput.h"
#include "scene_rdl2/scene/rdl2/Utils.h"

// Interactive renders run in an Arras session or in MoonRay's viewer (see
// `renderInteractive()`). Neither runs on Windows, which has `LiveSession`.
#ifdef _WIN32
	#define IECOREMOONRAY_ARRAS 0
#else
	#define IECOREMOONRAY_ARRAS 1
#endif

#if IECOREMOONRAY_ARRAS
#include "arras4_log/Logger.h"
#include "client/api/SessionDefinition.h"
#include "mcrt_dataio/client/receiver/ClientReceiverFb.h"
#include "mcrt_messages/CreditUpdate.h"
#include "mcrt_messages/ProgressiveFrame.h"
#include "mcrt_messages/RDLMessage.h"
#include "message_api/Object.h"
#include "sdk/sdk.h"
#endif

#include "fmt/format.h"

#include "boost/algorithm/string/predicate.hpp"

#include "OpenImageIO/imageio.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <deque>
#include <filesystem>
#include <fstream>
#include <cstring>
#include <mutex>
#include <regex>
#include <set>
#include <thread>
#include <unordered_map>
#include <unordered_set>

#ifdef _WIN32
#include <process.h>
#else
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;
#endif

using namespace std;
using namespace Imath;
using namespace IECore;
using namespace IECoreScene;
using namespace IECoreScenePreview;
using namespace IECoreMoonRay;
namespace rdl2 = scene_rdl2::rdl2;

//////////////////////////////////////////////////////////////////////////
// Constants
//////////////////////////////////////////////////////////////////////////

namespace
{

const char *g_context = "IECoreMoonRay::Renderer";

const string g_moonRayPrefix = "moonray:";

// Options handled by the Renderer itself rather than set on SceneVariables.
const InternedString g_cameraOptionName( "camera" );
const InternedString g_frameOptionName( "frame" );
const InternedString g_fpsOptionName( "moonray:fps" );
const InternedString g_execModeOptionName( "moonray:process:execMode" );

// RenderOutputs that send `ieDisplay` outputs' AOVs from Arras sessions.
const string g_displayRenderOutputPrefix = "display:";

string displayRenderOutputName( const InternedString &outputName )
{
	return g_displayRenderOutputPrefix + outputName.string();
}
const InternedString g_threadsOptionName( "moonray:process:threads" );
const InternedString g_autoTxOptionName( "moonray:process:autoTx" );
const InternedString g_txCachePathOptionName( "moonray:process:txCachePath" );

// Denoising. Interactive renders denoise the beauty they display (in the
// Arras client), batch renders the beauty they write (see `buildOutput()`).
// The guides are RenderOutputs marked as MoonRay's denoiser inputs.
const string g_denoisePrefix = "moonray:denoise:";
const InternedString g_denoiseEnabledOptionName( "moonray:denoise:enabled" );
const InternedString g_denoiseEngineOptionName( "moonray:denoise:engine" );
const InternedString g_denoiseGuidesOptionName( "moonray:denoise:guides" );

// How the camera sees the lights at infinity (EnvLight, DistantLight), which
// MoonRay leaves out of the alpha : "visible" (MoonRay's own way), "hidden"
// (not seen directly, so the background is empty, as with Cycles' transparent
// film) or "opaque" (seen, and interactive displays get an alpha of 1, as a
// final render looks). The Viewer hides them by default : over its own
// background, their colour at the alpha's soft edges gives a light outline.
const InternedString g_backgroundOptionName( "moonray:background" );

enum class Background
{
	Visible,
	Hidden,
	Opaque
};

struct DenoiseSettings
{
	bool enabled = false;
	// "optix", "oidn" (OIDN's best device), "oidnCPU" or "oidnCUDA".
	string engine = "oidn";
	bool albedo = true;
	bool normal = true;
	bool operator==( const DenoiseSettings &other ) const
	{
		return enabled == other.enabled && engine == other.engine && albedo == other.albedo && normal == other.normal;
	}
};

// The guides' RenderOutputs, named after the outputs they guide.
const string g_denoiseAlbedoSuffix = ":denoiseAlbedo";
const string g_denoiseNormalSuffix = ":denoiseNormal";

const InternedString g_surfaceAttributeName( "moonray:surface" );
const InternedString g_mtlxSurfaceAttributeName( "mtlx:surface" );
// In order of preference. MaterialX networks are converted to MoonRay classes,
// and a network that can't be converted gives way to the next one.
const vector<InternedString> g_surfaceAttributeNames = {
	g_surfaceAttributeName, g_mtlxSurfaceAttributeName, "surface",
	"mtlx:surface:full", "surface:full"
};
const InternedString g_displacementAttributeName( "moonray:displacement" );
const InternedString g_mtlxDisplacementAttributeName( "mtlx:displacement" );
// `displacement` : UsdPreviewSurface's (see `ShaderNetworkAlgo::convertUSDDisplacement()`).
const vector<InternedString> g_displacementAttributeNames = {
	g_displacementAttributeName, g_mtlxDisplacementAttributeName, "mtlx:displacement:full", "displacement"
};
const InternedString g_volumeAttributeName( "moonray:volume" );
// In order of preference, for VDBs. MaterialX volumes are converted for each
// VDB (see `MaterialXAlgo::convertVolume()`).
const vector<InternedString> g_volumeAttributeNames = { g_volumeAttributeName, "mtlx:volume" };
const InternedString g_lightAttributeName( "moonray:light" );
// As the LightFilter node names it.
const InternedString g_lightFilterAttributeName( "moonray:lightFilter:filter" );
const InternedString g_lightFiltersLinkType( "lightFilters" );
const InternedString g_lightMuteAttributeName( "light:mute" );
const InternedString g_usdLightAttributeName( "light" );
const InternedString g_doubleSidedAttributeName( "doubleSided" );
const InternedString g_automaticInstancingAttributeName( "gaffer:automaticInstancing" );
const InternedString g_lightsLinkType( "lights" );
const InternedString g_shadowedLightsLinkType( "shadowedLights" );

const char *g_visibilityAttributes[] = {
	"visible_in_camera", "visible_shadow", "visible_diffuse_reflection", "visible_diffuse_transmission",
	"visible_glossy_reflection", "visible_glossy_transmission", "visible_mirror_reflection",
	"visible_mirror_transmission", "visible_volume"
};

// Attributes with the "moonray:" prefix, other than shaders, are set on
// rdl2 Geometry objects.
bool isGeometryAttribute( const InternedString &name )
{
	const string &s = name.string();
	return
		s.size() > g_moonRayPrefix.size() &&
		s.compare( 0, g_moonRayPrefix.size(), g_moonRayPrefix ) == 0 &&
		name != g_surfaceAttributeName &&
		name != g_displacementAttributeName &&
		name != g_volumeAttributeName &&
		name != g_lightAttributeName &&
		name != g_lightFilterAttributeName
	;
}

template<typename T>
T *reportedCast( const IECore::RunTimeTyped *v, const char *type, const InternedString &name )
{
	T *t = IECore::runTimeCast<T>( v );
	if( t )
	{
		return t;
	}
	IECore::msg( IECore::Msg::Warning, g_context, fmt::format( "Expected {} but got {} for {} \"{}\".", T::staticTypeName(), v->typeName(), type, name.c_str() ) );
	return nullptr;
}

bool startsWith( const string &s, const string &prefix )
{
	return s.size() >= prefix.size() && s.compare( 0, prefix.size(), prefix ) == 0;
}

// Passes a line of `moonray` output on as a message. MoonRay colours its
// errors and warnings with escape sequences and prefixes them with their
// level; with `-info` it also prints statistics after a time and memory
// prefix. Those, and other lines, are debug messages, except the progress
// and the images written (but not `hiddenOutput`). Returns the level used,
// and the line without escape sequences in `text`.
Msg::Level moonrayMessage( const string &output, const string &hiddenOutput, string *text = nullptr )
{
	static const std::regex g_escape( "\x1b\\[[0-9;]*[A-Za-z]" );
	// MoonRay's logger writes `Warning (lib.render): ...`.
	static const std::regex g_level( "^\\s*(Fatal|Error|ERROR|Warning|Info|Debug)(?: \\([^)]*\\))?: ?(.*)$" );
	static const std::regex g_info( "^[0-9]+:[0-9]{2}:[0-9]{2} +[0-9.]+ [KMGT]?B \\| ?(.*)$" );

	string line = std::regex_replace( output, g_escape, "" );
	while( !line.empty() && isspace( (unsigned char)line.back() ) )
	{
		line.pop_back();
	}
	if( text )
	{
		*text = line;
	}
	if( line.empty() )
	{
		return Msg::Invalid;
	}

	// MoonRay ends "Starting render prep..." with a carriage return only, so
	// the next message arrives on the same line.
	std::smatch match;
	const size_t carriageReturn = line.rfind( '\r' );
	if( carriageReturn != string::npos )
	{
		const string last = line.substr( carriageReturn + 1 );
		if( std::regex_match( last, match, g_level ) )
		{
			moonrayMessage( line.substr( 0, carriageReturn ), hiddenOutput );
			return moonrayMessage( last, hiddenOutput, text );
		}
	}

	if( std::regex_match( line, match, g_level ) )
	{
		const string level = match[1];
		Msg::Level msgLevel =
			level == "Fatal" || level == "Error" || level == "ERROR" ? Msg::Error :
			level == "Warning" ? Msg::Warning :
			level == "Info" ? Msg::Info : Msg::Debug
		;
		// MoonRay's environment light sampling skips the 1x1 level of every
		// mipmapped map (a workaround in `Distribution.cc`), and says so : it
		// isn't something to act on.
		if( msgLevel == Msg::Warning && match.str( 2 ) == "1x1 mip level not supported at present" )
		{
			msgLevel = Msg::Debug;
		}
		// Instanced geometry is left out of the Layer on purpose, which MoonRay
		// mentions when an edit makes it load again.
		if( msgLevel == Msg::Warning && match.str( 2 ).find( "(\"prototype:" ) != string::npos && boost::ends_with( match.str( 2 ), "Geometry is not in the Layer" ) )
		{
			msgLevel = Msg::Debug;
		}
		msg( msgLevel, "MoonRay", match.str( 2 ) );
		return msgLevel;
	}

	string message = line;
	if( std::regex_match( line, match, g_info ) )
	{
		message = match.str( 1 );
	}
	const bool info = startsWith( message, "Rendering [" ) || ( startsWith( message, "Wrote " ) && message != "Wrote " + hiddenOutput );
	const Msg::Level level = info ? Msg::Info : Msg::Debug;
	msg( level, "MoonRay", message );
	return level;
}

// Keeps the last lines of MoonRay's output that were only debug messages,
// so that when MoonRay fails, what it printed last (an uncaught exception,
// an assertion, the call stack) can be shown as an error.
class FailureOutput
{

	public :

		void add( const string &output, const string &hiddenOutput )
		{
			string text;
			if( moonrayMessage( output, hiddenOutput, &text ) == Msg::Debug )
			{
				m_lines.push_back( text );
				if( m_lines.size() > g_maxLines )
				{
					m_lines.pop_front();
				}
			}
		}

		// Describes how the process with `status` (from `waitpid()` or
		// `pclose()`, or its exit code on Windows) ended, and the output kept.
		string describe( int status ) const
		{
			string result;
#ifdef _WIN32
			result = WindowsProcess::describeExitCode( status );
#else
			if( status == -1 )
			{
				result = "could not be waited for";
			}
			else if( WIFSIGNALED( status ) )
			{
				result = fmt::format( "was stopped by signal {} ({})", WTERMSIG( status ), strsignal( WTERMSIG( status ) ) );
			}
			else if( WIFEXITED( status ) )
			{
				const int code = WEXITSTATUS( status );
				// `sh -c` exits with 128 plus the signal that stopped its command.
				if( code > 128 && code < 128 + NSIG )
				{
					result = fmt::format( "was stopped by signal {} ({})", code - 128, strsignal( code - 128 ) );
				}
				else
				{
					result = fmt::format( "exited with status {}", code );
				}
			}
			else
			{
				result = fmt::format( "ended with status {}", status );
			}
#endif

			if( !m_lines.empty() )
			{
				result += ". Its last output was :\n";
				for( const auto &line : m_lines )
				{
					result += "\n" + line;
				}
			}
			return result;
		}

	private :

		static constexpr size_t g_maxLines = 40;
		std::deque<string> m_lines;

};

string shellQuote( const string &s )
{
#ifdef _WIN32
	// There is no shell : MoonRay parses the command line.
	return WindowsProcess::quote( s );
#else
	string result = "'";
	for( char c : s )
	{
		if( c == '\'' )
		{
			result += "'\\''";
		}
		else
		{
			result += c;
		}
	}
	return result + "'";
#endif
}

} // namespace

//////////////////////////////////////////////////////////////////////////
// MoonRayAttributes
//////////////////////////////////////////////////////////////////////////

namespace
{

using ShaderCache = std::map<IECore::MurmurHash, rdl2::SceneObject *>;

class MoonRayAttributes : public Renderer::AttributesInterface
{

	public :

		// Called with the renderer's lock held.
		MoonRayAttributes( const CompoundObject *attributes, rdl2::SceneContext &context, ShaderCache &shaderCache, TextureCache *textureCache )
			:	m_source( attributes )
		{
			for( const auto &name : g_surfaceAttributeNames )
			{
				if( ( m_surface = convertNetwork( attributes, name, context, shaderCache, textureCache ) ) )
				{
					if( startsWith( name.string(), "mtlx:" ) )
					{
						m_mtlxSurface = attributes->member<const ShaderNetwork>( name );
					}
					break;
				}
			}
			for( const auto &name : g_displacementAttributeNames )
			{
				if( ( m_displacement = convertNetwork( attributes, name, context, shaderCache, textureCache, /* displacement = */ true ) ) )
				{
					break;
				}
			}

			for( const auto &name : g_volumeAttributeNames )
			{
				auto network = attributes->member<const ShaderNetwork>( name );
				if( network && network->getOutput() )
				{
					m_volume = network;
					m_mtlxVolume = name != g_volumeAttributeName;
					break;
				}
			}

			m_lightFilterShader = attributes->member<const ShaderNetwork>( g_lightFilterAttributeName );
			if( auto n = attributes->member<const ShaderNetwork>( g_lightAttributeName ) )
			{
				m_lightShader = n;
			}
			else if( auto u = attributes->member<const ShaderNetwork>( g_usdLightAttributeName ) )
			{
				// USD lights, converted to MoonRay ones.
				if( const Shader *usdLight = u->outputShader() )
				{
					if( auto shadows = usdLight->parametersData()->member<BoolData>( "shadow:enable" ) )
					{
						m_lightCastsShadows = shadows->readable();
					}
					if( ShaderPtr light = LightAlgo::convertUSDLight( usdLight, m_lightCorrection ) )
					{
						if( u->size() > 1 )
						{
							msg( Msg::Warning, g_context, "Shaders connected to USD lights are not supported yet" );
						}
						ShaderNetworkPtr n = new ShaderNetwork;
						n->addShader( "light", std::move( light ) );
						n->setOutput( { "light", "" } );
						m_lightShader = n;
					}
				}
			}
			if( auto m = attributes->member<const BoolData>( g_lightMuteAttributeName ) )
			{
				m_lightMuted = m->readable();
			}

			for( const auto &[name, value] : attributes->members() )
			{
				if( boost::starts_with( name.string(), "user:" ) )
				{
					if( auto d = runTimeCast<const Data>( value.get() ) )
					{
						m_userAttributes.push_back( { name, d } );
					}
					continue;
				}
				if( !isGeometryAttribute( name ) )
				{
					continue;
				}
				if( auto d = runTimeCast<const Data>( value.get() ) )
				{
					m_geometryAttributes.push_back( { name.string().substr( g_moonRayPrefix.size() ), d } );
				}
			}

			if( auto d = attributes->member<const BoolData>( g_doubleSidedAttributeName ) )
			{
				m_sideType = d->readable() ? rdl2::Geometry::TWO_SIDED : rdl2::Geometry::SINGLE_SIDED;
			}
			if( auto d = attributes->member<const BoolData>( g_automaticInstancingAttributeName ) )
			{
				m_automaticInstancing = d->readable();
			}
		}

		bool automaticInstancing() const { return m_automaticInstancing; }

		// The attributes these were made from.
		const CompoundObject *source() const { return m_source.get(); }

		// Everything an instance takes from its prototype : MoonRay instances
		// use the prototype's material, displacement and geometry attributes.
		void hashInstance( IECore::MurmurHash &h ) const
		{
			h.append( (uint64_t)m_surface );
			h.append( (uint64_t)m_displacement );
			h.append( m_sideType );
			for( const auto &[name, value] : m_geometryAttributes )
			{
				h.append( name );
				value->hash( h );
			}
		}

		// True if `apply()` would set the same values as `other`'s.
		bool sameGeometryAttributes( const MoonRayAttributes &other ) const
		{
			if( m_sideType != other.m_sideType || m_geometryAttributes.size() != other.m_geometryAttributes.size() )
			{
				return false;
			}
			for( size_t i = 0; i < m_geometryAttributes.size(); ++i )
			{
				if(
					m_geometryAttributes[i].first != other.m_geometryAttributes[i].first ||
					!m_geometryAttributes[i].second->isEqualTo( other.m_geometryAttributes[i].second.get() )
				)
				{
					return false;
				}
			}
			return true;
		}

		rdl2::Material *surface() const { return m_surface ? m_surface->asA<rdl2::Material>() : nullptr; }

		// The surface for curves : a variant of a MaterialX surface whose texture
		// coordinates are the curves' "uv" (see `MaterialXAlgo::convertForCurves()`),
		// or `surface()`.
		// Called with the lock held.
		rdl2::Material *curvesSurface( rdl2::SceneContext &context, ShaderCache &shaderCache, TextureCache *textureCache ) const
		{
			if( !m_mtlxSurface )
			{
				return surface();
			}
			if( !m_curvesSurfaceConverted )
			{
				IECore::MurmurHash h = m_mtlxSurface->Object::hash();
				h.append( "curves" );
				auto it = shaderCache.find( h );
				if( it != shaderCache.end() )
				{
					m_curvesSurface = it->second;
				}
				else
				{
					if( ConstShaderNetworkPtr converted = MaterialXAlgo::convertForCurves( m_mtlxSurface.get() ) )
					{
						m_curvesSurface = ShaderNetworkAlgo::convert( converted.get(), "shader:" + h.toString(), context, textureCache );
					}
					shaderCache[h] = m_curvesSurface;
				}
				m_curvesSurfaceConverted = true;
			}
			return m_curvesSurface ? m_curvesSurface->asA<rdl2::Material>() : surface();
		}
		rdl2::Displacement *displacement() const { return m_displacement ? m_displacement->asA<rdl2::Displacement>() : nullptr; }

		const ShaderNetwork *volumeNetwork() const { return m_volume.get(); }

		// The volume shader for `geometry`, a VdbGeometry with `grids`. MaterialX
		// networks are converted for each geometry, since they read its grids.
		// Called with the lock held.
		rdl2::VolumeShader *volumeShader( rdl2::Geometry *geometry, const vector<string> &grids, rdl2::SceneContext &context, ShaderCache &shaderCache, TextureCache *textureCache ) const
		{
			if( !m_volume )
			{
				return nullptr;
			}
			IECore::MurmurHash h = m_volume->Object::hash();
			if( m_mtlxVolume )
			{
				h.append( geometry->getName() );
				h.append( geometry->get<rdl2::String>( "density_grid" ) );
				for( const auto &g : grids )
				{
					h.append( g );
				}
			}
			auto it = shaderCache.find( h );
			if( it != shaderCache.end() )
			{
				return it->second ? it->second->asA<rdl2::VolumeShader>() : nullptr;
			}

			rdl2::SceneObject *result = nullptr;
			const string prefix = "volume:" + h.toString();
			if( !m_mtlxVolume )
			{
				result = ShaderNetworkAlgo::convert( m_volume.get(), prefix, context, textureCache );
			}
			else if( ConstShaderNetworkPtr converted = MaterialXAlgo::convertVolume( m_volume.get(), geometry->get<rdl2::String>( "density_grid" ), grids ) )
			{
				result = ShaderNetworkAlgo::convert( converted.get(), prefix, context, textureCache );
				// The grids are read from the geometry.
				for( const auto &[handle, shader] : converted->shaders() )
				{
					if( shader->getName() != "OpenVdbMap" )
					{
						continue;
					}
					const string name = prefix + "/" + handle.string();
					if( context.sceneObjectExists( name ) )
					{
						rdl2::SceneObject *map = context.getSceneObject( name );
						rdl2::SceneObject::UpdateGuard guard( map );
						map->set( "openvdb_geometry", static_cast<rdl2::SceneObject *>( geometry ) );
					}
				}
			}
			if( result && !result->isA<rdl2::VolumeShader>() )
			{
				msg( Msg::Warning, g_context, fmt::format( "\"{}\" is not a volume shader", result->getSceneClass().getName() ) );
				result = nullptr;
			}
			shaderCache[h] = result;
			return result ? result->asA<rdl2::VolumeShader>() : nullptr;
		}
		const ShaderNetwork *lightShader() const { return m_lightShader.get(); }
		const ShaderNetwork *lightFilterShader() const { return m_lightFilterShader.get(); }
		/// Applied before the light's transform.
		const M44f &lightCorrection() const { return m_lightCorrection; }
		bool lightMuted() const { return m_lightMuted; }
		bool lightCastsShadows() const { return m_lightCastsShadows; }

		// `user:` attributes, for shaders. Not part of `hashInstance()` :
		// instances carry their own (see `applyUserAttributes()`).
		bool sameUserAttributes( const MoonRayAttributes &other ) const
		{
			if( m_userAttributes.size() != other.m_userAttributes.size() )
			{
				return false;
			}
			for( size_t i = 0; i < m_userAttributes.size(); ++i )
			{
				if(
					m_userAttributes[i].first != other.m_userAttributes[i].first ||
					!m_userAttributes[i].second->isEqualTo( other.m_userAttributes[i].second.get() )
				)
				{
					return false;
				}
			}
			return true;
		}

		const GeometryAlgo::UserAttributes &userAttributes() const { return m_userAttributes; }

		// Called with the lock held.
		void apply( rdl2::Geometry *geometry ) const
		{
			rdl2::SceneObject::UpdateGuard guard( geometry );
			if( m_sideType >= 0 )
			{
				geometry->set( rdl2::Geometry::sSideTypeKey, m_sideType );
			}
			for( const auto &[name, value] : m_geometryAttributes )
			{
				const rdl2::Attribute *attribute = nullptr;
				try
				{
					attribute = geometry->getSceneClass().getAttribute( name );
				}
				catch( ... )
				{
				}
				// Attributes are inherited down the hierarchy, so not every one
				// applies to every geometry type. Ignore those that don't.
				if( attribute )
				{
					DataAlgo::setAttribute( geometry, *attribute, value.get() );
				}
			}
		}

	private :

		static rdl2::SceneObject *convertNetwork( const CompoundObject *attributes, const InternedString &name, rdl2::SceneContext &context, ShaderCache &shaderCache, TextureCache *textureCache, bool displacement = false )
		{
			auto network = attributes->member<const ShaderNetwork>( name );
			if( !network || !network->getOutput() )
			{
				return nullptr;
			}
			const IECore::MurmurHash h = network->Object::hash();
			auto it = shaderCache.find( h );
			if( it != shaderCache.end() )
			{
				return it->second;
			}
			rdl2::SceneObject *result = nullptr;
			if( startsWith( name.string(), "mtlx:" ) )
			{
				if( ConstShaderNetworkPtr converted = displacement ? MaterialXAlgo::convertDisplacement( network ) : MaterialXAlgo::convert( network ) )
				{
					result = ShaderNetworkAlgo::convert( converted.get(), "shader:" + h.toString(), context, textureCache );
				}
			}
			else if( displacement && name != g_displacementAttributeName )
			{
				if( ConstShaderNetworkPtr converted = ShaderNetworkAlgo::convertUSDDisplacement( network ) )
				{
					result = ShaderNetworkAlgo::convert( converted.get(), "shader:" + h.toString(), context, textureCache );
				}
			}
			else
			{
				result = ShaderNetworkAlgo::convert( ShaderNetworkAlgo::convertUSDShaders( network ).get(), "shader:" + h.toString(), context, textureCache );
			}
			shaderCache[h] = result;
			return result;
		}

		rdl2::SceneObject *m_surface = nullptr;
		ConstShaderNetworkPtr m_mtlxSurface;
		mutable rdl2::SceneObject *m_curvesSurface = nullptr;
		mutable bool m_curvesSurfaceConverted = false;
		rdl2::SceneObject *m_displacement = nullptr;
		ConstShaderNetworkPtr m_volume;
		bool m_mtlxVolume = false;
		ConstShaderNetworkPtr m_lightShader;
		ConstShaderNetworkPtr m_lightFilterShader;
		M44f m_lightCorrection;
		bool m_lightMuted = false;
		bool m_lightCastsShadows = true;
		rdl2::Int m_sideType = -1;
		bool m_automaticInstancing = true;
		vector<std::pair<string, ConstDataPtr>> m_geometryAttributes;
		GeometryAlgo::UserAttributes m_userAttributes;
		ConstCompoundObjectPtr m_source;

};

IE_CORE_DECLAREPTR( MoonRayAttributes )

} // namespace

//////////////////////////////////////////////////////////////////////////
// MoonRayRenderer
//////////////////////////////////////////////////////////////////////////

namespace
{

//////////////////////////////////////////////////////////////////////////
// InteractiveSession
//////////////////////////////////////////////////////////////////////////

// Interactive renders shown in Gaffer (the Viewer or the Catalogue) run in a
// separate process, which receives the scene and then its edits, and sends
// back progressive frames. This passes the frames on to
// `IECoreImage::DisplayDriver`s for the `ieDisplay` outputs. Derived classes
// run the process.
class InteractiveSession
{

	public :

		struct Settings
		{
			string execMode;
			int threads = 0;
			bool depth = false;
			bool operator==( const Settings &other ) const
			{
				return execMode == other.execMode && threads == other.threads && depth == other.depth;
			}
		};

		virtual ~InteractiveSession()
		{
		}

		const Settings &settings() const
		{
			return m_settings;
		}

		using Outputs = std::map<InternedString, ConstOutputPtr>;

		// The `ieDisplay` outputs to send the frames to.
		void outputs( const Outputs &outputs )
		{
			{
				std::lock_guard<std::mutex> lock( m_outputsMutex );
				if( outputs.size() == m_outputs.size() && std::equal(
					outputs.begin(), outputs.end(), m_outputs.begin(),
					[] ( const auto &a, const auto &b ) { return a.first == b.first && a.second->isEqualTo( b.second.get() ); }
				) )
				{
					return;
				}
				m_outputs = outputs;
				m_outputsChanged = true;
			}
			outputsChanged();
		}

		// Denoises the beauty displayed, with the guides the scene's
		// RenderOutputs mark as denoiser inputs.
		virtual void denoise( const DenoiseSettings &denoise ) = 0;

		// Gives the displayed beauty an alpha of 1 (see `g_backgroundOptionName`).
		void opaque( bool opaque )
		{
			m_opaque = opaque;
		}

		// Sends the whole scene the first time, then what changed.
		virtual void update( rdl2::SceneContext &context ) = 0;

		// False if the process has ended by itself.
		virtual bool running() const
		{
			return true;
		}

	protected :

		InteractiveSession( const Settings &settings, const IECore::MessageHandlerPtr &messageHandler )
			:	m_settings( settings ), m_messageHandler( messageHandler )
		{
		}

		// Called on the display thread, for the latest frame. Images are from
		// the top row down. `beauty()` returns false if there is no frame yet.
		virtual bool beauty( std::vector<float> &rgba, unsigned &width, unsigned &height ) = 0;
		virtual bool depth( std::vector<float> &depth, unsigned &width, unsigned &height ) = 0;
		// Returns the number of channels, or 0 or less if there is no such output.
		virtual int renderOutput( const string &name, std::vector<float> &data, unsigned &width, unsigned &height ) = 0;

		// Called when `outputs()` changes them.
		virtual void outputsChanged()
		{
		}

		// Derived classes must call `startDisplay()` when they can provide
		// frames, and `stopDisplay()` first in their destructor.
		void startDisplay()
		{
			m_displayThread = std::thread( [this] { displayLoop(); } );
		}

		void stopDisplay()
		{
			m_stopDisplay = true;
			if( m_displayThread.joinable() )
			{
				m_displayThread.join();
			}
		}

		bool displayStopping() const
		{
			return m_stopDisplay;
		}

		void frameReceived()
		{
			m_frames++;
		}

		// The names of the RenderOutputs the outputs are displayed from.
		std::set<string> displayRenderOutputs()
		{
			std::lock_guard<std::mutex> lock( m_outputsMutex );
			std::set<string> result;
			for( const auto &[name, output] : m_outputs )
			{
				const OutputAlgo::AOV aov = OutputAlgo::parse( name, output.get() );
				if( aov.kind == OutputAlgo::AOV::Kind::RenderOutput && !aov.cryptomatte )
				{
					result.insert( displayRenderOutputName( name ) );
				}
			}
			return result;
		}

		struct Driver
		{
			IECoreImage::DisplayDriverPtr driver;
			bool depth = false;
			bool alpha = false;
			// For AOVs : the RenderOutput sending them, and their channels.
			string renderOutput;
			int numChannels = 0;
			// Gaffer's object IDs, rendered as numbers and sent as `uint32_t` bits.
			bool id = false;
			std::vector<float> data;
			bool haveData = false;
		};

		void displayLoop()
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			int displayedFrames = 0;
			std::vector<float> rgba;
			std::vector<float> depth;
			while( !m_stopDisplay )
			{
				std::this_thread::sleep_for( std::chrono::milliseconds( 40 ) );
				const int frames = m_frames;
				bool outputsChanged;
				{
					std::lock_guard<std::mutex> lock( m_outputsMutex );
					outputsChanged = m_outputsChanged;
				}
				if( frames == displayedFrames && !outputsChanged )
				{
					continue;
				}

				unsigned width = 0, height = 0;
				bool haveDepth = false;
				if( !beauty( rgba, width, height ) )
				{
					continue;
				}
				if( m_settings.depth )
				{
					unsigned w, h;
					haveDepth = this->depth( depth, w, h ) && w == width && h == height;
				}
				displayedFrames = frames;
				if( !width || !height || rgba.size() < (size_t)width * height * 4 )
				{
					continue;
				}
				if( m_opaque )
				{
					for( size_t i = 3, n = (size_t)width * height * 4; i < n; i += 4 )
					{
						rgba[i] = 1.0f;
					}
				}

				if( outputsChanged || V2i( width, height ) != m_driverSize )
				{
					createDrivers( width, height );
				}

				// AOVs, for the drivers just created too.
				for( auto &d : m_drivers )
				{
					if( d.renderOutput.empty() )
					{
						continue;
					}
					unsigned w = 0, h = 0;
					const int numChannels = renderOutput( d.renderOutput, d.data, w, h );
					// A closest filter adds the depth as a last channel.
					d.haveData = numChannels >= d.numChannels && w == width && h == height;
					if( d.haveData && numChannels != d.numChannels )
					{
						const size_t n = (size_t)w * h;
						for( size_t i = 0; i < n; ++i )
						{
							for( int c = 0; c < d.numChannels; ++c )
							{
								d.data[i*d.numChannels+c] = d.data[i*numChannels+c];
							}
						}
						d.data.resize( n * d.numChannels );
					}
					if( d.haveData && d.id )
					{
						for( auto &v : d.data )
						{
							// Pixels with nothing in them are infinite (closest filter).
							const uint32_t id = v > 0.0f && v < 4294967040.0f ? static_cast<uint32_t>( v + 0.5f ) : 0;
							std::memcpy( &v, &id, sizeof( id ) );
						}
					}
				}

				const Box2i box( V2i( 0 ), V2i( width - 1, height - 1 ) );
				for( auto &d : m_drivers )
				{
					try
					{
						if( !d.renderOutput.empty() )
						{
							if( d.haveData )
							{
								d.driver->imageData( box, d.data.data(), d.data.size() );
							}
						}
						else if( d.depth )
						{
							if( haveDepth )
							{
								d.driver->imageData( box, depth.data(), depth.size() );
							}
						}
						else if( d.alpha )
						{
							d.driver->imageData( box, rgba.data(), rgba.size() );
						}
						else
						{
							std::vector<float> rgb( (size_t)width * height * 3 );
							for( size_t i = 0, n = (size_t)width * height; i < n; ++i )
							{
								rgb[i*3] = rgba[i*4]; rgb[i*3+1] = rgba[i*4+1]; rgb[i*3+2] = rgba[i*4+2];
							}
							d.driver->imageData( box, rgb.data(), rgb.size() );
						}
					}
					catch( const std::exception &e )
					{
						msg( Msg::Error, g_context, fmt::format( "Display driver : {}", e.what() ) );
					}
				}
			}
		}

		// Called on the display thread.
		void createDrivers( unsigned width, unsigned height )
		{
			closeDrivers();
			Outputs outputs;
			{
				std::lock_guard<std::mutex> lock( m_outputsMutex );
				outputs = m_outputs;
				m_outputsChanged = false;
			}

			const Box2i window( V2i( 0 ), V2i( width - 1, height - 1 ) );
			for( const auto &[name, output] : outputs )
			{
				const string &data = output->getData();
				const OutputAlgo::AOV aov = OutputAlgo::parse( name, output.get() );
				Driver d;
				vector<string> channels;
				switch( aov.kind )
				{
					case OutputAlgo::AOV::Kind::Beauty :
						channels = aov.alpha ? vector<string>{ "R", "G", "B", "A" } : vector<string>{ "R", "G", "B" };
						d.alpha = aov.alpha;
						break;
					case OutputAlgo::AOV::Kind::Depth :
						channels = { "Z" };
						d.depth = true;
						break;
					case OutputAlgo::AOV::Kind::RenderOutput : {
						if( aov.cryptomatte )
						{
							msg( Msg::Warning, g_context, fmt::format( "Output \"{}\" : Cryptomatte is only supported in batch renders", name.string() ) );
							continue;
						}
						d.renderOutput = displayRenderOutputName( name );
						d.numChannels = aov.numChannels;
						d.id = aov.id;
						static const char *suffixes[] = { ".R", ".G", ".B", ".A" };
						for( int c = 0; c < aov.numChannels; ++c )
						{
							channels.push_back( aov.numChannels == 1 ? aov.layerName : aov.layerName + suffixes[c] );
						}
						break;
					}
					case OutputAlgo::AOV::Kind::Unsupported :
						msg(
							startsWith( name.string(), "__" ) ? Msg::Debug : Msg::Warning, g_context,
							fmt::format( "Output \"{}\" : data \"{}\" is not supported", name.string(), data )
						);
						continue;
				}

				CompoundDataPtr parameters = output->parametersData()->copy();
				const StringData *driverType = parameters->member<StringData>( "driverType" );
				try
				{
					d.driver = IECoreImage::DisplayDriver::create(
						driverType ? driverType->readable() : "ClientDisplayDriver",
						window, window, channels, parameters
					);
					m_drivers.push_back( d );
				}
				catch( const std::exception &e )
				{
					msg( Msg::Error, g_context, fmt::format( "Output \"{}\" : {}", name.string(), e.what() ) );
				}
			}
			m_driverSize = V2i( width, height );
		}

		// Called on the display thread, and by destructors once it has stopped.
		void closeDrivers()
		{
			for( auto &d : m_drivers )
			{
				try
				{
					d.driver->imageClose();
				}
				catch( const std::exception &e )
				{
					msg( Msg::Error, g_context, fmt::format( "Display driver : {}", e.what() ) );
				}
			}
			m_drivers.clear();
		}

		const Settings m_settings;
		IECore::MessageHandlerPtr m_messageHandler;

	private :

		std::atomic<int> m_frames = 0;

		std::atomic<bool> m_opaque = false;

		std::mutex m_outputsMutex;
		Outputs m_outputs;
		bool m_outputsChanged = false;

		// Used only by the display thread (and the destructor once it has stopped).
		std::vector<Driver> m_drivers;
		V2i m_driverSize = V2i( 0 );
		std::thread m_displayThread;
		std::atomic<bool> m_stopDisplay = false;

};

#if IECOREMOONRAY_ARRAS

//////////////////////////////////////////////////////////////////////////
// ArrasSession
//////////////////////////////////////////////////////////////////////////

// Runs MoonRay's progressive renderer (the `mcrt` computation) in an Arras
// session, which receives the scene and its edits as rdl2 messages.
//
// The session is local : Arras runs `execComp` from the PATH. With MoonRay in
// a container, `GAFFERMOONRAY_ARRAS_PATH` names a directory holding an
// `execComp` that runs the real one in the container.
// Arras' own messages, from the client library in our process : its default
// logger prints them all to the terminal, traces included. This one passes
// them on as messages, to the latest session's handler (Arras logs from its
// own threads too), traces and debug messages as debug.
class ArrasLogger : public arras4::log::Logger
{

	public :

		ArrasLogger()
			:	Logger( "gaffer" )
		{
		}

		static ArrasLogger &instance()
		{
			static ArrasLogger *g_logger = [] {
				auto logger = new ArrasLogger;
				arras4::log::Logger::setDefault( *logger );
				return logger;
			}();
			return *g_logger;
		}

		void setMessageHandler( const IECore::MessageHandlerPtr &handler )
		{
			std::lock_guard<std::mutex> lock( m_mutex );
			m_handler = handler;
		}

		void clearMessageHandler( const IECore::MessageHandler *handler )
		{
			std::lock_guard<std::mutex> lock( m_mutex );
			if( m_handler.get() == handler )
			{
				m_handler = nullptr;
			}
		}

		void logEvent( const arras4::log::LogEvent &event ) override
		{
			log( event.level(), event.message().c_str() );
		}

	protected :

		void log( Level level, const char *message ) override
		{
			const Msg::Level msgLevel =
				level <= LOG_ERROR ? Msg::Error :
				level == LOG_WARN ? Msg::Warning :
				level == LOG_INFO ? Msg::Info : Msg::Debug
			;
			IECore::MessageHandlerPtr handler;
			{
				std::lock_guard<std::mutex> lock( m_mutex );
				handler = m_handler;
			}
			if( handler )
			{
				handler->handle( msgLevel, "Arras", message );
			}
			else
			{
				msg( msgLevel, "Arras", message );
			}
		}

	private :

		std::mutex m_mutex;
		IECore::MessageHandlerPtr m_handler;

};

class ArrasSession : public InteractiveSession
{

	public :

		ArrasSession( const Settings &settings, const IECore::MessageHandlerPtr &messageHandler )
			:	InteractiveSession( settings, messageHandler )
		{
			ArrasLogger::instance().setMessageHandler( m_messageHandler );

			// Messages are sent from two threads : the scene and its edits from
			// ours, credits from Arras' receiving thread. Synchronous sends from
			// both write into the same connection buffer unlocked, which breaks
			// messages once a scene is large enough to still be serialising when
			// a frame arrives ("Not enough data written to fill frame"). Queue
			// them all for Arras' sending thread instead, which also keeps large
			// scenes from blocking us.
			m_sdk.setAsyncSend();
			m_sdk.setMessageHandler( [this] ( const arras4::api::Message &message ) { handleMessage( message ); } );
			m_sdk.setStatusHandler( [this] ( const string &status ) { handleStatus( status ); } );
			m_sdk.setExceptionCallback(
				[this] ( const std::exception &e ) {
					const IECore::MessageHandler::Scope s( m_messageHandler.get() );
					msg( Msg::Error, g_context, fmt::format( "Arras : {}", e.what() ) );
				}
			);

			// The computation's output : execComp inherits our stdout, so the
			// `execComp` wrapper on GAFFERMOONRAY_ARRAS_PATH sends it to this file
			// instead (named in the session's environment), which the log thread
			// passes on as messages. /tmp is shared with the box MoonRay runs in.
			static std::atomic<int> g_logCount( 0 );
			m_logFile = std::filesystem::temp_directory_path() / fmt::format( "gaffermoonray-arras-{}-{}.log", getpid(), g_logCount++ );
			m_logThread = std::thread( [this] { logLoop(); } );

			string error;
			try
			{
				if( m_sdk.createSession( sessionDefinition(), "arras:local" ).empty() )
				{
					error = "Failed to create an Arras session";
				}
				else if( !m_sdk.waitForEngineReady( 120 ) )
				{
					error = "MoonRay's Arras session didn't start";
				}
			}
			catch( ... )
			{
				stopLog();
				throw;
			}
			if( !error.empty() )
			{
				// The log may say why.
				stopLog();
				throw IECore::Exception( error );
			}

			startDisplay();
		}

		~ArrasSession() override
		{
			stopDisplay();
			try
			{
				if( m_sdk.isConnected() )
				{
					m_sdk.shutdownSession();
					m_sdk.waitForDisconnect( 10 );
				}
			}
			catch( const std::exception &e )
			{
				msg( Msg::Warning, g_context, fmt::format( "Arras : {}", e.what() ) );
			}
			{
				std::lock_guard<std::mutex> lock( m_receiverMutex );
				m_receiver.reset();
			}
			closeDrivers();
			stopLog();
			ArrasLogger::instance().clearMessageHandler( m_messageHandler.get() );
		}

		// Denoises the beauty displayed, with the guides the scene's
		// RenderOutputs mark as denoiser inputs.
		void denoise( const DenoiseSettings &denoise ) override
		{
			using Fb = mcrt_dataio::ClientReceiverFb;
			std::lock_guard<std::mutex> lock( m_receiverMutex );
			if( !m_receiver )
			{
				return;
			}
			// The client has OptiX and OIDN, which picks its best device.
			m_receiver->setDenoiseEngine( denoise.engine == "optix" ? Fb::DenoiseEngine::OPTIX : Fb::DenoiseEngine::OPEN_IMAGE_DENOISE );
			Fb::DenoiseMode mode = Fb::DenoiseMode::DISABLE;
			if( denoise.enabled )
			{
				mode =
					denoise.albedo && denoise.normal ? Fb::DenoiseMode::ENABLE_W_ALBEDO_NORMAL :
					denoise.albedo ? Fb::DenoiseMode::ENABLE_W_ALBEDO :
					denoise.normal ? Fb::DenoiseMode::ENABLE_W_NORMAL :
					Fb::DenoiseMode::ENABLE
				;
			}
			if( mode != m_receiver->getBeautyDenoiseMode() || denoise.engine != m_denoiseEngine )
			{
				m_denoiseErrorReported = false;
			}
			m_denoiseEngine = denoise.engine;
			m_receiver->setBeautyDenoiseMode( mode );
		}

		// Sends the whole scene the first time, then what changed.
		void update( rdl2::SceneContext &context ) override
		{
			rdl2::BinaryWriter writer( context );
			writer.setDeltaEncoding( m_sceneSent );
			auto message = std::make_shared<mcrt::RDLMessage>();
			writer.toBytes( message->mManifest, message->mPayload );
			if( m_sceneSent && message->mPayload.empty() )
			{
				// An empty message would restart the render.
				return;
			}
			message->mForceReload = false;
			message->mSyncId = ++m_syncId;
			m_sdk.sendMessage( message );
			m_sceneSent = true;
		}

	protected :

		bool beauty( std::vector<float> &rgba, unsigned &width, unsigned &height ) override
		{
			std::lock_guard<std::mutex> lock( m_receiverMutex );
			if( !m_receiver || m_receiver->getProgress() < 0 )
			{
				return false;
			}
			if( !m_receiver->getBeautyMTSafe( rgba, width, height, /* top2bottom = */ true ) && !m_denoiseErrorReported )
			{
				// The denoiser failed, and the client shows the beauty as it is.
				msg( Msg::Warning, g_context, fmt::format( "Denoising : {}", m_receiver->getErrorMsg() ) );
				m_denoiseErrorReported = true;
			}
			return true;
		}

		bool depth( std::vector<float> &depth, unsigned &width, unsigned &height ) override
		{
			std::lock_guard<std::mutex> lock( m_receiverMutex );
			return m_receiver && m_receiver->getPixelInfoStatus() && m_receiver->getPixelInfoMTSafe( depth, width, height, /* top2bottom = */ true );
		}

		int renderOutput( const string &name, std::vector<float> &data, unsigned &width, unsigned &height ) override
		{
			std::lock_guard<std::mutex> lock( m_receiverMutex );
			return m_receiver ? m_receiver->getRenderOutputMTSafe( name, data, width, height, /* top2bottom = */ true ) : 0;
		}

	private :

		// Passes each line written to `m_logFile` on as a message, until
		// `stopLog()`, which reads what is left first.
		void logLoop()
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			int fd = -1;
			string pending;
			char buffer[4096];
			while( true )
			{
				const bool stopping = m_stopLog;
				if( fd < 0 )
				{
					fd = ::open( m_logFile.c_str(), O_RDONLY | O_CLOEXEC );
				}
				bool read = false;
				if( fd >= 0 )
				{
					ssize_t n;
					while( ( n = ::read( fd, buffer, sizeof( buffer ) ) ) > 0 )
					{
						read = true;
						pending.append( buffer, n );
						size_t start = 0, end;
						while( ( end = pending.find( '\n', start ) ) != string::npos )
						{
							moonrayMessage( pending.substr( start, end - start ), "" );
							start = end + 1;
						}
						pending.erase( 0, start );
					}
				}
				if( stopping )
				{
					break;
				}
				if( !read )
				{
					std::this_thread::sleep_for( std::chrono::milliseconds( 100 ) );
				}
			}
			if( !pending.empty() )
			{
				moonrayMessage( pending, "" );
			}
			if( fd >= 0 )
			{
				::close( fd );
			}
		}

		void stopLog()
		{
			m_stopLog = true;
			if( m_logThread.joinable() )
			{
				m_logThread.join();
			}
			std::error_code ec;
			std::filesystem::remove( m_logFile, ec );
		}

		arras4::client::SessionDefinition sessionDefinition() const
		{
			arras4::api::Object environment( Json::objectValue );
			for( char **e = environ; *e; ++e )
			{
				const string s( *e );
				const size_t i = s.find( '=' );
				if( i != string::npos )
				{
					environment[s.substr( 0, i )] = s.substr( i + 1 );
				}
			}
			environment["GAFFERMOONRAY_ARRAS_LOG"] = m_logFile.string();
			if( const char *p = getenv( "GAFFERMOONRAY_ARRAS_PATH" ) )
			{
				if( *p )
				{
					const string path = environment["PATH"].asString();
					environment["PATH"] = path.empty() ? string( p ) : string( p ) + ":" + path;
				}
			}

			arras4::api::Object resources( Json::objectValue );
			resources["minCores"] = 1.0;
			resources["memoryMB"] = 16384.0;
			if( m_settings.threads > 0 )
			{
				resources["cores"] = m_settings.threads;
			}
			else
			{
				resources["maxCores"] = "*";
			}

			arras4::api::Object requirements( Json::objectValue );
			requirements["computationAPI"] = "4.x";
			requirements["packaging_system"] = "none";
			requirements["resources"] = resources;

			arras4::api::Object accept( Json::arrayValue );
			for( const char *m : { "RDLMessage", "GenericMessage", "ViewportMessage", "JSONMessage", "CreditUpdate" } )
			{
				accept.append( m );
			}

			arras4::api::Object mcrt( Json::objectValue );
			mcrt["dso"] = "libcomputation_progmcrt.so";
			mcrt["entry"] = "yes";
			mcrt["fps"] = 12;
			mcrt["imageEncoding"] = 3;
			mcrt["initialCredit"] = 2;
			mcrt["machineId"] = 0;
			mcrt["enableDepthBuffer"] = m_settings.depth;
			if( !m_settings.execMode.empty() )
			{
				mcrt["exec_mode"] = m_settings.execMode;
			}
			mcrt["requirements"] = requirements;
			mcrt["environment"] = environment;
			mcrt["messages"]["(client)"]["accept"] = accept;

			arras4::api::Object definition( Json::objectValue );
			definition["name"] = "gaffermoonray";
			definition["computations"]["(client)"]["messages"]["mcrt"] = "*";
			definition["computations"]["mcrt"] = mcrt;
			return arras4::client::SessionDefinition( definition );
		}

		// Called on Arras' thread.
		void handleMessage( const arras4::api::Message &message )
		{
			if( message.classId() != mcrt::ProgressiveFrame::ID )
			{
				return;
			}
			{
				std::lock_guard<std::mutex> lock( m_receiverMutex );
				if( !m_receiver )
				{
					return;
				}
				m_receiver->decodeProgressiveFrame( *message.contentAs<mcrt::ProgressiveFrame>(), true, [] () {} );
			}
			frameReceived();
			if( displayStopping() )
			{
				// Shutting down.
				return;
			}

			// MoonRay sends a frame for each credit.
			auto credit = std::make_shared<mcrt::CreditUpdate>();
			credit->value() = 1;
			try
			{
				m_sdk.sendMessage( credit );
			}
			catch( const std::exception &e )
			{
				const IECore::MessageHandler::Scope s( m_messageHandler.get() );
				msg( Msg::Warning, g_context, fmt::format( "Arras : {}", e.what() ) );
			}
		}

		// Called on Arras' thread.
		void handleStatus( const string &status )
		{
			arras4::api::Object root;
			try
			{
				arras4::api::stringToObject( status, root );
			}
			catch( ... )
			{
				return;
			}
			if( !root.isObject() )
			{
				return;
			}
			const arras4::api::Object &execStatus = root["execStatus"];
			if( execStatus.isString() && execStatus.asString() == "stopped" )
			{
				const IECore::MessageHandler::Scope s( m_messageHandler.get() );
				const arras4::api::Object &reason = root["execStoppedReason"];
				msg(
					displayStopping() ? Msg::Debug : Msg::Error, g_context,
					fmt::format( "MoonRay's Arras session stopped{}", reason.isString() ? " : " + reason.asString() : "" )
				);
			}
		}

		// The computation's log (see the constructor).
		std::filesystem::path m_logFile;
		std::thread m_logThread;
		std::atomic<bool> m_stopLog = false;

		bool m_sceneSent = false;
		int m_syncId = 0;

		std::mutex m_receiverMutex;
		std::unique_ptr<mcrt_dataio::ClientReceiverFb> m_receiver = std::make_unique<mcrt_dataio::ClientReceiverFb>();
		string m_denoiseEngine;
		bool m_denoiseErrorReported = false;

		// Last, so it is destroyed first : its threads call the handlers.
		arras4::sdk::SDK m_sdk;

};

#endif // IECOREMOONRAY_ARRAS

#ifdef _WIN32

//////////////////////////////////////////////////////////////////////////
// LiveSession
//////////////////////////////////////////////////////////////////////////

// Runs `moonray_live`, which is beside the `moonray` that renders to files. We
// write the scene and its edits to its standard input, and read the frames we
// ask for from its standard output. The messages are described in its source
// (`cmd/raas_cmd/moonray_live` in the MoonRay fork).
class LiveSession : public InteractiveSession
{

	public :

		LiveSession( const Settings &settings, const IECore::MessageHandlerPtr &messageHandler )
			:	InteractiveSession( settings, messageHandler ), m_process( commandLine( settings ), { { "OCIO", "" }, { "PYTHONPATH", "" }, { "PYTHONHOME", "" } } )
		{
			m_messageThread = std::thread( [this] { messageLoop(); } );
			m_frameThread = std::thread( [this] { frameLoop(); } );
			startDisplay();
		}

		~LiveSession() override
		{
			stopDisplay();
			// Its threads end when the process does.
			m_process.stop();
			m_frameThread.join();
			m_messageThread.join();
			closeDrivers();
		}

		void denoise( const DenoiseSettings &denoise ) override
		{
			// `moonray_live`'s numbers for the denoisers. Sent by `update()`.
			static const std::map<string, uint32_t> g_denoisers = { { "optix", 1 }, { "oidn", 2 }, { "oidnCPU", 3 }, { "oidnCUDA", 4 } };
			auto it = g_denoisers.find( denoise.engine );
			m_denoise = !denoise.enabled ? 0 : it != g_denoisers.end() ? it->second : 2;
		}

		void update( rdl2::SceneContext &context ) override
		{
			rdl2::BinaryWriter writer( context );
			writer.setDeltaEncoding( m_sceneSent );
			string manifest, payload;
			writer.toBytes( manifest, payload );
			if( m_sceneSent && payload.empty() && m_denoise == m_denoiseSent )
			{
				return;
			}
			const SceneHeader scene = { ++m_syncId, m_denoise, manifest.size() };
			m_denoiseSent = m_denoise;
			const MessageHeader header = { g_magic, g_sceneMessage, sizeof( scene ) + manifest.size() + payload.size() };
			{
				std::lock_guard<std::mutex> lock( m_writeMutex );
				m_process.write( &header, sizeof( header ) ) &&
				m_process.write( &scene, sizeof( scene ) ) &&
				m_process.write( manifest.data(), manifest.size() ) &&
				m_process.write( payload.data(), payload.size() );
			}
			m_sceneSent = true;
		}

		bool running() const override
		{
			return m_running;
		}

	protected :

		bool beauty( std::vector<float> &rgba, unsigned &width, unsigned &height ) override
		{
			return buffer( "", rgba, width, height ) == 4;
		}

		bool depth( std::vector<float> &depth, unsigned &width, unsigned &height ) override
		{
			return buffer( "depth", depth, width, height ) == 1;
		}

		int renderOutput( const string &name, std::vector<float> &data, unsigned &width, unsigned &height ) override
		{
			return buffer( name, data, width, height );
		}

		void outputsChanged() override
		{
			// Even if the image hasn't changed.
			requestFrame( g_requestForce );
		}

	private :

		static constexpr uint32_t g_magic = 0x4c584d47;
		static constexpr uint32_t g_sceneMessage = 1;
		static constexpr uint32_t g_requestMessage = 2;
		static constexpr uint32_t g_frameMessage = 3;
		static constexpr uint32_t g_requestDepth = 1;
		static constexpr uint32_t g_requestForce = 2;

		struct MessageHeader
		{
			uint32_t magic;
			uint32_t type;
			uint64_t size;
		};

		struct SceneHeader
		{
			uint32_t syncId;
			uint32_t denoise;
			uint64_t manifestSize;
		};

		struct FrameHeader
		{
			uint32_t syncId;
			uint32_t width;
			uint32_t height;
			float progress;
			uint32_t complete;
			uint32_t numBuffers;
		};

		struct BufferHeader
		{
			uint32_t nameSize;
			uint32_t numChannels;
		};

		struct Buffer
		{
			int numChannels = 0;
			std::vector<float> data;
		};

		struct Frame
		{
			unsigned width = 0;
			unsigned height = 0;
			std::map<string, Buffer> buffers;
		};

		static string commandLine( const Settings &settings )
		{
			std::filesystem::path path;
			if( const char *moonray = getenv( "GAFFERMOONRAY_MOONRAY" ) )
			{
				path = moonray;
			}
			path.replace_filename( "moonray_live.exe" );
			if( path.has_parent_path() && !std::filesystem::exists( path ) )
			{
				throw IECore::Exception( fmt::format( "Interactive renders need \"{}\", which this MoonRay doesn't have", path.string() ) );
			}
			string result = shellQuote( path.string() );
			if( !settings.execMode.empty() )
			{
				result += " -exec_mode " + shellQuote( settings.execMode );
			}
			if( settings.threads > 0 )
			{
				result += fmt::format( " -threads {}", settings.threads );
			}
			if( settings.depth )
			{
				result += " -depth";
			}
			return result;
		}

		void requestFrame( uint32_t flags = 0 )
		{
			// Held for the names too : an older list mustn't be sent after a newer one.
			std::lock_guard<std::mutex> lock( m_writeMutex );
			string names;
			for( const auto &name : displayRenderOutputs() )
			{
				names += name + "\n";
			}
			if( m_settings.depth )
			{
				flags |= g_requestDepth;
			}
			const MessageHeader header = { g_magic, g_requestMessage, sizeof( flags ) + names.size() };
			m_process.write( &header, sizeof( header ) ) && m_process.write( &flags, sizeof( flags ) ) && m_process.write( names.data(), names.size() );
		}

		int buffer( const string &name, std::vector<float> &data, unsigned &width, unsigned &height )
		{
			std::shared_ptr<const Frame> frame;
			{
				std::lock_guard<std::mutex> lock( m_frameMutex );
				frame = m_frame;
			}
			if( !frame )
			{
				return 0;
			}
			auto it = frame->buffers.find( name );
			if( it == frame->buffers.end() )
			{
				return 0;
			}
			data = it->second.data;
			width = frame->width;
			height = frame->height;
			return it->second.numChannels;
		}

		std::shared_ptr<const Frame> readFrame()
		{
			MessageHeader header;
			FrameHeader frameHeader;
			if( !m_process.read( &header, sizeof( header ) ) )
			{
				return nullptr;
			}
			if( header.magic != g_magic || header.type != g_frameMessage )
			{
				throw IECore::Exception( "Unexpected data from moonray_live" );
			}
			if( !m_process.read( &frameHeader, sizeof( frameHeader ) ) )
			{
				return nullptr;
			}
			auto result = std::make_shared<Frame>();
			result->width = frameHeader.width;
			result->height = frameHeader.height;
			for( uint32_t i = 0; i < frameHeader.numBuffers; ++i )
			{
				BufferHeader bufferHeader;
				if( !m_process.read( &bufferHeader, sizeof( bufferHeader ) ) )
				{
					return nullptr;
				}
				string name( bufferHeader.nameSize, '\0' );
				Buffer buffer;
				buffer.numChannels = bufferHeader.numChannels;
				buffer.data.resize( (size_t)result->width * result->height * bufferHeader.numChannels );
				if( !m_process.read( name.data(), name.size() ) || !m_process.read( buffer.data.data(), buffer.data.size() * sizeof( float ) ) )
				{
					return nullptr;
				}
				result->buffers[name] = std::move( buffer );
			}
			return result;
		}

		void frameLoop()
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			try
			{
				requestFrame();
				while( auto frame = readFrame() )
				{
					{
						std::lock_guard<std::mutex> lock( m_frameMutex );
						m_frame = frame;
					}
					frameReceived();
					requestFrame();
				}
			}
			catch( const std::exception &e )
			{
				msg( Msg::Error, g_context, e.what() );
				m_process.stop();
			}
			if( !displayStopping() )
			{
				msg( Msg::Error, g_context, "MoonRay's live render " + WindowsProcess::describeExitCode( m_process.exitCode() ) );
			}
			m_running = false;
		}

		void messageLoop()
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			m_process.readMessages( [] ( const string &line ) { moonrayMessage( line, "" ); } );
		}

		WindowsProcess::Process m_process;
		std::atomic<bool> m_running = true;
		bool m_sceneSent = false;
		uint32_t m_denoise = 0;
		uint32_t m_denoiseSent = 0;
		uint32_t m_syncId = 0;

		// We send the scene, and `m_frameThread` the requests.
		std::mutex m_writeMutex;

		std::mutex m_frameMutex;
		std::shared_ptr<const Frame> m_frame;

		std::thread m_messageThread;
		std::thread m_frameThread;

};

#endif // _WIN32

class MoonRayRenderer;

// State shared by a geometry or light and the renderer. Objects outlive their
// ObjectInterface in batch renders, so the renderer owns this. In interactive
// renders, destroying the ObjectInterface removes the object from the scene :
// rdl2 can't delete objects from a running render, so it is left out of the
// sets and layer instead.
// Geometry shared by instances : objects with the same geometry and the same
// attributes. MoonRay generates a geometry referenced by an instancer in
// object space and doesn't render it itself.
// An object's light links : the lights that illuminate it and the lights
// it casts shadows from. Unlinked means all lights.
struct LightLinks
{
	bool lightsLinked = false;
	vector<rdl2::Light *> lights;
	bool shadowsLinked = false;
	vector<rdl2::Light *> shadowedLights;

	bool operator==( const LightLinks &other ) const
	{
		return
			lightsLinked == other.lightsLinked && lights == other.lights &&
			shadowsLinked == other.shadowsLinked && shadowedLights == other.shadowedLights
		;
	}

	bool linked() const
	{
		return lightsLinked || shadowsLinked;
	}

	void hash( IECore::MurmurHash &h ) const
	{
		for( const auto &[isLinked, linkedLights] : { std::pair( lightsLinked, &lights ), std::pair( shadowsLinked, &shadowedLights ) } )
		{
			h.append( isLinked );
			if( isLinked )
			{
				h.append( (uint64_t)linkedLights->size() );
				for( rdl2::Light *light : *linkedLights )
				{
					h.append( light->getName() );
				}
			}
		}
	}
};

struct InstancePrototype
{
	rdl2::Geometry *geometry = nullptr;
	ConstMoonRayAttributesPtr attributes;
	bool curves = false;
	// MoonRay instances take their prototype's light set and shadow set, so
	// differently linked objects need prototypes of their own.
	LightLinks links;
	// Kept so the prototype can be made again for other links. Batch renders
	// drop it once the scene is built.
	IECore::ConstObjectPtr object;
	// The entries that instance it. At zero, it is left out of the scene.
	size_t users = 0;
};

struct GeometryEntry
{
	// The object's own geometry, or the RdlInstancerGeometry instancing
	// `prototype`.
	rdl2::Geometry *geometry = nullptr;
	InstancePrototype *prototype = nullptr;
	// The prototypes of a point instancer, which `geometry` instances.
	std::vector<InstancePrototype *> pointPrototypes;
	// The attributes of each of `pointPrototypes`, for their `user:` attributes,
	// which their instances carry.
	std::vector<ConstMoonRayAttributesPtr> pointPrototypeAttributes;
	// A mesh, curves or points, which are instanced unless the attributes
	// turn automatic instancing off.
	bool instanceable = false;
	ConstMoonRayAttributesPtr attributes;
	// Curves get their own variant of MaterialX surfaces.
	bool curves = false;
	// A VdbGeometry, with these grids, takes a volume shader.
	bool volume = false;
	std::vector<std::string> volumeGrids;
	LightLinks links;
	bool removed = false;
};

struct LightEntry
{
	rdl2::Light *light = nullptr;
	bool removed = false;
	// USD's `shadow:enable` : off puts the light in every geometry's ShadowSet.
	bool castsShadows = true;
	// The shader the light was made from, so that edits can reset the
	// parameters an edit removes.
	ConstShaderNetworkPtr network;
	bool muted = false;
};

class MoonRayObject : public Renderer::ObjectInterface
{

	public :

		MoonRayObject( MoonRayRenderer *renderer, rdl2::SceneObject *object, GeometryEntry *entry, LightEntry *lightEntry = nullptr, const M44f &correction = M44f() )
			:	m_renderer( renderer ), m_object( object ), m_entry( entry ), m_lightEntry( lightEntry ), m_correction( correction )
		{
		}

		static MoonRayObject *lightFilter( MoonRayRenderer *renderer, rdl2::LightFilter *filter, const ShaderNetwork *network )
		{
			MoonRayObject *result = new MoonRayObject( renderer, filter, nullptr );
			result->m_lightFilter = filter;
			result->m_lightFilterNetwork = network;
			return result;
		}

		~MoonRayObject() override;

		void transform( const Renderer::TransformSamples &samples, const Renderer::SampleTimes &times ) override;
		bool attributes( const Renderer::AttributesInterface *attributes ) override;

		void link( const IECore::InternedString &type, const Renderer::ConstObjectSetPtr &objects ) override;

		// The light, for light links.
		rdl2::Light *light() const
		{
			return m_lightEntry ? m_lightEntry->light : nullptr;
		}

		rdl2::LightFilter *lightFilter() const
		{
			return m_lightFilter;
		}

		void assignID( uint32_t id ) override;
		void assignInstanceID( uint32_t id ) override;

	private :

		bool lightAttributes( const MoonRayAttributes *attributes );
		bool lightFilterAttributes( const MoonRayAttributes *attributes );

		MoonRayRenderer *m_renderer;
		rdl2::SceneObject *m_object;
		GeometryEntry *m_entry;
		LightEntry *m_lightEntry;
		/// Applied before the transform.
		M44f m_correction;
		rdl2::LightFilter *m_lightFilter = nullptr;
		ConstShaderNetworkPtr m_lightFilterNetwork;

};


//////////////////////////////////////////////////////////////////////////
// Procedurals (Gaffer's capsules : encapsulated Instancers and Encapsulate
// nodes). MoonRay has no procedurals that run Gaffer, so they are expanded
// into the renderer : `Procedural::render()` outputs their contents to a
// CapsuleRenderer, which passes them on named `<capsule>/<path>`, with the
// capsule's attributes under their own and the capsule's transform over
// theirs. Their geometry is shared as automatic instancing shares any.
//////////////////////////////////////////////////////////////////////////

class CapsuleChild;
IE_CORE_DECLAREPTR( CapsuleChild )

// What a capsule's contents share : its transform, attributes and contents.
struct CapsuleState
{
	std::mutex mutex;
	// The capsule's transform at shutter open and close.
	M44f transform[2];
	bool moving = false;
	Renderer::SampleTimes times;
	ConstCompoundObjectPtr attributes;
	std::vector<CapsuleChildPtr> children;
};

class CapsuleChild : public Renderer::ObjectInterface
{

	public :

		CapsuleChild( Renderer::ObjectInterfacePtr object, CapsuleState *state )
			:	m_object( std::move( object ) ), m_state( state )
		{
			m_local[0] = m_local[1] = M44f();
		}

		using Renderer::ObjectInterface::transform;

		void transform( const Renderer::TransformSamples &samples, const Renderer::SampleTimes &times ) override
		{
			m_local[0] = samples.front();
			m_local[1] = samples.back();
			m_moving = samples.size() > 1;
			m_times = times;
			apply();
		}

		bool attributes( const Renderer::AttributesInterface *attributes ) override
		{
			// Edits within a capsule come as a new capsule.
			return false;
		}

		void link( const IECore::InternedString &type, const Renderer::ConstObjectSetPtr &objects ) override
		{
			m_object->link( type, objects );
		}

		void assignID( uint32_t id ) override
		{
			m_object->assignID( id );
		}

		void assignInstanceID( uint32_t id ) override
		{
			m_object->assignInstanceID( id );
		}

		// Composes the capsule's transform over the child's own.
		void apply()
		{
			const M44f begin = m_local[0] * m_state->transform[0];
			const M44f end = m_local[1] * m_state->transform[1];
			if( ( m_moving || m_state->moving ) && begin != end )
			{
				Renderer::SampleTimes times = m_times.size() > 1 ? m_times : m_state->times;
				if( times.size() < 2 )
				{
					times = { 0.0f, 1.0f };
				}
				m_object->transform( { begin, end }, { times.front(), times.back() } );
			}
			else
			{
				m_object->transform( begin );
			}
		}

	private :

		Renderer::ObjectInterfacePtr m_object;
		CapsuleState *m_state;
		M44f m_local[2];
		bool m_moving = false;
		Renderer::SampleTimes m_times;

};

class CapsuleRenderer final : public IECoreScenePreview::Renderer
{

	public :

		CapsuleRenderer( IECoreScenePreview::Renderer *renderer, const std::string &name, CapsuleState *state )
			:	m_renderer( renderer ), m_name( name ), m_state( state )
		{
		}

		IECore::InternedString name() const override { return m_renderer->name(); }
		void option( const IECore::InternedString &name, const IECore::Object *value ) override {}
		void output( const IECore::InternedString &name, const IECoreScene::Output *output ) override {}

		// The contents' attributes over the capsule's.
		AttributesInterfacePtr attributes( const IECore::CompoundObject *attributes ) override
		{
			CompoundObjectPtr merged = new CompoundObject;
			if( m_state->attributes )
			{
				merged->members() = m_state->attributes->members();
			}
			for( const auto &[name, value] : attributes->members() )
			{
				merged->members()[name] = value;
			}
			return m_renderer->attributes( merged.get() );
		}

		ObjectInterfacePtr camera( const std::string &name, const CameraSamples &samples, const SampleTimes &times, const AttributesInterface *attributes ) override
		{
			return nullptr;
		}

		ObjectInterfacePtr light( const std::string &name, const ObjectSamples &samples, const SampleTimes &times, const AttributesInterface *attributes ) override
		{
			IECore::msg( IECore::Msg::Warning, "IECoreMoonRay::Renderer", fmt::format( "\"{}\" : lights in capsules are not rendered", m_name + name ) );
			return nullptr;
		}

		ObjectInterfacePtr lightFilter( const std::string &name, const ObjectSamples &samples, const SampleTimes &times, const AttributesInterface *attributes ) override
		{
			return nullptr;
		}

		ObjectInterfacePtr object( const std::string &name, const ObjectSamples &samples, const SampleTimes &times, const AttributesInterface *attributes ) override
		{
			return child( m_renderer->object( childName( name ), samples, times, attributes ) );
		}

		ObjectInterfacePtr pointInstancer( const std::string &name, const PointInstancerSamples &samples, const SampleTimes &times, const std::vector<Prototype> &prototypes, const AttributesInterface *attributes ) override
		{
			return child( m_renderer->pointInstancer( childName( name ), samples, times, prototypes, attributes ) );
		}

		void render() override {}
		void pause() override {}

	private :

		std::string childName( const std::string &name ) const
		{
			return !name.empty() && name[0] == '/' ? m_name + name : m_name + "/" + name;
		}

		ObjectInterfacePtr child( ObjectInterfacePtr object )
		{
			if( !object )
			{
				return nullptr;
			}
			CapsuleChildPtr result = new CapsuleChild( std::move( object ), m_state );
			// Placed by the capsule's transform until the content's own arrives.
			result->apply();
			std::lock_guard<std::mutex> lock( m_state->mutex );
			m_state->children.push_back( result );
			return result;
		}

		IECoreScenePreview::Renderer *m_renderer;
		const std::string m_name;
		CapsuleState *m_state;

};

class CapsuleObject : public Renderer::ObjectInterface
{

	public :

		CapsuleObject( IECoreScenePreview::Renderer *renderer, const std::string &name, const IECoreScenePreview::Procedural *procedural, const MoonRayAttributes *attributes )
		{
			m_state.attributes = attributes->source();
			m_state.transform[0] = m_state.transform[1] = M44f();
			CapsuleRenderer capsuleRenderer( renderer, name, &m_state );
			procedural->render( &capsuleRenderer );
		}

		using Renderer::ObjectInterface::transform;

		void transform( const Renderer::TransformSamples &samples, const Renderer::SampleTimes &times ) override
		{
			m_state.transform[0] = samples.front();
			m_state.transform[1] = samples.back();
			m_state.moving = samples.size() > 1;
			m_state.times = times;
			applyTransforms();
		}

		bool attributes( const Renderer::AttributesInterface *attributes ) override
		{
			// The contents' attributes include the capsule's : a new capsule.
			return false;
		}

		void link( const IECore::InternedString &type, const Renderer::ConstObjectSetPtr &objects ) override
		{
			for( const auto &child : m_state.children )
			{
				child->link( type, objects );
			}
		}

		void assignID( uint32_t id ) override
		{
			for( const auto &child : m_state.children )
			{
				child->assignID( id );
			}
		}

		void assignInstanceID( uint32_t id ) override
		{
		}

		size_t size() const { return m_state.children.size(); }

	private :

		void applyTransforms()
		{
			for( const auto &child : m_state.children )
			{
				child->apply();
			}
		}

		CapsuleState m_state;

};

class MoonRayRenderer final : public IECoreScenePreview::Renderer
{

	public :

		struct CameraEntry
		{
			rdl2::Camera *camera = nullptr;
			V2i resolution;
			// Depth of field : the lens radius in world units, 0 for none.
			float lensRadius = 0.0f;
			// Relative to the frame. Gaffer gives cameras absolute shutters;
			// cameras without one get Gaffer's default.
			V2f shutter = V2f( -0.25f, 0.25f );
			bool absoluteShutter = false;
		};

		MoonRayRenderer( RenderType renderType, const std::string &fileName, const IECore::MessageHandlerPtr &messageHandler )
			:	m_renderType( renderType ), m_fileName( fileName ), m_messageHandler( messageHandler )
		{
			m_context.setProxyModeEnabled( true );
			m_context.setDsoPath( ClassAlgo::dsoPath() );
		}

		~MoonRayRenderer() override
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			m_session.reset();
#if IECOREMOONRAY_ARRAS
			stopViewer();
#endif
			if( !m_sessionDirectory.empty() && !getenv( "GAFFERMOONRAY_KEEP_SCENE" ) )
			{
				std::error_code ec;
				std::filesystem::remove_all( m_sessionDirectory, ec );
			}
		}

		IECore::InternedString name() const override
		{
			return "MoonRay";
		}

		void option( const IECore::InternedString &name, const IECore::Object *value ) override
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			std::lock_guard<std::mutex> lock( m_mutex );

			if( name == g_cameraOptionName )
			{
				if( value )
				{
					if( auto d = reportedCast<const StringData>( value, "option", name ) )
					{
						m_cameraName = d->readable();
					}
				}
				else
				{
					m_cameraName.clear();
				}
				return;
			}

			if( name == g_autoTxOptionName )
			{
				auto d = value ? reportedCast<const BoolData>( value, "option", name ) : nullptr;
				m_textureCache.setEnabled( d ? d->readable() : true );
				return;
			}
			if( name == g_txCachePathOptionName )
			{
				auto d = value ? reportedCast<const StringData>( value, "option", name ) : nullptr;
				m_textureCache.setDirectory( d ? d->readable() : "" );
				return;
			}

			if( name == g_frameOptionName || startsWith( name.string(), g_moonRayPrefix ) )
			{
				if( value )
				{
					m_options[name] = value;
				}
				else
				{
					m_options.erase( name );
				}
				return;
			}

			// Options for other renderers, and renderer-agnostic options
			// we don't support yet, are ignored.
		}

		void output( const IECore::InternedString &name, const IECoreScene::Output *output ) override
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			std::lock_guard<std::mutex> lock( m_mutex );
			if( output )
			{
				m_outputs[name] = output;
			}
			else
			{
				m_outputs.erase( name );
			}
		}

		Renderer::AttributesInterfacePtr attributes( const IECore::CompoundObject *attributes ) override
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			std::lock_guard<std::mutex> lock( m_mutex );
			return new MoonRayAttributes( attributes, m_context, m_shaderCache, textureCache() );
		}

		ObjectInterfacePtr camera( const std::string &name, const CameraSamples &samples, const SampleTimes &times, const AttributesInterface *attributes ) override
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			std::lock_guard<std::mutex> lock( m_mutex );

			rdl2::SceneObject *object = createCamera( name, samples[0].get() );
			return new MoonRayObject( this, object, nullptr );
		}

		ObjectInterfacePtr light( const std::string &name, const ObjectSamples &samples, const SampleTimes &times, const AttributesInterface *attributes ) override
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			std::lock_guard<std::mutex> lock( m_mutex );

			auto moonRayAttributes = static_cast<const MoonRayAttributes *>( attributes );
			const ShaderNetwork *network = moonRayAttributes->lightShader();
			if( !network || !network->outputShader() )
			{
				// Lights for other renderers.
				return nullptr;
			}

			const Shader *shader = network->outputShader();
			GeometryEntry *meshLightEntry = nullptr;
			if( shader->getName() == "MeshLight" )
			{
				// USD's MeshLightAPI : the mesh is rendered with its material, and
				// lights the scene as a MoonRay MeshLight.
				if( !runTimeCast<const IECoreScene::MeshPrimitive>( samples.empty() ? nullptr : samples[0].get() ) )
				{
					msg( Msg::Warning, g_context, fmt::format( "Light \"{}\" : MeshLight needs a mesh", name ) );
					return nullptr;
				}
				meshLightEntry = createGeometryEntry( name, samples, moonRayAttributes );
				if( !meshLightEntry )
				{
					return nullptr;
				}
			}

			rdl2::SceneObject *object = nullptr;
			try
			{
				object = createOrReset( shader->getName(), "light:" + name );
			}
			catch( const std::exception &e )
			{
				msg( Msg::Warning, g_context, fmt::format( "Can't create light \"{}\" of type \"{}\" : {}", name, shader->getName(), e.what() ) );
				return nullptr;
			}
			rdl2::Light *light = object->asA<rdl2::Light>();
			if( !light )
			{
				msg( Msg::Warning, g_context, fmt::format( "\"{}\" is not a MoonRay light type", shader->getName() ) );
				return nullptr;
			}

			{
				rdl2::SceneObject::UpdateGuard guard( object );
				ShaderNetworkAlgo::setParameters( object, shader, textureCache() );
				if( moonRayAttributes->lightMuted() )
				{
					object->set( "on", false );
				}
			}
			if( network->size() > 1 )
			{
				msg( Msg::Warning, g_context, fmt::format( "Light \"{}\" : shaders connected to lights are not supported yet", name ) );
			}

			m_lights.push_back( std::make_unique<LightEntry>() );
			m_lights.back()->light = light;
			m_lights.back()->castsShadows = moonRayAttributes->lightCastsShadows();
			m_lights.back()->network = network;
			m_lights.back()->muted = moonRayAttributes->lightMuted();
			m_membershipChanged = true;

			if( meshLightEntry )
			{
				setupMeshLight( name, samples[0].get(), light, meshLightEntry, moonRayAttributes, shader );
				return new MoonRayObject( this, meshLightEntry->geometry, meshLightEntry, m_lights.back().get() );
			}
			return new MoonRayObject( this, object, nullptr, m_lights.back().get(), moonRayAttributes->lightCorrection() );
		}

		// MoonRay LightFilters, from `moonray:lightFilter` shaders. Lights list
		// the filters linked to them in their `light_filters` (see `MoonRayObject::link()`).
		ObjectInterfacePtr lightFilter( const std::string &name, const ObjectSamples &samples, const SampleTimes &times, const AttributesInterface *attributes ) override
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			std::lock_guard<std::mutex> lock( m_mutex );

			auto moonRayAttributes = static_cast<const MoonRayAttributes *>( attributes );
			const ShaderNetwork *network = moonRayAttributes->lightFilterShader();
			if( !network || !network->outputShader() )
			{
				// Light filters for other renderers.
				return nullptr;
			}

			const Shader *shader = network->outputShader();
			rdl2::SceneObject *object = nullptr;
			try
			{
				object = createOrReset( shader->getName(), "lightFilter:" + name );
			}
			catch( const std::exception &e )
			{
				msg( Msg::Warning, g_context, fmt::format( "Can't create light filter \"{}\" of type \"{}\" : {}", name, shader->getName(), e.what() ) );
				return nullptr;
			}
			rdl2::LightFilter *filter = object->asA<rdl2::LightFilter>();
			if( !filter )
			{
				msg( Msg::Warning, g_context, fmt::format( "\"{}\" is not a MoonRay light filter type", shader->getName() ) );
				return nullptr;
			}

			{
				rdl2::SceneObject::UpdateGuard guard( object );
				ShaderNetworkAlgo::setParameters( object, shader, textureCache() );
			}
			if( network->size() > 1 )
			{
				msg( Msg::Warning, g_context, fmt::format( "Light filter \"{}\" : shaders connected to light filters are not supported", name ) );
			}
			return MoonRayObject::lightFilter( this, filter, network );
		}

		ObjectInterfacePtr object( const std::string &name, const ObjectSamples &samples, const SampleTimes &times, const AttributesInterface *attributes ) override
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			if( auto procedural = runTimeCast<const IECoreScenePreview::Procedural>( samples[0].get() ) )
			{
				// Not under the lock : its contents come back through `object()`.
				return new CapsuleObject( this, name, procedural, static_cast<const MoonRayAttributes *>( attributes ) );
			}
			if( !GeometryAlgo::canConvert( samples[0].get() ) )
			{
				return nullptr;
			}

			std::lock_guard<std::mutex> lock( m_mutex );
			auto moonRayAttributes = static_cast<const MoonRayAttributes *>( attributes );
			const bool curves = runTimeCast<const IECoreScene::CurvesPrimitive>( samples[0].get() );

			// Deforming objects aren't instanced : their prototypes would rarely be shared.
			const bool deforming = samples.size() > 1;
			if( moonRayAttributes->automaticInstancing() && !deforming && canInstance( samples[0].get() ) )
			{
				InstancePrototype *prototype = acquirePrototype( samples[0].get(), moonRayAttributes, curves );
				if( !prototype )
				{
					return nullptr;
				}
				rdl2::Geometry *instancer = createOrReset( "RdlInstancerGeometry", "geometry:" + name )->asA<rdl2::Geometry>();
				{
					rdl2::SceneObject::UpdateGuard guard( instancer );
					instancer->set( "references", rdl2::SceneObjectVector( { prototype->geometry } ) );
					instancer->set( "method", rdl2::Int( 2 ) ); // xform list
					instancer->set( "xform_list", rdl2::Mat4dVector( { rdl2::Mat4d( scene_rdl2::math::one ) } ) );
				}
				moonRayAttributes->apply( instancer );

				m_geometry.push_back( std::make_unique<GeometryEntry>() );
				GeometryEntry *entry = m_geometry.back().get();
				entry->geometry = instancer;
				entry->prototype = prototype;
				entry->instanceable = true;
				entry->curves = curves;
				entry->attributes = moonRayAttributes;
				applyUserAttributes( entry, moonRayAttributes );
				m_membershipChanged = true;
				return new MoonRayObject( this, instancer, entry );
			}

			GeometryEntry *entry = createGeometryEntry( name, samples, moonRayAttributes );
			return entry ? new MoonRayObject( this, entry->geometry, entry ) : nullptr;
		}

		// A geometry in the layer, not instanced. Called with `m_mutex` held.
		GeometryEntry *createGeometryEntry( const std::string &name, const ObjectSamples &samples, const MoonRayAttributes *moonRayAttributes )
		{
			const bool curves = runTimeCast<const IECoreScene::CurvesPrimitive>( samples[0].get() );
			const bool deforming = samples.size() > 1;

			// Replaced in an interactive render : start from the defaults. An
			// instancer of the same name is left alone.
			string geometryName = "geometry:" + name;
			for( int i = 2; m_context.sceneObjectExists( geometryName ); ++i )
			{
				rdl2::SceneObject *existing = m_context.getSceneObject( geometryName );
				if( existing->getSceneClass().getName() != "RdlInstancerGeometry" )
				{
					rdl2::SceneObject::UpdateGuard guard( existing );
					existing->resetAllToDefault();
					break;
				}
				geometryName = "geometry:" + name + "#" + std::to_string( i );
			}
			rdl2::Geometry *geometry = GeometryAlgo::convert( samples[0].get(), geometryName, m_context );
			if( !geometry )
			{
				return nullptr;
			}
			if( deforming )
			{
				GeometryAlgo::convertMotion( samples.back().get(), geometry );
			}

			m_geometry.push_back( std::make_unique<GeometryEntry>() );
			GeometryEntry *entry = m_geometry.back().get();
			entry->geometry = geometry;
			entry->curves = curves;
			entry->instanceable = !deforming && canInstance( samples[0].get() );
			if( auto vdb = runTimeCast<const IECoreVDB::VDBObject>( samples[0].get() ) )
			{
				entry->volume = true;
				entry->volumeGrids = vdb->gridNames();
			}
			entry->attributes = moonRayAttributes;
			entry->attributes->apply( geometry );
			GeometryAlgo::convertUserAttributes( moonRayAttributes->userAttributes(), geometry, m_context );
			m_membershipChanged = true;
			return entry;
		}

		// One RdlInstancerGeometry, with a transform for each point and an
		// index into its prototypes, which are shared as automatic instancing's
		// are. Per-point primitive variables become per-instance attributes.
		// Motion blur : the instancer's transform moves, and its points move in a
		// straight line from their first sample's position to their last (see
		// `instancerMotion()`).
		ObjectInterfacePtr pointInstancer( const std::string &name, const PointInstancerSamples &samples, const SampleTimes &times, const std::vector<Prototype> &prototypes, const AttributesInterface *attributes ) override
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			const IECoreScene::PointInstancer *pointInstancer = samples[0].get();
			auto prototypeIndices = pointInstancer->getPrototypeIndex();
			if( !prototypeIndices )
			{
				return nullptr;
			}

			std::lock_guard<std::mutex> lock( m_mutex );

			// Prototypes MoonRay can share : others are left out, with their points.
			vector<InstancePrototype *> pointPrototypes;
			vector<ConstMoonRayAttributesPtr> pointPrototypeAttributes;
			vector<int> referenceIndices( prototypes.size(), -1 );
			for( size_t i = 0; i < prototypes.size(); ++i )
			{
				if( prototypes[i].samples.empty() || !prototypes[i].attributes )
				{
					continue;
				}
				const IECore::Object *object = prototypes[i].samples[0].get();
				if( !canInstance( object ) && !runTimeCast<const IECoreScene::SpherePrimitive>( object ) )
				{
					msg(
						Msg::Warning, g_context,
						fmt::format( "\"{}\" : prototype {} is a {}, which can't be instanced : its points are not rendered", name, i, object->typeName() )
					);
					continue;
				}
				InstancePrototype *prototype = acquirePrototype(
					object, static_cast<const MoonRayAttributes *>( prototypes[i].attributes.get() ),
					runTimeCast<const IECoreScene::CurvesPrimitive>( object )
				);
				if( prototype )
				{
					referenceIndices[i] = pointPrototypes.size();
					pointPrototypes.push_back( prototype );
					pointPrototypeAttributes.push_back( static_cast<const MoonRayAttributes *>( prototypes[i].attributes.get() ) );
				}
			}
			if( pointPrototypes.empty() )
			{
				return nullptr;
			}

			const size_t count = prototypeIndices.size();
			IECoreScene::PointInstancer::VisibilityQuery visibilityQuery( *pointInstancer );
			const IECoreScene::PointInstancer::TransformQuery transformQuery( *pointInstancer );
			rdl2::Mat4dVector xforms;
			rdl2::IntVector refIndices;
			rdl2::IntVector disabled;
			xforms.reserve( count );
			refIndices.reserve( count );
			for( size_t i = 0; i < count; ++i )
			{
				const int prototypeIndex = prototypeIndices[i];
				const int reference = prototypeIndex >= 0 && prototypeIndex < (int)referenceIndices.size() ? referenceIndices[prototypeIndex] : -1;
				xforms.push_back( DataAlgo::convert( transformQuery.transform( i ) ) );
				refIndices.push_back( std::max( reference, 0 ) );
				if( reference < 0 || !visibilityQuery.visible( i ) )
				{
					disabled.push_back( i );
				}
			}

			auto moonRayAttributes = static_cast<const MoonRayAttributes *>( attributes );
			rdl2::Geometry *instancer = createOrReset( "RdlInstancerGeometry", "geometry:" + name )->asA<rdl2::Geometry>();
			{
				rdl2::SceneObject::UpdateGuard guard( instancer );
				rdl2::SceneObjectVector references;
				for( InstancePrototype *p : pointPrototypes )
				{
					references.push_back( p->geometry );
				}
				instancer->set( "references", references );
				instancer->set( "method", rdl2::Int( 2 ) ); // xform list
				instancer->set( "xform_list", xforms );
				instancer->set( "ref_indices", refIndices );
				instancer->set( "disable_indices", disabled );
				instancerMotion( samples, times, xforms, instancer );
			}
			GeometryAlgo::convertInstanceAttributes( pointInstancer, instancer, m_context );
			moonRayAttributes->apply( instancer );
			if( hasInstanceIDOutput() )
			{
				// Gaffer's instance IDs : the points' IDs, or their indices, plus one
				// (zero is the background).
				const auto ids = pointInstancer->getID();
				rdl2::FloatVector instanceIDs( count );
				for( size_t i = 0; i < count; ++i )
				{
					const int64_t id = ids && i < ids.size() ? ids[i] : (int64_t)i;
					instanceIDs[i] = static_cast<float>( id + 1 );
				}
				setFloatPrimitiveAttribute( instancer, "instanceID:", OutputAlgo::instanceIDPrimitiveAttribute(), instanceIDs );
			}


			m_geometry.push_back( std::make_unique<GeometryEntry>() );
			GeometryEntry *entry = m_geometry.back().get();
			entry->geometry = instancer;
			entry->pointPrototypes = pointPrototypes;
			entry->pointPrototypeAttributes = pointPrototypeAttributes;
			entry->attributes = moonRayAttributes;
			applyUserAttributes( entry, moonRayAttributes );
			m_membershipChanged = true;
			return new MoonRayObject( this, instancer, entry );
		}

		void render() override
		{
			const IECore::MessageHandler::Scope s( m_messageHandler.get() );
			std::lock_guard<std::mutex> lock( m_mutex );

			buildScene();

			if( m_renderType != Interactive )
			{
				// Only interactive renders relink after this.
				for( auto &[hash, prototype] : m_prototypes )
				{
					prototype->object.reset();
				}
			}

			if( m_renderType != SceneDescription )
			{
				// Converts the textures used for the first time, in parallel.
				m_textureCache.resolve();
			}

			if( m_renderType == SceneDescription )
			{
				rdl2::writeSceneToFile( m_context, m_fileName, /* deltaEncoding = */ false, /* skipDefaults = */ true );
				return;
			}
			else if( m_renderType == Interactive )
			{
				renderInteractive();
				return;
			}

			renderBatch();
		}

		void pause() override
		{
		}

		IECore::DataPtr command( const IECore::InternedString name, const IECore::CompoundDataMap &parameters ) override
		{
			// Commands for other renderers (such as the `gl:` ones Gaffer's
			// Viewer sends) are ignored.
			if( startsWith( name.string(), g_moonRayPrefix ) || name.string().find( ':' ) == string::npos )
			{
				msg( Msg::Warning, g_context, fmt::format( "Unknown command \"{}\"", name.string() ) );
			}
			return nullptr;
		}

		// Scene descriptions keep the authored texture paths : the `.tx`
		// cache is for our own renders.
		TextureCache *textureCache()
		{
			return m_renderType == SceneDescription ? nullptr : &m_textureCache;
		}

		// Used by MoonRayObject.
		std::mutex &mutex()
		{
			return m_mutex;
		}

		// Called by MoonRayObject with the lock held. The ID is a constant
		// primitive attribute, which `float id` outputs render (see OutputAlgo).
		// It is stored as a number, not as the bits of the `uint32_t` Gaffer
		// expects, which MoonRay's filtering would not keep.
		void assignID( rdl2::Geometry *geometry, uint32_t id )
		{
			// Procedural geometry such as SphereGeometry has no primitive
			// attributes : the ID is ignored.
			setConstantPrimitiveAttribute( geometry, "id:", OutputAlgo::idPrimitiveAttribute(), static_cast<float>( id ) );
		}

		// Called by MoonRayObject with the lock held : Gaffer's instance ID
		// (from an encapsulated Instancer), as `assignID()`.
		void assignInstanceID( rdl2::Geometry *geometry, uint32_t id )
		{
			setConstantPrimitiveAttribute( geometry, "instanceID:", OutputAlgo::instanceIDPrimitiveAttribute(), static_cast<float>( id ) );
		}

		// True if an output renders instance IDs : point instancers only
		// give their points IDs then.
		bool hasInstanceIDOutput() const
		{
			for( const auto &[name, output] : m_outputs )
			{
				if( output && output->getData() == "float instanceID" )
				{
					return true;
				}
			}
			return false;
		}

		// Constant float primitive attributes : a UserData object named
		// `prefix + geometry name` for each, which `primitive_attributes` lists.
		// Called with the lock held.
		void setConstantPrimitiveAttribute( rdl2::Geometry *geometry, const string &prefix, const string &name, float value )
		{
			// An RdlInstancerGeometry only gives its instances values it has one
			// of for each.
			size_t count = 1;
			if( geometry->getSceneClass().getName() == "RdlInstancerGeometry" )
			{
				count = std::max<size_t>( 1, geometry->get<rdl2::Mat4dVector>( "xform_list" ).size() );
			}
			setFloatPrimitiveAttribute( geometry, prefix, name, rdl2::FloatVector( count, value ) );
		}

		// As above, with a value for each instance of an RdlInstancerGeometry.
		// Called with the lock held.
		void setFloatPrimitiveAttribute( rdl2::Geometry *geometry, const string &prefix, const string &name, const rdl2::FloatVector &values )
		{
			rdl2::SceneObject *userData = createOrGet( "UserData", prefix + geometry->getName() );
			{
				rdl2::SceneObject::UpdateGuard guard( userData );
				userData->set( "float_key", name );
				userData->set( "float_values_0", values );
				userData->set( "rate", rdl2::Int( 1 ) ); // Constant
			}

			const rdl2::Attribute *attribute = nullptr;
			try
			{
				attribute = geometry->getSceneClass().getAttribute( "primitive_attributes" );
			}
			catch( ... )
			{
			}
			if( !attribute || attribute->getType() != rdl2::TYPE_SCENE_OBJECT_VECTOR )
			{
				return;
			}
			// Keep the primitive variables (GeometryAlgo), replace the IDs.
			const rdl2::AttributeKey<rdl2::SceneObjectVector> key( *attribute );
			rdl2::SceneObjectVector userDatas;
			for( rdl2::SceneObject *o : geometry->get( key ) )
			{
				const string &n = o->getName();
				if( n != "id:" + geometry->getName() && n != "instanceID:" + geometry->getName() && n != "cryptomatte:" + geometry->getName() )
				{
					userDatas.push_back( o );
				}
			}
			for( const char *p : { "id:", "instanceID:", "cryptomatte:" } )
			{
				const string userDataName = p + geometry->getName();
				if( m_context.sceneObjectExists( userDataName ) )
				{
					userDatas.push_back( m_context.getSceneObject( userDataName ) );
				}
			}
			rdl2::SceneObject::UpdateGuard guard( geometry );
			geometry->set( key, userDatas );
		}

		// Called by MoonRayObject with the lock held.
		void membershipChanged()
		{
			m_membershipChanged = true;
		}

		// Called by ~MoonRayObject.
		void removed( GeometryEntry *entry, LightEntry *lightEntry )
		{
			if( m_renderType != Interactive )
			{
				return;
			}
			std::lock_guard<std::mutex> lock( m_mutex );
			if( entry )
			{
				entry->removed = true;
			}
			if( lightEntry )
			{
				lightEntry->removed = true;
			}
			m_membershipChanged = true;
		}

		// Objects can't be removed from a SceneContext : a removed filter is turned
		// off. Gaffer relinks its lights. Batch renders release objects before
		// rendering them, so only interactive renders do this.
		void lightFilterRemoved( rdl2::LightFilter *filter )
		{
			if( m_renderType != Interactive )
			{
				return;
			}
			std::lock_guard<std::mutex> lock( m_mutex );
			rdl2::SceneObject::UpdateGuard guard( filter );
			filter->set( "on", false );
		}

	private :

		// Meshes, curves and points. Spheres are procedural : nothing to share.
		static bool canInstance( const IECore::Object *object )
		{
			return
				runTimeCast<const IECoreScene::MeshPrimitive>( object ) ||
				runTimeCast<const IECoreScene::CurvesPrimitive>( object ) ||
				runTimeCast<const IECoreScene::PointsPrimitive>( object )
			;
		}

		// The prototype for `object` with `attributes`, made if needed. Called
		// with the lock held.
		InstancePrototype *acquirePrototype( const IECore::Object *object, const MoonRayAttributes *attributes, bool curves, const LightLinks &links = LightLinks() )
		{
			IECore::MurmurHash h = object->Object::hash();
			attributes->hashInstance( h );
			if( links.linked() )
			{
				links.hash( h );
			}
			std::unique_ptr<InstancePrototype> &prototype = m_prototypes[h];
			if( !prototype )
			{
				rdl2::Geometry *geometry = GeometryAlgo::convert( object, "prototype:" + h.toString(), m_context );
				if( !geometry )
				{
					m_prototypes.erase( h );
					return nullptr;
				}
				prototype = std::make_unique<InstancePrototype>();
				prototype->geometry = geometry;
				prototype->attributes = attributes;
				prototype->curves = curves;
				prototype->links = links;
				attributes->apply( geometry );
			}
			if( !prototype->object )
			{
				prototype->object = object;
			}
			else if( !prototype->users )
			{
				// Back in an interactive render : it was hidden when it left.
				{
					rdl2::SceneObject::UpdateGuard guard( prototype->geometry );
					for( const char *v : g_visibilityAttributes )
					{
						prototype->geometry->set( v, true );
					}
				}
				prototype->attributes->apply( prototype->geometry );
			}
			prototype->users++;
			return prototype.get();
		}

	public :

		// Called by MoonRayObject with the lock held.
		void link( GeometryEntry *entry, const IECore::InternedString &type, const Renderer::ConstObjectSetPtr &objects )
		{
			LightLinks links = entry->links;
			bool *linked;
			vector<rdl2::Light *> *lights;
			if( type == g_lightsLinkType )
			{
				linked = &links.lightsLinked;
				lights = &links.lights;
			}
			else if( type == g_shadowedLightsLinkType )
			{
				linked = &links.shadowsLinked;
				lights = &links.shadowedLights;
			}
			else
			{
				return;
			}
			*linked = (bool)objects;
			lights->clear();
			if( objects )
			{
				for( const auto &o : *objects )
				{
					auto object = dynamic_cast<const MoonRayObject *>( o.get() );
					if( rdl2::Light *light = object ? object->light() : nullptr )
					{
						lights->push_back( light );
					}
				}
				std::sort( lights->begin(), lights->end(), [] ( rdl2::Light *a, rdl2::Light *b ) { return a->getName() < b->getName(); } );
				lights->erase( std::unique( lights->begin(), lights->end() ), lights->end() );
			}
			if( links == entry->links )
			{
				return;
			}
			entry->links = links;
			m_membershipChanged = true;

			// Instances : move to prototypes with these links.
			auto relink = [&] ( InstancePrototype *prototype ) -> InstancePrototype * {
				if( prototype->links == links )
				{
					return prototype;
				}
				if( !prototype->object )
				{
					msg( Msg::Warning, g_context, fmt::format( "\"{}\" : light links can't change once a batch render has started", entry->geometry->getName() ) );
					return prototype;
				}
				InstancePrototype *result = acquirePrototype( prototype->object.get(), prototype->attributes.get(), prototype->curves, links );
				if( !result )
				{
					return prototype;
				}
				prototype->users--;
				return result;
			};
			if( !entry->prototype && entry->pointPrototypes.empty() )
			{
				return;
			}
			if( entry->prototype )
			{
				entry->prototype = relink( entry->prototype );
			}
			for( auto &p : entry->pointPrototypes )
			{
				p = relink( p );
			}
			rdl2::SceneObjectVector references;
			if( entry->prototype )
			{
				references.push_back( entry->prototype->geometry );
			}
			for( InstancePrototype *p : entry->pointPrototypes )
			{
				references.push_back( p->geometry );
			}
			rdl2::SceneObject::UpdateGuard guard( entry->geometry );
			entry->geometry->set( "references", references );
		}

		// Called by MoonRayObject with the lock held.
		// `user:` attributes : instances carry them (their prototypes are shared),
		// a point instancer's from their prototypes', then the instancer's own.
		void applyUserAttributes( const GeometryEntry *entry, const MoonRayAttributes *attributes )
		{
			if( entry->prototype )
			{
				GeometryAlgo::convertInstanceUserAttributes( { &attributes->userAttributes() }, entry->geometry, m_context );
			}
			else if( !entry->pointPrototypes.empty() )
			{
				const rdl2::IntVector &refIndices = entry->geometry->get<rdl2::IntVector>( "ref_indices" );
				vector<GeometryAlgo::UserAttributes> merged( entry->pointPrototypeAttributes.size() );
				for( size_t i = 0; i < merged.size(); ++i )
				{
					merged[i] = entry->pointPrototypeAttributes[i]->userAttributes();
					for( const auto &a : attributes->userAttributes() )
					{
						if( std::find_if( merged[i].begin(), merged[i].end(), [&a]( const auto &m ) { return m.first == a.first; } ) == merged[i].end() )
						{
							merged[i].push_back( a );
						}
					}
				}
				vector<const GeometryAlgo::UserAttributes *> instances;
				instances.reserve( refIndices.size() );
				for( int r : refIndices )
				{
					instances.push_back( r >= 0 && r < (int)merged.size() ? &merged[r] : &attributes->userAttributes() );
				}
				GeometryAlgo::convertInstanceUserAttributes( instances, entry->geometry, m_context );
			}
			else
			{
				GeometryAlgo::convertUserAttributes( attributes->userAttributes(), entry->geometry, m_context );
			}
		}

		// Called by MoonRayObject with the lock held : true if `attributes`
		// can be used by `entry`'s instance, which shares its prototype's.
		bool sameInstanceAttributes( const GeometryEntry *entry, const MoonRayAttributes *attributes ) const
		{
			if( !entry->prototype )
			{
				return !entry->instanceable || !attributes->automaticInstancing();
			}
			if( !attributes->automaticInstancing() )
			{
				return false;
			}
			IECore::MurmurHash a, b;
			attributes->hashInstance( a );
			entry->prototype->attributes->hashInstance( b );
			return a == b;
		}

	private :

		rdl2::SceneObject *createOrGet( const string &className, const string &name )
		{
			if( m_context.sceneObjectExists( name ) )
			{
				return m_context.getSceneObject( name );
			}
			return m_context.createSceneObject( className, name );
		}

		// For objects that interactive renders replace by name : an existing object is
		// reset to its defaults. One of another class (a light whose type was changed)
		// can't be replaced, so a new name is used.
		rdl2::SceneObject *createOrReset( const string &className, const string &name )
		{
			string objectName = name;
			for( int i = 2; m_context.sceneObjectExists( objectName ); ++i )
			{
				rdl2::SceneObject *existing = m_context.getSceneObject( objectName );
				if( existing->getSceneClass().getName() == className )
				{
					rdl2::SceneObject::UpdateGuard guard( existing );
					existing->resetAllToDefault();
					return existing;
				}
				objectName = name + "#" + std::to_string( i );
			}
			return m_context.createSceneObject( className, objectName );
		}

		// Called with the lock held.
		void buildScene()
		{
			// Lights and assignments
			// ======================

			auto lightSet = createOrGet( "LightSet", "__lightSet" )->asA<rdl2::LightSet>();
			// MoonRay only loads geometry that belongs to a GeometrySet.
			auto geometrySet = createOrGet( "GeometrySet", "__geometrySet" )->asA<rdl2::GeometrySet>();
			auto defaultMaterial = createOrGet( "DwaBaseMaterial", "__defaultMaterial" )->asA<rdl2::Material>();
			auto layer = createOrGet( "Layer", "__layer" )->asA<rdl2::Layer>();

			updateBackgroundVisibility();

			// Rebuilt only when needed, so interactive edits to lights and shaders
			// don't send the layer again.
			if( m_membershipChanged )
			{
				m_membershipChanged = false;

				m_lights.erase(
					std::remove_if( m_lights.begin(), m_lights.end(), [] ( const auto &e ) { return e->removed; } ),
					m_lights.end()
				);
				for( const auto &e : m_geometry )
				{
					if( !e->removed )
					{
						continue;
					}
					if( e->prototype )
					{
						e->prototype->users--;
					}
					for( InstancePrototype *p : e->pointPrototypes )
					{
						p->users--;
					}
				}
				m_geometry.erase(
					std::remove_if( m_geometry.begin(), m_geometry.end(), [] ( const auto &e ) { return e->removed; } ),
					m_geometry.end()
				);

				// Each set is only written if it differs from the last one, so
				// replacing a light by an edited one doesn't resend them.
				vector<rdl2::Light *> lights;
				vector<rdl2::Light *> shadowless;
				std::unordered_set<rdl2::Light *> added;
				for( const auto &entry : m_lights )
				{
					if( added.insert( entry->light ).second )
					{
						lights.push_back( entry->light );
						if( !entry->castsShadows && !entry->removed )
						{
							shadowless.push_back( entry->light );
						}
					}
				}
				connectPortals( lights );
				if( lights != m_lightSetContents )
				{
					// rdl2 objects can't be deleted, and a running render (Arras)
					// keeps lights that are no longer in the set : switch removed
					// ones off. One added again is reset to its defaults.
					for( auto light : m_lightSetContents )
					{
						if( !added.count( light ) )
						{
							rdl2::SceneObject::UpdateGuard lightGuard( light );
							light->set( "on", false );
						}
					}
					rdl2::SceneObject::UpdateGuard guard( lightSet );
					lightSet->clear();
					for( auto light : lights )
					{
						lightSet->add( light );
					}
					m_lightSetContents = lights;
				}

				// An interactive render can have two entries for one object for a
				// moment (a replacement made before the old one is removed) : the
				// latest one wins.
				std::unordered_map<rdl2::Geometry *, const GeometryEntry *> latest;
				for( const auto &entry : m_geometry )
				{
					latest[entry->geometry] = entry.get();
				}

				vector<LayerEntry> layerContents;
				for( const auto &entry : m_geometry )
				{
					if( latest[entry->geometry] != entry.get() )
					{
						continue;
					}
					rdl2::Material *surface = nullptr;
					rdl2::VolumeShader *volumeShader = nullptr;
					if( entry->attributes )
					{
						surface = entry->curves ?
							entry->attributes->curvesSurface( m_context, m_shaderCache, textureCache() ) :
							entry->attributes->surface()
						;
						if( entry->volume )
						{
							volumeShader = entry->attributes->volumeShader( entry->geometry, entry->volumeGrids, m_context, m_shaderCache, textureCache() );
						}
					}
					// Instancers take their prototypes' sets.
					const LightLinks &links = entry->prototype || entry->pointPrototypes.size() ? LightLinks() : entry->links;
					layerContents.push_back( {
						// A VdbGeometry with a material renders its bounds as a surface.
						entry->geometry, entry->volume ? nullptr : ( surface ? surface : defaultMaterial ),
						entry->attributes ? entry->attributes->displacement() : nullptr,
						linkedLightSet( links, lightSet ), linkedShadowSet( links, lights, shadowless ), volumeShader
					} );
				}

				// Prototypes in use, in a stable order. Their assignment gives
				// their instances' material.
				vector<const InstancePrototype *> prototypes;
				for( const auto &[hash, prototype] : m_prototypes )
				{
					if( prototype->users )
					{
						prototypes.push_back( prototype.get() );
					}
				}
				std::sort(
					prototypes.begin(), prototypes.end(),
					[] ( const InstancePrototype *a, const InstancePrototype *b ) { return a->geometry->getName() < b->geometry->getName(); }
				);
				for( const InstancePrototype *prototype : prototypes )
				{
					rdl2::Material *surface = prototype->curves ?
						prototype->attributes->curvesSurface( m_context, m_shaderCache, textureCache() ) :
						prototype->attributes->surface()
					;
					layerContents.push_back( {
						prototype->geometry, surface ? surface : defaultMaterial, prototype->attributes->displacement(),
						linkedLightSet( prototype->links, lightSet ), linkedShadowSet( prototype->links, lights, shadowless )
					} );
				}

				if( layerContents != m_layerContents )
				{
					vector<rdl2::Geometry *> geometry;
					for( const auto &e : layerContents )
					{
						geometry.push_back( e.geometry );
					}
					vector<rdl2::Geometry *> previousGeometry;
					for( const auto &e : m_layerContents )
					{
						previousGeometry.push_back( e.geometry );
					}
					if( geometry != previousGeometry )
					{
						// As for lights, removed geometry is hidden.
						const std::unordered_set<rdl2::Geometry *> current( geometry.begin(), geometry.end() );
						for( auto g : previousGeometry )
						{
							if( !current.count( g ) )
							{
								rdl2::SceneObject::UpdateGuard geometryGuard( g );
								for( const char *v : g_visibilityAttributes )
								{
									g->set( v, false );
								}
							}
						}
						rdl2::SceneObject::UpdateGuard guard( geometrySet );
						geometrySet->clear();
						for( auto g : geometry )
						{
							geometrySet->add( g );
						}
					}

					rdl2::SceneObject::UpdateGuard guard( layer );
					layer->clear();
					for( const auto &e : layerContents )
					{
						rdl2::LayerAssignment assignment;
						assignment.mMaterial = e.material;
						assignment.mLightSet = e.lightSet;
						assignment.mDisplacement = e.displacement;
						assignment.mShadowSet = e.shadowSet;
						assignment.mVolumeShader = e.volumeShader;
						layer->assign( e.geometry, "", assignment );
					}
					m_layerContents = std::move( layerContents );
				}
			}

			// Camera
			// ======

			const CameraEntry *camera = nullptr;
			auto cameraIt = m_cameras.find( m_cameraName );
			if( cameraIt != m_cameras.end() )
			{
				camera = &cameraIt->second;
			}
			else if( m_cameraName.empty() )
			{
				// No camera chosen : render through a default one, as the other renderers do.
				if( !m_cameras.count( "__default" ) )
				{
					IECoreScene::CameraPtr defaultCamera = new IECoreScene::Camera;
					createCamera( "__default", defaultCamera.get() );
				}
				camera = &m_cameras["__default"];
			}
			else
			{
				msg( Msg::Warning, g_context, fmt::format( "Camera \"{}\" does not exist", m_cameraName ) );
			}

			// SceneVariables
			// ==============

			rdl2::SceneVariables &sceneVariables = m_context.getSceneVariables();
			{
				rdl2::SceneObject::UpdateGuard guard( &sceneVariables );
				sceneVariables.set( "layer", static_cast<rdl2::SceneObject *>( layer ) );
				if( camera )
				{
					sceneVariables.set( "camera", static_cast<rdl2::SceneObject *>( camera->camera ) );
					sceneVariables.set( "image_width", rdl2::Int( camera->resolution.x ) );
					sceneVariables.set( "image_height", rdl2::Int( camera->resolution.y ) );
				}

				// Gaffer's defaults, where they differ from MoonRay's. Options set them otherwise.
				// Shadow rays see presence, so cutouts cast cut-out shadows and transmissive
				// MaterialX surfaces cast transparent shadows (see MaterialXAlgo).
				sceneVariables.set( "enable_presence_shadows", true );

				for( const auto &[name, value] : m_options )
				{
					if( name == g_execModeOptionName || name == g_threadsOptionName || name == g_backgroundOptionName || startsWith( name.string(), g_denoisePrefix ) )
					{
						continue;
					}
					auto data = reportedCast<const Data>( value.get(), "option", name );
					if( !data )
					{
						continue;
					}
					if( name == g_frameOptionName )
					{
						DataAlgo::setAttribute( &sceneVariables, "frame", data );
					}
					else
					{
						DataAlgo::setAttribute( &sceneVariables, name.string().substr( g_moonRayPrefix.size() ), data );
					}
				}
			}

			if( camera )
			{
				// Motion blur. MoonRay takes two motion samples, at the frame-relative
				// `motion_steps`, and the camera's shutter in the same units. Gaffer's
				// samples span its shutter, which the camera carries in absolute frames :
				// objects give their first and last samples (see `MoonRayObject::transform()`
				// and `GeometryAlgo::convertMotion()`).
				float frame = 1.0f;
				auto frameIt = m_options.find( g_frameOptionName );
				if( frameIt != m_options.end() )
				{
					if( auto frameData = runTimeCast<const IntData>( frameIt->second.get() ) )
					{
						frame = frameData->readable();
					}
				}
				const V2f shutter = camera->absoluteShutter ? camera->shutter - V2f( frame ) : camera->shutter;
				const rdl2::FloatVector motionSteps = { shutter[0], shutter[1] };
				if( sceneVariables.get( rdl2::SceneVariables::sMotionSteps ) != motionSteps )
				{
					rdl2::SceneObject::UpdateGuard guard( &sceneVariables );
					sceneVariables.set( rdl2::SceneVariables::sMotionSteps, motionSteps );
				}
				if( camera->camera->get( rdl2::Camera::sMbShutterOpenKey ) != shutter[0] || camera->camera->get( rdl2::Camera::sMbShutterCloseKey ) != shutter[1] )
				{
					rdl2::SceneObject::UpdateGuard guard( camera->camera );
					camera->camera->set( rdl2::Camera::sMbShutterOpenKey, shutter[0] );
					camera->camera->set( rdl2::Camera::sMbShutterCloseKey, shutter[1] );
				}
			}

			if( camera && camera->lensRadius > 0.0f )
			{
				// MoonRay's lens radius is `focal / dof_aperture / 2` millimetres,
				// with `scene_scale` metres to a unit.
				const float focal = camera->camera->get<rdl2::Float>( "focal" );
				const float mmPerUnit = sceneVariables.get( rdl2::SceneVariables::sSceneScaleKey ) * 1000.0f;
				const rdl2::Float aperture = focal / ( 2.0f * camera->lensRadius * mmPerUnit );
				if( camera->camera->get<rdl2::Float>( "dof_aperture" ) != aperture )
				{
					rdl2::SceneObject::UpdateGuard guard( camera->camera );
					camera->camera->set( "dof_aperture", aperture );
				}
			}

			// Outputs
			// =======

			std::map<string, ConstOutputPtr> renderOutputs;
			if( m_renderType == Interactive )
			{
				// `ieDisplay` outputs get the beauty and depth from the Arras
				// session, and other AOVs from RenderOutputs. Files aren't
				// written : MoonRay would write them every time the render
				// converges.
				const bool files = std::any_of(
					m_outputs.begin(), m_outputs.end(),
					[] ( const auto &o ) { return o.second->getType() != "ieDisplay"; }
				);
				if( files && !m_outputsReported )
				{
					msg( Msg::Info, g_context, "Interactive renders don't write outputs' files" );
					m_outputsReported = true;
				}
				for( const auto &[name, output] : m_outputs )
				{
					const OutputAlgo::AOV aov = output->getType() == "ieDisplay" ? OutputAlgo::parse( name, output.get() ) : OutputAlgo::AOV();
					if( aov.kind == OutputAlgo::AOV::Kind::RenderOutput && !aov.cryptomatte )
					{
						renderOutputs[displayRenderOutputName( name )] = output;
					}
				}
				const DenoiseSettings denoise = denoiseSettings();
				if( denoise.enabled && denoise.albedo )
				{
					renderOutputs[g_displayRenderOutputPrefix + "beauty" + g_denoiseAlbedoSuffix] = new Output( "", "ieDisplay", "color shader:albedo" );
				}
				if( denoise.enabled && denoise.normal )
				{
					renderOutputs[g_displayRenderOutputPrefix + "beauty" + g_denoiseNormalSuffix] = new Output( "", "ieDisplay", "normal N" );
				}
			}
			else
			{
				std::map<string, FileOutputs> files;
				const DenoiseSettings denoise = denoiseSettings();
				string denoisedFile;
				for( const auto &[name, output] : m_outputs )
				{
					buildOutput( name, output.get(), camera, files[output->getName()], denoise.enabled, denoisedFile );
				}
				setFileMetadata( files );
				if( !denoisedFile.empty() )
				{
					addDenoiseGuides( denoise, camera, denoisedFile );
				}
			}

			// RenderOutputs for display. rdl2 can't delete objects, so those
			// no longer needed are deactivated.
			for( auto it = m_displayRenderOutputs.begin(); it != m_displayRenderOutputs.end(); )
			{
				if( renderOutputs.count( it->first ) )
				{
					++it;
					continue;
				}
				rdl2::SceneObject *object = m_context.getSceneObject( it->first );
				rdl2::SceneObject::UpdateGuard guard( object );
				object->set( "active", false );
				it = m_displayRenderOutputs.erase( it );
			}
			for( const auto &[objectName, output] : renderOutputs )
			{
				auto it = m_displayRenderOutputs.find( objectName );
				if( it != m_displayRenderOutputs.end() && it->second->isEqualTo( output.get() ) )
				{
					// Unchanged : don't make the render restart.
					continue;
				}
				rdl2::SceneObject *object = createOrReset( "RenderOutput", objectName );
				{
					rdl2::SceneObject::UpdateGuard guard( object );
					OutputAlgo::setRenderOutput( object, output.get(), OutputAlgo::parse( InternedString( objectName.substr( g_displayRenderOutputPrefix.size() ) ), output.get() ) );
					if( camera )
					{
						object->set( "camera", static_cast<rdl2::SceneObject *>( camera->camera ) );
					}
					setDenoiserInput( object, objectName );
				}
				m_displayRenderOutputs[objectName] = output;
			}
		}

		// The MoonRay MeshLight for a USD mesh light, emitting from `entry`'s geometry.
		// As UsdLux's default `materialSyncMode` ("materialGlowTintsLight") asks,
		// camera rays see the geometry's material, and the light's colour is
		// multiplied by the material's emission : its value, and its map if one is
		// connected (`map_shader`). Other rays see the light, not the geometry.
		// Called with `m_mutex` held.
		void setupMeshLight( const std::string &name, const IECore::Object *mesh, rdl2::Light *light, GeometryEntry *entry, const MoonRayAttributes *attributes, const Shader *shader )
		{
			// MoonRay won't light from a geometry in the layer : the MeshLight
			// gets its own copy, outside it.
			const string lightGeometryName = "meshLight:" + name;
			if( m_context.sceneObjectExists( lightGeometryName ) )
			{
				rdl2::SceneObject *existing = m_context.getSceneObject( lightGeometryName );
				rdl2::SceneObject::UpdateGuard guard( existing );
				existing->resetAllToDefault();
			}
			rdl2::Geometry *lightGeometry = GeometryAlgo::convert( mesh, lightGeometryName, m_context );

			{
				rdl2::SceneObject::UpdateGuard guard( entry->geometry );
				for( const char *v : g_visibilityAttributes )
				{
					if( strcmp( v, "visible_in_camera" ) )
					{
						entry->geometry->set( v, false );
					}
				}
			}

			rdl2::SceneObject::UpdateGuard guard( light );
			light->set( "geometry", static_cast<rdl2::SceneObject *>( lightGeometry ) );

			auto syncMode = shader->parametersData()->member<StringData>( "materialSyncMode" );
			if( syncMode && syncMode->readable() != "materialGlowTintsLight" )
			{
				// "independent", and "noMaterialResponse", which also hides the
				// material : the light's colour alone.
				if( syncMode->readable() == "noMaterialResponse" )
				{
					msg( Msg::Warning, g_context, fmt::format( "{} : materialSyncMode \"noMaterialResponse\" is treated as \"independent\"", light->getName() ) );
				}
				return;
			}

			rdl2::Rgb emission( 0.0f );
			rdl2::SceneObject *map = nullptr;
			if( rdl2::Material *material = attributes->surface() )
			{
				emission = materialEmission( material, map );
			}
			light->set( "color", light->get<rdl2::Rgb>( "color" ) * emission );
			if( map )
			{
				light->set( "map_shader", map );
			}
		}

		// The emission of a material converted from MaterialX or USD, or a native
		// MoonRay one : its value, weighted where the material has a weight, and its
		// map if one is bound.
		static rdl2::Rgb materialEmission( rdl2::Material *material, rdl2::SceneObject *&map )
		{
			auto &sceneClass = const_cast<rdl2::SceneClass &>( material->getSceneClass() );
			struct Candidate { const char *color; const char *weight; };
			for( const Candidate &c : {
				Candidate{ "emission_color", "emission" }, // standard_surface, OpenPBR via standard_surface
				Candidate{ "emissiveColor", nullptr }, // UsdPreviewSurface
				Candidate{ "emission", nullptr }, // DwaBaseMaterial and other native materials
			} )
			{
				if( !sceneClass.hasAttribute( c.color ) )
				{
					continue;
				}
				const rdl2::Attribute *attribute = sceneClass.getAttribute( c.color );
				if( attribute->getType() != rdl2::TYPE_RGB )
				{
					continue;
				}
				rdl2::Rgb result = material->get( rdl2::AttributeKey<rdl2::Rgb>( *attribute ) );
				if( attribute->isBindable() )
				{
					map = material->getBinding( *attribute );
				}
				if( c.weight && sceneClass.hasAttribute( c.weight ) )
				{
					const rdl2::Attribute *weight = sceneClass.getAttribute( c.weight );
					if( weight->getType() == rdl2::TYPE_FLOAT )
					{
						result *= material->get( rdl2::AttributeKey<rdl2::Float>( *weight ) );
					}
				}
				return result;
			}
			return rdl2::Rgb( 0.0f );
		}

		// USD PortalLights guide the sampling of a DomeLight, which USD leaves
		// implicit : MoonRay's PortalLights name theirs. Points those without one at
		// the scene's EnvLight. Called with `m_mutex` held.
		// Called with the lock held.
		Background background() const
		{
			auto it = m_options.find( g_backgroundOptionName );
			if( it == m_options.end() )
			{
				return Background::Visible;
			}
			auto d = reportedCast<const StringData>( it->second.get(), "option", it->first );
			if( !d || d->readable() == "" || d->readable() == "visible" )
			{
				return Background::Visible;
			}
			if( d->readable() == "hidden" )
			{
				return Background::Hidden;
			}
			if( d->readable() == "opaque" )
			{
				return Background::Opaque;
			}
			msg( Msg::Warning, g_context, fmt::format( "Unknown background \"{}\", using \"visible\"", d->readable() ) );
			return Background::Visible;
		}

		// Hides the lights at infinity from the camera for `Background::Hidden`,
		// and otherwise gives them their own `visible_in_camera` again. Run on
		// every render, since a light edit sets the light's parameters again.
		// Called with the lock held.
		void updateBackgroundVisibility()
		{
			const bool hidden = background() == Background::Hidden;
			for( const auto &entry : m_lights )
			{
				rdl2::Light *light = entry->light;
				const string &className = light->getSceneClass().getName();
				if( className != "EnvLight" && className != "DistantLight" )
				{
					continue;
				}
				rdl2::Int value = light->getSceneClass().getAttribute( "visible_in_camera" )->getDefaultValue<rdl2::Int>();
				const Shader *shader = entry->network ? entry->network->outputShader() : nullptr;
				if( hidden )
				{
					value = 0;
				}
				else if( shader )
				{
					if( auto d = shader->parametersData()->member<IntData>( "visible_in_camera" ) )
					{
						value = d->readable();
					}
					else if( auto b = shader->parametersData()->member<BoolData>( "visible_in_camera" ) )
					{
						value = b->readable() ? 1 : 0;
					}
				}
				if( light->get<rdl2::Int>( "visible_in_camera" ) != value )
				{
					rdl2::SceneObject::UpdateGuard guard( light );
					light->set( "visible_in_camera", value );
				}
			}
		}

		void connectPortals( const vector<rdl2::Light *> &lights )
		{
			vector<rdl2::Light *> envLights;
			vector<rdl2::Light *> portals;
			for( rdl2::Light *light : lights )
			{
				const string &className = light->getSceneClass().getName();
				if( className == "EnvLight" && light->get<rdl2::Bool>( "on" ) )
				{
					envLights.push_back( light );
				}
				else if( className == "PortalLight" )
				{
					portals.push_back( light );
				}
			}
			for( rdl2::Light *portal : portals )
			{
				rdl2::SceneObject *target = envLights.size() == 1 ? envLights[0] : nullptr;
				if( !target )
				{
					msg( Msg::Warning, g_context, fmt::format(
						"{} : {} dome lights, so the portal has none to guide", portal->getName(), envLights.size()
					) );
				}
				if( portal->get<rdl2::SceneObject *>( "light" ) != target )
				{
					rdl2::SceneObject::UpdateGuard guard( portal );
					portal->set( "light", target );
				}
			}
		}

		// Called with `m_mutex` held.
		float floatOption( const IECore::InternedString &name, float defaultValue ) const
		{
			auto it = m_options.find( name );
			if( it != m_options.end() )
			{
				if( auto f = runTimeCast<const FloatData>( it->second.get() ) )
				{
					return f->readable();
				}
				if( auto i = runTimeCast<const IntData>( it->second.get() ) )
				{
					return i->readable();
				}
			}
			return defaultValue;
		}

		// Point motion for an RdlInstancerGeometry made from the first of `samples`.
		// MoonRay moves each instance by its `velocities` (units per second, at the
		// `fps` scene variable) from the `evaluation_frame`, relative to the frame :
		// the velocities take the points from their first sample's positions to their
		// last's. Rotation and scale don't blur. Called with `m_mutex` held.
		void instancerMotion( const PointInstancerSamples &samples, const SampleTimes &times, const rdl2::Mat4dVector &xforms, rdl2::Geometry *instancer )
		{
			if( samples.size() < 2 || times.back() <= times.front() )
			{
				return;
			}
			const IECoreScene::PointInstancer::TransformQuery endQuery( *samples.back() );
			if( samples.back()->getNumPoints() != xforms.size() )
			{
				msg( Msg::Warning, g_context, fmt::format(
					"\"{}\" : motion samples have {} and {} points : point motion ignored",
					instancer->getName(), xforms.size(), samples.back()->getNumPoints()
				) );
				return;
			}
			const float fps = floatOption( g_fpsOptionName, 24.0f );
			const float scale = fps / ( times.back() - times.front() );
			rdl2::Vec3fVector velocities;
			velocities.reserve( xforms.size() );
			for( size_t i = 0; i < xforms.size(); ++i )
			{
				const V3f end = endQuery.transform( i ).translation();
				const rdl2::Mat4d &begin = xforms[i];
				velocities.push_back( rdl2::Vec3f(
					( end.x - begin.vw.x ) * scale, ( end.y - begin.vw.y ) * scale, ( end.z - begin.vw.z ) * scale
				) );
			}
			instancer->set( "velocities", velocities );
			instancer->set( "evaluation_frame", rdl2::Float( times.front() - floatOption( g_frameOptionName, 1.0f ) ) );
		}

		// Called with `m_mutex` held.
		rdl2::SceneObject *createCamera( const std::string &name, const IECoreScene::Camera *camera )
		{
			const bool orthographic = camera->getProjection() == "orthographic";
			rdl2::SceneObject *object = createOrReset( orthographic ? "OrthographicCamera" : "PerspectiveCamera", "camera:" + name );
			float lensRadius = 0.0f;

			{
				rdl2::SceneObject::UpdateGuard guard( object );

				// MoonRay derives the screen window from the film width and offsets
				// (in mm) and the focal length, with the vertical extent following
				// the image aspect ratio. Gaffer's frustum is the screen window at a
				// distance of 1, already fitted to the resolution.
				const Box2f frustum = camera->frustum();
				const float focal = orthographic ? 1.0f : 50.0f;
				const float filmWidth = ( frustum.max.x - frustum.min.x ) * focal;
				object->set( "film_width_aperture", filmWidth );
				object->set( "horizontal_film_offset", 0.5f * ( frustum.max.x + frustum.min.x ) * focal );
				object->set( "vertical_film_offset", 0.5f * ( frustum.max.y + frustum.min.y ) * focal );
				if( !orthographic )
				{
					object->set( "focal", focal );
				}
				const V2f clipping = camera->getClippingPlanes();
				object->set( "near", clipping[0] );
				object->set( "far", clipping[1] );

				// Depth of field : MoonRay focuses at `dof_focus_distance` along
				// the view axis, as Gaffer does. Its lens radius depends on the
				// scene scale, so `dof_aperture` is set in `buildScene()`.
				const BoolData *dof = camera->parametersData()->member<BoolData>( "depthOfField" );
				if( !orthographic && dof && dof->readable() && camera->getFStop() > 0.0f )
				{
					// As in Cycles.
					lensRadius = 0.5f * camera->getFocalLength() * camera->getFocalLengthWorldScale() / camera->getFStop();
					object->set( "dof", true );
					object->set( "dof_focus_distance", camera->getFocusDistance() );
				}
			}

			CameraEntry entry{ object->asA<rdl2::Camera>(), camera->renderResolution(), lensRadius };
			if( camera->hasShutter() )
			{
				entry.shutter = camera->getShutter();
				entry.absoluteShutter = true;
			}
			m_cameras[name] = entry;
			return object;
		}

		// Called with the lock held.
		DenoiseSettings denoiseSettings() const
		{
			DenoiseSettings result;
			auto it = m_options.find( g_denoiseEnabledOptionName );
			if( it != m_options.end() )
			{
				if( auto d = reportedCast<const BoolData>( it->second.get(), "option", it->first ) )
				{
					result.enabled = d->readable();
				}
			}
			it = m_options.find( g_denoiseEngineOptionName );
			if( it != m_options.end() )
			{
				if( auto d = reportedCast<const StringData>( it->second.get(), "option", it->first ) )
				{
					static const std::set<string> g_engines = { "optix", "oidn", "oidnCPU", "oidnCUDA" };
					if( g_engines.count( d->readable() ) )
					{
						result.engine = d->readable();
					}
					else
					{
						msg( Msg::Warning, g_context, fmt::format( "Unknown denoiser \"{}\", using \"oidn\"", d->readable() ) );
					}
				}
			}
			it = m_options.find( g_denoiseGuidesOptionName );
			if( it != m_options.end() )
			{
				if( auto d = reportedCast<const StringData>( it->second.get(), "option", it->first ) )
				{
					const string &guides = d->readable();
					result.albedo = guides == "albedo" || guides == "albedoNormal";
					result.normal = guides == "normal" || guides == "albedoNormal";
				}
			}
			return result;
		}

		// Marks a guide's RenderOutput as a denoiser input.
		static void setDenoiserInput( rdl2::SceneObject *renderOutput, const string &name )
		{
			rdl2::Int input = rdl2::RenderOutput::DENOISER_INPUT_NONE;
			if( boost::ends_with( name, g_denoiseAlbedoSuffix ) )
			{
				input = rdl2::RenderOutput::DENOISER_INPUT_ALBEDO;
			}
			else if( boost::ends_with( name, g_denoiseNormalSuffix ) )
			{
				input = rdl2::RenderOutput::DENOISER_INPUT_NORMAL;
			}
			renderOutput->set( "denoiser_input", input );
		}

		rdl2::SceneObject *addRenderOutput( const string &name, const string &fileName, rdl2::Int result, const string &channelName, const CameraEntry *camera )
		{
			rdl2::SceneObject *object = createOrGet( "RenderOutput", "output:" + name );
			rdl2::SceneObject::UpdateGuard guard( object );
			object->set( "file_name", fileName );
			object->set( "result", result );
			object->set( "channel_name", channelName );
			if( camera )
			{
				object->set( "camera", static_cast<rdl2::SceneObject *>( camera->camera ) );
			}
			return object;
		}

		// The RenderOutputs writing to a file, and its EXR header attributes.
		struct FileOutputs
		{
			vector<rdl2::SceneObject *> renderOutputs;
			vector<string> attributeNames, types, values;
		};

		// MoonRay skips a RenderOutput whose Metadata differs from that of another
		// writing the same file : each file gets one, with every output's
		// `header:` parameters and the Cryptomatte manifest.
		void setFileMetadata( const std::map<string, FileOutputs> &files )
		{
			for( const auto &[fileName, file] : files )
			{
				rdl2::SceneObject *metadata = nullptr;
				if( !file.attributeNames.empty() )
				{
					metadata = createOrGet( "Metadata", "file:" + fileName + ":metadata" );
					rdl2::SceneObject::UpdateGuard guard( metadata );
					metadata->set( "name", rdl2::StringVector( file.attributeNames ) );
					metadata->set( "type", rdl2::StringVector( file.types ) );
					metadata->set( "value", rdl2::StringVector( file.values ) );
				}
				for( rdl2::SceneObject *renderOutput : file.renderOutputs )
				{
					rdl2::SceneObject::UpdateGuard guard( renderOutput );
					renderOutput->set( "exr_header_attributes", metadata );
				}
			}
		}

		// Gives every geometry its Cryptomatte ID, and returns the Metadata
		// object with the manifest. Called with the lock held, before the
		// output is updated.
		void cryptomatteMetadata( const InternedString &outputName, const string &fileName, FileOutputs &file )
		{
			vector<string> names;
			for( const auto &entry : m_geometry )
			{
				if( entry->removed )
				{
					continue;
				}
				// "geometry:/path".
				const string name = entry->geometry->getName().substr( 9 );
				names.push_back( name );
				setConstantPrimitiveAttribute( entry->geometry, "cryptomatte:", OutputAlgo::cryptomattePrimitiveAttribute(), OutputAlgo::cryptomatteID( name ) );
			}
			std::sort( names.begin(), names.end() );
			names.erase( std::unique( names.begin(), names.end() ), names.end() );

			rdl2::SceneVariables &sceneVariables = m_context.getSceneVariables();
			{
				rdl2::SceneObject::UpdateGuard guard( &sceneVariables );
				sceneVariables.set( "deep_id_attribute_names", rdl2::StringVector( { OutputAlgo::cryptomattePrimitiveAttribute() } ) );
			}

			// MoonRay only loads the primitive attributes that shaders or outputs
			// ask for, and Cryptomatte doesn't ask : this output does. MoonRay
			// requires a file, so it adds a `cryptomatte_object` channel to the
			// Cryptomatte's file.
			rdl2::SceneObject *request = createOrReset( "RenderOutput", "output:" + outputName.string() + ":request" );
			{
				rdl2::SceneObject::UpdateGuard guard( request );
				request->set( "active", true );
				request->set( "result", rdl2::Int( rdl2::RenderOutput::RESULT_PRIMITIVE_ATTRIBUTE ) );
				request->set( "primitive_attribute", OutputAlgo::cryptomattePrimitiveAttribute() );
				request->set( "primitive_attribute_type", rdl2::Int( rdl2::RenderOutput::PRIMITIVE_ATTRIBUTE_TYPE_FLOAT ) );
				request->set( "file_name", fileName );
				request->set( "channel_name", OutputAlgo::cryptomattePrimitiveAttribute() );
				request->set( "channel_format", rdl2::Int( rdl2::RenderOutput::CHANNEL_FORMAT_FLOAT ) );
				request->set( "math_filter", rdl2::Int( rdl2::RenderOutput::MATH_FILTER_CLOSEST ) );
			}

			file.renderOutputs.push_back( request );
			OutputAlgo::cryptomatteMetadata( names, file.attributeNames, file.types, file.values );
		}

		// The denoiser's guides for batch renders, written to a temporary file
		// (MoonRay only renders RenderOutputs that write a file) and removed
		// after the render. MoonRay denoises the beauty before writing it.
		// Scene descriptions write them next to the beauty, `<beauty>_denoiseGuides.exr`,
		// as nothing removes them.
		void addDenoiseGuides( const DenoiseSettings &denoise, const CameraEntry *camera, const string &beautyFile )
		{
			if( m_renderType == SceneDescription )
			{
				std::filesystem::path path( beautyFile );
				path.replace_filename( path.stem().string() + "_denoiseGuides.exr" );
				m_denoiseGuidesFile = path.string();
			}
			else
			{
				static std::atomic<int> g_count( 0 );
				m_denoiseGuidesFile = ( std::filesystem::temp_directory_path() / fmt::format( "gaffermoonray-{}-denoise-{}.exr", getpid(), g_count++ ) ).string();
			}
			m_denoiseEngine = denoise.engine;
			for( const auto &[suffix, wanted] : { std::pair<string, bool>( g_denoiseAlbedoSuffix, denoise.albedo ), std::pair<string, bool>( g_denoiseNormalSuffix, denoise.normal ) } )
			{
				if( !wanted )
				{
					continue;
				}
				const bool albedo = suffix == g_denoiseAlbedoSuffix;
				rdl2::SceneObject *object = createOrReset( "RenderOutput", "output:beauty" + suffix );
				rdl2::SceneObject::UpdateGuard guard( object );
				object->set( "active", true );
				object->set( "file_name", m_denoiseGuidesFile );
				object->set( "channel_name", string( albedo ? "albedo" : "N" ) );
				object->set( "channel_suffix_mode", rdl2::Int( rdl2::RenderOutput::SUFFIX_MODE_RGB ) );
				if( albedo )
				{
					object->set( "result", rdl2::Int( rdl2::RenderOutput::RESULT_MATERIAL_AOV ) );
					object->set( "material_aov", string( "albedo" ) );
				}
				else
				{
					object->set( "result", rdl2::Int( rdl2::RenderOutput::RESULT_STATE_VARIABLE ) );
					object->set( "state_variable", rdl2::Int( rdl2::RenderOutput::STATE_VARIABLE_N ) );
				}
				if( camera )
				{
					object->set( "camera", static_cast<rdl2::SceneObject *>( camera->camera ) );
				}
				setDenoiserInput( object, object->getName() );
			}
		}

		void buildOutput( const InternedString &name, const IECoreScene::Output *output, const CameraEntry *camera, FileOutputs &file, bool denoise, string &denoisedFile )
		{
			if( output->getType() == "ieDisplay" )
			{
				msg( Msg::Warning, g_context, fmt::format( "Output \"{}\" : rendering to Gaffer's viewer is only supported in interactive renders", name.string() ) );
				return;
			}

			const string fileName = output->getName();
			const OutputAlgo::AOV aov = OutputAlgo::parse( name, output );
			if( aov.kind != OutputAlgo::AOV::Kind::Unsupported )
			{
				OutputAlgo::headerMetadata( output, file.attributeNames, file.types, file.values );
			}
			switch( aov.kind )
			{
				case OutputAlgo::AOV::Kind::Beauty : {
					rdl2::SceneObject *beauty = addRenderOutput( aov.alpha ? name.string() + ":beauty" : name.string(), fileName, rdl2::RenderOutput::RESULT_BEAUTY, "", camera );
					file.renderOutputs.push_back( beauty );
					{
						rdl2::SceneObject::UpdateGuard guard( beauty );
						beauty->set( "denoise", denoise );
					}
					if( denoise && denoisedFile.empty() )
					{
						denoisedFile = fileName;
					}
					if( aov.alpha )
					{
						file.renderOutputs.push_back( addRenderOutput( name.string() + ":alpha", fileName, rdl2::RenderOutput::RESULT_ALPHA, "A", camera ) );
					}
					break;
				}
				case OutputAlgo::AOV::Kind::Depth :
					file.renderOutputs.push_back( addRenderOutput( name.string(), fileName, rdl2::RenderOutput::RESULT_DEPTH, "Z", camera ) );
					break;
				case OutputAlgo::AOV::Kind::RenderOutput : {
					if( aov.cryptomatte )
					{
						cryptomatteMetadata( name, fileName, file );
					}
					rdl2::SceneObject *object = createOrReset( "RenderOutput", "output:" + name.string() );
					file.renderOutputs.push_back( object );
					rdl2::SceneObject::UpdateGuard guard( object );
					OutputAlgo::setRenderOutput( object, output, aov );
					object->set( "file_name", fileName );
					if( camera )
					{
						object->set( "camera", static_cast<rdl2::SceneObject *>( camera->camera ) );
					}
					break;
				}
				case OutputAlgo::AOV::Kind::Unsupported :
					msg( Msg::Warning, g_context, fmt::format( "Output \"{}\" : data \"{}\" is not supported", name.string(), output->getData() ) );
					break;
			}
		}

		// Command line arguments from the options. Called with the lock held.
		string processArguments() const
		{
			string result;
			auto execMode = m_options.find( g_execModeOptionName );
			if( execMode != m_options.end() )
			{
				if( auto d = runTimeCast<const StringData>( execMode->second.get() ) )
				{
					if( !d->readable().empty() )
					{
						result += " -exec_mode " + shellQuote( d->readable() );
					}
				}
			}
			auto threads = m_options.find( g_threadsOptionName );
			if( threads != m_options.end() )
			{
				if( auto d = runTimeCast<const IntData>( threads->second.get() ) )
				{
					if( d->readable() > 0 )
					{
						result += fmt::format( " -threads {}", d->readable() );
					}
				}
			}
			return result;
		}

		// Interactive renders
		// ===================
		//
		// With `ieDisplay` outputs (Gaffer's Viewer, the Catalogue), the render
		// runs in an InteractiveSession. Without them, it shows in MoonRay's own
		// viewer window (except on Windows, which doesn't have it), as follows.
		//
		// MoonRay's viewer, `moonray_gui`, renders `scene.rdlb` and applies
		// `deltas.rdla` each time it changes. Edits go to the deltas file,
		// holding what changed since the last render() (rdl2's delta encoding).
		// Geometry changes make moonray_gui reload the scene and replay only the
		// latest deltas, so those rewrite the whole scene instead. Both files
		// are written under another name and renamed, so the viewer never reads
		// half a file.

		// Called with the lock held.
		void renderInteractive()
		{
			InteractiveSession::Outputs displayOutputs;
			for( const auto &[name, output] : m_outputs )
			{
				if( output->getType() == "ieDisplay" )
				{
					displayOutputs[name] = output;
				}
			}

			if( !displayOutputs.empty() )
			{
				renderDisplay( displayOutputs );
				return;
			}

			// The display outputs were removed.
			m_session.reset();
#if IECOREMOONRAY_ARRAS
			renderViewer();
#else
			if( !m_interactiveReported )
			{
				msg( Msg::Warning, g_context, "Interactive renders need an output of type \"ieDisplay\" on Windows, which has no MoonRay viewer" );
				m_interactiveReported = true;
			}
			m_context.commitAllChanges();
#endif
		}

		// Called with the lock held.
		void renderDisplay( const InteractiveSession::Outputs &displayOutputs )
		{
#if IECOREMOONRAY_ARRAS
			stopViewer();
			using Session = ArrasSession;
#else
			using Session = LiveSession;
#endif

			InteractiveSession::Settings settings;
			auto execMode = m_options.find( g_execModeOptionName );
			if( execMode != m_options.end() )
			{
				if( auto d = runTimeCast<const StringData>( execMode->second.get() ) )
				{
					settings.execMode = d->readable();
				}
			}
			auto threads = m_options.find( g_threadsOptionName );
			if( threads != m_options.end() )
			{
				if( auto d = runTimeCast<const IntData>( threads->second.get() ) )
				{
					settings.threads = d->readable();
				}
			}
			settings.depth = std::any_of(
				displayOutputs.begin(), displayOutputs.end(),
				[] ( const auto &o ) { return o.second->getData() == "z" || o.second->getData() == "float Z"; }
			);

			if( m_session && ( !( m_session->settings() == settings ) || !m_session->running() ) )
			{
				// Process settings are fixed for a session : start another.
				m_session.reset();
			}

			if( !m_session )
			{
				try
				{
					m_session = std::make_unique<Session>( settings, m_messageHandler ? m_messageHandler : IECore::MessageHandler::currentHandler() );
				}
				catch( const std::exception &e )
				{
					msg( Msg::Error, g_context, e.what() );
					return;
				}
			}

			m_session->outputs( displayOutputs );
			m_session->denoise( denoiseSettings() );
			m_session->opaque( background() == Background::Opaque );
			try
			{
				m_session->update( m_context );
			}
			catch( const std::exception &e )
			{
				msg( Msg::Error, g_context, fmt::format( "Updating the render : {}", e.what() ) );
			}
			m_context.commitAllChanges();
		}

#if IECOREMOONRAY_ARRAS

		// Called with the lock held.
		void renderViewer()
		{
			if( m_sessionDirectory.empty() )
			{
				static std::atomic<int> g_sessionCount( 0 );
				m_sessionDirectory = std::filesystem::temp_directory_path() / fmt::format( "gaffermoonray-{}-i{}", getpid(), g_sessionCount++ );
				std::filesystem::create_directories( m_sessionDirectory );
			}

			if( m_viewerPid > 0 )
			{
				bool closed = false;
				{
					std::lock_guard<std::mutex> reapLock( m_viewerReapMutex );
					int status;
					if( !m_viewerReaped && waitpid( m_viewerPid, &status, WNOHANG ) == m_viewerPid )
					{
						m_viewerReaped = true;
						if( !WIFEXITED( status ) || WEXITSTATUS( status ) != 0 )
						{
							msg( Msg::Error, g_context, "MoonRay's viewer " + FailureOutput().describe( status ) );
						}
					}
					closed = m_viewerReaped;
				}
				if( closed )
				{
					// The viewer was closed : open it again.
					m_viewerPid = 0;
					stopOutputThread();
				}
			}

			bool fullScene = m_viewerPid <= 0;
			for( const auto &entry : m_geometry )
			{
				if( entry->geometry->isDirty() )
				{
					fullScene = true;
					break;
				}
			}

			const std::filesystem::path scenePath = m_sessionDirectory / "scene.rdlb";
			const std::filesystem::path deltasPath = m_sessionDirectory / "deltas.rdla";
			if( fullScene )
			{
				// Empty the deltas first, so the reload doesn't replay old ones.
				writeAtomically( deltasPath, [] ( const std::filesystem::path &p ) { std::ofstream f( p ); } );
				writeAtomically( scenePath, [this] ( const std::filesystem::path &p ) {
					rdl2::writeSceneToFile( m_context, p.string(), /* deltaEncoding = */ false, /* skipDefaults = */ true );
				} );
			}
			else
			{
				writeAtomically( deltasPath, [this] ( const std::filesystem::path &p ) {
					rdl2::writeSceneToFile( m_context, p.string(), /* deltaEncoding = */ true );
				} );
			}
			m_context.commitAllChanges();

			if( m_viewerPid <= 0 )
			{
				startViewer( scenePath, deltasPath );
			}
		}

		template<typename F>
		void writeAtomically( const std::filesystem::path &path, F &&write )
		{
			// Same extension, so rdl2 picks the same writer.
			const std::filesystem::path temporary = path.parent_path() / ( "next-" + path.filename().string() );
			write( temporary );
			std::filesystem::rename( temporary, path );
		}

		void startViewer( const std::filesystem::path &scenePath, const std::filesystem::path &deltasPath )
		{
			string command = "moonray_gui";
			if( const char *c = getenv( "GAFFERMOONRAY_MOONRAY_GUI" ) )
			{
				if( *c )
				{
					command = c;
				}
			}
			m_viewerOutput = ( m_sessionDirectory / "viewer.exr" ).string();
			command = "exec " + shellQuote( command ) +
				" -in " + shellQuote( scenePath.string() ) +
				" -deltas " + shellQuote( deltasPath.string() ) +
				" -out " + shellQuote( m_viewerOutput ) +
				" -info" + processArguments() + " 2>&1"
			;
			msg( Msg::Info, g_context, "Running : " + command );

			int fds[2];
			if( pipe2( fds, O_CLOEXEC ) != 0 )
			{
				throw IECore::Exception( "Failed to run MoonRay's viewer : can't create a pipe" );
			}
			posix_spawn_file_actions_t actions;
			posix_spawn_file_actions_init( &actions );
			posix_spawn_file_actions_adddup2( &actions, fds[1], STDOUT_FILENO );
			posix_spawn_file_actions_adddup2( &actions, fds[1], STDERR_FILENO );
			const char *argv[] = { "sh", "-c", command.c_str(), nullptr };
			pid_t pid = 0;
			const int error = posix_spawn( &pid, "/bin/sh", &actions, nullptr, const_cast<char **>( argv ), environ );
			posix_spawn_file_actions_destroy( &actions );
			close( fds[1] );
			if( error != 0 )
			{
				close( fds[0] );
				throw IECore::Exception( "Failed to run MoonRay's viewer : " + command );
			}

			m_viewerPid = pid;
			m_stopOutput = false;
			{
				std::lock_guard<std::mutex> reapLock( m_viewerReapMutex );
				m_viewerReaped = false;
				m_stopReaping = false;
			}
			const int fd = fds[0];
			const string hiddenOutput = m_viewerOutput;
			IECore::MessageHandlerPtr handler = m_messageHandler ? m_messageHandler : IECore::MessageHandler::currentHandler();
			m_outputThread = std::thread(
				[this, fd, pid, hiddenOutput, handler] {
					const IECore::MessageHandler::Scope s( handler.get() );
					string line;
					char buffer[4096];
					FailureOutput failureOutput;
					bool ended = false;
					while( !m_stopOutput )
					{
						pollfd p = { fd, POLLIN, 0 };
						if( poll( &p, 1, 100 ) <= 0 )
						{
							continue;
						}
						const ssize_t n = read( fd, buffer, sizeof( buffer ) );
						if( n <= 0 )
						{
							ended = true;
							break;
						}
						for( ssize_t i = 0; i < n; ++i )
						{
							if( buffer[i] == '\n' )
							{
								failureOutput.add( line, hiddenOutput );
								line.clear();
							}
							else
							{
								line += buffer[i];
							}
						}
					}
					close( fd );
					if( !ended )
					{
						return;
					}
					// The viewer closed its output without being stopped : it was
					// closed, or it failed. Wait for it, unless `stopViewer()` or
					// `renderViewer()` does.
					for( int i = 0; i < 100; ++i )
					{
						{
							std::lock_guard<std::mutex> reapLock( m_viewerReapMutex );
							if( m_stopReaping || m_viewerReaped )
							{
								return;
							}
							int status;
							if( waitpid( pid, &status, WNOHANG ) == pid )
							{
								m_viewerReaped = true;
								if( !WIFEXITED( status ) || WEXITSTATUS( status ) != 0 )
								{
									msg( Msg::Error, g_context, "MoonRay's viewer " + failureOutput.describe( status ) );
								}
								return;
							}
						}
						std::this_thread::sleep_for( std::chrono::milliseconds( 50 ) );
					}
				}
			);
		}

		void stopOutputThread()
		{
			m_stopOutput = true;
			if( m_outputThread.joinable() )
			{
				m_outputThread.join();
			}
		}

		void stopViewer()
		{
			bool reaped;
			{
				std::lock_guard<std::mutex> reapLock( m_viewerReapMutex );
				m_stopReaping = true;
				reaped = m_viewerReaped;
			}
			if( m_viewerPid > 0 && reaped )
			{
				m_viewerPid = 0;
			}
			if( m_viewerPid > 0 )
			{
				// The launcher may need a moment to stop MoonRay in a container.
				kill( m_viewerPid, SIGTERM );
				int status;
				bool exited = false;
				for( int i = 0; i < 200 && !exited; ++i )
				{
					exited = waitpid( m_viewerPid, &status, WNOHANG ) == m_viewerPid;
					if( !exited )
					{
						std::this_thread::sleep_for( std::chrono::milliseconds( 50 ) );
					}
				}
				if( !exited )
				{
					kill( m_viewerPid, SIGKILL );
					waitpid( m_viewerPid, &status, 0 );
				}
				m_viewerPid = 0;
			}
			stopOutputThread();
		}

#endif // IECOREMOONRAY_ARRAS

		// Called with the lock held.
		void renderBatch()
		{
			static std::atomic<int> g_count( 0 );
			const std::filesystem::path scenePath =
				std::filesystem::temp_directory_path() /
				fmt::format( "gaffermoonray-{}-{}.rdlb", getpid(), g_count++ )
			;
			rdl2::writeSceneToFile( m_context, scenePath.string(), false, true );

			string command = "moonray";
			if( const char *c = getenv( "GAFFERMOONRAY_MOONRAY" ) )
			{
				if( *c )
				{
					command = c;
				}
			}
			// MoonRay always writes the beauty to `-out` (default "scene.exr" in the
			// working directory) as well as to the RenderOutputs : send it to a
			// temporary file instead.
			std::filesystem::path defaultOutputPath = scenePath;
			defaultOutputPath.replace_extension( ".exr" );
			command = shellQuote( command ) + " -in " + shellQuote( scenePath.string() ) + " -out " + shellQuote( defaultOutputPath.string() ) + " -info";
			string denoiserMode;
			if( !m_denoiseGuidesFile.empty() )
			{
				// The denoiser MoonRay uses for RenderOutputs with `denoise` on.
				static const std::map<string, string> g_modes = { { "optix", "optix" }, { "oidn", "oidn" }, { "oidnCPU", "oidn_cpu" }, { "oidnCUDA", "oidn_cuda" } };
				auto mode = g_modes.find( m_denoiseEngine );
				denoiserMode = mode != g_modes.end() ? mode->second : string( "oidn" );
			}
			command += processArguments();

			FailureOutput failureOutput;
			auto addOutput = [&] ( const string &line ) {
				if( m_denoiseGuidesFile.empty() || line.find( m_denoiseGuidesFile ) == string::npos )
				{
					failureOutput.add( line, defaultOutputPath.string() );
				}
			};

#ifdef _WIN32
			msg( Msg::Info, g_context, "Running : " + command );

			// Gaffer's Python paths and OCIO config are for Gaffer, not MoonRay
			// (`contrib/gafferx/bin/moonray.sh` clears them on Linux).
			std::map<string, string> environment = { { "OCIO", "" }, { "PYTHONPATH", "" }, { "PYTHONHOME", "" } };
			if( !denoiserMode.empty() )
			{
				environment["MOONRAY_DENOISER_MODE"] = denoiserMode;
			}
			const int status = static_cast<int>( WindowsProcess::run( command, environment, addOutput ) );
			const bool succeeded = status == 0;
#else
			if( !denoiserMode.empty() )
			{
				command = "MOONRAY_DENOISER_MODE=" + denoiserMode + " " + command;
			}
			command += " 2>&1";

			msg( Msg::Info, g_context, "Running : " + command );

			FILE *pipe = popen( command.c_str(), "r" );
			if( !pipe )
			{
				throw IECore::Exception( "Failed to run MoonRay : " + command );
			}
			char buffer[4096];
			while( fgets( buffer, sizeof( buffer ), pipe ) )
			{
				addOutput( buffer );
			}
			const int status = pclose( pipe );
			const bool succeeded = status != -1 && WIFEXITED( status ) && WEXITSTATUS( status ) == 0;
#endif

			std::error_code ec;
			std::filesystem::remove( defaultOutputPath, ec );
			if( !m_denoiseGuidesFile.empty() )
			{
				std::filesystem::remove( m_denoiseGuidesFile, ec );
			}
			if( !getenv( "GAFFERMOONRAY_KEEP_SCENE" ) )
			{
				std::filesystem::remove( scenePath, ec );
			}
			else
			{
				msg( Msg::Info, g_context, "Kept scene : " + scenePath.string() );
			}

			if( !succeeded )
			{
				const string description = failureOutput.describe( status );
				msg( Msg::Error, g_context, "MoonRay " + description );
				throw IECore::Exception( fmt::format( "MoonRay failed (status {}) : {}", status, command ) );
			}

			convertIDFiles();
		}

		// MoonRay writes `float id` and `float instanceID` outputs as numbers :
		// in their files, they become the bits of Gaffer's `uint32_t` IDs, as
		// the display driver path does (see `renderInteractive()`).
		void convertIDFiles()
		{
			std::map<string, std::set<string>> idChannels;
			for( const auto &[name, output] : m_outputs )
			{
				const OutputAlgo::AOV aov = OutputAlgo::parse( name, output.get() );
				if( aov.id && output->getType() == "exr" )
				{
					const BoolData *halfFloat = output->parametersData()->member<BoolData>( "halfFloat" );
					if( halfFloat && halfFloat->readable() )
					{
						msg( Msg::Warning, g_context, fmt::format( "Output \"{}\" : IDs need full float channels, not half", name.string() ) );
						continue;
					}
					idChannels[output->getName()].insert( aov.layerName );
				}
			}
			for( const auto &[fileName, channels] : idChannels )
			{
				convertIDFile( fileName, channels );
			}
		}

		void convertIDFile( const string &fileName, const std::set<string> &channels )
		{
			auto input = OIIO::ImageInput::open( fileName );
			if( !input )
			{
				msg( Msg::Warning, g_context, fmt::format( "Can't read \"{}\" to convert its IDs : {}", fileName, OIIO::geterror() ) );
				return;
			}
			const OIIO::ImageSpec spec = input->spec();
			vector<int> idChannels;
			for( int c = 0; c < spec.nchannels; ++c )
			{
				if( channels.count( spec.channelnames[c] ) )
				{
					idChannels.push_back( c );
				}
			}
			if( idChannels.empty() || spec.deep )
			{
				return;
			}
			vector<float> pixels( (size_t)spec.image_pixels() * spec.nchannels );
			if( !input->read_image( 0, 0, 0, spec.nchannels, OIIO::TypeDesc::FLOAT, pixels.data() ) )
			{
				msg( Msg::Warning, g_context, fmt::format( "Can't read \"{}\" to convert its IDs : {}", fileName, input->geterror() ) );
				return;
			}
			input->close();

			for( size_t i = 0, n = spec.image_pixels(); i < n; ++i )
			{
				for( int c : idChannels )
				{
					float &v = pixels[i * spec.nchannels + c];
					// Pixels with nothing in them are infinite (closest filter).
					const uint32_t id = v > 0.0f && v < 4294967040.0f ? static_cast<uint32_t>( v + 0.5f ) : 0;
					std::memcpy( &v, &id, sizeof( id ) );
				}
			}

			const string tmpFileName = fileName + ".ids.exr";
			auto output = OIIO::ImageOutput::create( tmpFileName );
			if( !output || !output->open( tmpFileName, spec ) || !output->write_image( OIIO::TypeDesc::FLOAT, pixels.data() ) || !output->close() )
			{
				msg( Msg::Warning, g_context, fmt::format( "Can't write \"{}\" with its IDs converted : {}", fileName, output ? output->geterror() : OIIO::geterror() ) );
				std::error_code ec;
				std::filesystem::remove( tmpFileName, ec );
				return;
			}
#ifdef _WIN32
			// Windows can't replace a file that is open, as Gaffer has it when it
			// is viewing the image. But we can write to it.
			std::error_code ec;
			std::filesystem::rename( tmpFileName, fileName, ec );
			if( ec )
			{
				bool copied = false;
				{
					std::ifstream in( tmpFileName, std::ios::binary );
					std::ofstream out( fileName, std::ios::binary | std::ios::trunc );
					copied = in && out && out << in.rdbuf() && out.flush();
				}
				if( !copied )
				{
					msg( Msg::Warning, g_context, fmt::format( "Can't write \"{}\" with its IDs converted : {}", fileName, ec.message() ) );
				}
				std::filesystem::remove( tmpFileName, ec );
			}
#else
			std::filesystem::rename( tmpFileName, fileName );
#endif
		}

		const RenderType m_renderType;
		const std::string m_fileName;
		IECore::MessageHandlerPtr m_messageHandler;

		std::mutex m_mutex;
		rdl2::SceneContext m_context;

		std::string m_cameraName;
		std::map<InternedString, ConstObjectPtr> m_options;
		std::map<InternedString, ConstOutputPtr> m_outputs;
		std::unordered_map<string, CameraEntry> m_cameras;
		vector<std::unique_ptr<LightEntry>> m_lights;
		vector<std::unique_ptr<GeometryEntry>> m_geometry;
		std::map<IECore::MurmurHash, std::unique_ptr<InstancePrototype>> m_prototypes;
		ShaderCache m_shaderCache;
		TextureCache m_textureCache;
		bool m_membershipChanged = true;

		// What the sets and layer hold.
		struct LayerEntry
		{
			rdl2::Geometry *geometry;
			rdl2::Material *material;
			rdl2::Displacement *displacement;
			rdl2::LightSet *lightSet;
			rdl2::ShadowSet *shadowSet;
			rdl2::VolumeShader *volumeShader = nullptr;
			bool operator==( const LayerEntry &other ) const
			{
				return
					geometry == other.geometry && material == other.material && displacement == other.displacement &&
					lightSet == other.lightSet && shadowSet == other.shadowSet && volumeShader == other.volumeShader
				;
			}
		};

		// The LightSet for `links` : the shared one for unlinked objects. Sets
		// are named after their lights, and only written when those change.
		rdl2::LightSet *linkedLightSet( const LightLinks &links, rdl2::LightSet *allLights )
		{
			if( !links.lightsLinked )
			{
				return allLights;
			}
			return lightSet<rdl2::LightSet>( "LightSet", "lightSet:", links.lights );
		}

		// The ShadowSet for `links`, which lists the lights the object casts
		// no shadow from : all others than its shadowed lights.
		// The lights a geometry casts no shadow from : those its shadow links leave
		// out, and `shadowless` ones.
		rdl2::ShadowSet *linkedShadowSet( const LightLinks &links, const vector<rdl2::Light *> &allLights, const vector<rdl2::Light *> &shadowless )
		{
			vector<rdl2::Light *> unshadowed;
			if( links.shadowsLinked )
			{
				const std::unordered_set<rdl2::Light *> shadowed( links.shadowedLights.begin(), links.shadowedLights.end() );
				for( rdl2::Light *light : allLights )
				{
					if( !shadowed.count( light ) )
					{
						unshadowed.push_back( light );
					}
				}
			}
			for( rdl2::Light *light : shadowless )
			{
				if( std::find( unshadowed.begin(), unshadowed.end(), light ) == unshadowed.end() )
				{
					unshadowed.push_back( light );
				}
			}
			if( unshadowed.empty() )
			{
				return nullptr;
			}
			std::sort( unshadowed.begin(), unshadowed.end(), [] ( rdl2::Light *a, rdl2::Light *b ) { return a->getName() < b->getName(); } );
			return lightSet<rdl2::ShadowSet>( "ShadowSet", "shadowSet:", unshadowed );
		}

		template<typename T>
		T *lightSet( const string &className, const string &prefix, const vector<rdl2::Light *> &lights )
		{
			IECore::MurmurHash h;
			for( rdl2::Light *light : lights )
			{
				h.append( light->getName() );
			}
			T *set = createOrGet( className, prefix + h.toString() )->template asA<T>();
			auto &contents = m_linkSetContents[set];
			if( contents != lights )
			{
				rdl2::SceneObject::UpdateGuard guard( set );
				set->clear();
				for( rdl2::Light *light : lights )
				{
					set->add( light );
				}
				contents = lights;
			}
			return set;
		}
		std::unordered_map<rdl2::LightSet *, vector<rdl2::Light *>> m_linkSetContents;
		vector<rdl2::Light *> m_lightSetContents;
		vector<LayerEntry> m_layerContents;

		// Interactive renders.
		std::filesystem::path m_sessionDirectory;
		string m_denoiseGuidesFile;
		string m_denoiseEngine;
		std::unique_ptr<InteractiveSession> m_session;
#if IECOREMOONRAY_ARRAS
		string m_viewerOutput;
		pid_t m_viewerPid = 0;
		std::thread m_outputThread;
		std::atomic<bool> m_stopOutput = false;
		// Guards waiting for the viewer, which the output thread does when
		// the viewer closes its output.
		std::mutex m_viewerReapMutex;
		bool m_viewerReaped = false;
		bool m_stopReaping = false;
#else
		bool m_interactiveReported = false;
#endif
		bool m_outputsReported = false;
		// RenderOutputs for `ieDisplay` outputs, by object name.
		std::map<string, ConstOutputPtr> m_displayRenderOutputs;

		static Renderer::TypeDescription<MoonRayRenderer> g_typeDescription;

};

Renderer::TypeDescription<MoonRayRenderer> MoonRayRenderer::g_typeDescription( "MoonRay" );

MoonRayObject::~MoonRayObject()
{
	if( m_entry || m_lightEntry )
	{
		m_renderer->removed( m_entry, m_lightEntry );
	}
	else if( m_lightFilter )
	{
		m_renderer->lightFilterRemoved( m_lightFilter );
	}
}

void MoonRayObject::link( const IECore::InternedString &type, const Renderer::ConstObjectSetPtr &objects )
{
	if( m_lightEntry && type == g_lightFiltersLinkType )
	{
		// In the order of their names, so the scene doesn't depend on the set's order.
		rdl2::SceneObjectVector filters;
		if( objects )
		{
			for( const auto &o : *objects )
			{
				if( auto f = dynamic_cast<const MoonRayObject *>( o.get() ); f && f->lightFilter() )
				{
					filters.push_back( f->lightFilter() );
				}
			}
		}
		std::sort( filters.begin(), filters.end(), [] ( auto a, auto b ) { return a->getName() < b->getName(); } );
		std::lock_guard<std::mutex> lock( m_renderer->mutex() );
		rdl2::Light *light = m_lightEntry->light;
		if( light->get<rdl2::SceneObjectVector>( "light_filters" ) != filters )
		{
			rdl2::SceneObject::UpdateGuard guard( light );
			light->set( "light_filters", filters );
		}
		return;
	}
	if( !m_entry )
	{
		return;
	}
	std::lock_guard<std::mutex> lock( m_renderer->mutex() );
	m_renderer->link( m_entry, type, objects );
}

void MoonRayObject::assignInstanceID( uint32_t id )
{
	if( !m_entry )
	{
		return;
	}
	std::lock_guard<std::mutex> lock( m_renderer->mutex() );
	m_renderer->assignInstanceID( m_entry->geometry, id );
}

void MoonRayObject::assignID( uint32_t id )
{
	if( !m_entry )
	{
		return;
	}
	std::lock_guard<std::mutex> lock( m_renderer->mutex() );
	m_renderer->assignID( m_entry->geometry, id );
}

void MoonRayObject::transform( const Renderer::TransformSamples &samples, const Renderer::SampleTimes &times )
{
	std::lock_guard<std::mutex> lock( m_renderer->mutex() );
	if( m_lightFilter && !const_cast<rdl2::SceneClass &>( m_object->getSceneClass() ).hasAttribute( "node_xform" ) )
	{
		// Filters such as DecayLightFilter work in their light's space.
		return;
	}
	rdl2::SceneObject::UpdateGuard guard( m_object );
	if( samples.size() == 1 )
	{
		// Sets both motion steps.
		m_object->set( "node_xform", DataAlgo::convert( m_correction * samples[0] ) );
	}
	else
	{
		// MoonRay has two motion steps, at the shutter's open and close (see
		// `buildScene()`) : the first and last samples. Any between are ignored.
		m_object->set( "node_xform", DataAlgo::convert( m_correction * samples.front() ), rdl2::TIMESTEP_BEGIN );
		m_object->set( "node_xform", DataAlgo::convert( m_correction * samples.back() ), rdl2::TIMESTEP_END );
	}
	if( m_lightEntry && m_lightEntry->light != m_object )
	{
		// A mesh light : its MeshLight places the geometry's points as the geometry does.
		rdl2::SceneObject::UpdateGuard lightGuard( m_lightEntry->light );
		m_lightEntry->light->set( "node_xform", m_object->get<rdl2::Mat4d>( "node_xform", rdl2::TIMESTEP_BEGIN ), rdl2::TIMESTEP_BEGIN );
		m_lightEntry->light->set( "node_xform", m_object->get<rdl2::Mat4d>( "node_xform", rdl2::TIMESTEP_END ), rdl2::TIMESTEP_END );
	}
}

// Sets `object`'s parameters from `shader`, which replaces `previous` : those
// `previous` had and `shader` hasn't go back to their defaults. Attributes no
// shader sets (transforms, light filter lists) are left as they are.
void updateParameters( rdl2::SceneObject *object, const Shader *shader, const Shader *previous, TextureCache *textureCache )
{
	if( previous )
	{
		const rdl2::SceneClass &sceneClass = object->getSceneClass();
		for( const auto &[name, value] : previous->parameters() )
		{
			if( shader->parameters().count( name ) )
			{
				continue;
			}
			const rdl2::Attribute *attribute = nullptr;
			try
			{
				attribute = sceneClass.getAttribute( name.string() );
			}
			catch( const std::exception & )
			{
				// Not a MoonRay parameter : setParameters() warned about it.
				continue;
			}
			if( attribute->getType() != rdl2::TYPE_SCENE_OBJECT && attribute->getType() != rdl2::TYPE_SCENE_OBJECT_VECTOR && attribute->getType() != rdl2::TYPE_SCENE_OBJECT_INDEXABLE )
			{
				object->resetToDefault( attribute );
			}
		}
	}
	ShaderNetworkAlgo::setParameters( object, shader, textureCache );
}

bool MoonRayObject::lightAttributes( const MoonRayAttributes *attributes )
{
	const ShaderNetwork *network = attributes->lightShader();
	const Shader *shader = network ? network->outputShader() : nullptr;
	rdl2::Light *light = m_lightEntry->light;
	if( !shader || shader->getName() != light->getSceneClass().getName() || attributes->lightCorrection() != m_correction )
	{
		// Another type of light, or none : it must be made again.
		return false;
	}

	std::lock_guard<std::mutex> lock( m_renderer->mutex() );
	const ShaderNetwork *previous = m_lightEntry->network.get();
	const bool muted = attributes->lightMuted();
	if( !previous || *previous != *network || muted != m_lightEntry->muted )
	{
		rdl2::SceneObject::UpdateGuard guard( light );
		// Muting sets `on`, which the shader may not.
		light->resetToDefault( "on" );
		updateParameters( light, shader, previous ? previous->outputShader() : nullptr, m_renderer->textureCache() );
		if( muted )
		{
			light->set( "on", false );
		}
	}
	m_lightEntry->network = network;
	m_lightEntry->muted = muted;
	if( attributes->lightCastsShadows() != m_lightEntry->castsShadows )
	{
		// ShadowSets are made with the layer.
		m_lightEntry->castsShadows = attributes->lightCastsShadows();
		m_renderer->membershipChanged();
	}
	return true;
}

bool MoonRayObject::lightFilterAttributes( const MoonRayAttributes *attributes )
{
	const ShaderNetwork *network = attributes->lightFilterShader();
	const Shader *shader = network ? network->outputShader() : nullptr;
	if( !shader || shader->getName() != m_lightFilter->getSceneClass().getName() )
	{
		return false;
	}

	std::lock_guard<std::mutex> lock( m_renderer->mutex() );
	const ShaderNetwork *previous = m_lightFilterNetwork.get();
	if( !previous || *previous != *network )
	{
		rdl2::SceneObject::UpdateGuard guard( m_lightFilter );
		updateParameters( m_lightFilter, shader, previous ? previous->outputShader() : nullptr, m_renderer->textureCache() );
	}
	m_lightFilterNetwork = network;
	return true;
}

bool MoonRayObject::attributes( const Renderer::AttributesInterface *attributes )
{
	auto moonRayAttributes = static_cast<const MoonRayAttributes *>( attributes );
	if( m_lightEntry && !m_entry )
	{
		// Lights are updated in place while they keep their type.
		return lightAttributes( moonRayAttributes );
	}
	if( m_lightFilter )
	{
		return lightFilterAttributes( moonRayAttributes );
	}
	if( !m_entry || m_lightEntry )
	{
		// Cameras and mesh lights : edits need a new object.
		return false;
	}
	std::lock_guard<std::mutex> lock( m_renderer->mutex() );
	if( !m_renderer->sameInstanceAttributes( m_entry, moonRayAttributes ) )
	{
		// Another prototype, or none : the object must be made again.
		return false;
	}
	const MoonRayAttributes *previous = m_entry->attributes.get();
	// Setting a geometry's attributes marks it as changed, which makes an
	// interactive render reload the whole scene : only set them if they differ.
	if( !previous || !previous->sameGeometryAttributes( *moonRayAttributes ) )
	{
		moonRayAttributes->apply( m_entry->geometry );
	}
	if( !previous || !previous->sameUserAttributes( *moonRayAttributes ) )
	{
		m_renderer->applyUserAttributes( m_entry, moonRayAttributes );
	}
	if(
		!previous || previous->surface() != moonRayAttributes->surface() || previous->displacement() != moonRayAttributes->displacement() ||
		previous->volumeNetwork() != moonRayAttributes->volumeNetwork()
	)
	{
		m_renderer->membershipChanged();
	}
	m_entry->attributes = moonRayAttributes;
	return true;
}

} // namespace
