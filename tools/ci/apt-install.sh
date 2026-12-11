#!/usr/bin/env bash
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

# Installs Ubuntu's packages on a GitHub runner, for library.yml and the actions of tools/ci/actions.
#
# Usage: tools/ci/apt-install.sh <package>...
# WEBCPP_APT_SOURCES names the directory of apt's source lists, for the tests; by default the system's.
# A mirror's transient error is retried, and an index that cannot be fetched fails the update rather
# than leave partial lists. The runner's image also lists Microsoft's repository, of which webcpp
# installs nothing; on 2026-12-11 it answered 403 Forbidden, which failed every job's update, so it
# is taken out of the runner's sources first.
set -euo pipefail
[ "$#" -gt 0 ] || { printf 'apt-install.sh: no package given\n' >&2; exit 2; }
for list in "${WEBCPP_APT_SOURCES:-/etc/apt/sources.list.d}"/*; do
    if [ -f "${list}" ] && grep -q 'packages\.microsoft\.com' "${list}"; then
        sudo rm -f "${list}"
    fi
done
sudo apt-get -o Acquire::Retries=5 -o APT::Update::Error-Mode=any update
sudo apt-get -o Acquire::Retries=5 install --yes --no-install-recommends "$@"
