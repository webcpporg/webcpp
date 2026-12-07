#!/usr/bin/env python3
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Exercise the diagnostic's failure handling with fake tools and the unchanged real judge.

Usage: python3 tools/diagnostic/poly1305/paired_test.py [--judge PATH]
The optional path supports a diagnostic worktree whose submodules are not initialized.
These fixtures test collection, never the statistical validity of the candidate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
ORIGINAL = 'b89e024264a4bc23a01b8ab386f52f8e8d20ca46'
CANDIDATE = 'a' * 40
FAKE = r'''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

root = Path(os.environ['FIXTURE_ROOT'])
scenario = os.environ['FIXTURE_SCENARIO']
arguments = sys.argv[1:]
tool = Path(sys.argv[0]).name
original = 'b89e024264a4bc23a01b8ab386f52f8e8d20ca46'
candidate = 'a' * 40
state = root / 'revision'
if tool == 'git':
    if arguments[:2] == ['-C', 'libs/crypto']:
        arguments = arguments[2:]
        if arguments == ['rev-parse', 'HEAD']:
            print(state.read_text())
        elif arguments == ['status', '--porcelain', '--untracked-files=no']:
            pass
        elif arguments == ['fetch', '--no-tags', 'origin', candidate]:
            pass
        elif arguments == ['checkout', '--detach', candidate]:
            if scenario != 'wrong_revision':
                state.write_text(candidate)
            if scenario == 'changed_judge':
                with (root / 'libs/crypto/test/constant_time/dudect_judge.py').open('a') as out:
                    out.write('# fixture changed judge\n')
        else:
            raise AssertionError(arguments)
    elif arguments == ['rev-parse', 'HEAD']:
        print('b' * 40)
    elif arguments[0] == 'submodule':
        print(original + ' libs/crypto')
    else:
        raise AssertionError(arguments)
elif tool == 'b2':
    assert '-a' in arguments and '-j1' in arguments, arguments
    assert 'toolset=clang-wasip2' in arguments, arguments
    assert not any(arg.startswith('--out-xml') for arg in arguments), arguments
    targets = [arg.split('//')[-1] for arg in arguments if '//dudect_' in arg]
    build = Path(next(arg.split('=', 1)[1] for arg in arguments
                      if arg.startswith('--build-dir=')))
    launcher = shlex.split(next(arg.split('=', 1)[1] for arg in arguments
                               if arg.startswith('testing.launcher=')))
    stage = 'original' if state.read_text() == original else 'candidate'
    if '-n' in arguments:
        for target in targets:
            print('.local/wasi-sdk/bin/clang++ --target=wasm32-wasip2 '
                  '-DWEBCPP_TEST_DUDECT_UNJUDGED -c ' + target + '_test.cpp')
        sys.exit(0)
    if scenario == 'build_error' and stage == 'original':
        print('fixture compile error', file=sys.stderr)
        sys.exit(1)
    failed = False
    for target in targets:
        folder = build / 'libs/crypto/test/constant_time' / (target + '.test')
        folder.mkdir(parents=True, exist_ok=True)
        module = folder / (target + '.wasm')
        module.write_text(json.dumps({'stage': stage, 'target': target}))
        done = subprocess.run([*launcher, str(module)], capture_output=True, check=False)
        (folder / (target + '.output')).write_bytes(
            done.stdout + done.stderr + f'\nEXIT STATUS: {done.returncode}\n'.encode())
        failed = failed or done.returncode != 0
    sys.exit(int(failed))
elif tool == 'wasmtime':
    if arguments == ['--version']:
        print('wasmtime 50.0.1 (fixture)')
        sys.exit(0)
    assert arguments[:7] == ['run', '-S', 'inherit-network=y', '-S',
                             'allow-ip-name-lookup=y', '-W', 'timeout=1800s'], arguments
    module = Path(arguments[7])
    info = json.loads(module.read_text())
    stage, target = info['stage'], info['target']
    selected = arguments[8:]
    sodium = target == 'dudect_sodium'
    if sodium:
        assert selected == ['--case', 'poly1305_authenticate'], arguments
        cases = ['poly1305_authenticate']
    else:
        assert selected in ([], ['--case', 'empty'], ['--case', 'fixed_key']), arguments
        cases = [selected[1]] if selected else ['empty', 'fixed_key']
    rerun = 'bin' in module.parts
    if (scenario == 'malformed' and stage == 'original' or
            scenario == 'malformed_rerun' and stage == 'original' and rerun):
        print('fixture malformed output')
        sys.exit(0)
    for case in cases:
        high = ((stage == 'original' and scenario != 'quiet_quiet') or
                (stage == 'candidate' and scenario == 'candidate_red' and sodium) or
                (stage == 'candidate' and scenario == 'control_red' and not sodium))
        print(f'dudect case={case} t={14.0 if high else 1.0:.2f} threshold=10 judged=yes')
    positive_failed = scenario == 'positive_failure' and not sodium and not selected
    if not sodium and not selected:
        for seed in (20261011, 20261012):
            value, detected = (1, 'no') if positive_failed else (50, 'yes')
            print(f'dudect expected_positive case=planted_early_exit seed={seed} '
                  f't={value:.2f} threshold=10 detected={detected}')
    print('fixture stderr retained', file=sys.stderr)
    sys.exit(1 if positive_failed or (
        scenario == 'nonzero_rerun' and stage == 'original' and rerun) else 0)
else:
    raise AssertionError(tool)
'''


