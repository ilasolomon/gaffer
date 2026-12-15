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

#include "IECore/MessageHandler.h"
#include "IECore/SimpleTypedData.h"
#include "IECore/TypeTraits.h"
#include "IECore/VectorTypedData.h"

#include "fmt/format.h"

using namespace std;
using namespace Imath;
using namespace IECore;
using namespace IECoreMoonRay;
namespace rdl2 = scene_rdl2::rdl2;

namespace
{

const char *g_context = "IECoreMoonRay::DataAlgo";

// Conversions from Cortex data to a single rdl2 value
// ===================================================

template<typename T>
bool numericValue( const Data *data, T &result )
{
	switch( data->typeId() )
	{
		case BoolDataTypeId : result = static_cast<const BoolData *>( data )->readable(); return true;
		case IntDataTypeId : result = static_cast<const IntData *>( data )->readable(); return true;
		case UIntDataTypeId : result = static_cast<const UIntData *>( data )->readable(); return true;
		case Int64DataTypeId : result = static_cast<const Int64Data *>( data )->readable(); return true;
		case FloatDataTypeId : result = static_cast<const FloatData *>( data )->readable(); return true;
		case DoubleDataTypeId : result = static_cast<const DoubleData *>( data )->readable(); return true;
		default : return false;
	}
}

// Returns the first `n` components of a vector/colour value, padding with `pad`.
bool componentValues( const Data *data, float *result, int n, float pad )
{
	float v[4] = { pad, pad, pad, pad };
	int count = 0;
	switch( data->typeId() )
	{
		case V2fDataTypeId : { const V2f &x = static_cast<const V2fData *>( data )->readable(); v[0] = x[0]; v[1] = x[1]; count = 2; break; }
		case V2iDataTypeId : { const V2i &x = static_cast<const V2iData *>( data )->readable(); v[0] = x[0]; v[1] = x[1]; count = 2; break; }
		case V3fDataTypeId : { const V3f &x = static_cast<const V3fData *>( data )->readable(); v[0] = x[0]; v[1] = x[1]; v[2] = x[2]; count = 3; break; }
		case V3iDataTypeId : { const V3i &x = static_cast<const V3iData *>( data )->readable(); v[0] = x[0]; v[1] = x[1]; v[2] = x[2]; count = 3; break; }
		case Color3fDataTypeId : { const Color3f &x = static_cast<const Color3fData *>( data )->readable(); v[0] = x[0]; v[1] = x[1]; v[2] = x[2]; count = 3; break; }
		case Color4fDataTypeId : { const Color4f &x = static_cast<const Color4fData *>( data )->readable(); v[0] = x[0]; v[1] = x[1]; v[2] = x[2]; v[3] = x[3]; count = 4; break; }
		default :
		{
			float f;
			if( !numericValue( data, f ) )
			{
				return false;
			}
			// A single number fills every component, as a convenience for
			// colours ("1" meaning white).
			v[0] = v[1] = v[2] = v[3] = f;
			count = 4;
		}
	}
	for( int i = 0; i < n; ++i )
	{
		result[i] = v[i];
	}
	return count > 0;
}

bool matrixValue( const Data *data, rdl2::Mat4d &result )
{
	if( auto m = runTimeCast<const M44fData>( data ) )
	{
		result = DataAlgo::convert( m->readable() );
		return true;
	}
	else if( auto m = runTimeCast<const M44dData>( data ) )
	{
		const M44d &x = m->readable();
		result = rdl2::Mat4d(
			x[0][0], x[0][1], x[0][2], x[0][3],
			x[1][0], x[1][1], x[1][2], x[1][3],
			x[2][0], x[2][1], x[2][2], x[2][3],
			x[3][0], x[3][1], x[3][2], x[3][3]
		);
		return true;
	}
	return false;
}

template<typename T>
void set( rdl2::SceneObject *object, const rdl2::Attribute &attribute, const T &value )
{
	object->set( rdl2::AttributeKey<T>( attribute ), value );
}

bool setScalar( rdl2::SceneObject *object, const rdl2::Attribute &attribute, const Data *value )
{
	switch( attribute.getType() )
	{
		case rdl2::TYPE_BOOL : { bool v; if( !numericValue( value, v ) ) return false; set<rdl2::Bool>( object, attribute, v ); return true; }
		case rdl2::TYPE_INT :
		{
			if( auto s = runTimeCast<const StringData>( value ) )
			{
				// Enum presets may be given by name.
				if( !attribute.isEnumerable() )
				{
					return false;
				}
				set<rdl2::Int>( object, attribute, attribute.getEnumValue( s->readable() ) );
				return true;
			}
			rdl2::Int v; if( !numericValue( value, v ) ) return false; set<rdl2::Int>( object, attribute, v ); return true;
		}
		case rdl2::TYPE_LONG : { rdl2::Long v; if( !numericValue( value, v ) ) return false; set<rdl2::Long>( object, attribute, v ); return true; }
		case rdl2::TYPE_FLOAT : { rdl2::Float v; if( !numericValue( value, v ) ) return false; set<rdl2::Float>( object, attribute, v ); return true; }
		case rdl2::TYPE_DOUBLE : { rdl2::Double v; if( !numericValue( value, v ) ) return false; set<rdl2::Double>( object, attribute, v ); return true; }
		case rdl2::TYPE_STRING :
		{
			auto s = runTimeCast<const StringData>( value );
			if( !s ) return false;
			set<rdl2::String>( object, attribute, s->readable() );
			return true;
		}
		case rdl2::TYPE_RGB : { float v[3]; if( !componentValues( value, v, 3, 0 ) ) return false; set( object, attribute, rdl2::Rgb( v[0], v[1], v[2] ) ); return true; }
		case rdl2::TYPE_RGBA : { float v[4]; if( !componentValues( value, v, 4, 1 ) ) return false; set( object, attribute, rdl2::Rgba( v[0], v[1], v[2], v[3] ) ); return true; }
		case rdl2::TYPE_VEC2F : { float v[2]; if( !componentValues( value, v, 2, 0 ) ) return false; set( object, attribute, rdl2::Vec2f( v[0], v[1] ) ); return true; }
		case rdl2::TYPE_VEC2D : { float v[2]; if( !componentValues( value, v, 2, 0 ) ) return false; set( object, attribute, rdl2::Vec2d( v[0], v[1] ) ); return true; }
		case rdl2::TYPE_VEC3F : { float v[3]; if( !componentValues( value, v, 3, 0 ) ) return false; set( object, attribute, rdl2::Vec3f( v[0], v[1], v[2] ) ); return true; }
		case rdl2::TYPE_VEC3D : { float v[3]; if( !componentValues( value, v, 3, 0 ) ) return false; set( object, attribute, rdl2::Vec3d( v[0], v[1], v[2] ) ); return true; }
		case rdl2::TYPE_VEC4F : { float v[4]; if( !componentValues( value, v, 4, 0 ) ) return false; set( object, attribute, rdl2::Vec4f( v[0], v[1], v[2], v[3] ) ); return true; }
		case rdl2::TYPE_VEC4D : { float v[4]; if( !componentValues( value, v, 4, 0 ) ) return false; set( object, attribute, rdl2::Vec4d( v[0], v[1], v[2], v[3] ) ); return true; }
		case rdl2::TYPE_MAT4D : { rdl2::Mat4d m; if( !matrixValue( value, m ) ) return false; set( object, attribute, m ); return true; }
		case rdl2::TYPE_MAT4F :
		{
			rdl2::Mat4d m; if( !matrixValue( value, m ) ) return false;
			set( object, attribute, rdl2::Mat4f(
				m.vx.x, m.vx.y, m.vx.z, m.vx.w, m.vy.x, m.vy.y, m.vy.z, m.vy.w,
				m.vz.x, m.vz.y, m.vz.z, m.vz.w, m.vw.x, m.vw.y, m.vw.z, m.vw.w
			) );
			return true;
		}
		default :
			return false;
	}
}

template<typename DataType, typename RdlVector, typename F>
bool setVector( rdl2::SceneObject *object, const rdl2::Attribute &attribute, const Data *value, F &&convertElement )
{
	auto d = runTimeCast<const DataType>( value );
	if( !d )
	{
		return false;
	}
	RdlVector v;
	for( const auto &x : d->readable() )
	{
		v.push_back( convertElement( x ) );
	}
	set<RdlVector>( object, attribute, v );
	return true;
}

bool setArray( rdl2::SceneObject *object, const rdl2::Attribute &attribute, const Data *value )
{
	switch( attribute.getType() )
	{
		case rdl2::TYPE_BOOL_VECTOR : return setVector<BoolVectorData, rdl2::BoolVector>( object, attribute, value, [] ( bool x ) { return x; } );
		case rdl2::TYPE_INT_VECTOR : return setVector<IntVectorData, rdl2::IntVector>( object, attribute, value, [] ( int x ) { return x; } );
		case rdl2::TYPE_LONG_VECTOR : return setVector<IntVectorData, rdl2::LongVector>( object, attribute, value, [] ( int x ) { return x; } );
		case rdl2::TYPE_FLOAT_VECTOR :
			return
				setVector<FloatVectorData, rdl2::FloatVector>( object, attribute, value, [] ( float x ) { return x; } ) ||
				setVector<DoubleVectorData, rdl2::FloatVector>( object, attribute, value, [] ( double x ) { return float( x ); } )
			;
		case rdl2::TYPE_DOUBLE_VECTOR :
			return
				setVector<DoubleVectorData, rdl2::DoubleVector>( object, attribute, value, [] ( double x ) { return x; } ) ||
				setVector<FloatVectorData, rdl2::DoubleVector>( object, attribute, value, [] ( float x ) { return x; } )
			;
		case rdl2::TYPE_STRING_VECTOR : return setVector<StringVectorData, rdl2::StringVector>( object, attribute, value, [] ( const string &x ) { return x; } );
		case rdl2::TYPE_RGB_VECTOR :
			return
				setVector<Color3fVectorData, rdl2::RgbVector>( object, attribute, value, [] ( const Color3f &x ) { return rdl2::Rgb( x[0], x[1], x[2] ); } ) ||
				setVector<V3fVectorData, rdl2::RgbVector>( object, attribute, value, [] ( const V3f &x ) { return rdl2::Rgb( x[0], x[1], x[2] ); } )
			;
		case rdl2::TYPE_RGBA_VECTOR : return setVector<Color4fVectorData, rdl2::RgbaVector>( object, attribute, value, [] ( const Color4f &x ) { return rdl2::Rgba( x[0], x[1], x[2], x[3] ); } );
		case rdl2::TYPE_VEC2F_VECTOR : return setVector<V2fVectorData, rdl2::Vec2fVector>( object, attribute, value, [] ( const V2f &x ) { return rdl2::Vec2f( x[0], x[1] ); } );
		case rdl2::TYPE_VEC3F_VECTOR :
			return
				setVector<V3fVectorData, rdl2::Vec3fVector>( object, attribute, value, [] ( const V3f &x ) { return rdl2::Vec3f( x[0], x[1], x[2] ); } ) ||
				setVector<Color3fVectorData, rdl2::Vec3fVector>( object, attribute, value, [] ( const Color3f &x ) { return rdl2::Vec3f( x[0], x[1], x[2] ); } )
			;
		case rdl2::TYPE_MAT4D_VECTOR : return setVector<M44fVectorData, rdl2::Mat4dVector>( object, attribute, value, [] ( const M44f &x ) { return DataAlgo::convert( x ); } );
		default :
			return false;
	}
}

// Conversions from rdl2 defaults to Cortex data
// =============================================

template<typename T>
const T &defaultOf( const rdl2::Attribute &attribute )
{
	return attribute.getDefaultValue<T>();
}

template<typename Result, typename RdlVector, typename F>
DataPtr vectorDefault( const rdl2::Attribute &attribute, F &&convertElement )
{
	typename Result::Ptr result = new Result;
	for( const auto &x : defaultOf<RdlVector>( attribute ) )
	{
		result->writable().push_back( convertElement( x ) );
	}
	return result;
}

} // namespace

