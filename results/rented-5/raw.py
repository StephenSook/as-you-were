#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Opens the packed files of this folder. ../rented-4/raw.py does the work, with the same words, and this program names this folder when no
other one is named:
raw.py check | raw.py unpack <folder> <new> | raw.py again"""
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    if sys.argv[1:] in (["check"], ["again"]):
        sys.argv.append(str(HERE))
    runpy.run_path(str(HERE.parent / "rented-4/raw.py"), run_name="__main__")
