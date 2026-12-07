# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Build isolated timing variants with b2's arguments and an untracked harness copy."""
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
header = Path('libs/crypto/test/constant_time/dudect.hpp').read_text()
serialise_marker = 'inline void serialise() noexcept {\n#ifdef __aarch64__'
prepare_marker = '        prepare(which, generator);\n        serialise();'
if header.count(serialise_marker) != 1 or header.count(prepare_marker) != 1:
    raise SystemExit('The original harness changed; review the diagnostic copy transformations')
header = header.replace(serialise_marker, '''inline void serialise() noexcept {
#if defined(WEBCPP_DIAGNOSTIC_FENCE_FULL)
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
#elif defined(__aarch64__)''')
header = header.replace(prepare_marker, '''        prepare(which, generator);
#ifdef WEBCPP_DIAGNOSTIC_FENCE_PRE
        __atomic_thread_fence(__ATOMIC_SEQ_CST);
#endif
        serialise();''')
# Only the copy next to this diagnostic source changes. The library harness stays untouched.
(base / 'dudect.hpp').write_text(header)
manifest = {}
for variant in ('original', 'none', 'pre', 'full'):
    flags = [] if variant == 'original' else ['-matomics']
    if variant in ('pre', 'full'):
        flags += [f'-DWEBCPP_DIAGNOSTIC_FENCE_{variant.upper()}']
    compile_args = shlex.split(compile_line)
    compile_args[compile_args.index('-o') + 1] = str(base / f'probe-{variant}.o')
    compile_args[-1] = str(base / 'poly1305_probe.cpp')
    compile_args += ['-Ilibs/crypto/test/constant_time', *flags]
    link_args = shlex.split(link_line)
    link_args[link_args.index('-o') + 1] = str(base / f'probe-{variant}.wasm')
    link_args = [str(base / f'probe-{variant}.o') if arg.endswith('dudect_sodium_test.o')
                 else arg for arg in link_args]
    if variant != 'original':
        link_args += ['-matomics']
    manifest[variant] = {'compile': compile_args, 'link': link_args}
    print(f'Building variant={variant} additional_flags={flags}', flush=True)
    subprocess.run(compile_args, check=True)
    subprocess.run(link_args, check=True)
(base / 'variant-build-commands.json').write_text(json.dumps(manifest, indent=2) + '\n')
