#!/bin/sh
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

# Keep the runtime search path local to this process and its descendants.
set -eu
self=$(readlink -f -- "$0")
bin=${self%/*}
lib=${bin%/*}/lib
case "$lib" in
    *:*|*\;*) echo "Unsupported search path separator in the package location" >&2; exit 2 ;;
esac
for required in "$lib/libLLVM.so.23.1" "$lib/libz3.so.4" "$bin/mrdocs.bin"; do
    if [ ! -s "$required" ]; then
        echo "Incomplete package, missing $required" >&2
        exit 2
    fi
done
LD_LIBRARY_PATH="$lib" exec "$bin/mrdocs.bin" "$@"
