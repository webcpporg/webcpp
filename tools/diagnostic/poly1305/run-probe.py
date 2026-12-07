# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Collect a fixed, sequential diagnostic matrix. No t statistic changes an exit status."""
from pathlib import Path
import os
import platform
import subprocess
import sys
base = Path(__file__).resolve().parent
runner = os.environ.get('CT_WASMTIME', 'wasmtime')
output = base / 'probe-results'
output.mkdir(exist_ok=True)
metadata = [platform.platform(), subprocess.check_output([runner, '--version'], text=True)]
if sys.platform == 'linux':
    metadata.append(subprocess.check_output(['lscpu'], text=True))
(output / 'machine.txt').write_text('\n'.join(metadata))
print('\n'.join(metadata), flush=True)
for mode in ('webcpp', 'aa', 'fixed', 'empty', 'direct', 'inverted'):
    command = [runner, 'run', '-S', 'inherit-network=y', '-S', 'allow-ip-name-lookup=y',
               '-W', 'timeout=1800s', str(base / 'poly1305_probe.wasm'), mode]
    result = subprocess.run(command, capture_output=True, text=True, timeout=1900, check=False)
    text = result.stdout + result.stderr
    (output / f'{mode}.output').write_text(text)
    print(text, end='', flush=True)
    if result.returncode:
        raise SystemExit(f'{mode}: executable failed with {result.returncode}')
