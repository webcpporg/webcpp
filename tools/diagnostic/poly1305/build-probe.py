# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Build one unchanged-harness module for streaming and pre-generated inputs."""
from pathlib import Path
import json
import shlex
import subprocess

base = Path(__file__).resolve().parent
lines = (base / 'build-dry-run.log').read_text().splitlines()
compile_line = next(line for line in lines if 'clang++' in line and ' -c ' in line
                    and 'dudect_sodium_test.cpp' in line)
link_line = next(line for line in lines if 'clang++' in line and 'libsodium.a' in line
                 and ' -o ' in line)
# The local copy is byte-identical to the library harness. No fence or target feature changes.
(base / 'dudect.hpp').write_bytes(Path('libs/crypto/test/constant_time/dudect.hpp').read_bytes())
compile_args = shlex.split(compile_line)
compile_args[compile_args.index('-o') + 1] = str(base / 'probe.o')
compile_args[-1] = str(base / 'poly1305_probe.cpp')
compile_args += ['-Ilibs/crypto/test/constant_time']
link_args = shlex.split(link_line)
link_args[link_args.index('-o') + 1] = str(base / 'probe.wasm')
link_args = [str(base / 'probe.o') if arg.endswith('dudect_sodium_test.o')
             else arg for arg in link_args]
manifest = {'streaming_and_pregenerated': {'compile': compile_args, 'link': link_args}}
print('Building one module for both schemes; no atomics or fence flags', flush=True)
subprocess.run(compile_args, check=True)
subprocess.run(link_args, check=True)
(base / 'variant-build-commands.json').write_text(json.dumps(manifest, indent=2) + '\n')
