//////////////////////////////////////////////////////////////////////////
//
//  Copyright (c) 2024, Cinesite VFX Ltd. All rights reserved.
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

#include "IECoreRenderMan/ShaderNetworkAlgo.h"

#include "ParamListAlgo.h"
#include "TextureAlgo.h"

#include "IECoreScene/ShaderNetworkAlgo.h"
#include "IECoreMaterialX/ShaderNetworkAlgo.h"

#include "IECore/DataAlgo.h"
#include "IECore/LRUCache.h"
#include "IECore/MessageHandler.h"
#include "IECore/SearchPath.h"
#include "IECore/StringAlgo.h"

#include "OSL/oslquery.h"

#include "Imath/ImathFun.h"

#include "boost/algorithm/string.hpp"
#include "boost/algorithm/string/predicate.hpp"
#include "boost/container/flat_map.hpp"
#include "boost/core/span.hpp"
#include "boost/filesystem/operations.hpp"
#include "boost/property_tree/xml_parser.hpp"

#include "fmt/format.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <optional>
#include <regex>
#include <unordered_set>

using namespace std;
using namespace Imath;
using namespace IECore;
using namespace IECoreScene;
using namespace IECoreRenderMan;

//////////////////////////////////////////////////////////////////////////
// VStructConditionalExpression
//////////////////////////////////////////////////////////////////////////

namespace
{

// Bare-bones implementation of vstruct conditionals, just sufficient to support
// all syntax currently used by `Pxr*` shaders. Uses a hand-written parser for
// now because the `boost::spirit` documentation makes my head hurt, no matter
// how many times it claims to be simple.
struct VStructConditionalExpression
{

	VStructConditionalExpression( const std::string &expression )
	{
		// We store the expression in tokenised form to simplify
		// later evaluation.
		const std::regex tokenRe( "(if|else|[(]|[)]|==|or|and|[a-zA-Z0-9_]+)" );
		auto b = std::sregex_iterator( expression.begin(), expression.end(), tokenRe );
		auto e = std::sregex_iterator();
		for( auto i = b; i != e; ++i )
		{
			m_tokens.push_back( i->str() );
		}
	}

	using Action = IECoreRenderMan::ShaderNetworkAlgo::VStructAction;
	using ParameterValueFunction = IECoreRenderMan::ShaderNetworkAlgo::ParameterValueFunction;
	using ParameterIsConnectedFunction = IECoreRenderMan::ShaderNetworkAlgo::ParameterIsConnectedFunction;

	Action evaluate( const ParameterValueFunction &valueFunction, const ParameterIsConnectedFunction &isConnectedFunction ) const
	{
		// The expression language is simple enough that we don't really need to build
		// an AST to evaluate it. So we simply evaluate the result while "parsing".
		// This is done using a simple recursive parser which consumes tokens from
		// a span.
		TokenSpan tokens( m_tokens );
		const Action result = evaluateAction( tokens, valueFunction, isConnectedFunction );
		if( tokens.size() )
		{
			throw runtime_error( fmt::format( "{} Unexpected tokens at end of vstruct expression", tokens.size() ) );
		}
		return result;
	}

	private :

		vector<InternedString> m_tokens;

		using TokenSpan = boost::span<const InternedString>;

		static Action evaluateAction( TokenSpan &tokens, const ParameterValueFunction &valueFunction, const ParameterIsConnectedFunction &isConnectedFunction )
		{
			Action result;
			if( tokens.empty() )
			{
				result.type = Action::Type::Connect;
				return result;
			}

			const InternedString t = takeToken( tokens );
			if( t == g_connectToken )
			{
				result.type = Action::Type::Connect;
			}
			else if( t == g_setToken )
			{
				result.type = IECoreRenderMan::ShaderNetworkAlgo::VStructAction::Type::Set;
				result.value = evaluateValue( tokens );
			}
			else
			{
				throw std::runtime_error( "Expected `connect` or `set`" );
			}

			if( !tokens.size() )
			{
				return result;
			}

			takeExpectedToken( tokens, g_ifToken );

			const bool b = evaluateBooleanExpression( tokens, valueFunction, isConnectedFunction );
			Action elseAction;
			if( tokens.size() )
			{
				takeExpectedToken( tokens, g_elseToken );
				elseAction = evaluateAction( tokens, valueFunction, isConnectedFunction );
			}

			return b ? result : elseAction;
		}

		// Note : this doesn't currently give any thought to operator precedence, but
		// is still sufficient to deal with all expressions in `Pxr*` shaders.
		static bool evaluateBooleanExpression( TokenSpan &tokens, const ParameterValueFunction &valueFunction, const ParameterIsConnectedFunction &isConnectedFunction )
		{
			bool operand1;
			if( tokens.size() && tokens[0] == g_openParenthesisToken )
			{
				int balance = 0;
				size_t i = 0;
				while( true )
				{
					if( tokens[i] == g_openParenthesisToken )
					{
						balance++;
					}
					else if( tokens[i] == g_closeParenthesisToken )
					{
						balance--;
					}
					if( balance == 0 )
					{
						break;
					}
					i++;
					if( i >= tokens.size() )
					{
						throw runtime_error( "Unbalanced parentheses" );
					}
				}
				TokenSpan parenthesisedTokens = tokens.subspan( 1, i - 1 );
				tokens = tokens.subspan( i + 1 );
				operand1 = evaluateBooleanExpression( parenthesisedTokens, valueFunction, isConnectedFunction );
			}
			else
			{
				operand1 = evaluateParameterComparison( tokens, valueFunction, isConnectedFunction );
			}

			if( !tokens.size() || ( tokens[0] != g_orToken && tokens[0] != g_andToken ) )
			{
				return operand1;
			}

			const InternedString op = takeToken( tokens );
			const bool operand2 = evaluateBooleanExpression( tokens, valueFunction, isConnectedFunction );

			if( op == g_orToken )
			{
				return operand1 || operand2;
			}
			else
			{
				return operand1 && operand2;
			}
		}

		static bool evaluateParameterComparison( TokenSpan &tokens, const ParameterValueFunction &valueFunction, const ParameterIsConnectedFunction &isConnectedFunction )
		{
			const InternedString parameter = takeToken( tokens );
			const InternedString op = takeToken( tokens );

			if( op == g_isToken )
			{
				takeExpectedToken( tokens, g_connectedToken );
				return isConnectedFunction( parameter );
			}

			if( op == g_equalToken )
			{
				const double v1 = evaluateValue( tokens );
				double v2 = toDouble( valueFunction( parameter ).get() );
				return v1 == v2;
			}
			else
			{
				throw std::runtime_error( fmt::format( "Expected operator, not {}", op ) );
			}
		}

		// We use doubles to represent values, although for the expressions we
		// actually care about I think even a bool would be sufficient.
		static double evaluateValue( TokenSpan &tokens )
		{
			const InternedString t = takeToken( tokens );
			size_t s;
			try
			{
				const double result = std::stod( t.string(), &s );
				if( s == t.string().size() )
				{
					return result;
				}
			}
			catch( ... )
			{
				// Fall through
			}
			throw runtime_error( fmt::format( "Bad value \"{}\"", t.string() ) );
		}

		static double toDouble( const IECore::Data *data )
		{
			if( !data )
			{
				return 0;
			}

			switch( data->typeId() )
			{
				case BoolDataTypeId :
					return static_cast<const BoolData *>( data )->readable();
				case IntDataTypeId :
					return static_cast<const IntData *>( data )->readable();
				case FloatDataTypeId :
					return static_cast<const FloatData *>( data )->readable();
				default :
					IECore::msg( IECore::Msg::Warning, "IECoreRenderMan", fmt::format( "VStruct expression referenced unsupported value type \"{}\"", data->typeName() ) );
					return 0;
			}
		}

		static InternedString takeToken( TokenSpan &tokens )
		{
			if( tokens.empty() )
			{
				throw runtime_error( "Expression ended unexpectedly" );
			}

			InternedString r = tokens[0];
			tokens = tokens.subspan( 1 );
			return r;
		}

		static InternedString takeExpectedToken( TokenSpan &tokens, InternedString expectedToken )
		{
			if( tokens.empty() || takeToken( tokens ) != expectedToken )
			{
				throw runtime_error( fmt::format( "Expected \"{}\"", expectedToken.string() ) );
			}
			return expectedToken;
		}

		static const InternedString g_andToken;
		static const InternedString g_orToken;
		static const InternedString g_equalToken;
		static const InternedString g_ifToken;
		static const InternedString g_elseToken;
		static const InternedString g_openParenthesisToken;
		static const InternedString g_closeParenthesisToken;
		static const InternedString g_connectToken;
		static const InternedString g_setToken;
		static const InternedString g_isToken;
		static const InternedString g_connectedToken;

};

const InternedString VStructConditionalExpression::g_andToken( "and" );
const InternedString VStructConditionalExpression::g_orToken( "or" );
const InternedString VStructConditionalExpression::g_equalToken( "==" );
const InternedString VStructConditionalExpression::g_ifToken( "if" );
const InternedString VStructConditionalExpression::g_elseToken( "else" );
const InternedString VStructConditionalExpression::g_openParenthesisToken( "(" );
const InternedString VStructConditionalExpression::g_closeParenthesisToken( ")" );
const InternedString VStructConditionalExpression::g_connectToken( "connect" );
const InternedString VStructConditionalExpression::g_setToken( "set" );
const InternedString VStructConditionalExpression::g_isToken( "is" );
const InternedString VStructConditionalExpression::g_connectedToken( "connected" );

} // namespace

//////////////////////////////////////////////////////////////////////////
// Internal ShaderInfo cache
//////////////////////////////////////////////////////////////////////////

namespace
{

struct VStructMember
{
	InternedString parameterName;
	// Only valid for outputs.
	VStructConditionalExpression conditionalExpression;
};

struct ParameterInfo
{
	pxrcore::DataType type;
	DataPtr defaultValue;
	unordered_map<InternedString, VStructMember> vStructMembers;
};

struct ShaderInfo
{
	riley::ShadingNode::Type type = riley::ShadingNode::Type::k_Invalid;
	using ParameterMap = std::unordered_map<InternedString, ParameterInfo>;
	ParameterMap parameters;

	const ParameterInfo *parameterInfo( InternedString parameterName ) const
	{
		auto it = parameters.find( parameterName );
		return it != parameters.end() ? &it->second : nullptr;
	}
};

using ConstShaderInfoPtr = std::shared_ptr<const ShaderInfo>;

void loadVStructMember( ShaderInfo::ParameterMap &parameters, InternedString parameter, const std::string &vStructMember, const std::string &conditionalExpression )
{
	vector<InternedString> tokens;
	StringAlgo::tokenize( vStructMember, '.', tokens );
	if( tokens.size() != 2 )
	{
		IECore::msg(
			IECore::Msg::Warning, "IECoreRenderMan",
			fmt::format( "Parameter \"{}\" has invalid vstructmember specification \"{}\"", parameter.string(), vStructMember )
		);
		return;
	}

	ParameterInfo &parameterInfo = parameters[tokens[0]];
	parameterInfo.vStructMembers.insert( { tokens[1], { parameter, conditionalExpression } } );
}

void loadParameters( const boost::property_tree::ptree &tree, ShaderInfo::ParameterMap &parameterMap )
{
	for( const auto &child : tree )
	{
		if( child.first == "param" )
		{
			const string name = child.second.get<string>( "<xmlattr>.name" );
			const string type = child.second.get<string>( "<xmlattr>.type" );
			ParameterInfo parameterInfo;
			if( type == "int" )
			{
				parameterInfo.type = pxrcore::DataType::k_integer;
			}
			else if( type == "float" )
			{
				parameterInfo.type = pxrcore::DataType::k_float;
			}
			else if( type == "color" )
			{
				parameterInfo.type = pxrcore::DataType::k_color;
			}
			else if( type == "point" )
			{
				parameterInfo.type = pxrcore::DataType::k_point;
			}
			else if( type == "vector" )
			{
				parameterInfo.type = pxrcore::DataType::k_vector;
			}
			else if( type == "normal" )
			{
				parameterInfo.type = pxrcore::DataType::k_normal;
			}
			else if( type == "matrix" )
			{
				parameterInfo.type = pxrcore::DataType::k_matrix;
			}
			else if( type == "string" )
			{
				parameterInfo.type = pxrcore::DataType::k_string;
			}
			else if( type == "bxdf" )
			{
				parameterInfo.type = pxrcore::DataType::k_bxdf;
			}
			else if( type == "lightfilter" )
			{
				parameterInfo.type = pxrcore::DataType::k_lightfilter;
			}
			else if( type == "samplefilter" )
			{
				parameterInfo.type = pxrcore::DataType::k_samplefilter;
			}
			else if( type == "displayfilter" )
			{
				parameterInfo.type = pxrcore::DataType::k_displayfilter;
			}
			else if( type == "struct" )
			{
				parameterInfo.type = pxrcore::DataType::k_struct;
			}
			else
			{
				IECore::msg( IECore::Msg::Warning, "IECoreRenderMan", fmt::format( "Unknown type `{}` for parameter \"{}\".", type, name ) );
				continue;
			}

			parameterMap[name] = parameterInfo;

			const string vStructMember = child.second.get<string>( "<xmlattr>.vstructmember", "" );
			if( vStructMember.size() )
			{
				// Note : Not loading a conditional expression here, as none of the
				// current C++ plugins use one.
				loadVStructMember( parameterMap, name, vStructMember, "" );
			}
		}
		else if( child.first == "page" )
		{
			loadParameters( child.second, parameterMap );
		}
	}
}

ConstShaderInfoPtr shaderInfoFromArgsFile( const boost::filesystem::path file )
{
	std::ifstream argsStream( file.string() );

	boost::property_tree::ptree tree;
	boost::property_tree::read_xml( argsStream, tree );

	auto result = std::make_shared<ShaderInfo>();

	// Get type

	const string shaderType = tree.get<string>( "args.shaderType.tag.<xmlattr>.value" );
	if( shaderType == "pattern" )
	{
		result->type = riley::ShadingNode::Type::k_Pattern;
	}
	else if( shaderType == "bxdf" )
	{
		result->type = riley::ShadingNode::Type::k_Bxdf;
	}
	else if( shaderType == "integrator" )
	{
		result->type = riley::ShadingNode::Type::k_Integrator;
	}
	else if( shaderType == "light" )
	{
		result->type = riley::ShadingNode::Type::k_Light;
	}
	else if( shaderType == "lightfilter" )
	{
		result->type = riley::ShadingNode::Type::k_LightFilter;
	}
	else if( shaderType == "projection" )
	{
		result->type = riley::ShadingNode::Type::k_Projection;
	}
	else if( shaderType == "displacement" )
	{
		result->type = riley::ShadingNode::Type::k_Displacement;
	}
	else if( shaderType == "samplefilter" )
	{
		result->type = riley::ShadingNode::Type::k_SampleFilter;
	}
	else if( shaderType == "displayfilter" )
	{
		result->type = riley::ShadingNode::Type::k_DisplayFilter;
	}

	// Load parameters

	loadParameters( tree.get_child( "args" ), result->parameters );

	return result;
}

const std::string stringMetadata( const std::string &name, const vector<OSL::OSLQuery::Parameter> &metadata, const std::string &defaultValue = "" )
{
	for( const auto &m : metadata )
	{
		if( m.name == name && m.sdefault.size() == 1 )
		{
			return m.sdefault[0].string();
		}
	}
	return defaultValue;
}

ConstShaderInfoPtr shaderInfoFromOSLQuery( OSL::OSLQuery &query )
{
	auto result = std::make_shared<ShaderInfo>();

	// This metadata seems to be the most reliable way of detecting
	// the minority of OSL shaders that are intended for use as display
	// or sample filters rather than patterns.
	const std::string schemaBase = stringMetadata( "usdSchemaDef_schemaBase", query.metadata() );
	if( schemaBase == "PxrDisplayFilterPluginBase" )
	{
		result->type = riley::ShadingNode::Type::k_DisplayFilter;
	}
	else if( schemaBase == "PxrSampleFilterPluginBase" )
	{
		result->type = riley::ShadingNode::Type::k_SampleFilter;
	}
	else
	{
		result->type = riley::ShadingNode::Type::k_Pattern;
	}

	for( const auto &parameter : query )
	{
		OIIO::TypeDesc type = parameter.type;
		type.unarray();

		ParameterInfo parameterInfo;
		if( type == OIIO::TypeInt )
		{
			parameterInfo.type = pxrcore::DataType::k_integer;
			// Currently, integer parameters are the only ones we need default values for.
			parameterInfo.defaultValue = new IntData( parameter.idefault[0] );
		}
		else if( type == OIIO::TypeFloat )
		{
			parameterInfo.type = pxrcore::DataType::k_float;
		}
		else if( type == OIIO::TypeColor )
		{
			parameterInfo.type = pxrcore::DataType::k_color;
		}
		else if( type == OIIO::TypePoint )
		{
			parameterInfo.type = pxrcore::DataType::k_point;
		}
		else if( type == OIIO::TypeVector )
		{
			parameterInfo.type = pxrcore::DataType::k_vector;
		}
		else if( type == OIIO::TypeNormal )
		{
			parameterInfo.type = pxrcore::DataType::k_normal;
		}
		else if( type == OIIO::TypeMatrix44 )
		{
			parameterInfo.type = pxrcore::DataType::k_matrix;
		}
		else if( type == OIIO::TypeString )
		{
			parameterInfo.type = pxrcore::DataType::k_string;
		}
		else if( parameter.isstruct )
		{
			parameterInfo.type = pxrcore::DataType::k_struct;
		}
		else
		{
			IECore::msg(
				IECore::Msg::Warning, "IECoreRenderMan",
				fmt::format(
					"Unknown type `{}` for parameter \"{}\" on shader \"{}\".",
					parameter.type, parameter.name, query.shadername()
				)
			);
			continue;
		}

		result->parameters[parameter.name.c_str()] = parameterInfo;

		const string vStructMember = stringMetadata( "vstructmember", parameter.metadata );
		if( !vStructMember.empty() )
		{
			loadVStructMember(
				result->parameters, parameter.name.c_str(), vStructMember,
				stringMetadata( "vstructConditionalExpr", parameter.metadata )
			);
		}
	}

	return result;
}

using ShaderInfoCache = IECore::LRUCache<string, ConstShaderInfoPtr>;

ShaderInfoCache g_shaderInfoCache(

	[]( const std::string &shaderName, size_t &cost ) -> ConstShaderInfoPtr {

		cost = 1;

		const char *rixPluginPath = getenv( "RMAN_RIXPLUGINPATH" );
		SearchPath rixSearchPath( rixPluginPath ? rixPluginPath : "" );
		boost::filesystem::path argsFileName = rixSearchPath.find( "Args/" + shaderName + ".args" );
		if( !argsFileName.empty() )
		{
			return shaderInfoFromArgsFile( argsFileName );
		}

		const char *oslSearchPath = getenv( "OSL_SHADER_PATHS" );
		OSL::OSLQuery oslQuery;
		if( oslQuery.open( shaderName, oslSearchPath ? oslSearchPath : "" ) )
		{
			return shaderInfoFromOSLQuery( oslQuery );
		}

		IECore::msg( IECore::Msg::Warning, "IECoreRenderMan", fmt::format( "Unable to find shader \"{}\".", shaderName ) );
		return nullptr;
	},

	/* maxCost = */ 10000

);

} // namespace

//////////////////////////////////////////////////////////////////////////
// `ShaderNetworkAlgo::convert()` implementation
//////////////////////////////////////////////////////////////////////////

