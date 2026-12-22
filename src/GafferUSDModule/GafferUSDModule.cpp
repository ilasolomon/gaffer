//////////////////////////////////////////////////////////////////////////
//
//  Copyright (c) 2022, Cinesite VFX Ltd. All rights reserved.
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
//      * Neither the name of Image Engine Design nor the names of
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

#include "boost/python.hpp"

#include "GafferUSD/ResolveMaterialBindings.h"
#include "GafferUSD/USDAttributes.h"
#include "GafferUSD/USDLayerWriter.h"
#include "GafferUSD/USDLight.h"
#include "GafferUSD/USDMeshLight.h"
#include "GafferUSD/USDShader.h"

#include "GafferDispatchBindings/TaskNodeBinding.h"

#include "IECorePython/ScopedGILRelease.h"

using namespace boost::python;
using namespace GafferUSD;

namespace
{

std::string remapWrapper( const std::string &path, boost::python::object pythonRemaps )
{
	std::vector<std::pair<std::string, std::string>> remaps;
	for( boost::python::ssize_t i = 0, n = boost::python::len( pythonRemaps ); i < n; ++i )
	{
		boost::python::object r = pythonRemaps[i];
		remaps.push_back( {
			boost::python::extract<std::string>( r[0] ),
			boost::python::extract<std::string>( r[1] )
		} );
	}
	return ResolveMaterialBindings::remap( path, remaps );
}

IECore::CompoundDataPtr missingMaterialsWrapper( const GafferScene::ScenePlug &scene )
{
	// The scene may be computed by Python, such as by an Expression.
	IECorePython::ScopedGILRelease gilRelease;
	return ResolveMaterialBindings::missingMaterials( &scene );
}

} // namespace

BOOST_PYTHON_MODULE( _GafferUSD )
{

	GafferBindings::DependencyNodeClass<USDAttributes>();
	GafferBindings::DependencyNodeClass<USDShader>();
	GafferDispatchBindings::TaskNodeClass<USDLayerWriter>();
	GafferBindings::DependencyNodeClass<USDLight>();
	GafferBindings::DependencyNodeClass<USDMeshLight>();
	GafferBindings::DependencyNodeClass<ResolveMaterialBindings>()
		.def( "remap", &remapWrapper )
		.staticmethod( "remap" )
		.def( "missingMaterials", &missingMaterialsWrapper )
		.staticmethod( "missingMaterials" )
	;

}
