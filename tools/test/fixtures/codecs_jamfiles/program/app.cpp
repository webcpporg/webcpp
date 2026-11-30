// Copyright (c) 2026 WebCpp.org
//
// Distributed under the Boost Software License, Version 1.0. (See
// accompanying file LICENSE_1_0.txt or copy at
// https://www.boost.org/LICENSE_1_0.txt)

// A program that names /webcpp/codecs//codecs alone: it encodes a digest as hex, in place and with
// no heap, and decodes the text back.

#include <webcpp/codecs.hpp>
#include <webcpp/codecs/hex.hpp>

#include <array>
#include <cstdint>
#include <cstdio>
#include <string_view>

int main() {
    namespace codecs = webcpp::codecs;
    namespace formats = webcpp::codecs::formats;
    // The first four bytes of SHA-256 of "abc".
    std::array<std::uint8_t, 4> const digest{0xba, 0x78, 0x16, 0xbf};
    auto const text = codecs::encode(formats::hex, digest);
    if (!text) {
        return 1;
    }
    std::string_view const view = text->view();
    std::printf("%.*s\n", static_cast<int>(view.size()), view.data());
    auto const back = codecs::decode<std::array<std::uint8_t, 4>>(formats::hex, view);
    if (back && *back == digest) {
        std::printf("round trip\n");
    }
    return 0;
}
