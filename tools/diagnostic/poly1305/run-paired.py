#!/usr/bin/env python3
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Collect one fixed original/candidate WASIp2 pair without changing the CI judge.

The workflow selects hardware before invoking this script. Each revision gets fresh B2 output,
an isolated judge input directory, and every process's command, stdout, stderr and exit status.
Only the unchanged judge schedules statistical reruns. No result schedules another host or pair.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

ORIGINAL = 'b89e024264a4bc23a01b8ab386f52f8e8d20ca46'
SOURCE = Path('libs/crypto/test/constant_time')
LAUNCHER = Path('tools/boost/asio-wasip2/run.sh')
SODIUM = 'dudect_sodium'
CONTROLS = 'dudect_prepared_controls'
CASE = re.compile(r'^dudect case=(\S+) t=([0-9.]+) threshold=10 judged=yes$')
POSITIVE = re.compile(r'^dudect expected_positive case=planted_early_exit seed=(\d+) '
                      r't=([0-9.]+) threshold=10 detected=(yes|no)$')
STATISTICAL_FAILURE = re.compile(
    r'^dudect: \S+ \(dudect_\S+, wasip2\) exceeded 10 in [23] of 3 runs: [0-9., ]+$')


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2) + '\n')


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(arguments: list[str], folder: Path, *, echo: bool = False,
            timeout: int | None = None) -> int:
    """Record before starting, retain partial output on failure, and return the actual status."""
    folder.mkdir(parents=True, exist_ok=False)
    metadata = {'argv': arguments, 'cwd': str(Path.cwd()), 'exit_code': None,
                'started_at': datetime.now(timezone.utc).isoformat(),
                'wasip2_timeout': os.environ.get('WEBCPP_WASIP2_TEST_TIMEOUT'),
                'runner_environment': os.environ.get('RUNNER_ENVIRONMENT')}
    write_json(folder / 'command.json', metadata)
    start = time.monotonic()
    with (folder / 'stdout').open('wb') as stdout, (folder / 'stderr').open('wb') as stderr:
        try:
            done = subprocess.run(arguments, stdout=stdout, stderr=stderr, check=False,
                                  timeout=timeout)
            code = done.returncode
        except subprocess.TimeoutExpired:
            code = 124
            stderr.write(f'Diagnostic process exceeded {timeout} seconds.\n'.encode())
        except OSError as error:
            code = 127
            stderr.write(f'{error}\n'.encode())
    metadata.update(exit_code=code, elapsed_seconds=time.monotonic() - start)
    write_json(folder / 'command.json', metadata)
    if echo:
        sys.stdout.buffer.write((folder / 'stdout').read_bytes())
        sys.stderr.buffer.write((folder / 'stderr').read_bytes())
    return code


def checked(arguments: list[str], folder: Path) -> str:
    if command(arguments, folder):
        raise RuntimeError(f'Command failed; see {folder}/command.json and stderr')
    return (folder / 'stdout').read_text().strip()


def launch(records: Path, arguments: list[str], initial: bool) -> int:
    """B2 selects authenticate once; the judge supplies its own single --case argument."""
    if arguments[:1] == ['--']:
        arguments = arguments[1:]
    if not arguments:
        raise ValueError('Missing WASIp2 executable')
    if initial:
        if len(arguments) != 1:
            raise ValueError('B2 launcher expects exactly one executable')
        if Path(arguments[0]).stem == SODIUM:
            arguments += ['--case', 'poly1305_authenticate']
        elif Path(arguments[0]).stem != CONTROLS:
            raise ValueError('Unexpected B2 executable')
    records.mkdir(parents=True, exist_ok=True)
    # Commands are sequential, but unique directories also retain interrupted invocations.
    folder = Path(tempfile.mkdtemp(prefix='run-', dir=records))
    folder.rmdir()
    return command([str(LAUNCHER.resolve()), *arguments], folder, echo=True, timeout=1900)


