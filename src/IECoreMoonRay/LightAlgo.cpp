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

#include "LightAlgo.h"

#include "IECore/MessageHandler.h"
#include "IECore/SimpleTypedData.h"
#include "IECore/Spline.h"

#include "boost/algorithm/string/predicate.hpp"

#include "fmt/format.h"

#include "OpenImageIO/imageio.h"

#include "tbb/parallel_for.h"

#include <algorithm>
#include <cmath>
#include <filesystem>

#ifdef _WIN32
#include <process.h>
#else
#include <unistd.h>
#endif

using namespace std;
using namespace Imath;
using namespace IECore;
using namespace IECoreScene;

namespace
{

const char *g_context = "IECoreMoonRay::LightAlgo";

// The radius of `treatAsPoint` and `treatAsLine` lights.
const float g_pointRadius = 1e-4f;

template<typename T>
T parameterValue( const Shader *shader, const char *name, const T &defaultValue )
{
	if( auto d = shader->parametersData()->member<TypedData<T>>( name ) )
	{
		return d->readable();
	}
	if constexpr( std::is_same_v<T, Color3f> )
	{
		// Some USD files author `float3` instead of `color3f`.
		if( auto d = shader->parametersData()->member<V3fData>( name ) )
		{
			return Color3f( d->readable() );
		}
	}
	return defaultValue;
}

void setParameter( Shader *shader, const char *name, const DataPtr &value )
{
	shader->parameters()[name] = value;
}

// USD's `diffuse` and `specular` are multipliers; MoonRay only has visibility
// switches.
// UsdLuxLightAPI's `sizeFactor` for a DistantLight : the solid-angle-like factor
// a normalised light's radiance is divided by.
float distantLightSizeFactor( float angle )
{
	const float thetaMax = std::clamp( angle * float( M_PI ) / 360.0f, 0.0f, float( M_PI ) );
	if( thetaMax == 0.0f )
	{
		return 1.0f;
	}
	const float s = std::sin( thetaMax );
	return thetaMax <= float( M_PI_2 ) ? s * s * float( M_PI ) : ( 2.0f - s * s ) * float( M_PI );
}

void transferContribution( const Shader *usdLight, const char *usdName, std::initializer_list<const char *> moonRayNames, Shader *shader )
{
	const float value = parameterValue( usdLight, usdName, 1.0f );
	if( value == 1.0f )
	{
		return;
	}
	if( value != 0.0f )
	{
		msg( Msg::Warning, g_context, fmt::format( "{}.{} : only 0 and 1 are supported, using 1", usdLight->getName(), usdName ) );
		return;
	}
	for( const char *name : moonRayNames )
	{
		setParameter( shader, name, new BoolData( false ) );
	}
}

// Dome textures in other formats than lat-long, which is all MoonRay's
// EnvLight takes, are resampled into a lat-long image at render time.

std::filesystem::path domeCacheDirectory()
{
	std::filesystem::path base;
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
		base = std::filesystem::path( h ) / ".cache";
	}
	else
	{
		base = std::filesystem::temp_directory_path();
	}
	return base / "gaffermoonray" / "dome";
}

// The direction EnvLight shows at lat-long position ( u, v ), v = 0 at the
// top row : v = 0 is +Y, u = 0 -Z, u = 0.25 +X, u = 0.5 +Z (the same as
// Arnold and Gaffer's Cycles domes, `checks/dome_orientation.py`).
V3f latLongDirection( float u, float v )
{
	const float theta = M_PI * v;
	const float phi = 2.0f * M_PI * u;
	return V3f( sin( theta ) * sin( phi ), cos( theta ), -sin( theta ) * cos( phi ) );
}

// The position in a mirrored ball image ( x right, y down, 0 to 1 ) that
// reflects `direction`, for a ball photographed from +Z with +Y up (as
// Arnold and Gaffer's Cycles domes read UsdLux's mirroredBall).
V2f mirroredBallPosition( const V3f &direction )
{
	// The ball's normal is halfway between the reflected direction and the
	// direction back to the camera.
	V3f n = direction + V3f( 0, 0, 1 );
	const float length = n.length();
	n = length > 1e-6f ? n / length : V3f( 1, 0, 0 );
	return V2f( 0.5f * ( n.x + 1.0f ), 0.5f * ( 1.0f - n.y ) );
}

