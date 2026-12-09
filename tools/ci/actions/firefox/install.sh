#!/usr/bin/env bash
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

# The step of tools/ci/actions/firefox: the Firefox build that Playwright pins, in .local/firefox,
# and FIREFOX given to the job's later steps, the Firefox that a driven test runs when its driver
# opens its pages in Firefox too (crypto's lane browser), on Linux, X64 and ARM64.
#
# Usage, from the superproject's root, with the variables a runner sets (RUNNER_OS, RUNNER_ARCH,
# RUNNER_TEMP, GITHUB_ENV): install.sh
#
# Playwright drives only its own Firefox builds, patched for its protocol, each pinned by a
# Playwright version: playwright below is the version the lane's package-lock.json pins
# (tools/ci/matrix_test.py checks it), and revision the Firefox build its browsers.json names. Each
# URL is the one Playwright's own installer downloads from its CDN. Playwright publishes no
# SHA-256 of its archives: each digest below is the one of the archive downloaded twice.
set -euo pipefail

# The Ubuntu 24.04 packages of the libraries Firefox 1511 loads: each library ldd finds missing
# in a plain ubuntu:24.04, by its package. The lane's Firefox drives ran in that image with these
# alone (Task 12 fix round 2). Playwright's own installer of dependencies never runs: its list
# moves with it.
packages="libasound2t64 libatk1.0-0t64 libcairo-gobject2 libcairo2 libdbus-1-3 libfontconfig1 libfreetype6 libgdk-pixbuf-2.0-0 libglib2.0-0t64 libgtk-3-0t64 libpango-1.0-0 libpangocairo-1.0-0 libx11-6 libx11-xcb1 libxcb-shm0 libxcb1 libxcomposite1 libxcursor1 libxdamage1 libxext6 libxfixes3 libxi6 libxrandr2 libxrender1"

playwright=1.59.0
revision=1511
base="https://cdn.playwright.dev/dbazure/download/playwright/builds/firefox/${revision}"
case "${RUNNER_OS-}-${RUNNER_ARCH-}" in
    Linux-X64)
        asset=firefox-ubuntu-24.04.zip
        sha256=525d33daba755317d75b9fad1cfadce78336ef40f1225440493cc4045023c2e6
        ;;
    Linux-ARM64)
        asset=firefox-ubuntu-24.04-arm64.zip
        sha256=6ffef33c2b6abd7454d33b7ad120433019cd83887f57f43d8c88998c118a8d90
        ;;
    *)
        printf 'install.sh: no Firefox %s of Playwright %s is pinned for %s on %s: the action ' \
            "${revision}" "${playwright}" "${RUNNER_OS-}" "${RUNNER_ARCH-}" >&2
        printf 'runs on Linux, on X64 and ARM64\n' >&2
        exit 1
        ;;
esac

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
"${here}/../../download.sh" "${base}/${asset}" "${sha256}" "${RUNNER_TEMP}/${asset}"
rm -rf .local/firefox
mkdir -p .local/firefox
unzip -q "${RUNNER_TEMP}/${asset}" -d .local/firefox
rm "${RUNNER_TEMP}/${asset}"
program="$(cd .local/firefox && pwd -P)/firefox/firefox"
[ -x "${program}" ] || {
    printf 'install.sh: %s holds no firefox/firefox\n' "${asset}" >&2
    rm -rf .local/firefox
    exit 1
}
# A mirror's transient error is retried, and an index that cannot be fetched fails the step.
sudo apt-get -o Acquire::Retries=5 -o APT::Update::Error-Mode=any update
# shellcheck disable=SC2086 # one word per package
sudo apt-get -o Acquire::Retries=5 install -y --no-install-recommends ${packages}
printf 'FIREFOX=%s\n' "${program}" >> "${GITHUB_ENV}"
printf 'install.sh: Firefox %s of Playwright %s, FIREFOX=%s\n' "${revision}" "${playwright}" \
    "${program}"