namespace
{

using ArrayConnections = std::unordered_map<InternedString, vector<RtUString>>;
const std::regex g_arrayIndexRegex( R"((\w+)\[([0-9]+)\])" );

void convertConnection( const IECoreScene::ShaderNetwork::Connection &connection, const ShaderInfo *shaderInfo, RtParamList &paramList, ArrayConnections &arrayConnections )
{
	InternedString destination;
	std::optional<size_t> destinationIndex;

	std::smatch arrayIndexMatch;
	if( std::regex_match( connection.destination.name.string(), arrayIndexMatch, g_arrayIndexRegex ) )
	{
		destination = arrayIndexMatch.str( 1 ).c_str();
		destinationIndex = std::stoi( arrayIndexMatch.str( 2 ) );
	}
	else
	{
		destination = connection.destination.name;
	}

	auto parameterInfo = shaderInfo->parameterInfo( destination );
	if( !parameterInfo )
	{
		IECore::msg(
			IECore::Msg::Warning, "IECoreRenderMan",
			fmt::format(
				"Unable to translate connection to `{}.{}` because its type is not known",
				connection.destination.shader.string(), connection.destination.name.string()
			)
		);
		return;
	}

	std::string reference = connection.source.shader;
	if(
		connection.source.name.string().size() &&
		// Several node types don't have named outputs, and
		// connections will silently fail if we include a name.
		parameterInfo->type != pxrcore::DataType::k_displayfilter &&
		parameterInfo->type != pxrcore::DataType::k_samplefilter &&
		parameterInfo->type != pxrcore::DataType::k_bxdf &&
		parameterInfo->type != pxrcore::DataType::k_lightfilter
	)
	{
		reference += ":" + connection.source.name.string();
	}
	const RtUString referenceU( reference.c_str() );

	if( !destinationIndex )
	{
		RtParamList::ParamInfo const info = {
			RtUString( destination.c_str() ),
			parameterInfo->type,
			pxrcore::DetailType::k_reference,
			1,
			false,
			false,
			false
		};

		paramList.SetParam( info, &referenceU );
	}
	else
	{
		// We must connect all array elements at once. Buffer up for
		// later connection.
		auto &array = arrayConnections[destination];
		array.resize( max( array.size(), *destinationIndex + 1 ) );
		array[*destinationIndex] = referenceU;
	}
}

using HandleSet = std::unordered_set<InternedString>;

const InternedString g_inputMaterial( "inputMaterial" );

void convertShaderNetworkWalk( const ShaderNetwork::Parameter &outputParameter, const IECoreScene::ShaderNetwork *shaderNetwork, vector<riley::ShadingNode> &shadingNodes, HandleSet &visited )
{
	if( !visited.insert( outputParameter.shader ).second )
	{
		return;
	}

	const IECoreScene::Shader *shader = shaderNetwork->getShader( outputParameter.shader );
	ConstShaderInfoPtr shaderInfo = g_shaderInfoCache.get( shader->getName() );
	if( !shaderInfo )
	{
		return;
	}

	riley::ShadingNode node = {
		shaderInfo->type,
		RtUString( shader->getName().c_str() ),
		RtUString( outputParameter.shader.c_str() ),
		RtParamList()
	};

	for( const auto &[parameterName, parameterValue] : shader->parameters() )
	{
		if( std::regex_match( parameterName.string(), g_arrayIndexRegex ) )
		{
			// Ignore array element values for now. Gaffer generates these when
			// we use ArrayPlugs to represent shader parameters, but RenderMan
			// only accepts whole arrays as values. In practice, we're only using
			// ArrayPlugs where RenderMan is only interested in connections and not
			// values anyway, so we're not losing anything.
			continue;
		}
		else if( shader->getName() == "PxrDisplace" && parameterName == g_inputMaterial )
		{
			// The PxrDisplace shader comes in two flavours - C++ and OSL. The OSL version
			// declares an `inputMaterial` parameter that the C++ version doesn't have, and
			// it seems like RenderMan always uses the C++ version internally. Avoid
			// `inputMaterial, unknown or mismatched input parameter` warning that we'd get
			// if we tried to pass a value for it.
			continue;
		}
		else if( auto v3f = runTimeCast<const V3fData>( parameterValue.get() ); v3f && v3f->getInterpretation() == GeometricData::None )
		{
			// V3f values without an interpretation (eg. MaterialX `vector3` values) would be
			// passed as three floats, which RenderMan doesn't accept for `vector`, `point` or
			// `normal` parameters : the whole node is dropped silently. Use the parameter's
			// own type instead.
			GeometricData::Interpretation interpretation = GeometricData::None;
			if( const ParameterInfo *parameterInfo = shaderInfo->parameterInfo( parameterName ) )
			{
				switch( parameterInfo->type )
				{
					case pxrcore::DataType::k_vector : interpretation = GeometricData::Vector; break;
					case pxrcore::DataType::k_point : interpretation = GeometricData::Point; break;
					case pxrcore::DataType::k_normal : interpretation = GeometricData::Normal; break;
					default : break;
				}
			}
			if( interpretation != GeometricData::None )
			{
				V3fDataPtr tagged = new V3fData( v3f->readable(), interpretation );
				ParamListAlgo::convertParameter( RtUString( parameterName.c_str() ), tagged.get(), node.params );
			}
			else
			{
				ParamListAlgo::convertParameter( RtUString( parameterName.c_str() ), parameterValue.get(), node.params );
			}
		}
		else
		{
			ParamListAlgo::convertParameter( RtUString( parameterName.c_str() ), parameterValue.get(), node.params );
		}
	}

	ArrayConnections arrayConnections;
	for( const auto &connection : shaderNetwork->inputConnections( outputParameter.shader ) )
	{
		convertShaderNetworkWalk( connection.source, shaderNetwork, shadingNodes, visited );
		convertConnection( connection, shaderInfo.get(), node.params, arrayConnections );
	}

	for( const auto &[destination, references] : arrayConnections )
	{
		RtParamList::ParamInfo const info = {
			RtUString( destination.c_str() ),
			shaderInfo->parameters.at( destination ).type,
			pxrcore::DetailType::k_reference,
			(uint32_t)references.size(),
			true,
			false,
			false
		};

		node.params.SetParam( info, references.data() );
	}

	shadingNodes.push_back( node );
}

const InternedString g_sunDirectionParameter( "sunDirection" );


const InternedString g_filterTypeParameter( "filtertype" );
const InternedString g_closestFilterName( "closest" );
const InternedString g_cubicFilterName( "cubic" );
const InternedString g_linearFilterName( "linear" );

template<typename T>
T parameterValue( const Shader *shader, InternedString parameterName, const T &defaultValue )
{
	if( auto d = shader->parametersData()->member<TypedData<T>>( parameterName ) )
	{
		return d->readable();
	}

	if constexpr( is_same_v<remove_cv_t<T>, Color3f > )
	{
		// Correction for USD files which author `float3` instead of `color3f`.
		// See `ShaderNetworkAlgoTest.testConvertUSDFloat3ToColor3f()`.
		if( auto d = shader->parametersData()->member<V3fData>( parameterName ) )
		{
			return d->readable();
		}
		// Conversion of Color4 to Color3, for cases like converting `UsdUVTexture.scale`
		// to `PxrTexture.colorScale`.
		if( auto d = shader->parametersData()->member<Color4fData>( parameterName ) )
		{
			const Color4f &c = d->readable();
			return Color3f( c[0], c[1], c[2] );
		}
	}
	else if constexpr( is_same_v<remove_cv_t<T>, V3f > )
	{
		// Conversion of V2f to V3f, for cases like converting `UsdPrimvarReader_float2.fallback`
		// to `PxrPrimvar.defaultFloat3`
		if( auto d = shader->parametersData()->member<V2fData>( parameterName ) )
		{
			const V2f &v = d->readable();
			return V3f( v[0], v[1], 0.f );
		}
	}
	else if constexpr( is_same_v<remove_cv_t<T>, std::string> )
	{
		// Support for USD `token`, which will be loaded as `InternedString`, but which
		// we want to translate to `string`.
		if( auto d = shader->parametersData()->member<InternedStringData>( parameterName ) )
		{
			return d->readable().string();
		}
	}
	else if constexpr( is_same_v<remove_cv_t<T>, int > )
	{
		// String to Enum for special-case `ND_image.filtertype` to `PxrTexture.filter`.
		// PxrTexture's filter enum numbers: 0 == closest, 1 == cubic, 2 == linear.
		if( boost::starts_with( shader->getName(), "ND_image" ) && parameterName == g_filterTypeParameter )
		{
			// A token from USD, or a string from MaterialX documents and Gaffer.
			std::optional<InternedString> filterType;
			if( auto d = shader->parametersData()->member<InternedStringData>( parameterName ) )
			{
				filterType = d->readable();
			}
			else if( auto d = shader->parametersData()->member<StringData>( parameterName ) )
			{
				filterType = InternedString( d->readable() );
			}
			if( filterType )
			{
				const InternedString &s = *filterType;
				if( s == g_closestFilterName )
				{
					return 0;
				}
				else if( s == g_cubicFilterName )
				{
					return 1;
				}
				else if( s == g_linearFilterName )
				{
					return 2;
				}
			}
		}
	}
	else if constexpr( is_same_v<remove_cv_t<T>, float > )
	{
		// Conversion of V2f to the first value eg. `ND_normalmap_vector2`
		if( auto d = shader->parametersData()->member<V2fData>( parameterName ) )
		{
			const V2f &v = d->readable();
			return v[0];
		}
	}

	return defaultValue;
}

// RenderMan only reads textures made by `txmake`, so other images are converted.
// Shader name, parameter name, and whether the texture is an environment map.
const vector<tuple<InternedString, InternedString, bool>> g_textureParameters = {
	{ "PxrTexture", "filename", false },
	{ "PxrNormalMap", "filename", false },
	{ "PxrBump", "filename", false },
	{ "PxrMultiTexture", "filename0", false },
	{ "PxrMultiTexture", "filename1", false },
	{ "PxrMultiTexture", "filename2", false },
	{ "PxrMultiTexture", "filename3", false },
	{ "PxrMultiTexture", "filename4", false },
	{ "PxrMultiTexture", "filename5", false },
	{ "PxrMultiTexture", "filename6", false },
	{ "PxrMultiTexture", "filename7", false },
	{ "PxrMultiTexture", "filename8", false },
	{ "PxrMultiTexture", "filename9", false },
	{ "PxrRectLight", "lightColorMap", false },
	{ "PxrDomeLight", "lightColorMap", true },
};

// True for the parameters of MaterialX OSL shaders (from `IECoreMaterialX::ShaderNetworkAlgo::convertToOSLNodes()`)
// that name a texture file : `file` on `tiledimage`, `hextiledimage` and so on, and `filex`, `filey`
// and `filez` on `triplanarprojection`. RenderMan's OSL `texture()` returns black for anything that
// isn't made by `txmake`, without an error. `ND_image` becomes a native `PxrTexture`, but the others
// stay as OSL.
bool isMtlxTextureParameter( const Shader *shader, InternedString parameterName )
{
	return
		shader->getName().find( "/__mtlx/__ND_" ) != string::npos &&
		boost::starts_with( parameterName.string(), "file" )
	;
}

void convertTextures( ShaderNetwork *network )
{
	vector<pair<InternedString, ShaderPtr>> newShaders;
	for( const auto &[handle, shader] : network->shaders() )
	{
		ShaderPtr newShader;
		for( const auto &[parameterName, value] : shader->parameters() )
		{
			const auto fileName = runTimeCast<const StringData>( value.get() );
			if( !fileName || fileName->readable().empty() || !isMtlxTextureParameter( shader.get(), parameterName ) )
			{
				continue;
			}
			const string texture = TextureAlgo::textureFileName( fileName->readable(), /* environment = */ false );
			if( texture != fileName->readable() )
			{
				if( !newShader )
				{
					newShader = shader->copy();
				}
				newShader->parameters()[parameterName] = new StringData( texture );
			}
		}
		for( const auto &[shaderName, parameterName, environment] : g_textureParameters )
		{
			if( shader->getName() != shaderName.string() )
			{
				continue;
			}
			auto fileName = shader->parametersData()->member<StringData>( parameterName );
			if( !fileName )
			{
				continue;
			}
			const string texture = TextureAlgo::textureFileName( fileName->readable(), environment );
			if( texture != fileName->readable() )
			{
				if( !newShader )
				{
					newShader = shader->copy();
				}
				newShader->parameters()[parameterName] = new StringData( texture );
			}
		}
		if( newShader )
		{
			newShaders.push_back( { handle, newShader } );
		}
	}

	for( auto &[handle, shader] : newShaders )
	{
		network->setShader( handle, std::move( shader ) );
	}
}

void correctParameters( ShaderNetwork *network )
{
	const Shader *shader = network->outputShader();
	if( shader && shader->getName() == "PxrEnvDayLight" )
	{
		ShaderPtr newShader = shader->copy();

		// The incoming object-space coordinates of `sunDirection` is in our Y-up coordinate system.
		// But RenderMan's orientation is Z-up, so we transform from our coordinate system to RenderMan's
		// so the parameter is intuitive to work with and the appearance of the shader matches expectations.
		const V3f direction = parameterValue( newShader.get(), g_sunDirectionParameter, V3f( 0.f, 1.f, 0.f ) );
		newShader->parameters()[g_sunDirectionParameter] = new V3fData( V3f( direction.x, -direction.z, direction.y ) );

		network->setShader( network->getOutput().shader, std::move( newShader ) );
	}
}

// Returns true if `parameter` is a parameter of the shader in its own right, rather
// than a component of one (eg. the members of OSL struct parameters, like the `in.x`
// and `in.y` of MaterialX `vector2` inputs).
bool isShaderParameter( const IECoreScene::ShaderNetwork *network, const ShaderNetwork::Parameter &parameter )
{
	if( parameter.name.string().find( '.' ) == string::npos )
	{
		return false;
	}
	const Shader *shader = network->getShader( parameter.shader );
	if( !shader )
	{
		return false;
	}
	ConstShaderInfoPtr shaderInfo = g_shaderInfoCache.get( shader->getName() );
	return shaderInfo && shaderInfo->parameterInfo( parameter.name );
}

// As `IECoreScene::ShaderNetworkAlgo::addComponentConnectionAdapters()`, but leaving
// connections to and from struct members alone. Adapting them would throw, because
// the struct itself has no value, and connect the wrong parameters.
void addComponentConnectionAdaptersExceptStructMembers( IECoreScene::ShaderNetwork *network )
{
	vector<ShaderNetwork::Connection> memberConnections;
	for( const auto &[handle, shader] : network->shaders() )
	{
		for( const auto &connection : network->inputConnections( handle ) )
		{
			if( isShaderParameter( network, connection.destination ) || isShaderParameter( network, connection.source ) )
			{
				memberConnections.push_back( connection );
			}
		}
	}

	for( const auto &connection : memberConnections )
	{
		network->removeConnection( connection );
	}

	IECoreScene::ShaderNetworkAlgo::addComponentConnectionAdapters( network );

	for( const auto &connection : memberConnections )
	{
		network->addConnection( connection );
	}
}

ShaderNetworkPtr preprocessedNetwork( const IECoreScene::ShaderNetwork *shaderNetwork )
{
	ShaderNetworkPtr result = shaderNetwork->copy();

	correctParameters( result.get() );
	IECoreScene::ShaderNetworkAlgo::expandRamps( result.get() );
	IECoreRenderMan::ShaderNetworkAlgo::convertUSDShaders( result.get() );
	IECoreMaterialX::ShaderNetworkAlgo::convertToOSLNodes( result.get(), "renderman", false );
	IECoreRenderMan::ShaderNetworkAlgo::resolveVStructs( result.get() );
	addComponentConnectionAdaptersExceptStructMembers( result.get() );
	convertTextures( result.get() );

	return result;
}

template<typename T>
T *attributeCast( const IECore::RunTimeTyped *v, const IECore::InternedString &name )
{
	if( !v )
	{
		return nullptr;
	}

	T *t = IECore::runTimeCast<T>( v );
	if( t )
	{
		return t;
	}

	IECore::msg( IECore::Msg::Warning, "IECoreRenderMan::ShaderNetworkAlgo", fmt::format( "Expected {} but got {} for attribute \"{}\".", T::staticTypeName(), v->typeName(), name.c_str() ) );
	return nullptr;
}

template<typename T>
const T *attribute( const CompoundObject::ObjectMap &attributes, IECore::InternedString name )
{
	auto it = attributes.find( name );
	if( it == attributes.end() )
	{
		return nullptr;
	}

	return attributeCast<const T>( it->second.get(), name );
}

pair<InternedString, const ShaderNetwork *> shaderNetworkAttribute( const CompoundObject::ObjectMap &attributes, const vector<InternedString> &attributeNames )
{
	for( const auto &name : attributeNames )
	{
		if( const auto *shaderNetwork = attribute<ShaderNetwork>( attributes, name ) )
		{
			return { name, shaderNetwork };
		}
	}
	return { InternedString(), nullptr };
}

} // namespace

std::vector<riley::ShadingNode> IECoreRenderMan::ShaderNetworkAlgo::convert( const IECoreScene::ShaderNetwork *network )
{
	ConstShaderNetworkPtr preprocessedNetwork = ::preprocessedNetwork( network );
	vector<riley::ShadingNode> result;
	result.reserve( preprocessedNetwork->size() );

	HandleSet visited;
	convertShaderNetworkWalk( preprocessedNetwork->getOutput(), preprocessedNetwork.get(), result, visited );

	return result;
}

//////////////////////////////////////////////////////////////////////////
// `ShaderNetworkAlgo::combineLightFilters()` implementation
//////////////////////////////////////////////////////////////////////////

IECoreScene::ConstShaderNetworkPtr IECoreRenderMan::ShaderNetworkAlgo::combineLightFilters( const std::vector<const IECoreScene::ShaderNetwork *> networks )
{
	if( networks.empty() )
	{
		return nullptr;
	}

	if( networks.size() == 1 )
	{
		return networks[0];
	}

	unordered_map<string, size_t> numConnections;

	ShaderNetworkPtr combinedNetwork = new ShaderNetwork;
	auto combinerHandle = combinedNetwork->addShader(
		"combiner", new Shader( "PxrCombinerLightFilter", "lightFilter" )
	);
	combinedNetwork->setOutput( { combinerHandle, "out" } );

	for( auto network : networks )
	{
		const Shader *outputShader = network->outputShader();
		if( !outputShader )
		{
			continue;
		}

		string combineMode = "mult";
		if( auto combineModeData = outputShader->parametersData()->member<StringData>( "combineMode" ) )
		{
			combineMode = combineModeData->readable();
		}

		ShaderNetwork::Parameter filterHandle = IECoreScene::ShaderNetworkAlgo::addShaders( combinedNetwork.get(), network );

		const size_t connectionIndex = numConnections[combineMode]++;
		combinedNetwork->addConnection(
			ShaderNetwork::Connection( filterHandle, { combinerHandle, fmt::format( "{}[{}]", combineMode, connectionIndex ) } )
		);
	}

	return combinedNetwork;
}

//////////////////////////////////////////////////////////////////////////
// `ShaderNetworkAlgo::convertUSDShaders()` implementation
//////////////////////////////////////////////////////////////////////////

namespace
{

// Traits class to handle the GeometricTypedData fiasco.
template<typename T>
struct DataTraits
{

	using DataType = IECore::TypedData<T>;

};

template<typename T>
struct DataTraits<Vec2<T> >
{

	using DataType = IECore::GeometricTypedData<Vec2<T>>;

};

template<typename T>
struct DataTraits<Vec3<T> >
{

