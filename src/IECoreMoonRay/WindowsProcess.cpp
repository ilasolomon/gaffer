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

#ifdef _WIN32

#include "WindowsProcess.h"

#include "IECore/Exception.h"

#include "fmt/format.h"

#include <algorithm>
#include <memory>
#include <vector>

#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>

using namespace std;

namespace
{

struct HandleCloser
{
	using pointer = HANDLE;
	void operator()( HANDLE h ) const
	{
		if( h && h != INVALID_HANDLE_VALUE )
		{
			CloseHandle( h );
		}
	}
};
using Handle = std::unique_ptr<void, HandleCloser>;

// From the code page `std::filesystem::path::string()` uses.
wstring widen( const string &s )
{
	if( s.empty() )
	{
		return wstring();
	}
	const int size = MultiByteToWideChar( CP_ACP, 0, s.data(), (int)s.size(), nullptr, 0 );
	wstring result( size, L'\0' );
	MultiByteToWideChar( CP_ACP, 0, s.data(), (int)s.size(), result.data(), size );
	return result;
}

[[noreturn]] void throwLastError( const string &what )
{
	const DWORD error = GetLastError();
	char *text = nullptr;
	FormatMessageA(
		FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS,
		nullptr, error, 0, reinterpret_cast<char *>( &text ), 0, nullptr
	);
	string message = text ? text : "";
	LocalFree( text );
	while( !message.empty() && isspace( (unsigned char)message.back() ) )
	{
		message.pop_back();
	}
	throw IECore::Exception( fmt::format( "{} : {} (error {})", what, message, error ) );
}

struct LessNoCase
{
	bool operator()( const wstring &a, const wstring &b ) const
	{
		return CompareStringOrdinal( a.c_str(), (int)a.size(), b.c_str(), (int)b.size(), /* ignoreCase = */ TRUE ) == CSTR_LESS_THAN;
	}
};

// Our environment with `changes`, as `CreateProcessW()` takes it : sorted
// `name=value` strings, each ended by a null, with another at the end.
vector<wchar_t> environmentBlock( const map<string, string> &changes )
{
	map<wstring, wstring, LessNoCase> variables;
	wchar_t *strings = GetEnvironmentStringsW();
	for( const wchar_t *s = strings; s && *s; s += wcslen( s ) + 1 )
	{
		const wstring variable( s );
		// Some names start with '=' : the current folders of the drives.
		const size_t equals = variable.find( L'=', 1 );
		if( equals != wstring::npos )
		{
			variables[variable.substr( 0, equals )] = variable.substr( equals + 1 );
		}
	}
	FreeEnvironmentStringsW( strings );

	for( const auto &[name, value] : changes )
	{
		if( value.empty() )
		{
			variables.erase( widen( name ) );
		}
		else
		{
			variables[widen( name )] = widen( value );
		}
	}

	vector<wchar_t> result;
	for( const auto &[name, value] : variables )
	{
		const wstring variable = name + L"=" + value;
		result.insert( result.end(), variable.begin(), variable.end() );
		result.push_back( L'\0' );
	}
	result.push_back( L'\0' );
	return result;
}

struct Pipe
{
	// `ours` isn't inherited by programs we run, and `theirs` is.
	Handle ours, theirs;
};

Pipe createPipe( bool weWrite, DWORD bufferSize = 0 )
{
	SECURITY_ATTRIBUTES inherited = { sizeof( SECURITY_ATTRIBUTES ), nullptr, TRUE };
	HANDLE readHandle = nullptr, writeHandle = nullptr;
	if( !CreatePipe( &readHandle, &writeHandle, &inherited, bufferSize ) )
	{
		throwLastError( "Can't create a pipe" );
	}
	Pipe result;
	result.ours.reset( weWrite ? writeHandle : readHandle );
	result.theirs.reset( weWrite ? readHandle : writeHandle );
	SetHandleInformation( result.ours.get(), HANDLE_FLAG_INHERIT, 0 );
	return result;
}

struct Program
{
	// The job stops the program when its last handle is closed, which Windows
	// does for us if our process ends.
	Handle job, process;
};

// Starts a program without a console window, with these inheritable handles as
// its standard ones.
Program start( const string &commandLine, const map<string, string> &environment, HANDLE input, HANDLE output, HANDLE error, DWORD flags = 0 )
{
	// It inherits just those handles. Otherwise a program started at the same
	// time by another thread could keep our pipe open.

	SIZE_T attributesSize = 0;
	InitializeProcThreadAttributeList( nullptr, 1, 0, &attributesSize );
	vector<char> attributesStorage( attributesSize );
	auto attributes = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>( attributesStorage.data() );
	if( !InitializeProcThreadAttributeList( attributes, 1, 0, &attributesSize ) )
	{
		throwLastError( "Can't initialise process attributes" );
	}
	std::unique_ptr<_PROC_THREAD_ATTRIBUTE_LIST, decltype( &DeleteProcThreadAttributeList )> attributesDeleter( attributes, &DeleteProcThreadAttributeList );
	// Listing the same one twice is an error.
	vector<HANDLE> handles = { input, output };
	if( error != output )
	{
		handles.push_back( error );
	}
	if( !UpdateProcThreadAttribute( attributes, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST, handles.data(), handles.size() * sizeof( HANDLE ), nullptr, nullptr ) )
	{
		throwLastError( "Can't set process attributes" );
	}

	Program result;
	result.job.reset( CreateJobObjectW( nullptr, nullptr ) );
	JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {};
	limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
	if( !result.job || !SetInformationJobObject( result.job.get(), JobObjectExtendedLimitInformation, &limits, sizeof( limits ) ) )
	{
		throwLastError( "Can't create a job object" );
	}

	STARTUPINFOEXW startup = {};
	startup.StartupInfo.cb = sizeof( startup );
	startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
	startup.StartupInfo.hStdInput = input;
	startup.StartupInfo.hStdOutput = output;
	startup.StartupInfo.hStdError = error;
	startup.lpAttributeList = attributes;

	wstring wideCommandLine = widen( commandLine );
	vector<wchar_t> block = environmentBlock( environment );
	PROCESS_INFORMATION information = {};
	if(
		!CreateProcessW(
			nullptr, wideCommandLine.data(), nullptr, nullptr, /* bInheritHandles = */ TRUE,
			CREATE_SUSPENDED | CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT | EXTENDED_STARTUPINFO_PRESENT | flags,
			block.data(), nullptr, &startup.StartupInfo, &information
		)
	)
	{
		throwLastError( fmt::format( "Failed to run {}", commandLine ) );
	}
	result.process.reset( information.hProcess );
	Handle thread( information.hThread );
	if( !AssignProcessToJobObject( result.job.get(), result.process.get() ) )
	{
		const DWORD lastError = GetLastError();
		TerminateProcess( result.process.get(), 1 );
		SetLastError( lastError );
		throwLastError( "Can't add a process to its job object" );
	}
	ResumeThread( thread.get() );
	return result;
}

// Until the program closes its end.
void readLines( HANDLE pipe, const std::function<void ( const std::string &line )> &lineCallback )
{
	string pending;
	char buffer[4096];
	DWORD size = 0;
	while( ReadFile( pipe, buffer, sizeof( buffer ), &size, nullptr ) && size )
	{
		pending.append( buffer, size );
		size_t start = 0, end;
		while( ( end = pending.find( '\n', start ) ) != string::npos )
		{
			lineCallback( pending.substr( start, end - start ) );
			start = end + 1;
		}
		pending.erase( 0, start );
	}
	if( !pending.empty() )
	{
		lineCallback( pending );
	}
}

unsigned long waitForExitCode( HANDLE process )
{
	WaitForSingleObject( process, INFINITE );
	DWORD exitCode = 1;
	GetExitCodeProcess( process, &exitCode );
	return exitCode;
}

} // namespace

