#!/usr/bin/env python3
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Checks tools/ci/matrix.py: the plan has a lane per compiler for each target the libraries
declare, emscripten's among them, with the libraries that declare it, and fails on a target the CI
has no lane for or a library that does not exist; the own lanes the libraries declare are listed,
of every library or of one, once per target an own lane runs on, emscripten included, and as
before for one that names none, and a library that does not exist, a line of b2's that is no own
lane or an own lane on a target the CI cannot set up fails; a lane is named and registered by the
compiler's version when the image decides it, a WASI lane by the lines of tools/ci/wasi-sdk.jam,
its wasi-sdk directory one word of Jam, and the emscripten lane by the lines of
tools/ci/emsdk.jam, its emsdk directory and its node one word of Jam each; a lane runs the lane
command and writes its XML, emscripten's under node, and fails when b2 cannot build; an own lane
runs as the lane it shares does, and writes its XML under its own name; the report merges the
lanes and the own lanes on a target and fails, by name, a planned lane that wrote nothing;
`declares emscripten` says whether any library of the superproject declares emscripten, which
the docs and lint jobs install emsdk on, without its system libraries; a lane and an own lane of a
library that needs libraries webcpp does not build say external, with the compilers to build them
with, also through a library that uses one, `external` says whether a library needs them, or
any library, and every job installs them by the actions of their names; an own lane whose driver
meets a browser has the pinned chrome-headless-shell; and a container lane pulls its checked
immutable image and runs its b2 there with no network, or fails when that image is unavailable. Each
case runs the scratch superproject's own copy of matrix.py, with the fixture library demo, and
browser_demo where it says so. Run with the names of some cases to run only those."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

# The harness lives beside the other tests of the build, in tools/test.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'test'))

import harness
import matrix
import environment as prepared_environment

NATIVE = ['gcc-14', 'gcc-15', 'clang-18', 'clang-22', 'apple-clang', 'msvc-14.5']


def run(root: Path, *arguments: str,
        github_output: Path | None = None) -> subprocess.CompletedProcess:
    """Runs root's matrix.py in the environment the harness gives b2, Emscripten's cache the
    run's own, and with GITHUB_OUTPUT set to github_output when it is given."""
    environment = harness.b2_environment()
    environment.pop('GITHUB_OUTPUT', None)
    if github_output is not None:
        environment['GITHUB_OUTPUT'] = str(github_output)
    return subprocess.run([sys.executable, str(root / 'tools/ci/matrix.py'), *arguments],
                          cwd=root, env=environment, capture_output=True, text=True,
                          check=False, timeout=harness.TIMEOUT)


def planned(root: Path, *arguments: str) -> list[dict]:
    result = run(root, 'plan', *arguments)
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
    lines = result.stdout.splitlines()
    assert len(lines) == 1, lines
    return json.loads(lines[0])['include']


def test_the_targets_are_spelled_once(_):
    # The CI's targets are the report's, lanes.py's TARGETS, which the name of an own lane begins
    # with: a target added there is known to both.
    import lanes
    assert matrix.TARGETS is lanes.TARGETS, (matrix.TARGETS, lanes.TARGETS)
    patched = (*lanes.TARGETS, 'wasip9')
    assert lanes.own_lane_name(patched).fullmatch('wasip9.demo.http')
    assert not lanes.own_lane_name(lanes.TARGETS).fullmatch('wasip9.demo.http')
    assert lanes.OWN_LANE.pattern == lanes.own_lane_name(lanes.TARGETS).pattern


def test_plan_of_one_library(root):
    lanes = planned(root, '--library', 'demo')
    assert [lane['id'] for lane in lanes] == NATIVE + ['wasip2', 'wasip3'], lanes
    for lane in lanes:
        assert lane['projects'] == ['libs/demo/test', 'libs/demo/example'], lane
    by_id = {lane['id']: lane for lane in lanes}
    # Named after the directory b2 builds them in, which the report checks.
    assert [by_id[name]['lane'] for name in NATIVE] == [
        'gcc-14', 'gcc-15', 'clang-linux-18', 'clang-linux-22', 'clang-darwin-{version}',
        'msvc-14.5'], lanes
    assert by_id['apple-clang']['detect'] == 'clang++', by_id['apple-clang']
    assert by_id['wasip2']['toolset'] == 'clang-wasip2', by_id['wasip2']
    assert by_id['wasip2']['options'] == [
        'testing.launcher=tools/boost/asio-wasip2/run.sh'], by_id['wasip2']
    assert by_id['wasip3']['options'] == [
        'testing.launcher=tools/boost/asio-wasip3/run.sh'], by_id['wasip3']
    assert by_id['wasip3']['wasm'] and not by_id['gcc-14']['wasm'], lanes
    assert by_id['msvc-14.5']['os'] == 'windows-2025', by_id['msvc-14.5']
    assert by_id['clang-22']['os'] == 'ubuntu-26.04', by_id['clang-22']


def test_wire_conformance_needs_both_libraries(root):
    jam = ('import webcpp ;\nwebcpp.targets native emscripten wasip2 wasip3 ;\n'
           'webcpp.run check : pass.cpp ;\n')
    files = {'pass.cpp': 'int main() {}\n'}
    harness.add_library(root, 'wire', jam, files)
    suite = 'libs/wire/test/conformance'
    (root / suite).mkdir()
    (root / suite / 'Jamfile').write_text(jam)
    (root / suite / 'pass.cpp').write_text(files['pass.cpp'])
    ordinary = ['libs/wire/test', 'libs/wire/example']
    for lane in planned(root, '--library', 'wire'):
        assert lane['projects'] == ordinary, lane
    harness.add_library(root, 'data_formats', jam, files)
    for name in ('wire', 'data_formats'):
        lanes = planned(root, '--library', name)
        assert {lane['id'] for lane in lanes} == set(NATIVE + ['emscripten', 'wasip2', 'wasip3'])
        for lane in lanes:
            assert lane['projects'] == [f'libs/{name}/test', f'libs/{name}/example', suite], lane
    for lane in planned(root):
        assert lane['projects'].count(suite) == 1, lane
    for lane in planned(root, '--library', 'demo'):
        assert suite not in lane['projects'], lane


def test_plan_with_no_toolset_configured(root):
    # The plan job configures Boost before registering any toolsets. B2 then warns on its
    # standard output that it configures a default toolset.
    boost_only(root)
    assert [lane['id'] for lane in planned(root, '--library', 'demo')] == NATIVE + [
        'wasip2', 'wasip3']


def test_plan_of_every_library(root):
    harness.add_library(root, 'plain',
                        'import webcpp ;\nwebcpp.targets native ;\n'
                        'webcpp.run pass : pass.cpp ;\n',
                        {'pass.cpp': 'int main() {}\n'})
    lanes = planned(root)
    by_id = {lane['id']: lane for lane in lanes}
    both = ['libs/demo/test', 'libs/demo/example', 'libs/plain/test', 'libs/plain/example']
    for name in NATIVE:
        assert by_id[name]['projects'] == both, by_id[name]
    # Only demo declares the wasm targets, so their lanes build only demo.
    assert by_id['wasip2']['projects'] == ['libs/demo/test', 'libs/demo/example'], lanes
    # A library alone gets the lanes of its own targets, and no other.
    assert [lane['id'] for lane in planned(root, '--library', 'plain')] == NATIVE


# The site-test lane, as the plan writes it when site/Jamfile is checked out.
SITE_TEST_LANE = {'id': 'site-test', 'name': "The site's own tests", 'os': 'ubuntu-24.04',
                  'target': 'site', 'lane': 'site-test', 'toolset': 'clang-18',
                  'using': 'using clang : 18 : clang++-18 ;', 'detect': '', 'options': [],
                  'wasm': False, 'emsdk': False, 'node': False, 'cc': 'clang-18',
                  'cxx': 'clang++-18', 'container': False, 'external': False,
                  'projects': ['/webcpp/site//test'], 'reports': False}


def site_jamfile(root: Path) -> None:
    """Gives root a site/Jamfile, as Jamroot's own `[ glob site/Jamfile ]` checks for: site/ is
    left out of a scratch superproject (harness.TOP_IGNORED), as libs/ is, for a case that wants
    one to add. Its text does not matter to plan, which only checks the file is there."""
    (root / 'site').mkdir(exist_ok=True)
    (root / 'site/Jamfile').write_text('# A stub, for matrix_test.py alone.\n')


def test_plan_adds_site_test_only_for_the_whole_superproject_with_the_site_checked_out(root):
    # site-test reads every library, so plan adds it only when none is named alone, and only
    # when the site is checked out; it is the one lane with no target among those a library
    # declares, so it is never filtered out by what the libraries of libs/ declare.
    assert 'site-test' not in {lane['id'] for lane in planned(root)}, 'no site/Jamfile yet'
    site_jamfile(root)
    lanes = planned(root)
    assert lanes[-1] == SITE_TEST_LANE, lanes[-1]
    assert [lane['id'] for lane in lanes] == NATIVE + ['wasip2', 'wasip3', 'site-test'], lanes
    # Named for one library alone, the plan is that library's: never the site's.
    assert 'site-test' not in {lane['id'] for lane in planned(root, '--library', 'demo')}


def test_site_test_runs_b2_on_the_site_s_test_alone_its_exit_status_the_verdict(root):
    # site-test writes no XML: its command has no --dump-tests or --out-xml, as an own lane that
    # names no target runs, and the report never waits on it (run_report, lane_files).
    config = Path('user-config.jam')
    assert matrix.lane_command(matrix.SITE_TEST, config, None, []) == [
        'b2', f'--user-config={config}', '-a', 'toolset=clang-18', '/webcpp/site//test']
    assert matrix.run_report([matrix.SITE_TEST], root / 'downloaded', root / 'report') == 0, (
        'a lane that reports no XML is never missing, never waited on')


# The emscripten lane, as the plan writes it for a library that declares emscripten.
EMSCRIPTEN_LANE = {'id': 'emscripten', 'name': 'Emscripten 6.0.11 (node)', 'os': 'ubuntu-24.04',
                   'target': 'emscripten', 'lane': 'emscripten', 'toolset': 'emscripten',
                   'using': '{emsdk.jam}', 'detect': '', 'options': [], 'wasm': False,
                   'emsdk': True, 'node': True, 'cc': '', 'cxx': '', 'container': False,
                   'external': False, 'reports': True}


def test_plan_of_a_library_on_emscripten(root):
    # browser_demo declares native and emscripten: its native lanes, and the emscripten lane,
    # which needs emsdk and Node, and neither wasi-sdk nor a launcher.
    shutil.copytree(harness.FIXTURES / 'browser_demo', root / 'libs/browser_demo',
                    ignore=harness.built)
    boost_only(root)
    lanes = planned(root, '--library', 'browser_demo')
    assert [lane['id'] for lane in lanes] == NATIVE + ['emscripten'], lanes
    emscripten = lanes[-1]
    projects = emscripten.pop('projects')
    assert projects == ['libs/browser_demo/test', 'libs/browser_demo/example'], projects
    assert emscripten == EMSCRIPTEN_LANE, emscripten
    assert not any(lane['emsdk'] or lane['node'] for lane in lanes[:-1]), lanes
    # Every library's plan has it once, for the libraries that declare emscripten alone.
    by_id = {lane['id']: lane for lane in planned(root)}
    assert by_id['emscripten']['projects'] == projects, by_id['emscripten']
    assert by_id['wasip2']['projects'] == ['libs/demo/test', 'libs/demo/example'], by_id
    assert not by_id['wasip2']['emsdk'], by_id['wasip2']


def test_whether_a_library_declares_emscripten(root):
    # The docs and lint jobs install emsdk only when some library of the superproject declares
    # emscripten, every library's, whatever library the CI runs for: the lint analyses every
    # library, and a page builds the page of each library it links, with its reference.
    boost_only(root)
    for arguments in ((), ('--library', 'demo')):
        result = run(root, 'declares', 'emscripten', *arguments)
        assert (result.returncode, result.stdout) == (0, 'false\n'), (result.returncode,
                                                                   result.stdout, result.stderr)
    assert run(root, 'declares', 'wasip2').stdout == 'true\n'
    shutil.copytree(harness.FIXTURES / 'browser_demo', root / 'libs/browser_demo',
                    ignore=harness.built)
    for arguments in ((), ('--library', 'demo'), ('--library', 'browser_demo')):
        result = run(root, 'declares', 'emscripten', *arguments)
        assert (result.returncode, result.stdout) == (0, 'true\n'), (result.returncode,
                                                                  result.stdout, result.stderr)
    result = run(root, 'declares', 'wasip9')
    assert result.returncode == 2 and 'wasip9' in result.stderr, (result.returncode,
                                                                  result.stderr)
    result = run(root, 'declares', 'emscripten', '--library', 'nothing')
    assert result.returncode == 2, (result.returncode, result.stderr)
    assert 'libs/nothing declares no target, or is no library' in result.stderr, result.stderr


