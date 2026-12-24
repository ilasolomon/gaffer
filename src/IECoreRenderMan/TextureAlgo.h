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

#include <string>

namespace IECoreRenderMan::TextureAlgo
{

/// RenderMan only reads textures made by `txmake`, but USD and MaterialX
/// files usually reference plain images (EXR, PNG, ...). Returns `fileName`
/// unchanged if it is already a RenderMan texture or isn't an image `txmake`
/// can read. Otherwise converts it with `txmake` into a cache and returns the
/// path of the converted texture, as RenderMan's DCC plugins do. Conversions
/// are reused until the source image changes. `<UDIM>` file names are
/// supported, converting every tile. `environment` makes a lat-long
/// environment map, for dome lights. `sWrap` and `tWrap` are `txmake`'s wrap
/// modes (`black`, `clamp` or `periodic`), which are stored in the texture.
/// They don't apply to environment maps, and UDIM tiles are always clamped.
///
/// The cache is in `$GAFFERRENDERMAN_TEXTURE_CACHE`, or in
/// `gafferRenderManTextures` in the temporary directory if that isn't set.
/// Set `GAFFERRENDERMAN_TEXTURE_CACHE` to an empty string to turn the
/// conversion off. If a conversion fails, a warning is emitted and
/// `fileName` is returned unchanged.
std::string textureFileName( const std::string &fileName, bool environment = false, const std::string &sWrap = "periodic", const std::string &tWrap = "periodic" );

} // namespace IECoreRenderMan::TextureAlgo
