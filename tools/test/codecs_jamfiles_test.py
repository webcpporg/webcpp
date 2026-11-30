#!/usr/bin/env python3
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Builds every fixture of tools/test/fixtures/codecs_jamfiles, a Jamfile as a user of
webcpp::codecs writes it (b2's raw exe), with b2 as a user runs it, and checks its outcome file:
the build's status, the lines a failure prints, and a program's output (CODING-GUIDELINES.md
chapter 8), through user_jamfiles.py. The cases are the spec's scenario "A program that encodes hex
builds no compiled library" (program, and program_no_exceptions with `<exception-handling>off`; the
build prints no line that names boost_url) and its scenario "percent needs its own target"
(percent), each on native, wasip2, wasip3 and Emscripten.

Unlike secure's, this test has no fixture per message of libs/codecs/test/messages: a message of
codecs includes test support headers (the format under refusal, the toy types), which a user's
Jamfile does not have, so the refusals run in codecs' own tests on every lane that has the compiler
(plan finding F19).

The scratch superproject holds libs/config, libs/secure and libs/codecs. Run with the names of some
cases to run only those, and with --target <name> to run one target."""

from __future__ import annotations

import sys

import harness
import user_jamfiles

CASES = harness.FIXTURES / 'codecs_jamfiles'

# Cases whose outcome needs code that is not merged yet, as crypto_jamfiles_test.py's NOT_YET.
NOT_YET: dict[str, str] = {}


def main(argv: list[str]) -> int:
    return user_jamfiles.main('codecs_jamfiles', CASES, ('config', 'secure', 'codecs'), NOT_YET,
                              argv)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
