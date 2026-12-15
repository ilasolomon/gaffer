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

#include "IECoreScene/Shader.h"

#include "Imath/ImathMatrix.h"

namespace IECoreMoonRay
{

namespace LightAlgo
{

/// Converts a UsdLux light, as GafferUSD loads it (shader type "light", named
/// after the UsdLux type), to the equivalent MoonRay light shader. Returns null
/// if `usdLight` isn't a UsdLux light. `correction` is set to a matrix to apply
/// before the light's transform, for lights whose MoonRay orientation differs.
IECoreScene::ShaderPtr convertUSDLight( const IECoreScene::Shader *usdLight, Imath::M44f &correction );

/// Linear RGB of a black body at `kelvins`, with a luminance of one, as Gaffer's
/// other renderer backends compute it for `colorTemperature`.
Imath::Color3f blackbody( float kelvins );

} // namespace LightAlgo

} // namespace IECoreMoonRay
