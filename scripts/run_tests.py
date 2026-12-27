#!/usr/bin/env python3
"""Run the unittest files of scripts/ in parallel, each file in its own process.

    nix develop .#lint --command python3 scripts/run_tests.py         # what CI runs
    nix develop .#lint --command python3 scripts/run_tests.py -j 1    # one at a time

A file that passes gets one line. The whole output of a file that fails is printed after
every file has finished, so it is at the end of the CI log.

A file passes only if it exits 0 and unittest reports the number of tests it ran.
unittest itself exits 1 for a file that does not import and 5 for a file with no tests,
but a file that calls os._exit(0) ends with exit 0 and no number.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "scripts"

RAN = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)
SKIPPED = re.compile(r"^(?:OK|FAILED) \(.*?skipped=(\d+)", re.MULTILINE)


@dataclass(frozen=True)
class Result:
    name: str
    exit_code: int
    seconds: float
    output: str

    @property
    def tests(self) -> int | None:
        """The number of tests unittest says it ran, or None if it did not say."""
        ran = RAN.findall(self.output)
        return int(ran[-1]) if ran else None

    @property
    def skipped(self) -> int:
        skipped = SKIPPED.findall(self.output)
        return int(skipped[-1]) if skipped else 0

    @property
    def passed(self) -> bool:
        return self.exit_code == 0 and self.tests is not None

    def line(self) -> str:
        count = "no test count" if self.tests is None else f"tests: {self.tests}"
        skipped = f", skipped: {self.skipped}" if self.skipped else ""
        status = "ok" if self.passed else "FAIL"
        return f"{status:4} {self.seconds:6.1f}s  {self.name}  ({count}{skipped})"


def run_file(path: Path) -> Result:
    start = time.monotonic()
    done = subprocess.run(
        [
            *(sys.executable, "-m", "unittest", "discover"),
            *("-s", str(path.parent), "-p", path.name),
        ],
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    seconds = time.monotonic() - start
    return Result(path.name, done.returncode, seconds, done.stdout)


def run(directory: Path, jobs: int) -> int:
    # The largest file first, as a stand-in for the slowest: a slow file that starts
    # last runs alone while the other workers have nothing left to do.
    files = sorted(
        directory.glob("test_*.py"), key=lambda p: p.stat().st_size, reverse=True
    )
    if not files:
        print(f"error: no test_*.py in {directory}", file=sys.stderr)
        return 1

    start = time.monotonic()
    results: list[Result] = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for future in as_completed([pool.submit(run_file, f) for f in files]):
            results.append(future.result())
            print(results[-1].line(), flush=True)
    seconds = time.monotonic() - start

    failed = sorted((r for r in results if not r.passed), key=lambda r: r.name)
    for r in failed:
        print(f"\n===== {r.name} (exit {r.exit_code}) =====\n{r.output.rstrip()}")

    tests = sum(r.tests or 0 for r in results)
    skipped = sum(r.skipped for r in results)
    print(
        f"\nRan {tests} tests in {len(results)} files in {seconds:.1f}s"
        f" with {jobs} at a time, {skipped} skipped"
    )
    if failed:
        print(f"FAILED: {', '.join(r.name for r in failed)}")
        return 1
    print("OK")
    return 0


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the unittest files of scripts/ in parallel.",
        epilog="Exits 0 if every file passed, and 1 if one failed.",
    )
    parser.add_argument(
        "-j",
        "--jobs",
        type=positive,
        default=os.process_cpu_count() or 1,
        metavar="N",
        help="how many files to run at a time (default: the number of CPUs)",
    )
    return run(TESTS, parser.parse_args(argv).jobs)


if __name__ == "__main__":
    sys.exit(main())
