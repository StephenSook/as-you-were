#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The table of results/virtax-suite/README.md, as page.py prints it, with each test counted once.

  once.py <folder of the run with crashes>

One test of virtax starts its own program once more for itself, and that one writes the same name and "ok" before the test does. page.py and
judge.py count both lines where they say how many tests had come to their end. They were fixed in plan.txt before the runs and stay as they
were. This program was written after the runs. It takes the last end of each test, which is the test's own."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge  # noqa: E402
import page  # noqa: E402


class Once(judge.Run):
    def __init__(self, folder):
        super().__init__(folder)
        self.ended = sorted({test: (clock, test, end) for clock, test, end in self.ended}.values())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    judge.Run = Once
    page.main(Path(sys.argv[1]))
