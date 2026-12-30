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

#include "scene_rdl2/scene/rdl2/rdl2.h"

#include <filesystem>
#include <map>
#include <mutex>
#include <string>
#include <vector>

namespace IECoreMoonRay
{

/// Gives MoonRay tiled, MIP-mapped `.tx` copies of the textures it reads, as
/// `maketx --oiio` makes them (OpenImageIO's `make_texture()`). Untiled
/// textures without MIP maps, such as PNGs and JPEGs, make MoonRay's texture
/// reads very slow. The copies go in a cache directory of our own, never next
/// to the source files, under the source's absolute path plus ".tx". Each is
/// stamped with its source's modification time, and remade when that changes. Only the paths given
/// to MoonRay change : the scene, and the shaders as authored, keep theirs.
///
/// Paths are mapped in two steps, so that conversion can run in parallel
/// while scene translation holds the renderer's lock : `map()` returns the
/// cache path straight away and remembers where it was used, and `resolve()`,
/// called before rendering, converts the textures still pending. Paths whose
/// source is already a tiled, MIP-mapped texture, or whose conversion fails,
/// are set back to the source path.
class TextureCache
{

	public :

		TextureCache();

		/// Defaults to true.
		void setEnabled( bool enabled );
		/// An empty path uses the default : `$GAFFERMOONRAY_TX_CACHE`, or
		/// `${XDG_CACHE_HOME:-$HOME/.cache}/gaffermoonray/tx`
		/// (`%LOCALAPPDATA%\gaffermoonray\tx` on Windows).
		void setDirectory( const std::string &directory );

		/// True if the attribute holds a texture path that should be mapped :
		/// a String attribute flagged as a filename, or the `file` attribute
		/// of MoonRay's MaterialX shaders (`ND_*`), which aren't flagged.
		static bool isTextureAttribute( const scene_rdl2::rdl2::SceneObject *object, const scene_rdl2::rdl2::Attribute &attribute );

		/// Returns the path to give `attribute` of `object` in place of
		/// `source` : the cache path for a 2D image (`<UDIM>` tokens are
		/// kept, and every tile is converted), otherwise `source`.
		std::string map( const std::string &source, scene_rdl2::rdl2::SceneObject *object, const scene_rdl2::rdl2::Attribute &attribute );

		/// Converts the textures mapped since the last call, in parallel, and
		/// sets back to their source path any that can't be used. The
		/// objects must not be between `beginUpdate()` and `endUpdate()`.
		void resolve();

		/// The cache path for `source`, whether or not it exists.
		std::filesystem::path cachePath( const std::string &source ) const;

	private :

		struct Use
		{
			scene_rdl2::rdl2::SceneObject *object;
			const scene_rdl2::rdl2::Attribute *attribute;
		};

		enum class State
		{
			Pending,
			Converted,
			Source
		};

		struct Entry
		{
			std::string cachePath;
			State state = State::Pending;
			std::vector<Use> uses;
		};

		std::mutex m_mutex;
		bool m_enabled;
		std::filesystem::path m_directory;
		std::map<std::string, Entry> m_entries;

};

} // namespace IECoreMoonRay
