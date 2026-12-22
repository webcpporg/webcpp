#!/usr/bin/env python3
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""Check CBOR's public corpus command with the Python running the tool suite."""

from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]


class CborCorpusTest(unittest.TestCase):
    """The supported interpreter must reproduce the committed acceptance data."""

    def test_committed_corpus_is_reproducible(self) -> None:
        result = subprocess.run(
            [sys.executable, "libs/data_formats/tools/import_corpus.py", "--check"],
            cwd=ROOT, capture_output=True, text=True, check=False, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS: 338 independent corpus fixtures", result.stdout)


if __name__ == "__main__":
    unittest.main()
