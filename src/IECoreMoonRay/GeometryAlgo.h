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

#pragma once

#include "IECore/Data.h"
#include "IECore/InternedString.h"
#include "IECore/Object.h"

#include "IECoreScene/PointInstancer.h"

#include "IECoreVDB/VDBObject.h"

#include "scene_rdl2/scene/rdl2/rdl2.h"

#include <utility>
#include <vector>

namespace IECoreMoonRay
{

namespace GeometryAlgo
{

/// Returns true if `convert()` supports the object type.
bool canConvert( const IECore::Object *object );

/// Creates an rdl2 Geometry named `name` from a Cortex primitive (mesh,
/// curves, points or sphere) or a VDB (a VdbGeometry reading its file). Returns nullptr and warns for unsupported
/// objects. The caller must hold any lock protecting `context`.
scene_rdl2::rdl2::Geometry *convert( const IECore::Object *object, const std::string &name, scene_rdl2::rdl2::SceneContext &context );

/// The grid a VdbGeometry made from `vdb` takes its density from : "density",
/// or else the first float grid. Empty if there is none.
std::string densityGrid( const IECoreVDB::VDBObject *vdb );

/// Deformation blur : gives `geometry`, converted from the first motion
/// sample, the positions of `end`, the last sample, at MoonRay's second
/// motion step. Warns and does nothing if they can't be matched.
void convertMotion( const IECore::Object *end, scene_rdl2::rdl2::Geometry *geometry );

/// `user:` attributes, for shaders to read by name.
using UserAttributes = std::vector<std::pair<IECore::InternedString, IECore::ConstDataPtr>>;

/// Constant UserData in `geometry`'s `primitive_attributes`. Replaces those of an
/// earlier call.
void convertUserAttributes( const UserAttributes &attributes, scene_rdl2::rdl2::Geometry *geometry, scene_rdl2::rdl2::SceneContext &context );

/// For an RdlInstancerGeometry : one value per instance, from `instances` (one
/// for each, null for none). MoonRay gives shaders an instancer's attributes only
/// if they have a value for every instance. Replaces those of an earlier call.
void convertInstanceUserAttributes( const std::vector<const UserAttributes *> &instances, scene_rdl2::rdl2::Geometry *geometry, scene_rdl2::rdl2::SceneContext &context );

/// Lists the point instancer's per-instance attributes in the `primitive_attributes`
/// of `instancer` (an RdlInstancerGeometry), which gives each instance its value.
void convertInstanceAttributes( const IECoreScene::PointInstancer *pointInstancer, scene_rdl2::rdl2::Geometry *instancer, scene_rdl2::rdl2::SceneContext &context );

} // namespace GeometryAlgo

} // namespace IECoreMoonRay