	using DataType = IECore::GeometricTypedData<Vec3<T>>;

};

template<typename T>
void transferUSDParameter( ShaderNetwork *network, InternedString shaderHandle, const Shader *usdShader, InternedString usdName, Shader *shader, InternedString name, const T &defaultValue )
{
	shader->parameters()[name] = new typename DataTraits<T>::DataType( parameterValue( usdShader, usdName, defaultValue ) );

	if( ShaderNetwork::Parameter input = network->input( { shaderHandle, usdName } ) )
	{
		if( name != usdName )
		{
			network->addConnection( { input, { shaderHandle, name } } );
			network->removeConnection( { input, { shaderHandle, usdName } } );
		}
	}
}

const InternedString g_aParameterName( "a" );
const InternedString g_angleParameter( "angle" );
const InternedString g_angleExtentParameter( "angleExtent" );
const InternedString g_areaNormalizeParameter( "areaNormalize" );
const InternedString g_bParameterName( "b" );
const InternedString g_biasParameter( "bias" );
const InternedString g_bumpNormalParameter( "bumpNormal" );
const InternedString g_clearcoatDoubleSidedParameter( "clearcoatDoubleSided" );
const InternedString g_clearcoatFaceColorParameter( "clearcoatFaceColor" );
const InternedString g_clearcoatEdgeColorParameter( "clearcoatEdgeColor" );
const InternedString g_clearcoatRoughnessParameter( "clearcoatRoughness" );
const InternedString g_colorOffsetParameter( "colorOffset" );
const InternedString g_colorParameter( "color" );
const InternedString g_colorScaleParameter( "colorScale" );
const InternedString g_colorTemperatureParameter( "colorTemperature" );
const InternedString g_coneAngleParameter( "coneAngle" );
const InternedString g_coneSoftnessParameter( "coneSoftness" );
const InternedString g_defaultFloatParameter( "defaultFloat" );
const InternedString g_defaultFloat3Parameter( "defaultFloat3" );
const InternedString g_defaultIntParameter( "defaultInt" );
const InternedString g_diffuseParameter( "diffuse" );
const InternedString g_diffuseColorParameter( "diffuseColor" );
const InternedString g_diffuseDoubleSidedParameter( "diffuseDoubleSided" );
const InternedString g_diffuseGainParameter( "diffuseGain") ;
const InternedString g_emissionColorParameter( "emissionColor" );
const InternedString g_emissionFocusParameter( "emissionFocus" );
const InternedString g_emissionFocusTintParameter( "emissionFocusTint" );
const InternedString g_emissiveColorParameter( "emissiveColor" );
const InternedString g_emitColorParameter( "emitColor" );
const InternedString g_enableColorTemperatureParameter( "enableColorTemperature" );
const InternedString g_enableShadowsParameter( "enableShadows" );
const InternedString g_enableTemperatureParameter( "enableTemperature" );
const InternedString g_exposureParameter( "exposure" );
const InternedString g_fallbackParameter( "fallback" );
const InternedString g_gParameterName( "g" );
const InternedString g_glassIorParameter( "glassIor" );
const InternedString g_glassRoughnessParameter( "glassRoughness" );
const InternedString g_glowColorParameter( "glowColor" );
const InternedString g_glowGainParameter( "glowGain" );
const InternedString g_heightParameter( "height" );
const InternedString g_iesProfileParameter( "iesProfile" );
const InternedString g_iesProfileScaleParameter( "iesProfileScale" );
const InternedString g_iesProfileNormalizeParameter( "iesProfileNormalize" );
const InternedString g_intensityParameter( "intensity" );
const InternedString g_lengthParameter( "length" );
const InternedString g_lightColorParameter( "lightColor" );
const InternedString g_lightColorMapParameter( "lightColorMap" );
const InternedString g_mainfoldParameter( "mainfold" );
const InternedString g_manifoldQParameter( "manifold.Q" );
const InternedString g_manifoldQNParameter( "manifold.QN" );
const InternedString g_manifoldQradiusParameter( "manifold.Qradius" );
const InternedString g_normalParameter( "normal" );
const InternedString g_normalInParameter( "normalIn" );
const InternedString g_normalizeParameter( "normalize" );
const InternedString g_offsetSParameter( "offsetS" );
const InternedString g_offsetTParameter( "offsetT" );
const InternedString g_offsetXParameter( "offsetX" );
const InternedString g_offsetYParameter( "offsetY" );
const InternedString g_prefParameter( "pref" );
const InternedString g_presenceParameter( "presence" );
const InternedString g_rParameterName( "r" );
const InternedString g_radiusParameter( "radius" );
const InternedString g_refractionGainParameter( "refractionGain" );
const InternedString g_resultFParameter( "resultF" );
const InternedString g_resultIParameter( "resultI" );
const InternedString g_resultRParameter( "resultR" );
const InternedString g_resultGParameter( "resultG" );
const InternedString g_resultBParameter( "resultB" );
const InternedString g_resultAParameter( "resultA" );
const InternedString g_resultRGBParameter( "resultRGB" );
const InternedString g_resultQParameter( "result.Q" );
const InternedString g_resultQNParameter( "result.QN" );
const InternedString g_resultQradiusParameter( "result.Qradius" );
const InternedString g_rgbParameterName( "rgb" );
const InternedString g_rotateZParameter( "rotateZ" );
const InternedString g_rotationParameter( "rotation" );
const InternedString g_roughSpecularDoubleSidedParameter( "roughSpecularDoubleSided" );
const InternedString g_scaleSParameter( "scaleS" );
const InternedString g_scaleTParameter( "scaleT" );
const InternedString g_scaleXParameter( "scaleX" );
const InternedString g_scaleYParameter( "scaleY" );
const InternedString g_shadowColorParameter( "shadowColor" );
const InternedString g_shadowColorUSDParameter( "shadow:color" );
const InternedString g_shadowDistanceParameter( "shadowDistance" );
const InternedString g_shadowDistanceUSDParameter( "shadow:distance" );
const InternedString g_shadowEnableParameter( "shadow:enable" );
const InternedString g_shadowFalloffParameter( "shadowFalloff" );
const InternedString g_shadowFalloffUSDParameter( "shadow:falloff" );
const InternedString g_shadowFalloffGammaParameter( "shadowFalloffGamma");
const InternedString g_shadowFalloffGammaUSDParameter( "shadow:falloffGamma" );
const InternedString g_shapingConeAngleParameter( "shaping:cone:angle" );
const InternedString g_shapingConeSoftnessParameter( "shaping:cone:softness" );
const InternedString g_shapingFocusParameter( "shaping:focus" );
const InternedString g_shapingFocusTintParameter( "shaping:focusTint" );
const InternedString g_shapingIesFileParameter( "shaping:ies:file" );
const InternedString g_shapingIesAngleScaleParameter( "shaping:ies:angleScale" );
const InternedString g_shapingIesNormalizeParameter( "shaping:ies:normalize" );
const InternedString g_specularParameter( "specular" );
const InternedString g_specularDoubleSidedParameter( "specularDoubleSided" );
const InternedString g_specularEdgeColorParameter( "specularEdgeColor" );
const InternedString g_specularFaceColorParameter( "specularFaceColor" );
const InternedString g_specularIorParameter( "specularIor" );
const InternedString g_specularModelTypeParameter( "specularModelType" );
const InternedString g_specularRoughnessParameter( "specularRoughness" );
const InternedString g_stParameter( "st" );
const InternedString g_temperatureParameter( "temperature" );
const InternedString g_textureColorParameter( "textureColor" );
const InternedString g_textureFileParameter( "texture:file" );
const InternedString g_textureFormatParameter( "texture:format" );
const InternedString g_transformParameter( "transform" );
const InternedString g_treatAsPointParameter( "treatAsPoint" );
const InternedString g_treatAsLineParameter( "treatAsLine" );
const InternedString g_typeParameter( "type" );
const InternedString g_usdPrimvarReaderIntShaderName( "UsdPrimvarReader_int" );
const InternedString g_usdPrimvarReaderFloatShaderName( "UsdPrimvarReader_float" );
const InternedString g_usdUVTextureShaderName( "UsdUVTexture" );
const InternedString g_varnameParameter( "varname" );
const InternedString g_widthParameter( "width" );

const std::string g_renderManLightNamespace( "ri:light:" );

const InternedString g_lightAttributeName( "light" );
// Returns `names` followed by the same names with the `:full` suffix. USD material
// bindings with the `full` purpose are loaded by IECoreUSD with that suffix (eg.
// `mtlx:surface:full`), and are what a final render should use when there is no
// all-purpose binding (Houdini often binds by purpose only). Plain names come first,
// so that shaders assigned in Gaffer win over purpose bindings loaded from USD.
std::vector<IECore::InternedString> withFullPurpose( std::initializer_list<IECore::InternedString> names )
{
	std::vector<IECore::InternedString> result( names );
	for( const auto &name : names )
	{
		result.push_back( name.string() + ":full" );
	}
	return result;
}

const vector<InternedString> g_surfaceAttributeNames = withFullPurpose( { "ri:surface", "surface" } );

const std::vector<InternedString> g_pxrSurfaceParameters = {
	g_diffuseGainParameter,
	g_diffuseColorParameter,
	g_specularFaceColorParameter,
	g_specularEdgeColorParameter,
	g_specularRoughnessParameter,
	g_specularIorParameter,
	g_clearcoatFaceColorParameter,
	g_clearcoatEdgeColorParameter,
	g_clearcoatRoughnessParameter,
	g_glowGainParameter,
	g_glowColorParameter,
	g_bumpNormalParameter,
	g_glassIorParameter,
	g_glassRoughnessParameter,
	g_refractionGainParameter,
	g_presenceParameter
};

const std::unordered_map<std::string, std::tuple<std::string, InternedString, std::variant<float, V3f, int>>> g_primVarMap = {
	{ "UsdPrimvarReader_float", { "float", g_defaultFloatParameter, 0.f } },
	{ "UsdPrimvarReader_float2", { "float2", g_defaultFloat3Parameter, V3f( 0.f ) } },
	{ "UsdPrimvarReader_float3", { "vector", g_defaultFloat3Parameter, V3f( 0.f ) } },
	{ "UsdPrimvarReader_normal", { "normal", g_defaultFloat3Parameter, V3f( 0.f ) } },
	{ "UsdPrimvarReader_point", { "point", g_defaultFloat3Parameter, V3f( 0.f ) } },
	{ "UsdPrimvarReader_vector", { "vector", g_defaultFloat3Parameter, V3f( 0.f ) } },
	{ "UsdPrimvarReader_int", { "int", g_defaultIntParameter, 0 } }
};

void transferUSDLightParameters( ShaderNetwork *network, InternedString shaderHandle, const Shader *usdShader, Shader *shader, const float defaultIntensity = 1.f )
{
	transferUSDParameter( network, shaderHandle, usdShader, g_colorParameter, shader, g_lightColorParameter, Color3f( 1.f, 1.f, 1.f ) );
	transferUSDParameter( network, shaderHandle, usdShader, g_diffuseParameter, shader, g_diffuseParameter, 1.0f );
	transferUSDParameter( network, shaderHandle, usdShader, g_exposureParameter, shader, g_exposureParameter, 0.0f );
	transferUSDParameter( network, shaderHandle, usdShader, g_intensityParameter, shader, g_intensityParameter, defaultIntensity );
	transferUSDParameter( network, shaderHandle, usdShader, g_specularParameter, shader, g_specularParameter, 1.0f );
	transferUSDParameter( network, shaderHandle, usdShader, g_enableColorTemperatureParameter, shader, g_enableTemperatureParameter, false );
	transferUSDParameter( network, shaderHandle, usdShader, g_colorTemperatureParameter, shader, g_temperatureParameter, 6500.f );

	transferUSDParameter( network, shaderHandle, usdShader, g_shadowEnableParameter, shader, g_enableShadowsParameter, true );
	transferUSDParameter( network, shaderHandle, usdShader, g_shadowColorUSDParameter, shader, g_shadowColorParameter, Color3f( 0 ) );
	transferUSDParameter( network, shaderHandle, usdShader, g_shadowDistanceUSDParameter, shader, g_shadowDistanceParameter, -1.f );
	transferUSDParameter( network, shaderHandle, usdShader, g_shadowFalloffUSDParameter, shader, g_shadowFalloffParameter, -1.f );
	transferUSDParameter( network, shaderHandle, usdShader, g_shadowFalloffGammaUSDParameter, shader, g_shadowFalloffGammaParameter, 1.f );

	for( const auto &[name, value] : usdShader->parameters() )
	{
		if( boost::starts_with( name.string(), g_renderManLightNamespace ) )
		{
			shader->parameters()[name.string().substr(g_renderManLightNamespace.size())] = value;
		}
	}
}

void transferUSDShapingParameters( ShaderNetwork *network, InternedString shaderHandle, const Shader *usdShader, Shader *shader )
{
	if( auto dFile = usdShader->parametersData()->member<StringData>( g_shapingIesFileParameter ) )
	{
		if( !dFile->readable().empty() )
		{
			shader->parameters()[g_iesProfileParameter] = new StringData( dFile->readable() );
			transferUSDParameter( network, shaderHandle, usdShader, g_shapingIesAngleScaleParameter, shader, g_iesProfileScaleParameter, 0.f );
			transferUSDParameter( network, shaderHandle, usdShader, g_shapingIesNormalizeParameter, shader, g_iesProfileNormalizeParameter, false );
		}
	}

	if( auto dAngle = usdShader->parametersData()->member<FloatData>( g_shapingConeAngleParameter ) )
	{
		shader->parameters()[g_coneAngleParameter] = new FloatData( dAngle->readable() );
		const float softness = parameterValue( usdShader, g_shapingConeSoftnessParameter, 0.f );
		shader->parameters()[g_coneSoftnessParameter] = new FloatData( softness );
	}

	if( auto dFocus = usdShader->parametersData()->member<FloatData>( g_shapingFocusParameter ) )
	{
		shader->parameters()[g_emissionFocusParameter] = new FloatData( dFocus->readable() );
		const Color3f tint = parameterValue( usdShader, g_shapingFocusTintParameter, Color3f( 0.f, 0.f, 0.f ) );
		shader->parameters()[g_emissionFocusTintParameter] = new Color3fData( tint );
	}
}

// standard_surface

const InternedString g_emissionParameter( "emission" );
const InternedString g_emissionValueParameter( "emission_value" );

const InternedString g_subsurfaceParameter( "subsurface" );
const InternedString g_subsurfaceValueParameter( "subsurface_value" );

const InternedString g_diffuseRoughnessParameter( "diffuseRoughness" );
const InternedString g_specularFresnelModeParameter( "specularFresnelMode" );
const InternedString g_specularExtinctionCoeffParameter( "specularExtinctionCoeff" );
const InternedString g_specularAnisotropyParameter( "specularAnisotropy" );
const InternedString g_clearcoatModelTypeParameter( "clearcoatModelType" );
const InternedString g_clearcoatAnisotropyParameter( "clearcoatAnisotropy" );
const InternedString g_reflectionGainParameter( "reflectionGain" );
const InternedString g_refractionColorParameter( "refractionColor" );
const InternedString g_glassAnisotropyParameter( "glassAnisotropy" );
const InternedString g_thinGlassParameter( "thinGlass" );
const InternedString g_ssAlbedoParameter( "ssAlbedo" );
const InternedString g_extinctionParameter( "extinction" );
const InternedString g_g0Parameter( "g0" );
const InternedString g_subsurfaceGainParameter( "subsurfaceGain" );
const InternedString g_subsurfaceColorParameter( "subsurfaceColor" );
const InternedString g_subsurfaceDmfpParameter( "subsurfaceDmfp" );
const InternedString g_subsurfaceDmfpColorParameter( "subsurfaceDmfpColor" );
const InternedString g_subsurfaceDirectionalityParameter( "subsurfaceDirectionality" );
const InternedString g_diffuseTransmitGainParameter( "diffuseTransmitGain" );
const InternedString g_diffuseTransmitColorParameter( "diffuseTransmitColor" );
const InternedString g_fuzzGainParameter( "fuzzGain" );
const InternedString g_fuzzColorParameter( "fuzzColor" );
const InternedString g_fuzzConeAngleParameter( "fuzzConeAngle" );
const InternedString g_iridescenceModeParameter( "iridescenceMode" );
const InternedString g_iridescenceFaceGainParameter( "iridescenceFaceGain" );
const InternedString g_iridescenceEdgeGainParameter( "iridescenceEdgeGain" );
const InternedString g_iridescenceThicknessParameter( "iridescenceThickness" );
const InternedString g_orientationParameter( "orientation" );

const std::vector<InternedString> g_standardSurfaceParameters = {
	g_diffuseGainParameter,
	g_diffuseColorParameter,
	g_diffuseRoughnessParameter,
	g_specularFresnelModeParameter,
	g_specularModelTypeParameter,
	g_specularFaceColorParameter,
	g_specularEdgeColorParameter,
	g_specularRoughnessParameter,
	g_specularIorParameter,
	g_specularExtinctionCoeffParameter,
	g_specularAnisotropyParameter,
	g_clearcoatModelTypeParameter,
	g_clearcoatFaceColorParameter,
	g_clearcoatEdgeColorParameter,
	g_clearcoatRoughnessParameter,
	g_clearcoatAnisotropyParameter,
	g_glowGainParameter,
	g_glowColorParameter,
	g_reflectionGainParameter,
	g_refractionGainParameter,
	g_refractionColorParameter,
	g_glassIorParameter,
	g_glassRoughnessParameter,
	g_glassAnisotropyParameter,
	g_thinGlassParameter,
	g_ssAlbedoParameter,
	g_extinctionParameter,
	g_g0Parameter,
	g_subsurfaceGainParameter,
	g_subsurfaceColorParameter,
	g_subsurfaceDmfpParameter,
	g_subsurfaceDmfpColorParameter,
	g_subsurfaceDirectionalityParameter,
	g_diffuseTransmitGainParameter,
	g_diffuseTransmitColorParameter,
	g_diffuseDoubleSidedParameter,
	g_fuzzGainParameter,
	g_fuzzColorParameter,
	g_fuzzConeAngleParameter,
	g_iridescenceModeParameter,
	g_iridescenceFaceGainParameter,
	g_iridescenceEdgeGainParameter,
	g_iridescenceThicknessParameter,
	g_bumpNormalParameter,
};

// Lama

// MaterialX's Lama node definitions use mostly the same parameter names as the
// native Lama shaders, so most parameters are transferred as they are. The add and mix nodes
// have BSDF and EDF variants, which both map to the same native shader, because
// `LamaEmission` is a BxDF like the other Lama shaders.
const std::unordered_map<std::string, std::string> g_lamaNameMap = {
	{ "ND_lama_surface", "LamaSurface" },
	{ "ND_lama_add_bsdf", "LamaAdd" },
	{ "ND_lama_add_edf", "LamaAdd" },
	{ "ND_lama_mix_bsdf", "LamaMix" },
	{ "ND_lama_mix_edf", "LamaMix" },
	{ "ND_lama_layer_bsdf", "LamaLayer" },
	{ "ND_lama_conductor", "LamaConductor" },
	{ "ND_lama_dielectric", "LamaDielectric" },
	{ "ND_lama_diffuse", "LamaDiffuse" },
	{ "ND_lama_emission", "LamaEmission" },
	{ "ND_lama_generalized_schlick", "LamaGeneralizedSchlick" },
	{ "ND_lama_iridescence", "LamaIridescence" },
	{ "ND_lama_sheen", "LamaSheen" },
	{ "ND_lama_sss", "LamaSSS" },
	{ "ND_lama_translucent", "LamaTranslucent" },
};

// Except for these. RenderMan's Lama shaders list the MaterialX names as hidden
// parameters, but ignore them : the native names must be used.
const std::unordered_map<std::string, std::vector<std::pair<InternedString, InternedString>>> g_lamaParameterRenames = {
	{ "LamaDiffuse", { { "color", "diffuseColor" }, { "normal", "diffuseNormal" } } },
	{ "LamaConductor", { { "normal", "conductorNormal" } } },
	{ "LamaDielectric", { { "normal", "dielectricNormal" }, { "direction", "anisotropyDirection" }, { "rotation", "anisotropyRotation" } } },
	{ "LamaGeneralizedSchlick", { { "normal", "genSchlickNormal" } } },
	{ "LamaEmission", { { "color", "emissionColor" } } },
	{ "LamaSheen", { { "color", "sheenColor" }, { "normal", "sheenNormal" } } },
	{ "LamaSSS", { { "color", "sssColor" }, { "normal", "sssNormal" } } },
	{ "LamaTranslucent", { { "color", "translucentColor" }, { "normal", "translucentNormal" } } },
};

InternedString lamaParameterName( const std::string &lamaShader, InternedString mtlxName )
{
	auto it = g_lamaParameterRenames.find( lamaShader );
	if( it != g_lamaParameterRenames.end() )
	{
		for( const auto &[from, to] : it->second )
		{
			if( from == mtlxName )
			{
				return to;
			}
		}
	}
	return mtlxName;
}

// image

const InternedString g_mtlxImageFloatShader( "ND_image_float" );
const InternedString g_mtlxImageColor3Shader( "ND_image_color3" );
const InternedString g_mtlxImageColor4Shader( "ND_image_color4" );
const InternedString g_mtlxImageVector2Shader( "ND_image_vector2" );
const InternedString g_mtlxImageVector3Shader( "ND_image_vector3" );
const InternedString g_mtlxImageVector4Shader( "ND_image_vector4" );

const InternedString g_resultNGParameter( "resultNG" );

const InternedString g_fileParameter( "file" );
const InternedString g_filenameParameter( "filename" );
const InternedString g_defaultParameter( "default" );
const InternedString g_missingColorParameter( "missingColor" );
const InternedString g_filterParameter( "filter" );
const InternedString g_missingAlphaParameter( "missingAlpha" );
const InternedString g_texcoordParameter( "texcoord" );
const InternedString g_nameUvSetParameter( "name_uvSet" );

const InternedString g_resultParameter( "result" );
const InternedString g_resultNParameter( "resultN" );

const InternedString g_inParameter( "in" );
const InternedString g_inputRGBParameter( "inputRGB" );
const InternedString g_scaleParameter( "scale" );
const InternedString g_displacementParameter( "displacement" );
const InternedString g_dispScalarParameter( "dispScalar" );
const InternedString g_dispAmountParameter( "dispAmount" );
const InternedString g_dispRemapModeParameter( "dispRemapMode" );
const InternedString g_dispTypeParameter( "dispType" );
const InternedString g_dispVectorParameter( "dispVector" );
const InternedString g_resultXYZParameter( "resultXYZ" );
const InternedString g_vectorSpaceParameter( "vectorSpace" );
const InternedString g_bumpScaleParameter( "bumpScale" );

const InternedString g_tangentParameter( "tangent" );
const InternedString g_bitangentParameter( "bitangent" );

const std::vector<std::string> g_mtlxImageShaders = {
	g_mtlxImageFloatShader.string(),
	g_mtlxImageColor3Shader.string(),
	g_mtlxImageColor4Shader.string(),
	g_mtlxImageVector2Shader.string(),
	g_mtlxImageVector3Shader.string(),
	g_mtlxImageVector4Shader.string(),
};

// Texture colour spaces

const InternedString g_fileColorspaceParameter( "file_colorspace" );
const InternedString g_sourceColorSpaceParameter( "sourceColorSpace" );
const InternedString g_linearizeParameter( "linearize" );

// Lowercase names for sRGB-encoded textures, as authored by USD (`sourceColorSpace`),
// MaterialX and the common OCIO configs.
const std::unordered_set<std::string> g_srgbColorSpaces = {
	"srgb",
	"srgb_texture",
	"srgb_tx",
	"srgb - texture",
	"utility - srgb - texture",
	"input - generic - srgb - texture",
	"srgb encoded rec.709 (srgb)",
};

// Lowercase names for textures that need no conversion. `auto` is included because
// MaterialX's own conversion doesn't convert it either.
const std::unordered_set<std::string> g_linearColorSpaces = {
	"",
	"auto",
	"raw",
	"data",
	"non-color",
	"utility - raw",
	"lin_rec709",
	"lin_srgb",
	"linear",
	"scene_linear",
	"utility - linear - srgb",
	"linear rec.709 (srgb)",
};

// `PxrTexture` returns texels as they are stored, and `IECoreMaterialX::ShaderNetworkAlgo::convertToOSLNodes()`
// can't add its colour transforms once a texture has been swapped for `PxrTexture`. So
// we convert sRGB textures here, with `linearize`. Other colour spaces aren't converted.
void convertTextureColorSpace( const InternedString &handle, const string &authored, Shader *pxrTexture )
{
	const string colorSpace = boost::algorithm::to_lower_copy( authored );
	if( g_srgbColorSpaces.count( colorSpace ) )
	{
		pxrTexture->parameters()[g_linearizeParameter] = new IntData( 1 );
	}
	else if( !g_linearColorSpaces.count( colorSpace ) )
	{
		IECore::msg(
			IECore::Msg::Warning, "convertUSDShaders",
			fmt::format( "Unsupported colour space \"{}\" on shader \"{}\". The texture will not be converted.", authored, handle.string() )
		);
	}
}

const InternedString g_outParameter( "out" );

// Texture wrap modes

const InternedString g_uaddressmodeParameter( "uaddressmode" );
const InternedString g_vaddressmodeParameter( "vaddressmode" );
const InternedString g_wrapSParameter( "wrapS" );
const InternedString g_wrapTParameter( "wrapT" );

// `PxrTexture` has no wrap modes : `txmake` stores them in the texture. Returns
// the `txmake` mode for a MaterialX `uaddressmode` or `vaddressmode`, or a USD
// `wrapS` or `wrapT`.
string txmakeWrapMode( const string &mode, const InternedString &handle )
{
	if( mode == "clamp" )
	{
		return "clamp";
	}
	else if( mode == "constant" || mode == "black" )
	{
		return "black";
	}
	else if( mode == "mirror" )
	{
		IECore::msg(
			IECore::Msg::Warning, "convertUSDShaders",
			fmt::format( "Unsupported wrap mode \"mirror\" on shader \"{}\". Using \"periodic\" instead.", handle.string() )
		);
	}
	// `periodic`, USD's `repeat`, and USD's `useMetadata`, which reads the mode
	// from the image : images converted by `txmake` are periodic unless told
	// otherwise.
	return "periodic";
}

// Converts the `filename` of `pxrTexture` with `txmake`, using the wrap modes of
// `shader`, the MaterialX or USD texture it replaces. Conversions without wrap
// modes are left to `convertTextures()`. Returns true if the texture clamps in t,
// which needs `flipTOnce()` once its manifold is connected.
bool convertTextureWrapModes( const InternedString &handle, const Shader *shader, InternedString sParameter, InternedString tParameter, const string &defaultMode, Shader *pxrTexture )
{
	const auto fileName = pxrTexture->parametersData()->member<StringData>( g_filenameParameter );
	if( !fileName || fileName->readable().empty() )
	{
		return false;
	}

	const string sWrap = txmakeWrapMode( parameterValue( shader, sParameter, defaultMode ), handle );
	const string tWrap = txmakeWrapMode( parameterValue( shader, tParameter, defaultMode ), handle );
	if( sWrap != "periodic" || tWrap != "periodic" )
	{
		pxrTexture->parameters()[g_filenameParameter] = new StringData(
			TextureAlgo::textureFileName( fileName->readable(), /* environment = */ false, sWrap, tWrap )
		);
	}
	// UDIM tiles are always clamped, and need the usual flip.
	return tWrap == "clamp" && fileName->readable().find( "<UDIM>" ) == string::npos;
}

const InternedString g_invertTParameter( "invertT" );

// `PxrManifold2D` flips t within each unit square, as `2 * floor( t ) + 1 - t`, so
// that UDIM tiles stay in place, and `PxrTexture` does the same without a manifold.
// Outside 0-1 that turns `clamp` upside down : below 0, t clamps to the top edge
// of the texture. So a texture that clamps in t gets a manifold of its own that
// flips t once, as `1 - t`. Transformed manifolds are left alone, as RenderMan
// doesn't combine its transform with that the same way, and a warning is emitted.
void flipTOnce( ShaderNetwork *network, const InternedString &handle )
{
	const ShaderNetwork::Parameter input = network->input( { handle, g_manifoldQParameter } );
	ShaderPtr manifold;
	if( !input )
	{
		manifold = new Shader( "PxrManifold2D", "osl:shader" );
	}
	else
	{
		const Shader *inputShader = network->getShader( input.shader );
		if( boost::starts_with( inputShader->getName(), "ND_texcoord" ) )
		{
			// As `convertUSDShaders()` converts it.
			manifold = new Shader( "PxrManifold2D", "osl:shader" );
			manifold->parameters()[g_nameUvSetParameter] = new StringData( "st" );
		}
		else if( inputShader->getName() == "PxrManifold2D" )
		{
			if(
				parameterValue( inputShader, g_angleParameter, 0.0f ) != 0.0f ||
				parameterValue( inputShader, g_scaleSParameter, 1.0f ) != 1.0f ||
				parameterValue( inputShader, g_scaleTParameter, 1.0f ) != 1.0f ||
				parameterValue( inputShader, g_offsetSParameter, 0.0f ) != 0.0f ||
				parameterValue( inputShader, g_offsetTParameter, 0.0f ) != 0.0f
			)
			{
				IECore::msg(
					IECore::Msg::Warning, "convertUSDShaders",
					fmt::format( "Texture \"{}\" clamps in t but its coordinates are transformed. It will clamp to the wrong edge outside 0-1.", handle.string() )
				);
				return;
			}
			manifold = inputShader->copy();
		}
		else
		{
			return;
		}
		network->removeConnection( { { input.shader, g_resultQParameter }, { handle, g_manifoldQParameter } } );
		for( const auto &[source, destination] : { std::pair( g_resultQNParameter, g_manifoldQNParameter ), std::pair( g_resultQradiusParameter, g_manifoldQradiusParameter ) } )
		{
			if( network->input( { handle, destination } ) == ShaderNetwork::Parameter( input.shader, source ) )
			{
				network->removeConnection( { { input.shader, source }, { handle, destination } } );
			}
		}
	}

	manifold->parameters()[g_invertTParameter] = new IntData( 0 );
	manifold->parameters()[g_scaleTParameter] = new FloatData( -1.0f );
	manifold->parameters()[g_offsetTParameter] = new FloatData( 1.0f );
	const InternedString manifoldHandle = network->addShader( handle.string() + "ClampManifold", std::move( manifold ) );
	network->addConnection( { { manifoldHandle, g_resultQParameter }, { handle, g_manifoldQParameter } } );
	network->addConnection( { { manifoldHandle, g_resultQNParameter }, { handle, g_manifoldQNParameter } } );
	network->addConnection( { { manifoldHandle, g_resultQradiusParameter }, { handle, g_manifoldQradiusParameter } } );
}

// True if `fileName` names a file that can't be found. `PxrTexture` leaves `resultA`
// undefined for those, rather than using `missingAlpha`. File names with tokens,
// like `<UDIM>`, aren't checked.
bool missingTexture( const string &fileName )
{
	if( fileName.empty() || fileName.find( '<' ) != string::npos || fileName.find( '$' ) != string::npos )
	{
		return false;
	}
	boost::system::error_code ec;
	return !boost::filesystem::exists( fileName, ec );
}

// `PxrTexture` outputs for the components of a MaterialX image's `out`, as
// Gaffer names them in component connections.
const std::unordered_map<string, InternedString> g_imageComponentOutputs = {
	{ "out.r", g_resultRParameter }, { "out.g", g_resultGParameter }, { "out.b", g_resultBParameter }, { "out.a", g_resultAParameter },
	{ "out.x", g_resultRParameter }, { "out.y", g_resultGParameter }, { "out.z", g_resultBParameter }, { "out.w", g_resultAParameter },
};

const InternedString remapOutputParameterName( const InternedString name, const InternedString shaderName )
{
	if ( shaderName == g_usdUVTextureShaderName )
	{
		if( name == g_rParameterName )
		{
			return g_resultRParameter;
		}
		else if( name == g_gParameterName )
		{
			return g_resultGParameter;
		}
		else if( name == g_bParameterName )
		{
			return g_resultBParameter;
		}
		else if( name == g_aParameterName )
		{
			return g_resultAParameter;
		}
		else if( name == g_rgbParameterName )
		{
			return g_resultRGBParameter;
		}
	}
	else if( shaderName == g_mtlxImageFloatShader )
	{
		// MaterialX reads the first channel for a float image.
		return g_resultRParameter;
	}
	else if( shaderName == g_mtlxImageColor4Shader || shaderName == g_mtlxImageVector4Shader )
	{
		// The whole of `out` is put back together by a `combine2` node added
		// by `convertUSDShaders()`, which connects `resultRGB` and `resultA` to
		// it. Those are left as they are.
		const auto it = g_imageComponentOutputs.find( name.string() );
		if( it != g_imageComponentOutputs.end() )
		{
			return it->second;
		}
		return name == g_outParameter ? g_resultRGBParameter : name;
	}
	else if( shaderName == g_mtlxImageColor3Shader ||
				shaderName == g_mtlxImageVector2Shader ||
				shaderName == g_mtlxImageVector3Shader )
	{
		// There is resultNG but not suitable from my testing eg.
		// PxrTexture -> PxrNormalMap is a better fit.
		const auto it = g_imageComponentOutputs.find( name.string() );
		if( it != g_imageComponentOutputs.end() && it->second != g_resultAParameter )
		{
			return it->second;
		}
		return g_resultRGBParameter;
	}
	else if( boost::starts_with( shaderName.string(), "UsdPrimvarReader" ) )
	{
		if( shaderName == g_usdPrimvarReaderFloatShaderName )
		{
			return g_resultFParameter;
		}
		else if( shaderName == g_usdPrimvarReaderIntShaderName )
		{
			return g_resultIParameter;
		}
		else
		{
			return g_resultRGBParameter;
		}
	}
	else if( boost::starts_with( shaderName.string(), "ND_texcoord" ) )
	{
		// Only `out` is renamed. Connections to texture manifolds are made
		// from the `result.*` members directly.
		if( name == g_outParameter )
		{
			return g_resultParameter;
		}
	}
	else if( boost::starts_with( shaderName.string(), "ND_normalmap" ) )
	{
		return g_resultNParameter;
	}

	return name;
}

void replaceUSDShader( ShaderNetwork *network, InternedString handle, ShaderPtr &&newShader )
{
	const InternedString shaderName = network->getShader( handle )->getName();

	// Replace original shader with the new.
	network->setShader( handle, std::move( newShader ) );

	// Iterating over a copy because we will modify the range during iteration
	ShaderNetwork::ConnectionRange range = network->outputConnections( handle );
	std::vector<ShaderNetwork::Connection> outputConnections( range.begin(), range.end() );
	for( auto &c : outputConnections )
	{
		const InternedString remappedName = remapOutputParameterName( c.source.name, shaderName );
		if( remappedName != c.source.name )
		{
			network->removeConnection( c );
			c.source.name = remapOutputParameterName( c.source.name, shaderName );
			network->addConnection( c );
		}
	}
}

std::pair<ShaderNetwork::Parameter, ShaderNetwork::Parameter> surfaceGlowParameters( const IECoreScene::ShaderNetwork *shaderNetwork )
{
	ShaderNetwork::Parameter glowColorParameter;
	ShaderNetwork::Parameter glowColorInput;
	if( !shaderNetwork )
	{
		return { glowColorParameter, glowColorInput };
	}

	for( const auto &[handle, shader] : shaderNetwork->shaders() )
	{
		if(
			shader->getName() == "PxrSurface" ||
			shader->getName() == "PxrLayerSurface" ||
			shader->getName() == "PxrMarschnerHair"
		)
		{
			glowColorParameter = { handle, g_glowColorParameter };
			break;
		}
		else if( shader->getName() == "LamaEmission" )
		{
			glowColorParameter = { handle, g_emissionColorParameter };
			break;
		}
		else if( shader->getName() == "PxrDisney" || shader->getName() == "PxrConstant" )
		{
			glowColorParameter = { handle, g_emitColorParameter };
			break;
		}
		else if( shader->getName() == "UsdPreviewSurface" )
		{
			glowColorParameter = { handle, g_emissiveColorParameter };
			break;
		}
	}

	if( glowColorParameter )
	{
		glowColorInput = shaderNetwork->input( glowColorParameter );
	}

	return { glowColorParameter, glowColorInput };
}

void convertUSDToManifold( ShaderNetwork *network, InternedString textureHandle, ShaderNetwork::Parameter inputParameter )
{
	// Renderman's manifold inputs to PxrTexture is a little restrictive as to only support known
	// UVs/primvars that PxrManifold2D/PxrManifold3D will use and apply any transforms. We allow 1
	// level of recursion if a UsdTranaform2d is found and apply the transforms to the final
	// manifold shader. The actual UV or primvar must come from either a UsdPrimvarReader_float2
	// or UsdPrimvarReader_float3/point/vector to be considered.
	const Shader *shader = network->getShader( inputParameter.shader );
	if( auto input = network->input( inputParameter ) )
	{
		const Shader *inputShader = network->getShader( input.shader );
		if( inputShader->getName() == "UsdPrimvarReader_float2" )
		{
			ShaderPtr manifoldShader = new Shader( "PxrManifold2D", "osl:shader" );
			const string st = parameterValue( inputShader, g_varnameParameter, string() );
			manifoldShader->parameters()[g_nameUvSetParameter] = new StringData( st == "st" ? "" : st );
			if( shader->getName() == "UsdTransform2d" )
			{
				// Apply transforms (if any)
				const float rotation = parameterValue( shader, g_rotationParameter, 0.0f );
				manifoldShader->parameters()[g_angleParameter] = new IECore::FloatData( rotation );
				const V2f scale = parameterValue( shader, g_scaleParameter, V2f( 1.0f ) );
				manifoldShader->parameters()[g_scaleSParameter] = new IECore::FloatData( scale[0] );
				manifoldShader->parameters()[g_scaleTParameter] = new IECore::FloatData( scale[1] );
				const V2f transform = parameterValue( shader, g_transformParameter, V2f( 0.0f ) );
				manifoldShader->parameters()[g_offsetSParameter] = new IECore::FloatData( transform[0] );
				manifoldShader->parameters()[g_offsetTParameter] = new IECore::FloatData( transform[1] );
			}
			const InternedString manifoldHandle = network->addShader( textureHandle.string() + "PxrManifold2D", std::move( manifoldShader ) );
			network->removeConnection( { input, { textureHandle, g_stParameter } } );
			network->addConnection( { { manifoldHandle, g_resultQParameter }, { textureHandle, g_manifoldQParameter } } );
			network->addConnection( { { manifoldHandle, g_resultQNParameter }, { textureHandle, g_manifoldQNParameter } } );
			network->addConnection( { { manifoldHandle, g_resultQradiusParameter }, { textureHandle, g_manifoldQradiusParameter } } );
			// TODO: Connections from UsdTransform2d to PxrMaifold2D?
		}
		else if(
			inputShader->getName() == "UsdPrimvarReader_float3" ||
			inputShader->getName() == "UsdPrimvarReader_point" ||
			inputShader->getName() == "UsdPrimvarReader_vector" )
		{
			ShaderPtr manifoldShader = new Shader( "PxrManifold3D", "osl:shader" );
			const string pref = parameterValue( inputShader, g_varnameParameter, string() );
			manifoldShader->parameters()[g_prefParameter] = new StringData( pref );
			if( shader->getName() == "UsdTransform2d" )
			{
				// Apply transforms (if any).
				const float rotation = parameterValue( shader, g_rotationParameter, 0.0f );
				manifoldShader->parameters()[g_rotateZParameter] = new IECore::FloatData( rotation );
				const V2f scale = parameterValue( shader, g_scaleParameter, V2f( 1.0f ) );
				manifoldShader->parameters()[g_scaleXParameter] = new IECore::FloatData( scale[0] );
				manifoldShader->parameters()[g_scaleYParameter] = new IECore::FloatData( scale[1] );
				const V2f transform = parameterValue( shader, g_transformParameter, V2f( 0.0f ) );
				manifoldShader->parameters()[g_offsetXParameter] = new IECore::FloatData( transform[0] );
				manifoldShader->parameters()[g_offsetYParameter] = new IECore::FloatData( transform[1] );
			}
			const InternedString manifoldHandle = network->addShader( textureHandle.string() + "PxrManifold3D", std::move( manifoldShader ) );
			network->removeConnection( { input, { textureHandle, g_stParameter } } );
			network->addConnection( { { manifoldHandle, g_resultQParameter }, { textureHandle, g_manifoldQParameter } } );
			network->addConnection( { { manifoldHandle, g_resultQNParameter }, { textureHandle, g_manifoldQNParameter } } );
			network->addConnection( { { manifoldHandle, g_resultQradiusParameter }, { textureHandle, g_manifoldQradiusParameter } } );
			// TODO: Connections from UsdTransform2d to PxrMaifold3D?
		}
		else if( ( inputShader->getName() == "UsdTransform2d" ) && ( inputParameter.name == g_stParameter ) )
		{
			convertUSDToManifold( network, textureHandle, input );
		}
		else
		{
			IECore::msg(
				IECore::Msg::Warning,
				"convertUSDShaders",
				fmt::format( "Unsupported \"st\" input for UsdUVTexture \"{}\" to PxrTexture \"manifold\" input.", textureHandle.string() )
			);
			network->removeConnection( { input, { textureHandle, g_stParameter } } );
		}
	}
}

void convertUSDUVTextures( ShaderNetwork *network )
{
	for( const auto &[handle, shader] : network->shaders() )
	{
		if( shader->getName() != "UsdUVTexture" )
		{
			continue;
		}

		ShaderPtr imageShader = new Shader( "PxrTexture", "osl:shader" );

		transferUSDParameter( network, handle, shader.get(), g_fileParameter, imageShader.get(), g_filenameParameter, string() );
		const bool clampT = convertTextureWrapModes( handle, shader.get(), g_wrapSParameter, g_wrapTParameter, "useMetadata", imageShader.get() );
		transferUSDParameter( network, handle, shader.get(), g_fallbackParameter, imageShader.get(), g_missingColorParameter, Color3f( 0 ) );
		imageShader->parameters()[g_missingAlphaParameter] = new FloatData( parameterValue( shader.get(), g_fallbackParameter, Color4f( 0, 0, 0, 1 ) )[3] );
		transferUSDParameter( network, handle, shader.get(), g_scaleParameter, imageShader.get(), g_colorScaleParameter, Color3f( 1 ) );
		transferUSDParameter( network, handle, shader.get(), g_biasParameter, imageShader.get(), g_colorOffsetParameter, Color3f( 0 ) );

		// `sourceColorSpace` takes precedence, unless it is `auto`, in which case we use
		// the colour space that IECoreUSD reads from the `file` input's metadata.
		string colorSpace = parameterValue( shader.get(), g_sourceColorSpaceParameter, string() );
		if( colorSpace.empty() || boost::iequals( colorSpace, "auto" ) )
		{
			colorSpace = parameterValue( shader.get(), g_fileColorspaceParameter, string() );
		}
		convertTextureColorSpace( handle, colorSpace, imageShader.get() );

		if( auto input = network->input( { handle, g_stParameter } ) )
		{
			const Shader *inputShader = nullptr;
			const Shader *usdTransform2dShader = nullptr;
			ShaderNetwork::Parameter inputParameter;
			if( network->getShader( input.shader )->getName() == "UsdTransform2d" )
			{
				usdTransform2dShader = network->getShader( input.shader );
				if( auto input2 = network->input( { input.shader, g_inParameter } ) )
				{
					inputShader = network->getShader( input2.shader );
					inputParameter = input2;
				}
			}
			else
			{
				inputShader = network->getShader( input.shader );
				inputParameter = input;
			}

			if( inputShader->getName() == "UsdPrimvarReader_float2" )
			{
				ShaderPtr manifoldShader = new Shader( "PxrManifold2D", "osl:shader" );
				const string st = parameterValue( inputShader, g_varnameParameter, string() );
				manifoldShader->parameters()[g_nameUvSetParameter] = new StringData( st == "st" ? "" : st );
				if( usdTransform2dShader )
				{
					// Apply transforms (if any)
					const float rotation = parameterValue( usdTransform2dShader, g_rotationParameter, 0.0f );
					manifoldShader->parameters()[g_angleParameter] = new IECore::FloatData( rotation );
					const V2f scale = parameterValue( usdTransform2dShader, g_scaleParameter, V2f( 1.0f ) );
					manifoldShader->parameters()[g_scaleSParameter] = new IECore::FloatData( scale[0] );
					manifoldShader->parameters()[g_scaleTParameter] = new IECore::FloatData( scale[1] );
					const V2f transform = parameterValue( usdTransform2dShader, g_transformParameter, V2f( 0.0f ) );
					manifoldShader->parameters()[g_offsetSParameter] = new IECore::FloatData( transform[0] );
					manifoldShader->parameters()[g_offsetTParameter] = new IECore::FloatData( transform[1] );
				}
				const InternedString manifoldHandle = network->addShader( handle.string() + "PxrManifold2D", std::move( manifoldShader ) );
				network->removeConnection( { input, { handle, g_stParameter } } );
				network->addConnection( { { manifoldHandle, g_resultQParameter }, { handle, g_manifoldQParameter } } );
				network->addConnection( { { manifoldHandle, g_resultQNParameter }, { handle, g_manifoldQNParameter } } );
				network->addConnection( { { manifoldHandle, g_resultQradiusParameter }, { handle, g_manifoldQradiusParameter } } );
				// TODO: Connections from UsdTransform2d to PxrMaifold2D?
			}
			else if(
				inputShader->getName() == "UsdPrimvarReader_float3" ||
				inputShader->getName() == "UsdPrimvarReader_point" ||
				inputShader->getName() == "UsdPrimvarReader_vector" )
			{
				ShaderPtr manifoldShader = new Shader( "PxrManifold3D", "osl:shader" );
				const string pref = parameterValue( inputShader, g_varnameParameter, string() );
				manifoldShader->parameters()[g_prefParameter] = new StringData( pref );
				if( usdTransform2dShader )
				{
					// Apply transforms (if any).
					const float rotation = parameterValue( usdTransform2dShader, g_rotationParameter, 0.0f );
					manifoldShader->parameters()[g_rotateZParameter] = new IECore::FloatData( rotation );
					const V2f scale = parameterValue( usdTransform2dShader, g_scaleParameter, V2f( 1.0f ) );
					manifoldShader->parameters()[g_scaleXParameter] = new IECore::FloatData( scale[0] );
					manifoldShader->parameters()[g_scaleYParameter] = new IECore::FloatData( scale[1] );
					const V2f transform = parameterValue( usdTransform2dShader, g_transformParameter, V2f( 0.0f ) );
					manifoldShader->parameters()[g_offsetXParameter] = new IECore::FloatData( transform[0] );
					manifoldShader->parameters()[g_offsetYParameter] = new IECore::FloatData( transform[1] );
				}
				const InternedString manifoldHandle = network->addShader( handle.string() + "PxrManifold3D", std::move( manifoldShader ) );
				network->removeConnection( { input, { handle, g_stParameter } } );
				network->addConnection( { { manifoldHandle, g_resultQParameter }, { handle, g_manifoldQParameter } } );
				network->addConnection( { { manifoldHandle, g_resultQNParameter }, { handle, g_manifoldQNParameter } } );
				network->addConnection( { { manifoldHandle, g_resultQradiusParameter }, { handle, g_manifoldQradiusParameter } } );
				// TODO: Connections from UsdTransform2d to PxrMaifold3D?
			}
		}

		//convertUSDToManifold( network, handle, { handle, g_stParameter } );

		if( clampT )
		{
			flipTOnce( network, handle );
		}

		replaceUSDShader( network, handle, std::move( imageShader ) );
	}
}

// MaterialX volumes
// =================
//
// RenderMan has no OSL closures, so MaterialX VDFs are converted to patterns
// that pass their coefficients on, and the `volume` node to `PxrVolume`. See
// `shaders/__renderman/__MaterialXVDF.osl`.

const InternedString g_absorptionParameter( "absorption" );
const InternedString g_absorptionOutParameter( "absorptionOut" );
const InternedString g_amountParameter( "amount" );
const InternedString g_anisotropyParameter( "anisotropy" );
const InternedString g_anisotropyOutParameter( "anisotropyOut" );
const InternedString g_bgParameter( "bg" );
const InternedString g_densityFloatParameter( "densityFloat" );
const InternedString g_edfParameter( "edf" );
const InternedString g_fgParameter( "fg" );
const InternedString g_in1Parameter( "in1" );
const InternedString g_in2Parameter( "in2" );
const InternedString g_mixParameter( "mix" );
const InternedString g_modeParameter( "mode" );
const InternedString g_multiScatterParameter( "multiScatter" );
const InternedString g_scatteringParameter( "scattering" );
const InternedString g_scatteringOutParameter( "scatteringOut" );
const InternedString g_vdfParameter( "vdf" );
const InternedString g_weightParameter( "weight" );
const InternedString g_weightFParameter( "weightF" );

const std::string g_mtlxVDFShader( "__renderman/__MaterialXVDF.oso" );
const std::string g_mtlxVDFCombineShader( "__renderman/__MaterialXVDFCombine.oso" );

const std::array<InternedString, 3> g_vdfCoefficients = { g_absorptionParameter, g_scatteringParameter, g_anisotropyParameter };
const std::array<InternedString, 3> g_vdfCoefficientOutputs = { g_absorptionOutParameter, g_scatteringOutParameter, g_anisotropyOutParameter };

InternedString convertMtlxVDF( ShaderNetwork *network, InternedString handle );

// Converts the VDF connected to `input`, and connects its coefficients to the inputs
// named `<prefix><Coefficient>` (or `<coefficient>` without a prefix) instead.
void connectMtlxVDF( ShaderNetwork *network, const ShaderNetwork::Parameter &input, const std::string &prefix )
{
	const ShaderNetwork::Parameter source = network->input( input );
	if( !source )
	{
		return;
	}
	network->removeConnection( { source, input } );

	const InternedString vdf = convertMtlxVDF( network, source.shader );
	if( vdf.string().empty() )
	{
		return;
	}

	for( size_t i = 0; i < g_vdfCoefficients.size(); ++i )
	{
		std::string name = g_vdfCoefficients[i].string();
		if( !prefix.empty() )
		{
			name = prefix + char( toupper( name[0] ) ) + name.substr( 1 );
		}
		network->addConnection( { { vdf, g_vdfCoefficientOutputs[i] }, { input.shader, name } } );
	}
}

// Replaces a MaterialX VDF node with a pattern that outputs its coefficients, returning
// its handle, or an empty handle if the VDF isn't supported.
InternedString convertMtlxVDF( ShaderNetwork *network, InternedString handle )
{
	ConstShaderPtr shader = network->getShader( handle );
	if( shader->getName() == g_mtlxVDFShader || shader->getName() == g_mtlxVDFCombineShader )
	{
		// Already converted, for another output connection.
		return handle;
	}

	ShaderPtr newShader;
	if( shader->getName() == "ND_anisotropic_vdf" || shader->getName() == "ND_absorption_vdf" )
	{
		newShader = new Shader( g_mtlxVDFShader, "osl:shader" );
		for( const auto &name : g_vdfCoefficients )
		{
			auto it = shader->parameters().find( name );
			if( it == shader->parameters().end() )
			{
				continue;
			}
			newShader->parameters()[name] = it->second;
		}
		network->setShader( handle, std::move( newShader ) );
		return handle;
	}

	std::array<InternedString, 2> inputs;
	int mode = 0;
	if( shader->getName() == "ND_mix_vdf" )
	{
		inputs = { g_fgParameter, g_bgParameter };
	}
	else if( shader->getName() == "ND_add_vdf" )
	{
		inputs = { g_in1Parameter, g_in2Parameter };
		mode = 1;
	}
	else if( shader->getName() == "ND_multiply_vdfC" || shader->getName() == "ND_multiply_vdfF" )
	{
		inputs = { g_in1Parameter, InternedString() };
		mode = 2;
	}
	else
	{
		IECore::msg(
			IECore::Msg::Warning, "IECoreRenderMan",
			fmt::format( "MaterialX VDF \"{}\" is not supported in a volume.", shader->getName() )
		);
		return InternedString();
	}

	newShader = new Shader( g_mtlxVDFCombineShader, "osl:shader" );
	newShader->parameters()[g_modeParameter] = new IntData( mode );
	if( mode == 0 )
	{
		transferUSDParameter( network, handle, shader.get(), g_mixParameter, newShader.get(), g_amountParameter, 0.0f );
	}
	else if( mode == 2 )
	{
		if( shader->getName() == "ND_multiply_vdfC" )
		{
			transferUSDParameter( network, handle, shader.get(), g_in2Parameter, newShader.get(), g_weightParameter, Color3f( 1.0f ) );
		}
		else
		{
			transferUSDParameter( network, handle, shader.get(), g_in2Parameter, newShader.get(), g_weightFParameter, 1.0f );
		}
	}
	network->setShader( handle, std::move( newShader ) );

	connectMtlxVDF( network, { handle, inputs[0] }, "a" );
	if( !inputs[1].string().empty() )
	{
		connectMtlxVDF( network, { handle, inputs[1] }, "b" );
	}

	return handle;
}

// Converts a network whose output is a MaterialX `volume` node to `PxrVolume`.
void convertMtlxVolume( ShaderNetwork *network )
{
	const InternedString handle = network->getOutput().shader;
	ConstShaderPtr volume = network->outputShader();
	if( !volume || volume->getName() != "ND_volume" )
	{
		return;
	}

	ShaderPtr parameters = new Shader( "__renderman/__MaterialXVolumeParameters.oso", "osl:shader" );
	network->setShader( handle, std::move( parameters ) );

	connectMtlxVDF( network, { handle, g_vdfParameter }, "" );

	if( const ShaderNetwork::Parameter edfInput = network->input( { handle, g_edfParameter } ) )
	{
		network->removeConnection( { edfInput, { handle, g_edfParameter } } );
		const Shader *edf = network->getShader( edfInput.shader );
		if( edf->getName() == "ND_uniform_edf" )
		{
			// Transfers the value or connection of `color` to `emission`.
			ShaderPtr updatedParameters = network->getShader( handle )->copy();
			if( const ShaderNetwork::Parameter colorInput = network->input( { edfInput.shader, g_colorParameter } ) )
			{
				network->addConnection( { colorInput, { handle, g_emissionParameter } } );
			}
			else
			{
				updatedParameters->parameters()[g_emissionParameter] = new Color3fData( parameterValue( edf, g_colorParameter, Color3f( 1.0f ) ) );
			}
			network->setShader( handle, std::move( updatedParameters ) );
		}
		else
		{
			IECore::msg(
				IECore::Msg::Warning, "IECoreRenderMan",
				fmt::format( "MaterialX EDF \"{}\" is not supported in a volume. Only `uniform_edf` is.", edf->getName() )
			);
		}
	}

	ShaderPtr pxrVolume = new Shader( "PxrVolume", "ri:volume" );
	pxrVolume->parameters()[g_densityFloatParameter] = new FloatData( 1.0f );
	// MaterialX VDFs describe the medium, which scatters light any number of times.
	pxrVolume->parameters()[g_multiScatterParameter] = new IntData( 1 );
	const InternedString pxrVolumeHandle = network->addShader( handle.string() + "PxrVolume", std::move( pxrVolume ) );
	for( const auto &name : { "densityColor", "diffuseColor", "anisotropy", "emitColor" } )
	{
		network->addConnection( { { handle, InternedString( std::string( name ) + "Out" ) }, { pxrVolumeHandle, name } } );
	}
	network->setOutput( { pxrVolumeHandle, "" } );
}

//////////////////////////////////////////////////////////////////////////
// MaterialX BSDFs to Lama
//////////////////////////////////////////////////////////////////////////

// RenderMan has no OSL closures, so MaterialX's BSDF, EDF and `surface` nodes are
// converted to the native Lama shaders. MaterialX defines the Lama nodes as graphs
// of these same nodes (`libraries/bxdf/lama`), and the conversions below invert
// those graphs. Constant values are converted here. Connected values are converted
// by standard MaterialX nodes added to the network, which `convertToOSLNodes()`
// then compiles like the others. This only happens in the network RenderMan
// renders : the authored network stays pure MaterialX.

namespace MtlxLama
{

// MaterialX parameters

const InternedString g_anisotropy( "anisotropy" );
const InternedString g_base( "base" );
const InternedString g_bg( "bg" );
const InternedString g_bsdf( "bsdf" );
const InternedString g_color( "color" );
const InternedString g_color0( "color0" );
const InternedString g_color82( "color82" );
const InternedString g_color90( "color90" );
const InternedString g_edf( "edf" );
const InternedString g_energyCompensation( "energy_compensation" );
const InternedString g_exponent( "exponent" );
const InternedString g_extinction( "extinction" );
const InternedString g_fg( "fg" );
const InternedString g_high( "high" );
const InternedString g_in( "in" );
const InternedString g_in1( "in1" );
const InternedString g_in2( "in2" );
const InternedString g_inHigh( "inhigh" );
const InternedString g_inLow( "inlow" );
const InternedString g_ior( "ior" );
const InternedString g_low( "low" );
const InternedString g_mix( "mix" );
const InternedString g_normal( "normal" );
const InternedString g_opacity( "opacity" );
const InternedString g_out( "out" );
const InternedString g_outHigh( "outhigh" );
const InternedString g_outLow( "outlow" );
const InternedString g_outx( "outx" );
const InternedString g_radius( "radius" );
const InternedString g_roughness( "roughness" );
const InternedString g_scatterMode( "scatter_mode" );
const InternedString g_thinfilmThickness( "thinfilm_thickness" );
const InternedString g_thinWalled( "thin_walled" );
const InternedString g_tint( "tint" );
const InternedString g_top( "top" );
const InternedString g_weight( "weight" );

// Lama parameters

const InternedString g_computePresence( "computePresence" );
const InternedString g_conductorNormal( "conductorNormal" );
const InternedString g_dielectricNormal( "dielectricNormal" );
const InternedString g_diffuseColor( "diffuseColor" );
const InternedString g_diffuseNormal( "diffuseNormal" );
const InternedString g_emissionColor( "emissionColor" );
const InternedString g_energyCompensationLama( "energyCompensation" );
const InternedString g_fresnelMode( "fresnelMode" );
const InternedString g_genSchlickNormal( "genSchlickNormal" );
const InternedString g_iorLama( "IOR" );
const InternedString g_layerMode( "layerMode" );
const InternedString g_material1( "material1" );
const InternedString g_material2( "material2" );
const InternedString g_materialBase( "materialBase" );
const InternedString g_materialFront( "materialFront" );
const InternedString g_materialSides( "materialSides" );
const InternedString g_materialTop( "materialTop" );
const InternedString g_presence( "presence" );
const InternedString g_reflectionTint( "reflectionTint" );
const InternedString g_reflectivity( "reflectivity" );
const InternedString g_reflectivity90( "reflectivity90" );
const InternedString g_reflectivityProfile( "reflectivityProfile" );
const InternedString g_sheenColor( "sheenColor" );
const InternedString g_sheenNormal( "sheenNormal" );
const InternedString g_sssAnisotropy( "sssAnisotropy" );
const InternedString g_sssColor( "sssColor" );
const InternedString g_sssNormal( "sssNormal" );
const InternedString g_sssRadius( "sssRadius" );
const InternedString g_sssUnitLength( "sssUnitLength" );
const InternedString g_translucentColor( "translucentColor" );
const InternedString g_translucentNormal( "translucentNormal" );
const InternedString g_transmissionTint( "transmissionTint" );
const InternedString g_weight1( "weight1" );
const InternedString g_weight2( "weight2" );

// `chiang_hair_bsdf` and `LamaHairChiang`.
const InternedString g_absorptionCoefficient( "absorption_coefficient" );
const InternedString g_azimuthal( "azimuthal" );
const InternedString g_azRoughness( "azRoughness" );
const InternedString g_colorR( "colorR" );
const InternedString g_colorTT( "colorTT" );
const InternedString g_colorTintTT( "colorTintTT" );
const InternedString g_curveDirection( "curve_direction" );
const InternedString g_cuticleAngle( "cuticle_angle" );
const InternedString g_hairIOR( "IOR" );
const InternedString g_longitudinal( "longitudinal" );
const InternedString g_ltRoughnessR( "ltRoughnessR" );
const InternedString g_ltRoughnessTT( "ltRoughnessTT" );
const InternedString g_ltRoughnessTRT( "ltRoughnessTRT" );
const InternedString g_offset( "offset" );
const InternedString g_remapColorTT( "remapColorTT" );
const InternedString g_scaleTT( "scale_TT" );
const InternedString g_scaleTRT( "scale_TRT" );
const InternedString g_textureNormal( "textureNormal" );
const InternedString g_textureTangent( "textureTangent" );
const InternedString g_tintR( "tint_R" );
const InternedString g_tintTT( "tint_TT" );
const InternedString g_tintTRT( "tint_TRT" );
const InternedString g_hairRoughness[3] = { "roughness_R", "roughness_TT", "roughness_TRT" };
const V2f g_hairRoughnessDefaults[3] = { V2f( 0.1f ), V2f( 0.05f ), V2f( 0.2f ) };

// MaterialX's `chiang_hair_bsdf` takes, for each lobe, the longitudinal variance and the
// azimuthal scale, which `chiang_hair_roughness` computes from the artist-facing
// roughnesses with these functions (Chiang et al. 2016, equations 7 and 8). Lama takes
// the artist-facing roughnesses.

float hairLongitudinalVariance( float roughness )
{
	roughness = std::clamp( roughness, 0.001f, 1.0f );
	const float x = 0.726f * roughness + 0.812f * roughness * roughness + 3.7f * std::pow( roughness, 20.0f );
	return x * x;
}

float hairAzimuthalScale( float roughness )
{
	roughness = std::clamp( roughness, 0.001f, 1.0f );
	return 0.265f * roughness + 1.194f * roughness * roughness + 5.372f * std::pow( roughness, 22.0f );
}

// Inverts one of the two functions above, which increase monotonically over [0.001, 1].
template<typename F>
float hairRoughnessFrom( F mapping, float value )
{
	float low = 0.001f;
	float high = 1.0f;
	if( value <= mapping( low ) )
	{
		return low;
	}
	if( value >= mapping( high ) )
	{
		return high;
	}
	for( int i = 0; i < 40; ++i )
	{
		const float middle = 0.5f * ( low + high );
		( mapping( middle ) < value ? low : high ) = middle;
	}
	return 0.5f * ( low + high );
}

// The factor in `chiang_hair_absorption_from_color` (Chiang et al. 2016, equation 9),
// which gives the absorption for a colour C as ( log( C ) / factor )².
float hairColorFactor( float azimuthalRoughness )
{
	const float b = azimuthalRoughness;
	const float b2 = b * b;
	const float b4 = b2 * b2;
	return 5.969f - 0.215f * b + 2.532f * b2 - 10.73f * b2 * b + 5.574f * b4 + 0.245f * b4 * b;
}

// The MaterialX nodes converted to Lama.
const std::unordered_set<std::string> g_closureNodes = {
	"ND_oren_nayar_diffuse_bsdf",
	"ND_dielectric_bsdf",
	"ND_conductor_bsdf",
	"ND_sheen_bsdf",
	"ND_generalized_schlick_bsdf",
	"ND_subsurface_bsdf",
	"ND_translucent_bsdf",
	"ND_chiang_hair_bsdf",
	"ND_uniform_edf",
	"ND_layer_bsdf",
	"ND_mix_bsdf",
	"ND_mix_edf",
	"ND_add_bsdf",
	"ND_add_edf",
	"ND_multiply_bsdfF",
	"ND_multiply_bsdfC",
	"ND_multiply_edfF",
	"ND_multiply_edfC",
	"ND_surface",
};

// The parameters of `g_closureNodes` that take a BSDF or EDF.
const std::unordered_set<InternedString> g_closureParameters = {
	g_bsdf, g_edf, g_top, g_base, g_fg, g_bg, g_in1, g_in2
};

bool isClosureNode( const Shader *shader )
{
	return g_closureNodes.count( shader->getName() );
}

// MaterialX `boolean` values arrive as BoolData, or IntData from USD.
bool boolValue( const Shader *shader, InternedString name, bool defaultValue )
{
	const Data *data = shader->parametersData()->member<Data>( name );
	if( !data )
	{
		return defaultValue;
	}
	switch( data->typeId() )
	{
		case BoolDataTypeId :
			return static_cast<const BoolData *>( data )->readable();
		case IntDataTypeId :
			return static_cast<const IntData *>( data )->readable();
		default :
			return defaultValue;
	}
}

std::string stringValue( const Shader *shader, InternedString name, const std::string &defaultValue )
{
	if( auto d = shader->parametersData()->member<StringData>( name ) )
	{
		return d->readable();
	}
	if( auto d = shader->parametersData()->member<InternedStringData>( name ) )
	{
		return d->readable().string();
	}
	return defaultValue;
}

// How a MaterialX value becomes a Lama one.
enum class Conversion
{
	// Microfacet `vector2` roughness (alpha) to Lama roughness : alpha = roughness².
	Microfacet,
	// Oren-Nayar sigma to Lama roughness : sigma = roughness² / 2, clamped
	// to Lama's maximum of 1.
	OrenNayar,
	// Sheen roughness to Lama roughness : sheen = ( 0.1 + 0.9 * roughness )².
	Sheen,
	// `generalized_schlick` exponent to Lama `reflectivityProfile`.
	Reciprocal,
};

float convertValue( Conversion conversion, float value )
{
	switch( conversion )
	{
		case Conversion::Microfacet :
			return std::sqrt( std::max( value, 0.0f ) );
		case Conversion::OrenNayar :
			return std::min( std::sqrt( std::max( 2.0f * value, 0.0f ) ), 1.0f );
		case Conversion::Sheen :
			return std::clamp( ( std::sqrt( std::max( value, 0.0f ) ) - 0.1f ) / 0.9f, 0.0f, 1.0f );
		case Conversion::Reciprocal :
			return value != 0.0f ? 1.0f / value : 0.0f;
	}
	return value;
}

// Adds a dielectric that passes all light through : the Lama equivalent of
// nothing, in the top of a layer.
ShaderNetwork::Parameter addClearDielectric( ShaderNetwork *network, InternedString handle )
{
	ShaderPtr clear = new Shader( "LamaDielectric", "ri:surface" );
	clear->parameters()[g_fresnelMode] = new IntData( 1 );
	clear->parameters()[g_iorLama] = new FloatData( 1.0f );
	clear->parameters()[g_roughness] = new FloatData( 0.0f );
	return { network->addShader( handle.string() + "Clear", std::move( clear ) ), g_out };
}

// Converts one MaterialX node to one Lama shader, at the same handle. Every input
// connection is taken off the node first, and the converted ones are added back
// under their Lama names, so no MaterialX-only connection is left behind.
class Converter
{

