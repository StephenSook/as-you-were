"""Export a single outside transcript. Only the two replays decide its verdict."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

if __package__:
    from .judge import OUTCOMES, SAID, form_of, read, release, report
    from .faults import catalog, schedule
    from .run import observed
    from .witness import SILENT
else:
    from judge import OUTCOMES, SAID, form_of, read, release, report
    from faults import catalog, schedule
    from run import observed
    from witness import SILENT

HERE = Path(__file__).resolve().parent
# The lines of older recorded rounds do not have these.
NEWER = {"waited_ms", "met_by", "next_wait_ms", "next_wait_at_ms", "next_wait_by", "new_connection_ms", "resent",
         "rig"}
RAW = {"events.jsonl": "witness.jsonl", "meta.json": "server.json",
       "verdict.json": "close.json", "guest.jsonl": "guest.jsonl", "caller.jsonl": "caller.jsonl",
       "tcp.jsonl": "tcp.jsonl", "packets.pcap": "packets.pcap"}


# A round of an older form can be packed too, and the judges say so. The packets need a right.
NEEDED = RAW.keys() - {"tcp.jsonl", "packets.pcap"}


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


def plan(source, meta):
    """What the run was to do, as it was written before its first round. Up to form 5 a round was packed with only its own
    line, taken out of what it says itself."""
    if form_of(meta) <= 5:
        return line([meta["trial"]])
    written = source.parent / "cases.json"
    if not written.is_file():
        raise ValueError("the plan of its run, cases.json, has to lie beside the folder of a round")
    return line(json.loads(written.read_text()))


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
            t, file, text = data["seen_ms"], data["console"], data["line"]
            number = (path / file).read_text().splitlines().index(text) + 1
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
        # The order to crash is not the crash: the server still answered after it.
        times = dict(asked_ms=data["asked_ms"] - origin, seen_ms=t - origin,
                     seen_by=data["seen_by"]) if step == "panic" else {}
        visible.append(dict(**times, t_ms=t-origin, step=step, server=int(bool(e["server"])),
                            count=current[-1]["count"] if current else None, text=text,
                            kind="planted crash" if step == "panic" else "recorded",
                            file=file, line=number))
    return {"events.jsonl": b"".join(map(line, visible)), "count.csv": csv.encode()} | (
        {"cases.json": plan(path, meta)} if form_of(meta) <= 5 else {})


def fits(row, said):
    """Does the line of a round say what the judges say today?"""
    return all(row[k] == said[k] for k in SAID if k in row or k not in NEWER)


def go(checker, path):
    result = subprocess.run([checker, path], check=True, timeout=30, capture_output=True, text=True)
    answer = json.loads(result.stdout)
    if answer["verdict"] not in OUTCOMES:
        raise ValueError("no independent verdict")
    return answer


NO_GO = "The second judge (tests/rounds/recheck.go) is written in Go, and this computer has no go. On Ubuntu: sudo apt install golang-go"


def build(dest):
    if not shutil.which("go"):
        sys.exit(NO_GO)
    subprocess.run(["go", "build", "-o", dest, HERE / "recheck.go"], check=True, timeout=90)
    return dest


def check(path, checker):
    """The verdicts of the two replays."""
    return tuple(answer["verdict"] for answer in replays(path, checker))


def replays(path, checker):
    """All that the two judges say."""
    if sums(path) != (path / "SHA256SUMS").read_bytes():
        raise ValueError("checksum mismatch")
    with tempfile.TemporaryDirectory() as d:
        raw = Path(d)
        for name, source in RAW.items():
            if name in NEEDED or (path / source).exists():
                put(raw / name, (path / source).read_bytes())
        for p in path.glob("*.log"):
            put(raw / p.name, p.read_bytes())
        python = report(raw)
        other = go(checker, path)
        if python["verdict"] == other["verdict"] == "PASS":
            if any((path / name).read_bytes() != b for name, b in derived(path).items()):
                raise ValueError("stale timeline")
        return python, other


def pack(source, path, checker):
    if not re.fullmatch(r"run-[a-z0-9-]+", path.name):
        raise ValueError("run id")
    meta, = rows(source / "meta.json")
    trial = meta["trial"]
    provenance = meta["provenance"]
    path.mkdir(mode=0o700, parents=True)
    for name, dest in RAW.items():
        p = source / name
        if name not in NEEDED and not p.exists():
            continue
        if p.is_symlink() or not p.is_file():
            raise ValueError("raw input")
        put(path / dest, p.read_bytes())
    for p in source.glob("*.log"):
        if p.is_symlink() or p.name not in {"console-scan.log", "guest-console.log",
                                            f'console-{meta["server"]}.log'}:
            raise ValueError("console")
        put(path / p.name, p.read_bytes())
    # The rounds of older forms were all made on a virtual server.
    rig = meta.get("rig", "qemu")
    real = rig == "metal"
    put(path / "meta.json", line(dict(**provenance, run_id=path.name, clock="caller",
        sample=False, real=real, virtax=True, servers=1, mode=trial["case"], rig=rig,
        seed=trial["seed"], expected=trial["expected"], observed=report(source)["verdict"],
        **{k: meta[k] for k in ("stage", "by_hand")},
        server_slot=meta["server"], version=meta["virtax"], nested=not real)))
    for name, data in ({"cases.json": plan(source, meta)} | derived(path)).items():
        put(path / name, data)
    seal(path)
    python, other = replays(path, checker)
    if python != other:
        raise ValueError(f"disagreement {python} / {other}")
    put(path / "verdict.json", line(dict(python=python["verdict"], go=other["verdict"],
        **{k: python[k] for k in SAID})))
    seal(path)
    return python["verdict"]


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


def before_the_crash(folder, on_disk):
    """Of the writes that the machine had confirmed to the caller when the panic was seen on the server's console: how many
    were on its disk afterwards, and how many there were. What it confirmed later did not have to outlive a crash. None:
    nothing was read from the disk, or no panic was seen. cluster_judge.py and cluster_sum.py count the same way."""
    seen = [e["data"]["seen_ms"] for e in rows(folder / "events.jsonl") if e["step"] == "panic"]
    if len(seen) != 1 or on_disk is None:
        return None
    confirmed = sum(a["t_ms"] <= seen[0] for a in rows(folder / "guest.jsonl"))
    return min(on_disk, confirmed), confirmed


def controls(root, checker):
    base = root / "witness-checks"
    reports = rows(base / "rounds.jsonl")
    cases = json.loads((base / "cases.json").read_text())
    form = form_of(rows(base / f'{cases[0]["round"]}-{cases[0]["case"]}' / "meta.json")[0])
    if (cases != list(schedule(catalog(), [c["seed"] for c in cases[::3]], by_seed=form > 5))
            or len(cases) != len(reports)):
        raise ValueError("missing attempts")
    grouped, commits, releases, rigs, writes = {}, set(), set(), set(), []
    with tempfile.TemporaryDirectory() as d:
        for i, (case, row) in enumerate(zip(cases, reports), 1):
            name = f'{case["round"]}-{case["case"]}'
            dest = Path(d) / ("run-" + name)
            pack(base / name, dest, checker)
            said, = rows(dest / "verdict.json")
            answer = said["python"]
            if (answer != row["verdict"] or not fits(row, said) or not observed(base / name, case)
                    or any(row[k] != v for k, v in case.items())
                    or row["hits"] != 1 or row["observed"] != case["reason"]
                    and not (case["case"] == "panic" and row["observed"] in SILENT)):
                raise ValueError("unsupported result " + name)
            made, = rows(dest / "meta.json")
            commits.add(made["commit"])
            releases.add(release(made["version"]))
            rigs.add(made["rig"])
            group = grouped.setdefault(case["case"], dict(answers=[], lines=[], confirmed=[], on_disk=[],
                                                          met_by=Counter(), disk_lost_writes=0))
            group["answers"].append(answer)
            group["confirmed"].append(said["confirmed"])
            group["on_disk"].append(said["on_disk"])
            if said["met_by"]:
                group["met_by"][said["met_by"]] += 1
            group["disk_lost_writes"] += "disk_lost_writes" in said["reasons"]
            if case["case"] == "panic":
                writes.append(before_the_crash(base / name, said["on_disk"]))
            group["lines"].append(i)
    for group in grouped.values():
        answers = group.pop("answers")
        totals = Counter(answers)
        n = len(answers)
        group.update(n=n, totals={k: totals[k] for k in OUTCOMES}, ci95=interval(totals["PASS"], n))
    if len(commits) != 1 or len(releases) != 1 or len(rigs) != 1:
        raise ValueError("a series has one commit, one virtax and one kind of server")
    plain = grouped["panic"]
    made = dict(worst=None, must_fail=True, rig=rigs.pop(), console_scan="checked", commit=commits.pop(),
                virtax=releases.pop(), run="run-plain",
                source_line=f'results/witness-checks/rounds.jsonl:{plain["lines"][0]}')
    return {"control-plain": dict(made, value=plain["totals"]["PASS"], unit="rounds continued", n=plain["n"], cases=grouped),
            "control-plain-confirmed-before-on-disk": dict(made, **on_the_disk(writes))}


def on_the_disk(writes):
    """These crashes together, as a fact says it. One after which nothing was read from the disk is in neither number, and
    then the unit says so."""
    read = [w for w in writes if w]
    return dict(value=sum(kept for kept, _ in read), n=sum(confirmed for _, confirmed in read),
                unit="writes" + f", the disk was read after {len(read)} of {len(writes)} crashes" * (len(read) < len(writes)))


def facts(root, checker, other=None, verify=False):
    found = controls(root, checker)
    for key, value in (other or {}).items():
        if key in found:
            raise ValueError("duplicate fact " + key)
        found[key] = value
    data = (json.dumps(found, indent=2, sort_keys=True) + "\n").encode()
    target, name = root / "facts.json", found["control-plain"]["run"]
    with tempfile.TemporaryDirectory(dir=root) as d:
        # A fact names a run, and the run lies beside it under that name.
        pack(root / "witness-checks/1-panic", Path(d) / name, checker)
        if verify:
            if target.read_bytes() != data:
                raise ValueError("facts.json differs from the result files")
            if not (root / name).is_dir() or sums(Path(d) / name) != sums(root / name):
                raise ValueError(name + " differs from the result files")
        else:
            put(Path(d) / "facts.json", data)
            if (root / name).exists():
                os.replace(root / name, Path(d) / "old")
            os.replace(Path(d) / name, root / name)
            os.replace(Path(d) / "facts.json", target)
    print(f"facts: {len(found)} facts, as the result files say")


def ask(folder, checker):
    """Both judges on one folder, as it was recorded or packed. The folder stays as it is."""
    if (folder / "SHA256SUMS").exists():
        return replays(folder, checker)
    with tempfile.TemporaryDirectory() as d:
        pack(folder, Path(d) / "run-asked", checker)
        return replays(Path(d) / "run-asked", checker)


# Runs in the tree of another commit. Its record.py can be older than some of the names here.
THEN = """
import json, sys
from pathlib import Path
tree, folder, made = map(Path, sys.argv[1:])
sys.path.insert(0, str(tree / "tests/rounds"))
import record
checker = record.build(made / "recheck")
if not (folder / "SHA256SUMS").exists():
    record.pack(folder, made / "run-asked", checker)
    folder = made / "run-asked"