// A lat-long copy of the mirrored ball image `source`, in the dome cache;
// made again when `source` is newer. Empty if it can't be made.
string latLongFromMirroredBall( const string &source )
{
	namespace fs = std::filesystem;
	std::error_code ec;
	const fs::path sourcePath( source );
	const auto sourceTime = fs::last_write_time( sourcePath, ec );
	if( ec )
	{
		msg( Msg::Warning, g_context, fmt::format( "Can't read DomeLight texture \"{}\"", source ) );
		return string();
	}
	fs::path result = domeCacheDirectory() / sourcePath.relative_path();
	// "2" : made with the orientation fixed on 2026-12-26, so earlier copies aren't used.
	result += ".latlong2.exr";
	if( fs::exists( result, ec ) && fs::last_write_time( result, ec ) >= sourceTime )
	{
		return result.string();
	}

	auto input = OIIO::ImageInput::open( source );
	if( !input )
	{
		msg( Msg::Warning, g_context, fmt::format( "Can't read DomeLight texture \"{}\" : {}", source, OIIO::geterror() ) );
		return string();
	}
	const OIIO::ImageSpec inSpec = input->spec();
	const int channels = std::min( inSpec.nchannels, 4 );
	vector<float> in( (size_t)inSpec.width * inSpec.height * channels );
	if( !input->read_image( 0, 0, 0, channels, OIIO::TypeDesc::FLOAT, in.data() ) )
	{
		msg( Msg::Warning, g_context, fmt::format( "Can't read DomeLight texture \"{}\" : {}", source, input->geterror() ) );
		return string();
	}
	input->close();

	// Bilinear, clamped at the borders.
	auto sample = [&] ( V2f p, float *out ) {
		const float x = std::clamp( p.x * inSpec.width - 0.5f, 0.0f, (float)inSpec.width - 1.0f );
		const float y = std::clamp( p.y * inSpec.height - 0.5f, 0.0f, (float)inSpec.height - 1.0f );
		const int x0 = (int)x, y0 = (int)y;
		const int x1 = std::min( x0 + 1, inSpec.width - 1 ), y1 = std::min( y0 + 1, inSpec.height - 1 );
		const float fx = x - x0, fy = y - y0;
		for( int c = 0; c < channels; ++c )
		{
			auto at = [&] ( int px, int py ) { return in[( (size_t)py * inSpec.width + px ) * channels + c]; };
			out[c] += ( at( x0, y0 ) * ( 1 - fx ) + at( x1, y0 ) * fx ) * ( 1 - fy ) + ( at( x0, y1 ) * ( 1 - fx ) + at( x1, y1 ) * fx ) * fy;
		}
	};

	// Twice as wide as high, as tall as the ball, 2 x 2 samples a pixel.
	const int height = std::max( inSpec.height, 16 );
	const int width = 2 * height;
	vector<float> out( (size_t)width * height * channels, 0.0f );
	tbb::parallel_for( 0, height, [&] ( int y ) {
		for( int x = 0; x < width; ++x )
		{
			float *pixel = &out[( (size_t)y * width + x ) * channels];
			for( int j = 0; j < 2; ++j )
			{
				for( int i = 0; i < 2; ++i )
				{
					sample( mirroredBallPosition( latLongDirection( ( x + 0.25f + 0.5f * i ) / width, ( y + 0.25f + 0.5f * j ) / height ) ), pixel );
				}
			}
			for( int c = 0; c < channels; ++c )
			{
				pixel[c] *= 0.25f;
			}
		}
	} );

	fs::create_directories( result.parent_path(), ec );
	// OpenImageIO picks the format from the extension.
	fs::path temporary = result;
	temporary.replace_extension( fmt::format( "{}.tmp.exr", getpid() ) );
	auto output = OIIO::ImageOutput::create( temporary.string() );
	OIIO::ImageSpec outSpec( width, height, channels, OIIO::TypeDesc::FLOAT );
	outSpec.attribute( "compression", "zip" );
	if( !output || !output->open( temporary.string(), outSpec ) || !output->write_image( OIIO::TypeDesc::FLOAT, out.data() ) || !output->close() )
	{
		msg( Msg::Warning, g_context, fmt::format( "Can't write \"{}\"", temporary.string() ) );
		fs::remove( temporary, ec );
		return string();
	}
	fs::rename( temporary, result, ec );
	if( ec )
	{
		fs::remove( temporary, ec );
		return string();
	}
	return result.string();
}

} // namespace

