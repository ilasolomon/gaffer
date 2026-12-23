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

#include "GafferMoonRay/Export.h"
#include "GafferMoonRay/TypeIds.h"

#include "GafferScene/Shader.h"

namespace GafferMoonRay
{

/// Loads any MoonRay scene class that can be used as a shader : materials,
/// maps, normal maps, displacements, volume shaders, lights and light
/// filters. Parameters are created from the class's attribute declarations
/// (see IECoreMoonRay::ClassAlgo).
class GAFFERMOONRAY_API MoonRayShader : public GafferScene::Shader
{

	public :

		explicit MoonRayShader( const std::string &name=defaultName<MoonRayShader>() );
		~MoonRayShader() override;

		IE_CORE_DECLARERUNTIMETYPEDEXTENSION( GafferMoonRay::MoonRayShader, MoonRayShaderTypeId, GafferScene::Shader );

		void loadShader( const std::string &shaderName, bool keepExistingValues=false ) override;

		/// Returns the shader type ("moonray:surface", "moonray:light" etc) for a class,
		/// or "" if the class can't be used as a shader.
		static std::string shaderType( const std::string &className );

};

IE_CORE_DECLAREPTR( MoonRayShader )

} // namespace GafferMoonRay
