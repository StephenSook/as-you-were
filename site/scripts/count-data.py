#!/usr/bin/env python3
"""Packs the recording of the hundred crashes for the page that counts them: a browser unpacks gzip, and not the xz of results/.

  count-data.py [<folder of the recording> <folder to write>]

src/count/recording.json holds the SHA-256 of each file as it is unpacked. When a file is another one, nothing is written.
"""
import gzip
import hashlib
import json
import lzma
from pathlib import Path
import sys

SITE = Path(__file__).resolve().parents[1]


def main(source=SITE.parent / "results/hundred/hundred-1", out=SITE / "public/hundred"):
    # Git may check a text file out with the line ends of Windows.
    files = {"panics": (source / "panics.txt").read_bytes().replace(b"\r\n", b"\n")}
    for name in ("asks", "listens"):
        with lzma.open(source / f"{name}.txt.xz") as file:
            files[name] = file.read()
    for name, known in json.loads((SITE / "src/count/recording.json").read_text("utf-8")).items():
        if hashlib.sha256(files[name]).hexdigest() != known:
            raise ValueError(f"{name} in {source} is not the recording that src/count/recording.json names")
    out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        if name == "panics":
            (out / "panics.txt").write_bytes(text)
        else:
            (out / f"{name}.txt.gz").write_bytes(gzip.compress(text, mtime=0))
    print(f"count-data: {', '.join(files)} written to {out}")


if __name__ == "__main__":
    if len(sys.argv) not in (1, 3):
        sys.exit(__doc__)
    try:
        main(*map(Path, sys.argv[1:]))
    except (OSError, EOFError, ValueError, lzma.LZMAError) as error:
        sys.exit(f"count-data: {error}")
