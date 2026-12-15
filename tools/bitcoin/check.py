#!/usr/bin/env python3
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Verify the source and optional static kernel before B2 builds the adapters."""

from __future__ import annotations
from pathlib import Path
import subprocess
import sys

PIN = "9be056a8a72b624dae9623b2f7bded92c2a21c91"


def check(source: Path, kernel: Path | None = None) -> None:
    """Require the pinned checkout and a kernel built from that same tree."""
    source = source.resolve()
    if not (source / "src/crypto/sha256.cpp").is_file():
        raise ValueError("Run git submodule update --init third_party/libs/bitcoin")
    if not (source / ".git").exists():
        raise ValueError("bitcoin_crypto requires the pinned Bitcoin Core git checkout")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, text=True).strip()
    if commit != PIN or subprocess.run(
        ["git", "diff", "--quiet", "HEAD", "--", "src", "CMakeLists.txt"], cwd=source
    ).returncode:
        raise ValueError(f"bitcoin_crypto requires unmodified Bitcoin Core at {PIN}")
    if kernel is None:
        return
    kernel = kernel.resolve()
    if kernel.name != "libbitcoinkernel.a" or not kernel.is_file():
        raise ValueError("WEBCPP_BITCOIN_KERNEL must name a static libbitcoinkernel.a")
    cache = (kernel.parent.parent / "CMakeCache.txt").read_text(encoding="utf-8").splitlines()
    if (f"CMAKE_HOME_DIRECTORY:INTERNAL={source}" not in cache
            or "BUILD_KERNEL_LIB:BOOL=ON" not in cache
            or not any(line.startswith("BUILD_SHARED_LIBS:") and line.endswith("=OFF")
                       for line in cache)):
        raise ValueError("Build the static kernel from third_party/libs/bitcoin in this checkout")


if __name__ == "__main__":
    try:
        check(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(error)
        sys.exit(1)
