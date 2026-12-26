"""given.py <run folder or .tar.xz> ... <new folder>: lays out what count.py reads, one folder for each case of each run.

count.py was written from folders of this form. Nothing is counted here. Each file is a copy, byte for byte, and order.json
says when the server was told to crash (asked_ns of the step "panic"), or null in the case in which nothing was to happen. A
crash that was planned and not ordered gets no folder, because count.py would take it for that case. It is named here."""
import json
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path

CLIENTS = "kube.jsonl watch-nodes.jsonl watch-pods.jsonl clients.jsonl psql.txt old.json one.log two.log".split()


def lay_out(run, out, name):
    """The folders made. A file that the run does not have is named here, and count.py calls it missing."""
    made = []
    for folder in sorted(run.glob("*-clients")):
        case = folder.name.removesuffix("-clients")
        steps = [json.loads(line) for line in (run / case / "events.jsonl").read_text().splitlines()]
        asked = [s["data"]["asked_ns"] for s in steps if s["step"] == "panic"]
        if len(asked) > 1:
            raise SystemExit(f"{name} {case}: {len(asked)} orders to crash")
        if not asked and not case.endswith("-live"):
            print(f"{name} {case}: no order to crash", file=sys.stderr)
            continue
        to = out / f"{name}-{case.split('-', 1)[1]}"
        to.mkdir()
        for path in [folder / f for f in CLIENTS] + [run / "settings.json"]:
            if path.is_file():
                shutil.copyfile(path, to / path.name)
            else:
                print(f"{to.name}: no {path.name}", file=sys.stderr)
        (to / "order.json").write_text(json.dumps({"asked_ns": asked[0] if asked else None}) + "\n")
        made.append(to)
    return made


def main(runs, out):
    out = Path(out)
    out.mkdir()
    for run in map(Path, runs):
        with tempfile.TemporaryDirectory() as there:
            name = run.name.removesuffix(".tar.xz")
            if run.is_file():
                with tarfile.open(run) as packed:
                    packed.extractall(there, filter="data")
                run = Path(there) / name
            made = lay_out(run, out, name)
            if not made:
                raise SystemExit(f"{name}: no case with clients in it")
            print(*made, sep="\n")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    main(sys.argv[1:-1], sys.argv[-1])
