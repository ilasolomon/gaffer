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

namespace IECoreCycles::TextureAlgo
{

/// Cycles' OSL shading reads textures through OpenImageIO's texture system,
/// which is efficient only with tiled, MIP-mapped images. Plain images such
/// as PNGs or scanline EXRs are read in emulated tiles, decoding much of the
/// file again for each one, so the first pixels can take minutes. Returns the
/// path of a tiled, MIP-mapped copy of `fileName`, converted with OIIO's
/// `make_texture()` into a cache, as `maketx` would. Conversions are reused
/// until the source image changes. `<UDIM>` file names are supported,
/// converting every tile. Returns `fileName` unchanged if it is already tiled
/// and MIP-mapped, or isn't an image that can be converted.
///
/// The cache is in `$GAFFERCYCLES_TEXTURE_CACHE`, or in `gafferCyclesTextures`
/// in the temporary directory if that isn't set. Set
/// `GAFFERCYCLES_TEXTURE_CACHE` to an empty string to turn the conversion off.
/// If a conversion fails, a warning is emitted and `fileName` is returned
/// unchanged.
std::string textureFileName( const std::string &fileName );

/// Converts again every texture converted by `textureFileName()` in this
/// process whose source image has changed since. Renders keep reading the
/// previous conversion until their texture cache is flushed.
void refreshTextures();

} // namespace IECoreCycles::TextureAlgo
