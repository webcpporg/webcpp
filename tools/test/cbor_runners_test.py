#!/usr/bin/env python3
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Exercise CBOR's public verification commands with a sanitizer-detected defect."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
COMPILER = os.environ.get("WEBCPP_TEST_FUZZ_CXX") or shutil.which("clang++-18") or (
    "/opt/homebrew/opt/llvm/bin/clang++"
    if Path("/opt/homebrew/opt/llvm/bin/clang++").is_file() else "clang++"
)
DEFECT = """#include <limits>
int overflow() {
    volatile int value = (std::numeric_limits<int>::max)();
    return value + 1;
}
"""


class CborRunnerTest(unittest.TestCase):
    """A sanitizer report must make each public command fail."""

    def exercise(self, runner: str) -> None:
        """Run the real CLI over a tiny defective target without CBOR dependencies."""
        with tempfile.TemporaryDirectory(prefix="cbor runner ") as directory:
            root = Path(directory)
            for name in ("tools", "test", "research"):
                (root / name).mkdir()
            shutil.copyfile(ROOT / "libs/cbor/tools" / runner, root / "tools" / runner)
            command = [
                sys.executable, str(root / "tools" / runner),
                "--webcpp", str(root), "--boost", str(root), "--compiler", COMPILER,
            ]
            if runner == "fuzz.py":
                (root / "research/corpus-manifest.json").write_text(
                    json.dumps({"fixtures": [{"hex": "00"}]}), encoding="utf-8"
                )
                (root / "test/fuzz.cpp").write_text(
                    DEFECT + '#include <cstddef>\nextern "C" int LLVMFuzzerTestOneInput('
                    'unsigned char const*, std::size_t) { return overflow(); }\n',
                    encoding="utf-8",
                )
                command += [
                    "--dependencies", str(root), "--output", str(root / "results"),
                    "--runs", "1", "--surfaces", "readers",
                ]
            else:
                (root / "test/overflow_test.cpp").write_text(
                    DEFECT + "int main() { volatile int result = overflow(); "
                    "static_cast<void>(result); return 0; }\n", encoding="utf-8",
                )
                command += ["--sanitize", "overflow"]
            environment = os.environ.copy()
            environment["UBSAN_OPTIONS"] = "halt_on_error=0"
            result = subprocess.run(
                command, capture_output=True, text=True, check=False,
                timeout=120, env=environment,
            )
            output = result.stdout + result.stderr
            if runner == "fuzz.py":
                log = root / "results/readers/run.log"
                self.assertTrue(log.is_file(), output)
                output += log.read_text(encoding="utf-8")
            self.assertIn("runtime error: signed integer overflow", output)
            self.assertNotEqual(result.returncode, 0, output)

    def test_fuzz_stops_on_undefined_behavior(self) -> None:
        self.exercise("fuzz.py")

    def test_verification_stops_on_undefined_behavior(self) -> None:
        self.exercise("verify.py")


if __name__ == "__main__":
    unittest.main()
