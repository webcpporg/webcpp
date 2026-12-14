// Copyright (c) 2026 WebCpp.org
//
// Distributed under the Boost Software License, Version 1.0. (See
// accompanying file LICENSE_1_0.txt or copy at
// https://www.boost.org/LICENSE_1_0.txt)

// Core checks this in util/check.h. B2 supplies -DNDEBUG after the user flags
// in release builds. A forced include runs after both groups of options.
#undef NDEBUG