def test_mrdocs_for_linked_pages(root):
    # The rendered page check reads the converted pages of its direct links.
    # A linked index does not run its own rendered page check.
    native = root / 'libs/demo'
    browser = root / 'libs/browser_demo'
    shutil.copytree(harness.FIXTURES / 'browser_demo', browser, ignore=harness.built)
    other = root / 'libs/other/doc'
    other.mkdir(parents=True)
    for directory in (native, browser, other.parent):
        subprocess.run(['git', 'init', '-q', '-b', 'main'], cwd=directory, check=True)

    def selected(name):
        result = run(root, 'emscripten-reference', name)
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    assert selected('') == 'true'
    assert selected('browser_demo') == 'true'
    assert selected('demo') == 'false'
    (other / 'Jamfile').write_text(
        'webcpp.reference other ; # <library>/webcpp//emscripten-reference\n')
    (other / 'other.adoc').write_text('link:{webcpp-libs}/demo/{webcpp-page}#quick-start[demo]\n')
    link = 'link:{webcpp-libs}/browser_demo/{webcpp-page}#browser_demo-hello[browser_demo]'
    with (native / 'doc/demo.adoc').open('a') as page:
        page.write(f'\n{link}\n')
    assert selected('demo') == 'true'
    assert selected('other') == 'false'
    # A broken dependency or reader must fail the job, never select the native tool.
    (browser / 'doc/Jamfile').unlink()
    result = run(root, 'emscripten-reference', 'demo')
    assert result.returncode != 0 and 'browser_demo' in result.stderr, result
    (root / 'tools/doc/doc-check.py').unlink()
    result = run(root, 'emscripten-reference', 'demo')
    assert result.returncode != 0 and 'doc-check.py' in result.stderr, result


def test_the_docs_and_lint_jobs_install_emsdk_when_a_library_declares_emscripten(_):
    # The plan job writes has-emscripten, from matrix.py declares emscripten; the docs job and
    # the lint job need it, install emsdk without its system libraries, which they never link,
    # only when it is true, and the lint registers the emscripten toolset only then.
    workflow = (harness.ROOT / '.github/workflows/library.yml').read_text()
    jobs = {match.group(1): match.group(2) for match in re.finditer(
        r'^  ([a-z-]+):\n(.*?)(?=^  [a-z-]+:\n|\Z)', workflow[workflow.index('\njobs:\n'):],
        re.MULTILINE | re.DOTALL)}
    plan = jobs['plan']
    assert 'has-emscripten: ${{ steps.plan.outputs.has-emscripten }}' in plan, plan
    assert 'python3 tools/ci/matrix.py declares emscripten' in plan, plan
    assert 'python3 tools/ci/matrix.py emscripten-reference "$LIBRARY"' in jobs['docs']
    for name in ('docs', 'lint'):
        job = jobs[name]
        assert re.search(r'^    needs: plan$', job, re.MULTILINE), (name, job)
        steps = re.findall(r'^      - (?:(?!^      - ).)*', job, re.MULTILINE | re.DOTALL)
        emsdk = [step for step in steps if 'uses: ./tools/ci/actions/emsdk' in step]
        assert len(emsdk) == 1, (name, emsdk)
        assert "if: needs.plan.outputs.has-emscripten == 'true'" in emsdk[0], (name, emsdk)
        assert "libraries: 'false'" in emsdk[0], (name, emsdk)
    lint = jobs['lint']
    assert 'HAS_EMSCRIPTEN: ${{ needs.plan.outputs.has-emscripten }}' in lint, lint
    assert 'python3 tools/ci/matrix.py register clang-18 wasip2 wasip3 emscripten' not in lint


def test_a_target_without_a_lane_fails(root):
    # Every target has a lane today; one added to the report's TARGETS before the CI has a lane
    # for it fails the plan by name, rather than leave it untested.
    pairs = [('browser', 'emscripten'), ('demo', 'native')]
    original = matrix.LANES
    matrix.LANES = tuple(lane for lane in original if lane.target != 'emscripten')
    try:
        matrix.plan(pairs, None)
    except matrix.Failure as failure:
        assert failure.status == 2, failure.status
        assert str(failure) == ('browser declare emscripten, which the CI has no lane for: a '
                                'target is never left untested'), failure
    else:
        raise AssertionError('a target without a lane was planned')
    finally:
        matrix.LANES = original
    # With its lanes back, the plan has them all, and site-test only once a site/Jamfile is
    # there: the scratch superproject's, never this checkout's, whose site/ may or may not be
    # checked out.
    jamfile = matrix.SITE_JAMFILE
    matrix.SITE_JAMFILE = root / 'site/Jamfile'
    try:
        assert [lane.id for lane in matrix.plan(pairs, None)] == NATIVE + ['emscripten']
        site_jamfile(root)
        assert [lane.id for lane in matrix.plan(pairs, None)] == NATIVE + ['emscripten',
                                                                          'site-test']
    finally:
        matrix.SITE_JAMFILE = jamfile


def test_an_unknown_library_fails(root):
    result = run(root, 'plan', '--library', 'nothing')
    assert result.returncode == 2, (result.returncode, result.stderr)
    assert 'libs/nothing declares no target, or is no library' in result.stderr, result.stderr


def own_lanes(root: Path, *arguments: str) -> list[dict]:
    result = run(root, 'own-lanes', *arguments)
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
    lines = result.stdout.splitlines()
    assert len(lines) == 1, lines
    return json.loads(lines[0])['include']


def test_own_lanes_of_every_library_and_of_one(root):
    # demo declares no lane of its own, as xactor does not: its matrix is empty, and the CI then
    # runs no own-lane job.
    boost_only(root)
    assert own_lanes(root) == []
    assert run(root, 'own-lanes', '--library', 'demo').stdout == '{"include":[]}\n'
    harness.add_library(root, 'alpha',
                        'import webcpp ;\n'
                        'webcpp.run plain : plain.cpp ;\n'
                        'webcpp.lane http : plain ;\n',
                        {'plain.cpp': 'int main() {}\n'})
    (root / 'libs/alpha/example/browser').mkdir(parents=True)
    (root / 'libs/alpha/example/browser/Jamfile').write_text(
        'import webcpp ;\n'
        'webcpp.example page.cpp ;\n'
        'webcpp.lane browser : page.output ;\n')
    oracle_library(root, 'beta')
    # Every entry names its job and its image, which the job reads from here alone, and its kind,
    # by which it has Node: an oracle runs its original with it, and the lanes of programs alone
    # need none.
    alpha = [{'library': 'alpha', 'lane': 'browser', 'directories': ['libs/alpha/example/browser'],
              'kind': 'programs', 'name': 'Own lane (alpha, browser)', 'os': 'ubuntu-24.04',
              'wasm': False, 'emsdk': False, 'node': False,
              'cc': 'clang-18', 'cxx': 'clang++-18', 'external': False,
              'chrome': False, 'firefox': False, 'apt': []},
             {'library': 'alpha', 'lane': 'http', 'directories': ['libs/alpha/test'],
              'kind': 'programs', 'name': 'Own lane (alpha, http)', 'os': 'ubuntu-24.04',
              'wasm': False, 'emsdk': False, 'node': False,
              'cc': 'clang-18', 'cxx': 'clang++-18', 'external': False,
              'chrome': False, 'firefox': False, 'apt': []}]
    beta = [{'library': 'beta', 'lane': 'oracle', 'directories': ['libs/beta/test/oracle'],
             'kind': 'original', 'name': 'Own lane (beta, oracle)', 'os': 'ubuntu-24.04',
             'wasm': False, 'emsdk': False, 'node': True,
             'cc': 'clang-18', 'cxx': 'clang++-18', 'external': False,
             'chrome': False, 'firefox': False, 'apt': []}]
    assert own_lanes(root) == alpha + beta
    assert own_lanes(root, '--library', 'beta') == beta
    assert own_lanes(root, '--library', 'demo') == []
    # A library that does not exist is no library without own lanes: it fails as the plan's
    # --library does, by name, and prints no matrix.
    result = run(root, 'own-lanes', '--library', 'nothing')
    assert result.returncode == 2, (result.returncode, result.stdout, result.stderr)
    assert 'libs/nothing is no library of libs/' in result.stderr, result.stderr
    assert result.stdout == '', result.stdout
    # What the job runs, b2 -a <directory>//<lane>, is built from these words alone, and what it
    # sets up from the kind: a line that is not four or five of them, whose directory is not the
    # library's, or whose target or kind is none, fails the listing.
    form = 'not "<library> <lane> <directory> [<target>] <kind>"'
    for printed, named in (('alpha http programs', form),
                           ('alpha http libs/alpha/test', form),
                           ('alpha http libs/beta/test programs', 'not in libs/alpha/test or'),
                           ('alpha http; libs/alpha/test programs', form),
                           ('alpha http libs/alpha/test wasm programs', 'wasm is not a target'),
                           ('alpha http libs/alpha/test wasip2',
                            'wasip2 is not a kind; the kinds are original, programs'),
                           ('alpha http libs/alpha/test wasip2 node',
                            'node is not a kind; the kinds are original, programs'),
                           ('alpha http libs/alpha/test wasip2 wasip3 programs', form)):
        try:
            matrix.parsed_own_lanes(printed)
        except matrix.Failure as failure:
            assert named in str(failure), (printed, failure)
        else:
            raise AssertionError(f'{printed!r} was read as an own lane')


def test_own_lanes_on_targets(root):
    # A lane that names targets is an entry per target, one job, which runs it in every directory
    # of the library that declares it there, and says what the job sets up and the name of the
    # XML it writes: <target>.<library>.<lane>.
    boost_only(root)
    harness.add_library(root, 'alpha',
                        'import webcpp ;\n'
                        'webcpp.targets native wasip2 wasip3 ;\n'
                        'webcpp.run plain : plain.cpp ;\n'
                        'webcpp.lane http : plain : wasip3 wasip2 ;\n',
                        {'plain.cpp': 'int main() {}\n'})
    (root / 'libs/alpha/example').mkdir()
    (root / 'libs/alpha/example/Jamfile').write_text(
        'import webcpp ;\n'
        'webcpp.targets native wasip2 ;\n'
        'webcpp.example page.cpp ;\n'
        'webcpp.lane http : page.output : native wasip2 ;\n')
    oracle_library(root, 'beta')
    # A lane of programs alone, a served one on wasip2 or wasip3 among them, needs no Node.
    alpha = [{'library': 'alpha', 'lane': 'http', 'directories': ['libs/alpha/example'],
              'platform': 'native', 'id': 'native.alpha.http', 'kind': 'programs',
              'name': 'Own lane (alpha, http, native)', 'os': 'ubuntu-24.04', 'wasm': False,
              'emsdk': False, 'node': False,
              'cc': 'clang-18', 'cxx': 'clang++-18', 'external': False,
              'chrome': False, 'firefox': False, 'apt': []},
             {'library': 'alpha', 'lane': 'http',
              'directories': ['libs/alpha/example', 'libs/alpha/test'], 'platform': 'wasip2',
              'id': 'wasip2.alpha.http', 'kind': 'programs', 'name': 'Own lane (alpha, http, '
              'wasip2)', 'os': 'ubuntu-24.04', 'wasm': True, 'emsdk': False, 'node': False,
              'cc': '', 'cxx': '', 'external': False,
              'chrome': False, 'firefox': False, 'apt': []},
             {'library': 'alpha', 'lane': 'http', 'directories': ['libs/alpha/test'],
              'platform': 'wasip3', 'id': 'wasip3.alpha.http', 'kind': 'programs',
              'name': 'Own lane (alpha, http, wasip3)', 'os': 'ubuntu-24.04', 'wasm': True,
              'emsdk': False, 'node': False, 'cc': '', 'cxx': '', 'external': False,
              'chrome': False, 'firefox': False, 'apt': []}]
    beta = {'library': 'beta', 'lane': 'oracle', 'directories': ['libs/beta/test/oracle'],
            'kind': 'original', 'name': 'Own lane (beta, oracle)', 'os': 'ubuntu-24.04',
            'wasm': False, 'emsdk': False, 'node': True,
            'cc': 'clang-18', 'cxx': 'clang++-18', 'external': False,
            'chrome': False, 'firefox': False, 'apt': []}
    assert own_lanes(root) == [*alpha, beta]
    assert own_lanes(root, '--library', 'alpha') == alpha
    assert run(root, 'own-lanes', '--library', 'beta').stdout == (
        '{"include":[{"library":"beta","lane":"oracle","directories":["libs/beta/test/oracle"],'
        '"kind":"original","name":"Own lane (beta, oracle)","os":"ubuntu-24.04","wasm":false,'
        '"emsdk":false,"node":true,"cc":"clang-18","cxx":"clang++-18","external":false,'
        '"chrome":false,"firefox":false,"apt":[]}]}\n')
    # Each entry is read back as the lane it is, and runs in each of its directories.
    for entry in alpha:
        own = matrix.parsed_own_lane(json.dumps(entry))
        assert own_lane_entry_of(own) == entry, (own, entry)
        assert own.requests == [f'{directory}//http' for directory in entry['directories']]
    # An own lane on emscripten shares the emscripten lane's setup, emsdk and Node, which runs its
    # programs, whatever its kind; a driven test on native has Node for its driver, the version
    # the CI pins rather than the image's.
    harness.add_library(root, 'gamma',
                        'import webcpp ;\n'
                        'webcpp.targets native emscripten ;\n'
                        'webcpp.original node ;\n'
                        'webcpp.run plain : plain.cpp ;\n'
                        'webcpp.drive driven : plain.cpp : : drive.mjs ;\n'
                        'webcpp.lane browser : plain : emscripten ;\n'
                        'webcpp.lane driver : driven : native emscripten ;\n',
                        {'plain.cpp': 'int main() {}\n', 'drive.mjs': '',
                         'package.json': '{}\n', 'package-lock.json': '{}\n'})
    gamma = [{'library': 'gamma', 'lane': 'browser', 'directories': ['libs/gamma/test'],
              'platform': 'emscripten', 'id': 'emscripten.gamma.browser', 'kind': 'programs',
              'name': 'Own lane (gamma, browser, emscripten)', 'os': 'ubuntu-24.04',
              'wasm': False, 'emsdk': True, 'node': True, 'cc': '', 'cxx': '', 'external': False,
              'chrome': False, 'firefox': False, 'apt': []},
             {'library': 'gamma', 'lane': 'driver', 'directories': ['libs/gamma/test'],
              'platform': 'emscripten', 'id': 'emscripten.gamma.driver', 'kind': 'original',
              'name': 'Own lane (gamma, driver, emscripten)', 'os': 'ubuntu-24.04',
              'wasm': False, 'emsdk': True, 'node': True, 'cc': '', 'cxx': '', 'external': False,
              'chrome': False, 'firefox': False, 'apt': []},
             {'library': 'gamma', 'lane': 'driver', 'directories': ['libs/gamma/test'],
              'platform': 'native', 'id': 'native.gamma.driver', 'kind': 'original',
              'name': 'Own lane (gamma, driver, native)', 'os': 'ubuntu-24.04', 'wasm': False,
              'emsdk': False, 'node': True,
              'cc': 'clang-18', 'cxx': 'clang++-18', 'external': False,
              'chrome': False, 'firefox': False, 'apt': []}]
    assert own_lanes(root) == [*alpha, beta, *gamma]
    assert own_lanes(root, '--library', 'gamma') == gamma
    for entry in gamma:
        own = matrix.parsed_own_lane(json.dumps(entry))
        assert own_lane_entry_of(own) == entry, (own, entry)
    # Node exactly where the original runs, or where the target's own lane has it.
    assert [entry['id'] for entry in own_lanes(root) if not entry['node']] == [
        'native.alpha.http', 'wasip2.alpha.http', 'wasip3.alpha.http'], own_lanes(root)
    # A target the job cannot set up fails the listing by name, rather than run natively; every
    # target has a lane today, so the case is made by leaving emscripten's out.
    original = matrix.OWN_LANE_BASES
    matrix.OWN_LANE_BASES = {target: lane for target, lane in original.items()
                             if target != 'emscripten'}
    try:
        matrix.own_lane_base('emscripten')
    except matrix.Failure as failure:
        assert failure.status == 2, failure.status
        assert str(failure) == ('an own lane on emscripten needs a lane of that target to share '
                                'its setup with, and the CI has none'), failure
    else:
        raise AssertionError('an own lane was set up on a target without a lane')
    finally:
        matrix.OWN_LANE_BASES = original


