# SPDX-License-Identifier: Apache-2.0
"""Did each of six stock images go on after a crash of its server? Read from what images.py wrote down.

  images_judge.py <folder>...             the folder of a run
  images_judge.py --count <folder>        each image of all runs that lie packed in this folder. The result is its count.txt, with a
                                          FACT line for each number that a text may name

Each image has a verdict of its own. PASS needs all of this:
- The outside witness beside it says of the same crash that its machine went on, or that it did not: then the crash was one.
- A question of this image's client met the crash: it waited 500 ms or longer for its answer.
- Each question was answered, on the same TCP connection, and at least ten that were asked when every client had its answer again.
- The value that the program had only in its memory is the same in each answer, and what it counts misses no question.
- The machine's Linux and the program's processes are the ones from before.
- MySQL: the row that was not committed is there for its session and hidden from another one, and after COMMIT the other has it.
FAIL names what is wrong, and INCOMPLETE what is missing."""
import json
from pathlib import Path
import sys
import tarfile
import tempfile

if __package__:
    from . import judge
    from .disks_judge import Wrong, fail, searched
    from .run import observed
    from .stock_judge import MET
    from .witness import OPEN, Missing
else:
    import judge
    from disks_judge import Wrong, fail, searched
    from run import observed
    from stock_judge import MET
    from witness import OPEN, Missing

LEAST = 10  # So many questions are asked and answered after the crash.
UNREADABLE = OSError, ValueError, KeyError, TypeError, IndexError, AttributeError


def rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


class Run:
    def __init__(self, root):
        self.root = Path(root)
        self.trials = json.loads((self.root / "cases.json").read_text())
        self.crash = [t["case"] for t in self.trials] == ["live", "panic"]
        if not self.crash and [t["case"] for t in self.trials] != ["live"]:
            raise Missing("another_plan")
        self.takeover = self.trials[0]["takeover"]
        self.images = list(json.loads((self.root / "images.json").read_text()))
        self.lines, self.processes = rows(self.root / "clients.jsonl"), rows(self.root / "processes.jsonl")
        self.asked = self.over = None

    def path(self, trial):
        return self.root / f"{trial['round']}-{trial['case']}"

    def said(self, client, what):
        return [line for line in self.lines if (line["client"], line["what"]) == (client, what)]

    def witness(self):
        """What the witness says of the crash. Without a crash that it saw, nobody else saw one."""
        if searched(self.root) != "checked":
            raise Missing("not_searched_for_keys")
        live = judge.report(self.path(self.trials[0]))
        if live["verdict"] != "PASS" or not observed(self.path(self.trials[0]), self.trials[0]):
            raise Missing("not_well_before")
        if not self.crash:
            raise Missing("no_crash")
        said = judge.report(self.path(self.trials[1]))
        if said["verdict"] not in ("PASS", "FAIL"):
            raise Missing("witness_incomplete")
        panic, = [row["data"] for row in rows(self.path(self.trials[1]) / "events.jsonl") if row["step"] == "panic"]
        self.asked = panic["asked_ns"]
        return said["verdict"]

    def met(self, client):
        """The question of this client that the crash met, or None: the longest wait that ended after the order."""
        waits = [line for line in self.said(client, "ask") if line["t_ns"] > self.asked]
        longest = max(waits, key=lambda line: line["t_ns"] - line["sent_ns"], default=None)
        return longest if longest and longest["t_ns"] - longest["sent_ns"] >= MET * 1_000_000 else None


def one(run, name):
    """What is wrong with this image. Its silence in ms comes back."""
    mine = [line for line in run.lines if line["client"] == name]
    ended = [line["ended"] for line in mine if "ended" in line]
    found = {line["when"]: line["found"] for line in mine if line["what"] == "connection"}
    begin, asks = run.said(name, "begin"), run.said(name, "ask")
    if len(begin) != 1 or "said" not in begin[0] or set(found) != {"before", "after"} or len(found["before"]) != 1:
        raise Missing("missing_client")
    same = found["before"] == found["after"] and found["before"][0]["state"] == OPEN
    fail(("TimeoutError" in ended, "no_answer"), (any(how != "TimeoutError" for how in ended), "connection_ended"),
         (not same, "another_connection"))
    met = run.met(name)
    if met is None:
        raise Missing("met_no_crash")
    said = [line["said"] for line in asks]
    value = begin[0]["said"].get("value") if begin[0]["said"] else said[0]["value"]
    counts = [one["n"] for one in said if "n" in one]
    fail((any(one["value"] != value for one in said), "another_value"),
         (counts != list(range(counts[0], counts[0] + len(said))) if counts else False, "miscounted"))
    there = {row["when"]: (row.get("boot"), row.get("programs")) for row in run.processes if row["client"] == name}
    if not all(there.get(when) and there[when][0] and there[when][1] for when in ("before", "after")):
        raise Missing("missing_processes")
    fail((there["before"][0] != there["after"][0], "machine_started_again"), (there["before"][1] != there["after"][1], "program_started_again"))
    if name == "mysql":
        want = [("mysql", "rows", "1,2,3,4"), ("another mysql", "hidden", "1,2,3"), ("mysql", "commit", None), ("another mysql", "there", "1,2,3,4")]
        got = [run.said(client, what) for client, what, _ in want]
        if any(len(lines) != 1 for lines in got):
            raise Missing("missing_transaction")
        fail(*[("said" not in line or line["said"] != ([[numbers]] if numbers else []), f"transaction_{what}")
               for (line,), (_, what, numbers) in zip(got, want)])
    if sum(line["sent_ns"] > run.over for line in asks) < LEAST:
        raise Missing("too_few_after")
    return (met["t_ns"] - met["sent_ns"]) // 1_000_000


