#!/usr/bin/env python3
"""What a round has to show, what counts as caught, and what is only measured. All of it stands in bars.json, and both judges
read their limits there. plan.sha256 holds its hash, so a bar does not move by accident.

bars.py readme [--check]     the same as tables, written between the two marks in README.md. With --check it only says whether
                             that is what stands there
"""
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MARKS = "<!-- made by tests/rounds/bars.py readme -->", "<!-- end of what bars.py made -->"


def whole(name, folder=HERE):
    raw = (folder / name).read_bytes()
    hashes = dict(reversed(line.split()) for line in (folder / "plan.sha256").read_text().splitlines())
    if hashes.get(name) != sha256(raw).hexdigest():
        raise ValueError("input checksum of " + name)
    return raw


BARS = json.loads(whole("bars.json"))


def limit(name):
    return BARS["limits"][name]["value"]


def planted(case, takeover):
    """What counts as caught when this was planted. Only a crash ends otherwise with a second Linux of ours."""
    found = {p.get("takeover", False): p for p in BARS["planted"] if p["case"] == case}
    return found.get(takeover) or found[False]


def names(them):
    return " ".join(f"`{name}`" for name in them)


def table(*rows):
    return "\n".join("| " + " | ".join(row) + " |" for row in [rows[0], ["---"] * len(rows[0]), *rows[1:]])


def tables():
    points = [["", "What has to be shown", "Checks", "FAIL", "INCOMPLETE"]]
    for p in [*BARS["points"], dict(BARS["files"], point="")]:
        points.append([str(p["point"]), p["shown"], names(p["checks"]), names(p.get("FAIL", p.get("INVALID"))),
                       names(p["INCOMPLETE"])])
    limits = [["Limit", "", "What it means"]]
    limits += [[f"`{name}`", f"{bar['value']:,}", bar["means"]] for name, bar in BARS["limits"].items()]
    faults = [["Case", "What is done", "Caught if the round is", "with one of", "and never with"]]
    for p in BARS["planted"]:
        faults.append([f"`{p['case']}`", p["done"], f"{p['expected']} `{p['reason']}`", names(p.get("one_of", [])),
                       names(p.get("none_of", []))])
    measured = [["Only measured", "What it says"], *([f"`{name}`", says] for name, says in BARS["measured"].items())]
    return "\n\n".join(table(*rows) for rows in (points, limits, faults, measured))


def readme(check, path=HERE / "README.md"):
    text = path.read_text(encoding="utf-8")
    if [text.count(mark) for mark in MARKS] != [1, 1]:
        sys.exit(f"{path.name} does not have the two marks once each")
    before, rest = text.split(MARKS[0])
    wanted = "\n\n".join([before + MARKS[0], tables(), MARKS[1] + rest.split(MARKS[1])[1]])
    if check and wanted != text:
        sys.exit(f"{path.name} says something else than bars.json: python3 tests/rounds/bars.py readme")
    if not check:
        path.write_bytes(wanted.encode())


if __name__ == "__main__":
    if sys.argv[1:] not in (["readme"], ["readme", "--check"]):
        sys.exit(__doc__)
    readme(len(sys.argv) == 3)