def validate_run(folder: Path) -> list[str]:
    """Check execution and output shape, leaving every statistical verdict to the judge."""
    metadata = json.loads((folder / 'command.json').read_text())
    arguments = metadata['argv']
    program = Path(arguments[1]).stem
    selected = arguments[2:]
    expected = ['poly1305_authenticate'] if program == SODIUM else ['empty', 'fixed_key']
    if selected:
        if len(selected) != 2 or selected[0] != '--case' or selected[1] not in expected:
            return [f'{folder.name}: unexpected case arguments {selected}']
        expected = [selected[1]]
    errors = []
    if metadata['exit_code'] != 0:
        errors.append(f'{folder.name}: program exited {metadata["exit_code"]}')
    lines = (folder / 'stdout').read_text(errors='replace').splitlines()
    case_lines = [line for line in lines if line.startswith('dudect case=')]
    parsed = [CASE.fullmatch(line) for line in case_lines]
    if (any(match is None for match in parsed) or
            [match.group(1) for match in parsed if match] != expected):
        errors.append(f'{folder.name}: missing, duplicate, unjudged or malformed case output')
    for match in parsed:
        if match and not math.isfinite(float(match.group(2))):
            errors.append(f'{folder.name}: non-finite case statistic')
    if program == CONTROLS and not selected:
        positive_lines = [line for line in lines if line.startswith('dudect expected_positive')]
        positives = [POSITIVE.fullmatch(line) for line in positive_lines]
        if (any(match is None for match in positives) or
                [match.group(1) for match in positives if match] != ['20261011', '20261012']):
            errors.append(f'{folder.name}: missing or malformed positive controls')
        for match in positives:
            if match and (not math.isfinite(float(match.group(2))) or
                          float(match.group(2)) < 10 or match.group(3) != 'yes'):
                errors.append(f'{folder.name}: planted leak was not detected')
    return errors


def collect_stage(evidence: Path, stage: str, revision: str, targets: list[str],
                  original_judge: bytes | None) -> dict:
    folder = evidence / stage
    folder.mkdir()
    (folder / 'bin').mkdir()
    (folder / 'runs').mkdir()
    result: dict = {'revision': revision, 'status': 'execution_failure', 'errors': [],
                    'wasm_sha256': {}, 'judge_exit_code': None}
    errors = result['errors']
    try:
        actual = checked(['git', '-C', 'libs/crypto', 'rev-parse', 'HEAD'], folder / 'revision')
        (folder / 'source-sha.txt').write_text(actual + '\n')
        if actual != revision:
            raise RuntimeError(f'Expected crypto {revision}, found {actual}')
        dirty = checked(['git', '-C', 'libs/crypto', 'status', '--porcelain',
                         '--untracked-files=no'], folder / 'source-status')
        if dirty:
            raise RuntimeError('Crypto has tracked changes')
        source_copy = folder / 'source'
        source_copy.mkdir()
        names = ['dudect.hpp', 'dudect_sodium_test.cpp', 'Jamfile', 'dudect_judge.py']
        if CONTROLS in targets:
            names.append('dudect_prepared_controls_test.cpp')
        for name in names:
            shutil.copyfile(SOURCE / name, source_copy / name)
        judge = source_copy / 'dudect_judge.py'
        result['judge_sha256'] = digest(judge)
        if original_judge is not None and judge.read_bytes() != original_judge:
            raise RuntimeError('Candidate changed dudect_judge.py')
        build = (evidence.parent / f'{evidence.name}-build-{stage}').resolve()
        if build.exists():
            raise RuntimeError(f'Refusing to reuse existing build directory: {build}')
        recorder = [sys.executable, str(Path(__file__).resolve()), 'launch',
                    '--records', str(folder / 'runs')]
        build_arguments = [
            'b2', '--user-config=.local/user-config.jam', '-a', '-j1',
            'toolset=clang-wasip2', f'--build-dir={build}',
            'testing.launcher=' + shlex.join([*recorder, '--initial', '--']),
            *[f'libs/crypto/test/constant_time//{target}' for target in targets]]
        dry_run = checked([*build_arguments, '-n'], folder / 'build-dry-run')
        for target in targets:
            compile_lines = [line for line in dry_run.splitlines()
                             if ' -c ' in line and target + '_test.cpp' in line]
            if len(compile_lines) != 1 or any(
                    flag not in compile_lines[0] for flag in
                    ('-DWEBCPP_TEST_DUDECT_UNJUDGED', '--target=wasm32-wasip2',
                     'wasi-sdk/bin/clang++')):
                raise RuntimeError(f'{target}: expected actual hosted-runner WASIp2 compiler')
        build_status = command(build_arguments, folder / 'build')
        result['build_exit_code'] = build_status
        if build_status:
            errors.append(f'B2 exited {build_status}; inspect build and process transcripts')
        # Preserve binaries and initial outputs even when B2 failed, before changing source.
        for target in targets:
            for suffix in ('.output', '.wasm'):
                found = list(build.rglob(target + suffix))
                if len(found) != 1:
                    errors.append(f'Expected one {target}{suffix}, found {len(found)}')
                else:
                    shutil.copyfile(found[0], folder / 'bin' / (target + suffix))
        judge_status = command(
            [sys.executable, str(judge), '--bin', str(folder / 'bin'), '--target', 'wasip2',
             '--rerun', '--launcher', shlex.join([*recorder, '--'])], folder / 'judge', echo=True)
        result['judge_exit_code'] = judge_status
        records = list((folder / 'runs').glob('*/command.json'))
        if len(records) < len(targets):
            errors.append('Not every initial program execution was recorded')
        for record in records:
            errors.extend(validate_run(record.parent))
        judge_errors = (folder / 'judge/stderr').read_text(errors='replace').splitlines()
        if judge_status not in (0, 1) or any(
                not STATISTICAL_FAILURE.fullmatch(line) for line in judge_errors):
            errors.append('Judge reported an execution or output error')
        if judge_status == 1 and not judge_errors:
            errors.append('Judge failed without a statistical failure report')
        if not errors:
            result['status'] = 'pass' if judge_status == 0 else 'statistical_failure'
    except (OSError, RuntimeError, ValueError) as error:
        errors.append(str(error))
    result['wasm_sha256'] = {path.name: digest(path) for path in (folder / 'bin').glob('*.wasm')}
    write_json(folder / 'result.json', result)
    return result


