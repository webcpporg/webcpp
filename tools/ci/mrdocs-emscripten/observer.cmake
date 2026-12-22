# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

# Configured only for the pinned MrDocs source build, never for WebCPP.
if(NOT CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_SOURCE_DIR)
    return()
endif()

function(configure_observer)
    set(ast "${CMAKE_SOURCE_DIR}/src/mrdocs/AST")
    set(action "${ast}/ASTAction.cpp")
    file(SHA256 "${action}" original)
    if(NOT original STREQUAL "76b94d2281097a86a789593699aaa7cd853cd95fb0ab4611454dbc4786e0261a")
        message(FATAL_ERROR "Unexpected MrDocs AST action")
    endif()

    # TypeBuilder uses the two-argument specialization from ASTVisitor.
    # At -O1 this compiler otherwise emits only its three-argument sibling.
    set_property(SOURCE "${ast}/ASTVisitor.cpp" TARGET_DIRECTORY mrdocs-core
        APPEND PROPERTY COMPILE_OPTIONS -fno-inline-functions)
    target_include_directories(mrdocs-core PRIVATE "${ast}")
    if(NOT WEBCPP_PRESERVE_GUIDES)
        return()
    endif()

    # Leave the source archive intact. Retain all upstream notices in the
    # build-local translation unit and identify the modification there.
    file(READ "${action}" body)
    string(REPLACE "#include <clang/Frontend/CompilerInstance.h>"
        "#include <clang/AST/DeclCXX.h>\n#include <clang/Frontend/CompilerInstance.h>"
        body "${body}")
    string(REPLACE "    return std::make_unique<ASTVisitorConsumer>(" [=[    // WebCpp.org modification. Preserve the original semantics of deduction guides.
    struct Observer final : ASTVisitorConsumer
    {
        using ASTVisitorConsumer::ASTVisitorConsumer;

        void HandleCXXImplicitFunctionInstantiation(clang::FunctionDecl* decl) override
        {
            // The next deduction needs the original user-defined guide.
            if (!llvm::isa<clang::CXXDeductionGuideDecl>(decl))
                ASTVisitorConsumer::HandleCXXImplicitFunctionInstantiation(decl);
        }
    };
    return std::make_unique<Observer>(]=] body "${body}")
    set(derived "${CMAKE_BINARY_DIR}/guides.cpp")
    file(CONFIGURE OUTPUT "${derived}" CONTENT "${body}" @ONLY)
    get_target_property(sources mrdocs-core SOURCES)
    list(REMOVE_ITEM sources "${action}")
    list(APPEND sources "${derived}")
    set_property(TARGET mrdocs-core PROPERTY SOURCES "${sources}")
endfunction()

cmake_language(DEFER CALL configure_observer)
