//////////////////////////////////////////////////////////////////////////
//
//  Copyright (c) 2011, John Haddon. All rights reserved.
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

#include "GafferUI/NameGadget.h"

#include "Gaffer/Metadata.h"
#include "Gaffer/Node.h"

#include "IECore/SimpleTypedData.h"

#include "boost/bind/bind.hpp"
#include "boost/bind/placeholders.hpp"

using namespace boost::placeholders;
using namespace GafferUI;

GAFFER_GRAPHCOMPONENT_DEFINE_TYPE( NameGadget );

namespace
{

const IECore::InternedString g_labelKey( "nodeGadget:label" );

} // namespace

NameGadget::NameGadget( Gaffer::GraphComponentPtr object )
	:	TextGadget( object->getName() ), m_object( object )
{
	object->nameChangedSignal().connect( boost::bind( &NameGadget::graphComponentNameChanged, this, ::_1 ) );
	if( auto node = IECore::runTimeCast<Gaffer::Node>( object.get() ) )
	{
		Gaffer::Metadata::nodeValueChangedSignal( node ).connect( boost::bind( &NameGadget::nodeMetadataChanged, this, ::_2 ) );
	}
	update();
}

NameGadget::~NameGadget()
{
}

void NameGadget::update()
{
	if( auto node = IECore::runTimeCast<Gaffer::Node>( m_object.get() ) )
	{
		if( auto label = Gaffer::Metadata::value<IECore::StringData>( node, g_labelKey ) )
		{
			if( !label->readable().empty() )
			{
				setText( label->readable() );
				return;
			}
		}
	}
	setText( m_object->getName() );
}

void NameGadget::graphComponentNameChanged( Gaffer::GraphComponentPtr object )
{
	update();
}

void NameGadget::nodeMetadataChanged( IECore::InternedString key )
{
	if( key == g_labelKey )
	{
		update();
	}
}
