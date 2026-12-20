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

#include "IECore/MessageHandler.h"
#include "IECore/SimpleTypedData.h"
#include "IECore/VectorTypedData.h"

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

	// MoonRay works out the rate of "uv_list" from its length, and accepts one
	// value per curve (as groomed hair usually has, from the surface it grows on),
	// one per vertex, or a single one.
	auto uvIt = curves->variables.find( "uv" );
	if( uvIt != curves->variables.end() && runTimeCast<const V2fVectorData>( uvIt->second.data.get() ) )
	{
		const PrimitiveVariable &uv = uvIt->second;
		if( uv.interpolation == PrimitiveVariable::FaceVarying )
		{
			msg( Msg::Warning, g_context, fmt::format( "Curves \"{}\" : ignoring \"uv\" with FaceVarying interpolation", name ) );
		}
		else
		{
			PrimitiveVariable::IndexedView<V2f> view( uv );
			rdl2::Vec2fVector uvList;
			uvList.reserve( view.size() );
			for( const auto &x : view )
			{
				uvList.push_back( rdl2::Vec2f( x[0], x[1] ) );
			}
			set( geometry, "uv_list", uvList );
		}
	}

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
	return geometry;
}

rdl2::Geometry *convertSphere( const SpherePrimitive *sphere, const string &name, rdl2::SceneContext &context )
{
	if( sphere->zMin() != -1.0f || sphere->zMax() != 1.0f || sphere->thetaMax() != 360.0f )
	{
		msg( Msg::Warning, g_context, fmt::format( "Sphere \"{}\" : partial spheres are not supported yet, rendering a full sphere", name ) );
	}

	rdl2::Geometry *geometry = createGeometry( "SphereGeometry", name, context );
	rdl2::SceneObject::UpdateGuard guard( geometry );
	set( geometry, "radius", rdl2::Float( sphere->radius() ) );
	return geometry;
}

} // namespace

bool GeometryAlgo::canConvert( const IECore::Object *object )
{
	return
		runTimeCast<const MeshPrimitive>( object ) ||
		runTimeCast<const CurvesPrimitive>( object ) ||
		runTimeCast<const PointsPrimitive>( object ) ||
		runTimeCast<const SpherePrimitive>( object )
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
	return nullptr;
}
