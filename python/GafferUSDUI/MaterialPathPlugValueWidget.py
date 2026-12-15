##########################################################################
#
#  Copyright (c) 2026, Gaffer[X] contributors. All rights reserved.
#
#  Redistribution and use in source and binary forms, with or without
#  modification, are permitted provided that the following conditions are
#  met:
#
#      * Redistributions of source code must retain the above
#        copyright notice, this list of conditions and the following
#        disclaimer.
#
#      * Redistributions in binary form must reproduce the above
#        copyright notice, this list of conditions and the following
#        disclaimer in the documentation and/or other materials provided with
#        the distribution.
#
#      * Neither the name of John Haddon nor the names of
#        any other contributors to this software may be used to endorse or
#        promote products derived from this software without specific prior
#        written permission.
#
#  THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS
#  IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
#  THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
#  PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR
#  CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
#  EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
#  PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
#  PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
#  LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
#  NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
#  SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
#
##########################################################################

import IECore

import Gaffer
import GafferScene
import GafferSceneUI

## Keeps the material locations of a ScenePath, and their ancestors. A material
# is a location in the `__materials` set (USD Material prims, as SceneReader reads
# them), or one with a `usd:schemaType` attribute of "Material" (the materials of a
# MaterialX Library, which SceneWriter writes as USD Material prims). Filtering on
# the set alone hid the Library's materials.
class MaterialPathFilter( Gaffer.PathFilter ) :

	def __init__( self, userData = None ) :

		Gaffer.PathFilter.__init__(
			self,
			userData if userData is not None else IECore.CompoundData( { "UI" : IECore.CompoundData( { "label" : IECore.StringData( "Show only materials" ) } ) } )
		)

	def _filter( self, paths, canceller ) :

		if not paths :
			return paths

		scene = paths[0].getScene()
		if scene is None :
			return paths

		with Gaffer.Context( paths[0].getContext(), canceller ) :
			materials = self.materialPaths( scene )

		keep = IECore.PathMatcher.Result.ExactMatch | IECore.PathMatcher.Result.DescendantMatch
		return [ p for p in paths if materials.match( str( p ) ) & keep ]

	## Returns the material locations of `scene`, as a PathMatcher.
	@staticmethod
	def materialPaths( scene ) :

		result = GafferScene.SceneAlgo.findAllWithAttribute( scene, "usd:schemaType", IECore.StringData( "Material" ) )
		if "__materials" in scene.setNames() :
			result.addPaths( scene.set( "__materials" ).value )
		return result

IECore.registerRunTimeTyped( MaterialPathFilter, typeName = "GafferUSDUI::MaterialPathFilter" )

## A ScenePathPlugValueWidget whose browser shows only material locations, with a
# "Show only materials" checkbox to turn the filter off.
class MaterialPathPlugValueWidget( GafferSceneUI.ScenePathPlugValueWidget ) :

	def __init__( self, plug, **kw ) :

		path = GafferScene.ScenePath( None, Gaffer.Context(), "/", filter = MaterialPathFilter() )
		GafferSceneUI.ScenePathPlugValueWidget.__init__( self, plug, path, **kw )