def run_fixture(folder: Path, scenario: str, judge: Path) -> tuple[int, dict, Path]:
    """Run collection in a scratch tree; only the process and build tools are simulated."""
    fixture = folder / scenario
    fixture.mkdir()
    scripts = fixture / 'tools/diagnostic/poly1305'
    scripts.mkdir(parents=True)
    shutil.copyfile(ROOT / 'tools/diagnostic/poly1305/run-paired.py', scripts / 'run-paired.py')
    launcher = fixture / 'tools/boost/asio-wasip2/run.sh'
    launcher.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / 'tools/boost/asio-wasip2/run.sh', launcher)
    launcher.chmod(0o755)
    source = fixture / 'libs/crypto/test/constant_time'
    source.mkdir(parents=True)
    shutil.copyfile(judge, source / 'dudect_judge.py')
    for name in ('dudect.hpp', 'dudect_sodium_test.cpp', 'dudect_prepared_controls_test.cpp',
                 'Jamfile'):
        (source / name).write_text('fixture source\n')
    (fixture / 'revision').write_text(ORIGINAL)
    fake_bin = fixture / 'fake-tools'
    fake_bin.mkdir()
    for name in ('b2', 'git', 'wasmtime'):
        tool = fake_bin / name
        tool.write_text(FAKE)
        tool.chmod(0o755)
    environment = dict(os.environ, PATH=str(fake_bin) + os.pathsep + os.environ['PATH'],
                       FIXTURE_ROOT=str(fixture), FIXTURE_SCENARIO=scenario,
                       RUNNER_ENVIRONMENT='github-hosted', WEBCPP_WASIP2_TEST_TIMEOUT='1800')
    evidence = fixture / 'evidence'
    done = subprocess.run([sys.executable, str(scripts / 'run-paired.py'), 'collect',
                           '--candidate', CANDIDATE, '--evidence', str(evidence)],
                          cwd=fixture, env=environment, capture_output=True, text=True,
                          check=False, timeout=120)
    (fixture / 'collection.stdout').write_text(done.stdout)
    (fixture / 'collection.stderr').write_text(done.stderr)
    assert (evidence / 'summary.json').exists(), done.stdout + done.stderr
    return done.returncode, json.loads((evidence / 'summary.json').read_text()), evidence


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--judge', type=Path,
                        default=ROOT / 'libs/crypto/test/constant_time/dudect_judge.py')
    arguments = parser.parse_args()
    scenarios = {
        'red_green': (0, 'statistical_failure', 'pass', True),
        'quiet_quiet': (0, 'pass', 'pass', False),
        'candidate_red': (1, 'statistical_failure', 'statistical_failure', False),
        'control_red': (1, 'statistical_failure', 'statistical_failure', False),
        'malformed': (1, 'execution_failure', 'pass', False),
        'malformed_rerun': (1, 'execution_failure', 'pass', False),
        'nonzero_rerun': (1, 'execution_failure', 'pass', False),
        'build_error': (1, 'execution_failure', 'pass', False),
        'positive_failure': (1, 'statistical_failure', 'execution_failure', False),
    }
    with tempfile.TemporaryDirectory(prefix='poly1305 paired fixtures ') as temporary:
        for scenario, expected in scenarios.items():
            code, summary, evidence = run_fixture(Path(temporary), scenario, arguments.judge)
            actual = (code, summary['original']['status'], summary['candidate']['status'],
                      summary['paired_red_green'])
            assert actual == expected, (scenario, actual, expected, summary)
            assert summary['inconclusive_quiet_pair'] == (scenario == 'quiet_quiet'), summary
            # Failure must still leave every available module, judge and process transcript.
            for stage in ('original', 'candidate'):
                stage_path = evidence / stage
                assert (stage_path / 'source/dudect_judge.py').read_bytes() == (
                    arguments.judge.read_bytes())
                assert (stage_path / 'judge/command.json').exists()
                for module in (stage_path / 'bin').glob('*.wasm'):
                    digest = hashlib.sha256(module.read_bytes()).hexdigest()
                    assert summary[stage]['wasm_sha256'][module.name] == digest
                calls = list((stage_path / 'runs').glob('*/command.json'))
                expected_calls = 3 if stage == 'original' else 2
                if stage == 'original' and scenario in ('quiet_quiet', 'malformed'):
                    expected_calls = 1
                if stage == 'original' and scenario == 'build_error':
                    expected_calls = 0
                if stage == 'original' and scenario == 'malformed_rerun':
                    expected_calls = 2
                if stage == 'candidate' and scenario == 'candidate_red':
                    expected_calls = 4
                if stage == 'candidate' and scenario == 'control_red':
                    expected_calls = 6
                assert len(calls) == expected_calls, (scenario, stage, calls)
                for path in calls:
                    command = json.loads(path.read_text())
                    assert command['argv'][0].endswith('tools/boost/asio-wasip2/run.sh')
                    assert command['argv'].count('--case') <= 1, command
                    assert (path.parent / 'stdout').exists()
                    assert (path.parent / 'stderr').exists()
                    assert command['exit_code'] is not None
            print(f'{scenario}: collection and preserved evidence verified')
        for scenario in ('changed_judge', 'wrong_revision'):
            code, summary, evidence = run_fixture(Path(temporary), scenario, arguments.judge)
            assert code == 1 and summary['candidate']['status'] == 'execution_failure', summary
            assert not summary['paired_red_green'], summary
            assert not (evidence / 'candidate/build').exists()
            assert (evidence / 'original/bin/dudect_sodium.wasm').exists()
            print(f'{scenario}: provenance mismatch refused before candidate build')


if __name__ == '__main__':
    main()