def oracle_library(root: Path, name: str) -> None:
    """Adds to root the library name, whose oracle declares its twins and its lane oracle over
    them: a lane of the kind original."""
    harness.add_library(root, name, 'import webcpp ;\n', {})
    oracle = root / 'libs' / name / 'test/oracle'
    oracle.mkdir()
    for lockfile in ('package.json', 'package-lock.json'):
        (oracle / lockfile).write_text('{}\n')
    (oracle / 'Jamfile').write_text('import webcpp ;\n'
                                    'webcpp.original node ;\n'
                                    'webcpp.twins ../../example : twins : .mjs ;\n'
                                    'webcpp.lane oracle : twins ;\n')


def own_lane_entry_of(own: matrix.OwnLane) -> dict:
    """The entry of the own-lanes matrix of own, as own-lanes prints it."""
    return json.loads(json.dumps(matrix.own_lane_entry(own)))


def test_an_own_lanes_command(root):
    config = root / 'config.jam'
    oracle = matrix.parsed_own_lanes('beta oracle libs/beta/test/oracle original')[0]
    # Without a target, as an oracle runs: Clang 18, from scratch, its exit status the verdict.
    assert matrix.own_lane_command(oracle, config, None, ['--build-dir=bin/x']) == [
        'b2', f'--user-config={config}', '-a', 'toolset=clang-18', '--build-dir=bin/x',
        'libs/beta/test/oracle//oracle']
    # On a target, as that target's lane runs: its toolset and options, and the XML the report
    # reads; in each directory that declares it there.
    served = matrix.parsed_own_lanes('alpha http libs/alpha/test wasip2 programs\n'
                                     'alpha http libs/alpha/example wasip2 programs')
    assert len(served) == 1, served
    # One lane, whose directories hold programs alone in one and the original in another, runs
    # the original.
    mixed = matrix.parsed_own_lanes('alpha http libs/alpha/test wasip2 programs\n'
                                    'alpha http libs/alpha/example wasip2 original')
    assert [lane.kind for lane in mixed] == ['original'], mixed
    xml = Path('bin/ci/wasip2.alpha.http.xml')
    assert matrix.own_lane_command(served[0], config, xml, []) == [
        'b2', f'--user-config={config}', '-a', '--dump-tests', f'--out-xml={xml}',
        'toolset=clang-wasip2', 'testing.launcher=tools/boost/asio-wasip2/run.sh',
        'libs/alpha/example//http',
        'libs/alpha/test//http']
    # On emscripten, as the emscripten lane runs: its toolset, and no launcher.
    driven = matrix.parsed_own_lanes('alpha driver libs/alpha/test/driver emscripten original')
    xml = Path('bin/ci/emscripten.alpha.driver.xml')
    assert matrix.own_lane_command(driven[0], config, xml, []) == [
        'b2', f'--user-config={config}', '-a', '--dump-tests', f'--out-xml={xml}',
        'toolset=emscripten', 'libs/alpha/test/driver//driver']
    # No library of libs/ needs an external library today, so no own lane requires one (the
    # machinery has its own case, with a stand-in library).
    interop = matrix.parsed_own_lanes('trystero interop libs/trystero/test/oracle native original')
    command = matrix.own_lane_command(interop[0], config, xml, [])
    assert 'webcpp-require-external=on' not in command, command
    oracle_command = matrix.own_lane_command(oracle, config, None, [])
    assert 'webcpp-require-external=on' not in oracle_command, oracle_command
    # The lane the job sets up for each target runs on the own-lanes job's image, and the native
    # one is the oracle's Clang 18.
    for target, lane_id in (('native', 'clang-18'), ('wasip2', 'wasip2'), ('wasip3', 'wasip3'),
                            ('emscripten', 'emscripten')):
        lane = matrix.own_lane_base(target)
        assert (lane.id, lane.os) == (lane_id, 'ubuntu-24.04'), lane


def test_beast_browser_lanes_cover_policies_and_exception_modes(root):
    config = root / 'config.jam'
    options = ['exception-handling=on,off', 'webcpp-beast-unsupported=error,ignore']
    for name in ('browser', 'browser-node'):
        own = matrix.parsed_own_lanes(
            f'beast {name} libs/beast/test/browser emscripten original')[0]
        xml = root / f'{own.id}.xml'
        command = matrix.own_lane_command(own, config, xml, ['-j2'])
        assert command == [
            'b2', f'--user-config={config}', '-a', '--dump-tests', f'--out-xml={xml}',
            'toolset=emscripten', *options, '-j2', f'libs/beast/test/browser//{name}'], command
    # The policy is Beast-specific; application lanes select their own exception mode.
    for declaration in ('asio browser libs/asio/test/browser emscripten original',
                        'beast applications-browser libs/beast/test/applications/browser '
                        'emscripten original',
                        'beast browser libs/beast/test/browser native original'):
        own = matrix.parsed_own_lanes(declaration)[0]
        command = matrix.own_lane_command(own, config, root / 'other.xml', [])
        assert all(option not in command for option in options), command


def test_asio_capability_lanes_cover_suspension_and_exception_modes(root):
    # These direct-source drivers need the CI request to expand their profiles.
    harness.add_library(root, 'asio',
                        'import webcpp ;\nwebcpp.targets emscripten wasip2 ;\n'
                        'webcpp.original python3 ;\n'
                        'webcpp.drive worker : pass.cpp : : driver.py : : emscripten ;\n'
                        'webcpp.drive exception : pass.cpp : <exception-handling>on\n'
                        '  : driver.py : : emscripten ;\n'
                        'webcpp.drive tls : pass.cpp : : driver.py : : wasip2 ;\n'
                        'webcpp.lane browser-workers : worker : emscripten ;\n'
                        'webcpp.lane browser-worker-exceptions : exception : emscripten ;\n'
                        'webcpp.lane browser-concurrency-hint : worker : emscripten ;\n'
                        'webcpp.lane wasip2-tls : tls : wasip2 ;\n',
                        {'pass.cpp': 'int main() {}\n', 'driver.py': '',
                         'package.json': '{}\n', 'package-lock.json': '{}\n'})
    entries = own_lanes(root, '--library', 'asio')
    assert {entry['id'] for entry in entries} == {
        'emscripten.asio.browser-workers', 'emscripten.asio.browser-worker-exceptions',
        'emscripten.asio.browser-concurrency-hint', 'wasip2.asio.wasip2-tls'}, entries
    expected = {
        'browser-concurrency-hint': ['toolset=emscripten', 'webcpp-suspend=jspi,asyncify',
                                     'exception-handling=on,off'],
        'browser-workers': ['toolset=emscripten', 'webcpp-suspend=jspi,asyncify',
                            'exception-handling=on,off'],
        'browser-worker-exceptions': ['toolset=emscripten', 'webcpp-suspend=jspi,asyncify',
                                      'exception-handling=on'],
        'wasip2-tls': ['toolset=clang-wasip2',
                       'testing.launcher=tools/boost/asio-wasip2/run.sh',
                       'exception-handling=on,off'],
    }
    for entry in entries:
        own = matrix.parsed_own_lane(json.dumps(entry))
        command = matrix.own_lane_command(own, root / 'config.jam', root / 'lane.xml', [])
        assert command[5:] == [*expected[own.lane],
                               f'libs/asio/test//{own.lane}'], command


def test_openssl_upstream_lanes_use_the_windows_builds(root):
    # Exercise the public planner and command builder. A native-only lane used
    # to select Linux even when its purpose was to validate the MSVC recipe.
    own = matrix.parsed_own_lanes(
        'asio openssl-upstream-msvc-14.5 libs/asio/test/tls native original')[0]
    entry = own_lane_entry_of(own)
    base = next(lane for lane in matrix.LANES if lane.id == 'msvc-14.5')
    assert entry['os'] == base.os, entry
    command = matrix.own_lane_command(own, root / 'config.jam', root / 'test.xml', [])
    assert f'toolset={base.toolset}' in command, command
    assert all(option in command for option in matrix.MSVC_OPTIONS), command
    assert matrix.parsed_own_lane(json.dumps(entry)) == own
    ordinary = matrix.parsed_own_lanes(
        'asio openssl-upstream libs/asio/test/tls native original')[0]
    assert own_lane_entry_of(ordinary)['os'] == 'ubuntu-24.04'


def test_a_wasip3_lane_can_bind_a_loopback_socket(root):
    # Run the planned lane, including its launcher: Wasmtime refuses even a loopback bind
    # without an explicit network grant, which a successful compile cannot establish.
    harness.add_library(root, 'network',
                        'import webcpp ;\nwebcpp.targets wasip3 ;\n'
                        'webcpp.run loopback : loopback.cpp ;\n', {
                            'loopback.cpp': r'''#include <arpa/inet.h>
#include <sys/socket.h>
#include <unistd.h>

int main() {
    int const descriptor = socket(AF_INET, SOCK_STREAM, 0);
    if (descriptor < 0) return 1;
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    int const result = bind(descriptor, reinterpret_cast<sockaddr*>(&address), sizeof(address));
    close(descriptor);
    return result == 0 ? 0 : 1;
}
'''})
    (root / 'libs/network/example').mkdir()
    (root / 'libs/network/example/Jamfile').write_text(
        'import webcpp ;\nwebcpp.targets wasip3 ;\n')
    boost_only(root)
    (root / '.local/wasi-sdk').symlink_to((matrix.ROOT / '.local/wasi-sdk').resolve())
    entries = planned(root, '--library', 'network')
    assert len(entries) == 1 and entries[0]['id'] == 'wasip3', entries
    result = run(root, 'lane', json.dumps(entries[0]))
    assert result.returncode == 0, (result.stdout[-4000:], result.stderr)
    # --out-xml makes b2 return success on a test failure: read the verdict as CI does.
    result = subprocess.run([
        sys.executable, str(root / 'tools/report/report.py'), '--lane',
        f'wasip3={root / "bin/ci/wasip3.xml"}', '--out', str(root / 'report')],
        capture_output=True, text=True, check=False)
    assert result.returncode == 0, (result.stdout, result.stderr)


