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

#include "GeometryAlgo.h"

#include "DataAlgo.h"

#include "IECoreScene/CurvesPrimitive.h"
#include "IECoreScene/MeshPrimitive.h"
#include "IECoreScene/PointsPrimitive.h"
#include "IECoreScene/SpherePrimitive.h"

#include "IECoreVDB/VDBObject.h"

#include "IECore/MessageHandler.h"
#include "IECore/SimpleTypedData.h"
#include "IECore/VectorTypedData.h"

#include <algorithm>
#include <set>

#include "fmt/format.h"

using namespace std;
using namespace Imath;
using namespace IECore;
using namespace IECoreScene;
using namespace IECoreMoonRay;
namespace rdl2 = scene_rdl2::rdl2;

namespace
{

const char *g_context = "IECoreMoonRay::GeometryAlgo";

rdl2::Vec3fVector vec3fVector( const vector<V3f> &v )
{
	rdl2::Vec3fVector result;
	result.reserve( v.size() );
	for( const auto &x : v )
	{
		result.push_back( rdl2::Vec3f( x[0], x[1], x[2] ) );
	}
	return result;
}

// Returns the values of a primitive variable as stored per vertex or per
// face-vertex, which RdlMeshGeometry tells apart by the size of the list.
// Constant and Uniform variables are returned empty.
template<typename T>
vector<T> vertexOrFaceVaryingValues( const PrimitiveVariable &primitiveVariable )
{
	vector<T> result;
	if(
		primitiveVariable.interpolation != PrimitiveVariable::Vertex &&
		primitiveVariable.interpolation != PrimitiveVariable::Varying &&
		primitiveVariable.interpolation != PrimitiveVariable::FaceVarying
	)
	{
		return result;
	}

	PrimitiveVariable::IndexedView<T> view( primitiveVariable );
	result.reserve( view.size() );
	for( const auto &x : view )
	{
		result.push_back( x );
	}
	return result;
}

template<typename F>
void set( rdl2::SceneObject *object, const string &name, F &&value )
{
	object->set( name, std::forward<F>( value ) );
}

rdl2::Geometry *createGeometry( const string &className, const string &name, rdl2::SceneContext &context )
{
	return context.createSceneObject( className, name )->asA<rdl2::Geometry>();
}


// Primitive variables other than those MoonRay's geometry takes directly
// (P, N, uv, width) become primitive attributes : one UserData object each,
// named `primvar:<geometry name>:<variable name>`, listed in the geometry's
// `primitive_attributes`. Shaders read them by name (MaterialX geompropvalue,
// MoonRay's AttributeMap) and outputs as `primvar:<name>`. MoonRay keys them
// by name and type, so a `geompropvalue` must ask for the variable's own type
// (a color3 node for Color3f data, a vector3 node for V3f data).
//
// UserData `rate` : 1 constant, 3 uniform, 4 vertex, 5 varying, 6 face varying.

template<typename T>
vector<T> expandedValues( const PrimitiveVariable &primitiveVariable )
{
	PrimitiveVariable::IndexedView<T> view( primitiveVariable );
	vector<T> result;
	result.reserve( view.size() );
	for( const auto &x : view )
	{
		result.push_back( x );
	}
	return result;
}

// Fills `userData` from `primitiveVariable`, returning false for types
// UserData has no slot for (`convertPrimitiveVariables()` skips those first).
bool setUserData( rdl2::SceneObject *userData, const string &name, const PrimitiveVariable &primitiveVariable )
{
	const Data *data = primitiveVariable.data.get();
	switch( data->typeId() )
	{
		case FloatDataTypeId :
			userData->set( "float_key", name );
			userData->set( "float_values_0", rdl2::FloatVector( { static_cast<const FloatData *>( data )->readable() } ) );
			return true;
		case FloatVectorDataTypeId : {
			const vector<float> v = expandedValues<float>( primitiveVariable );
			userData->set( "float_key", name );
			userData->set( "float_values_0", rdl2::FloatVector( v.begin(), v.end() ) );
			return true;
		}
		case IntDataTypeId :
			userData->set( "int_key", name );
			userData->set( "int_values", rdl2::IntVector( { static_cast<const IntData *>( data )->readable() } ) );
			return true;
		case IntVectorDataTypeId : {
			const vector<int> v = expandedValues<int>( primitiveVariable );
			userData->set( "int_key", name );
			userData->set( "int_values", rdl2::IntVector( v.begin(), v.end() ) );
			return true;
		}
		case BoolDataTypeId :
			userData->set( "bool_key", name );
			userData->set( "bool_values", rdl2::BoolVector( { static_cast<const BoolData *>( data )->readable() } ) );
			return true;
		case BoolVectorDataTypeId : {
			const vector<bool> &v = static_cast<const BoolVectorData *>( data )->readable();
			if( primitiveVariable.indices )
			{
				return false;
			}
			userData->set( "bool_key", name );
			userData->set( "bool_values", rdl2::BoolVector( v.begin(), v.end() ) );
			return true;
		}
		case StringDataTypeId :
			userData->set( "string_key", name );
			userData->set( "string_values", rdl2::StringVector( { static_cast<const StringData *>( data )->readable() } ) );
			return true;
		case StringVectorDataTypeId : {
			const vector<string> v = expandedValues<string>( primitiveVariable );
			userData->set( "string_key", name );
			userData->set( "string_values", rdl2::StringVector( v.begin(), v.end() ) );
			return true;
		}
		case Color3fDataTypeId :
		case Color3fVectorDataTypeId : {
			const vector<Color3f> v = data->typeId() == Color3fDataTypeId ?
				vector<Color3f>( { static_cast<const Color3fData *>( data )->readable() } ) :
				expandedValues<Color3f>( primitiveVariable );
			rdl2::RgbVector values;
			values.reserve( v.size() );
			for( const auto &c : v )
			{
				values.push_back( rdl2::Rgb( c[0], c[1], c[2] ) );
			}
			userData->set( "color_key", name );
			userData->set( "color_values_0", values );
			return true;
		}
		case V3fDataTypeId :
		case V3fVectorDataTypeId : {
			const vector<V3f> v = data->typeId() == V3fDataTypeId ?
				vector<V3f>( { static_cast<const V3fData *>( data )->readable() } ) :
				expandedValues<V3f>( primitiveVariable );
			userData->set( "vec3f_key", name );
			userData->set( "vec3f_values_0", vec3fVector( v ) );
			return true;
		}
		case V2fDataTypeId :
		case V2fVectorDataTypeId : {
			const vector<V2f> v = data->typeId() == V2fDataTypeId ?
				vector<V2f>( { static_cast<const V2fData *>( data )->readable() } ) :
				expandedValues<V2f>( primitiveVariable );
			rdl2::Vec2fVector values;
			values.reserve( v.size() );
			for( const auto &x : v )
			{
				values.push_back( rdl2::Vec2f( x[0], x[1] ) );
			}
			userData->set( "vec2f_key", name );
			userData->set( "vec2f_values_0", values );
			return true;
		}
		case M44fDataTypeId :
		case M44fVectorDataTypeId : {
			const vector<M44f> v = data->typeId() == M44fDataTypeId ?
				vector<M44f>( { static_cast<const M44fData *>( data )->readable() } ) :
				expandedValues<M44f>( primitiveVariable );
			rdl2::Mat4fVector values;
			values.reserve( v.size() );
			for( const auto &m : v )
			{
				values.push_back( rdl2::Mat4f(
					m[0][0], m[0][1], m[0][2], m[0][3], m[1][0], m[1][1], m[1][2], m[1][3],
					m[2][0], m[2][1], m[2][2], m[2][3], m[3][0], m[3][1], m[3][2], m[3][3]
				) );
			}
			userData->set( "mat4f_key", name );
			userData->set( "mat4f_values_0", values );
			return true;
		}
		default :
			return false;
	}
}

const std::string g_primitiveVariablePrefix = "primvar:";

void convertPrimitiveVariables( const PrimitiveVariableMap &variables, rdl2::Geometry *geometry, rdl2::SceneContext &context, const std::set<string> &skip, const string &prefix = g_primitiveVariablePrefix );

void convertPrimitiveVariables( const Primitive *primitive, rdl2::Geometry *geometry, rdl2::SceneContext &context, const std::set<string> &skip )
{
	convertPrimitiveVariables( primitive->variables, geometry, context, skip );
}

// UserData objects are named `<prefix><geometry name>:<variable name>`, and
// each call replaces those with the same prefix.
void convertPrimitiveVariables( const PrimitiveVariableMap &variables, rdl2::Geometry *geometry, rdl2::SceneContext &context, const std::set<string> &skip, const string &prefix )
{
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
	const rdl2::AttributeKey<rdl2::SceneObjectVector> key( *attribute );

	// Keep what others listed (the renderer's IDs), drop our previous variables.
	const string userDataPrefix = prefix + geometry->getName() + ":";
	rdl2::SceneObjectVector userDatas;
	for( rdl2::SceneObject *o : geometry->get( key ) )
	{
		if( o->getName().compare( 0, userDataPrefix.size(), userDataPrefix ) )
		{
			userDatas.push_back( o );
		}
	}

	for( const auto &[name, primitiveVariable] : variables )
	{
		if( skip.count( name ) || !primitiveVariable.data )
		{
			continue;
		}

		rdl2::Int rate = 0;
		switch( primitiveVariable.interpolation )
		{
			case PrimitiveVariable::Constant : rate = 1; break;
			case PrimitiveVariable::Uniform : rate = 3; break;
			case PrimitiveVariable::Vertex : rate = 4; break;
			case PrimitiveVariable::Varying : rate = 5; break;
			case PrimitiveVariable::FaceVarying : rate = 6; break;
			default : continue;
		}

		const IECore::TypeId type = primitiveVariable.data->typeId();
		if(
			type == Color4fDataTypeId || type == Color4fVectorDataTypeId ||
			( type == BoolVectorDataTypeId && primitiveVariable.indices ) ||
			!(
				type == FloatDataTypeId || type == FloatVectorDataTypeId || type == IntDataTypeId || type == IntVectorDataTypeId ||
				type == BoolDataTypeId || type == BoolVectorDataTypeId || type == StringDataTypeId || type == StringVectorDataTypeId ||
				type == Color3fDataTypeId || type == Color3fVectorDataTypeId || type == V3fDataTypeId || type == V3fVectorDataTypeId ||
				type == V2fDataTypeId || type == V2fVectorDataTypeId || type == M44fDataTypeId || type == M44fVectorDataTypeId
			)
		)
		{
			msg( Msg::Debug, g_context, fmt::format( "\"{}\" : primitive variable \"{}\" has a type MoonRay can't take ({})", geometry->getName(), name, primitiveVariable.data->typeName() ) );
			continue;
		}

		const string userDataName = userDataPrefix + name;
		rdl2::SceneObject *userData = context.sceneObjectExists( userDataName ) ?
			context.getSceneObject( userDataName ) :
			context.createSceneObject( "UserData", userDataName );
		rdl2::SceneObject::UpdateGuard guard( userData );
		// Clear what an earlier conversion (maybe of another type) set.
		const rdl2::SceneClass &userDataClass = userData->getSceneClass();
		for( auto it = userDataClass.beginAttributes(); it != userDataClass.endAttributes(); ++it )
		{
			userData->resetToDefault( *it );
		}
		setUserData( userData, name, primitiveVariable );
		userData->set( "rate", rate );
		userDatas.push_back( userData );
	}

	geometry->set( key, userDatas );
}

rdl2::Geometry *convertMesh( const MeshPrimitive *mesh, const string &name, rdl2::SceneContext &context )
{
	auto p = mesh->variableData<V3fVectorData>( "P", PrimitiveVariable::Vertex );
	if( !p )
	{
		msg( Msg::Warning, g_context, fmt::format( "Mesh \"{}\" has no \"P\"", name ) );
		return nullptr;
	}

	rdl2::Geometry *geometry = createGeometry( "RdlMeshGeometry", name, context );
	rdl2::SceneObject::UpdateGuard guard( geometry );

	set( geometry, "vertex_list_0", vec3fVector( p->readable() ) );
	set( geometry, "face_vertex_count", rdl2::IntVector( mesh->verticesPerFace()->readable().begin(), mesh->verticesPerFace()->readable().end() ) );
	set( geometry, "vertices_by_index", rdl2::IntVector( mesh->vertexIds()->readable().begin(), mesh->vertexIds()->readable().end() ) );

	const bool subdivided = mesh->interpolation() == MeshPrimitive::interpolationCatmullClark.string();
	set( geometry, "is_subd", rdl2::Bool( subdivided ) );

	auto uvIt = mesh->variables.find( "uv" );
	if( uvIt != mesh->variables.end() && runTimeCast<const V2fVectorData>( uvIt->second.data.get() ) )
	{
		const vector<V2f> uvs = vertexOrFaceVaryingValues<V2f>( uvIt->second );
		rdl2::Vec2fVector uvList;
		uvList.reserve( uvs.size() );
		for( const auto &uv : uvs )
		{
			uvList.push_back( rdl2::Vec2f( uv[0], uv[1] ) );
		}
		set( geometry, "uv_list", uvList );
	}

	auto nIt = mesh->variables.find( "N" );
	if( !subdivided && nIt != mesh->variables.end() && runTimeCast<const V3fVectorData>( nIt->second.data.get() ) )
	{
		set( geometry, "normal_list", vec3fVector( vertexOrFaceVaryingValues<V3f>( nIt->second ) ) );
	}

	convertPrimitiveVariables( mesh, geometry, context, { "P", "N", "uv" } );

	return geometry;
}

// Fills a per-vertex radius list from the "width" primitive variable,
// following Cortex's convention of a default width of 1.
rdl2::FloatVector radii( const Primitive *primitive, size_t numVertices, size_t numCurvesOrPoints, const vector<int> *verticesPerCurve )
{
	rdl2::FloatVector result( numVertices, 0.5f );

	auto it = primitive->variables.find( "width" );
	if( it == primitive->variables.end() )
	{
		if( auto w = primitive->variableData<FloatData>( "constantwidth", PrimitiveVariable::Constant ) )
		{
			std::fill( result.begin(), result.end(), w->readable() * 0.5f );
		}
		return result;
	}

	auto widths = runTimeCast<const FloatVectorData>( it->second.data.get() );
	auto constantWidth = runTimeCast<const FloatData>( it->second.data.get() );
	if( constantWidth )
	{
		std::fill( result.begin(), result.end(), constantWidth->readable() * 0.5f );
		return result;
	}
	if( !widths )
	{
		return result;
	}

	PrimitiveVariable::IndexedView<float> view( it->second );
	switch( it->second.interpolation )
	{
		case PrimitiveVariable::Constant :
			std::fill( result.begin(), result.end(), view[0] * 0.5f );
			break;
		case PrimitiveVariable::Uniform :
			if( verticesPerCurve )
			{
				size_t v = 0;
				for( size_t c = 0; c < verticesPerCurve->size() && c < view.size(); ++c )
				{
					for( int i = 0; i < (*verticesPerCurve)[c]; ++i )
					{
						result[v++] = view[c] * 0.5f;
					}
				}
			}
			break;
		default :
			if( view.size() == numVertices )
			{
				for( size_t i = 0; i < numVertices; ++i )
				{
					result[i] = view[i] * 0.5f;
				}
			}
			else
			{
				msg( Msg::Warning, g_context, "Ignoring \"width\" with unsupported interpolation" );
			}
	}
	return result;
}

rdl2::Geometry *convertCurves( const CurvesPrimitive *curves, const string &name, rdl2::SceneContext &context )
{
	auto p = curves->variableData<V3fVectorData>( "P", PrimitiveVariable::Vertex );
	if( !p )
	{
		msg( Msg::Warning, g_context, fmt::format( "Curves \"{}\" have no \"P\"", name ) );
		return nullptr;
	}

	rdl2::Int curveType = 0;
	const CubicBasisf &basis = curves->basis();
	if( basis == CubicBasisf::linear() )
	{
		curveType = 0;
	}
	else if( basis == CubicBasisf::bezier() )
	{
		curveType = 1;
	}
	else if( basis == CubicBasisf::bSpline() )
	{
		curveType = 2;
	}
	else
	{
		msg( Msg::Warning, g_context, fmt::format( "Curves \"{}\" : MoonRay supports only linear, bezier and bspline curves, rendering as bspline", name ) );
		curveType = 2;
	}
	if( curves->periodic() )
	{
		msg( Msg::Warning, g_context, fmt::format( "Curves \"{}\" : periodic curves are not supported, rendering them open", name ) );
	}

	const vector<int> &verticesPerCurve = curves->verticesPerCurve()->readable();

	rdl2::Geometry *geometry = createGeometry( "RdlCurveGeometry", name, context );
	rdl2::SceneObject::UpdateGuard guard( geometry );
	set( geometry, "vertex_list_0", vec3fVector( p->readable() ) );
	set( geometry, "curves_vertex_count", rdl2::IntVector( verticesPerCurve.begin(), verticesPerCurve.end() ) );
	set( geometry, "curve_type", curveType );
	set( geometry, "radius_list", radii( curves, p->readable().size(), verticesPerCurve.size(), &verticesPerCurve ) );

	// Curves' `uv` is the uv of the surface they grow from (one per curve, as
	// groomed hair has, one per vertex, or constant). It goes to MoonRay as
	// "surface_st", the attribute MoonRay's hair textures read (ImageMap's "hair
	// surface" coordinates). As "uv" or "uv_list" it would replace the curves'
	// own st, from which MoonRay's hair material works out where a ray crosses
	// the hair : the hair shading would then depend on the uv, and be NaN for a
	// uv outside [0, 1] (UDIMs). MaterialX surfaces read it as their texture
	// coordinates through `MaterialXAlgo::convertForCurves()`.
	PrimitiveVariableMap variables = curves->variables;
	auto uvIt = variables.find( "uv" );
	if( uvIt != variables.end() )
	{
		if( uvIt->second.interpolation == PrimitiveVariable::FaceVarying )
		{
			msg( Msg::Warning, g_context, fmt::format( "Curves \"{}\" : ignoring \"uv\" with FaceVarying interpolation", name ) );
		}
		else
		{
			variables["surface_st"] = uvIt->second;
		}
		variables.erase( "uv" );
	}

	convertPrimitiveVariables( variables, geometry, context, { "P", "width", "constantwidth" } );

	return geometry;
}

rdl2::Geometry *convertPoints( const PointsPrimitive *points, const string &name, rdl2::SceneContext &context )
{
	auto p = points->variableData<V3fVectorData>( "P", PrimitiveVariable::Vertex );
	if( !p )
	{
		msg( Msg::Warning, g_context, fmt::format( "Points \"{}\" have no \"P\"", name ) );
		return nullptr;
	}

	rdl2::Geometry *geometry = createGeometry( "RdlPointGeometry", name, context );
	rdl2::SceneObject::UpdateGuard guard( geometry );
	set( geometry, "vertex_list_0", vec3fVector( p->readable() ) );
	set( geometry, "radius_list", radii( points, p->readable().size(), p->readable().size(), nullptr ) );
	convertPrimitiveVariables( points, geometry, context, { "P", "width", "constantwidth" } );
	return geometry;
}

// Cortex's `zMin` and `zMax` are fractions of the radius, MoonRay's `zmin`
// and `zmax` lengths (their defaults, -1 and 1, would clip a sphere of radius
// over one). Both sweep `thetaMax` / `phi_max` degrees from +X around Z.
rdl2::Geometry *convertSphere( const SpherePrimitive *sphere, const string &name, rdl2::SceneContext &context )
{
	rdl2::Geometry *geometry = createGeometry( "SphereGeometry", name, context );
	rdl2::SceneObject::UpdateGuard guard( geometry );
	const float radius = sphere->radius();
	set( geometry, "radius", rdl2::Float( radius ) );
	set( geometry, "zmin", rdl2::Float( sphere->zMin() * radius ) );
	set( geometry, "zmax", rdl2::Float( sphere->zMax() * radius ) );
	set( geometry, "phi_max", rdl2::Float( sphere->thetaMax() ) );
	return geometry;
}

} // namespace

