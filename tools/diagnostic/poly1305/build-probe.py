# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Build the diagnostic with the exact local b2 compile/link arguments."""
from pathlib import Path
import shlex
import subprocess
base = Path(__file__).resolve().parent
lines = (base / 'build-dry-run.log').read_text().splitlines()
compile_line = next(line for line in lines if 'clang++' in line and ' -c ' in line and 'dudect_sodium_test.cpp' in line)
link_line = next(line for line in lines if 'clang++' in line and 'libsodium.a' in line and ' -o ' in line)
compile_args = shlex.split(compile_line)
compile_args[compile_args.index('-o') + 1] = str(base / 'poly1305_probe.o')
compile_args[-1] = str(base / 'poly1305_probe.cpp')
compile_args += ['-Ilibs/crypto/test/constant_time']
subprocess.run(compile_args, check=True)
link_args = shlex.split(link_line)
link_args[link_args.index('-o') + 1] = str(base / 'poly1305_probe.wasm')
link_args = [str(base / 'poly1305_probe.o') if arg.endswith('dudect_sodium_test.o') else arg for arg in link_args]
subprocess.run(link_args, check=True)
