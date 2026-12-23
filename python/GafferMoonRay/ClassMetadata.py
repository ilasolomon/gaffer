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

import IECoreMoonRay

## Registers Gaffer metadata for the attributes of a MoonRay class, using the
# standard conventions (`label`, `description`, `layout:section`, presets),
# under `{targetPrefix}{attributeName}`. Used for the options
# (`option:moonray:*` from SceneVariables) and attributes
# (`attribute:moonray:*` from the Geometry classes).
#
# When `withDefaults` is True, `defaultValue` is registered too, which is what
# makes the Options and Attributes nodes create a plug.
def registerMetadata( className, targetPrefix, attributes = None, ignore = set(), withDefaults = True, sectionOverride = None ) :

	description = IECoreMoonRay.ClassAlgo.describe( className )
	names = attributes if attributes is not None else description["attributeNames"]

	for name in names :

		if name in ignore :
			continue

		attribute = description["attributes"][name]
		defaultValue = attribute.get( "defaultValue" )
		if defaultValue is None :
			# SceneObject attributes : no plug equivalent.
			continue
		if isinstance( defaultValue, IECore.Int64Data ) :
			defaultValue = IECore.IntData( defaultValue.value )

		target = targetPrefix + name
		metadata = attribute["metadata"]

		if withDefaults :
			Gaffer.Metadata.registerValue( target, "defaultValue", defaultValue )

		registerAttributeUI( target, attribute, sectionOverride )

__all__ = [ "registerMetadata", "registerAttributeUI" ]

# MoonRay labels are lower case ("pixel samples") : capitalise each word,
# keeping words that are already capitalised ("XPU", "UV") intact.
def __label( label ) :

	return " ".join( w[:1].upper() + w[1:] for w in label.replace( "_", " " ).split() )

def registerAttributeUI( target, attribute, sectionOverride = None ) :

	metadata = attribute["metadata"]
	label = metadata["label"].value if "label" in metadata else target.rpartition( ":" )[2]
	Gaffer.Metadata.registerValue( target, "label", __label( label ) )
	if "comment" in metadata :
		Gaffer.Metadata.registerValue( target, "description", metadata["comment"].value )

	section = sectionOverride or ( attribute["group"].value if "group" in attribute else "" )
	if section :
		Gaffer.Metadata.registerValue( target, "layout:section", section )

	if "enumNames" in attribute :
		Gaffer.Metadata.registerValue( target, "presetNames", IECore.StringVectorData( [ n.replace( "_", " " ).title() for n in attribute["enumNames"] ] ) )
		Gaffer.Metadata.registerValue( target, "presetValues", attribute["enumValues"] )
		Gaffer.Metadata.registerValue( target, "plugValueWidget:type", "GafferUI.PresetsPlugValueWidget" )

	if attribute["filename"].value :
		Gaffer.Metadata.registerValue( target, "plugValueWidget:type", "GafferUI.FileSystemPathPlugValueWidget" )
		Gaffer.Metadata.registerValue( target, "path:leaf", True )
