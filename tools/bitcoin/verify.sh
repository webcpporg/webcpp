#!/usr/bin/env bash
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

# Run from the superproject root on macOS or Linux. Optionally supply the
# absolute path to the static kernel from a second, matching CMake build.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

expect_failure() {
    local message=$1
    shift
    if "$@" >"$work/diagnostic" 2>&1; then
        printf 'Unexpected success in %s\n' "$*" >&2
        exit 1
    fi
    grep -Fq "$message" "$work/diagnostic" || { cat "$work/diagnostic" >&2; exit 1; }
}

check_binary() {
    local binary=$1
    "$binary"
    nm -g "$binary" >"$work/symbols"
    test "$(grep -c ' T .*SHA256AutoDetect' "$work/symbols")" = 1
}

build() {
    local profile=$1
    shift
    b2 -a -j4 --build-dir="$work/$profile" "$@" tools/bitcoin//combined tools/bitcoin//minimal \
        >"$work/log" 2>&1 || { cat "$work/log" >&2; exit 1; }
    if grep -i 'duplicate symbol' "$work/log"; then exit 1; fi
    check_binary "$(find "$work/$profile" -type f -name combined -print -quit)"
    test "$(grep -c ' T _\{0,1\}AES256_init$' "$work/symbols")" = 1
    if [[ $profile == kernel ]]; then
        grep -q ' T _\{0,1\}btck_context_create$' "$work/symbols"
    else
        if grep -q btck_context_create "$work/symbols"; then exit 1; fi
        check_binary "$(find "$work/$profile" -type f -name minimal -print -quit)"
        test "$(grep -c 'webcpp_hash_btc_v1_' "$work/symbols")" = 1
        grep -q webcpp_hash_btc_v1_sha256 "$work/symbols"
        if grep -q AES256_init "$work/symbols"; then exit 1; fi
    fi
}

build standalone
for library in hash crypto; do
    expect_failure "/webcpp/$library//bitcoin_crypto" b2 --build-dir="$work/standalone" \
        "tools/bitcoin//missing-$library"
done
for library in HASH CRYPTO; do
    for field in COMMIT CONFIGURATION; do
        expect_failure 'badprobe' b2 --build-dir="$work/standalone" -j4 \
            "tools/bitcoin//reject-$library-$field"
    done
done
expect_failure 'WEBCPP_BITCOIN_KERNEL' b2 webcpp-bitcoin-owner=kernel tools/bitcoin//combined
if [[ $# -gt 0 ]]; then
    expect_failure 'webcpp-bitcoin-owner=kernel' b2 "-sWEBCPP_BITCOIN_KERNEL=$1" tools/bitcoin//combined
    build kernel webcpp-bitcoin-owner=kernel "-sWEBCPP_BITCOIN_KERNEL=$1"
fi
printf 'Bitcoin provider link checks passed.\n'
