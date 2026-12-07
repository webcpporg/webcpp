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
#include <cstdlib>
#include <string_view>
#include <vector>

namespace test = webcpp::test;
namespace crypto = webcpp::crypto;
using poly1305 = crypto::authenticators::poly1305<crypto::backends::sodium>;
constexpr std::size_t samples = 2'000'000;
using key_type = std::array<std::uint8_t, 32>;
key_type zero{};
key_type prepared{};
key_type independent{};
std::array<std::uint8_t, 64> message{};
std::array<std::uint8_t, 16> tag{};

struct input_batch {
    std::vector<key_type> keys;
    std::vector<int> classes;
};

std::uint64_t digest_input(std::uint64_t digest, int which, key_type const& key) {
    digest = (digest ^ static_cast<unsigned>(which)) * 1099511628211ULL;
    for (auto byte : key) {
        digest = (digest ^ byte) * 1099511628211ULL;
    }
    return digest;
}

// Both schemes keep the same complete input batch. The streaming measurement still
// uses the original harness and preparation; it does not read this batch while timing.
// Exact comparison against a second streaming preparation verifies every class and key.
template <bool Control, bool Invert>
input_batch prepare_batch(char const* scheme, char const* mode, std::uint64_t seed) {
    input_batch inputs{std::vector<key_type>(samples), std::vector<int>(samples)};
    std::mt19937_64 generator(seed);
    for (std::size_t index = 0; index < samples; ++index) {
        int const which = static_cast<int>(generator() & 1U);
        inputs.classes[index] = which;
        test::choose<Control>(Invert ? (which ^ 1) : which, generator, zero, inputs.keys[index]);
    }

    std::mt19937_64 reference_generator(seed);
    key_type reference{};
    std::uint64_t stored_digest = 14695981039346656037ULL;
    std::uint64_t streaming_digest = stored_digest;
    std::array<std::size_t, 2> counts{};
    for (std::size_t index = 0; index < samples; ++index) {
        int const which = static_cast<int>(reference_generator() & 1U);
        test::choose<Control>(Invert ? (which ^ 1) : which, reference_generator, zero, reference);
        if (which != inputs.classes[index] || reference != inputs.keys[index]) {
            std::fprintf(stderr, "Input sequence differs at sample %zu\n", index);
            std::exit(1);
        }
        ++counts[static_cast<std::size_t>(which)];
        stored_digest = digest_input(stored_digest, inputs.classes[index], inputs.keys[index]);
        streaming_digest = digest_input(streaming_digest, which, reference);
        if (index < 256) {
            auto expected = poly1305::authenticate(inputs.keys[index], message);
            if (!expected ||
                crypto_onetimeauth_poly1305(tag.data(), message.data(), message.size(),
                                            inputs.keys[index].data()) != 0 ||
                !std::equal(tag.begin(), tag.end(), expected->data())) {
                std::fprintf(stderr, "Prepared input correctness failed at sample %zu\n", index);
                std::exit(1);
            }
        }
    }
    std::printf(
        "probe sequence scheme=%s mode=%s seed=%llu samples=%zu key_bytes=%zu class0_n=%zu "
        "class1_n=%zu stored_digest=%016llx streaming_digest=%016llx exact_match=true "
        "correctness_inputs=256\n",
        scheme, mode, static_cast<unsigned long long>(seed), samples,
        inputs.keys.size() * sizeof(key_type), counts[0], counts[1],
        static_cast<unsigned long long>(stored_digest),
        static_cast<unsigned long long>(streaming_digest));
    std::fflush(stdout);
    return inputs;
}

