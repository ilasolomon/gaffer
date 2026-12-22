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

#include "IECoreMoonRay/Export.h"

#include "IECore/CompoundData.h"
#include "IECore/VectorTypedData.h"

namespace IECoreMoonRay
{

/// Queries the MoonRay scene classes (shaders, lights, geometry, cameras,
/// SceneVariables etc.). The classes are loaded from MoonRay's proxy DSOs,
/// which declare the attributes of each class without any rendering code.
/// The functions are thread-safe, and use only Cortex types so that callers
/// don't need the scene_rdl2 headers.
namespace ClassAlgo
{

/// The directory holding the proxy DSOs : the `GAFFERMOONRAY_DSO_PATH`
/// environment variable if set, otherwise `RDL2_DSO_PATH`, otherwise the
/// `rdl2dso` folder of the client kit Gaffer was built against.
IECOREMOONRAY_API std::string dsoPath();

/// Names of all the DSO classes found in `dsoPath()`, sorted.
IECOREMOONRAY_API IECore::ConstStringVectorDataPtr classNames();

/// Returns true if the class exists (DSO or built-in, such as `SceneVariables`).
IECOREMOONRAY_API bool classExists( const std::string &className );

/// Describes a class. Throws if it doesn't exist. The result contains :
///
/// - "interfaces" : StringVectorData, eg [ "SceneObject", "Shader", "RootShader", "Material" ].
/// - "attributeNames" : StringVectorData, in declaration order.
/// - "attributes" : CompoundData mapping each name to a CompoundData with :
///     - "type" : StringData, the rdl2 type name, eg "Float", "Rgb", "SceneObject*".
///     - "defaultValue" : Data (absent for SceneObject types).
///     - "bindable" : BoolData. A map shader can be bound to the attribute.
///     - "filename" : BoolData.
///     - "objectType" : StringVectorData, the interfaces accepted by SceneObject attributes.
///     - "group" : StringData, the UI group.
///     - "enumNames", "enumValues" : StringVectorData / IntVectorData for enumerable Ints.
///     - "metadata" : CompoundData of the attribute's string metadata ("label", "comment", ...).
///     - "aliases" : StringVectorData.
IECOREMOONRAY_API IECore::ConstCompoundDataPtr describe( const std::string &className );

} // namespace ClassAlgo

} // namespace IECoreMoonRay