	public :

		Converter( ShaderNetwork *network, InternedString handle, const std::string &lamaName )
			:	m_network( network ), m_handle( handle ), m_mtlx( network->getShader( handle ) ),
				m_lama( new Shader( lamaName, "ri:surface" ) )
		{
			const ShaderNetwork::ConnectionRange range = network->inputConnections( handle );
			const std::vector<ShaderNetwork::Connection> connections( range.begin(), range.end() );
			for( const auto &c : connections )
			{
				m_inputs[c.destination.name] = c.source;
				network->removeConnection( c );
			}
		}

		const Shader *mtlx() const
		{
			return m_mtlx.get();
		}

		ShaderNetwork::Parameter input( InternedString mtlxName ) const
		{
			auto it = m_inputs.find( mtlxName );
			return it != m_inputs.end() ? it->second : ShaderNetwork::Parameter();
		}

		template<typename T>
		void value( InternedString lamaName, const T &v )
		{
			m_lama->parameters()[lamaName] = new typename DataTraits<T>::DataType( v );
		}

		// Connects the input of `mtlxName`, if there is one, to `lamaName`.
		bool connect( InternedString mtlxName, InternedString lamaName )
		{
			if( const ShaderNetwork::Parameter source = input( mtlxName ) )
			{
				m_network->addConnection( { source, { m_handle, lamaName } } );
				return true;
			}
			return false;
		}

