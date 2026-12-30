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

#include <string>
#include <vector>

namespace IECoreMoonRay
{

namespace MaterialXAlgo
{

/// Converts a MaterialX network (an `mtlx:surface` attribute) to MoonRay classes,
/// at render time. Pattern nodes become MoonRay's `ND_*` classes, which share their
/// names and inputs. `standard_surface` and `open_pbr_surface` become
/// `DwaBaseMaterial`. Returns null, with a warning, for networks MoonRay can't render.
IECoreScene::ShaderNetworkPtr convert( const IECoreScene::ShaderNetwork *network );

/// As `convert()`, for curves. Curves' "uv" (one per hair, from the surface it
/// grows on) goes to MoonRay as "surface_st", leaving the curves' st to their own
/// parametrisation, which MoonRay's hair material needs. The default texture
/// coordinates read it : images become MoonRay's ImageMap with its "hair surface"
/// coordinates (point sampled, as MoonRay's texture filtering widths on curves
/// would cover a large part of the texture), and `texcoord` nodes and unconnected
/// inputs that default to them read it as a primitive attribute. Returns null if
/// the network doesn't read them, for the result of `convert()` to be used.
IECoreScene::ShaderNetworkPtr convertForCurves( const IECoreScene::ShaderNetwork *network );

/// Converts a MaterialX displacement network (`ND_displacement_float` or
/// `ND_displacement_vector3`) to one with MoonRay's NormalDisplacement or
/// VectorDisplacement as its output. Returns null, with a warning, for other
/// networks.
IECoreScene::ShaderNetworkPtr convertDisplacement( const IECoreScene::ShaderNetwork *network );

/// Converts a MaterialX volume network (`ND_volume`, with `anisotropic_vdf` or
/// `absorption_vdf` and `uniform_edf`) for a VdbGeometry whose density comes
/// from `densityGrid`, to one with MoonRay's BaseVolume as its output. The
/// `geompropvalue` nodes reading one of `grids` become OpenVdbMaps, whose
/// `openvdb_geometry` the caller sets. Returns null, with a warning, for
/// other networks.
IECoreScene::ShaderNetworkPtr convertVolume( const IECoreScene::ShaderNetwork *network, const std::string &densityGrid, const std::vector<std::string> &grids );

} // namespace MaterialXAlgo

} // namespace IECoreMoonRay
