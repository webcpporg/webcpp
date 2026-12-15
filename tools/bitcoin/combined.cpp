// Copyright (c) 2026 WebCpp.org
//
// Distributed under the Boost Software License, Version 1.0. (See
// accompanying file LICENSE_1_0.txt or copy at
// https://www.boost.org/LICENSE_1_0.txt)

#include <webcpp/crypto/backends/bitcoin_crypto.hpp>
#include <webcpp/crypto/ciphers/aes.hpp>
#include <webcpp/crypto/unauthenticated_encryption/aes256_cbc_no_padding.hpp>
#include <webcpp/hash/accumulators/muhash3072.hpp>
#include <webcpp/hash/backends/bitcoin_crypto.hpp>

#ifdef WEBCPP_BITCOIN_KERNEL
#include <kernel/bitcoinkernel.h>
#endif

#include <array>
#include <cstdint>

int main() {
    namespace crypto = webcpp::crypto;
    namespace hash = webcpp::hash;
    using cbc = crypto::unauthenticated_encryption::aes256_cbc_no_padding;
    using aes = crypto::ciphers::aes256<crypto::backends::ctaes>;
    using frame_cipher =
        crypto::ciphers::combined_chacha20_poly1305<crypto::backends::bitcoin_crypto>;
    std::array<std::uint8_t, 32> key{}, digest{};
    std::array<std::uint8_t, 16> iv{}, input{}, block{}, frame{};
    std::array<std::uint8_t, 12> nonce{};
    auto accumulator = hash::accumulators::muhash3072::make();
    if (!accumulator ||
        !hash::digest_of<hash::digests::sha2_256, hash::backends::bitcoin_crypto>(digest, {}) ||
        digest.front() != 0xe3 || digest.back() != 0x55)
        return 1;
    // Exercise MuHash arithmetic even when the linker drops unused sections.
    auto const identity = accumulator->digest();
    accumulator->insert(input);
    if (accumulator->digest() == identity)
        return 1;
    accumulator->remove(input);
    if (accumulator->digest() != identity)
        return 1;
    auto cipher = aes::from_key(key);
    if (!cipher || !cbc::encrypt(key, iv, input, block) || !cipher->encrypt(input) ||
        input != block || !frame_cipher::seal(key, nonce, {}, frame) ||
        !frame_cipher::open(key, nonce, {}, frame))
        return 1;
#ifdef WEBCPP_BITCOIN_KERNEL
    auto* context = btck_context_create(nullptr);
    if (!context)
        return 1;
    btck_context_destroy(context);
#endif
    return 0;
}