def test_an_own_lane_on_a_target_writes_its_xml_and_the_report_merges_it(root):
    jamfile = root / 'libs/demo/test/Jamfile'
    jamfile.write_text(jamfile.read_text() + 'webcpp.lane served : pass : wasip2 ;\n')
    config = boost_only(root)
    # wasi-sdk where the CI's action installs it, which the lane's toolset is registered against.
    (root / '.local/wasi-sdk').symlink_to((matrix.ROOT / '.local/wasi-sdk').resolve())
    entry = own_lanes(root, '--library', 'demo')
    assert [lane['id'] for lane in entry] == ['wasip2.demo.served'], entry
    output = root / 'github-output'
    output.write_text('')
    result = run(root, 'own-lane', json.dumps(entry[0]), '--', '--build-dir=bin/own',
                 github_output=output)
    assert result.returncode == 0, (result.returncode, result.stdout[-4000:], result.stderr)
    xml = root.resolve() / 'bin/ci/wasip2.demo.served.xml'
    printed = (f'own lane wasip2.demo.served: b2 '
               f'{shlex.quote(f"--user-config={config.resolve()}")} -a --dump-tests '
               f'{shlex.quote(f"--out-xml={xml}")} toolset=clang-wasip2 '
               'testing.launcher=tools/boost/asio-wasip2/run.sh '
               '--build-dir=bin/own libs/demo/test//served\n')
    assert result.stdout.startswith(printed), (printed, result.stdout[:2000])
    assert output.read_text().splitlines() == ['lane=wasip2.demo.served',
                                               f'xml={xml.as_posix()}'], output.read_text()
    lanes = root / 'downloaded'
    (lanes / 'lane-wasip2.demo.served').mkdir(parents=True)
    xml.rename(lanes / 'lane-wasip2.demo.served' / xml.name)
    own = json.dumps({'include': entry})
    report = run(root, 'report', '--plan', '{"include":[]}', '--own-lanes', own, '--lanes',
                 str(lanes), '--out', str(root / 'report'))
    # The lane is a column of the matrix under its own name, and its test passed there.
    assert report.returncode == 0, (report.returncode, report.stdout, report.stderr)
    page = (root / 'report/demo.html').read_text()
    assert 'data-lane="wasip2.demo.served"' in page, page[:2000]
    # An own lane on a target that wrote no XML fails the report by name, as a lane does.
    (lanes / 'lane-wasip2.demo.served' / xml.name).unlink()
    report = run(root, 'report', '--plan', '{"include":[]}', '--own-lanes', own, '--lanes',
                 str(lanes), '--out', str(root / 'report-missing'))
    assert report.returncode == 2, (report.returncode, report.stdout, report.stderr)
    assert ('the lane wasip2.demo.served (Own lane (demo, served, wasip2)) wrote no XML') in (
        report.stderr), report.stderr


def test_an_own_lanes_failing_served_test_fails_the_report(root):
    # An own lane whose served test answers other than its transcript writes its XML as one that
    # passes does, b2 exiting 0, and the report fails, naming the test under the lane's id, as a
    # run failure.
    shutil.copytree(harness.FIXTURES / 'component_demo', root / 'libs/component_demo',
                    ignore=harness.built)
    harness.link_wasi_tools(root)
    jamfile = root / 'libs/component_demo/test/Jamfile'
    jamfile.write_text(jamfile.read_text() + 'webcpp.lane served : answers : wasip2 wasip3 ;\n')
    harness.replace(root / 'libs/component_demo/test/answers.expected', 'HTTP/1.1 404 Not Found',
                    'HTTP/1.1 405 Method Not Allowed')
    boost_only(root)
    entry = [lane for lane in own_lanes(root, '--library', 'component_demo')
             if lane.get('id') == 'wasip2.component_demo.served']
    assert len(entry) == 1, own_lanes(root, '--library', 'component_demo')
    result = run(root, 'own-lane', json.dumps(entry[0]), '--', '--build-dir=bin/own')
    assert result.returncode == 0, (result.returncode, result.stdout[-4000:], result.stderr)
    lanes = root / 'downloaded' / 'lane-wasip2.component_demo.served'
    lanes.mkdir(parents=True)
    xml = root.resolve() / 'bin/ci/wasip2.component_demo.served.xml'
    xml.rename(lanes / xml.name)
    report = run(root, 'report', '--plan', '{"include":[]}', '--own-lanes',
                 json.dumps({'include': entry}), '--lanes', str(lanes.parent), '--out',
                 str(root / 'report'))
    assert report.returncode == 1, (report.returncode, report.stdout, report.stderr)
    assert 'report: wasip2.component_demo.served: component_demo/answers: run' in (
        report.stderr), report.stderr


def test_a_lane_is_named_by_the_compiler_version(root):
    compiler = root / 'fake clang++'
    compiler.write_text('#!/bin/sh\necho 21.0.0\n')
    compiler.chmod(compiler.stat().st_mode | stat.S_IXUSR)
    apple = next(lane for lane in matrix.LANES if lane.id == 'apple-clang')
    lane = matrix.resolved(matrix.replace(apple, detect=str(compiler)))
    assert (lane.lane, lane.toolset) == ('clang-darwin-21', 'clang-21'), lane
    assert lane.using == 'using clang : 21 : clang++ ;', lane.using
    wasip2 = matrix.resolved(next(lane for lane in matrix.LANES if lane.id == 'wasip2'))
    assert f'using clang : wasip2 : "{matrix.ROOT.as_posix()}/.local/wasi-sdk"/bin/clang++\n' in (
        wasip2.using), wasip2.using
    emscripten = matrix.resolved(next(lane for lane in matrix.LANES if lane.id == 'emscripten'))
    assert (emscripten.lane, emscripten.toolset) == ('emscripten', 'emscripten'), emscripten
    assert (f'using emscripten : : "{matrix.ROOT.as_posix()}/.local/emsdk"/upstream/emscripten/'
            f'em++ : <nodejs>"{matrix.ROOT.as_posix()}/.local/emscripten/node" ;') in (
                emscripten.using.splitlines()), emscripten.using
    # Registered once, after what the file holds.
    config = root / 'config.jam'
    config.write_text('using boost : 1.93 ;')
    matrix.register(lane, config)
    matrix.register(lane, config)
    assert config.read_text() == 'using boost : 1.93 ;\nusing clang : 21 : clang++ ;\n', (
        config.read_text())
    command = matrix.lane_command(matrix.replace(lane, projects=('libs/x/test',)), config,
                                  Path('bin/ci/clang-darwin-21.xml'), ['--build-dir=bin/lane'])
    assert command == ['b2', f'--user-config={config}', '-a', '--dump-tests',
                       '--out-xml=bin/ci/clang-darwin-21.xml', 'toolset=clang-21',
                       '--build-dir=bin/lane', 'libs/x/test'], command
    broken = root / 'broken'
    broken.write_text('#!/bin/sh\nexit 3\n')
    broken.chmod(broken.stat().st_mode | stat.S_IXUSR)
    try:
        matrix.resolved(matrix.replace(apple, detect=str(broken)))
    except matrix.Failure as failure:
        assert 'no version to name the lane by' in str(failure), failure
    else:
        raise AssertionError('a compiler without a version named a lane')


def test_abbreviated_paths_keep_the_lane_name(root):
    # The MSVC lane passes --abbreviate-paths, against Windows's MAX_PATH, and b2 then abbreviates
    # each word of the toolset directory (clang-darwin-21 is clng-drwn-21): the lane's name must
    # be what b2 makes of it, or the report refuses the lane.
    abbreviating = [lane for lane in matrix.LANES if '--abbreviate-paths' in lane.options]
    assert [lane.id for lane in abbreviating] == ['msvc-14.5'], abbreviating
    names = [lane.lane for lane in abbreviating]
    (root / 'probe').mkdir()
    (root / 'probe/Jamroot').write_text(
        'import string ;\n'
        f'for local name in {" ".join(names)}\n'
        '{\n'
        '    local words ;\n'
        '    for local word in [ MATCH "^([^-]*)-(.*)$" : $(name) ]\n'
        '    {\n'
        '        words += [ string.abbreviate $(word) ] ;\n'
        '    }\n'
        '    ECHO "abbreviated $(name) $(words:J=-)" ;\n'
        '}\n')
    result = subprocess.run(['b2', '-n'], cwd=root / 'probe', capture_output=True, text=True,
                            check=False)
    found = re.findall(r'^abbreviated (\S+) (\S+)$', result.stdout, re.MULTILINE)
    assert len(found) == len(names), result.stdout
    for name, abbreviated in found:
        assert abbreviated == name, (name, abbreviated)
    # And it does change another lane's: a clang lane could not take the option as it is.
    (root / 'probe/Jamroot').write_text('import string ;\nECHO [ string.abbreviate clang ] ;\n')
    clang = subprocess.run(['b2', '-n'], cwd=root / 'probe', capture_output=True, text=True,
                           check=False)
    assert clang.stdout.startswith('clng'), clang.stdout


def test_register_writes_the_lanes_toolsets_in_order(root):
    config = boost_only(root)
    before = config.read_text()
    result = run(root, 'register', 'clang-18', 'wasip2', '--user-config', str(config))
    assert result.returncode == 0, (result.returncode, result.stderr)
    registered = config.read_text()
    assert registered.startswith(before), registered
    lines = registered[len(before):].splitlines()
    assert lines[0] == 'using clang : 18 : clang++-18 ;', lines
    # wasi-sdk's directory is one word of Jam, quoted, though the scratch superproject's path holds
    # a space: a lane registered there builds (test_an_own_lane_on_a_target_writes_its_xml...).
    # The build is given it as WASI_SDK too.
    wasi_sdk = f'"{root.resolve().as_posix()}/.local/wasi-sdk"'
    assert lines[1:4] == [f'local wasi-sdk = {wasi_sdk} ;',
                          f'modules.poke : WASI_SDK : {wasi_sdk} ;',
                          f'using clang : wasip2 : {wasi_sdk}/bin/clang++'], lines
    assert lines[-1].endswith(' ;') and not any(line.endswith(' ;') for line in lines[3:-1]), lines
    unknown = run(root, 'register', 'clang-99', '--user-config', str(config))
    assert unknown.returncode == 2, (unknown.returncode, unknown.stderr)
    assert 'no lane clang-99; the lanes are gcc-14, gcc-15' in unknown.stderr, unknown.stderr


def region(jam: Path, tag: str) -> str:
    """The lines of jam between `# tag::<tag>[]` and `# end::<tag>[]`."""
    return jam.read_text().split(f'# tag::{tag}[]\n')[1].split(f'# end::{tag}[]')[0]


def test_the_wasm_toolsets_come_from_wasi_sdk_jam(root):
    # tools/ci/wasi-sdk.jam holds the lines that name wasi-sdk's directory and give it to the
    # build as WASI_SDK, and those that register each WASI toolset against $(wasi-sdk), each
    # between `# tag::<target>[]` and `# end::<target>[]`, and the documentation shows them from
    # there; register writes the first, once, and a lane's, with wasi-sdk's directory in place of
    # /path/to/wasi-sdk and of $(wasi-sdk).
    jam = root / 'tools/ci/wasi-sdk.jam'
    wasi_sdk = f'"{root.resolve().as_posix()}/.local/wasi-sdk"'
    sdk = region(jam, 'wasi-sdk')
    assert sdk == ('local wasi-sdk = /path/to/wasi-sdk ;\n'
                   'modules.poke : WASI_SDK : $(wasi-sdk) ;\n'), sdk
    sdk = sdk.replace('/path/to/wasi-sdk', wasi_sdk).replace('$(wasi-sdk)', wasi_sdk)
    regions = {}
    for target in ('wasip2', 'wasip3'):
        regions[target] = region(jam, target)
        assert regions[target].startswith(f'using clang : {target} : $(wasi-sdk)/bin/clang++\n'), (
            regions[target])
        assert f'<cxxflags>--target=wasm32-{target}' in regions[target], regions[target]
        regions[target] = regions[target].replace('$(wasi-sdk)', wasi_sdk)
        config = boost_only(root)
        before = config.read_text()
        for _ in range(2):
            result = run(root, 'register', target, '--user-config', str(config))
            assert result.returncode == 0, (result.returncode, result.stderr)
        # Once, after what the file held.
        assert config.read_text() == before + sdk + regions[target], config.read_text()
    # Two WASI lanes share the lines of wasi-sdk, written once.
    config = boost_only(root)
    before = config.read_text()
    result = run(root, 'register', 'wasip2', 'wasip3', '--user-config', str(config))
    assert result.returncode == 0, (result.returncode, result.stderr)
    assert config.read_text() == before + sdk + regions['wasip2'] + regions['wasip3'], (
        config.read_text())
    # The file is read, not a copy of it: a flag added there is registered.
    harness.replace(jam, '<linkflags>--target=wasm32-wasip2',
                    '<linkflags>--target=wasm32-wasip2 <linkflags>-Wl,--probe')
    config = boost_only(root)
    result = run(root, 'register', 'wasip2', '--user-config', str(config))
    assert result.returncode == 0, (result.returncode, result.stderr)
    assert '<linkflags>-Wl,--probe' in config.read_text(), config.read_text()
    # A file that does not hold a target's lines fails what registers that target, naming the
    # file and the tag, and nothing else: the module loads, for an importer too, and the plan,
    # which registers nothing, is made.
    harness.replace(jam, '# tag::wasip3[]', '# tag::other[]')
    imported = subprocess.run([sys.executable, '-c', 'import matrix'], cwd=root / 'tools/ci',
                              capture_output=True, text=True, check=False)
    assert imported.returncode == 0, (imported.returncode, imported.stderr)
    config = boost_only(root)
    assert [lane['id'] for lane in planned(root, '--library', 'demo')] == NATIVE + [
        'wasip2', 'wasip3']
    result = run(root, 'register', 'wasip2', 'wasip3', '--user-config', str(config))
    assert result.returncode == 2 and result.stdout == '', (result.returncode, result.stdout)
    assert f'{jam.resolve()} holds no lines tag::wasip3[] to end::wasip3[]' in result.stderr, (
        result.stderr)
    harness.replace(jam, '# tag::wasi-sdk[]', '# tag::sdk[]')
    result = run(root, 'register', 'wasip2', '--user-config', str(config))
    assert result.returncode == 2, (result.returncode, result.stderr)
    assert f'{jam.resolve()} holds no lines tag::wasi-sdk[] to end::wasi-sdk[]' in (
        result.stderr), result.stderr


