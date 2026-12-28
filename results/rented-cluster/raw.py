#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# It runs only cluster_sum.py --check of the run's own programs, reads files only, uses no network, and writes nothing
# outside a temporary folder of its own: Go builds there, and Python writes no bytecode.
"""The runs of this folder were played and judged with the programs of lab commit ac50e5d06. Its 55 test files lie in
results/rented-cluster/tests-ac50e5d06/. The programs in tests/ of this repository are of another commit and do not read
these runs, so the runs are judged again with the programs of the run, not with them.
raw.py again [<folder>]   asks cluster_sum.py --check of tests-ac50e5d06 about the folder, which judges each run once more,
                          and compares what it says with again.txt. It needs Go"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "rented-cluster" / "tests-ac50e5d06" / "tests" / "rounds"


def again(folder):
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ, TMPDIR=d, GOCACHE=f"{d}/go-cache", GOPATH=f"{d}/go", GOTOOLCHAIN="local", GOPROXY="off",
                   GOFLAGS="", PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-B", str(TOOLS / "cluster_sum.py"), "--check", str(folder)], capture_output=True,
                              text=True, timeout=1200, env=env, cwd=d)
    said = done.stdout.replace(str(folder), folder.name)
    want = (folder / "again.txt").read_text(encoding="utf-8")
    if done.returncode or said != want:
        sys.exit(f"{folder.name}: the programs of the run say otherwise today ({done.returncode}):\n{said}{done.stderr[-2000:]}")
    print(said, end="")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["again"]:
            again(Path(__file__).resolve().parent)
        case ["again", folder]:
            again(Path(folder).resolve())
        case _:
            sys.exit(__doc__)
