#!/usr/bin/env python3
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Checks emscripten as a target of the build, on the fixture library browser_demo: its tests and
examples run under node, which b2's emscripten toolset runs itself, and a testing.launcher is
refused there; a program that node runs reads the host's files and standard input (-sNODERAWFS=1),
and no other program gets the flag, but one that asks for <webcpp-node-raw-fs>off, which links
Emscripten's NODEFS and mounts the host's directories itself; every program is wasm32, whatever
address model is asked for; a program links at the level of optimization it compiles at, -O3 in a
release build, which b2's toolset leaves to em++'s default, -O0, and before its own linkflags; a
failure reaches the report; a program of webcpp.link is linked and never run, and fails on a symbol
nothing defines; a test of webcpp.drive runs its program through a script of node's on each of its
targets, in an own lane, a driver or a program that hangs fails it within its bound and leaves no
process behind, and one that no own lane names is refused; and a native build needs no Emscripten.
The suspension variant, jspi by default and asyncify on request, builds with the exceptions each
needs, asyncify in a directory of its own, and natively adds nothing. Every program node runs links
the test support (/webcpp//node-test), whose fixture library node_test_demo pins each case's exact
status: a main that did not finish fails, the first status given through webcpp::test::exit_status
ends the test and is kept, as node ends on its own or, with a timer still pending, 10 s later, and
a test past its bound is stopped; a program node runs that links -sMODULARIZE or -sEXPORT_ES6,
which node would load without running, is refused. A program a page loads (webcpp.variants) is
named Boost's way in each variant, debug and release, with its manifest beside its jspi artifact
and its size table (webcpp.size-table), and none of them is built natively; a build of them that
asks for JavaScript exceptions, which their jspi variant would keep, is refused. Each case builds a
scratch superproject with browser_demo and node_test_demo, whose path holds a space, and the emsdk
linked into its .local; Emscripten's cache is the one the harness gives every b2. Run with the
names of some cases to run only those."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

import harness

EMSCRIPTEN = ('toolset=emscripten',)

PASSED = re.compile(r'^\*\*passed\*\* (.*)$', re.MULTILINE)

REPORT = harness.ROOT / 'tools/report/report.py'

# The tests of browser_demo's test Jamfile, which every target builds; each target also compiles
# alone the header that builds only there: page.hpp on emscripten, native.hpp natively.
TESTS = {'alone-browser_demo', 'reads', 'catches', 'pointer', 'json', 'fails'}
EMSCRIPTEN_ALONE = 'alone-browser_demo-page'
NATIVE_ALONE = 'alone-browser_demo-native'

# What b2 says when a testing.launcher is given on emscripten.
NO_LAUNCHER = ("webcpp: b2's emscripten toolset runs a program with node itself; give no "
               'testing.launcher on emscripten')


def passed(result: subprocess.CompletedProcess) -> set[str]:
    """The tests b2 reports as passed, by name: reads for .../reads.test/.../reads.test."""
    return {path.rsplit('/', 1)[-1].removesuffix('.test') for path in PASSED.findall(result.stdout)}


def built(root: Path, name: str) -> list[Path]:
    """The files named name that b2 wrote under the scratch superproject's bin/."""
    return sorted((root / 'bin').rglob(name))


def run_lines(result: subprocess.CompletedProcess, name: str) -> list[str]:
    """The lines of b2's output (-d+2) that run the program name's JavaScript with node."""
    run = re.compile(rf'"[^"]*node" "[^"]*/{re.escape(name)}\.js"')
    return [line for line in result.stdout.splitlines() if run.search(line)]


def link_line(root: Path, result: subprocess.CompletedProcess, name: str) -> str:
    """What b2 (-d+2) linked the program name with: its command line, and the response file it
    names, when there is one."""
    output = re.compile(rf'-o "[^"]*/{re.escape(name)}\.js"')
    lines = [line for line in result.stdout.splitlines() if output.search(line)]
    assert len(lines) == 1, (name, lines, result.stdout[-4000:])
    files = [Path(file) for file in re.findall(r'@"([^"]+)"', lines[0])]
    return lines[0] + ''.join(f'\n{(root / file).read_text()}' for file in files)


def reported(root: Path, lane: str) -> subprocess.CompletedProcess:
    """What the report says of the lane, from the file <lane>.xml that b2 wrote in root."""
    return subprocess.run([sys.executable, str(REPORT), '--lane', f'{lane}={root / f"{lane}.xml"}',
                           '--out', str(root / 'report')], capture_output=True, text=True,
                          check=False)


def test_emscripten_lane_runs_under_node(root):
    result = harness.run_b2(root, '-a', '-d+2', *EMSCRIPTEN, 'libs/browser_demo/test',
                            'libs/browser_demo/example')
    harness.expect(result, True)
    assert passed(result) == TESTS | {EMSCRIPTEN_ALONE, 'page'}, (passed(result),
                                                                result.stdout[-4000:])
    # b2's toolset runs each test's JavaScript with the node it registered, once, and the example
    # runner runs the example's with node.
    for name in ('reads', 'catches', 'pointer', 'json', 'fails'):
        assert len(run_lines(result, name)) == 1, (name, result.stdout[-4000:])
    example = re.compile(r'--launcher "node" .* -- "[^"]*/hello\.js"$')
    assert len([line for line in result.stdout.splitlines() if example.search(line)]) == 1, (
        result.stdout[-4000:])
    assert 'node "node"' not in result.stdout and '"node" "node"' not in result.stdout
    # The example read its standard input under node.
    outputs = built(root, 'hello.output')
    assert len(outputs) == 1 and outputs[0].read_text() == 'hello, node\n', outputs
    # Emscripten's cache is the harness's, never the emsdk's.
    assert any(harness.emscripten_cache().iterdir()), harness.emscripten_cache()


def add_source_dependency(root):
    """Give the fixture a linked object like Asio's browser bridge support."""
    library = root / 'libs/browser_demo/build.jam'
    library.write_text(library.read_text() + "\nobj support : support.cpp ;\n"
                       "alias supported : : : : <source>support ;\n")
    (library.parent / 'support.cpp').write_text('int support() { return 7; }\n')


def test_example_expected_survives_source_dependencies(root):
    # The expected file must not be confused with an appended library object.
    add_source_dependency(root)
    folder = root / 'libs/browser_demo/example'
    jam = folder / 'Jamfile'
    jam.write_text(jam.read_text().replace(
        '<library>/webcpp/browser_demo//browser_demo',
        '<library>/webcpp/browser_demo//browser_demo <library>/webcpp/browser_demo//supported'))
    (folder / 'hello.cpp').write_text('#include <cstdio>\nint support();\n'
                                     'int main() { std::printf("support=%d\\n", support()); }\n')
    (folder / 'hello.expected').write_text('support=7\n')
    for request in ((), ('webcpp-suspend=asyncify',)):
        result = harness.run_b2(root, '-a', *EMSCRIPTEN, *request,
                               'libs/browser_demo/example//hello.output')
        harness.expect(result, True)
    outputs = built(root, 'hello.output')
    assert len(outputs) == 2, outputs
    assert all(path.read_text() == 'support=7\n' for path in outputs), outputs
    (folder / 'hello.expected').write_text('wrong output\n')
    result = harness.run_b2(root, *EMSCRIPTEN, 'libs/browser_demo/example//hello.output')
    harness.expect(result, False, 'wrong output')


def test_size_table_ignores_linked_source_dependencies(root):
    # A table consumes manifests, not the source objects inherited by its make target.
    add_source_dependency(root)
    folder = root / 'libs/browser_demo/test/variants'
    jam = folder / 'Jamfile'
    jam.write_text('project : requirements <library>/webcpp/browser_demo//supported ;\n'
                   + jam.read_text())
    result = harness.run_b2(root, '-a', *EMSCRIPTEN,
                           'libs/browser_demo/test/variants//shell.sizes.md')
    harness.expect(result, True)
    tables = built(root, 'shell.sizes.md')
    assert len(tables) == 1, tables
    manifest = json.loads(built(root, 'shell.variants.json')[0].read_text())
    assert f"{manifest['jspi']['bytes']:,}" in tables[0].read_text()
    assert f"{manifest['asyncify']['bytes']:,}" in tables[0].read_text()


def test_a_launcher_is_refused_on_emscripten(root):
    # b2's emscripten toolset runs a program with node itself: a launcher would make the command
    # `node "node" x.js`, which fails, so it is refused by name before anything is built.
    result = harness.run_b2(root, *EMSCRIPTEN, 'testing.launcher=node',
                            'libs/browser_demo/test', 'libs/browser_demo/example')
    harness.expect(result, False, NO_LAUNCHER)
    assert not built(root, '*.js'), built(root, '*.js')


def test_input_file_is_read_from_the_host(root):
    # A program that node runs reads the host's files: reads opens its input file, which it would
    # read as empty without -sNODERAWFS=1. A program of webcpp.link never runs under node, and
    # does not get the flag.
    result = harness.run_b2(root, '-a', '-d+2', *EMSCRIPTEN, 'libs/browser_demo/test//reads',
                            'libs/browser_demo/example//page')
    harness.expect(result, True)
    assert passed(result) == {'reads', 'page'}, (passed(result), result.stdout[-4000:])
    assert '-sNODERAWFS=1' in link_line(root, result, 'reads')
    assert '-sNODERAWFS=1' not in link_line(root, result, 'page')
    assert '-sENVIRONMENT=web' in link_line(root, result, 'page')


# A program that mounts a directory of the host where it reads it, as libsodium's tests read their
# expected results at /test-data: the fixture's test directory, by its absolute path.
MOUNTS_JAMFILE = """
path-constant MOUNTED : . ;
webcpp.run mounts : mounts_test.cpp
  : <webcpp-node-raw-fs>off <define>"\\"WEBCPP_TEST_MOUNTED=\\\\\\"$(MOUNTED)\\\\\\"\\""
  : emscripten ;
"""

MOUNTS_SOURCE = r'''// Copyright (c) 2026 WebCpp.org
//
// Distributed under the Boost Software License, Version 1.0. (See
// accompanying file LICENSE_1_0.txt or copy at
// https://www.boost.org/LICENSE_1_0.txt)

// Mounts the host's directory WEBCPP_TEST_MOUNTED at /data, then reads input.txt there.

#include <emscripten.h>

#include <fstream>
#include <iostream>
#include <string>

int main() {
    EM_ASM(
        {
            FS.mkdir('/data');
            FS.mount(NODEFS, {root : UTF8ToString($0)}, '/data');
        },
        WEBCPP_TEST_MOUNTED);
    std::ifstream file("/data/input.txt");
    std::string line;
    std::getline(file, line);
    std::cout << "read " << line << "\n";
    return line == "hello" ? 0 : 1;
}
'''


def test_a_program_mounts_the_host_s_directories_itself(root):
    # <webcpp-node-raw-fs>off: no -sNODERAWFS=1, under which a path is the host's and nothing can
    # be mounted, but Emscripten's NODEFS, so that the program mounts a directory of the host
    # where it reads it.
    test = root / 'libs/browser_demo/test'
    (test / 'Jamfile').write_text((test / 'Jamfile').read_text() + MOUNTS_JAMFILE)
    (test / 'mounts_test.cpp').write_text(MOUNTS_SOURCE)
    result = harness.run_b2(root, '-a', '-d+2', *EMSCRIPTEN, 'libs/browser_demo/test//mounts')
    harness.expect(result, True)
    assert passed(result) == {'mounts'}, (passed(result), result.stdout[-4000:])
    line = link_line(root, result, 'mounts')
    assert '-sNODERAWFS=1' not in line, line
    assert '-lnodefs.js' in line, line
    output = built(root, 'mounts.output')
    assert len(output) == 1 and output[0].read_text().startswith('read hello\n'), output


def test_programs_are_wasm32(root):
    # Browsers do not all run memory64: a program is wasm32 even when address-model=64 is asked
    # for, which b2's toolset would build with -sMEMORY64=1.
    for request in ((), ('address-model=64',)):
        result = harness.run_b2(root, '-a', '-d+2', *EMSCRIPTEN, *request,
                                'libs/browser_demo/test//pointer')
        harness.expect(result, True)
        assert passed(result) == {'pointer'}, (request, result.stdout[-4000:])
        assert '-sMEMORY64' not in result.stdout, request
    directories = [path for path in (root / 'bin').rglob('*') if 'address-model-64' in path.name]
    assert not directories, directories


# An option of em++'s that sets the level of optimization, a word of its own: -O0 to -O3, -Os,
# -Oz and -Og.
LEVEL = re.compile(r'(?<!\S)-O[0-3szg](?!\S)')


def compile_line(result: subprocess.CompletedProcess, source: str) -> str:
    """The command line b2 (-d+2) compiled the source named source with."""
    compiled = re.compile(rf'-c -o "[^"]*" "[^"]*/{re.escape(source)}"$')
    lines = [line for line in result.stdout.splitlines() if compiled.search(line)]
    assert len(lines) == 1, (source, lines, result.stdout[-4000:])
    return lines[0]


def test_a_link_is_optimized_as_its_compile(root):
    # b2 5.5.3's emscripten toolset compiles at the level <optimization> names and links with
    # none, which em++ takes for -O0: a release program, compiled with -O3, was linked without
    # optimization, so binaryen never optimized it, and Asyncify instrumented it unoptimized. The
    # Jamroot gives the link its compile's level, for every value of <optimization>, before a
    # program's own <linkflags>, so that a level they name comes last, which em++ keeps.
    for request, level, linked_levels in (
            (('variant=debug',), '-O0', ['-O0']), (('variant=release',), '-O3', ['-O3']),
            (('variant=release', 'optimization=space'), '-Os', ['-Os']),
            (('optimization=minimal',), '-O1', ['-O1']), (('optimization=debug',), '-Og', ['-Og']),
            (('variant=release', 'linkflags=-Oz'), '-O3', ['-O3', '-Oz'])):
        result = harness.run_b2(root, '-a', '-n', '-d+2', *EMSCRIPTEN, *request,
                                'libs/browser_demo/test//pointer')
        harness.expect(result, True)
        compiled = compile_line(result, 'pointer_test.cpp')
        assert LEVEL.findall(compiled) == [level], (request, compiled)
        linked = link_line(root, result, 'pointer')
        assert LEVEL.findall(linked) == linked_levels, (request, linked)


def test_suspend_variants_build_apart(root):
    # jspi, the default, compiles with WebAssembly exceptions and adds no directory; asyncify
    # composes JavaScript exceptions, which Asyncify needs (an Asyncify program built with
    # -fwasm-exceptions traps, measured with Emscripten 6.0.11), and builds in a directory of its
    # own.
    result = harness.run_b2(root, '-a', '-n', '-d+2', *EMSCRIPTEN,
                            'libs/browser_demo/test//catches')
    harness.expect(result, True)
    assert '-fwasm-exceptions' in result.stdout and 'webcpp-suspend-' not in result.stdout, (
        result.stdout[-4000:])
    result = harness.run_b2(root, '-a', '-n', '-d+2', *EMSCRIPTEN, 'webcpp-suspend=asyncify',
                            'libs/browser_demo/test//catches')
    harness.expect(result, True)
    assert '-fexceptions' in result.stdout, result.stdout[-4000:]
    assert '-fwasm-exceptions' not in result.stdout, result.stdout[-4000:]
    assert '/webcpp-suspend-asyncify/' in result.stdout, result.stdout[-4000:]


def test_position_independent_code_builds_apart(root):
    # A program that links dynamically (-sMAIN_MODULE) needs every object position-independent,
    # its libraries' too: webcpp-position-independent=on compiles each with -fPIC and builds in a
    # directory of its own; the default adds neither.
    result = harness.run_b2(root, '-a', '-n', '-d+2', *EMSCRIPTEN,
                            'libs/browser_demo/test//catches')
    harness.expect(result, True)
    assert '-fPIC' not in result.stdout, result.stdout[-4000:]
    result = harness.run_b2(root, '-a', '-n', '-d+2', *EMSCRIPTEN,
                            'webcpp-position-independent=on', 'libs/browser_demo/test//catches')
    harness.expect(result, True)
    assert '-fPIC' in compile_line(result, 'catches_test.cpp'), result.stdout[-4000:]
    assert '/webcpp-position-independent-on/' in result.stdout, result.stdout[-4000:]


def test_a_native_build_ignores_the_variant(root):
    # The feature exists on every toolset; natively its default adds nothing.
    harness.without_emscripten(root)
    result = harness.run_b2(root, '-a', 'libs/browser_demo/test')
    harness.expect(result, True)
    assert not [path for path in (root / 'bin').rglob('*') if 'webcpp-suspend' in path.name]


NODE_TEST = 'libs/node_test_demo/test'


def exit_status(root: Path, name: str) -> tuple[int, str]:
    """The status b2 recorded for the program name, and what it printed."""
    outputs = built(root, f'{name}.output')
    assert len(outputs) == 1, (name, outputs)
    text = outputs[0].read_text()
    found = re.search(r'^EXIT STATUS: ([0-9]+)$', text, re.MULTILINE)
    assert found, (name, text)
    return int(found.group(1)), text


def test_a_test_ends_as_its_main_ends(root):
    started = time.monotonic()
    result = harness.run_b2(root, '-a', '-d+2', *EMSCRIPTEN, NODE_TEST)
    harness.expect(result, True)
    assert passed(result) == {
        'returns_without_suspension', 'exits_zero_after_suspension_jspi',
        'exits_zero_after_suspension_asyncify', 'returns_one_after_suspension_jspi',
        'returns_zero_after_suspension_asyncify', 'never_finishes',
        'exit_in_coroutine_asyncify', 'exit_in_handler_jspi',
        'returns_zero_after_suspension_jspi', 'never_resumes_jspi', 'never_resumes_asyncify',
        'keeps_the_first_status_jspi', 'keeps_the_first_status_asyncify',
        'ends_with_a_timer_pending_jspi', 'ends_with_a_timer_pending_asyncify',
        'ends_on_its_own_jspi', 'ends_on_its_own_asyncify', 'exits_unmarked_jspi',
        'exits_unmarked_asyncify', 'main_never_called', 'bound_zero',
        'bound_too_long'}, result.stdout[-4000:]
    assert exit_status(root, 'returns_one_after_suspension_jspi')[0] == 1
    # Under JSPI a main that returns 0 after a suspension finished: the pre-js reads its end
    # after main's promise settles, never before.
    assert exit_status(root, 'returns_zero_after_suspension_jspi')[0] == 0
    status, text = exit_status(root, 'returns_zero_after_suspension_asyncify')
    assert status == 1 and 'webcpp: main did not finish' in text, text
    status, text = exit_status(root, 'never_finishes')
    assert status == 1 and 'webcpp: the test ran past its bound of 3 s' in text, text
    # A main that awaits what never comes, with nothing else alive, and one the glue never
    # calls, fail as node ends, long before their bound.
    for name in ('never_resumes_jspi', 'never_resumes_asyncify', 'main_never_called'):
        status, text = exit_status(root, name)
        assert status == 1 and 'webcpp: main did not finish' in text, (name, text)
        assert 'past its bound' not in text, (name, text)
    assert exit_status(root, 'exit_in_coroutine_asyncify')[0] == 3
    assert exit_status(root, 'exit_in_handler_jspi')[0] == 3
    # The first status exit_status gives ends the test: neither a later exit_status(0) nor a
    # later write of process.exitCode = 0 replaces it, and a pending timer does not hold it to
    # its bound, only to the pre-js's grace of 10 s.
    for name in ('keeps_the_first_status_jspi', 'keeps_the_first_status_asyncify'):
        assert exit_status(root, name)[0] == 3, name
    for name in ('ends_with_a_timer_pending_jspi', 'ends_with_a_timer_pending_asyncify'):
        status, text = exit_status(root, name)
        assert status == 0 and 'past its bound' not in text, (name, text)
    # A test that gives its status with nothing pending ends as node ends on its own, never
    # through process.exit, which can hang in node 26.13.0 (node issue #64274).
    for name in ('ends_on_its_own_jspi', 'ends_on_its_own_asyncify'):
        status, text = exit_status(root, name)
        assert status == 0 and 'node ended on its own' in text, (name, text)
    # An unmarked std::exit after a suspension: JSPI keeps its status, Asyncify fails it.
    assert exit_status(root, 'exits_unmarked_jspi')[0] == 0
    status, text = exit_status(root, 'exits_unmarked_asyncify')
    assert status == 1 and 'webcpp: main did not finish' in text, text
    # A bound node's timers cannot hold is refused, naming it.
    for name, seconds in (('bound_zero', 0), ('bound_too_long', 2147484)):
        status, text = exit_status(root, name)
        assert status == 1 and (f'webcpp: the bound of {seconds} s is outside 1 to 2147483 s'
                                in text), (name, text)
    # A test that ends through exit_status prints only what it printed: none of Emscripten's
    # notice that the runtime is kept alive, which an explicit exit prints in a debug build.
    for name in ('exits_zero_after_suspension_jspi', 'exits_zero_after_suspension_asyncify',
                 'exit_in_coroutine_asyncify', 'exit_in_handler_jspi',
                 'keeps_the_first_status_jspi', 'keeps_the_first_status_asyncify',
                 'ends_with_a_timer_pending_jspi', 'ends_with_a_timer_pending_asyncify'):
        text = exit_status(root, name)[1]
        assert 'keepRuntimeAlive' not in text, (name, text)
    assert time.monotonic() - started < 300, 'a test waited for its bound'


def test_a_program_node_cannot_run_is_refused(root):
    # -sMODULARIZE and -sEXPORT_ES6 wrap a program in a factory that node never calls, so a run
    # would pass having run nothing: webcpp.run, webcpp.run-fail and webcpp.example refuse them
    # on emscripten, naming the flag; webcpp.link, for a page, takes them.
    jamfile = root / 'libs/node_test_demo/test/Jamfile'
    text = jamfile.read_text()
    for declaration, flag in (
            ('webcpp.run modular : returns.cpp : <linkflags>-sMODULARIZE=1', '-sMODULARIZE=1'),
            ('webcpp.run-fail modular : returns.cpp : <linkflags>-sEXPORT_ES6', '-sEXPORT_ES6'),
            ('webcpp.run modular : returns.cpp : <toolset>emscripten:<linkflags>-sMODULARIZE',
             '-sMODULARIZE'),
            ('webcpp.example returns.cpp : <linkflags>-sEXPORT_ES6=1', '-sEXPORT_ES6=1'),
            ('webcpp.run modular : returns.cpp : <linkflags>"-sJSPI -sMODULARIZE"',
             '-sMODULARIZE')):
        jamfile.write_text(f'{text}{declaration} ;\n')
        result = harness.run_b2(root, '-n', *EMSCRIPTEN, NODE_TEST)
        harness.expect(result, False, f'webcpp: {flag} makes node load the program without '
                       'running it')
    jamfile.write_text(f'{text}webcpp.link modular : returns.cpp : <linkflags>-sMODULARIZE=1 ;\n')
    result = harness.run_b2(root, *EMSCRIPTEN, f'{NODE_TEST}//modular')
    harness.expect(result, True)
    assert passed(result) == {'modular'}, result.stdout[-4000:]


def test_every_test_and_example_links_the_support(root):
    # webcpp.run, webcpp.run-fail and webcpp.example link the pre-js on emscripten; a program
    # webcpp.link links, which a browser runs, does not.
    result = harness.run_b2(root, '-a', '-d+2', *EMSCRIPTEN, 'libs/browser_demo/test',
                            'libs/browser_demo/example')
    harness.expect(result, True)
    assert 'node-pre.js' in link_line(root, result, 'reads')
    assert 'node-pre.js' in link_line(root, result, 'hello')
    assert 'node-pre.js' not in link_line(root, result, 'page')


def test_natively_the_support_is_a_header(root):
    harness.without_emscripten(root)
    result = harness.run_b2(root, '-a', '-d+2', 'libs/browser_demo/test//reads')
    harness.expect(result, True)
    assert 'tools/node-test/include' in result.stdout and 'node-pre.js' not in result.stdout


def test_a_failure_reaches_the_report(root):
    harness.replace(root / 'libs/browser_demo/test/reads_test.cpp',
                    'BOOST_TEST_EQ(line, "hello");', 'BOOST_TEST_EQ(line, "goodbye");')
    result = harness.run_b2(root, '-a', '--dump-tests', '--out-xml=emscripten.xml', *EMSCRIPTEN,
                            'libs/browser_demo/test')
    # It fails on what it read from the host, not on an empty file.
    harness.expect(result, True, "('hello' == 'goodbye') failed")
    report = reported(root, 'emscripten')
    assert report.returncode == 1, (report.stdout, report.stderr)
    assert report.stderr.splitlines() == ['report: emscripten: browser_demo/reads: run'], (
        report.stderr)


def test_link_only_builds_and_never_runs(root):
    # page's main returns 1, and it is linked for a browser, which node refuses: it passes because
    # it links, and nothing runs it.
    result = harness.run_b2(root, '-a', '-d+2', *EMSCRIPTEN, 'libs/browser_demo/example//page')
    harness.expect(result, True)
    assert passed(result) == {'page'}, (passed(result), result.stdout[-4000:])
    assert len(built(root, 'page.js')) == 1 and len(built(root, 'page.wasm')) == 1, (
        built(root, 'page.*'))
    assert not run_lines(result, 'page'), result.stdout[-4000:]
    assert not built(root, 'page.run') and not built(root, 'page.output')
    # The program alone, for a target that needs its files, is the explicit page-program, which
    # b2 names after its target.
    result = harness.run_b2(root, '-a', *EMSCRIPTEN, 'libs/browser_demo/example//page-program')
    harness.expect(result, True)
    assert len(built(root, 'page-program.js')) == 1, built(root, 'page-program.*')
    assert len(built(root, 'page-program.wasm')) == 1, built(root, 'page-program.*')
    # Natively, the ordinary lane does not build it: it declares emscripten alone.
    result = harness.run_b2(root, '-a', 'libs/browser_demo/example')
    harness.expect(result, True)
    assert not passed(result), result.stdout[-4000:]


def test_link_only_unresolved_symbol_fails(root):
    harness.replace(root / 'libs/browser_demo/example/page.cpp', 'int main() {\n    return 1;\n}',
                    'int defined_nowhere();\n\nint main() {\n    return defined_nowhere();\n}')
    result = harness.run_b2(root, '-a', *EMSCRIPTEN, 'libs/browser_demo/example//page')
    harness.expect(result, False, 'defined_nowhere')
    assert not passed(result), result.stdout[-4000:]


def test_artifacts_are_named_boost_s_way(root):
    # common.format-name's tags joined by '-': the toolset's version alone (60), d for debug,
    # and the variant; a release drops the d; asyncify builds in its own directory.
    for request, name in (((), 'shell-60-d-jspi.js'),
                          (('webcpp-suspend=asyncify',), 'shell-60-d-asyncify.js'),
                          (('variant=release',), 'shell-60-jspi.js')):
        result = harness.run_b2(root, '-a', *EMSCRIPTEN, *request,
                                'libs/browser_demo/test/variants//shell')
        harness.expect(result, True)
        assert built(root, name), (request, name, sorted((root / 'bin').rglob('shell*.js')))
    asyncify = built(root, 'shell-60-d-asyncify.js')
    assert asyncify[0].parent.name == 'webcpp-suspend-asyncify', asyncify


def test_variants_write_the_manifest_beside_the_jspi_artifact(root):
    result = harness.run_b2(root, '-a', '-d+2', *EMSCRIPTEN,
                            'libs/browser_demo/test/variants//shell.variants.json')
    harness.expect(result, True)
    manifests = built(root, 'shell.variants.json')
    assert len(manifests) == 1, manifests
    manifest = json.loads(manifests[0].read_text())
    assert manifest['jspi']['script'] == 'shell-60-d-jspi.js', manifest
    assert manifest['asyncify']['script'] == (
        'webcpp-suspend-asyncify/shell-60-d-asyncify.js'), manifest
    for entry in manifest.values():
        wasm = (manifests[0].parent / entry['script']).with_suffix('.wasm')
        assert wasm.stat().st_size == entry['bytes'], (entry, wasm)
    # A page loads the glue as an ES module.
    assert '-sMODULARIZE' in link_line(root, result, 'shell-60-d-jspi'), result.stdout[-4000:]
    assert '-sEXPORT_ES6' in link_line(root, result, 'shell-60-d-asyncify')


def test_variants_can_be_driven_without_relinking_dependencies(root):
    # A library's source usage belongs to each linked variant, not to its consumer.
    folder = root / 'libs/browser_demo/test/variants'
    library = root / 'libs/browser_demo/build.jam'
    library.write_text(library.read_text() + "\nobj support : support.cpp ;\n"
                       "alias supported : : : : <source>support <include>include ;\n")
    (library.parent / 'support.cpp').write_text('int support() { return 7; }\n')
    (folder / 'shell.cpp').write_text('#include <cstdio>\nint support();\n'
                                     'int main() { std::printf("support=%d\\n", support()); }\n')
    jam = folder / 'Jamfile'
    jam.write_text(jam.read_text().replace(
        'webcpp.variants shell : shell.cpp ;',
        'webcpp.variants shell : shell.cpp : <library>/webcpp/browser_demo//supported ;')
        + '\nwebcpp.targets emscripten ;\nwebcpp.original node ;\n'
        'webcpp.drive loads : .//shell : <dependency>shell.variants.json : load.mjs ;\n'
        'webcpp.lane load : loads : emscripten ;\n')
    for name in ('package.json', 'package-lock.json'):
        (folder / name).write_bytes((folder.parent / 'driver' / name).read_bytes())
    (folder / 'load.mjs').write_text("""import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
const manifestUrl = pathToFileURL(join(dirname(process.argv.at(-1)), 'shell.variants.json'))
const manifest = JSON.parse(readFileSync(manifestUrl, 'utf8'))
for (const variant of ['jspi', 'asyncify']) {
    const lines = []
    const {default: factory} = await import(new URL(manifest[variant].script, manifestUrl))
    await factory({print: line => lines.push(line)})
    assert.deepEqual(lines, ['support=7'])
}
console.log('both linked variants loaded')
""")
    result = harness.run_b2(root, '-a', '-d+2', *EMSCRIPTEN,
                            'libs/browser_demo/test/variants//load')
    harness.expect(result, True, 'both linked variants loaded')
    assert passed(result) == {'loads'}, (passed(result), result.stdout[-4000:])


def test_variants_asked_for_with_javascript_exceptions_are_refused(root):
    # b2 cannot take an optional property back from a request: the jspi variant would be linked
    # with JavaScript exceptions, and the manifest and the size table would give it as jspi's.
    for request, target in ((('webcpp-suspend=asyncify',), 'shell.variants.json'),
                            (('exception-handling=on-js',), 'shell.sizes.md')):
        result = harness.run_b2(root, '-a', *EMSCRIPTEN, *request,
                                f'libs/browser_demo/test/variants//{target}')
        harness.expect(result, False, 'webcpp.variants shell in libs/browser_demo/test/variants/'
                       'Jamfile builds both suspension variants itself')
        assert not built(root, 'shell*.js') and not built(root, target), request


def test_the_size_table_lists_every_variant(root):
    result = harness.run_b2(root, '-a', *EMSCRIPTEN,
                            'libs/browser_demo/test/variants//shell.sizes.md')
    harness.expect(result, True, '| shell |')
    tables = built(root, 'shell.sizes.md')
    assert len(tables) == 1 and tables[0].read_text().startswith('| program | jspi |'), tables


def test_the_size_table_is_built_from_release_builds_alone(root):
    # Published sizes are those of release builds: webcpp.size-table requires <variant>release,
    # so a build that asks for debug still writes its table, and the manifest and programs it
    # reads, at variant=release, under b2's release directory.
    result = harness.run_b2(root, '-a', *EMSCRIPTEN, 'variant=debug',
                            'libs/browser_demo/test/variants//shell.sizes.md')
    harness.expect(result, True, '| shell |')
    tables = built(root, 'shell.sizes.md')
    manifests = built(root, 'shell.variants.json')
    assert len(tables) == 1 and 'release' in tables[0].parts, tables
    assert manifests and all('release' in m.parts and 'debug' not in m.parts
                             for m in manifests), manifests


def test_variants_are_not_built_natively(root):
    harness.without_emscripten(root)
    result = harness.run_b2(root, '-a', 'libs/browser_demo/test/variants//shell.sizes.md')
    harness.expect(result, True)
    assert not built(root, 'shell.sizes.md') and not built(root, 'shell.variants.json')


def test_drive_runs_its_program_on_each_target(root):
    # The test builds driven and runs `node drive.mjs --program <program>`: the program's
    # JavaScript on emscripten, the program itself natively.
    lanes = harness.run_lanes(root, {
        'emscripten': ('-a', '-d+2', '--build-dir=bin/lane-emscripten', *EMSCRIPTEN,
                       'libs/browser_demo/test/driver//driver'),
        'native': ('-a', '-d+2', '--build-dir=bin/lane-native',
                   'libs/browser_demo/test/driver//driver'),
    })
    for name, result in lanes.items():
        harness.expect(result, True, 'drive.mjs: the program is ready')
        assert passed(result) == {'driven'}, (name, result.stdout[-4000:])
    assert re.search(r'"node" "[^"]*/drive\.mjs" "--program" "[^"]*/driven\.js"',
                     lanes['emscripten'].stdout), lanes['emscripten'].stdout[-4000:]
    # The ordinary lanes never build it: only its own lane does.
    result = harness.run_b2(root, '-a', *EMSCRIPTEN, 'libs/browser_demo/test')
    harness.expect(result, True)
    assert 'driven' not in passed(result), result.stdout[-4000:]
    # A driver that fails fails the test, as a run, in the report.
    harness.replace(root / 'libs/browser_demo/test/driver/drive.mjs',
                    "import { spawnSync } from 'node:child_process';\n",
                    "import { spawnSync } from 'node:child_process';\n\nprocess.exit(1);\n")
    lane = 'emscripten.browser_demo.driver'
    result = harness.run_b2(root, '-a', '--dump-tests', f'--out-xml={lane}.xml', *EMSCRIPTEN,
                            'libs/browser_demo/test/driver//driver')
    harness.expect(result, True)
    report = reported(root, lane)
    assert report.returncode == 1, (report.stdout, report.stderr)
    assert report.stderr.splitlines() == [f'report: {lane}: browser_demo/driven: run'], (
        report.stderr)


def leftovers(root: Path) -> list[str]:
    """The processes ps lists whose command names the scratch superproject root."""
    listed = subprocess.run(['ps', '-A', '-o', 'pid=,stat=,command='], capture_output=True,
                            text=True, check=True).stdout.splitlines()
    return [line for line in listed if str(root) in line and ' Z' not in line[:12]]


def test_a_hanging_drive_is_stopped_within_its_bound(root):
    # A driver that hangs, and a driver whose program hangs, fail the test once its bound has
    # passed, here 5 s by the requirement <webcpp-drive-timeout>, as a run failure the report
    # names, and leave no process behind: drive.py stops the driver's whole group.
    jamfile = root / 'libs/browser_demo/test/driver/Jamfile'
    harness.replace(jamfile, 'webcpp.drive driven : driven.cpp : :',
                    'webcpp.drive driven : driven.cpp : <webcpp-drive-timeout>5 :')
    driver = root / 'libs/browser_demo/test/driver/drive.mjs'
    program = root / 'libs/browser_demo/test/driver/driven.cpp'
    original = (driver.read_text(), program.read_text())
    lane = 'native.browser_demo.driver'
    for plant, toolset in (
        (lambda: harness.replace(driver, "import { spawnSync } from 'node:child_process';\n",
                                 "import { spawnSync } from 'node:child_process';\n\n"
                                 'setInterval(() => {}, 1000);\nawait new Promise(() => {});\n'),
         ()),
        (lambda: harness.replace(program, '    std::puts("ready");\n',
                                 '    for (;;) {\n        std::this_thread::sleep_for('
                                 'std::chrono::seconds(1));\n    }\n'), ()),
        (lambda: harness.replace(program, '    std::puts("ready");\n',
                                 '    for (volatile int spin = 0;; spin = spin + 1) {\n    }\n'),
         EMSCRIPTEN),
    ):
        driver.write_text(original[0])
        program.write_text(original[1].replace('#include <cstdio>\n',
                                               '#include <chrono>\n#include <cstdio>\n'
                                               '#include <thread>\n'))
        plant()
        name = 'emscripten.browser_demo.driver' if toolset else lane
        began = time.monotonic()
        result = harness.run_b2(root, '-a', '--dump-tests', f'--out-xml={name}.xml', *toolset,
                                'libs/browser_demo/test/driver//driver', timeout=300)
        took = time.monotonic() - began
        harness.expect(result, True)
        assert re.search(r'drive: webcpp\.drive driven in libs/browser_demo/test/driver/Jamfile: '
                         r'the driver of \S*/driven(\.js)? did not end within 5 s; it was stopped '
                         'with every process of its group', result.stdout), result.stdout[-4000:]
        report = reported(root, name)
        assert report.stderr.splitlines() == [f'report: {name}: browser_demo/driven: run'], (
            report.stderr)
        assert took < 200, took
        assert not leftovers(root), leftovers(root)


def test_a_drive_outside_every_lane_is_refused(root):
    result = harness.run_b2(root, '-d0', 'declared-lanes')
    harness.expect(result, True)
    assert result.stdout == ('browser_demo driver libs/browser_demo/test/driver emscripten '
                             'original\n'
                             'browser_demo driver libs/browser_demo/test/driver native '
                             'original\n'), (
        result.stdout)
    jamfile = root / 'libs/browser_demo/test/driver/Jamfile'
    text = jamfile.read_text()
    lane = 'webcpp.lane driver : driven : native emscripten ;\n'
    shown = 'webcpp.drive driven in libs/browser_demo/test/driver/Jamfile'
    for lanes, message in (
        ('', f'{shown} is in no own lane; name it in a webcpp.lane that names its targets'),
        ('webcpp.lane driver : driven : emscripten ;\n',
         f'{shown} is built for native, which no own lane that names it runs on'),
    ):
        jamfile.write_text(text.replace(lane, lanes))
        harness.expect(harness.run_b2(root, '-d0', 'declared-lanes'), False, message)
    # A Jamfile without webcpp.original cannot say how the script runs.
    jamfile.write_text(text.replace('webcpp.original node ;\n', ''))
    harness.expect(harness.run_b2(root, '-d0', 'declared-lanes'), False,
                   'webcpp.drive driven: webcpp.original must come first, in '
                   'libs/browser_demo/test/driver/Jamfile')


def test_native_build_needs_no_emsdk(root):
    # Without `using emscripten`, a native build of a library that declares emscripten builds its
    # native programs, and asks for no Emscripten.
    harness.without_emscripten(root)
    result = harness.run_b2(root, '-a', 'libs/browser_demo/test', 'libs/browser_demo/example')
    harness.expect(result, True)
    assert passed(result) == TESTS | {NATIVE_ALONE}, (passed(result), result.stdout[-4000:])
    outputs = built(root, 'hello.output')
    assert len(outputs) == 1 and outputs[0].read_text() == 'hello, node\n', outputs


def prepared(case):
    """case, run on a scratch superproject whose .local holds the emsdk."""
    def run(root):
        harness.link_emsdk(root)
        case(root)
    run.__name__ = case.__name__
    return run


CASES = [prepared(case) for case in (
    test_emscripten_lane_runs_under_node,
    test_example_expected_survives_source_dependencies,
    test_size_table_ignores_linked_source_dependencies,
    test_a_launcher_is_refused_on_emscripten,
    test_input_file_is_read_from_the_host,
    test_a_program_mounts_the_host_s_directories_itself,
    test_programs_are_wasm32,
    test_a_link_is_optimized_as_its_compile,
    test_suspend_variants_build_apart,
    test_position_independent_code_builds_apart,
    test_a_native_build_ignores_the_variant,
    test_a_test_ends_as_its_main_ends,
    test_every_test_and_example_links_the_support,
    test_natively_the_support_is_a_header,
    test_a_program_node_cannot_run_is_refused,
    test_a_failure_reaches_the_report,
    test_link_only_builds_and_never_runs,
    test_link_only_unresolved_symbol_fails,
    test_artifacts_are_named_boost_s_way,
    test_variants_write_the_manifest_beside_the_jspi_artifact,
    test_variants_can_be_driven_without_relinking_dependencies,
    test_variants_asked_for_with_javascript_exceptions_are_refused,
    test_the_size_table_lists_every_variant,
    test_the_size_table_is_built_from_release_builds_alone,
    test_variants_are_not_built_natively,
    test_drive_runs_its_program_on_each_target,
    test_a_hanging_drive_is_stopped_within_its_bound,
    test_a_drive_outside_every_lane_is_refused,
    test_native_build_needs_no_emsdk,
)]


if __name__ == '__main__':
    sys.exit(harness.run_cases('emscripten_test', CASES, sys.argv[1:],
                               fixtures=('browser_demo', 'node_test_demo')))
