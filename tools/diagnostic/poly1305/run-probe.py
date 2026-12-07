# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Collect every fixed trial; fail afterwards on execution errors or a missed planted leak."""
from pathlib import Path
import os
import platform
import re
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
failures = []
sequences = {}
for variant in ('streaming', 'pregenerated'):
    destination = output / variant
    destination.mkdir(exist_ok=True)
    for mode in ('webcpp', 'aa', 'fixed', 'empty', 'direct', 'inverted', 'planted'):
        print(f'::group::variant={variant} mode={mode}', flush=True)
        command = [runner, 'run', '-S', 'inherit-network=y', '-S', 'allow-ip-name-lookup=y',
                   '-W', 'timeout=1800s', str(base / 'probe.wasm'), variant, mode]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=1900,
                                    check=False)
            text = result.stdout + result.stderr
            if result.returncode:
                failures.append(f'{variant}/{mode}: exit status {result.returncode}')
        except subprocess.TimeoutExpired as error:
            chunks = [error.stdout or b'', error.stderr or b'']
            text = ''.join(chunk.decode(errors='replace') if isinstance(chunk, bytes) else chunk
                           for chunk in chunks)
            text += 'Diagnostic process exceeded its 1900 second bound.\n'
            failures.append(f'{variant}/{mode}: timed out')
        measured = re.findall(r'^probe mode=\S+ seed=(\d+) samples=(\d+) t=([0-9.]+) ',
                              text, re.MULTILINE)
        if [(seed, samples) for seed, samples, _ in measured] != [
                ('20261011', '2000000'), ('20261012', '2000000')]:
            failures.append(f'{variant}/{mode}: missing fixed sample/seed evidence')
        sequence_rows = []
        for line in text.splitlines():
            if line.startswith('probe sequence '):
                fields = dict(re.findall(r'(\w+)=(\S+)', line))
                sequence_rows.append(fields)
                try:
                    valid = (fields['scheme'] == variant and fields['mode'] == mode and
                             fields['samples'] == '2000000' and fields['key_bytes'] == '64000000' and
                             fields['exact_match'] == 'true' and fields['correctness_inputs'] == '256' and
                             fields['stored_digest'] == fields['streaming_digest'] and
                             int(fields['class0_n']) + int(fields['class1_n']) == 2000000 and
                             fields['seed'] in ('20261011', '20261012'))
                except (KeyError, ValueError):
                    valid = False
                if not valid:
                    failures.append(f'{variant}/{mode}: input sequence verification failed')
                    continue
                identity = (fields['stored_digest'], fields['class0_n'], fields['class1_n'])
                key = (mode, fields['seed'])
                if variant == 'streaming':
                    sequences[key] = identity
                elif sequences.get(key) != identity:
                    failures.append(f'{variant}/{mode}: sequence differs from streaming scheme')
        if [row.get('seed') for row in sequence_rows] != ['20261011', '20261012']:
            failures.append(f'{variant}/{mode}: missing fixed sequence evidence')
        if mode == 'planted':
            for seed, _, statistic in measured:
                detected = float(statistic) >= 10
                text += (f'probe expected_positive variant={variant} seed={seed} '
                         f'threshold=10 detected={str(detected).lower()}\n')
                if not detected:
                    failures.append(f'{variant}/planted seed {seed}: expected leak not detected')
        (destination / f'{mode}.output').write_text(text)
        print(text, end='', flush=True)
        print('::endgroup::', flush=True)
if failures:
    raise SystemExit('\n'.join(failures))
print('All fixed diagnostic trials executed; this is not a constant-time verdict.', flush=True)