def test_the_emscripten_toolset_comes_from_emsdk_jam(root):
    # tools/ci/emsdk.jam holds the lines that name the emsdk's directory and the node that runs a
    # program, and those that register b2's emscripten toolset against them, between
    # `# tag::<region>[]` and `# end::<region>[]`, and the documentation shows them from there;
    # register writes both, once, with the directory where tools/ci/actions/emsdk installs the
    # emsdk in place of /path/to/emsdk and of $(emsdk), and the node wrapper it installs in place
    # of /path/to/node and of $(node), each quoted: the scratch superproject's path holds a space.
    jam = root / 'tools/ci/emsdk.jam'
    emsdk = f'"{root.resolve().as_posix()}/.local/emsdk"'
    node = f'"{root.resolve().as_posix()}/.local/emscripten/node"'
    sdk = region(jam, 'emsdk')
    assert sdk == 'local emsdk = /path/to/emsdk ;\nlocal node = /path/to/node ;\n', sdk
    toolset = region(jam, 'emscripten')
    assert toolset == ('using emscripten : : $(emsdk)/upstream/emscripten/em++ : '
                       '<nodejs>$(node) ;\n'), toolset

    def filled(text: str) -> str:
        return (text.replace('/path/to/emsdk', emsdk).replace('$(emsdk)', emsdk)
                .replace('/path/to/node', node).replace('$(node)', node))

    config = boost_only(root)
    before = config.read_text()
    for _ in range(2):
        result = run(root, 'register', 'emscripten', '--user-config', str(config))
        assert result.returncode == 0, (result.returncode, result.stderr)
    # Once, after what the file held.
    assert config.read_text() == before + filled(sdk) + filled(toolset), config.read_text()
    assert config.read_text().splitlines()[-1] == (
        f'using emscripten : : {emsdk}/upstream/emscripten/em++ : <nodejs>{node} ;')
    # Beside the toolsets the lint registers, after them.
    config = boost_only(root)
    before = config.read_text()
    result = run(root, 'register', 'clang-18', 'wasip2', 'wasip3', 'emscripten', '--user-config',
                 str(config))
    assert result.returncode == 0, (result.returncode, result.stderr)
    assert config.read_text().endswith(filled(sdk) + filled(toolset)), config.read_text()
    assert config.read_text().startswith(before + 'using clang : 18 : clang++-18 ;\n')
    # A file that does not hold the lines fails what registers emscripten, naming the file and
    # the tag, and leaves the user-config.jam as it was.
    for tag in ('emscripten', 'emsdk'):
        harness.replace(jam, f'# tag::{tag}[]', '# tag::other[]')
        config = boost_only(root)
        before = config.read_text()
        result = run(root, 'register', 'clang-18', 'emscripten', '--user-config', str(config))
        assert result.returncode == 2 and result.stdout == '', (result.returncode, result.stdout)
        assert f'{jam.resolve()} holds no lines tag::{tag}[] to end::{tag}[]' in (
            result.stderr), result.stderr
        assert config.read_text() == before, config.read_text()
        harness.replace(jam, '# tag::other[]', f'# tag::{tag}[]')


def host_lane(root: Path) -> dict:
    """The demo's lane for the host's clang++, as the plan writes Apple Clang's."""
    system = 'darwin' if sys.platform == 'darwin' else 'linux'
    entry = next(lane for lane in planned(root, '--library', 'demo') if lane['id'] == 'apple-clang')
    entry['lane'] = f'clang-{system}-{{version}}'
    return entry


def boost_only(root: Path) -> Path:
    """Keep the Boost action's header and source settings before registering toolsets."""
    settings = harness.user_config(harness.ROOT).read_text()
    lines = harness.USING_BOOST.findall(settings)
    # Boost.JSON links Boost.Charconv, which the build compiles from these sources.
    source = harness.POKE_BOOST_SOURCE.search(settings)
    if source:
        lines.append(source.group(0).strip())
    harness.configure(root, ''.join(f'{line}\n' for line in lines))
    return root / '.local/user-config.jam'


def test_a_lane_writes_its_xml_and_the_report_merges_it(root):
    entry = host_lane(root)
    config = boost_only(root)
    output = root / 'github-output'
    output.write_text('')
    result = run(root, 'lane', json.dumps(entry), '--', '--build-dir=bin/lane',
                 github_output=output)
    assert result.returncode == 0, (result.returncode, result.stdout[-4000:], result.stderr)
    version = matrix.major_version('clang++')
    name = entry['lane'].replace('{version}', version)
    xml = root.resolve() / 'bin/ci' / f'{name}.xml'
    printed = (f'lane {name}: b2 {shlex.quote(f"--user-config={config.resolve()}")} -a '
               f'--dump-tests {shlex.quote(f"--out-xml={xml}")} toolset=clang-{version} '
               '--build-dir=bin/lane libs/demo/test libs/demo/example\n')
    assert result.stdout.startswith(printed), (printed, result.stdout[:2000])
    assert f'using clang : {version} : clang++ ;' in config.read_text().splitlines()
    assert xml.is_file(), xml
    assert output.read_text().splitlines() == [f'lane={name}', f'xml={xml.as_posix()}'], (
        output.read_text())
    lanes = root / 'downloaded'
    (lanes / 'lane-apple-clang').mkdir(parents=True)
    xml.rename(lanes / 'lane-apple-clang' / xml.name)
    plan = json.dumps({'include': [entry]})
    report = run(root, 'report', '--plan', plan, '--lanes', str(lanes), '--out',
                 str(root / 'report'))
    # The demo's tests pass, and the lane is a column of the matrix under its own name.
    assert report.returncode == 0, (report.returncode, report.stdout, report.stderr)
    page = (root / 'report/index.html').read_text()
    assert f'data-lane="{name}"' in page, page[:2000]


def test_an_emscripten_lane_writes_its_xml_and_the_report_merges_it(root):
    # The emscripten lane of browser_demo, run as the CI runs it: matrix.py lane registers the
    # toolset against the emsdk and the node wrapper where tools/ci/actions/emsdk installs them,
    # and b2 runs each program with that node. The wrapper refuses b2's probe of
    # --experimental-wasm-threads quietly, so no line of node's complaint reaches the output.
    shutil.copytree(harness.FIXTURES / 'browser_demo', root / 'libs/browser_demo',
                    ignore=harness.built)
    harness.link_emsdk(root)
    wrapper = root / '.local/emscripten/node'
    wrapper.parent.mkdir(parents=True)
    shutil.copy2(root / 'tools/ci/actions/emsdk/node.sh', wrapper)
    config = boost_only(root)
    entry = next(lane for lane in planned(root, '--library', 'browser_demo')
                 if lane['id'] == 'emscripten')
    output = root / 'github-output'
    output.write_text('')
    result = run(root, 'lane', json.dumps(entry), '--', '--build-dir=bin/lane',
                 github_output=output)
    assert result.returncode == 0, (result.returncode, result.stdout[-4000:], result.stderr)
    xml = root.resolve() / 'bin/ci/emscripten.xml'
    printed = (f'lane emscripten: b2 {shlex.quote(f"--user-config={config.resolve()}")} -a '
               f'--dump-tests {shlex.quote(f"--out-xml={xml}")} toolset=emscripten '
               '--build-dir=bin/lane libs/browser_demo/test libs/browser_demo/example\n')
    assert result.stdout.startswith(printed), (printed, result.stdout[:2000])
    assert 'experimental-wasm-threads' not in result.stdout + result.stderr, (
        result.stdout[-4000:], result.stderr)
    assert output.read_text().splitlines() == ['lane=emscripten', f'xml={xml.as_posix()}'], (
        output.read_text())
    lanes = root / 'downloaded'
    (lanes / 'lane-emscripten').mkdir(parents=True)
    xml.rename(lanes / 'lane-emscripten' / xml.name)
    report = run(root, 'report', '--plan', json.dumps({'include': [entry]}), '--lanes',
                 str(lanes), '--out', str(root / 'report'))
    # browser_demo's tests pass under node, and the lane is a column of the matrix.
    assert report.returncode == 0, (report.returncode, report.stdout, report.stderr)
    page = (root / 'report/browser_demo.html').read_text()
    assert 'data-lane="emscripten"' in page, page[:2000]


def test_a_lane_that_cannot_build_fails(root):
    entry = host_lane(root)
    # A user-config.jam that stops b2 as it loads, before it writes any XML.
    harness.configure(root, 'EXIT "a user-config.jam that stops b2" : 1 ;\n')
    output = root / 'github-output'
    output.write_text('')
    result = run(root, 'lane', json.dumps(entry), '--', '--build-dir=bin/lane',
                 github_output=output)
    assert result.returncode == 1, (result.returncode, result.stdout[-2000:], result.stderr)
    assert 'a user-config.jam that stops b2' in result.stdout, result.stdout[-2000:]
    assert 'b2 exited 1' in result.stderr, result.stderr
    # The job's outputs name the lane, and no XML: the upload step has nothing to upload.
    written = output.read_text().splitlines()
    assert any(line.startswith('lane=clang-') for line in written), written
    assert not any(line.startswith('xml=') for line in written), written


def test_the_report_names_a_planned_lane_that_wrote_nothing(root):
    samples = matrix.ROOT / 'tools/report/samples'
    lanes = root / 'downloaded'
    (lanes / 'lane-wasip2').mkdir(parents=True)
    (lanes / 'lane-wasip2' / 'wasip2.xml').write_bytes((samples / 'wasip2-pass.xml').read_bytes())
    entries = [lane for lane in planned(root, '--library', 'demo')
               if lane['id'] in ('wasip2', 'wasip3')]
    report = run(root, 'report', '--plan', json.dumps({'include': entries}), '--lanes',
                 str(lanes), '--out', str(root / 'report'))
    assert report.returncode == 2, (report.returncode, report.stdout, report.stderr)
    assert 'the lane wasip3 (wasm32-wasip3 (wasi-sdk 34, wasmtime 50.0.1)) wrote no XML' in (
        report.stderr), report.stderr
    # The lanes that did write are still reported.
    assert 'data-lane="wasip2"' in (root / 'report/index.html').read_text()


def test_the_lanes_name_their_compilers_and_their_container(_):
    # The compilers an external dependency is built with, the lane's own, and the lanes whose b2
    # runs in a container with no network: GCC 14 and Clang 18 on Ubuntu 24.04.
    by_id = {lane.id: lane for lane in matrix.LANES}
    assert {lane_id: (lane.cc, lane.cxx) for lane_id, lane in by_id.items()} == {
        'gcc-14': ('gcc-14', 'g++-14'), 'gcc-15': ('gcc-15', 'g++-15'),
        'clang-18': ('clang-18', 'clang++-18'), 'clang-22': ('clang-22', 'clang++-22'),
        'apple-clang': ('clang', 'clang++'), 'msvc-14.5': ('', ''),
        'emscripten': ('', ''), 'wasip2': ('', ''), 'wasip3': ('', '')}, by_id
    assert [lane.id for lane in matrix.LANES if lane.container] == ['gcc-14', 'clang-18']
    assert all(by_id[lane_id].os == 'ubuntu-24.04' for lane_id in ('gcc-14', 'clang-18'))
    assert by_id['gcc-14'].name == 'GCC 14 (container, no network)', by_id['gcc-14']
    assert by_id['clang-18'].name == 'Clang 18 (libstdc++, container, no network)', (
        by_id['clang-18'])


EXAMPLE_DEPENDENCIES = {'trystero': ('example',)}
EXAMPLE_VARIABLES = ('EXAMPLE_ROOT',)


