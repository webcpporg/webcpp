#!/usr/bin/env bash
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

# Build a job-local Emscripten reference tool on Ubuntu 24.04 x86-64.
# Usage: bash tools/ci/mrdocs-emscripten/build.sh "$RUNNER_TEMP/mrdocs-emscripten"
set -euo pipefail
if [[ $# != 1 || $1 != /* || -e $1 || -L $1 ]]; then
    echo 'Specify a fresh absolute installation directory.' >&2
    exit 2
fi
test "$(uname -sm)" = "Linux x86_64"
test "$(id -u)" != 0
dest=$1
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
ci=$(dirname "$here")
cd "$here"
sha256sum -c <<'PINS'
f7161ef446665b405d0f272d6a57dbec59a15ef1c69b7773f61355cf5cca11e6  sources.tsv
bb4934ad9c4d0c7f726e30ff5fce9e445ab05176717e4144cc37292b03d303f8  ubuntu.tsv
dacd81d24d47a676df6a741384fbe972564630403fd9a67f09c6b6ff790af39d  llvm-23.1.8.tsv
80e77cfd1e1e291389e535c168f74f1ecf481b63e981fb254a04f43d2f740f55  observer.cmake
d5601497fd151e50a2132a9d285e8ec144d6d44adcedc49f2128c8a9437a67cd  launch.sh
PINS

# Keep every build product outside the checkout. Only the final installation
# survives this command. The existing prepared MrDocs archive remains intact.
tmp=$(mktemp -d "$(dirname "$dest")/mrdocs-build.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp"/{archives,work,prefix,sdk}
for table in sources.tsv ubuntu.tsv llvm-23.1.8.tsv; do
    while IFS=$'\t' read -r digest size name url; do
        [[ "$name" == "${name##*/}" && "$url" == https://* ]]
        echo "Fetching $name"
        bash "$ci/download.sh" "$url" "$digest" "$tmp/archives/$name"
        test "$(stat -c %s "$tmp/archives/$name")" = "$size"
    done < "$table"
done

# environment.py verifies the repository's native image recipe and can pull
# its immutable digest. Docker can print pull progress before the last line.
image=$(python3 -IB "$ci/environment.py" native | tail -n 1)
test "$image" = ghcr.io/webcpporg/ci-environment@sha256:3a02e2fd0e6413ca1803cea4a8ac17b57a3aa70f864e54ef478fe5683983a59a
cpus=$(nproc)
if (( cpus > 3 )); then cpus=3; fi
docker run --pull=never --platform=linux/amd64 --network=none --rm --read-only \
    --cpus="$cpus" --memory=6g --pids-limit=256 --ulimit stack=33554432:33554432 \
    --user "$(id -u):$(id -g)" --cap-drop=ALL --security-opt no-new-privileges \
    --env HOME=/work/home --env TMPDIR=/work/tmp --env PYTHONDONTWRITEBYTECODE=1 \
    --mount "type=bind,source=$tmp/sdk,target=/sdk" \
    --mount "type=bind,source=$tmp/prefix,target=/prefix" \
    --mount "type=bind,source=$tmp/archives,target=/archives,readonly" \
    --mount "type=bind,source=$here,target=/control,readonly" \
    --mount "type=bind,source=$here/observer.cmake,target=/observer.cmake,readonly" \
    --mount "type=bind,source=$tmp/work,target=/work" --workdir /work \
    --entrypoint /bin/bash "$image" /control/compile.sh

# Check the host loader after leaving the development environment.
"$tmp/work/runtime/bin/mrdocs" --version | grep -F 'Built with LLVM 23.1.8'
mv -T "$tmp/work/runtime" "$dest"
echo "Emscripten reference tool installed in $dest"
