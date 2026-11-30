// Copyright (c) 2026 WebCpp.org
//
// Distributed under the Boost Software License, Version 1.0. (See
// accompanying file LICENSE_1_0.txt or copy at
// https://www.boost.org/LICENSE_1_0.txt)

// A program that names /webcpp/codecs//percent: it percent-encodes a path segment with the
// characters of a URL's pchar and decodes it back, over Boost.URL.

#include <webcpp/codecs.hpp>
#include <webcpp/codecs/percent.hpp>

#include <boost/url/rfc/pchars.hpp>

#include <cstdio>
#include <string>
#include <string_view>

int main() {
    namespace codecs = webcpp::codecs;
    namespace formats = webcpp::codecs::formats;
    auto const segment = formats::percent(boost::urls::pchars);
    std::string_view const name = "a b/c";
    auto const text = codecs::encode(segment, name);
    if (!text) {
        return 1;
    }
    std::printf("%s\n", std::string{text->begin(), text->end()}.c_str());
    auto const back = codecs::decode(segment, std::string_view{text->data(), text->size()});
    if (back && std::string{back->begin(), back->end()} == name) {
        std::printf("round trip\n");
    }
    return 0;
}