		// As `connect()`, for BSDF and EDF inputs. A node with no Lama equivalent
		// is left out with a warning, rather than failing the whole network.
		bool connectClosure( InternedString mtlxName, InternedString lamaName )
		{
			const ShaderNetwork::Parameter source = input( mtlxName );
			if( !source )
			{
				return false;
			}
			const Shader *sourceShader = m_network->getShader( source.shader );
			if( !isClosureNode( sourceShader ) && !boost::starts_with( sourceShader->getName(), "Lama" ) )
			{
				IECore::msg(
					IECore::Msg::Warning, "IECoreRenderMan",
					fmt::format(
						"MaterialX node `{}` ({}) has no Lama equivalent in RenderMan, and is left out of `{}`",
						source.shader.string(), sourceShader->getName(), m_handle.string()
					)
				);
				return false;
			}
			m_network->addConnection( { source, { m_handle, lamaName } } );
			return true;
		}

		// Transfers a value or connection unchanged.
		template<typename T>
		void transfer( InternedString mtlxName, InternedString lamaName, const T &defaultValue )
		{
			value( lamaName, parameterValue( m_mtlx.get(), mtlxName, defaultValue ) );
			connect( mtlxName, lamaName );
		}

		// Transfers a `float` value or connection, converting it.
		void transfer( InternedString mtlxName, InternedString lamaName, float defaultValue, Conversion conversion )
		{
			value( lamaName, convertValue( conversion, parameterValue( m_mtlx.get(), mtlxName, defaultValue ) ) );
			if( const ShaderNetwork::Parameter source = input( mtlxName ) )
			{
				m_network->addConnection( { convertedInput( source, conversion ), { m_handle, lamaName } } );
			}
		}

