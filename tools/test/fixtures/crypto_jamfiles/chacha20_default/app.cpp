// Copyright (c) 2026 WebCpp.org
//
// Distributed under the Boost Software License, Version 1.0. (See
// accompanying file LICENSE_1_0.txt or copy at
// https://www.boost.org/LICENSE_1_0.txt)

// Encrypts RFC 8439's ChaCha20 example (section 2.4.2) on the default backend, checks the
// ciphertext's first and last bytes against the RFC's, decrypts it again, and prints the backend
// that ran. The key and nonce are the RFC's: a real program draws its key from random_device and
// never reuses a nonce under it, and authenticates the nonce and the ciphertext itself, as NIP-44
// does, since ChaCha20 alone authenticates nothing.
#include <webcpp/crypto/ciphers/chacha20.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <string_view>

int main() {
    using cipher = webcpp::crypto::ciphers::chacha20<>;
    // The key 0x00, 0x01, ..., 0x1f.
    std::array<std::uint8_t, 32> key{};
    for (std::size_t index = 0; index < key.size(); ++index) {
        key[index] = static_cast<std::uint8_t>(index);
    }
    std::array<std::uint8_t, 12> const nonce{0, 0, 0, 0, 0, 0, 0, 0x4a, 0, 0, 0, 0};
    constexpr std::string_view sunscreen =
        "Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the "
        "future, sunscreen would be it.";
    std::array<std::uint8_t, sunscreen.size()> plaintext{};
    std::ranges::copy(sunscreen, plaintext.begin());
    auto data = plaintext;
    std::array<std::uint8_t, 8> const expected_head{0x6e, 0x2e, 0x35, 0x9a, 0x25, 0x68, 0xf9, 0x80};
    std::array<std::uint8_t, 4> const expected_tail{0xf2, 0x78, 0x5e, 0x42};
    auto made = cipher::from_key(key);
    bool ok = false;
    if (made && made->apply_keystream(nonce, data, 1)) {
        ok = std::equal(expected_head.begin(), expected_head.end(), data.begin()) &&
             std::equal(expected_tail.begin(), expected_tail.end(), data.end() - 6) &&
             made->apply_keystream(nonce, data, 1) && data == plaintext;
    }
    auto const name = cipher::backend_type::name;
    std::printf("chacha20 %s backend=%.*s\n", ok ? "ok" : "FAILED", static_cast<int>(name.size()),
                name.data());
    return ok ? 0 : 1;
}