void GeometryAlgo::convertInstanceAttributes( const IECoreScene::PointInstancer *pointInstancer, rdl2::Geometry *instancer, rdl2::SceneContext &context )
{
	std::set<string> skip;
	for( const auto &[name, primitiveVariable] : pointInstancer->variables )
	{
		skip.insert( name );
	}
	for( const auto &[name, primitiveVariable] : pointInstancer->instanceAttributes() )
	{
		skip.erase( name );
	}
	rdl2::SceneObject::UpdateGuard guard( instancer );
	convertPrimitiveVariables( pointInstancer, instancer, context, skip );
}

void GeometryAlgo::convertMotion( const IECore::Object *end, rdl2::Geometry *geometry )
{
	auto primitive = runTimeCast<const Primitive>( end );
	if( !primitive || runTimeCast<const SpherePrimitive>( end ) )
	{
		// Spheres have no points : their transform carries their motion.
		return;
	}
	auto p = primitive->variableData<V3fVectorData>( "P" );
	if( !p )
	{
		return;
	}
	const rdl2::Vec3fVector &begin = geometry->get<rdl2::Vec3fVector>( "vertex_list_0" );
	if( begin.size() != p->readable().size() )
	{
		msg( Msg::Warning, g_context, fmt::format(
			"\"{}\" : motion samples have {} and {} points : deformation blur ignored",
			geometry->getName(), begin.size(), p->readable().size()
		) );
		return;
	}
	rdl2::SceneObject::UpdateGuard guard( geometry );
	geometry->set( "vertex_list_1", vec3fVector( p->readable() ) );
}

