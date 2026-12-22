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

#pragma once

#include "Attributes.h"
#include "GeometryPrototypeCache.h"
#include "LightLinker.h"
#include "Session.h"

#include "GafferScene/Private/IECoreScenePreview/Renderer.h"

namespace IECoreRenderMan
{

class Object : public IECoreScenePreview::Renderer::ObjectInterface
{

	public :

		/// The faces of a mesh in one material binding face set, loaded from USD
		/// GeomSubsets as the `geomSubset:materialBind` primitive variable. Faces
		/// in no face set are listed under an empty name.
		struct FaceSet
		{
			std::string name;
			std::vector<int> faces;
		};
		/// Returns the face sets of `object`, or nothing unless it is a mesh
		/// with at least two face sets.
		static std::vector<FaceSet> faceSets( const IECore::Object *object );

		/// If `faceSetPrototypes` are given, a GeometryInstance is made from each,
		/// with the material for its face set, and `geometryPrototype` is ignored.
		using FaceSetPrototypes = std::vector<std::pair<std::string, ConstGeometryPrototypePtr>>;
		Object( const std::string &name, const ConstGeometryPrototypePtr &geometryPrototype, const Attributes *attributes, LightLinker *lightLinker, const Session *session, const FaceSetPrototypes &faceSetPrototypes = {} );
		~Object() override;

		void transform( const IECoreScenePreview::Renderer::TransformSamples &samples, const IECoreScenePreview::Renderer::SampleTimes &times ) override;
		bool attributes( const IECoreScenePreview::Renderer::AttributesInterface *attributes ) override;
		void link( const IECore::InternedString &type, const IECoreScenePreview::Renderer::ConstObjectSetPtr &objects ) override;
		void assignID( uint32_t id ) override;
		void assignInstanceID( uint32_t id ) override;

	protected :

		const Session *m_session;
		LightLinker *m_lightLinker;
		riley::GeometryInstanceId m_geometryInstance;

		// Face sets. When there are any, `m_geometryInstance` is for the first
		// and `m_faceSetInstances` holds the others.
		FaceSetPrototypes m_faceSetPrototypes;
		std::vector<riley::GeometryInstanceId> m_faceSetInstances;
		riley::MaterialId faceSetMaterial( const Attributes *attributes, size_t faceSetIndex ) const;
		/// Used to keep material etc alive as long as we need it.
		ConstAttributesPtr m_attributes;
		/// Used to keep geometry prototype alive as long as we need it.
		ConstGeometryPrototypePtr m_geometryPrototype;
		RtParamList m_extraAttributes;
		IECoreScenePreview::Renderer::ConstObjectSetPtr m_linkedLights;
		IECoreScenePreview::Renderer::ConstObjectSetPtr m_shadowedLights;

};

class PointInstancerObject : public Object
{

	public :

		PointInstancerObject( const std::string &name, const ConstGeometryPrototypePtr &geometryPrototype, const Attributes *attributes, LightLinker *lightLinker, const Session *session, const IECore::ConstRefCountedPtr &prototypesOwner )
			:	Object( name, geometryPrototype, attributes, lightLinker, session ), m_prototypesOwner( prototypesOwner )
		{
		}

	private :

		// Keeps the referenced prototypes alive as long as the object.
		IECore::ConstRefCountedPtr m_prototypesOwner;

};

} // namespace IECoreRenderMan
