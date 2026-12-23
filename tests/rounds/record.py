"""Export a single outside transcript. Only the two replays decide its verdict."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

if __package__:
    from .judge import OUTCOMES, judge, read
    from .faults import catalog, schedule
    from .witness import SILENT
else:
    from judge import OUTCOMES, judge, read
    from faults import catalog, schedule
    from witness import SILENT

HERE = Path(__file__).resolve().parent
RAW = {"events.jsonl": "witness.jsonl", "meta.json": "server.json",
       "verdict.json": "close.json", "guest.jsonl": "guest.jsonl", "caller.jsonl": "caller.jsonl"}


def rows(path):
    data, ok = read(path)
    if not ok:
        raise ValueError("missing or truncated " + path.name)
    return data


def put(path, data):
    with path.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def line(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()


def sums(path):
    output = []
    for p in sorted(path.iterdir()):
        if p.is_symlink() or not p.is_file() or not re.fullmatch(r"[\w.-]+", p.name):
            raise ValueError("unexpected run file")
        if p.name != "SHA256SUMS":
            output.append(f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n")
    return "".join(output).encode()


def seal(path):
    data = sums(path)
    (path / "SHA256SUMS").write_bytes(data)


def samples(answers, end):
    # Keep the last received answer in each interval, except at a return
    # from silence, where the first new number is the one to check.
    buckets = {}
    for a in answers:
        i = a["t_ms"] // 100
        if not i or i-1 in buckets or i not in buckets:
            buckets[i] = a["count"]
    if not 0 <= end <= 600_000:
        raise ValueError("clock outside trial")
    return [(100*i, buckets.get(i)) for i in range(end // 100 + 1)]


def derived(path):
    meta, = rows(path / "server.json")
    events = rows(path / "witness.jsonl")
    answers = rows(path / "guest.jsonl")
    origin = rows(path / "caller.jsonl")[0]["t_ms"]
    counts = samples([dict(a, t_ms=a["t_ms"] - origin) for a in answers], events[-1]["t_ms"] - origin)
    csv = "t_ms,count\n" + "".join(f"{t},{n if n is not None else ''}\n" for t, n in counts)
    visible = []
    for i, e in enumerate(events, 1):
        step, data = e["step"], e["data"]
        if step == "panic":
            t, file, number, text = data["offset_ms"], data["console"], 1, data["line"]
        elif step in ("kernel_changed", "second_linux", "full_server", "protected", "machine_runs"):
            t, file, number, text = e["t_ms"], "witness.jsonl", i, step
        elif step == "stream" and data["result"] == "continuous":
            t, file, number, text, step = e["t_ms"], "witness.jsonl", i, "continuous", "machine_runs"
        else:
            continue
        if file not in {"witness.jsonl", f'console-{meta["server"]}.log'} or (
                text not in (path / file).read_text().splitlines()[number - 1]):
            raise ValueError("event source")
        current = [a for a in answers if t-100 < a["t_ms"] <= t]
        visible.append(dict(t_ms=t-origin, step=step, server=int(bool(e["server"])),
                            count=current[-1]["count"] if current else None, text=text,
                            kind="planted crash" if step == "panic" else "recorded",
                            file=file, line=number))
    return {"events.jsonl": b"".join(map(line, visible)), "count.csv": csv.encode(),
            "cases.json": line([meta["trial"]])}


def go(checker, path):
    result = subprocess.run([checker, path], check=True, timeout=30, capture_output=True, text=True)
    outcome = result.stdout.strip()
    if outcome not in OUTCOMES:
        raise ValueError("no independent verdict")
    return outcome


def build(dest):
    subprocess.run(["go", "build", "-o", dest, HERE / "recheck.go"], check=True, timeout=90)
    return dest


def check(path, checker):
    if sums(path) != (path / "SHA256SUMS").read_bytes():
        raise ValueError("checksum mismatch")
    with tempfile.TemporaryDirectory() as d:
        raw = Path(d)
        for name, source in RAW.items():
            put(raw / name, (path / source).read_bytes())
        for p in path.glob("console-*.log"):
            put(raw / p.name, p.read_bytes())
        python = judge(raw)
        other = go(checker, path)
        if python == other == "PASS":
            if any((path / name).read_bytes() != b for name, b in derived(path).items()):
                raise ValueError("stale timeline")
        return python, other


def pack(source, path, checker):
    if not re.fullmatch(r"run-[a-z0-9-]+", path.name):
        raise ValueError("run id")
    meta, = rows(source / "meta.json")
    trial = meta["trial"]
    provenance = meta.get("provenance")
    if not provenance:
        # The archived round has a commit date but no wall clock sample.
        provenance = json.loads((HERE / "source.json").read_text())
        if provenance["evidence"].get(meta["event_id"]) != sha256(sums(source)).hexdigest():
            raise ValueError("unknown archive")
        provenance.pop("evidence")
    path.mkdir(mode=0o700, parents=True)
    for name, dest in RAW.items():
        p = source / name
        if p.is_symlink() or not p.is_file():
            raise ValueError("raw input")
        put(path / dest, p.read_bytes())
    for p in source.glob("console-*.log"):
        if p.is_symlink() or p.name not in {"console-scan.log", f'console-{meta["server"]}.log'}:
            raise ValueError("console")
        put(path / p.name, p.read_bytes())
    put(path / "meta.json", line(dict(**provenance, run_id=path.name, clock="caller",
        sample=False, real=False, virtax=True, servers=1, mode=trial["case"], rig="qemu",
        seed=trial["seed"], expected=trial["expected"], observed=judge(source),
        server_slot=meta["server"], version=meta["virtax"], nested=True)))
    for name, data in derived(path).items():
        put(path / name, data)
    seal(path)
    python, other = check(path, checker)
    if python != other:
        raise ValueError(f"disagreement {python} / {other}")
    put(path / "verdict.json", line(dict(python=python, go=other)))
    seal(path)
    return python


def interval(k, n):
    """Invert the two exact binomial tails (Clopper-Pearson)."""
    def lower(hits):
        if not hits:
            return 0.0
        lo, hi = 0., 1.
        for _ in range(60):
            p = (lo + hi) / 2
            tail = sum(math.comb(n, j)*p**j*(1-p)**(n-j) for j in range(hits, n+1))
            if tail < .025:
                lo = p
            else:
                hi = p
        return hi
    return [round(lower(k), 9), round(1-lower(n-k), 9)]


def controls(root, checker):
    base = root / "witness-checks"
    reports = rows(base / "rounds.jsonl")
    cases = json.loads((base / "cases.json").read_text())
    if cases != list(schedule(*catalog(), len(cases)//3)) or len(cases) != len(reports):
        raise ValueError("missing attempts")
    grouped = {}
    with tempfile.TemporaryDirectory() as d:
        for i, (case, row) in enumerate(zip(cases, reports), 1):
            name = f'{case["round"]}-{case["case"]}'
            dest = Path(d) / ("run-" + name)
            answer = pack(base / name, dest, checker)
            if (answer != row["verdict"] or any(row[k] != v for k, v in case.items())
                    or row["hits"] != 1 or row["observed"] != case["reason"]
                    and not (case["case"] == "panic" and row["observed"] in SILENT)):
                raise ValueError("unsupported result " + name)
            group = grouped.setdefault(case["case"], dict(answers=[], lines=[]))
            group["answers"].append(answer)
            group["lines"].append(i)
    for group in grouped.values():
        answers = group.pop("answers")
        totals = Counter(answers)
        n = len(answers)
        group.update(n=n, totals={k: totals[k] for k in OUTCOMES}, ci95=interval(totals["PASS"], n))
    plain = grouped["panic"]
    return {"control-plain": dict(value=plain["totals"]["PASS"], unit="rounds continued",
            n=plain["n"], worst=None, must_fail=True, rig="qemu", cases=grouped,
            console_scan="archive excerpts only",
            commit=json.loads((HERE / "source.json").read_text())["commit"], run="run-plain",
            source_line=f'results/witness-checks/rounds.jsonl:{plain["lines"][0]}')}


def facts(root, checker, other=None, verify=False):
    found = controls(root, checker)
    for key, value in (other or {}).items():
        if key in found:
            raise ValueError("duplicate fact " + key)
        found[key] = value
    data = (json.dumps(found, indent=2, sort_keys=True) + "\n").encode()
    target = root / "facts.json"
    if verify:
        if target.read_bytes() != data:
            raise ValueError("facts.json differs from the result files")
    else:
        with tempfile.TemporaryDirectory(dir=root) as d:
            tmp = Path(d) / "facts.json"
            put(tmp, data)
            os.replace(tmp, target)
    print("facts:", len(found))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as d:
        print(pack(args.source, args.output, build(Path(d) / "recheck")))