		// Transfers a microfacet `vector2` roughness. Lama roughness is isotropic, and
		// takes the roughness along the tangent.
		void transferMicrofacetRoughness( InternedString lamaName )
		{
			const V2f alpha = parameterValue( m_mtlx.get(), g_roughness, V2f( 0.05f ) );
			value( lamaName, convertValue( Conversion::Microfacet, alpha.x ) );
			if( const ShaderNetwork::Parameter source = input( g_roughness ) )
			{
				const InternedString separate = addNode( "Separate", "ND_separate2_vector2" );
				m_network->addConnection( { source, { separate, g_in } } );
				m_network->addConnection( { convertedInput( { separate, g_outx }, Conversion::Microfacet ), { m_handle, lamaName } } );
			}
			else if( alpha.x != alpha.y )
			{
				IECore::msg(
					IECore::Msg::Warning, "IECoreRenderMan",
					fmt::format( "Anisotropic roughness of MaterialX node `{}` is not supported in RenderMan", m_handle.string() )
				);
			}
		}

		void transferNormal( InternedString lamaName )
		{
			// Unconnected, the MaterialX normal is the shading normal, which is
			// also Lama's default.
			connect( g_normal, lamaName );
		}

		// Sets the Lama reflection and transmission tints from MaterialX's
		// `tint` and `scatter_mode`. A reflection-only node in the top of a
		// layer passes the light it doesn't reflect on to the base, as
		// MaterialX does. Elsewhere that light is lost.
		void transferTints( bool inLayerTop )
		{
			const std::string scatterMode = stringValue( m_mtlx.get(), g_scatterMode, "R" );
			const bool reflection = scatterMode.find( 'R' ) != std::string::npos;
			const bool transmission = scatterMode.find( 'T' ) != std::string::npos;
			const Color3f tint = parameterValue( m_mtlx.get(), g_tint, Color3f( 1.0f ) );

			value( g_reflectionTint, reflection ? tint : Color3f( 0.0f ) );
			if( reflection )
			{
				connect( g_tint, g_reflectionTint );
			}

			if( transmission )
			{
				value( g_transmissionTint, tint );
				connect( g_tint, g_transmissionTint );
			}
			else
			{
				value( g_transmissionTint, Color3f( inLayerTop ? 1.0f : 0.0f ) );
			}
		}

		// Converts `chiang_hair_bsdf` to `LamaHairChiang`, the same model (Chiang et al. 2016)
		// with artist-facing parameters.
		void transferHair()
		{
			// Lama takes a longitudinal roughness per lobe, and one azimuthal roughness.
			const std::array<V2f, 3> roughness = hairRoughness();
			const InternedString longitudinal[3] = { g_ltRoughnessR, g_ltRoughnessTT, g_ltRoughnessTRT };
			for( int i = 0; i < 3; ++i )
			{
				value( longitudinal[i], hairRoughnessFrom( hairLongitudinalVariance, roughness[i].x ) );
			}
			const float azimuthal = hairRoughnessFrom( hairAzimuthalScale, roughness[0].y );
			value( g_azRoughness, azimuthal );
			if( !equalWithRelError( roughness[1].y, roughness[0].y, 1e-3f ) || !equalWithRelError( roughness[2].y, roughness[0].y, 1e-3f ) )
			{
				warning( "Separate azimuthal roughness for the TT and TRT lobes" );
			}

			// Lama has one tint for the TT, TRT and TRRT lobes, which MaterialX gives as
			// `tint_TT` (TT) and `tint_TRT` (TRT and TRRT).
			transfer( g_tintR, g_colorR, Color3f( 1.0f ) );
			transfer( g_tintTT, g_colorTintTT, Color3f( 1.0f ) );
			if(
				input( g_tintTRT ) != input( g_tintTT ) ||
				parameterValue( m_mtlx.get(), g_tintTRT, Color3f( 1.0f ) ) != parameterValue( m_mtlx.get(), g_tintTT, Color3f( 1.0f ) )
			)
			{
				warning( "`tint_TRT` other than `tint_TT`" );
			}

			// Lama takes the hair colour instead of the absorption, and remaps it to the absorption
			// as `chiang_hair_absorption_from_color` does. The colour giving an absorption is
			// exp( -sqrt( absorption ) * factor ).
			value( g_remapColorTT, 1 );
			const float factor = hairColorFactor( azimuthal );
			const V3f absorption = parameterValue( m_mtlx.get(), g_absorptionCoefficient, V3f( 0.0f ) );
			Color3f color;
			for( int i = 0; i < 3; ++i )
			{
				color[i] = std::exp( -std::sqrt( std::max( absorption[i], 0.0f ) ) * factor );
			}
			value( g_colorTT, color );
			if( const ShaderNetwork::Parameter source = input( g_absorptionCoefficient ) )
			{
				const InternedString sqrt = addNode( "AbsorptionSqrt", "ND_sqrt_vector3" );
				m_network->addConnection( { source, { sqrt, g_in } } );
				const InternedString multiply = addNode( "AbsorptionMultiply", "ND_multiply_vector3FA", { { g_in2, new FloatData( -factor ) } } );
				m_network->addConnection( { { sqrt, g_out }, { multiply, g_in1 } } );
				const InternedString exp = addNode( "AbsorptionExp", "ND_exp_vector3" );
				m_network->addConnection( { { multiply, g_out }, { exp, g_in } } );
				const InternedString convert = addNode( "AbsorptionColor", "ND_convert_vector3_color3" );
				m_network->addConnection( { { exp, g_out }, { convert, g_in } } );
				m_network->addConnection( { { convert, g_out }, { m_handle, g_colorTT } } );
			}

			transfer( g_ior, g_hairIOR, 1.55f );

			// MaterialX maps `cuticle_angle` from [0, 1] to a tilt of [-90, 90] degrees.
			// Lama tilts the other way : its default of -3 degrees is the physical tilt
			// that Cycles, following Chiang et al. as MaterialX does, gives as +2. Lama
			// limits the tilt to 10 degrees either way.
			const float offset = 90.0f - parameterValue( m_mtlx.get(), g_cuticleAngle, 0.5f ) * 180.0f;
			value( g_offset, std::clamp( offset, -10.0f, 10.0f ) );
			if( std::abs( offset ) > 10.0f )
			{
				warning( "A `cuticle_angle` outside [0.444, 0.556] (a tilt over 10 degrees)" );
			}
			if( input( g_cuticleAngle ) )
			{
				warning( "An input to `cuticle_angle`" );
			}

			connect( g_normal, g_textureNormal );
			connect( g_curveDirection, g_textureTangent );
		}

		void warnUnsupported( InternedString mtlxName, float defaultValue )
		{
			if( input( mtlxName ) || parameterValue( m_mtlx.get(), mtlxName, defaultValue ) != defaultValue )
			{
				IECore::msg(
					IECore::Msg::Warning, "IECoreRenderMan",
					fmt::format( "`{}` of MaterialX node `{}` is not supported in RenderMan", mtlxName.string(), m_handle.string() )
				);
			}
		}

		// Replaces the MaterialX node with the Lama shader, and scales it by
		// `weight` (MaterialX's BSDF and EDF weight) where that isn't 1.
		//
		// MaterialX passes what a layer's top doesn't reflect on to the base. Lama
		// does too for a top scaled by a constant `LamaAdd` weight, but not for a
		// connected one : RenderMan 27.3 then attenuates the base by the weight
		// itself, as if the top were opaque, which turned NVIDIA's Lion almost
		// black. In a layer top, the node is mixed with a clear dielectric (IOR 1)
		// instead. That passes all light on, so the base receives
		// 1 - weight * albedo, as in MaterialX, connected or not.
		void finish( bool inLayerTop, bool hasWeight = true )
		{
			const ShaderNetwork::Parameter weightInput = hasWeight ? input( g_weight ) : ShaderNetwork::Parameter();
			const float weight = hasWeight ? parameterValue( m_mtlx.get(), g_weight, 1.0f ) : 1.0f;

			m_network->setShader( m_handle, std::move( m_lama ) );

			if( !weightInput && weight == 1.0f )
			{
				return;
			}

			ShaderPtr weighted;
			InternedString materialParameter;
			InternedString weightParameter;
			if( inLayerTop )
			{
				weighted = new Shader( "LamaMix", "ri:surface" );
				weighted->parameters()[g_mix] = new FloatData( weight );
				materialParameter = g_material2;
				weightParameter = g_mix;
			}
			else
			{
				weighted = new Shader( "LamaAdd", "ri:surface" );
				weighted->parameters()[g_weight1] = new FloatData( weight );
				weighted->parameters()[g_weight2] = new FloatData( 0.0f );
				materialParameter = g_material1;
				weightParameter = g_weight1;
			}
			const InternedString weightedHandle = m_network->addShader( m_handle.string() + "Weight", std::move( weighted ) );

			const ShaderNetwork::ConnectionRange range = m_network->outputConnections( m_handle );
			const std::vector<ShaderNetwork::Connection> outputs( range.begin(), range.end() );
			for( const auto &c : outputs )
			{
				m_network->removeConnection( c );
				m_network->addConnection( { { weightedHandle, c.source.name }, c.destination } );
			}
			if( m_network->getOutput().shader == m_handle )
			{
				m_network->setOutput( { weightedHandle, InternedString() } );
			}

			m_network->addConnection( { { m_handle, g_out }, { weightedHandle, materialParameter } } );
			if( weightInput )
			{
				m_network->addConnection( { weightInput, { weightedHandle, weightParameter } } );
			}

			if( inLayerTop )
			{
				m_network->addConnection( { addClearDielectric( m_network, m_handle ), { weightedHandle, g_material1 } } );
			}
		}

	private :

		void warning( const std::string &what ) const
		{
			IECore::msg(
				IECore::Msg::Warning, "IECoreRenderMan",
				fmt::format( "{} of MaterialX node `{}` is not supported in RenderMan", what, m_handle.string() )
			);
		}

		// Returns the ( variance, scale ) roughness of each lobe of a `chiang_hair_bsdf`. An
		// input is supported from a `chiang_hair_roughness` with constant inputs, which is
		// evaluated here. Other inputs are left out with a warning.
		std::array<V2f, 3> hairRoughness() const
		{
			std::array<V2f, 3> result;
			for( int i = 0; i < 3; ++i )
			{
				result[i] = parameterValue( m_mtlx.get(), g_hairRoughness[i], g_hairRoughnessDefaults[i] );
				const ShaderNetwork::Parameter source = input( g_hairRoughness[i] );
				if( !source )
				{
					continue;
				}

				const Shader *sourceShader = m_network->getShader( source.shader );
				const ShaderNetwork::ConnectionRange sourceInputs = m_network->inputConnections( source.shader );
				if( sourceShader->getName() != "ND_chiang_hair_roughness" || sourceInputs.begin() != sourceInputs.end() )
				{
					warning( fmt::format( "An input to `{}` other than `chiang_hair_roughness` with constant inputs", g_hairRoughness[i].string() ) );
					continue;
				}

				float scale = 1.0f;
				if( source.name == g_hairRoughness[1] )
				{
					scale = parameterValue( sourceShader, g_scaleTT, 0.5f );
				}
				else if( source.name == g_hairRoughness[2] )
				{
					scale = parameterValue( sourceShader, g_scaleTRT, 2.0f );
				}
				result[i] = V2f(
					hairLongitudinalVariance( parameterValue( sourceShader, g_longitudinal, 0.1f ) ) * scale * scale,
					hairAzimuthalScale( parameterValue( sourceShader, g_azimuthal, 0.2f ) )
				);
			}
			return result;
		}

		InternedString addNode( const std::string &suffix, const std::string &name, const CompoundDataMap &parameters = {} )
		{
			return m_network->addShader( m_handle.string() + suffix, new Shader( name, "osl:shader", parameters ) );
		}

		// Returns an output giving `source` converted by `conversion`, made from
		// standard MaterialX nodes.
		ShaderNetwork::Parameter convertedInput( const ShaderNetwork::Parameter &source, Conversion conversion )
		{
			switch( conversion )
			{
				case Conversion::Microfacet :
				{
					const InternedString sqrt = addNode( "Sqrt", "ND_sqrt_float" );
					m_network->addConnection( { source, { sqrt, g_in } } );
					return { sqrt, g_out };
				}
				case Conversion::OrenNayar :
				{
					const InternedString multiply = addNode( "Multiply", "ND_multiply_float", { { g_in2, new FloatData( 2.0f ) } } );
					m_network->addConnection( { source, { multiply, g_in1 } } );
					const InternedString sqrt = addNode( "Sqrt", "ND_sqrt_float" );
					m_network->addConnection( { { multiply, g_out }, { sqrt, g_in } } );
					const InternedString clamp = addNode( "Clamp", "ND_clamp_float", { { g_low, new FloatData( 0.0f ) }, { g_high, new FloatData( 1.0f ) } } );
					m_network->addConnection( { { sqrt, g_out }, { clamp, g_in } } );
					return { clamp, g_out };
				}
				case Conversion::Sheen :
				{
					const InternedString sqrt = addNode( "Sqrt", "ND_sqrt_float" );
					m_network->addConnection( { source, { sqrt, g_in } } );
					const InternedString remap = addNode(
						"Remap", "ND_remap_float",
						{
							{ g_inLow, new FloatData( 0.1f ) }, { g_inHigh, new FloatData( 1.0f ) },
							{ g_outLow, new FloatData( 0.0f ) }, { g_outHigh, new FloatData( 1.0f ) }
						}
					);
					m_network->addConnection( { { sqrt, g_out }, { remap, g_in } } );
					const InternedString clamp = addNode( "Clamp", "ND_clamp_float", { { g_low, new FloatData( 0.0f ) }, { g_high, new FloatData( 1.0f ) } } );
					m_network->addConnection( { { remap, g_out }, { clamp, g_in } } );
					return { clamp, g_out };
				}
				case Conversion::Reciprocal :
				{
					const InternedString divide = addNode( "Divide", "ND_divide_float", { { g_in1, new FloatData( 1.0f ) } } );
					m_network->addConnection( { source, { divide, g_in2 } } );
					return { divide, g_out };
				}
			}
			return source;
		}