std::string IECoreMoonRay::WindowsProcess::quote( const std::string &argument )
{
	if( !argument.empty() && argument.find_first_of( " \t\n\v\"" ) == string::npos )
	{
		return argument;
	}
	string result = "\"";
	size_t backslashes = 0;
	for( char c : argument )
	{
		if( c == '\\' )
		{
			backslashes++;
			continue;
		}
		// Backslashes are only special before a quote.
		result.append( c == '"' ? backslashes * 2 + 1 : backslashes, '\\' );
		backslashes = 0;
		result += c;
	}
	result.append( backslashes * 2, '\\' );
	return result + "\"";
}

unsigned long IECoreMoonRay::WindowsProcess::run(
	const std::string &commandLine, const std::map<std::string, std::string> &environment,
	const std::function<void ( const std::string &line )> &lineCallback
)
{
	// The program writes to a pipe, and reads nothing.

	Pipe output = createPipe( /* weWrite = */ false );
	SECURITY_ATTRIBUTES inherited = { sizeof( SECURITY_ATTRIBUTES ), nullptr, TRUE };
	Handle input( CreateFileW( L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, &inherited, OPEN_EXISTING, 0, nullptr ) );
	Program program = start( commandLine, environment, input.get(), output.theirs.get(), output.theirs.get() );
	// Ours is closed, so the pipe ends when the program closes its own.
	output.theirs.reset();

	readLines( output.ours.get(), lineCallback );
	return waitForExitCode( program.process.get() );
}