@contextlib.contextmanager
def example_externals(root: Path):
    """Pretends that trystero needs a library webcpp does not build, which none does today: the
    machinery stays for a later library, and its cases run against these stand-in declarations,
    in this process and in root's own copy of matrix.py, and nowhere else."""
    saved = matrix.EXTERNAL_DEPENDENCIES, matrix.EXTERNAL_VARIABLES
    script = root / 'tools/ci/matrix.py'
    text = script.read_text()
    patched = text.replace(
        'EXTERNAL_DEPENDENCIES: dict[str, tuple[str, ...]] = {}',
        f'EXTERNAL_DEPENDENCIES = {EXAMPLE_DEPENDENCIES!r}')
    patched = patched.replace('EXTERNAL_VARIABLES: tuple[str, ...] = ()',
                              f'EXTERNAL_VARIABLES = {EXAMPLE_VARIABLES!r}')
    assert 'EXTERNAL_DEPENDENCIES = {' in patched and 'EXTERNAL_VARIABLES = (' in patched, (
        'matrix.py no longer declares both constants as empty')
    script.write_text(patched)
    matrix.EXTERNAL_DEPENDENCIES = EXAMPLE_DEPENDENCIES
    matrix.EXTERNAL_VARIABLES = EXAMPLE_VARIABLES
    try:
        yield
    finally:
        matrix.EXTERNAL_DEPENDENCIES, matrix.EXTERNAL_VARIABLES = saved
        script.write_text(text)


def external_library(root: Path) -> None:
    """Adds to root a library named trystero, as EXAMPLE_DEPENDENCIES names it: native and
    emscripten, and an own lane on each."""
    harness.add_library(root, 'trystero',
                        'import webcpp ;\n'
                        'webcpp.targets native emscripten ;\n'
                        'webcpp.run plain : plain.cpp ;\n'
                        'webcpp.run served : plain.cpp ;\n'
                        'webcpp.lane interop : served : native emscripten ;\n',
                        {'plain.cpp': 'int main() {}\n'})


def test_no_library_needs_an_external_dependency(root):
    # libsecp256k1 is /third_party//secp256k1 (webcpp's build of it), so the real tree has no
    # library webcpp does not build: trystero's lanes and own lanes are not external and the
    # build never requires an external library.
    assert matrix.EXTERNAL_DEPENDENCIES == {}, matrix.EXTERNAL_DEPENDENCIES
    assert matrix.EXTERNAL_VARIABLES == (), matrix.EXTERNAL_VARIABLES
    real = harness.ROOT
    for arguments in (('--library', 'trystero'), ()):
        result = subprocess.run([sys.executable, str(real / 'tools/ci/matrix.py'), 'external',
                                 *arguments], cwd=real, capture_output=True, text=True,
                                check=False, timeout=harness.TIMEOUT)
        assert (result.returncode, result.stdout) == (0, 'false\n'), (
            arguments, result.returncode, result.stdout, result.stderr)
    assert not matrix.needs_external('trystero')
    boost_only(root)
    external_library(root)
    assert not any(lane['external'] for lane in planned(root, '--library', 'trystero'))
    entries = own_lanes(root, '--library', 'trystero')
    assert [(entry['id'], entry['external']) for entry in entries] == [
        ('emscripten.trystero.interop', False), ('native.trystero.interop', False)], entries
    for command in (matrix.own_lane_command(matrix.parsed_own_lane(json.dumps(entry)),
                                            root / 'config.jam', None, [])
                    for entry in entries):
        assert 'webcpp-require-external=on' not in command, command
        assert not any(word.startswith('-sSECP256K1') for word in command), command


def test_a_lane_of_a_library_with_external_dependencies_says_so(root):
    # The machinery stays for a later library: a lane or an own lane that builds a library of
    # EXTERNAL_DEPENDENCIES says external, and no other does.
    boost_only(root)
    with example_externals(root):
        # Asio builds the pinned OpenSSL sources through its B2 dependency.
        assert not matrix.needs_external('asio')
        assert not any(lane['external'] for lane in planned(root)), planned(root)
        external_library(root)
        lanes = planned(root)
        assert {lane['id']: lane['external'] for lane in lanes} == {
            **{name: True for name in NATIVE}, 'emscripten': True, 'wasip2': False,
            'wasip3': False}, lanes
        assert not any(lane['external'] for lane in planned(root, '--library', 'demo'))
        assert all(lane['external'] for lane in planned(root, '--library', 'trystero'))
        entries = own_lanes(root, '--library', 'trystero')
        assert [(entry['id'], entry['external'], entry['cc'], entry['cxx'])
                for entry in entries] == [
            ('emscripten.trystero.interop', True, '', ''),
            ('native.trystero.interop', True, 'clang-18', 'clang++-18')], entries
        # Each entry is read back as the lane it is.
        for entry in entries:
            assert own_lane_entry_of(matrix.parsed_own_lane(json.dumps(entry))) == entry, entry
        # An own lane of such a library requires them, as its lane does, and gets no other.
        command = matrix.own_lane_command(matrix.parsed_own_lane(json.dumps(entries[1])),
                                          root / 'config.jam', None, [])
        assert command[command.index('toolset=clang-18') + 1] == 'webcpp-require-external=on', (
            command)
        oracle_library(root, 'beta')
        assert [entry['external'] for entry in own_lanes(root, '--library', 'beta')] == [False]


def test_whether_a_library_has_external_dependencies(root):
    # With --library, whether that library needs them, itself or through a library of libs/ its
    # Jamfiles use (/webcpp/<name>), which the docs job installs them on: its page parses its
    # headers and those of the libraries it uses. Without, whether any library of libs/ does,
    # which the lint job, which analyses every library, installs them on.
    boost_only(root)
    for arguments in ((), ('--library', 'demo')):
        result = run(root, 'external', *arguments)
        assert (result.returncode, result.stdout) == (0, 'false\n'), (result.returncode,
                                                                   result.stdout, result.stderr)
    with example_externals(root):
        external_library(root)
        harness.add_library(root, 'user',
                            'import webcpp ;\nwebcpp.run plain : plain.cpp\n'
                            '  : <library>/webcpp/trystero//trystero ;\n',
                            {'plain.cpp': 'int main() {}\n'})
        harness.add_library(root, 'user_of_user', 'import webcpp ;\n', {})
        (root / 'libs/user_of_user/build.jam').write_text(
            'project /webcpp/user_of_user ;\n'
            'alias user_of_user : : : : <library>/webcpp/user//user ;\n')
        for arguments, expected in (((), 'true'), (('--library', 'trystero'), 'true'),
                                    (('--library', 'user'), 'true'),
                                    (('--library', 'user_of_user'), 'true'),
                                    (('--library', 'demo'), 'false')):
            result = run(root, 'external', *arguments)
            assert (result.returncode, result.stdout) == (0, f'{expected}\n'), (
                arguments, result.returncode, result.stdout, result.stderr)
        # A lane of a library that uses one says external too.
        assert {lane['id']: lane['external']
                for lane in planned(root, '--library', 'user')} == {
            name: True for name in NATIVE}
        result = run(root, 'external', '--library', 'nothing')
        assert result.returncode == 2 and result.stdout == '', (result.returncode, result.stdout)
        assert 'libs/nothing is no library of libs/' in result.stderr, result.stderr


def workflow_jobs() -> dict[str, str]:
    """The text of each job of library.yml, by its name."""
    workflow = (harness.ROOT / '.github/workflows/library.yml').read_text()
    return {match.group(1): match.group(2) for match in re.finditer(
        r'^  ([a-z-]+):\n(.*?)(?=^  [a-z-]+:\n|\Z)', workflow[workflow.index('\njobs:\n'):],
        re.MULTILINE | re.DOTALL)}


def job_steps(job: str) -> list[str]:
    """The text of each step of a job."""
    return re.findall(r'^      - (?:(?!^      - ).)*', job, re.MULTILINE | re.DOTALL)


def test_the_jobs_install_the_external_dependencies(_):
    # B2 builds transport, TLS and libsecp256k1 from source, so no binary-install action of
    # a library exists and the jobs install none; the plan still says whether a library needs
    # one, for a later library.
    jobs = workflow_jobs()
    for job in jobs.values():
        assert 'uses: ./tools/ci/actions/openssl' not in job
        assert 'uses: ./tools/ci/actions/libdatachannel' not in job
        assert 'uses: ./tools/ci/actions/secp256k1' not in job
        assert 'SECP256K1' not in job
    assert not (matrix.ROOT / 'tools/ci/actions/secp256k1').exists()
    plan = jobs['plan']
    assert 'external: ${{ steps.plan.outputs.external }}' in plan, plan
    assert 'lint-external: ${{ steps.plan.outputs.lint-external }}' in plan, plan
    assert 'python3 tools/ci/matrix.py external "${arguments[@]}"' in plan, plan
    assert 'lint_external="$(python3 tools/ci/matrix.py external)"' in plan, plan
    steps = job_steps(jobs['lanes'])
    uses = [re.search(r'uses: \./tools/ci/actions/([a-z0-9-]+)', step) for step in steps]
    assert [match.group(1) for match in uses if match and match.group(1) == 'emsdk'] == ['emsdk']
    assert any(step.lstrip().startswith('- &emsdk\n') for step in steps), steps
    # The own lanes install emsdk by the same anchor.
    firsts = [step.strip().splitlines()[0] for step in job_steps(jobs['own-lanes'])]
    assert '- *emsdk' in firsts, firsts
    documentation = next(step for step in job_steps(jobs['docs']) if 'name: Documentation' in step)
    assert 'request=(webcpp-require-external=on "${request[@]}")' in documentation, documentation


def test_container_availability_does_not_block_other_lanes(_):
    # A missing native image blocks only its own lanes; every other lane can start after plan.
    jobs = workflow_jobs()
    assert 'container' not in jobs, 'ordinary lanes still wait for an image builder'
    lanes_job = jobs['lanes']
    assert re.search(r'^    needs: plan$', lanes_job, re.MULTILINE), lanes_job
    assert 'needs.container' not in lanes_job, lanes_job
    steps = job_steps(lanes_job)
    container = [index for index, step in enumerate(steps)
                 if 'uses: ./tools/ci/actions/container' in step]
    lane = next(index for index, step in enumerate(steps) if 'matrix.py lane "$LANE"' in step)
    assert len(container) == 1 and container[0] < lane, (container, lane)
    assert 'if: matrix.container\n' in steps[container[0]], steps[container[0]]


def test_asio_browser_lane_receives_chrome(root):
    # The browser driver needs Chrome when the lane is scheduled, on emscripten alone.
    harness.add_library(root, 'asio',
                        'import webcpp ;\nwebcpp.targets emscripten ;\n'
                        'webcpp.original python3 ;\n'
                        'webcpp.drive page : pass.cpp : : driver.py ;\n'
                        'webcpp.lane browser : page : emscripten ;\n'
                        'webcpp.lane browser-workers : page : emscripten ;\n'
                        'webcpp.lane browser-worker-exceptions : page : emscripten ;\n'
                        'webcpp.lane browser-concurrency-hint : page : emscripten ;\n',
                        {'pass.cpp': 'int main() {}\n', 'driver.py': '',
                         'package.json': '{}\n', 'package-lock.json': '{}\n'})
    entries = own_lanes(root, '--library', 'asio')
    assert {entry['lane']: entry['chrome'] for entry in entries} == {
        'browser': True, 'browser-workers': True, 'browser-worker-exceptions': True,
        'browser-concurrency-hint': True}, entries

    for lane, platform in (('browser', 'emscripten'),
                           ('applications-browser', 'emscripten'),
                           ('applications-chat', 'native'),
                           ('applications-chat', 'wasip3')):
        beast = matrix.OwnLane('beast', lane, ('libs/beast/test/browser',),
                               platform, 'original')
        assert own_lane_entry_of(beast)['chrome'] is True, (lane, platform)


def test_data_formats_browser_lane_receives_both_browsers(root):
    harness.add_library(root, 'data_formats',
                        'import webcpp ;\nwebcpp.targets emscripten ;\n'
                        'webcpp.original node ;\n'
                        'webcpp.drive check : pass.cpp : : run.mjs ;\n'
                        'webcpp.lane browser : check : emscripten ;\n',
                        {'pass.cpp': 'int main() {}\n', 'run.mjs': '',
                         'package.json': '{}\n', 'package-lock.json': '{}\n'})
    entry, = own_lanes(root, '--library', 'data_formats')
    assert entry['id'] == 'emscripten.data_formats.browser', entry
    assert entry['chrome'] and entry['firefox'] and entry['node'], entry


def test_cobalt_browser_lanes_receive_chrome_and_all_profiles(root):
    lanes = ('browser-workers', 'browser-runtime-probes', 'browser-pages',
             'browser-worker-pages', 'browser-network-counterparts')
    harness.add_library(root, 'cobalt',
                        'import webcpp ;\nwebcpp.targets emscripten ;\n'
                        'webcpp.original node ;\n'
                        'webcpp.drive page : pass.cpp : : driver.mjs ;\n'
                        + ''.join(f'webcpp.lane {lane} : page : emscripten ;\n' for lane in lanes),
                        {'pass.cpp': 'int main() {}\n', 'driver.mjs': '',
                         'package.json': '{}\n', 'package-lock.json': '{}\n'})
    entries = own_lanes(root, '--library', 'cobalt')
    assert {entry['lane'] for entry in entries} == set(lanes), entries
    for entry in entries:
        assert entry['chrome'] is True, entry
        own = matrix.parsed_own_lane(json.dumps(entry))
        command = matrix.own_lane_command(own, root / 'config.jam', root / 'lane.xml', [])
        assert 'exception-handling=on,off' in command, command
        if own.lane != 'browser-network-counterparts':
            assert 'webcpp-suspend=jspi,asyncify' in command, command
        else:
            # The network lane expands suspension through its variants manifest.
            assert 'webcpp-suspend=jspi,asyncify' not in command, command


