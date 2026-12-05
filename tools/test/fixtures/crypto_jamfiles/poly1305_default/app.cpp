// Copyright (c) 2026 WebCpp.org
//
// Distributed under the Boost Software License, Version 1.0. (See
// accompanying file LICENSE_1_0.txt or copy at
// https://www.boost.org/LICENSE_1_0.txt)

// Authenticates RFC 8439's Poly1305 example (section 2.5.2) on the default backend, checks the tag
// against the RFC's, verifies it, refuses it with one bit flipped, and prints the backend that
// ran. The key is the RFC's: a real program derives a fresh key for every message, since a
// Poly1305 key authenticates one message alone.
#include <webcpp/crypto/authenticators/poly1305.hpp>

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <string_view>

int main() {
    using authenticator = webcpp::crypto::authenticators::poly1305<>;
    std::array<std::uint8_t, 32> const key{
        0x85, 0xd6, 0xbe, 0x78, 0x57, 0x55, 0x6d, 0x33, 0x7f, 0x44, 0x52,
        0xfe, 0x42, 0xd5, 0x06, 0xa8, 0x01, 0x03, 0x80, 0x8a, 0xfb, 0x0d,
        0xb2, 0xfd, 0x4a, 0xbf, 0xf6, 0xaf, 0x41, 0x49, 0xf5, 0x1b,
    };
    constexpr std::string_view forum = "Cryptographic Forum Research Group";
    std::array<std::uint8_t, forum.size()> message{};
    std::ranges::copy(forum, message.begin());
    std::array<std::uint8_t, 16> const expected{
        0xa8, 0x06, 0x1d, 0xc1, 0x30, 0x51, 0x36, 0xc6,
        0xc2, 0x2b, 0x8b, 0xaf, 0x0c, 0x01, 0x27, 0xa9,
    };
    auto const tag = authenticator::authenticate(key, message);
    bool ok = false;
    if (tag && std::ranges::equal(*tag, expected) && authenticator::verify(key, message, *tag)) {
        auto forged = expected;
        forged[0] ^= 1U;
        ok = !authenticator::verify(key, message, forged);
    }
    auto const name = authenticator::backend_type::name;
    std::printf("poly1305 %s backend=%.*s\n", ok ? "ok" : "FAILED", static_cast<int>(name.size()),
                name.data());
    return ok ? 0 : 1;
}