struct IECoreMoonRay::WindowsProcess::Process::Data
{
	Handle input, output, messages;
	Program program;
};

IECoreMoonRay::WindowsProcess::Process::Process( const std::string &commandLine, const std::map<std::string, std::string> &environment )
	:	m_data( std::make_unique<Data>() )
{
	Pipe input = createPipe( /* weWrite = */ true, 1 << 20 );
	Pipe output = createPipe( /* weWrite = */ false, 1 << 22 );
	Pipe messages = createPipe( /* weWrite = */ false );
	m_data->program = start( commandLine, environment, input.theirs.get(), output.theirs.get(), messages.theirs.get(), BELOW_NORMAL_PRIORITY_CLASS );
	m_data->input = std::move( input.ours );
	m_data->output = std::move( output.ours );
	m_data->messages = std::move( messages.ours );
}

IECoreMoonRay::WindowsProcess::Process::~Process()
{
	stop();
}

bool IECoreMoonRay::WindowsProcess::Process::write( const void *data, size_t size )
{
	auto p = static_cast<const char *>( data );
	while( size )
	{
		DWORD written = 0;
		if( !WriteFile( m_data->input.get(), p, (DWORD)std::min( size, (size_t)1 << 20 ), &written, nullptr ) )
		{
			return false;
		}
		p += written;
		size -= written;
	}
	return true;
}

bool IECoreMoonRay::WindowsProcess::Process::read( void *data, size_t size )
{
	auto p = static_cast<char *>( data );
	while( size )
	{
		DWORD numRead = 0;
		if( !ReadFile( m_data->output.get(), p, (DWORD)std::min( size, (size_t)1 << 22 ), &numRead, nullptr ) || !numRead )
		{
			return false;
		}
		p += numRead;
		size -= numRead;
	}
	return true;
}

void IECoreMoonRay::WindowsProcess::Process::readMessages( const std::function<void ( const std::string &line )> &lineCallback )
{
	readLines( m_data->messages.get(), lineCallback );
}

void IECoreMoonRay::WindowsProcess::Process::stop()
{
	TerminateJobObject( m_data->program.job.get(), 0 );
}

unsigned long IECoreMoonRay::WindowsProcess::Process::exitCode()
{
	return waitForExitCode( m_data->program.process.get() );
}

std::string IECoreMoonRay::WindowsProcess::describeExitCode( unsigned long exitCode )
{
	// Unhandled exceptions end a program with their code.
	const char *exception = nullptr;
	switch( exitCode )
	{
		case STATUS_ACCESS_VIOLATION : exception = "access violation"; break;
		case STATUS_STACK_OVERFLOW : exception = "stack overflow"; break;
		case STATUS_ILLEGAL_INSTRUCTION : exception = "illegal instruction"; break;
		case STATUS_INTEGER_DIVIDE_BY_ZERO : exception = "integer division by zero"; break;
		case STATUS_CONTROL_C_EXIT : return "was interrupted";
		case 0xC0000135 : return "couldn't start : one of the DLLs it needs wasn't found";
		case 0xC0000139 : return "couldn't start : one of the DLLs it needs is another version";
		case 0xC0000409 : exception = "abort or stack corruption"; break;
		default : break;
	}
	if( exception )
	{
		return fmt::format( "crashed : {} (0x{:08X})", exception, exitCode );
	}
	if( exitCode >= 0xC0000000 )
	{
		return fmt::format( "crashed (0x{:08X})", exitCode );
	}
	return fmt::format( "exited with status {}", exitCode );
}

#endif // _WIN32
