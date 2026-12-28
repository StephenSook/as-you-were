#!/usr/bin/env python3
"""Runs pytest and writes down how each test ended, by name. pytest itself ends with 0 also when it skipped every test.

pytest_told.py <file> <words for pytest>...    adds lines "<how it ended><tab><name>" to the file, as which.py reads them"""
import os
import sys

sys.path[0] = os.getcwd()  # as "python3 -m pytest" has it: no program of tests/ci is in the way of a test

import pytest  # noqa: E402


class Told:
    def __init__(self, file):
        self.file, self.ended = file, []

    def pytest_collection_finish(self, session):
        self.ended = [[item.nodeid, "listed"] for item in session.items]
        self.at = {name: n for n, (name, _) in enumerate(self.ended)}

    def pytest_runtest_logreport(self, report):
        row, expected = self.ended[self.at[report.nodeid]], hasattr(report, "wasxfail")
        if report.failed:
            row[1] = "failed"
        elif report.skipped:
            row[1] = "xfailed" if expected else "skipped"
        elif report.when == "call":
            row[1] = "xpassed" if expected else "passed"

    def pytest_sessionfinish(self):
        with open(self.file, "a", encoding="utf-8") as file:
            for name, how in self.ended:
                file.write(f"{how}\t{' '.join(name.split())}\n")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    sys.exit(pytest.main(["--rootdir", os.getcwd(), *sys.argv[2:]], plugins=[Told(os.path.abspath(sys.argv[1]))]))