		ShaderNetwork *m_network;
		const InternedString m_handle;
		const ConstShaderPtr m_mtlx;
		ShaderPtr m_lama;
		std::unordered_map<InternedString, ShaderNetwork::Parameter> m_inputs;

};

void convertClosure( ShaderNetwork *network, InternedString handle, bool inLayerTop )
{
	const std::string &name = network->getShader( handle )->getName();

	if( name == "ND_oren_nayar_diffuse_bsdf" )
	{
		Converter c( network, handle, "LamaDiffuse" );
		c.transfer( g_color, g_diffuseColor, Color3f( 0.18f ) );
		c.transfer( g_roughness, g_roughness, 0.0f, Conversion::OrenNayar );
		c.transferNormal( g_diffuseNormal );
		c.value( g_energyCompensationLama, boolValue( c.mtlx(), g_energyCompensation, false ) ? 1.0f : 0.0f );
		c.finish( inLayerTop );
	}
	else if( name == "ND_dielectric_bsdf" )
	{
		Converter c( network, handle, "LamaDielectric" );
		c.value( g_fresnelMode, 1 );
		c.transfer( g_ior, g_iorLama, 1.5f );
		c.transferMicrofacetRoughness( g_roughness );
		c.transferNormal( g_dielectricNormal );
		c.transferTints( inLayerTop );
		c.warnUnsupported( g_thinfilmThickness, 0.0f );
		c.finish( inLayerTop );
	}
	else if( name == "ND_conductor_bsdf" )
	{
		Converter c( network, handle, "LamaConductor" );
		c.value( g_fresnelMode, 1 );
		c.transfer( g_ior, g_iorLama, Color3f( 0.183f, 0.421f, 1.373f ) );
		c.transfer( g_extinction, g_extinction, Color3f( 3.424f, 2.346f, 1.770f ) );
		c.transferMicrofacetRoughness( g_roughness );
		c.transferNormal( g_conductorNormal );
		c.warnUnsupported( g_thinfilmThickness, 0.0f );
		c.finish( inLayerTop );
	}
	else if( name == "ND_sheen_bsdf" )
	{
		Converter c( network, handle, "LamaSheen" );
		c.transfer( g_color, g_sheenColor, Color3f( 1.0f ) );
		c.transfer( g_roughness, g_roughness, 0.3f, Conversion::Sheen );
		c.transferNormal( g_sheenNormal );
		c.finish( inLayerTop );
	}
	else if( name == "ND_generalized_schlick_bsdf" )
	{
		Converter c( network, handle, "LamaGeneralizedSchlick" );
		c.value( g_fresnelMode, 0 );
		c.transfer( g_color0, g_reflectivity, Color3f( 1.0f ) );
		c.transfer( g_color90, g_reflectivity90, Color3f( 1.0f ) );
		c.transfer( g_exponent, g_reflectivityProfile, 5.0f, Conversion::Reciprocal );
		c.transferMicrofacetRoughness( g_roughness );
		c.transferNormal( g_genSchlickNormal );
		c.transferTints( inLayerTop );
		if( c.input( g_color82 ) || parameterValue( c.mtlx(), g_color82, Color3f( 1.0f ) ) != Color3f( 1.0f ) )
		{
			IECore::msg(
				IECore::Msg::Warning, "IECoreRenderMan",
				fmt::format( "`color82` of MaterialX node `{}` is not supported in RenderMan", handle.string() )
			);
		}
		c.warnUnsupported( g_thinfilmThickness, 0.0f );
		c.finish( inLayerTop );
	}
	else if( name == "ND_subsurface_bsdf" )
	{
		Converter c( network, handle, "LamaSSS" );
		c.transfer( g_color, g_sssColor, Color3f( 0.18f ) );
		// MaterialX gives the radius in scene units. Lama gives it in millimetres,
		// converted to scene units by `sssUnitLength`.
		c.transfer( g_radius, g_sssRadius, Color3f( 1.0f ) );
		c.value( g_sssUnitLength, 1.0f );
		c.transfer( g_anisotropy, g_sssAnisotropy, 0.0f );
		c.transferNormal( g_sssNormal );
		c.finish( inLayerTop );
	}
	else if( name == "ND_translucent_bsdf" )
	{
		Converter c( network, handle, "LamaTranslucent" );
		c.transfer( g_color, g_translucentColor, Color3f( 1.0f ) );
		c.transferNormal( g_translucentNormal );
		c.finish( inLayerTop );
	}
	else if( name == "ND_chiang_hair_bsdf" )
	{
		Converter c( network, handle, "LamaHairChiang" );
		c.transferHair();
		c.finish( inLayerTop, /* hasWeight = */ false );
	}
	else if( name == "ND_uniform_edf" )
	{
		Converter c( network, handle, "LamaEmission" );
		c.transfer( g_color, g_emissionColor, Color3f( 1.0f ) );
		c.finish( inLayerTop, /* hasWeight = */ false );
	}
	else if( name == "ND_layer_bsdf" )
	{
		Converter c( network, handle, "LamaLayer" );
		c.connectClosure( g_top, g_materialTop );
		c.connectClosure( g_base, g_materialBase );
		// "Fresnel Blend" : the base is attenuated by what the top transmits,
		// as in MaterialX.
		c.value( g_layerMode, 3 );
		c.finish( inLayerTop, false );
	}
	else if( name == "ND_mix_bsdf" || name == "ND_mix_edf" )
	{
		Converter c( network, handle, "LamaMix" );
		c.connectClosure( g_bg, g_material1 );
		c.connectClosure( g_fg, g_material2 );
		c.transfer( g_mix, g_mix, 0.0f );
		c.finish( inLayerTop, false );
	}
	else if( name == "ND_add_bsdf" || name == "ND_add_edf" )
	{
		Converter c( network, handle, "LamaAdd" );
		c.connectClosure( g_in1, g_material1 );
		c.connectClosure( g_in2, g_material2 );
		c.value( g_weight1, 1.0f );
		c.value( g_weight2, 1.0f );
		c.finish( inLayerTop, false );
	}
	else if( name == "ND_multiply_bsdfF" || name == "ND_multiply_edfF" )
	{
		// A weight, converted as in `Converter::finish()`.
		if( inLayerTop )
		{
			Converter c( network, handle, "LamaMix" );
			c.connectClosure( g_in1, g_material2 );
			c.transfer( g_in2, g_mix, 1.0f );
			network->addConnection( { addClearDielectric( network, handle ), { handle, g_material1 } } );
			c.finish( inLayerTop, false );
		}
		else
		{
			Converter c( network, handle, "LamaAdd" );
			c.connectClosure( g_in1, g_material1 );
			c.transfer( g_in2, g_weight1, 1.0f );
			c.value( g_weight2, 0.0f );
			c.finish( inLayerTop, false );
		}
	}
	else if( name == "ND_multiply_bsdfC" || name == "ND_multiply_edfC" )
	{
		// Lama weights are floats, so a colour weight is reduced to its average.
		Converter c( network, handle, "LamaAdd" );
		c.connectClosure( g_in1, g_material1 );
		const Color3f weight = parameterValue( c.mtlx(), g_in2, Color3f( 1.0f ) );
		c.value( g_weight1, ( weight[0] + weight[1] + weight[2] ) / 3.0f );
		c.value( g_weight2, 0.0f );
		IECore::msg(
			IECore::Msg::Warning, "IECoreRenderMan",
			fmt::format(
				"Colour weight of MaterialX node `{}` is not supported in RenderMan, and is {}",
				handle.string(), c.input( g_in2 ) ? "ignored" : "averaged"
			)
		);
		c.finish( inLayerTop, false );
	}
	else if( name == "ND_surface" )
	{
		Converter c( network, handle, "LamaSurface" );
		if( c.input( g_bsdf ) && c.input( g_edf ) )
		{
			// Lama emission is a BxDF like the others, added to the surface.
			ShaderPtr add = new Shader( "LamaAdd", "ri:surface" );
			add->parameters()[g_weight1] = new FloatData( 1.0f );
			add->parameters()[g_weight2] = new FloatData( 1.0f );
			const InternedString addHandle = network->addShader( handle.string() + "Emission", std::move( add ) );
			network->addConnection( { c.input( g_bsdf ), { addHandle, g_material1 } } );
			network->addConnection( { c.input( g_edf ), { addHandle, g_material2 } } );
			network->addConnection( { { addHandle, g_out }, { handle, g_materialFront } } );
		}
		else if( !c.connectClosure( g_bsdf, g_materialFront ) )
		{
			c.connectClosure( g_edf, g_materialFront );
		}

		c.transfer( g_opacity, g_presence, 1.0f );
		c.value( g_computePresence, c.input( g_opacity ) || parameterValue( c.mtlx(), g_opacity, 1.0f ) != 1.0f ? 1 : 0 );
		if( boolValue( c.mtlx(), g_thinWalled, false ) )
		{
			c.value( g_materialSides, 2 );
		}
		c.finish( inLayerTop, false );
	}
}

void collectClosures( const ShaderNetwork *network, InternedString handle, bool inLayerTop, std::unordered_map<InternedString, bool> &closures )
{
	auto [it, inserted] = closures.insert( { handle, inLayerTop } );
	if( !inserted )
	{
		if( it->second || !inLayerTop )
		{
			return;
		}
		it->second = true;
	}

	const bool isLayer = network->getShader( handle )->getName() == "ND_layer_bsdf";
	for( const auto &c : network->inputConnections( handle ) )
	{
		if( g_closureParameters.count( c.destination.name ) && isClosureNode( network->getShader( c.source.shader ) ) )
		{
			collectClosures( network, c.source.shader, inLayerTop || ( isLayer && c.destination.name == g_top ), closures );
		}
	}
}

} // namespace MtlxLama

void convertMtlxClosures( ShaderNetwork *network )
{
	const ShaderNetwork::Parameter output = network->getOutput();
	if( !output || !MtlxLama::isClosureNode( network->getShader( output.shader ) ) )
	{
		return;
	}

	std::unordered_map<InternedString, bool> closures;
	MtlxLama::collectClosures( network, output.shader, false, closures );
	for( const auto &[handle, inLayerTop] : closures )
	{
		MtlxLama::convertClosure( network, handle, inLayerTop );
	}
}

// `open_pbr_surface`
// ==================
//
// RenderMan has no OpenPBR shader, and the MaterialX implementation is a
// graph of closures, which RenderMan's OSL can't run. MaterialX's own
// translation node, `open_pbr_surface_to_standard_surface`, computes the
// Standard Surface inputs from the OpenPBR ones, so the surface is rendered
// as a `standard_surface`, which `convertUSDShaders()` converts to `PxrSurface`.
// The translation node takes the OpenPBR inputs and connections, and is
// compiled to OSL like any other MaterialX node.

const InternedString g_openPBRSurfaceShader( "ND_open_pbr_surface_surfaceshader" );
const InternedString g_openPBRToStandardSurfaceShader( "ND_open_pbr_surface_to_standard_surface" );
const InternedString g_mtlxStandardSurfaceShader( "ND_standard_surface_surfaceshader" );

// The Standard Surface inputs computed by the translation node, from outputs
// named with an `_out` suffix. All of them except `transmission_dispersion`,
// which the `standard_surface` conversion doesn't support.
const std::array<const char *, 34> g_openPBRTranslatedInputs = {
	"base", "base_color", "diffuse_roughness", "metalness",
	"specular", "specular_color", "specular_roughness", "specular_IOR", "specular_anisotropy",
	"transmission", "transmission_color", "transmission_depth", "transmission_scatter",
	"transmission_scatter_anisotropy",
	"subsurface", "subsurface_color", "subsurface_radius", "subsurface_scale", "subsurface_anisotropy",
	"sheen", "sheen_color", "sheen_roughness",
	"coat", "coat_color", "coat_roughness", "coat_anisotropy", "coat_IOR", "coat_affect_roughness",
	"thin_film_thickness", "thin_film_IOR",
	"emission", "emission_color", "opacity", "thin_walled"
};

// OpenPBR inputs that the translation node doesn't take. The geometry inputs
// go to the Standard Surface inputs named here, the others are dropped, as
// Standard Surface has nothing for them.
const std::unordered_map<InternedString, InternedString> g_openPBRUntranslatedInputs = {
	{ "geometry_normal", "normal" },
	{ "geometry_coat_normal", "coat_normal" },
	{ "geometry_tangent", "tangent" },
	{ "geometry_coat_tangent", InternedString() },
	{ "transmission_dispersion_abbe_number", InternedString() }
};

void convertMtlxOpenPBR( ShaderNetwork *network )
{
	vector<InternedString> handles;
	for( const auto &[handle, shader] : network->shaders() )
	{
		if( shader->getName() == g_openPBRSurfaceShader.string() )
		{
			handles.push_back( handle );
		}
	}

	for( const InternedString &handle : handles )
	{
		const Shader *openPBR = network->getShader( handle );
		ShaderPtr translation = new Shader( g_openPBRToStandardSurfaceShader, openPBR->getType() );
		ShaderPtr standardSurface = new Shader( g_mtlxStandardSurfaceShader, openPBR->getType() );
		for( const auto &[name, value] : openPBR->parameters() )
		{
			const auto it = g_openPBRUntranslatedInputs.find( name );
			if( it == g_openPBRUntranslatedInputs.end() )
			{
				translation->parameters()[name] = value;
			}
			else if( !it->second.string().empty() )
			{
				standardSurface->parameters()[it->second] = value;
			}
		}

		const InternedString translationHandle = network->addShader( handle.string() + "ToStandardSurface", std::move( translation ) );

		const ShaderNetwork::ConnectionRange range = network->inputConnections( handle );
		const vector<ShaderNetwork::Connection> inputs( range.begin(), range.end() );
		for( const auto &c : inputs )
		{
			network->removeConnection( c );
			const auto it = g_openPBRUntranslatedInputs.find( c.destination.name );
			if( it == g_openPBRUntranslatedInputs.end() )
			{
				network->addConnection( { c.source, { translationHandle, c.destination.name } } );
			}
			else if( !it->second.string().empty() )
			{
				network->addConnection( { c.source, { handle, it->second } } );
			}
		}

		network->setShader( handle, std::move( standardSurface ) );
		for( const char *input : g_openPBRTranslatedInputs )
		{
			network->addConnection( { { translationHandle, InternedString( string( input ) + "_out" ) }, { handle, input } } );
		}
	}
}

} // namespace