namespace
{

// One value per instance, from each instance's attributes : those without
// `name` (or with another type) get the type's default.
template<typename DataType, typename VectorDataType>
DataPtr perInstance( const InternedString &name, const Data *first, const std::vector<const GeometryAlgo::UserAttributes *> &instances )
{
	if( !runTimeCast<const DataType>( first ) )
	{
		return nullptr;
	}
	typename VectorDataType::Ptr result = new VectorDataType;
	auto &values = result->writable();
	values.reserve( instances.size() );
	for( const GeometryAlgo::UserAttributes *attributes : instances )
	{
		typename DataType::ValueType value = typename DataType::ValueType();
		if( attributes )
		{
			for( const auto &[n, d] : *attributes )
			{
				if( n == name )
				{
					if( auto typed = runTimeCast<const DataType>( d.get() ) )
					{
						value = typed->readable();
					}
					break;
				}
			}
		}
		values.push_back( value );
	}
	return result;
}

void convertUserAttributes( const PrimitiveVariableMap &variables, rdl2::Geometry *geometry, rdl2::SceneContext &context )
{
	rdl2::SceneObject::UpdateGuard guard( geometry );
	convertPrimitiveVariables( variables, geometry, context, {}, "attribute:" );
}

} // namespace

void GeometryAlgo::convertUserAttributes( const UserAttributes &attributes, rdl2::Geometry *geometry, rdl2::SceneContext &context )
{
	PrimitiveVariableMap variables;
	for( const auto &[name, data] : attributes )
	{
		variables[name] = PrimitiveVariable( PrimitiveVariable::Constant, const_cast<Data *>( data.get() ) );
	}
	::convertUserAttributes( variables, geometry, context );
}

