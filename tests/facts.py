"""Keep the existing FACT records and derive the round facts from original replies."""
import argparse
import json
from pathlib import Path
import tempfile

import os
import subprocess
import sys


def read(root):
    found = {}
    for path in sorted(root.rglob("*")):
        if (not path.is_file() or path.name == "facts.json" or "early" in path.parts
                or "superseded" in path.parts):
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if not line.startswith("FACT "):
                continue
            where = f"{path.as_posix()}:{number}"
            fact = json.loads(line[5:])
            if set(fact) != {"id", "value", "unit", "n", "worst", "commit", "run"}:
                raise ValueError(where + ": unexpected fact fields")
            name = fact.pop("id")
            if name in found:
                raise ValueError(where + ": duplicate " + name)
            found[name] = dict(fact, source_line=where)
    return found


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("mode", choices=["check"], nargs="?")
    args = parser.parse_args()
    root = Path("results")
    verify = args.check or bool(args.mode)
    markers = read(root)
    target = root / "facts.json"
    rounds = Path(__file__).with_name("rounds")
    if rounds.is_dir() or (root / "witness-checks").exists():
        from rounds import record
        for report in sorted(root.glob("bench-*/meta.json")):
            subprocess.run([sys.executable, rounds / "bench.py", "--check", "--run", report.parent.name],
                           check=True, timeout=30)
        with tempfile.TemporaryDirectory() as d:
            record.facts(root, record.build(Path(d) / "recheck"), markers, verify)
    else:
        # The standalone claims checker also runs on repositories with only FACT lines.
        if not markers or target.exists() and "control-plain" in json.loads(target.read_bytes()):
            sys.exit("missing raw results")
        data = (json.dumps(markers, indent=2, sort_keys=True) + "\n").encode()
        if verify:
            if not target.is_file() or target.read_bytes() != data:
                sys.exit("facts.json differs from the result files")
        else:
            with tempfile.TemporaryDirectory(dir=root) as d:
                tmp = Path(d) / "facts.json"
                tmp.write_bytes(data)
                os.replace(tmp, target)