void IECoreRenderMan::ShaderNetworkAlgo::convertUSDShaders( ShaderNetwork *shaderNetwork )
{
	convertUSDUVTextures( shaderNetwork );
	convertMtlxVolume( shaderNetwork );
	convertMtlxClosures( shaderNetwork );
	convertMtlxOpenPBR( shaderNetwork );

	for( const auto &[handle, shader] : shaderNetwork->shaders() )
	{
		ShaderPtr newShader;
		if( shader->getName() == "UsdPreviewSurface" || shader->getName() == "ND_UsdPreviewSurface_surfaceshader" )
		{
			newShader = new Shader( "__usd/__UsdPreviewSurfaceParameters", "osl:shader" );

			// `UsdPreviewSurface` and `UsdPreviewSurfaceParameters` match except for `normal` -> `normalIn`.
			for( const auto &[p, v] : shader->parameters() )
			{
				newShader->parameters()[p != g_normalParameter ? p : g_normalInParameter] = v;
			}

			ShaderPtr pxrSurfaceShader = new Shader( "PxrSurface", "ri:surface" );
			// Use GGX instead of Beckman specular model.
			pxrSurfaceShader->parameters()[g_specularModelTypeParameter] = new IECore::IntData( 1 );
			pxrSurfaceShader->parameters()[g_diffuseDoubleSidedParameter] = new IECore::IntData( 1 );
			pxrSurfaceShader->parameters()[g_specularDoubleSidedParameter] = new IECore::IntData( 1 );
			pxrSurfaceShader->parameters()[g_roughSpecularDoubleSidedParameter] = new IECore::IntData( 1 );
			pxrSurfaceShader->parameters()[g_clearcoatDoubleSidedParameter] = new IECore::IntData( 1 );

			const InternedString pxrSurfaceHandle = shaderNetwork->addShader( handle.string() + "PxrSurface", std::move( pxrSurfaceShader ) );

			for( const auto &p : g_pxrSurfaceParameters )
			{
				shaderNetwork->addConnection( ShaderNetwork::Connection( { handle, InternedString( p.string() + "Out" ) }, { pxrSurfaceHandle, p } ) );
			}

			// ALab doesn't look right, need to figure out...
			if( auto input = shaderNetwork->input( { handle, g_normalParameter } ) )
			{
				shaderNetwork->removeConnection( { input, { handle, g_normalParameter } } );
			}
			//transferUSDParameter( shaderNetwork, handle, shader.get(), g_normalParameter, newShader.get(), g_normalInParameter, V3f( 0.0, 0.0, 1.0 ) );

			shaderNetwork->setOutput( { pxrSurfaceHandle, "" } );
		}
		else if( shader->getName() == "SphereLight" )
		{
			newShader = new Shader( "PxrSphereLight", "ri:light" );
			transferUSDLightParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDShapingParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_normalizeParameter, newShader.get(), g_areaNormalizeParameter, false );
		}
		else if( shader->getName() == "DiskLight" )
		{
			newShader = new Shader( "PxrDiskLight", "ri:light" );
			transferUSDLightParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDShapingParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_normalizeParameter, newShader.get(), g_areaNormalizeParameter, false );
		}
		else if( shader->getName() == "RectLight" )
		{
			newShader = new Shader( "PxrRectLight", "ri:light" );
			transferUSDLightParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDShapingParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_normalizeParameter, newShader.get(), g_areaNormalizeParameter, false );

			const std::string textureFile = parameterValue( shader.get(), g_textureFileParameter, std::string() );
			if( !textureFile.empty() )
			{
				newShader->parameters()[g_lightColorMapParameter] = new StringData( textureFile );
			}
		}
		else if( shader->getName() == "DistantLight" )
		{
			newShader = new Shader( "PxrDistantLight", "ri:light" );
			transferUSDLightParameters( shaderNetwork, handle, shader.get(), newShader.get(), 50000.f );
			transferUSDShapingParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_normalizeParameter, newShader.get(), g_areaNormalizeParameter, false );

			const float angle = parameterValue( shader.get(), g_angleParameter, 0.53f );
			newShader->parameters()[g_angleExtentParameter] = new FloatData( angle );

			if( parameterValue( shader.get(), g_normalizeParameter, false ) )
			{
				// PxrDistantLight's `areaNormalize` keeps the illuminance of an unnormalised
				// 0.53 degree light, whatever the angle. UsdLux's normalised light has an
				// illuminance of `intensity` : divide by UsdLux's size factor instead.
				const float thetaMax = std::clamp( angle * float( M_PI ) / 360.0f, 0.0f, float( M_PI ) );
				const float sinThetaMax = std::sin( thetaMax );
				const float sizeFactor =
					thetaMax == 0.0f ? 1.0f :
					thetaMax <= float( M_PI_2 ) ? sinThetaMax * sinThetaMax * float( M_PI ) :
					( 2.0f - sinThetaMax * sinThetaMax ) * float( M_PI )
				;
				newShader->parameters()[g_areaNormalizeParameter] = new BoolData( false );
				newShader->parameters()[g_intensityParameter] = new FloatData(
					parameterValue( shader.get(), g_intensityParameter, 50000.0f ) / sizeFactor
				);
			}
		}
		else if( shader->getName() == "DomeLight" )
		{
			newShader = new Shader( "PxrDomeLight", "ri:light" );
			transferUSDLightParameters( shaderNetwork, handle, shader.get(), newShader.get() );

			const std::string textureFile = parameterValue( shader.get(), g_textureFileParameter, std::string() );
			if( !textureFile.empty() )
			{
				newShader->parameters()[g_lightColorMapParameter] = new StringData( textureFile );
			}

			const std::string textureFormat = parameterValue( shader.get(), g_textureFormatParameter, std::string() );
			if( textureFormat != "automatic" )
			{
				IECore::msg(
					IECore::Msg::Warning,
					"convertUSDShaders",
					fmt::format( "Unsupported value \"{}\" for DomeLight.format. Only \"automatic\" is supported. Format will be read from texture file.", textureFormat )
				);
			}
		}
		else if( shader->getName() == "CylinderLight" )
		{
			newShader = new Shader( "PxrCylinderLight", "ri:light" );
			transferUSDLightParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDShapingParameters( shaderNetwork, handle, shader.get(), newShader.get() );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_normalizeParameter, newShader.get(), g_areaNormalizeParameter, false );
		}

		const auto it = g_primVarMap.find( shader->getName() );
		if( it != g_primVarMap.end() )
		{
			newShader = new Shader( "PxrAttribute", "osl:shader" );
			const auto &[typeName, defaultParameter, defaultValue] = it->second;

			newShader->parameters()[g_typeParameter] = new StringData( typeName );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_varnameParameter, newShader.get(), g_varnameParameter, string() );
			std::visit(
				[&shaderNetwork, &handle=handle, &shader=shader, &newShader, &defaultParameter=defaultParameter]( auto &&v )
				{
					transferUSDParameter( shaderNetwork, handle, shader.get(), g_fallbackParameter, newShader.get(), defaultParameter, v );
				},
				defaultValue
			);
		}

		if( shader->getName() == "standard_surface" || shader->getName() == "ND_standard_surface_surfaceshader" )
		{
			newShader = new Shader( "__renderman/__StandardSurfaceParameters.oso", "osl:shader" );

			transferUSDParameter( shaderNetwork, handle, shader.get(), g_normalParameter, newShader.get(), g_normalInParameter, V3f( 0.0 ) );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_emissionParameter, newShader.get(), g_emissionValueParameter, 0.0f );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_subsurfaceParameter, newShader.get(), g_subsurfaceValueParameter, 0.0f );

			for( const auto &[name, value] : shader->parameters() )
			{
				if( name == g_normalParameter ||
					name == g_emissionParameter ||
					name == g_subsurfaceParameter
				)
				{
					continue;
				}

				newShader->parameters()[name] = value;
			}

			ShaderPtr pxrSurfaceShader = new Shader( "PxrSurface", "ri:surface" );
			// Use GGX instead of Beckman specular model.
			pxrSurfaceShader->parameters()[g_specularModelTypeParameter] = new IECore::IntData( 1 );
			pxrSurfaceShader->parameters()[g_diffuseDoubleSidedParameter] = new IECore::IntData( 1 );
			pxrSurfaceShader->parameters()[g_specularDoubleSidedParameter] = new IECore::IntData( 1 );
			pxrSurfaceShader->parameters()[g_roughSpecularDoubleSidedParameter] = new IECore::IntData( 1 );
			pxrSurfaceShader->parameters()[g_clearcoatDoubleSidedParameter] = new IECore::IntData( 1 );

			const InternedString pxrSurfaceHandle = shaderNetwork->addShader( handle.string() + "PxrSurface", std::move( pxrSurfaceShader ) );

			for( const auto &p : g_standardSurfaceParameters )
			{
				shaderNetwork->addConnection( ShaderNetwork::Connection( { handle, InternedString( p.string() + "Out" ) }, { pxrSurfaceHandle, p } ) );
			}

			shaderNetwork->setOutput( { pxrSurfaceHandle, "" } );
		}

		const auto lamaIt = g_lamaNameMap.find( shader->getName() );
		if( lamaIt != g_lamaNameMap.end() )
		{
			newShader = new Shader( lamaIt->second, "ri:surface" );
			for( const auto &[name, value] : shader->parameters() )
			{
				newShader->parameters()[lamaParameterName( lamaIt->second, name )] = value;
			}

			const ShaderNetwork::ConnectionRange range = shaderNetwork->inputConnections( handle );
			const std::vector<ShaderNetwork::Connection> inputs( range.begin(), range.end() );
			for( const auto &c : inputs )
			{
				const InternedString name = lamaParameterName( lamaIt->second, c.destination.name );
				if( name != c.destination.name )
				{
					shaderNetwork->removeConnection( c );
					shaderNetwork->addConnection( { c.source, { handle, name } } );
				}
			}
		}

		// Currently `file_colorspace` MaterialX GenOSL will error out, so we just swap
		// them with native PxrTexture. Possible future solution:
		// https://github.com/AcademySoftwareFoundation/MaterialX/pull/2263
		for( const std::string &imageShaderName : g_mtlxImageShaders )
		{
			if( shader->getName() == imageShaderName )
			{
				newShader = new Shader( "PxrTexture", "osl:shader" );

				transferUSDParameter( shaderNetwork, handle, shader.get(), g_fileParameter, newShader.get(), g_filenameParameter, std::string() );
				const bool clampT = convertTextureWrapModes( handle, shader.get(), g_uaddressmodeParameter, g_vaddressmodeParameter, "periodic", newShader.get() );
				//transferUSDParameterRGBA( shaderNetwork, handle, shader.get(), g_defaultParameter, newShader.get(), g_missingColorParameter, g_missingAlphaParameter, Color4f( 0.0f, 0.0f, 0.0f, 1.0f ) );
				transferUSDParameter( shaderNetwork, handle, shader.get(), g_defaultParameter, newShader.get(), g_missingColorParameter, Color3f( 0.0f ) );
				// `missingColor` is a colour whatever the image's type. `transferUSDParameter()`
				// only converts colours to it.
				if( auto d = shader->parametersData()->member<FloatData>( g_defaultParameter ) )
				{
					newShader->parameters()[g_missingColorParameter] = new Color3fData( Color3f( d->readable() ) );
				}
				else if( auto d = shader->parametersData()->member<V2fData>( g_defaultParameter ) )
				{
					newShader->parameters()[g_missingColorParameter] = new Color3fData( Color3f( d->readable().x, d->readable().y, 0.0f ) );
				}
				else if( auto d = shader->parametersData()->member<V3fData>( g_defaultParameter ) )
				{
					newShader->parameters()[g_missingColorParameter] = new Color3fData( Color3f( d->readable().x, d->readable().y, d->readable().z ) );
				}
				else if( auto d = shader->parametersData()->member<Color4fData>( g_defaultParameter ) )
				{
					newShader->parameters()[g_missingAlphaParameter] = new FloatData( d->readable().a );
				}
				else if( shader->getName() == g_mtlxImageColor4Shader.string() || shader->getName() == g_mtlxImageVector4Shader.string() )
				{
					// MaterialX's default `default`.
					newShader->parameters()[g_missingAlphaParameter] = new FloatData( 0.0f );
				}
				transferUSDParameter( shaderNetwork, handle, shader.get(), g_filterTypeParameter, newShader.get(), g_filterParameter, 2 );

				// `PxrTexture` has no four channel output, and `convertToOSLNodes()` can't
				// connect its colour to a `color4` or `vector4` input. A standard `combine2`
				// node puts `resultRGB` and `resultA` back together for them.
				if( shader->getName() == g_mtlxImageColor4Shader.string() || shader->getName() == g_mtlxImageVector4Shader.string() )
				{
					const ShaderNetwork::ConnectionRange range = shaderNetwork->outputConnections( handle );
					vector<ShaderNetwork::Connection> outputs;
					for( const auto &c : range )
					{
						if( c.source.name == g_outParameter )
						{
							outputs.push_back( c );
						}
					}
					if( outputs.size() )
					{
						const InternedString combineHandle = shaderNetwork->addShader(
							handle.string() + "Combine",
							new Shader( shader->getName() == g_mtlxImageColor4Shader.string() ? "ND_combine2_color4CF" : "ND_combine2_vector4VF", "osl:shader" )
						);
						for( const auto &c : outputs )
						{
							shaderNetwork->removeConnection( c );
							shaderNetwork->addConnection( { { combineHandle, g_outParameter }, c.destination } );
						}
						shaderNetwork->addConnection( { { handle, g_resultRGBParameter }, { combineHandle, g_in1Parameter } } );
						if( missingTexture( parameterValue( newShader.get(), g_filenameParameter, string() ) ) )
						{
							ShaderPtr combine = shaderNetwork->getShader( combineHandle )->copy();
							combine->parameters()[g_in2Parameter] = new FloatData( parameterValue( newShader.get(), g_missingAlphaParameter, 1.0f ) );
							shaderNetwork->setShader( combineHandle, std::move( combine ) );
						}
						else
						{
							shaderNetwork->addConnection( { { handle, g_resultAParameter }, { combineHandle, g_in2Parameter } } );
						}
					}
				}

				// MaterialX only applies `file_colorspace` to colour images.
				if( shader->getName() == g_mtlxImageColor3Shader.string() || shader->getName() == g_mtlxImageColor4Shader.string() )
				{
					convertTextureColorSpace( handle, parameterValue( shader.get(), g_fileColorspaceParameter, string() ), newShader.get() );
				}

				// `PxrTexture` has a `manifold` input rather than `texcoord`. Connect
				// texture coordinates from `ND_texcoord` (converted to `PxrManifold2D`
				// below) to it. Other `texcoord` inputs can't be converted, and are left
				// for `convertConnection()` to warn about.
				if( const ShaderNetwork::Parameter texcoordInput = shaderNetwork->input( { handle, g_texcoordParameter } ) )
				{
					const Shader *texcoordShader = shaderNetwork->getShader( texcoordInput.shader );
					if( boost::starts_with( texcoordShader->getName(), "ND_texcoord" ) || texcoordShader->getName() == "PxrManifold2D" )
					{
						shaderNetwork->removeConnection( { texcoordInput, { handle, g_texcoordParameter } } );
						shaderNetwork->addConnection( { { texcoordInput.shader, g_resultQParameter }, { handle, g_manifoldQParameter } } );
						shaderNetwork->addConnection( { { texcoordInput.shader, g_resultQNParameter }, { handle, g_manifoldQNParameter } } );
						shaderNetwork->addConnection( { { texcoordInput.shader, g_resultQradiusParameter }, { handle, g_manifoldQradiusParameter } } );
					}
				}
				if( clampT )
				{
					flipTOnce( shaderNetwork, handle );
				}
				//transferUSDParameter( shaderNetwork, handle, shader.get(), g_defaultParameter, newShader.get(), g_missingAlphaParameter, 1.0f );
				//transferUSDParameter( shaderNetwork, handle, shader.get(), g_texcoordParameter, newShader.get(), g_manifoldParameter, V3f( 0.0f ) );
			}
		}

		if( shader->getName() == "ND_displacement_float" )
		{
			// MaterialX displaces along the normal by `displacement * scale`,
			// as `PxrDisplace` does by `dispScalar * dispAmount`.
			newShader = new Shader( "PxrDisplace", "ri:displacement" );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_displacementParameter, newShader.get(), g_dispScalarParameter, 0.0f );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_scaleParameter, newShader.get(), g_dispAmountParameter, 1.0f );
		}
		else if( shader->getName() == "ND_displacement_vector3" )
		{
			// MaterialX's vector is along (dPdu, dPdv, N), and is scaled by `scale`.
			// `PxrDispTransform` takes tangent space vectors to the space `PxrDisplace`'s
			// `dispVector` expects, in object space units as `PxrDisplace` uses for
			// `dispScalar`, but only for its Mudbox and ZBrush types : its generic vector
			// is taken as it is. The ZBrush type has z along the normal, as MaterialX,
			// but x and y the other way.
			const V3f zBrushSign( -1.0f, -1.0f, 1.0f );
			ShaderPtr transform = new Shader( "PxrDispTransform", "osl:shader" );
			transform->parameters()[g_dispTypeParameter] = new IntData( 4 ); // ZBrush Vector
			transform->parameters()[g_vectorSpaceParameter] = new IntData( 3 ); // Tangent
			transform->parameters()[g_dispRemapModeParameter] = new IntData( 1 ); // None
			transform->parameters()[g_dispVectorParameter] = new V3fData( parameterValue( shader.get(), g_displacementParameter, V3f( 0.0f ) ) * zBrushSign );
			const InternedString transformHandle = shaderNetwork->addShader( handle.string() + "DispTransform", std::move( transform ) );
			if( const ShaderNetwork::Parameter input = shaderNetwork->input( { handle, g_displacementParameter } ) )
			{
				ShaderPtr sign = new Shader( "ND_multiply_vector3", "osl:shader" );
				sign->parameters()[g_in2Parameter] = new V3fData( zBrushSign );
				const InternedString signHandle = shaderNetwork->addShader( handle.string() + "ZBrushSign", std::move( sign ) );
				shaderNetwork->removeConnection( { input, { handle, g_displacementParameter } } );
				shaderNetwork->addConnection( { input, { signHandle, g_in1Parameter } } );
				shaderNetwork->addConnection( { { signHandle, g_outParameter }, { transformHandle, g_dispVectorParameter } } );
			}

			newShader = new Shader( "PxrDisplace", "ri:displacement" );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_scaleParameter, newShader.get(), g_dispAmountParameter, 1.0f );
			shaderNetwork->addConnection( { { transformHandle, g_resultXYZParameter }, { handle, g_dispVectorParameter } } );
		}

		if( boost::starts_with( shader->getName(), "ND_texcoord" ) )
		{
			newShader = new Shader( "PxrManifold2D", "osl:shader" );
			newShader->parameters()[g_nameUvSetParameter] = new StringData( "st" );
		}

		if( boost::starts_with( shader->getName(), "ND_normalmap" ) )
		{
			newShader = new Shader( "PxrNormalMap", "osl:shader" );

			transferUSDParameter( shaderNetwork, handle, shader.get(), g_inParameter, newShader.get(), g_inputRGBParameter, V3f( 0.5f, 0.5f, 1.0f ) );
			// `in` is a `vector3`, but `inputRGB` is a `color`, which RenderMan
			// won't take a vector value for.
			const V3f in = static_cast<const V3fData *>( newShader->parameters()[g_inputRGBParameter].get() )->readable();
			newShader->parameters()[g_inputRGBParameter] = new Color3fData( Color3f( in.x, in.y, in.z ) );
			transferUSDParameter( shaderNetwork, handle, shader.get(), g_scaleParameter, newShader.get(), g_bumpScaleParameter, 1.0f );
			// MaterialX normal maps follow the OpenGL convention : +Y is along
			// increasing V. The default `Custom` orientation inverts both X
			// and Y with respect to that, even with `flipY` set.
			newShader->parameters()[g_orientationParameter] = new IntData( 0 );

			if( const ShaderNetwork::Parameter tangentInput = shaderNetwork->input( { handle, g_tangentParameter } ) )
			{
				const Shader *inShader = shaderNetwork->getShader( tangentInput.shader );
				if( boost::starts_with( inShader->getName(), "ND_tangent" ) )
				{
					IECore::msg(
						IECore::Msg::Warning,
						"IECoreRenderMan",
						fmt::format( "MaterialX node `{}` is not supported in a name-based renderer.",
						inShader->getName() ) );
				}
				shaderNetwork->removeConnection( { tangentInput, { handle, g_tangentParameter } } );
			}

			if( const ShaderNetwork::Parameter bitangentInput = shaderNetwork->input( { handle, g_bitangentParameter } ) )
			{
				const Shader *inShader = shaderNetwork->getShader( bitangentInput.shader );
				if( boost::starts_with( inShader->getName(), "ND_bitangent" ) )
				{
					IECore::msg(
						IECore::Msg::Warning,
						"IECoreRenderMan",
						fmt::format( "MaterialX node `{}` is not supported in a name-based renderer.",
						inShader->getName() ) );
				}
				shaderNetwork->removeConnection( { bitangentInput, { handle, g_bitangentParameter } } );
			}
		}

		if( newShader )
		{
			replaceUSDShader( shaderNetwork, handle, std::move( newShader ) );
		}
	}
	IECoreScene::ShaderNetworkAlgo::removeUnusedShaders( shaderNetwork );
}

//////////////////////////////////////////////////////////////////////////
// `ShaderNetworkAlgo::usdLightTransform()` implementation
//////////////////////////////////////////////////////////////////////////

M44f IECoreRenderMan::ShaderNetworkAlgo::usdLightTransform( const Shader *lightShader )
{
	assert( lightShader );

	if( lightShader->getName() == "SphereLight" )
	{
		const float radius = parameterValue( lightShader, g_radiusParameter, 0.5f );
		return M44f().scale( V3f( radius * 2.f ) );
	}
	else if( lightShader->getName() == "DiskLight" )
	{
		const float radius = parameterValue( lightShader, g_radiusParameter, 0.5f );
		return M44f().scale( V3f( radius * 2.f ) );
	}
	else if( lightShader->getName() == "RectLight" )
	{
		const float width = parameterValue( lightShader, g_widthParameter, 1.f );
		const float height = parameterValue( lightShader, g_heightParameter, 1.f );
		return M44f().scale( V3f( width, height, 1.f ) );
	}
	else if( lightShader->getName() == "CylinderLight" )
	{
		const float length = parameterValue( lightShader, g_lengthParameter, 1.f );
		const float radius = parameterValue( lightShader, g_radiusParameter, 0.5f );
		return M44f().scale( V3f( length, radius * 2.f, radius * 2.f ) );
	}

	return M44f();
}

ConstCompoundObjectPtr IECoreRenderMan::ShaderNetworkAlgo::convertUSDMeshLightAttributes( const CompoundObject *attributes )
{
	const auto *lightNetwork = attribute<ShaderNetwork>( attributes->members(), g_lightAttributeName );
	if( !lightNetwork )
	{
		return attributes;
	}

	const Shader *outputShader = lightNetwork->outputShader();
	if( !outputShader || outputShader->getName() != "MeshLight" )
	{
		return attributes;
	}

	CompoundObjectPtr result = attributes->copy();

	ShaderNetworkPtr newLightShaderNetwork = lightNetwork->copy();
	const ShaderNetwork *surfaceNetwork = shaderNetworkAttribute( attributes->members(), g_surfaceAttributeNames ).second;

	const auto &[glowColorParameter, glowColorInput] = surfaceGlowParameters( surfaceNetwork );

	ShaderNetwork::Parameter lightOutputParameter = lightNetwork->getOutput();
	const Shader *lightOutputShader = lightNetwork->outputShader();

	ShaderPtr newLightShader = new Shader( "PxrMeshLight", "ri:light" );
	transferUSDLightParameters( newLightShaderNetwork.get(), lightOutputParameter.shader, lightOutputShader, newLightShader.get() );
	transferUSDParameter( newLightShaderNetwork.get(), lightOutputParameter.shader, lightOutputShader, g_normalizeParameter, newLightShader.get(), g_areaNormalizeParameter, false );

	// RenderMan's PxrMeshLight has a separate parameter `textureColor` we can use for the surface
	// glow. It takes care of the tinting for us so we only need to take care of transferring the
	// glow color and input network, if any.
	if( glowColorParameter )
	{
		const Color3f c = parameterValue( surfaceNetwork->getShader( glowColorParameter.shader ), glowColorParameter.name, Color3f( 0.f ) );
		newLightShader->parameters()[g_textureColorParameter] = new Color3fData( c );
	}

	if( glowColorInput )
	{
		ShaderNetworkPtr glowNetwork = surfaceNetwork->copy();
		glowNetwork->setOutput( glowColorInput );
		IECoreScene::ShaderNetworkAlgo::removeUnusedShaders( glowNetwork.get() );
		ShaderNetwork::Parameter newGlowInput = IECoreScene::ShaderNetworkAlgo::addShaders( newLightShaderNetwork.get(), glowNetwork.get(), /* connections = */ true );

		newLightShaderNetwork->addConnection( { newGlowInput, { lightOutputParameter.shader, g_textureColorParameter } } );
	}

	replaceUSDShader( newLightShaderNetwork.get(), lightOutputParameter.shader, std::move( newLightShader ) );
	IECoreScene::ShaderNetworkAlgo::removeUnusedShaders( newLightShaderNetwork.get() );

	result->members()[g_lightAttributeName] = std::move( newLightShaderNetwork );

	return result;
}

//////////////////////////////////////////////////////////////////////////
// `ShaderNetworkAlgo::evaluateVStructConditional()` implementation
//////////////////////////////////////////////////////////////////////////

IECoreRenderMan::ShaderNetworkAlgo::VStructAction IECoreRenderMan::ShaderNetworkAlgo::evaluateVStructConditional( const std::string &expression, const ShaderNetworkAlgo::ParameterValueFunction &valueFunction, const ShaderNetworkAlgo::ParameterIsConnectedFunction &isConnectedFunction )
{
	VStructConditionalExpression evaluator( expression );
	return evaluator.evaluate( valueFunction, isConnectedFunction );
}

//////////////////////////////////////////////////////////////////////////
// `ShaderNetworkAlgo::resolveVStructs()` implementation
//////////////////////////////////////////////////////////////////////////

namespace
{

void resolveVStructsWalk( IECoreScene::ShaderNetwork *shaderNetwork, InternedString shaderHandle, unordered_set<InternedString> &visited )
{
	if( !visited.insert( shaderHandle ).second )
	{
		return;
	}

	// Resolve vstruct connections to the input shaders first. Conditionals for
	// vstructs on this shader might depend on them.
	for( const auto &connection : shaderNetwork->inputConnections( shaderHandle ) )
	{
		resolveVStructsWalk( shaderNetwork, connection.source.shader, visited );
	}

	// Now deal with vstructs on this shader.

	const IECoreScene::Shader *shader = shaderNetwork->getShader( shaderHandle );
	ConstShaderInfoPtr shaderInfo = g_shaderInfoCache.get( shader->getName() );
	if( !shaderInfo )
	{
		return;
	}

	// Iterating over copy of connections, because we'll mutate the range while iterating.

	ShaderPtr modifiedShader;
	const ShaderNetwork::ConnectionRange range = shaderNetwork->inputConnections( shaderHandle );
	const vector<ShaderNetwork::Connection> inputConnections( range.begin(), range.end() );
	for( const auto &connection : inputConnections )
	{
		auto destinationParameterInfo = shaderInfo->parameterInfo( connection.destination.name );
		if( !destinationParameterInfo || destinationParameterInfo->vStructMembers.empty() )
		{
			continue;
		}

		const Shader *sourceShader = shaderNetwork->getShader( connection.source.shader );
		ConstShaderInfoPtr sourceShaderInfo = g_shaderInfoCache.get( sourceShader->getName() );
		if( !sourceShaderInfo )
		{
			continue;
		}

		auto sourceParameterInfo = sourceShaderInfo->parameterInfo( connection.source.name );
		if( !sourceParameterInfo || sourceParameterInfo->vStructMembers.empty() )
		{
			continue;
		}

		for( const auto &[memberName, vStructMember] : destinationParameterInfo->vStructMembers )
		{
			const auto sourceMemberIt = sourceParameterInfo->vStructMembers.find( memberName );
			if( sourceMemberIt == sourceParameterInfo->vStructMembers.end() )
			{
				continue;
			}

			const IECoreRenderMan::ShaderNetworkAlgo::VStructAction action = sourceMemberIt->second.conditionalExpression.evaluate(
				// ParameterValueFunction
				[&] ( InternedString parameterName ) -> ConstDataPtr {
					if( auto d = sourceShader->parametersData()->member( parameterName ) )
					{
						return d;
					}
					// Fall back to default value.
					if( auto parameterInfo = sourceShaderInfo->parameterInfo( parameterName ) )
					{
						if( parameterInfo->defaultValue )
						{
							return parameterInfo->defaultValue;
						}
					}
					IECore::msg( IECore::Msg::Warning, "IECoreRenderMan", fmt::format( "Couldn't find default value for \"{}.{}\"", sourceShader->getName(), parameterName ) );
					return nullptr;
				},
				// IsConnectedFunction
				[&] ( InternedString parameterName ) -> bool {
					return shaderNetwork->input( { connection.source.shader, parameterName } );
				}
			);

			if( action.type == IECoreRenderMan::ShaderNetworkAlgo::VStructAction::Type::Connect )
			{
				shaderNetwork->addConnection(
					{ { connection.source.shader, sourceMemberIt->second.parameterName }, { shaderHandle, vStructMember.parameterName } }
				);
			}
			else if( action.type == IECoreRenderMan::ShaderNetworkAlgo::VStructAction::Type::Set )
			{
				auto destinationParameterInfo = shaderInfo->parameterInfo( vStructMember.parameterName );
				if( !destinationParameterInfo )
				{
					continue;
				}

				if( !modifiedShader )
				{
					modifiedShader = shader->copy();
				}
				switch( destinationParameterInfo->type )
				{
					case pxrcore::DataType::k_integer :
						modifiedShader->parameters()[vStructMember.parameterName] = new IntData( action.value );
						break;
					default :
						IECore::msg( IECore::Msg::Warning, "IECoreRenderMan", fmt::format( "Vstruct member \"{}.{}\" has unsupported value type", shader->getName(), vStructMember.parameterName.string() ) );
				}
			}
		}

		// Remove virtual connection.
		shaderNetwork->removeConnection( connection );
	}

	// Remove parameter values for vstructs, whether they are connected or not.
	// Keeping them would trigger warnings when we try to pass them to RenderMan,
	// because the virtual parameters don't actually exist.

	for( const auto &[parameterName, parameterValue] : shader->parameters() )
	{
		if( auto parameterInfo = shaderInfo->parameterInfo( parameterName ) )
		{
			if( parameterInfo->vStructMembers.size() )
			{
				if( !modifiedShader )
				{
					modifiedShader = shader->copy();
				}
				modifiedShader->parameters().erase( parameterName );
			}
		}
	}

	if( modifiedShader )
	{
		shaderNetwork->setShader( shaderHandle, std::move( modifiedShader ) );
	}

}

} // namespace

void IECoreRenderMan::ShaderNetworkAlgo::resolveVStructs( IECoreScene::ShaderNetwork *shaderNetwork )
{
	unordered_set<InternedString> visited;
	try
	{
		resolveVStructsWalk( shaderNetwork, shaderNetwork->getOutput().shader, visited );
	}
	catch( const std::exception &e )
	{
		IECore::msg( IECore::Msg::Warning, "IECoreRenderMan", e.what() );
	}

}
