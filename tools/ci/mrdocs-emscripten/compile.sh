#!/usr/bin/env bash
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

# Run only in the network-disabled native image, with scratch mounts from build.sh.
set -euC -o pipefail
test "$PWD" = /work
test "$(ulimit -s)" = 32768
test "$(id -u)" != 0
unset CPATH CPLUS_INCLUDE_PATH C_INCLUDE_PATH CMAKE_PREFIX_PATH CFLAGS CXXFLAGS LDFLAGS
mkdir home tmp ubuntu shims /sdk/ninja
ln -s /usr/bin/clang++-18 shims/clang++
for table in sources.tsv ubuntu.tsv llvm-23.1.8.tsv; do
    while IFS=$'\t' read -r digest size name url; do
        archive=/archives/$name
        test "$(stat -c %s "$archive")" = "$size"
        printf '%s  %s\n' "$digest" "$archive" | sha256sum -c -
        if [[ "$table" != sources.tsv ]]; then
            test "${url##*/}" = "$name"
            # Keep the GNU C++ ABI. Only the parser needs the libc++ headers.
            if [[ "$name" == libc++abi-23-dev_* ]]; then continue; fi
            root=/prefix
            if [[ "$table" == ubuntu.tsv ]]; then root=/work/ubuntu; fi
            dpkg-deb -x "$archive" "$root"
        fi
    done < "/control/$table"
done

python3 -IBWerror - <<'PY'
from pathlib import Path
from zipfile import ZipFile

with ZipFile("/archives/ninja-linux.zip") as tool:
    binary = Path("/sdk/ninja/ninja")
    binary.write_bytes(tool.read("ninja"))
    binary.chmod(0o755)
PY
llvm=/prefix/usr/lib/llvm-23
export LD_LIBRARY_PATH=/prefix/usr/lib/x86_64-linux-gnu
export PATH=/work/shims:/sdk/ninja:/usr/bin:/bin CC="$llvm/bin/clang" CXX="$llvm/bin/clang++"
test "$("$llvm/bin/llvm-config" --version)" = 23.1.8
test "$("$llvm/bin/llvm-config" --has-rtti)" = YES
test -f "$llvm/include/c++/v1/vector"
test ! -e "$llvm/include/cxxabi.h"
printf '#include <exception>\n#include <cxxabi.h>\n' |
    "$CXX" -x c++ -std=c++23 -isystem "$llvm/include" -fsyntax-only -

# The development packages expect adjacent runtime files from the same Ubuntu snapshot.
lib=/work/ubuntu/usr/lib/x86_64-linux-gnu
for link in "$lib"/*.so; do
    if test -L "$link" && test ! -e "$link"; then
        name=$(readlink "$link")
        if [[ $name != */* ]] && test -f "/usr/lib/x86_64-linux-gnu/$name"; then
            ln -s "/usr/lib/x86_64-linux-gnu/$name" "$lib/$name"
        fi
    fi
done
export CMAKE_PREFIX_PATH="/work/ubuntu/usr:$llvm:/prefix/usr"
for name in source lua jerryscript; do
    archive=/archives/$name.tar.gz
    mkdir "$name"
    tar -xzf "$archive" --strip-components=1 -C "$name"
done
for dep in lua jerryscript; do
    cp -Rp "source/utils/bootstrap/patches/$dep/." "$dep/"
    python3 -IBWerror - "$dep" > "$dep-options.txt" <<'PY'
import json
from pathlib import Path
import sys

recipe = Path("source/utils/bootstrap/recipes") / (sys.argv[1] + ".json")
for option in json.loads(recipe.read_text())["build"][0]["options"]:
    print(option)
PY
    mapfile -t flags < "$dep-options.txt"
    cmake -S "$dep" -B "build-$dep" -GNinja -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX=/work/deps -DCMAKE_EXE_LINKER_FLAGS="-fuse-ld=bfd" "${flags[@]}"
    cmake --build "build-$dep" --target install -j3
done

# Configure the original action and the corrected one in the same directory.
# Verify both complete command lists. Compile only the corrected version.
for preserve in OFF ON; do
    cmake -S source -B tool -GNinja -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_CXX_FLAGS_RELEASE="-O1 -UNDEBUG" -DCMAKE_EXE_LINKER_FLAGS="-fuse-ld=bfd" \
        -DLLVM_ROOT="$llvm" -DCLANG_RESOURCE_DIR="$llvm/lib/clang/23" \
        -DCMAKE_PREFIX_PATH=/work/deps -DCMAKE_INSTALL_PREFIX=/work/local \
        -DMRDOCS_BUILD_EXAMPLES=OFF -DMRDOCS_REQUIRE_GIT=OFF -DMRDOCS_PACKAGE=OFF \
        -DMRDOCS_BUILD_TESTS=OFF -DMRDOCS_BUNDLE_DEPENDENCIES=OFF \
        -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DCMAKE_PROJECT_INCLUDE=/observer.cmake \
        -DWEBCPP_PRESERVE_GUIDES="$preserve"
    if [[ "$preserve" == OFF ]]; then
        digest=7afab301cc899e51f993168bfca9c166a4c2721ba9f8b9301e88051d1edeff20
    else
        digest=9526f7eacd92555b1554a9a6047c68f786f2a2615053d65184616fb6104175ca
    fi
    printf '%s  tool/compile_commands.json\n' "$digest" | sha256sum -c -
done
sha256sum -c <<'PINS'
8669f6edcbcd34e3b51be444c1acb8080f41cf6a526e2fe6ce2a2baf090f0bf3  tool/guides.cpp
54e51b11126d501989ae7af676af5100795161aba2d75d8c7517efe8158ba81b  /prefix/usr/lib/llvm-23/bin/clang
PINS
cmake --build tool --target mrdocs -j3
cmake --install tool --prefix /work/candidate

# Expose the installed executable with a private loader path and support files.
mkdir runtime runtime/bin runtime/lib
mv candidate/share runtime/share
mv candidate/bin/mrdocs runtime/bin/mrdocs.bin
install -m 755 /control/launch.sh runtime/bin/mrdocs
install -m 644 "$LD_LIBRARY_PATH"/{libLLVM.so.23.1,libz3.so.4} runtime/lib
unset LD_LIBRARY_PATH
sha256sum -c <<'PINS'
8d77932b4b4918544c901b442399e7723ec1c4d9520103b9543e654bf10bc82f  runtime/lib/libLLVM.so.23.1
730694c87a99a1e512562bd36d005c121610531c146e4317be0e1a8d53882b18  runtime/lib/libz3.so.4
PINS
sha256sum runtime/bin/mrdocs.bin
python3 -IBWerror /control/verify.py
