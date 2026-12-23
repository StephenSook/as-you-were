"""Keep the existing FACT records and derive the round facts from original replies."""
import argparse
import json
from pathlib import Path
import tempfile

from rounds import record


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
    with tempfile.TemporaryDirectory() as d:
        record.facts(root, record.build(Path(d) / "recheck"), read(root), args.check or bool(args.mode))
