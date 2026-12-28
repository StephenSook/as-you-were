#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The list of the tests for the counted runs, from practice runs.

  make_list.py <programs.tsv> <new folder> <folder of a run>... [--also <file>]

A test is on the list when it passed in each of these runs. Of a run with crashes only what was over before its first panic is read, so
that nothing that a crash did can take a test off the list. A test that virtax marks as ignored is in neither file.
The file after --also names tests that failed in a practice run when no panic had come, by no fault of the machine: package, kind, program,
test and why, in my words. They are left out, also when they passed in these runs.
It writes tests.tsv (package, kind, program, test), left-out.tsv (the same, in how many of the runs that had it it failed, and why:
what it said the first time, or my words) and programs.tsv, which has for each program the words that leave these tests out."""
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge  # noqa: E402

SAID = re.compile(r"^thread '([^']+)' \(\d+\) panicked at (.*)$")


def reasons(folder):
    """What each failed test of each program said, from the lines after `panicked at`."""
    found, its, rows = {}, None, [row.split(" ", 2)[-1] for row in judge.read(folder, "viewed.txt").splitlines()]
    for number, row in enumerate(rows):
        if begun := judge.RUN.fullmatch(row):
            its = begun.groups()
        elif its and (said := SAID.fullmatch(row)):
            found.setdefault((*its, said[1]), f"{said[2].rstrip(':')}: {' '.join(rows[number + 1].split())[:200]}")
    return found


def main():
    words, also = sys.argv[1:], []
    if "--also" in words[:-1]:
        at = words.index("--also")
        also = [line.split("\t") for line in Path(words[at + 1]).read_text().splitlines() if line and not line.startswith("#")]
        del words[at:at + 2]
    if len(words) < 3 or any(len(row) != 5 for row in also):
        sys.exit(__doc__)
    programs, out, folders = Path(words[0]), Path(words[1]), [Path(name) for name in words[2:]]
    ran, failed, said = {}, {}, {}
    for folder in folders:
        its = judge.Run(folder)
        first = min(its.panics, default=None)
        ended = {}
        for clock, key, _ in its.ended:
            if (first is None or clock < first) and its.end(key) != "ignored":
                ended[key] = clock
        for key in ended:
            ran[key] = ran.get(key, 0) + 1
            if its.end(key) == "FAILED":
                failed[key] = failed.get(key, 0) + 1
                if key not in said:
                    said[key] = reasons(folder).get(key, "it did not say why")
        print(f"{folder}: {len(its.passed()):,} passed, {len(its.panics)} panics" + (f", read until the first one" if first else ""))
    for *key, text in also:
        key = tuple(key)
        if key not in ran:
            sys.exit(f"--also names a test that did not run: {' '.join(key)}")
        failed.setdefault(key, 0)
        said[key] = text
    out.mkdir()
    tests = sorted(key for key in ran if key not in failed)
    (out / "tests.tsv").write_text("".join("\t".join(key) + "\n" for key in tests))
    (out / "left-out.tsv").write_text("".join("\t".join((*key, f"{failed[key]} of {ran[key]}", said[key])) + "\n" for key in sorted(failed)))
    rows = []
    for line in programs.read_text().splitlines():
        words = line.split("\t")[:5]
        away = [key[3] for key in sorted(failed) if key[:3] == tuple(words[:3])]
        rows.append("\t".join(words + (["--exact"] + [word for name in away for word in ("--skip", name)] if away else [])))
    (out / "programs.tsv").write_text("\n".join(rows) + "\n")
    print(f"{len(tests):,} tests on the list, {len(failed)} left out, {len(rows)} programs")


if __name__ == "__main__":
    main()