def test_a_browser_lane_has_the_pinned_chrome(root):
    # Every lane in CHROME_LANES requests Chrome on every target it runs on. Its job installs
    # the pinned chrome-headless-shell and sets CHROME. No other job uses the image's Chrome.
    assert matrix.CHROME_LANES == {
        ('asio', 'browser'), ('asio', 'browser-workers'), ('asio', 'browser-worker-exceptions'),
        ('asio', 'browser-concurrency-hint'),
        ('beast', 'browser'), ('beast', 'applications-browser'),
        ('beast', 'applications-chat'),
        ('cobalt', 'browser-workers'), ('cobalt', 'browser-runtime-probes'),
        ('cobalt', 'browser-pages'), ('cobalt', 'browser-worker-pages'),
        ('cobalt', 'browser-network-counterparts'), ('data_formats', 'browser'),
        ('crypto', 'browser'), ('document', 'js'),
        ('trystero', 'interop'), ('webrtc', 'browser'),
        ('webrtc', 'interop')}, matrix.CHROME_LANES
    boost_only(root)
    external_library(root)
    oracle_library(root, 'beta')
    assert {entry.get('id', entry['lane']): entry['chrome'] for entry in own_lanes(root)} == {
        'oracle': False, 'emscripten.trystero.interop': True,
        'native.trystero.interop': True}, own_lanes(root)
    steps = job_steps(workflow_jobs()['own-lanes'])
    chrome = [step for step in steps if 'uses: ./tools/ci/actions/chrome' in step]
    assert len(chrome) == 1 and 'if: matrix.chrome\n' in chrome[0], chrome
    product = ("(matrix.library == 'beast' || matrix.library == 'cobalt') "
               "&& 'chrome' || 'chrome-headless-shell'")
    assert product in chrome[0], chrome
    workflow = (harness.ROOT / '.github/workflows/library.yml').read_text()
    assert '/usr/bin/google-chrome' not in workflow
    # AGENTS.md names the shell's version once, the action's.
    pinned = re.search(r'^version=(\S+)$',
                       (matrix.ROOT / 'tools/ci/actions/chrome/install.sh').read_text(),
                       re.MULTILINE)
    agents = (matrix.ROOT / 'AGENTS.md').read_text()
    assert pinned and agents.count(pinned.group(1)) == 1, pinned
    assert 'Chrome 154' not in agents and 'google-chrome' not in agents
    action = (matrix.ROOT / 'tools/ci/actions/chrome/action.yml').read_text()
    assert set(re.findall(r'\d+\.\d+\.\d+\.\d+', action)) == {pinned.group(1)}, action


def firefox_pin_holds(root: Path, declared: bool, playwright: str, library: str = 'crypto') -> None:
    """Where a library declares its lane browser (declared), its package-lock.json is there and pins
    playwright, the firefox action's Playwright; else the pin is not checked."""
    if not declared:
        return
    pinned = root / 'libs' / library / 'test/browser/package-lock.json'
    assert pinned.is_file(), f'{library} declares its lane browser and {pinned} is missing'
    lock = json.loads(pinned.read_text())
    assert playwright == lock['packages']['node_modules/playwright']['version'], playwright


def test_a_firefox_lane_has_the_pinned_firefox(root):
    # An own lane whose driver opens its pages in Firefox too (FIREFOX_LANES),
    # says firefox, and its job installs the Firefox that the lane's Playwright pins, which gives
    # FIREFOX: the action's Playwright version is the one the lane's package-lock.json pins. Every
    # such lane meets Chrome too; no other own lane says firefox.
    expected = {('data_formats', 'browser'), ('crypto', 'browser')}
    assert matrix.FIREFOX_LANES == expected, matrix.FIREFOX_LANES
    assert matrix.FIREFOX_LANES <= matrix.CHROME_LANES
    boost_only(root)
    external_library(root)
    oracle_library(root, 'beta')
    assert not any(entry['firefox'] for entry in own_lanes(root)), own_lanes(root)
    steps = job_steps(workflow_jobs()['own-lanes'])
    firefox = [step for step in steps if 'uses: ./tools/ci/actions/firefox' in step]
    assert len(firefox) == 1 and 'if: matrix.firefox\n' in firefox[0], firefox
    script = (matrix.ROOT / 'tools/ci/actions/firefox/install.sh').read_text()
    playwright = re.search(r'^playwright=(\S+)$', script, re.MULTILINE)
    assert playwright, script
    # The CI change can land before a library adds its browser lane.
    declared = {(own.library, own.lane) for own in
                matrix.own_lanes(matrix.ROOT / '.local/user-config.jam', None)}
    for library, lane in matrix.FIREFOX_LANES:
        firefox_pin_holds(matrix.ROOT, (library, lane) in declared, playwright.group(1), library)
    # The rule itself, on the scratch root: a declared lane without its lockfile fails, by name;
    # a declared lane's lockfile must match; an undeclared lane is not checked.
    try:
        firefox_pin_holds(root, True, playwright.group(1))
    except AssertionError as missing:
        assert 'package-lock.json' in str(missing), missing
    else:
        raise AssertionError('a declared lane browser without its lockfile passed')
    pinned = root / 'libs/crypto/test/browser/package-lock.json'
    pinned.parent.mkdir(parents=True)
    pinned.write_text(json.dumps(
        {'packages': {'node_modules/playwright': {'version': playwright.group(1)}}}))
    firefox_pin_holds(root, True, playwright.group(1))
    firefox_pin_holds(root, False, 'any')
    action = (matrix.ROOT / 'tools/ci/actions/firefox/action.yml').read_text()
    assert f'Playwright {playwright.group(1)}' in action, action


APT_RETRIES = '-o Acquire::Retries=5'


def test_an_own_lane_installs_its_packages(root):
    # An own lane runs on its runner, never in the container, so the packages it needs come with
    # its entry, by library, lane and target: crypto's, secure's and codecs' constant-time lanes
    # natively have Valgrind, llvm-18 (llvm-symbolizer-18, which reads MemorySanitizer's frames) and
    # libclang-rt-18-dev (clang-18's MemorySanitizer runtime and its sanitizer/ headers);
    # crypto's on wasip2, where it runs dudect alone, none; codecs' and crypto's fuzz lanes
    # natively llvm-18 and libclang-rt-18-dev (libFuzzer's and the sanitizers' runtimes, and the
    # sanitizer/ header of the malloc hooks), and no Valgrind; every other own lane none. The
    # own-lanes job installs them with apt on Linux, only where the list is not empty, before the
    # lane runs.
    packages = ('valgrind', 'llvm-18', 'libclang-rt-18-dev')
    fuzz_packages = ('llvm-18', 'libclang-rt-18-dev')
    assert matrix.OWN_LANE_PACKAGES == {('crypto', 'constant-time', 'native'): packages,
                                        ('secure', 'constant-time', 'native'): packages,
                                        ('codecs', 'constant-time', 'native'): packages,
                                        ('codecs', 'fuzz', 'native'): fuzz_packages,
                                        ('crypto', 'fuzz', 'native'): fuzz_packages}
    boost_only(root)
    oracle_library(root, 'beta')
    harness.add_library(root, 'crypto',
                        'import webcpp ;\n'
                        'webcpp.targets native wasip2 ;\n'
                        'webcpp.run plain : plain.cpp ;\n'
                        'webcpp.run fuzzed : fuzzed.cpp ;\n'
                        'webcpp.lane constant-time : plain : native wasip2 ;\n'
                        'webcpp.lane fuzz : fuzzed : native ;\n',
                        {'plain.cpp': 'int main() {}\n', 'fuzzed.cpp': 'int main() {}\n'})
    harness.add_library(root, 'secure',
                        'import webcpp ;\n'
                        'webcpp.targets native ;\n'
                        'webcpp.run plain : plain.cpp ;\n'
                        'webcpp.lane constant-time : plain : native ;\n',
                        {'plain.cpp': 'int main() {}\n'})
    harness.add_library(root, 'codecs',
                        'import webcpp ;\n'
                        'webcpp.targets native ;\n'
                        'webcpp.run plain : plain.cpp ;\n'
                        'webcpp.run fuzzed : fuzzed.cpp ;\n'
                        'webcpp.lane constant-time : plain : native ;\n'
                        'webcpp.lane fuzz : fuzzed : native ;\n',
                        {'plain.cpp': 'int main() {}\n', 'fuzzed.cpp': 'int main() {}\n'})
    assert {entry.get('id', entry['lane']): entry['apt'] for entry in own_lanes(root)} == {
        'oracle': [], 'native.crypto.constant-time': list(packages),
        'wasip2.crypto.constant-time': [], 'native.crypto.fuzz': list(fuzz_packages),
        'native.secure.constant-time': list(packages),
        'native.codecs.constant-time': list(packages),
        'native.codecs.fuzz': list(fuzz_packages)}, own_lanes(root)
    steps = job_steps(workflow_jobs()['own-lanes'])
    installs = [step for step in steps if 'matrix.apt' in step]
    assert len(installs) == 1, installs
    assert "if: runner.os == 'Linux' && join(matrix.apt, ' ') != ''\n" in installs[0], installs
    assert "bash tools/ci/apt-install.sh ${{ join(matrix.apt, ' ') }}" in installs[0], installs
    assert steps.index(installs[0]) < next(index for index, step in enumerate(steps)
                                           if 'matrix.py own-lane' in step), steps


def test_the_lint_installs_the_own_lanes_packages(root):
    # The lint analyses every own lane's programs, natively with clang-18 on Linux, so it needs
    # their headers: lint-packages prints every package of OWN_LANE_PACKAGES once, sorted, the
    # one source (crypto's, secure's and codecs' constant-time lanes list the same three, and
    # codecs' and crypto's fuzz lanes two of them), and the lint job installs them before the lint
    # runs.
    result = run(root, 'lint-packages')
    assert result.returncode == 0, (result.returncode, result.stderr)
    assert result.stdout == 'libclang-rt-18-dev llvm-18 valgrind\n', result.stdout
    steps = job_steps(workflow_jobs()['lint'])
    installs = [step for step in steps if '$(python3 tools/ci/matrix.py lint-packages)' in step]
    assert len(installs) == 1, installs
    assert 'bash tools/ci/apt-install.sh $(' in installs[0], installs
    assert steps.index(installs[0]) < next(index for index, step in enumerate(steps)
                                           if 'tools/lint/lint.sh' in step), steps


def test_every_apt_get_of_the_workflow_retries(_):
    # A runner's apt mirror answers some requests with a transient error, as the container's
    # snapshot does (test_container_apt_get_retries_transient_failures): library.yml installs
    # through tools/ci/apt-install.sh alone, whose every download is retried and whose update fails
    # rather than go on with partial lists (tools/ci/actions_test.py holds what it runs).
    workflow = (matrix.ROOT / '.github/workflows/library.yml').read_text()
    code = ''.join(line for line in workflow.splitlines(keepends=True)
                   if not line.lstrip().startswith('#'))
    assert re.findall(r'apt-get[^\n]*', code) == [], code
    assert len(re.findall(r'bash tools/ci/apt-install\.sh ', code)) == 3, code
    script = (matrix.ROOT / 'tools/ci/apt-install.sh').read_text()
    calls = re.findall(r'apt-get[^\n]*', script)
    assert len(calls) == 2, calls
    for call in calls:
        assert APT_RETRIES in call, call
        if re.search(r'\bupdate\b', call):
            assert '-o APT::Update::Error-Mode=any' in call, call


def test_host_tls_fixture_is_isolated_to_its_own_lane(root):
    steps = job_steps(workflow_jobs()['own-lanes'])
    fixture = [step for step in steps if 'WASI HTTPS host fixture' in step]
    assert len(fixture) == 3, fixture
    assert all("matrix.library == 'beast' && matrix.lane == 'applications-host-tls'"
               in step for step in fixture), fixture
    build = next(step for step in fixture if 'cargo +1.97.1 build' in step)
    assert 'build --locked --jobs 2' in build and 'WEBCPP_WASI_TLS_FIXTURE=' in build, build
    assert 'rustup toolchain install 1.97.1 --profile minimal' in build, build
    restore = next(step for step in fixture if 'cache/restore' in step)
    assert 'Cargo.lock' in restore and 'Cargo.toml' in restore and 'src/**' in restore, restore


