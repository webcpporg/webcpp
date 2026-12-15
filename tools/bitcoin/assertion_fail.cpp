// Copyright (c) 2026 WebCpp.org
//
// Distributed under the Boost Software License, Version 1.0. (See
// accompanying file LICENSE_1_0.txt or copy at
// https://www.boost.org/LICENSE_1_0.txt)

// Core's standalone crypto archive leaves this hook to the application.
// GCC keeps the reference in unoptimized MuHash code. The kernel supplies
// its own implementation, so only the standalone archive builds this file.
#include <util/check.h>

#include <cstdio>
#include <cstdlib>
#include <source_location>
#include <string_view>

void assertion_fail(std::source_location const& location, std::string_view assertion) {
    (void)std::fprintf(stderr, "%s:%u: Bitcoin Core assertion failed: ", location.file_name(),
                       static_cast<unsigned>(location.line()));
    (void)std::fwrite(assertion.data(), 1, assertion.size(), stderr);
    (void)std::fputc('\n', stderr);
    std::abort();
}
