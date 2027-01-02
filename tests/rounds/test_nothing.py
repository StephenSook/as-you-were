"""Give each program that judges rounds too little to read. None of them may say that all is well."""

import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys


TESTS = Path(__file__).resolve().parents[1]
JUDGE = "rounds/judge.py"
DISK = "rounds/disk_judge.py"
DISKS = "rounds/disks_judge.py"
CLUSTER = "rounds/cluster_judge.py"
STOCK = "rounds/stock_judge.py"
K3S = "rounds/k3s_judge.py"
COMMIT = "commit/commit_judge.py"
SUITE = "virtax-suite/judge.py"
GO = "rounds/recheck.go"
STILL = "rounds/still/count.py"
SECOND = "second-count/count.py"
GUILTY = "rounds/next/guilty/judge.py"
COMMIT = "commit/commit_judge.py"
DOZENS = "rounds/dozens_judge.py"
IMAGES = "rounds/images_judge.py"

# The packed replay renames three witness files and checks a manifest.
COMMON = "caller.jsonl guest.jsonl tcp.jsonl packets.pcap console-1.log console-scan.log guest-console.log"
WITNESS = COMMON + " events.jsonl meta.json verdict.json"
CLIENT = "clients.jsonl trial.json verdict.json region.json"
KUBE = "kube.jsonl old.json watch-nodes.jsonl watch-pods.jsonl said.json"
FILES = {
    JUDGE: WITNESS,
    GO: COMMON + " witness.jsonl server.json close.json cases.json SHA256SUMS",
    DISK: "lives 1 2",
    DISKS: "cases.json key-scan.json machine-before.json machine-after.json dmesg.txt mounts.txt",
    CLUSTER: "cases.json",
    STOCK: "orders.jsonl",
    K3S: "orders.jsonl",
    COMMIT: "series.json",
    SUITE: "run.txt viewed.txt panics.txt",
    "rounds/cpu/count.py": "round.json console.txt far.txt tap.txt apart.txt arm.txt wake.jsonl vectors.txt",
    STILL: (
        "round.json console.txt wake.jsonl segfaults.txt mounts.txt watchdogs.txt counters.txt "
        "switched.txt system.txt restart.txt old.txt monitors.txt modes.txt last.json measured.txt"
    ),
    "rounds/signal/judge.py": "asked.jsonl question.txt console.txt where.txt",
    "rounds/uefi/count.py": "look.txt trace.txt",
    "hundred/count.py": "asks.txt listens.txt asks.pcap listens.pcap numbers.txt console-1.txt panics.txt",
    "hundred-count/count.py": "asks.txt listens.txt asks.pcap listens.pcap numbers.txt.gz panics.txt",
    "k3s-count/count.py": (
        "order.json settings.json old.json kube.jsonl clients.jsonl "
        "watch-nodes.jsonl watch-pods.jsonl psql.txt one.log two.log"
    ),
    SECOND: "caller.jsonl guest.jsonl tcp.jsonl events.jsonl packets.pcap",
    GUILTY: (
        "begun ended asks other-1 other-2 console.txt crashes.jsonl status.txt asks.json other-1.json other-2.json "
        "heard-asks.jsonl heard-other-1.jsonl heard-other-2.jsonl"
    ),
    COMMIT: "series.json",
    DOZENS: "cases.json plan.json key-scan.json later.jsonl memory.jsonl machines.json rounds.jsonl",
    IMAGES: "cases.json images.json key-scan.json clients.jsonl processes.jsonl rounds.jsonl region.json",
}


def readers():
    # These particular pytest suites also end in _judge.py. Do not exempt new matches.
    suites = {f"rounds/test_{name}.py" for name in ("cluster_judge", "disk_judge", "judge", "k3s_judge")}
    return {p.relative_to(TESTS).as_posix()
            for pattern in ("count.py", "judge.py", "*_judge.py", "recheck.go")
            for p in TESTS.rglob(pattern) if p.is_file()} - suites


def test_inventory():
    found = readers()
    assert found == set(FILES), f"uncovered: {found - FILES.keys()}, missing: {FILES.keys() - found}"


def empty_files(folder, names):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names.split():
        (folder / name).touch()


