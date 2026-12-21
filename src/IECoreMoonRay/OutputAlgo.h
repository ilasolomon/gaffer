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

#include "IECoreScene/Output.h"

#include "scene_rdl2/scene/rdl2/SceneObject.h"

#include <string>
#include <vector>

namespace IECoreMoonRay
{

namespace OutputAlgo
{

/// An output's data, as MoonRay renders it.
struct AOV
{
	enum class Kind
	{
		/// `rgb` or `rgba` : MoonRay's beauty, and its alpha.
		Beauty,
		/// `z` or `float Z`.
		Depth,
		/// Anything else MoonRay can render, as a RenderOutput.
		RenderOutput,
		Unsupported
	};

	Kind kind = Kind::Unsupported;
	bool alpha = false;
	/// The channels' names in images : `layerName`, or the name in the data.
	std::string layerName;
	int numChannels = 0;
	/// `float id` and `float instanceID` : Gaffer's object and instance IDs,
	/// rendered from the `idAttribute` primitive attribute.
	bool id = false;
	std::string idAttribute;
	/// `cryptomatte object` : object names, as Cryptomatte. MoonRay names the
	/// channels `CryptomatteNN`, and reads the IDs from `cryptomattePrimitiveAttribute()`.
	bool cryptomatte = false;
};

/// The constant primitive attribute holding objects' Cryptomatte IDs.
const std::string &cryptomattePrimitiveAttribute();

/// The Cryptomatte ID of `name` : its MurmurHash3, as a float that is
/// neither denormal, infinite nor NaN (Cryptomatte specification).
float cryptomatteID( const std::string &name );

/// The Cryptomatte EXR header attributes for `names` (the `name`, `type` and
/// `value` of a MoonRay Metadata object), with the manifest that lets
/// Gaffer's Cryptomatte node and compositors match names to IDs.
void cryptomatteMetadata( const std::vector<std::string> &names, std::vector<std::string> &attributeNames, std::vector<std::string> &types, std::vector<std::string> &values );

/// Appends the `header:<name>` parameters of `output` as EXR header attributes
/// (the `name`, `type` and `value` of a MoonRay Metadata object). Types MoonRay
/// can't write are skipped with a warning.
void headerMetadata( const IECoreScene::Output *output, std::vector<std::string> &attributeNames, std::vector<std::string> &types, std::vector<std::string> &values );

/// The constant primitive attribute holding Gaffer's object IDs, as numbers.
const std::string &idPrimitiveAttribute();
/// The primitive attribute holding Gaffer's instance IDs, as numbers : constant,
/// or one per instance on a point instancer.
const std::string &instanceIDPrimitiveAttribute();

/// Supported data :
///
/// - `rgb`, `rgba`, `z`, `float Z` : the beauty, its alpha and the depth.
/// - `lpe <expression>` : a light path expression ("light aov"), in MoonRay's
///   syntax.
/// - `<type> shader:<expression>` : a material aov, such as `color shader:D.color`.
/// - `<type> primvar:<name>` : a primitive attribute.
/// - `<type> <name>`, for MoonRay's state variables (`P`, `N`, `Ng`, `St`, `dPds`,
///   `dPdt`, `dSdx`, `dSdy`, `dTdx`, `dTdy`, `Wp`, `depth`, `motionvec`) and
///   results (`alpha`, `weight`, `heat_map`, `wireframe`, `beauty_aux`, `alpha_aux`).
///
/// - `float id` : Gaffer's object IDs (`idPrimitiveAttribute()`), closest filtered.
/// - `float instanceID` : Gaffer's instance IDs (`instanceIDPrimitiveAttribute()`),
///   closest filtered.
/// - `cryptomatte object` : Cryptomatte for object names, in batch renders.
///
/// `<type>` is `float`, `color`, `vector`, `normal`, `point` or `uv`.
AOV parse( const IECore::InternedString &name, const IECoreScene::Output *output );

/// Sets up `renderOutput`, a RenderOutput, for `output`, whose `aov` is of kind
/// RenderOutput. The output's `filter` parameter becomes the `math_filter`,
/// `halfFloat` the `channel_format`, and `moonray:<name>` parameters set the
/// RenderOutput's attributes. Doesn't set `file_name` or `camera`.
void setRenderOutput( scene_rdl2::rdl2::SceneObject *renderOutput, const IECoreScene::Output *output, const AOV &aov );

} // namespace OutputAlgo

} // namespace IECoreMoonRay