answers = (record.replays(folder, checker) if hasattr(record, "replays")
           else [dict(verdict=v) for v in record.check(folder, checker)])
print(json.dumps(answers))
"""


def elsewhere(commit, repository):
    """What docs/COMMITS.md says of a commit that is not in this history: its id here and what of its files is the same, or
    (None, "private") for one that is kept in my private repository, or (None, None)."""
    page = Path(repository) / "docs/COMMITS.md"
    for line in page.read_text(encoding="utf-8").splitlines() if page.is_file() else ():
        row = re.fullmatch(r"\| `([0-9a-f]{12})` \| `([0-9a-f]{12})` \| (.+) \|", line)
        if row and commit.startswith(row[1]):
            return row[2], row[3]
        if "kept in my private repository" in line and f"`{commit[:12]}`" in line:
            return None, "private"
    return None, None


def then(folder, repository=HERE.parents[1]):
    """The judges of the commit that this round was made with: their answers, and the commit.

    Programs of that commit run here, and it is the round that names it. So only a commit of our own
    history is taken, never one that merely lies in the store, as that of a pull request does. The hashes
    come from the round too: they show that it says to have used these very programs. They are no proof of
    who made the round, and none that it is true.

    Some commits got another id when this history was published. docs/COMMITS.md has it, and that one is asked, on the same
    two conditions: it is in our history, and each program is the one that the round names."""
    meta, = rows(folder / "meta.json")
    made = meta.get("provenance", meta)  # A packed round has it one level higher.
    commit, named = made.get("commit"), made.get("source_sha256")
    if not isinstance(commit, str) or not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("the round names no commit")
    if not isinstance(named, dict) or not named:
        raise ValueError("the round names no programs that it used")
    git = ["git", "-C", repository]

    def ours(one):
        return any(subprocess.run([*git, "merge-base", "--is-ancestor", one, tip], capture_output=True).returncode == 0
                   for tip in ("HEAD", "refs/remotes/origin/main"))
    if not ours(commit):
        named_as, (twin, files) = commit, elsewhere(commit, repository)
        if files == "private":
            raise ValueError(f"commit {commit} is a lab commit, kept in my private repository. Its programs are not here, so none is run. "
                             "The sums that a round names can be held against a commit of this repository only where "
                             "docs/COMMITS.md gives one")
        found = subprocess.run([*git, "rev-parse", "-q", "--verify", f"{twin}^{{commit}}"], capture_output=True, text=True).stdout.strip()
        if not twin or not found or not ours(found):
            whole = subprocess.run([*git, "rev-parse", "--is-shallow-repository"], capture_output=True, text=True).stdout.strip() != "true"
            raise ValueError(f"commit {commit}{f', here {twin} (docs/COMMITS.md),' if twin else ''} is not in the history that is here, "
                             "and no program of another one is run"
                             + ("" if whole else ". This is not the whole history. Get it first: git fetch --unshallow"))
        commit = found
        print(f"The round names commit {named_as[:12]}. In this repository it is {twin}, {files} (docs/COMMITS.md). "
              "Its judges are asked, if each program is the one that the round names.", file=sys.stderr)
    with tempfile.TemporaryDirectory() as d:
        tree, work = Path(d) / "tree", Path(d) / "work"
        tree.mkdir()
        work.mkdir()
        files = subprocess.run([*git, "archive", commit, "tests"], check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", tree], input=files, check=True)
        there = tree / "tests/rounds"
        used = {p.name for p in there.glob("*.py")} | {"recheck.go", "cases.json", "plan.sha256"}
        if (there / "bars.json").exists():  # Before that the limits stood in the judges.
            used.add("bars.json")
        # Form 6 names what drives a server too, and each shell script.
        beside = {f"../{p.parent.name}/{p.name}" for part in ("qemu", "metal") for p in (tree / "tests" / part).glob("*")}
        beside |= {p.name for p in there.glob("*.sh")}
        for name in sorted(used | named.keys()):
            if name not in named:
                raise ValueError(f"the round does not say that it used {name}, so it is not asked")
            if name not in used | beside or sha256((there / name).read_bytes()).hexdigest() != named[name]:
                raise ValueError(f"{name} of that commit is not the one that this round used")
        said = subprocess.run([sys.executable, "-I", "-c", THEN, tree, folder.resolve(), work], check=True,
                              stdout=subprocess.PIPE, text=True, timeout=300).stdout
    return commit, json.loads(said)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ask both judges about the folder of one round.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path, nargs="?", help="pack the round into this new folder too, named run-...")
    parser.add_argument("--then", action="store_true",
                        help="ask the judges of the commit that the round was made with, not those of today")
    args = parser.parse_args()
    if args.then:
        if args.output:
            parser.error("--then only asks")
        try:
            commit, answers = then(args.folder)
        except ValueError as exc:
            raise SystemExit(str(exc))
        for name, answer in zip(("judge.py", "recheck.go"), answers):
            print(json.dumps(dict(judge=name, commit=commit, **answer)))
        raise SystemExit
    with tempfile.TemporaryDirectory() as d:
        checker = build(Path(d) / "recheck")
        if args.output:
            pack(args.folder, args.output, checker)
        for name, answer in zip(("judge.py", "recheck.go"), ask(args.output or args.folder, checker)):
            print(json.dumps(dict(judge=name, **answer)))
