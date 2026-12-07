// Copyright (c) 2026 WebCpp.org
//
// Distributed under the Boost Software License, Version 1.0. (See
// accompanying file LICENSE_1_0.txt or copy at
// https://www.boost.org/LICENSE_1_0.txt)

// Diagnostic probe only. This file is not part of the repository's test verdict.
#include "dudect.hpp"

#include <webcpp/crypto/authenticators/poly1305.hpp>
#include <webcpp/crypto/backends/sodium.hpp>

#include <sodium/crypto_onetimeauth_poly1305.h>

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <string_view>

namespace test = webcpp::test;
namespace crypto = webcpp::crypto;
using poly1305 = crypto::authenticators::poly1305<crypto::backends::sodium>;
constexpr std::size_t samples = 2'000'000;
std::array<std::uint8_t, 32> zero{};
std::array<std::uint8_t, 32> prepared{};
std::array<std::uint8_t, 32> independent{};
std::array<std::uint8_t, 64> message{};
std::array<std::uint8_t, 16> tag{};

// Each mode is selected before timing. Both seeds are reported unconditionally.
template <bool Control, bool Invert, class Run>
void probe(char const* name, Run&& run) {
    for (std::uint64_t seed : {20261011ULL, 20261012ULL}) {
        auto result = test::measure(
            seed, samples,
            [](int which, auto& generator) {
                test::choose<Control>(Invert ? (which ^ 1) : which, generator, zero, prepared);
            },
            run);
        std::printf(
            "probe mode=%s seed=%llu samples=%zu t=%.4f crop=%d limit_ns=%.2f class0_n=%zu "
            "class0_mean_ns=%.6f class1_n=%zu class1_mean_ns=%.6f key_offset=0x%03x "
            "message_offset=0x%03x\n",
            name, static_cast<unsigned long long>(seed), samples, result.t, result.crop,
            result.limit_ns, result.classes[0].count, result.classes[0].mean_ns,
            result.classes[1].count, result.classes[1].mean_ns,
            static_cast<unsigned>(reinterpret_cast<std::uintptr_t>(prepared.data()) & 0xfff),
            static_cast<unsigned>(reinterpret_cast<std::uintptr_t>(message.data()) & 0xfff));
        std::fflush(stdout);
    }
}

int main(int argc, char** argv) {
    if (argc != 2) {
        std::fprintf(stderr,
                     "Usage: poly1305_probe {webcpp|aa|fixed|empty|direct|inverted|planted}\n");
        return 2;
    }
    std::string_view mode(argv[1]);
    message.fill(0x17);
    independent.fill(0x42);
    auto initial = poly1305::authenticate(independent, message);
    if (!initial || !test::report_data_independent_timing()) {
        return 1;
    }
    std::mt19937_64 correctness_generator(20261207);
    for (int trial = 0; trial < 256; ++trial) {
        test::choose(trial & 1, correctness_generator, zero, prepared);
        auto expected = poly1305::authenticate(prepared, message);
        if (!expected ||
            crypto_onetimeauth_poly1305(tag.data(), message.data(), message.size(),
                                        prepared.data()) != 0 ||
            !std::equal(tag.begin(), tag.end(), expected->data())) {
            std::fprintf(stderr, "Wrapper/direct agreement failed at trial %d\n", trial);
            return 1;
        }
    }
    std::puts("probe correctness: wrapper/direct agree on 256 prepared keys");
    test::report_machine();
    if (mode == "webcpp") {
        probe<false, false>("webcpp",
                            [] { static_cast<void>(poly1305::authenticate(prepared, message)); });
    } else if (mode == "aa") {
        probe<true, false>("aa",
                           [] { static_cast<void>(poly1305::authenticate(prepared, message)); });
    } else if (mode == "fixed") {
        probe<false, false>(
            "fixed", [] { static_cast<void>(poly1305::authenticate(independent, message)); });
    } else if (mode == "empty") {
        probe<false, false>("empty", [] {});
    } else if (mode == "direct") {
        probe<false, false>("direct", [] {
            crypto_onetimeauth_poly1305(tag.data(), message.data(), message.size(),
                                        prepared.data());
        });
    } else if (mode == "planted") {
        probe<false, false>("planted", [] {
            for (int scan = 0; scan < 16; ++scan) {
                for (auto const& byte : prepared) {
                    if (static_cast<std::uint8_t const volatile&>(byte) != 0) {
                        break;
                    }
                }
            }
        });
    } else if (mode == "inverted") {
        probe<false, true>("inverted",
                           [] { static_cast<void>(poly1305::authenticate(prepared, message)); });
    } else {
        return 2;
    }
}
