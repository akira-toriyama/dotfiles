"""Tests for scripts/run_tests.py: it must not report OK for a test that did not run."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import run_tests

PASSES = """
import unittest

class T(unittest.TestCase):
    def test_a(self) -> None: pass
    def test_b(self) -> None: pass
    @unittest.skip("not here")
    def test_c(self) -> None: pass
"""

FAILS = """
import subprocess
import unittest

class T(unittest.TestCase):
    def test_a(self) -> None:
        subprocess.run(["echo", "from a child process"], check=True)
        self.assertEqual("the value it got", "the value it wants")
"""


class Run(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_files(self, **files: str) -> tuple[int, str]:
        for name, text in files.items():
            (self.dir / f"{name}.py").write_text(text, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = run_tests.run(self.dir, jobs=2)
        return code, out.getvalue()

    def test_the_counts_of_every_file_are_added_up(self) -> None:
        code, out = self.run_files(test_one=PASSES, test_two=PASSES)
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"Ran 6 tests in 2 files in .* 2 skipped\nOK\n$")

    def test_one_failing_file_fails_the_run_and_shows_its_output(self) -> None:
        code, out = self.run_files(test_one=PASSES, test_two=FAILS, test_three=PASSES)
        self.assertEqual(code, 1, out)
        summary = out.index("===== test_two.py (exit 1) =====")
        self.assertLess(out.index("test_one.py"), summary)
        self.assertLess(out.index("test_three.py"), summary)
        self.assertIn("from a child process", out[summary:])
        self.assertIn("'the value it got' != 'the value it wants'", out[summary:])
        self.assertRegex(out, r"Ran 7 tests in 3 files .*\nFAILED: test_two.py\n$")

    def test_a_file_that_ran_no_test_fails(self) -> None:
        for why, text in {
            "it does not import": "import no_such_module",
            "it has no tests": "x = 1",
            "it exits 0 without a summary": "import os; os._exit(0)",
            "a signal kills it": "import os; os.kill(os.getpid(), 9)",
        }.items():
            with self.subTest(why):
                code, out = self.run_files(test_one=PASSES, test_two=text)
                self.assertEqual(code, 1, out)
                self.assertIn("\nFAILED: test_two.py\n", out)

    def test_a_directory_without_tests_fails(self) -> None:
        code, out = self.run_files()
        self.assertEqual(code, 1)
        self.assertIn("no test_*.py in", out)


if __name__ == "__main__":
    unittest.main()
