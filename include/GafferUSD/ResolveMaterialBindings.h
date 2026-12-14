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

#include "GafferUSD/Export.h"
#include "GafferUSD/TypeIds.h"

#include "GafferScene/FilteredSceneProcessor.h"

#include "IECore/CompoundData.h"

namespace GafferUSD
{

/// Changes the material paths of `usd:material:binding*` attributes, for
/// when materials have been moved or renamed : the bindings written to USD
/// would otherwise point at paths that no longer exist. Each child of
/// `remapsPlug()` is a NameValuePlug whose name is the path to replace and
/// whose value is its new path. Paths match by whole components, and the
/// first matching remap is used. Filtered to everything by default.
class GAFFERUSD_API ResolveMaterialBindings : public GafferScene::FilteredSceneProcessor
{

	public :

		explicit ResolveMaterialBindings( const std::string &name=defaultName<ResolveMaterialBindings>() );
		~ResolveMaterialBindings() override;

		GAFFER_NODE_DECLARE_TYPE( GafferUSD::ResolveMaterialBindings, ResolveMaterialBindingsTypeId, GafferScene::FilteredSceneProcessor );

		Gaffer::ValuePlug *remapsPlug();
		const Gaffer::ValuePlug *remapsPlug() const;

		void affects( const Gaffer::Plug *input, AffectedPlugsContainer &outputs ) const override;

		/// Returns `path` with the first matching `( from, to )` pair applied,
		/// or `path` itself if none match.
		static std::string remap( const std::string &path, const std::vector<std::pair<std::string, std::string>> &remaps );

		/// Returns the material paths of `usd:material:binding*` attributes in
		/// `scene` that are not locations in `scene`, each mapped to a
		/// StringVectorData of the locations bound to it, sorted. USD would bind
		/// no material to these, unless another layer provides it.
		static IECore::CompoundDataPtr missingMaterials( const GafferScene::ScenePlug *scene );

	protected :

		void hashAttributes( const ScenePath &path, const Gaffer::Context *context, const GafferScene::ScenePlug *parent, IECore::MurmurHash &h ) const override;
		IECore::ConstCompoundObjectPtr computeAttributes( const ScenePath &path, const Gaffer::Context *context, const GafferScene::ScenePlug *parent ) const override;

	private :

		/// The enabled remaps, in order.
		std::vector<std::pair<std::string, std::string>> remaps() const;

		static size_t g_firstPlugIndex;

};

IE_CORE_DECLAREPTR( ResolveMaterialBindings )

} // namespace GafferUSD