Color3f IECoreMoonRay::LightAlgo::blackbody( float kelvins )
{
	// The same as GafferCycles' `blackbody()` : a table from
	// `UsdLuxBlackbodyTemperatureAsRgb()`, in turn from Colour Rendering of
	// Spectra by John Walker.
	static SplinefColor3f g_spline(
		CubicBasisf::catmullRom(),
		{
			{  1000.0f, Color3f( 1.000000f, 0.027490f, 0.000000f ) },
			{  1000.0f, Color3f( 1.000000f, 0.027490f, 0.000000f ) },
			{  1500.0f, Color3f( 1.000000f, 0.149664f, 0.000000f ) },
			{  2000.0f, Color3f( 1.000000f, 0.256644f, 0.008095f ) },
			{  2500.0f, Color3f( 1.000000f, 0.372033f, 0.067450f ) },
			{  3000.0f, Color3f( 1.000000f, 0.476725f, 0.153601f ) },
			{  3500.0f, Color3f( 1.000000f, 0.570376f, 0.259196f ) },
			{  4000.0f, Color3f( 1.000000f, 0.653480f, 0.377155f ) },
			{  4500.0f, Color3f( 1.000000f, 0.726878f, 0.501606f ) },
			{  5000.0f, Color3f( 1.000000f, 0.791543f, 0.628050f ) },
			{  5500.0f, Color3f( 1.000000f, 0.848462f, 0.753228f ) },
			{  6000.0f, Color3f( 1.000000f, 0.898581f, 0.874905f ) },
			{  6500.0f, Color3f( 1.000000f, 0.942771f, 0.991642f ) },
			{  7000.0f, Color3f( 0.906947f, 0.890456f, 1.000000f ) },
			{  7500.0f, Color3f( 0.828247f, 0.841838f, 1.000000f ) },
			{  8000.0f, Color3f( 0.765791f, 0.801896f, 1.000000f ) },
			{  8500.0f, Color3f( 0.715255f, 0.768579f, 1.000000f ) },
			{  9000.0f, Color3f( 0.673683f, 0.740423f, 1.000000f ) },
			{  9500.0f, Color3f( 0.638992f, 0.716359f, 1.000000f ) },
			{ 10000.0f, Color3f( 0.609681f, 0.695588f, 1.000000f ) },
			{ 10000.0f, Color3f( 0.609681f, 0.695588f, 1.000000f ) },
		}
	);

	Color3f c = g_spline( kelvins );
	c /= c.dot( V3f( 0.2126f, 0.7152f, 0.0722f ) );
	return Color3f( std::max( c[0], 0.0f ), std::max( c[1], 0.0f ), std::max( c[2], 0.0f ) );
}