void GeometryAlgo::convertInstanceUserAttributes( const std::vector<const UserAttributes *> &instances, rdl2::Geometry *geometry, rdl2::SceneContext &context )
{
	// Every name, typed by its first value.
	UserAttributes names;
	for( const UserAttributes *attributes : instances )
	{
		if( !attributes )
		{
			continue;
		}
		for( const auto &[name, data] : *attributes )
		{
			if( std::find_if( names.begin(), names.end(), [&name]( const auto &n ) { return n.first == name; } ) == names.end() )
			{
				names.push_back( { name, data } );
			}
		}
	}

	PrimitiveVariableMap variables;
	for( const auto &[name, first] : names )
	{
		DataPtr value = perInstance<FloatData, FloatVectorData>( name, first.get(), instances );
		if( !value ) value = perInstance<IntData, IntVectorData>( name, first.get(), instances );
		if( !value ) value = perInstance<BoolData, BoolVectorData>( name, first.get(), instances );
		if( !value ) value = perInstance<StringData, StringVectorData>( name, first.get(), instances );
		if( !value ) value = perInstance<Color3fData, Color3fVectorData>( name, first.get(), instances );
		if( !value ) value = perInstance<V3fData, V3fVectorData>( name, first.get(), instances );
		if( !value ) value = perInstance<V2fData, V2fVectorData>( name, first.get(), instances );
		if( !value ) value = perInstance<M44fData, M44fVectorData>( name, first.get(), instances );
		if( !value )
		{
			msg( Msg::Debug, g_context, fmt::format( "\"{}\" : attribute \"{}\" has a type MoonRay can't give instances ({})", geometry->getName(), name.string(), first->typeName() ) );
			continue;
		}
		variables[name] = PrimitiveVariable( PrimitiveVariable::Vertex, value );
	}
	::convertUserAttributes( variables, geometry, context );
}