def test_browser_contract_lanes_build_a_native_beast_peer(root):
    steps = job_steps(workflow_jobs()['own-lanes'])
    peers = [step for step in steps if 'Build the native Beast interoperability peer' in step]
    assert len(peers) == 1, peers
    peer = peers[0]
    assert "matrix.library == 'beast'" in peer and "matrix.lane == 'browser-node'" in peer, peer
    assert "matrix.lane == 'browser'" in peer, peer
    assert 'tools/ci/matrix.py register clang-18' in peer, peer
    assert 'libs/beast/test/browser/peer//native_peer-program' in peer, peer
    assert 'toolset=clang-18 threading=multi' in peer, peer


# A stand-in of docker: each call's words to docker.log, quoted as a shell reads them, one line
# each; `image inspect` succeeds when STAND_IN_IMAGE_PRESENT is set, `build` builds nothing, and
# `run` runs, on the host, the command after the image.
TEST_IMAGE = 'ghcr.io/webcpporg/ci-environment@sha256:' + 'a' * 64


def pin_test_image(root: Path) -> None:
    prepared_environment.write_manifest(root / 'tools/ci/environments.json', {
        'native-linux-x64': {'image': TEST_IMAGE, 'recipe': prepared_environment.recipe(),
                             'source': 'b' * 40, 'archives': []}})


FAKE_DOCKER = r"""#!/usr/bin/env bash
set -euo pipefail
{ printf '%q ' docker "$@"; printf '\n'; } >> "${STAND_IN_DOCKER_LOG}"
if [ "$1 $2" = 'image inspect' ]; then
    [ -n "${STAND_IN_IMAGE_PRESENT-}" ]
    exit
fi
[ "$1" = run ] || exit 0
shift
while [ "$1" != "${STAND_IN_IMAGE}" ]; do
    shift
done
shift
exec "$@"
"""


def test_container_apt_get_retries_transient_failures(root):
    # Ubuntu's snapshot mirror answers some requests with a transient error (measured: 503
    # Service Unavailable on several index files), which must not fail the whole image build by
    # itself: every apt-get, update and install alike, retries a failed download with backoff
    # (Acquire::Retries), and apt-get update still fails the build, rather than continuing with
    # partial or stale lists, when an index cannot be fetched even after retrying
    # (APT::Update::Error-Mode=any; verified against apt 2.8.3, the pinned image's, which exits 0
    # by default on a failed index and only exits non-zero with this option set).
    dockerfile = (matrix.ROOT / 'tools/ci/container/Dockerfile').read_text()
    code = ''.join(line for line in dockerfile.splitlines(keepends=True)
                   if not line.startswith('#'))
    calls = re.findall(r'apt-get[^&]*', code)
    assert len(calls) == 4, calls
    for call in calls:
        assert '-o Acquire::Retries=5' in call, call
        if re.search(r'\bupdate\b', call):
            assert '-o APT::Update::Error-Mode=any' in call, call


def test_a_container_lane_runs_b2_with_no_network(root):
    # A lane of a library that needs external libraries, which a stand-in declares, is given
    # the variables the actions export.
    with example_externals(root):
        container_lane_runs_b2_with_no_network(root)


def container_lane_runs_b2_with_no_network(root):
    # A container lane pulls its prepared Dockerfile image, then runs the lane
    # command's b2 by its path in it, as the user who runs the lane, with no network but the
    # loopback, the superproject and b2's prefix (the Boost action's, with Boost's headers)
    # mounted at their own paths, and the external dependencies' variables passed on. The XML is
    # the lane's, as written outside a container.
    dockerfile = (matrix.ROOT / 'tools/ci/container/Dockerfile').read_text()
    assert re.search(r'^FROM ubuntu:24\.04@sha256:[0-9a-f]{64}$', dockerfile, re.MULTILINE), (
        dockerfile)
    # Its packages come from Ubuntu's snapshot at one date; the pin names this recipe.
    assert re.search(r'^ARG SNAPSHOT=\d{8}T\d{6}Z$', dockerfile, re.MULTILINE), dockerfile
    # Every package from the snapshot, ca-certificates included: each apt-get update and install
    # names it, and none reads the live archive.
    code = ''.join(line for line in dockerfile.splitlines(keepends=True)
                   if not line.startswith('#'))
    calls = re.findall(r'apt-get[^&]*', code)
    assert len(calls) == 4, calls
    assert all('--snapshot "${SNAPSHOT}"' in call for call in calls), calls
    assert re.search(r'install[^&]*--snapshot "\$\{SNAPSHOT\}" ca-certificates', code), code
    pin_test_image(root)
    for package in ('g++-14', 'clang-18', 'libclang-rt-18-dev', 'python3', 'git', 'make', 'perl',
                    'cmake', 'pkg-config'):
        assert re.search(r'install\b[^&]*\s' + re.escape(package) + r'(?=\s|$)', code), (
            package, code)
    entry = host_lane(root)
    entry['container'] = True
    # A lane of a library that needs external libraries: the build requires them, and is given
    # each that an action exported, on b2's command line.
    entry['external'] = True
    config = boost_only(root)
    tools = root / 'stand-ins'
    tools.mkdir()
    (tools / 'docker').write_text(FAKE_DOCKER)
    (tools / 'docker').chmod(0o755)
    log = root / 'docker.log'
    environment = harness.b2_environment()
    environment.pop('GITHUB_OUTPUT', None)
    # Only the one variable the case exports, whatever the shell that runs the test exports.
    for name in matrix.EXTERNAL_VARIABLES:
        environment.pop(name, None)
    environment.update(PATH=f'{tools}:{environment["PATH"]}', STAND_IN_DOCKER_LOG=str(log),
                       STAND_IN_IMAGE=TEST_IMAGE, EXAMPLE_ROOT='/somewhere')
    result = subprocess.run([sys.executable, str(root / 'tools/ci/matrix.py'), 'lane',
                             json.dumps(entry), '--', '--build-dir=bin/lane'], cwd=root,
                            env=environment, capture_output=True, text=True, check=False,
                            timeout=harness.TIMEOUT)
    assert result.returncode == 0, (result.returncode, result.stdout[-4000:], result.stderr)
    b2 = Path(shutil.which('b2', path=environment['PATH']) or 'b2').resolve()
    resolved = root.resolve()
    calls = [shlex.split(line) for line in log.read_text().splitlines()]
    # Only an immutable registry pull is allowed when the image is absent.
    assert calls[0] == ['docker', 'image', 'inspect', TEST_IMAGE], calls
    assert calls[1] == ['docker', 'pull', TEST_IMAGE], calls
    assert len(calls) == 3 and calls[2][0] == 'docker', calls
    run_words = calls[2][1:]
    image = run_words.index(TEST_IMAGE)
    options, command = run_words[:image], run_words[image + 1:]
    assert options[:4] == ['run', '--rm', '--network', 'none'], options
    assert ['--user', f'{os.getuid()}:{os.getgid()}'] == options[4:6], options
    assert ['--workdir', str(resolved)] == options[6:8], options
    # The environment reaches no b2: the container is given no variable of the external
    # libraries, and b2 has them on its command line.
    assert '--env' not in options, options
    volumes = [options[index + 1] for index, word in enumerate(options) if word == '--volume']
    assert f'{resolved}:{resolved}' in volumes, volumes
    assert f'{b2.parents[1]}:{b2.parents[1]}' in volumes, volumes
    assert command[0] == str(b2), command
    assert command[1:4] == [f'--user-config={config.resolve()}', '-a', '--dump-tests'], command
    toolset = command.index(next(word for word in command if word.startswith('toolset=')))
    assert command[toolset + 1:toolset + 3] == ['webcpp-require-external=on',
                                                '-sEXAMPLE_ROOT=/somewhere'], command
    assert not any(word.startswith('-sLIBDATACHANNEL_ROOT') for word in command), command
    version = matrix.major_version('clang++')
    system = 'darwin' if sys.platform == 'darwin' else 'linux'
    assert (resolved / f'bin/ci/clang-{system}-{version}.xml').is_file()
    # With the immutable image present, no pull or build is needed.
    log.unlink()
    result = subprocess.run([sys.executable, str(root / 'tools/ci/matrix.py'), 'lane',
                             json.dumps(entry), '--', '--build-dir=bin/lane'], cwd=root,
                            env={**environment, 'STAND_IN_IMAGE_PRESENT': '1'},
                            capture_output=True, text=True, check=False, timeout=harness.TIMEOUT)
    assert result.returncode == 0, (result.returncode, result.stdout[-4000:], result.stderr)
    calls = [shlex.split(line) for line in log.read_text().splitlines()]
    assert [call[:2] for call in calls] == [['docker', 'image'], ['docker', 'run']], calls
    # A lane outside a container runs b2 as it is.
    log.unlink()
    entry['container'] = False
    result = subprocess.run([sys.executable, str(root / 'tools/ci/matrix.py'), 'lane',
                             json.dumps(entry), '--', '--build-dir=bin/lane'], cwd=root,
                            env=environment, capture_output=True, text=True, check=False,
                            timeout=harness.TIMEOUT)
    assert result.returncode == 0, (result.returncode, result.stdout[-4000:], result.stderr)
    assert not log.exists(), log.read_text()


def test_an_unavailable_container_image_fails_without_a_build(root):
    pin_test_image(root)
    entry = host_lane(root)
    entry['container'] = True
    boost_only(root)
    tools = root / 'stand-ins'
    tools.mkdir()
    (tools / 'docker').write_text('#!/bin/sh\n[ "$1" = image ] && exit 1\n'
                                  'echo "no daemon" >&2\nexit 1\n')
    (tools / 'docker').chmod(0o755)
    environment = harness.b2_environment()
    environment.pop('GITHUB_OUTPUT', None)
    environment['PATH'] = f'{tools}:{environment["PATH"]}'
    result = subprocess.run([sys.executable, str(root / 'tools/ci/matrix.py'), 'lane',
                             json.dumps(entry)], cwd=root, env=environment, capture_output=True,
                            text=True, check=False, timeout=harness.TIMEOUT)
    assert result.returncode == 1, (result.returncode, result.stdout[-2000:], result.stderr)
    assert 'docker pull failed' in result.stderr, result.stderr
    assert 'prepare-environments' in result.stderr, result.stderr
    assert not (root / 'bin/ci').exists() or not list((root / 'bin/ci').iterdir())


CASES = [
    test_the_targets_are_spelled_once,
    test_plan_of_one_library,
    test_wire_conformance_needs_both_libraries,
    test_plan_with_no_toolset_configured,
    test_plan_of_every_library,
    test_plan_adds_site_test_only_for_the_whole_superproject_with_the_site_checked_out,
    test_site_test_runs_b2_on_the_site_s_test_alone_its_exit_status_the_verdict,
    test_plan_of_a_library_on_emscripten,
    test_whether_a_library_declares_emscripten,
    test_mrdocs_for_linked_pages,
    test_the_docs_and_lint_jobs_install_emsdk_when_a_library_declares_emscripten,
    test_a_target_without_a_lane_fails,
    test_an_unknown_library_fails,
    test_own_lanes_of_every_library_and_of_one,
    test_own_lanes_on_targets,
    test_an_own_lanes_command,
    test_beast_browser_lanes_cover_policies_and_exception_modes,
    test_asio_capability_lanes_cover_suspension_and_exception_modes,
    test_openssl_upstream_lanes_use_the_windows_builds,
    test_a_wasip3_lane_can_bind_a_loopback_socket,
    test_a_lane_is_named_by_the_compiler_version,
    test_abbreviated_paths_keep_the_lane_name,
    test_register_writes_the_lanes_toolsets_in_order,
    test_the_wasm_toolsets_come_from_wasi_sdk_jam,
    test_the_emscripten_toolset_comes_from_emsdk_jam,
    test_a_lane_writes_its_xml_and_the_report_merges_it,
    test_an_emscripten_lane_writes_its_xml_and_the_report_merges_it,
    test_a_lane_that_cannot_build_fails,
    test_the_report_names_a_planned_lane_that_wrote_nothing,
    test_an_own_lane_on_a_target_writes_its_xml_and_the_report_merges_it,
    test_an_own_lanes_failing_served_test_fails_the_report,
    test_the_lanes_name_their_compilers_and_their_container,
    test_no_library_needs_an_external_dependency,
    test_a_lane_of_a_library_with_external_dependencies_says_so,
    test_whether_a_library_has_external_dependencies,
    test_the_jobs_install_the_external_dependencies,
    test_container_availability_does_not_block_other_lanes,
    test_asio_browser_lane_receives_chrome,
    test_data_formats_browser_lane_receives_both_browsers,
    test_cobalt_browser_lanes_receive_chrome_and_all_profiles,
    test_a_browser_lane_has_the_pinned_chrome,
    test_a_firefox_lane_has_the_pinned_firefox,
    test_an_own_lane_installs_its_packages,
    test_the_lint_installs_the_own_lanes_packages,
    test_every_apt_get_of_the_workflow_retries,
    test_host_tls_fixture_is_isolated_to_its_own_lane,
    test_browser_contract_lanes_build_a_native_beast_peer,
    test_container_apt_get_retries_transient_failures,
    test_a_container_lane_runs_b2_with_no_network,
    test_an_unavailable_container_image_fails_without_a_build,
]


if __name__ == '__main__':
    sys.exit(harness.run_cases('matrix_test', CASES, sys.argv[1:]))