ShaderPtr IECoreMoonRay::LightAlgo::convertUSDLight( const Shader *usdLight, M44f &correction )
{
	correction = M44f();
	if( usdLight->getType() != "light" )
	{
		return nullptr;
	}

	const string &type = usdLight->getName();
	const bool shaped = usdLight->parametersData()->member<FloatData>( "shaping:cone:angle" ) && ( type == "DiskLight" || type == "SphereLight" || type == "RectLight" );
	const float coneAngle = parameterValue( usdLight, "shaping:cone:angle", 90.0f );

	string className;
	if( type == "DomeLight" || type == "DomeLight_1" )
	{
		className = "EnvLight";
	}
	else if( type == "DistantLight" || type == "RectLight" || type == "SphereLight" || type == "DiskLight" || type == "CylinderLight" || type == "MeshLight" || type == "PortalLight" )
	{
		className = type;
	}
	else
	{
		msg( Msg::Warning, g_context, fmt::format( "Unsupported USD light type \"{}\"", type ) );
		return nullptr;
	}

	// As MoonRay's Hydra delegate does : a cone angle below 90 degrees makes
	// a SpotLight. Wider cones are no different from the unshaped light.
	const bool spot = shaped && coneAngle < 90.0f;
	if( spot )
	{
		className = "SpotLight";
	}

	ShaderPtr result = new Shader( className, "moonray:light" );

	// Colour, intensity and exposure.

	Color3f color = parameterValue( usdLight, "color", Color3f( 1.0f ) );
	if( parameterValue( usdLight, "enableColorTemperature", false ) )
	{
		color *= blackbody( parameterValue( usdLight, "colorTemperature", 6500.0f ) );
	}
	setParameter( result.get(), "color", new Color3fData( color ) );
	setParameter( result.get(), "intensity", new FloatData( parameterValue( usdLight, "intensity", 1.0f ) ) );
	setParameter( result.get(), "exposure", new FloatData( parameterValue( usdLight, "exposure", 0.0f ) ) );

	if( className != "EnvLight" && className != "DistantLight" )
	{
		// USD's default is unnormalised, MoonRay's normalised. MoonRay's
		// normalised lights are also divided by the square of the scene
		// scale, which USD doesn't have.
		setParameter( result.get(), "normalized", new BoolData( parameterValue( usdLight, "normalize", false ) ) );
		setParameter( result.get(), "apply_scene_scale", new BoolData( false ) );
	}

	transferContribution(
		usdLight, "diffuse", { "visible_diffuse_reflection", "visible_diffuse_transmission" }, result.get()
	);
	transferContribution(
		usdLight, "specular",
		{ "visible_glossy_reflection", "visible_glossy_transmission", "visible_mirror_reflection", "visible_mirror_transmission" },
		result.get()
	);

	if( className == "EnvLight" )
	{
		// Gaffer's other renderers show a DomeLight to the camera, as Hydra
		// does. MoonRay lights follow the `lights_visible_in_camera` scene
		// variable by default, which is off.
		setParameter( result.get(), "visible_in_camera", new IntData( 1 ) );
	}

	// Shapes.

	if( type == "DistantLight" )
	{
		const float angle = parameterValue( usdLight, "angle", 0.53f );
		setParameter( result.get(), "angular_extent", new FloatData( angle ) );
		// MoonRay's normalised distant light gives a white Lambert surface the
		// light's radiance, so its illuminance is pi x intensity. UsdLux's gives
		// an illuminance of intensity : divide by its size factor here instead.
		setParameter( result.get(), "normalized", new BoolData( false ) );
		if( parameterValue( usdLight, "normalize", false ) )
		{
			setParameter( result.get(), "intensity", new FloatData( parameterValue( usdLight, "intensity", 1.0f ) / distantLightSizeFactor( angle ) ) );
		}
	}
	else if( ( type == "RectLight" && !spot ) || type == "PortalLight" )
	{
		setParameter( result.get(), "width", new FloatData( parameterValue( usdLight, "width", 1.0f ) ) );
		setParameter( result.get(), "height", new FloatData( parameterValue( usdLight, "height", 1.0f ) ) );
	}
	else if( ( type == "SphereLight" || type == "DiskLight" ) && !spot )
	{
		setParameter( result.get(), "radius", new FloatData( parameterValue( usdLight, "radius", 0.5f ) ) );
		if( type == "SphereLight" && parameterValue( usdLight, "treatAsPoint", false ) )
		{
			// MoonRay has no point lights : a tiny normalised sphere, as Gaffer's
			// Cycles backend makes a normalised point light.
			setParameter( result.get(), "radius", new FloatData( g_pointRadius ) );
			setParameter( result.get(), "normalized", new BoolData( true ) );
		}
	}
	else if( type == "CylinderLight" )
	{
		setParameter( result.get(), "radius", new FloatData( parameterValue( usdLight, "radius", 0.5f ) ) );
		setParameter( result.get(), "height", new FloatData( parameterValue( usdLight, "length", 1.0f ) ) );
		if( parameterValue( usdLight, "treatAsLine", false ) )
		{
			// A thin normalised cylinder, as for `treatAsPoint`.
			setParameter( result.get(), "radius", new FloatData( g_pointRadius ) );
			setParameter( result.get(), "normalized", new BoolData( true ) );
		}
		// USD's cylinder lies along X, MoonRay's along Y : rotate -90 degrees
		// about Z, as MoonRay's Hydra delegate does.
		correction = M44f(
			0, -1, 0, 0,
			1, 0, 0, 0,
			0, 0, 1, 0,
			0, 0, 0, 1
		);
	}

	if( spot )
	{
		// Cone angles are full angles in MoonRay, half angles in USD. The
		// inner angle follows USD's softness, as in MoonRay's Hydra delegate.
		setParameter( result.get(), "outer_cone_angle", new FloatData( 2.0f * coneAngle ) );
		const float softness = parameterValue( usdLight, "shaping:cone:softness", 0.0f );
		float inner = coneAngle;
		if( softness > 0.0f )
		{
			inner = softness < 1.0f ? coneAngle * ( 1.0f - softness ) : 0.0f;
		}
		setParameter( result.get(), "inner_cone_angle", new FloatData( 2.0f * inner ) );

		float lensRadius;
		if( type == "RectLight" )
		{
			const float area = parameterValue( usdLight, "width", 1.0f ) * parameterValue( usdLight, "height", 1.0f );
			lensRadius = std::sqrt( area / float( M_PI ) );
		}
		else
		{
			lensRadius = parameterValue( usdLight, "radius", 0.5f );
		}
		setParameter( result.get(), "lens_radius", new FloatData( lensRadius ) );
	}

	if( parameterValue( usdLight, "shaping:focus", 0.0f ) != 0.0f )
	{
		msg( Msg::Warning, g_context, fmt::format( "{} : shaping:focus is not supported", type ) );
	}
	if( !parameterValue( usdLight, "shaping:ies:file", string() ).empty() )
	{
		msg( Msg::Warning, g_context, fmt::format( "{} : IES profiles are not supported", type ) );
	}

	// Measured from the shaded point, as MoonRay's `max_shadow_distance` is.
	const float shadowDistance = parameterValue( usdLight, "shadow:distance", -1.0f );
	if( shadowDistance > 0.0f )
	{
		setParameter( result.get(), "max_shadow_distance", new FloatData( shadowDistance ) );
	}
	if( parameterValue( usdLight, "shadow:color", Color3f( 0.0f ) ) != Color3f( 0.0f ) )
	{
		msg( Msg::Warning, g_context, fmt::format( "{} : shadow:color is not supported", type ) );
	}

	// Textures.

	const string texture = parameterValue( usdLight, "texture:file", string() );
	if( !texture.empty() )
	{
		string mapped = texture;
		const string format = parameterValue( usdLight, "texture:format", string( "automatic" ) );
		if( className == "EnvLight" && format == "mirroredBall" )
		{
			// Resampled into a lat-long copy, which is what EnvLight reads.
			const string latLong = latLongFromMirroredBall( texture );
			if( !latLong.empty() )
			{
				mapped = latLong;
			}
		}
		else if( className == "EnvLight" && format != "automatic" && format != "latlong" )
		{
			msg( Msg::Warning, g_context, fmt::format( "Unsupported DomeLight texture:format \"{}\", using latlong", format ) );
		}
		if( className == "EnvLight" || className == "RectLight" )
		{
			setParameter( result.get(), "texture", new StringData( mapped ) );
		}
		else
		{
			msg( Msg::Warning, g_context, fmt::format( "{} : textures are not supported on spot lights", type ) );
		}
	}

	// MoonRay's own light parameters, as USD's renderer-specific inputs
	// (`inputs:moonray:<name>`) : `moonray:label` names the light in light
	// path expressions (light groups, `C.*<L.'label'>`). They are set last,
	// so they win over the converted ones.
	static const string g_moonRayPrefix = "moonray:";
	for( const auto &[name, value] : usdLight->parameters() )
	{
		if( boost::starts_with( name.string(), g_moonRayPrefix ) && name.string().size() > g_moonRayPrefix.size() )
		{
			setParameter( result.get(), name.string().substr( g_moonRayPrefix.size() ).c_str(), value->copy() );
		}
	}

	return result;
}