// No generator, class read, blend or key copy occurs in this loop. The key address
// depends only on the public sample index. Classes are read by largest_t afterwards.
template <class Run>
[[gnu::noinline]] test::t_statistic measure_pregenerated(input_batch const& inputs, Run&& run) {
    std::vector<double> timings;
    timings.reserve(samples);
    for (std::size_t index = 0; index < samples; ++index) {
        auto const& key = inputs.keys[index];
        test::serialise();
        auto const start = std::chrono::steady_clock::now();
        test::serialise();
        run(key);
        test::serialise();
        auto const end = std::chrono::steady_clock::now();
        timings.push_back(std::chrono::duration<double, std::nano>(end - start).count());
    }
    return test::largest_t(timings, inputs.classes);
}

// Each mode is selected before timing. Both seeds are reported unconditionally.
template <bool Control, bool Invert, class Run>
void probe(char const* scheme, char const* name, Run&& run) {
    for (std::uint64_t seed : {20261011ULL, 20261012ULL}) {
        auto const inputs = prepare_batch<Control, Invert>(scheme, name, seed);
        auto result = std::string_view(scheme) == "streaming"
                          ? test::measure(
                                seed, samples,
                                [](int which, auto& generator) {
                                    test::choose<Control>(Invert ? (which ^ 1) : which, generator,
                                                          zero, prepared);
                                },
                                [&] { run(prepared); })
                          : measure_pregenerated(inputs, run);
        std::printf(
            "probe mode=%s seed=%llu samples=%zu t=%.4f crop=%d limit_ns=%.2f class0_n=%zu "
            "class0_mean_ns=%.6f class1_n=%zu class1_mean_ns=%.6f key_offset=0x%03x "
            "message_offset=0x%03x scheme=%s key_stride=%zu\n",
            name, static_cast<unsigned long long>(seed), samples, result.t, result.crop,
            result.limit_ns, result.classes[0].count, result.classes[0].mean_ns,
            result.classes[1].count, result.classes[1].mean_ns,
            static_cast<unsigned>(
                reinterpret_cast<std::uintptr_t>(std::string_view(scheme) == "streaming"
                                                     ? prepared.data()
                                                     : inputs.keys.front().data()) &
                0xfff),
            static_cast<unsigned>(reinterpret_cast<std::uintptr_t>(message.data()) & 0xfff), scheme,
            std::string_view(scheme) == "streaming" ? 0 : sizeof(key_type));
        std::fflush(stdout);
    }
}

int main(int argc, char** argv) {
    if (argc != 3 ||
        (std::string_view(argv[1]) != "streaming" && std::string_view(argv[1]) != "pregenerated")) {
        std::fprintf(stderr,
                     "Usage: poly1305_probe {streaming|pregenerated} "
                     "{webcpp|aa|fixed|empty|direct|inverted|planted}\n");
        return 2;
    }
    char const* scheme = argv[1];
    std::string_view mode(argv[2]);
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
        probe<false, false>(scheme, "webcpp", [](key_type const& key) {
            static_cast<void>(poly1305::authenticate(key, message));
        });
    } else if (mode == "aa") {
        probe<true, false>(scheme, "aa", [](key_type const& key) {
            static_cast<void>(poly1305::authenticate(key, message));
        });
    } else if (mode == "fixed") {
        probe<false, false>(scheme, "fixed", [](key_type const&) {
            static_cast<void>(poly1305::authenticate(independent, message));
        });
    } else if (mode == "empty") {
        probe<false, false>(scheme, "empty", [](key_type const&) {});
    } else if (mode == "direct") {
        probe<false, false>(scheme, "direct", [](key_type const& key) {
            crypto_onetimeauth_poly1305(tag.data(), message.data(), message.size(), key.data());
        });
    } else if (mode == "planted") {
        probe<false, false>(scheme, "planted", [](key_type const& key) {
            for (int scan = 0; scan < 16; ++scan) {
                for (auto const& byte : key) {
                    if (static_cast<std::uint8_t const volatile&>(byte) != 0) {
                        break;
                    }
                }
            }
        });
    } else if (mode == "inverted") {
        probe<false, true>(scheme, "inverted", [](key_type const& key) {
            static_cast<void>(poly1305::authenticate(key, message));
        });
    } else {
        return 2;
    }
}
