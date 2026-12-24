//////////////////////////////////////////////////////////////////////////
//
//  Copyright (c) 2024, Cinesite VFX Ltd. All rights reserved.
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

#include "GeometryPrototypeCache.h"

#include "GeometryAlgo.h"

#include "IECoreScene/MeshAlgo.h"
#include "IECoreScene/MeshPrimitive.h"

#include "tbb/task_arena.h"

#include "fmt/format.h"

using namespace std;
using namespace IECore;
using namespace IECoreScene;
using namespace IECoreRenderMan;

namespace
{

const RtUString g_shadeFaceSet( "shade:faceset" );

// Without `N`, RenderMan displaces a polygon mesh along each face's normal, so
// the faces of a displaced mesh come apart. Its `polygon:smoothdisplacement`
// option computes smooth normals, but with the opposite winding to ours, so
// they point inwards. Instead, we give it smooth vertex normals as the `Ndsp`
// primitive variable that option would add, as Cycles and Arnold displace along
// smooth normals when there are none.
IECoreScenePreview::Renderer::ObjectSamples addDisplacementNormals( const IECoreScenePreview::Renderer::ObjectSamples &samples )
{
	for( const auto &sample : samples )
	{
		const auto *mesh = runTimeCast<const MeshPrimitive>( sample.get() );
		if( !mesh || mesh->interpolation() != "linear" || mesh->variables.count( "N" ) || mesh->variables.count( "Ndsp" ) )
		{
			return samples;
		}
	}

	IECoreScenePreview::Renderer::ObjectSamples result;
	for( const auto &sample : samples )
	{
		MeshPrimitivePtr mesh = static_cast<const MeshPrimitive *>( sample.get() )->copy();
		tbb::this_task_arena::isolate(
			[&] {
				mesh->variables["Ndsp"] = MeshAlgo::calculateVertexNormals( mesh.get(), MeshAlgo::NormalWeighting::Angle );
			}
		);
		result.push_back( mesh );
	}
	return result;
}

} // namespace

GeometryPrototypeCache::GeometryPrototypeCache( Session *session )
	:	m_session( session )
{
}

GeometryPrototypePtr GeometryPrototypeCache::get( const IECoreScenePreview::Renderer::ObjectSamples &samples, const IECoreScenePreview::Renderer::SampleTimes &sampleTimes, const Attributes *attributes, const std::string &messageContext, const std::vector<int> *faceSet, const std::string &faceSetName )
{
	auto converter = [&] ( const IECoreScenePreview::Renderer::ObjectSamples &samples, const IECoreScenePreview::Renderer::SampleTimes &sampleTimes, const Attributes *attributes, Session *session, GeometryPrototypePtr &result ) {

		riley::DisplacementId displacement;
		const Displacement *d = faceSet ? attributes->faceSetDisplacement( faceSetName ) : attributes->displacement();
		if( d )
		{
			displacement = d->id();
		}

		const IECoreScenePreview::Renderer::ObjectSamples convertedSamples = d ? addDisplacementNormals( samples ) : samples;

		RtPrimVarList primVars;
		const RtUString type = GeometryAlgo::convert( convertedSamples, sampleTimes, primVars, messageContext );

		if( !type.Empty() )
		{
			primVars.RtParamList::Inherit( attributes->prototypeAttributes() );
			if( faceSet )
			{
				primVars.SetIntegerArray( g_shadeFaceSet, faceSet->data(), faceSet->size() );
			}
			result = new GeometryPrototype(
				session->riley->CreateGeometryPrototype( riley::UserId(), type, displacement, primVars ),
				session
			);
		}

	};

	std::optional<IECore::MurmurHash> attributesHash = attributes->prototypeHash();
	if( !attributesHash )
	{
		// Automatic instancing disabled.
		GeometryPrototypePtr result;
		converter( samples, sampleTimes, attributes, m_session, result );
		return result;
	}

	IECore::MurmurHash h = *attributesHash;
	for( size_t i = 0; i < samples.size(); ++i )
	{
		samples[i]->hash( h );
		h.append( sampleTimes[i] );
	}
	if( faceSet )
	{
		h.append( faceSet->data(), faceSet->size() );
		h.append( faceSetName );
	}

	auto [it, inserted] = m_cache.emplace(
		std::piecewise_construct, std::forward_as_tuple( h ), std::make_tuple()
	);
	std::call_once( it->second.onceFlag, converter, samples, sampleTimes, attributes, m_session, it->second.prototype );

	return it->second.prototype;
}

void GeometryPrototypeCache::clearUnused()
{
	for( auto it = m_cache.begin(); it != m_cache.end(); )
	{
		if( it->second.prototype && it->second.prototype->refCount() == 1 )
		{
			// Only one reference - this is ours, so nothing outside of the
			// cache is using the geometry prototype.
			it = m_cache.unsafe_erase( it );
		}
		else
		{
			++it;
		}
	}
}