def report(root):
    said = dict(witness=None, images={})
    try:
        run = Run(root)
        said["images"] = {name: dict(verdict="INCOMPLETE", reasons=["not_judged"], silent_ms=None) for name in run.images}
        said["witness"] = run.witness()
        # Until the last client had its answer again, one that is asked can still be the dying Linux.
        run.over = max((line["t_ns"] for name in run.images if (line := run.met(name))), default=run.asked)
    except Missing as e:
        return dict(said, images={name: dict(row, reasons=list(e.args)) for name, row in said["images"].items()})
    except UNREADABLE as e:
        return dict(said, images={name: dict(row, reasons=["unreadable", type(e).__name__]) for name, row in said["images"].items()})
    for name in run.images:
        try:
            said["images"][name] = dict(verdict="PASS", reasons=["went_on"], silent_ms=one(run, name))
        except Wrong as e:
            said["images"][name] = dict(verdict="FAIL", reasons=list(e.args), silent_ms=None)
        except Missing as e:
            said["images"][name]["reasons"] = list(e.args)
        except UNREADABLE as e:
            said["images"][name]["reasons"] = ["unreadable", type(e).__name__]
    return said


def expected(root, said):
    """With virtax alone every connection is gone. One that went on would mean that this test sees nothing."""
    try:
        run = Run(root)
    except (Missing, *UNREADABLE):
        return False
    if not run.crash:
        return bool(said["images"]) and all(row["reasons"] == ["no_crash"] for row in said["images"].values())
    want = "PASS" if run.takeover else "FAIL"
    return said["witness"] == want and bool(said["images"]) and all(row["verdict"] == want for row in said["images"].values())


def lines(said):
    yield f"witness {said['witness']}"
    for name, row in said["images"].items():
        silent = "" if row["silent_ms"] is None else f"silent for {row['silent_ms']:,} ms"
        yield " ".join(["  " + name, row["verdict"], *row["reasons"], silent]).rstrip()


def count(folder):
    """The lines of count.txt."""
    if not (runs := sorted(Path(folder).glob("*.tar.xz"))):
        raise Missing(f"no packed run in {folder}: NOT SHOWN")
    for packed in runs:
        name = packed.name.removesuffix(".tar.xz")
        with tempfile.TemporaryDirectory() as there, tarfile.open(packed) as files:
            files.extractall(there, filter="data")
            run, said = Run(Path(there) / name), report(Path(there) / name)
            meta, = rows(run.path(run.trials[-1]) / "meta.json")
            ran, version = meta["provenance"], meta["virtax"].split(",")[0]
        yield f"== {name}: {'our build ' + ran['build'] if run.takeover else 'virtax alone, ' + version}"
        yield from lines(said)
        went_on = [row["silent_ms"] for row in said["images"].values() if row["verdict"] == "PASS"]
        fact = dict(worst=None, commit=ran["build"] or ran["commit"], run=name)
        yield "FACT " + json.dumps(dict(fact, id=f"{name}-went-on", value=len(went_on), unit="images", n=len(said["images"])))
        if went_on:
            yield "FACT " + json.dumps(dict(fact, id=f"{name}-longest-pause-ms", value=max(went_on), unit="ms", n=len(went_on)))


def main():
    if sys.argv[1:2] == ["--count"] and len(sys.argv) == 3:
        try:
            print(*count(sys.argv[2]), sep="\n")
        except Missing as e:
            print(*e.args)
            return 2
        return 0
    good = True
    for root in sys.argv[1:]:
        said = report(root)
        good &= expected(root, said)
        print(Path(root).name, *lines(said), sep="\n")
    return 0 if good and len(sys.argv) > 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