namespace
{

// MoonRay reads the file itself, so the VDB must be as it was loaded.
rdl2::Geometry *convertVDB( const IECoreVDB::VDBObject *vdb, const string &name, rdl2::SceneContext &context )
{
	if( !vdb->unmodifiedFromFile() || vdb->fileName().empty() )
	{
		msg( Msg::Warning, g_context, fmt::format( "\"{}\" : MoonRay can only render a VDB read from a file, unmodified", name ) );
		return nullptr;
	}

	const string densityGrid = GeometryAlgo::densityGrid( vdb );
	if( densityGrid.empty() )
	{
		msg( Msg::Warning, g_context, fmt::format( "\"{}\" : VDB \"{}\" has no float grid for MoonRay's density", name, vdb->fileName() ) );
		return nullptr;
	}

	auto geometry = context.createSceneObject( "VdbGeometry", name )->asA<rdl2::Geometry>();
	rdl2::SceneObject::UpdateGuard guard( geometry );
	geometry->set( "model", vdb->fileName() );
	geometry->set( "density_grid", densityGrid );
	return geometry;
}

} // namespace

string GeometryAlgo::densityGrid( const IECoreVDB::VDBObject *vdb )
{
	const vector<string> names = vdb->gridNames();
	if( std::find( names.begin(), names.end(), "density" ) != names.end() )
	{
		return "density";
	}
	for( const auto &n : names )
	{
		openvdb::GridBase::ConstPtr grid = vdb->findGrid( n );
		if( grid && grid->isType<openvdb::FloatGrid>() )
		{
			return n;
		}
	}
	return "";
}

bool GeometryAlgo::canConvert( const IECore::Object *object )
{
	return
		runTimeCast<const MeshPrimitive>( object ) ||
		runTimeCast<const CurvesPrimitive>( object ) ||
		runTimeCast<const PointsPrimitive>( object ) ||
		runTimeCast<const SpherePrimitive>( object ) ||
		runTimeCast<const IECoreVDB::VDBObject>( object )
	;
}

rdl2::Geometry *GeometryAlgo::convert( const IECore::Object *object, const std::string &name, rdl2::SceneContext &context )
{
	if( auto mesh = runTimeCast<const MeshPrimitive>( object ) )
	{
		return convertMesh( mesh, name, context );
	}
	else if( auto curves = runTimeCast<const CurvesPrimitive>( object ) )
	{
		return convertCurves( curves, name, context );
	}
	else if( auto points = runTimeCast<const PointsPrimitive>( object ) )
	{
		return convertPoints( points, name, context );
	}
	else if( auto sphere = runTimeCast<const SpherePrimitive>( object ) )
	{
		return convertSphere( sphere, name, context );
	}
	else if( auto vdb = runTimeCast<const IECoreVDB::VDBObject>( object ) )
	{
		return convertVDB( vdb, name, context );
	}
	return nullptr;
}
