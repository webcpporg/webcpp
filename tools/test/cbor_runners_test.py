#!/usr/bin/env python3
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Exercise CBOR's public verification commands with a sanitizer-detected defect."""

from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
LIBRARY = ROOT / "libs/data_formats"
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
RECOVERED = """#include <cstdio>
int overflow() {
    static bool reported = false;
    if (!reported) {
        std::puts("No errors detected.");
        std::fputs("fixture.cpp:1:1: runtime error: signed integer overflow\\n", stderr);
        reported = true;
    }
    return 0;
}
"""
CLEAN = "int overflow() { return 0; }\n"


class CborRunnerTest(unittest.TestCase):
    """A sanitizer report must make each public command fail."""

    def exercise(self, runner: str, fixture: str, surface: str = "readers") -> None:
        """Run the public CLI in a scratch copy, with a real sanitizer toolchain."""
        with tempfile.TemporaryDirectory(prefix="cbor runner ") as directory:
            root = Path(directory)
            tests = root / "test/cbor"
            tests.mkdir(parents=True)
            (root / "tools").mkdir()
            for script in (runner, "cbor_runner.py"):
                shutil.copyfile(LIBRARY / "tools" / script, root / "tools" / script)
            command = [
                sys.executable, "-IBWerror", str(root / "tools" / runner),
                "--webcpp", str(root), "--boost", str(root), "--compiler", COMPILER,
            ]
            if runner == "fuzz_cbor.py":
                shutil.copyfile(
                    LIBRARY / "test/cbor/corpus-manifest.json", tests / "corpus-manifest.json"
                )
                name = "fuzz.cpp" if surface == "readers" else f"fuzz_{surface}.cpp"
                (tests / name).write_text(
                    fixture + '#include <cstddef>\nextern "C" int LLVMFuzzerTestOneInput('
                    'unsigned char const*, std::size_t size) { '
                    'return size == 17 ? 0 : overflow(); }\n',
                    encoding="utf-8",
                )
                command += [
                    "--dependencies", str(root), "--output", str(root / "results"),
                    "--runs", "512", "--surfaces", surface,
                ]
            else:
                (tests / "overflow_test.cpp").write_text(
                    fixture + "int main() { volatile int result = overflow(); "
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
            if runner == "fuzz_cbor.py":
                log = root / "results" / surface / "run.log"
                self.assertTrue(log.is_file(), output)
                output += log.read_text(encoding="utf-8")
                if fixture != DEFECT:
                    self.assertIn("Done 512 runs", output)
                    self.check_seeds(log.parent / "seeds", surface)
            if fixture == CLEAN:
                self.assertEqual(result.returncode, 0, output)
                return
            if fixture == RECOVERED:
                self.assertIn("No errors detected.", output)
                self.assertIn("Sanitizer diagnostic", output)
            self.assertIn("runtime error: signed integer overflow", output)
            self.assertNotEqual(result.returncode, 0, output)

    def check_seeds(self, path: Path, surface: str) -> None:
        """Check the complete revision 25 contents independently of the generator."""
        stamp = sha256()
        files = sorted(path.iterdir())
        for item in files:
            digest = sha256(item.read_bytes())
            self.assertEqual(item.name, digest.hexdigest())
            stamp.update(item.name.encode() + b"\0" + digest.digest())
        if surface == "encoder":
            self.assertEqual(len(files), 342)
            expected = "126ed42fbd1cc1857f7cef6a655434d52bd8a8e11c34ad99efc841232ebdb0e6"
        else:
            self.assertEqual(len(files), 330)
            expected = "39cf916cb10f5805519522c5b0d7a5b09a6e521c0719c6080ff6075037f39b42"
        self.assertEqual(stamp.hexdigest(), expected)

    def test_fuzz_stops_on_undefined_behavior(self) -> None:
        self.exercise("fuzz_cbor.py", DEFECT)

    def test_verification_stops_on_undefined_behavior(self) -> None:
        self.exercise("verify_cbor.py", DEFECT)

    def test_fuzz_rejects_diagnostic_with_successful_exit(self) -> None:
        self.exercise("fuzz_cbor.py", RECOVERED)

    def test_verification_rejects_diagnostic_with_successful_exit(self) -> None:
        self.exercise("verify_cbor.py", RECOVERED)

    def test_fuzz_accepts_clean_wire_and_encoder(self) -> None:
        for surface in ("wire", "encoder"):
            with self.subTest(surface=surface):
                self.exercise("fuzz_cbor.py", CLEAN, surface)

    def test_json_bridge_links_charconv_sources(self) -> None:
        """Boost.JSON 1.93 needs the Charconv objects even without Document."""
        with tempfile.TemporaryDirectory(prefix="cbor json ") as directory:
            root = Path(directory)
            for relative in ("tools", "test/cbor", "libs/charconv/src"):
                (root / relative).mkdir(parents=True)
            for name in ("verify_cbor.py", "cbor_runner.py"):
                shutil.copyfile(LIBRARY / "tools" / name, root / "tools" / name)
            sources = {
                "libs/charconv/src/from_chars.cpp": "int read_number() { return 10; }",
                "libs/charconv/src/to_chars.cpp": "int write_number() { return 10; }",
                "tools/boost_json.cpp": "int read_number(); int write_number(); "
                                        "int bridge() { return read_number() - write_number(); }",
                "test/cbor/boost_json_test.cpp": "int bridge(); int main() { return bridge(); }",
            }
            for relative, source in sources.items():
                (root / relative).write_text(source + "\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-IBWerror", str(root / "tools/verify_cbor.py"),
                 "--webcpp", str(root), "--boost", str(root), "--compiler", COMPILER,
                 "--sanitize", "boost_json"],
                capture_output=True, text=True, check=False, timeout=120,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("PASS: 1 test executable(s)", result.stdout)

    def test_verification_accepts_clean_exit(self) -> None:
        self.exercise("verify_cbor.py", CLEAN)


if __name__ == "__main__":
    unittest.main()
