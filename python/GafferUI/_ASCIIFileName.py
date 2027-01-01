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

import contextlib
import ctypes
import os
import shutil
import tempfile

## On Windows, RenderMan's command line tools can't open files whose path has
# characters outside ASCII. This gives a name they can use for the existing
# file or folder `fileName` : the same name if it is ASCII, or else its short
# ("8.3") name. Returns `None` if there isn't one, since not all drives have
# short names.
def _shortFileName( fileName ) :

	if os.name != "nt" or fileName.isascii() :
		return fileName

	size = ctypes.windll.kernel32.GetShortPathNameW( fileName, None, 0 )
	buffer = ctypes.create_unicode_buffer( size + 1 )
	ctypes.windll.kernel32.GetShortPathNameW( fileName, buffer, size + 1 )
	return buffer.value if buffer.value and buffer.value.isascii() else None

## As `_shortFileName()`, for reading a file within a `with` block. Files without
# a short name are copied to the temporary folder until the end of the block.
@contextlib.contextmanager
def _asciiFileName( fileName ) :

	result = _shortFileName( fileName )
	if result is not None :
		yield result
		return

	with tempfile.TemporaryDirectory() as directory :
		copy = os.path.join( _shortFileName( directory ) or directory, "file" + os.path.splitext( fileName )[1] )
		shutil.copyfile( fileName, copy )
		yield copy