namespace IECoreMoonRay::DataAlgo
{

rdl2::Mat4d convert( const M44f &x )
{
	return rdl2::Mat4d(
		x[0][0], x[0][1], x[0][2], x[0][3],
		x[1][0], x[1][1], x[1][2], x[1][3],
		x[2][0], x[2][1], x[2][2], x[2][3],
		x[3][0], x[3][1], x[3][2], x[3][3]
	);
}

DataPtr defaultValue( const rdl2::Attribute &a )
{
	switch( a.getType() )
	{
		case rdl2::TYPE_BOOL : return new BoolData( defaultOf<rdl2::Bool>( a ) );
		case rdl2::TYPE_INT : return new IntData( defaultOf<rdl2::Int>( a ) );
		case rdl2::TYPE_LONG : return new Int64Data( defaultOf<rdl2::Long>( a ) );
		case rdl2::TYPE_FLOAT : return new FloatData( defaultOf<rdl2::Float>( a ) );
		case rdl2::TYPE_DOUBLE : return new DoubleData( defaultOf<rdl2::Double>( a ) );
		case rdl2::TYPE_STRING : return new StringData( defaultOf<rdl2::String>( a ) );
		case rdl2::TYPE_RGB : { const auto &v = defaultOf<rdl2::Rgb>( a ); return new Color3fData( Color3f( v.r, v.g, v.b ) ); }
		case rdl2::TYPE_RGBA : { const auto &v = defaultOf<rdl2::Rgba>( a ); return new Color4fData( Color4f( v.r, v.g, v.b, v.a ) ); }
		case rdl2::TYPE_VEC2F : { const auto &v = defaultOf<rdl2::Vec2f>( a ); return new V2fData( V2f( v.x, v.y ) ); }
		case rdl2::TYPE_VEC2D : { const auto &v = defaultOf<rdl2::Vec2d>( a ); return new V2fData( V2f( v.x, v.y ) ); }
		case rdl2::TYPE_VEC3F : { const auto &v = defaultOf<rdl2::Vec3f>( a ); return new V3fData( V3f( v.x, v.y, v.z ) ); }
		case rdl2::TYPE_VEC3D : { const auto &v = defaultOf<rdl2::Vec3d>( a ); return new V3fData( V3f( v.x, v.y, v.z ) ); }
		case rdl2::TYPE_VEC4F : { const auto &v = defaultOf<rdl2::Vec4f>( a ); return new Color4fData( Color4f( v.x, v.y, v.z, v.w ) ); }
		case rdl2::TYPE_VEC4D : { const auto &v = defaultOf<rdl2::Vec4d>( a ); return new Color4fData( Color4f( v.x, v.y, v.z, v.w ) ); }
		case rdl2::TYPE_MAT4D :
		{
			const auto &m = defaultOf<rdl2::Mat4d>( a );
			return new M44fData( M44f(
				m.vx.x, m.vx.y, m.vx.z, m.vx.w, m.vy.x, m.vy.y, m.vy.z, m.vy.w,
				m.vz.x, m.vz.y, m.vz.z, m.vz.w, m.vw.x, m.vw.y, m.vw.z, m.vw.w
			) );
		}
		case rdl2::TYPE_BOOL_VECTOR : return vectorDefault<BoolVectorData, rdl2::BoolVector>( a, [] ( bool x ) { return x; } );
		case rdl2::TYPE_INT_VECTOR : return vectorDefault<IntVectorData, rdl2::IntVector>( a, [] ( int x ) { return x; } );
		case rdl2::TYPE_FLOAT_VECTOR : return vectorDefault<FloatVectorData, rdl2::FloatVector>( a, [] ( float x ) { return x; } );
		case rdl2::TYPE_STRING_VECTOR : return vectorDefault<StringVectorData, rdl2::StringVector>( a, [] ( const string &x ) { return x; } );
		case rdl2::TYPE_RGB_VECTOR : return vectorDefault<Color3fVectorData, rdl2::RgbVector>( a, [] ( const rdl2::Rgb &x ) { return Color3f( x.r, x.g, x.b ); } );
		case rdl2::TYPE_VEC2F_VECTOR : return vectorDefault<V2fVectorData, rdl2::Vec2fVector>( a, [] ( const rdl2::Vec2f &x ) { return V2f( x.x, x.y ); } );
		case rdl2::TYPE_VEC3F_VECTOR : return vectorDefault<V3fVectorData, rdl2::Vec3fVector>( a, [] ( const rdl2::Vec3f &x ) { return V3f( x.x, x.y, x.z ); } );
		default :
			return nullptr;
	}
}

bool setAttribute( rdl2::SceneObject *object, const rdl2::Attribute &attribute, const IECore::Data *value )
{
	if( !value )
	{
		object->resetToDefault( &attribute );
		return true;
	}

	bool ok = false;
	try
	{
		ok = setScalar( object, attribute, value ) || setArray( object, attribute, value );
	}
	catch( const std::exception &e )
	{
		msg( Msg::Warning, g_context, fmt::format( "Setting \"{}.{}\" : {}", object->getName(), attribute.getName(), e.what() ) );
		return false;
	}

	if( !ok )
	{
		msg(
			Msg::Warning, g_context,
			fmt::format(
				"Can't set \"{}.{}\" of type {} from {}",
				object->getName(), attribute.getName(),
				rdl2::attributeTypeName( attribute.getType() ), value->typeName()
			)
		);
	}
	return ok;
}

bool setAttribute( rdl2::SceneObject *object, const std::string &name, const IECore::Data *value )
{
	const rdl2::SceneClass &sceneClass = object->getSceneClass();
	const rdl2::Attribute *attribute = nullptr;
	try
	{
		attribute = sceneClass.getAttribute( name );
	}
	catch( ... )
	{
	}
	if( !attribute )
	{
		msg( Msg::Warning, g_context, fmt::format( "{} has no attribute \"{}\"", sceneClass.getName(), name ) );
		return false;
	}
	return setAttribute( object, *attribute, value );
}

} // namespace IECoreMoonRay::DataAlgo