def write_rows(path, *rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def disk_inputs(root, case):
    # A single round plans numbered lives. A run has meta and discovers its rounds.
    if case in ("empty-run", "no-rounds", "empty-probe"):
        (root / "meta").write_text("" if case == "empty-run" else "broken by nothing\n")
        if case != "no-rounds":
            empty_files(root / "1-keep-probe", FILES[DISK])
    elif case == "empty-files":
        empty_files(root, FILES[DISK])
    else:
        (root / "lives").write_text("server,write:0:1:1\nserver,check:0:1:1\n")
        if case == "one-missing":
            (root / "1").write_text("DID server\nFLUSHED blocks=1\nDID write:0:1:1\n")


def disks_inputs(root, case):
    trials = [dict(round=n, case=kind, takeover=True, seed=7)
              for kind in ("live", "panic") for n in (1, 2)]
    if case == "empty-files":
        empty_files(root, FILES[DISKS])
        for disk, writers in (("boot", 2), ("data", 2), ("more", 3)):
            empty_files(root, f"disk-{disk}.json")
            for writer in range(writers):
                empty_files(root, f"heard-{disk}-{writer}.txt")
    else:
        write_rows(root / "cases.json", trials)
        if case == "plan-only":
            return
        write_rows(root / "key-scan.json", {"key_scan": "checked"})
        trials = trials[:-1]
    for trial in trials:
        folder = root / f"{trial['round']}-{trial['case']}"
        empty_files(folder, WITNESS)
        if case == "one-missing":
            write_rows(folder / "meta.json", trial)
            write_rows(folder / "events.jsonl", dict(step="open", data=trial))


def many_inputs(root, case, program):
    """Two machines on one server, or two images beside the witness. Of the crash one round is not there."""
    if case == "empty-files":
        empty_files(root, FILES[program])
        return
    numbers = (1, 2) if program == DOZENS else (1,)
    trials = [dict(round=n, case=kind, takeover=True, seed=7) for kind in ("live", "panic") for n in numbers]
    write_rows(root / "cases.json", trials)
    if program == IMAGES:
        write_rows(root / "images.json", dict(node="node@played", java="java@played"))
    if case == "plan-only":
        return
    write_rows(root / "key-scan.json", dict(key_scan="checked"))
    write_rows(root / "plan.json", dict(later_s=60))
    write_rows(root / "later.jsonl", *(dict(round=n, boot="a", word_ok=True) for n in numbers))
    write_rows(root / "clients.jsonl", dict(client="node", what="begin", said=dict(n=0, value="a")))
    write_rows(root / "processes.jsonl", dict(client="node", when="before", boot="a", programs=[[1, 1]]))
    for trial in trials[:-1]:
        folder = root / f"{trial['round']}-{trial['case']}"
        empty_files(folder, WITNESS)
        write_rows(folder / "meta.json", trial)
        write_rows(folder / "events.jsonl", dict(step="open", data=trial))


def session_inputs(root, case, program):
    # Same order format as test_k3s_judge.test_series_and_check.
    plan = [dict(case=kind, round=1, seed=7, takeover=False) for kind in ("live", "panic")]
    orders = [dict(plan[1], run=name, event_id=name, rig="qemu", virtax="vx", build="b", commit="c" * 40)
              for name in ("1-plain", "2-plain")]
    if case in ("empty-files", "empty-orders"):
        empty_files(root, FILES[program])
        if case == "empty-orders":
            return
    else:
        write_rows(root / "orders.jsonl", *orders)
        if case == "plan-only":
            return
    order = orders[0]
    run = root / order["run"]
    empty_files(run, "cases.json")
    if case == "one-missing":
        write_rows(run / "cases.json", plan)
    for trial in plan:
        witness = run / ("1-" + trial["case"])
        clients = run / (witness.name + "-clients")
        empty_files(witness, WITNESS)
        empty_files(clients, CLIENT + " " + (KUBE if program == K3S else "postgres-again.log"))
        if case == "one-missing":
            write_rows(clients / "trial.json", dict(trial, run=run.name, key_scan="checked"))
            write_rows(clients / "clients.jsonl", dict(client="psql", what="begin", said="BEGIN"))
            if trial["case"] == "panic":
                write_rows(witness / "events.jsonl", dict(step="dispatch", data=order),
                           dict(step="panic", data=dict(order, asked_ns=1)))


def rented_inputs(script, case):
    # The default plan is relative to __file__. Never use the checkout's results.
    reader = runpy.run_path(str(script))
    rounds = reader["ROUNDS"]
    assert len(rounds) == 8
    if case == "one-missing":
        # A changed boot is a decidable control (BEGAN ANEW) in each present round.
        for run in rounds[:-1]:
            folder = run / "judged/1-panic"
            empty_files(folder, FILES[SECOND])
            write_rows(folder / "guest.jsonl", dict(t_ms=1, boot="a", count=1, op="work", chain=""))
            write_rows(folder / "events.jsonl",
                       dict(step="open", data=dict(boot="a")),
                       dict(step="panic", data=dict(asked_ms=2, seen_ms=3, hits=1)),
                       dict(step="new_connection", data=dict(boot="b", answered_ms=4)),
                       dict(step="inspection", data=dict(boot="b")))
            assert reader["rented"](run).verdict == "BEGAN ANEW"


def commit_inputs(root, case):
    if case == "empty-files":
        empty_files(root, FILES[COMMIT])
    else:
        write_rows(root / "series.json", dict(kind="ours", rounds=0 if case == "no-rounds" else 1))


def cases(program):
    yield from ("no-arg", "missing", "empty", "empty-files")
    if program in (DISK, DISKS, STOCK, K3S, DOZENS, IMAGES):
        yield from ("plan-only", "one-missing")
    if program == DISK:
        yield from ("empty-run", "no-rounds", "empty-probe")
    if program in (STOCK, K3S):
        yield "empty-orders"
    if program == COMMIT:
        yield from ("no-rounds", "plan-only")
    if program in (DOZENS, IMAGES):
        yield "no-archive"  # --count of a folder without one
    if program == SECOND:
        yield "one-missing"  # no-arg already exercises the plan with zero rounds


def command(program, case, work, replay):
    script = TESTS / program
    if program == STILL and not (TESTS.parent / "raise/image/devices").is_file():
        # This reduced tree lacks the device list read at startup. Its length is
        # used only after round.json has been decoded, beyond all four cases.
        script = work / "tests" / program
        script.parent.mkdir(parents=True)
        shutil.copyfile(TESTS / program, script)
        empty_files(work / "raise/image", "devices")
    if program == SECOND and case in ("no-arg", "one-missing"):
        script = work / "tests" / program
        script.parent.mkdir(parents=True)
        shutil.copyfile(TESTS / program, script)
        rented_inputs(script, case)
        return [sys.executable, "-B", script]

    root = work / ("1-grown" if program == DISK else "round")
    if case not in ("no-arg", "missing"):
        root.mkdir()
        if case != "empty":
            if program == DISK:
                disk_inputs(root, case)
            elif program == DISKS:
                disks_inputs(root, case)
            elif program in (STOCK, K3S):
                session_inputs(root, case, program)
            elif program in (DOZENS, IMAGES):
                many_inputs(root, "plan-only" if case == "no-archive" else case, program)
            elif program == COMMIT:
                commit_inputs(root, case)
            else:
                empty_files(root, FILES[program])
    args = [] if case == "no-arg" else [root.name]
    if program == SUITE and args:
        # It holds two runs against each other and against a list of tests. Two empty runs are the same, and that must not be enough.
        (work / "tests.tsv").write_text("virtax-a\tlib\ta\tone\n")
        args = [root.name, root.name, "--tests", "tests.tsv", "--crashes", "0"]
    if program == GO:
        return [replay, *args]
    if case == "no-archive":
        args = ["--count", *args]
    if program == GUILTY and args:
        args = ["machine", *args]
    if program == JUDGE:
        # Library only. Expose its actual verdict and map PASS to shell success.
        adapter = (
            "import sys, pathlib; sys.path.insert(0, sys.argv[1]); import judge; "
            "v = judge.judge(*map(pathlib.Path, sys.argv[2:])); print(v); sys.exit(int(v != 'PASS'))"
        )
        return [sys.executable, "-B", "-c", adapter, script.parent, *args]
    return [sys.executable, "-B", script, *args]


# Match verdicts, not e.g. "0 as it has to be", usage text or "can pass unseen".
SUCCESS = re.compile(
    r"\bPASS\b|(?i:\bpassed\b|^\s*pass\s*$)|^RIGHT\b|^HELD$|^WENT ON$|\| WENT ON \|"
    r"|\|SEEN BY ITSELF\||: as it has to be:|: (nothing lost|refused, as it must be|"
    r"the drive is what it is said to be)$|nothing went wrong in ([1-9]\d*) of \1 rounds",
    re.MULTILINE,
)


# Some of the programs say what they found in words and end with 0. Then the word has to say that nothing was shown.
NO = re.compile(r"\b(INCOMPLETE|NOT SHOWN|NOT KNOWN|INVALID|its_files_are_not_here)\b")


def failure(result):
    output = result.stdout + "\n" + result.stderr
    if SUCCESS.search(output) or result.returncode == 0 and not NO.search(output):
        return f"exit {result.returncode}\n{output.strip()}"
    if re.search(r"ModuleNotFoundError|ImportError|No module named|SyntaxError", output):
        return "reader unavailable: " + output.strip().splitlines()[-1]
    return None


def test_nothing(tmp_path):
    replay = tmp_path / "recheck.exe"
    played, failures, blocked = set(), [], []
    for program in sorted(readers() & FILES.keys()):
        if program == GO:
            try:
                subprocess.run(["go", "build", "-p=2", "-o", replay, TESTS / GO], check=True, cwd=tmp_path)
            except (OSError, subprocess.CalledProcessError) as error:
                blocked.append(f"{GO}: {error}")
                continue
        for case in cases(program):
            work = tmp_path / program / case
            work.mkdir(parents=True)
            cmd = command(program, case, work, replay)
            result = subprocess.run(cmd, cwd=work, text=True, capture_output=True, timeout=30,
                                    env=dict(os.environ, TMP=str(work), TEMP=str(work), TMPDIR=str(work)))
            problem = failure(result)
            if problem and problem.startswith("reader unavailable:"):
                blocked.append(f"{program} [{case}] {problem}")
                continue
            played.add((program, case))
            if problem:
                failures.append(f"{program} [{case}] {problem}")
    # 18 x 4 basic cases, 7 pairs of plans, 3 disk runs, 2 empty order lists, 1 default series, 2 folders without an archive.
    if len(played) < 94:
        failures.append(f"only {len(played)} of at least 94 distinct cases reached a reader")
    assert not (failures or blocked), "\n" + "\n".join(failures + blocked)
