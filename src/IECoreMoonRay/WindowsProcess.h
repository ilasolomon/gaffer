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

#ifdef _WIN32

#include <functional>
#include <map>
#include <memory>
#include <string>

namespace IECoreMoonRay
{

/// Runs MoonRay on Windows, which has no `popen()` that is safe in a program
/// without a console, and no way to stop the child when its parent is stopped.
namespace WindowsProcess
{

/// Quotes an argument for a command line, for programs that parse theirs as
/// the Visual C++ runtime does.
std::string quote( const std::string &argument );

/// Runs `commandLine` without a console window and waits for it, passing each
/// line of its output (stdout and stderr) to `lineCallback`. `environment` is
/// set on top of our own environment; variables with an empty value are
/// removed. If our process ends first, however it ends, the program is stopped
/// too. Returns the exit code. Throws if the program can't be started.
unsigned long run(
	const std::string &commandLine, const std::map<std::string, std::string> &environment,
	const std::function<void ( const std::string &line )> &lineCallback
);

/// A program that runs beside us : we write to its standard input, and read
/// its standard output and its messages (stderr) from threads of our own. It
/// is stopped with us, as `run()`'s is, and has a lower priority than we do.
class Process
{

	public :

		/// Starts it. Throws if that fails.
		Process( const std::string &commandLine, const std::map<std::string, std::string> &environment );
		/// Stops the program if it is still running. Any threads using
		/// `read()` and `readMessages()` must have finished : see `stop()`.
		~Process();

		/// Writes all the data. Returns false if the program has ended.
		bool write( const void *data, size_t size );
		/// Reads exactly `size` bytes, waiting for them. Returns false if the
		/// program ends first.
		bool read( void *data, size_t size );
		/// Passes on each line of its messages, until the program ends.
		void readMessages( const std::function<void ( const std::string &line )> &lineCallback );

		/// Stops the program, which makes the methods above return.
		void stop();
		/// Waits for the program to end, and returns its exit code.
		unsigned long exitCode();

	private :

		struct Data;
		std::unique_ptr<Data> m_data;

};

/// Describes how a program ended, eg "exited with status 1".
std::string describeExitCode( unsigned long exitCode );

} // namespace WindowsProcess

} // namespace IECoreMoonRay

#endif // _WIN32