def collect(candidate: str, evidence: Path) -> int:
    evidence = evidence.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    summary: dict = {'original_sha': ORIGINAL, 'candidate_sha': candidate,
                     'paired_red_green': False, 'inconclusive_quiet_pair': False,
                     'errors': []}
    try:
        if not re.fullmatch('[0-9a-f]{40}', candidate) or candidate == ORIGINAL:
            raise ValueError('CANDIDATE_SHA must be an exact reviewed crypto commit SHA')
        if os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted':
            raise ValueError('This diagnostic requires the existing hosted-runner verdict')
        if os.environ.get('WEBCPP_WASIP2_TEST_TIMEOUT') != '1800':
            raise ValueError('WEBCPP_WASIP2_TEST_TIMEOUT must be 1800')
        for name in ('CPATH', 'CPLUS_INCLUDE_PATH', 'C_INCLUDE_PATH'):
            os.environ.pop(name, None)
        summary['root_sha'] = checked(['git', 'rev-parse', 'HEAD'], evidence / 'root-revision')
        checked(['git', 'submodule', 'status'], evidence / 'submodule-revisions')
        shutil.copyfile(Path(__file__), evidence / 'run-paired.py')
        shutil.copyfile(LAUNCHER, evidence / 'run.sh')
        summary['original'] = collect_stage(evidence, 'original', ORIGINAL, [SODIUM], None)
        original_judge = (evidence / 'original/source/dudect_judge.py').read_bytes()
        # A baseline statistical failure never stops candidate collection.
        checked(['git', '-C', 'libs/crypto', 'fetch', '--no-tags', 'origin', candidate],
                evidence / 'candidate-fetch')
        checked(['git', '-C', 'libs/crypto', 'checkout', '--detach', candidate],
                evidence / 'candidate-checkout')
        summary['candidate'] = collect_stage(evidence, 'candidate', candidate,
                                             [SODIUM, CONTROLS], original_judge)
        for name, expected in summary['original']['wasm_sha256'].items():
            if digest(evidence / 'original/bin' / name) != expected:
                summary['errors'].append(f'Original binary changed during candidate run: {name}')
        original_status = summary['original']['status']
        candidate_status = summary['candidate']['status']
        summary['paired_red_green'] = (
            not summary['errors'] and original_status == 'statistical_failure' and
            candidate_status == 'pass')
        summary['inconclusive_quiet_pair'] = (
            not summary['errors'] and original_status == 'pass' and candidate_status == 'pass')
        failed = (bool(summary['errors']) or original_status == 'execution_failure' or
                  candidate_status != 'pass')
    except (OSError, RuntimeError, ValueError) as error:
        summary['errors'].append(str(error))
        failed = True
    summary['exit_code'] = int(failed)
    write_json(evidence / 'summary.json', summary)
    print(json.dumps(summary, indent=2), flush=True)
    return int(failed)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest='mode', required=True)
    collecting = subparsers.add_parser('collect')
    collecting.add_argument('--candidate', required=True)
    collecting.add_argument('--evidence', required=True, type=Path)
    launching = subparsers.add_parser('launch')
    launching.add_argument('--records', required=True, type=Path)
    launching.add_argument('--initial', action='store_true')
    launching.add_argument('command', nargs=argparse.REMAINDER)
    arguments = parser.parse_args()
    if arguments.mode == 'launch':
        return launch(arguments.records, arguments.command, arguments.initial)
    return collect(arguments.candidate, arguments.evidence)


if __name__ == '__main__':
    sys.exit(main())
