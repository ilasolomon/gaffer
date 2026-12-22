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

#include "IECoreScene/ShaderNetwork.h"

#include "scene_rdl2/scene/rdl2/rdl2.h"

namespace IECoreMoonRay
{

class TextureCache;

namespace ShaderNetworkAlgo
{

/// Converts a network of native MoonRay shaders (each shader's name is an
/// rdl2 class, such as DwaBaseMaterial or ImageMap) to rdl2 objects named
/// `<namePrefix>/<handle>`, and returns the object for the output shader.
/// Connections become bindings, or plain object references for SceneObject
/// attributes. Returns nullptr and warns if the output shader can't be
/// created. The caller must hold any lock protecting `context`. Texture
/// paths are mapped through `textureCache` if it is given.
scene_rdl2::rdl2::SceneObject *convert( const IECoreScene::ShaderNetwork *network, const std::string &namePrefix, scene_rdl2::rdl2::SceneContext &context, TextureCache *textureCache = nullptr );

/// Adapts a UsdPreviewSurface network, as IECoreUSD loads it, to MoonRay's
/// classes of the same names : each UsdUVTexture's authored colour space sets
/// `sourceColorSpace`, and each of its outputs in use (`rgb`, `r`...) sets the
/// `output_mode` of its own copy of the texture, as MoonRay shaders have a
/// single output.
IECoreScene::ShaderNetworkPtr convertUSDShaders( const IECoreScene::ShaderNetwork *network );

/// The displacement of a UsdPreviewSurface network (Gaffer gives displacement
/// attributes the whole network) : a NormalDisplacement whose `height` is the
/// surface's `displacement`, its value or its connection. Null if the output
/// isn't a UsdPreviewSurface, or its displacement is a constant zero.
IECoreScene::ShaderNetworkPtr convertUSDDisplacement( const IECoreScene::ShaderNetwork *network );

/// Sets the attributes of `object` from the parameters of `shader`, warning
/// about any that don't exist. `object` must be between `beginUpdate()` and
/// `endUpdate()`. Texture paths are mapped through `textureCache` if it is given.
void setParameters( scene_rdl2::rdl2::SceneObject *object, const IECoreScene::Shader *shader, TextureCache *textureCache = nullptr );

} // namespace ShaderNetworkAlgo

} // namespace IECoreMoonRay
