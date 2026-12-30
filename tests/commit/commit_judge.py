#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Judges a series of commit_loop.py from its files alone, at any time: commit_judge.py <folder>

Each round has four answers, and each is yes or no:

  crash        The one sync of the series was over before the row was written. The answer to COMMIT was on the wire, then came the
               order to crash, then the drive was kept as it was, and only later did the next Linux begin. The server's first
               panic is the one that was ordered.
  connection   The psql that got the answer has its row, from the same process of Postgres over the same connection. It asked
               after the next Linux had begun: the first one still answers for some ms after the order to crash.
  open one     The transaction that was open during the crash is the same one after it, could be committed, and its row is there.
               These questions too came after the next Linux had begun.
  drive        A Postgres that started from the kept drive alone has every row that was confirmed and no other, and not the row of
               the open transaction. It says itself that it was not shut down but had to recover.

What has to come out depends on the server: EXPECTED. That was written before the first round was played."""
import gzip
import json
from pathlib import Path
import re
import sys
import commit_keys

ASKED = ("crash", "connection", "open one", "drive")
EXPECTED = {
    "ours": (True, True, True, True),
    "early": (True, True, True, False),  # A control: Postgres answers COMMIT before the row is on its disk.
    # virtax alone: the machine starts again, from its disk. What it confirms is not yet on a drive. Its makers say so:
    # https://docs.virtax.dev/internals/storage#writes-and-flushes
    "plain": (True, False, False, False),
}
RESTART = 10  # s. After a panic virtax alone starts again after so long, and the start itself may write to the drive.
SEC = 10**9
PANIC = re.compile(r"Kernel panic - not syncing: (\S+)")
NEXT = re.compile(r"\] Linux version \d")
START = "starting PostgreSQL"
RECOVERED = "automatic recovery in progress"


class Round:
    def __init__(self, folder, kind, before):
        self.kind, self.before = kind, before  # `before`: the rows that the drive had at the end of the round before.
        self.times = json.loads((folder / "times.json").read_text())
        self.lines = [json.loads(line) for line in (folder / "clients.jsonl").read_text().splitlines()]
        self.console = gzip.decompress((folder / "console.txt.gz").read_bytes()).decode(errors="replace")
        self.log = gzip.decompress((folder / "postgres.txt.gz").read_bytes()).decode(errors="replace")

    def line(self, client, what):
        """The one line with this question, or an empty one. Two of them would leave open which one counts."""
        found = [line for line in self.lines if (line["client"], line["what"]) == (client, what)]
        if len(found) > 1:
            raise ValueError(f"{client} asked twice: {what}")
        return found[0] if found else {}

    def said(self, client, what):
        return self.line(client, what).get("said")

    def after(self, client, what):
        """What was said to a question that was sent after the next Linux had begun, so that no other one can have answered it."""
        line, begun = self.line(client, what), self.times.get("next_ns")
        return line.get("said") if begun is not None and line.get("sent_ns", 0) > begun else None

    def row(self, client):
        """What this one wrote, by its own question: "<number> <word>"."""
        asked = self.line(client, "row")["asked"]
        return " ".join(re.fullmatch(r"INSERT INTO \w+ VALUES \((\d+), '(\w+)'\);", asked).groups())

    def same(self, client, *places):
        """Is it the same process of Postgres after the crash, by what this connection was told before it and after it?"""
        one, two = self.said(client, "who before"), self.after(client, "who after")
        return bool(one and two) and all(one[0].split("|")[at] == two[0].split("|")[at] for at in places)

    def crash(self):
        commit = self.line("one", "commit")
        order = [self.times.get("synced_ns"), self.line("one", "row").get("sent_ns"), commit.get("sent_ns"),
                 *(self.times.get(name) for name in ("answer_ns", "ordered_ns", "kept_ns", "next_not_yet_ns"))]
        panic, second = PANIC.search(self.console), self.line("the server", "second")
        return (commit.get("said") == ["COMMIT"] and None not in order and order == sorted(order)
                and (self.kind != "plain" or self.times["kept_ns"] - self.times["answer_ns"] < RESTART * SEC)
                and panic is not None and panic[1].startswith("NMI") and NEXT.search(self.console, panic.end()) is not None
                and "said" in second and bool(second["said"]) == (self.kind != "plain"))

    def connection(self):
        return self.same("one", 0, 2) and self.after("one", "row after") == [self.row("one")]

    def open_one(self):
        return (self.same("two", 0, 1, 2) and self.after("two", "commit") == ["COMMIT"]
                and self.after("a new one", "opened") == [self.row("two")])

    def wanted(self):
        return [*self.before, self.row("one")]

    def drive(self):
        starts = [self.said(*who) for who in (("a new one", "started"), ("the drive", "started"))]
        boots = [self.said(*who) for who in (("the server", "boot"), ("the server", "boot after"), ("the drive", "boot"))]
        return (self.said("the drive", "confirmed") == self.wanted() and self.said("the drive", "opened") == ["none"]
                and None not in starts and starts[0] != starts[1] and None not in boots and boots[2] not in boots[:2]
                and self.line("the drive", "second").get("said", True) is None
                and START in self.log and RECOVERED in self.log.rpartition(START)[2])

    def answers(self):
        if self.said("a new one", "rows before") != (self.before or ["none"]):
            raise ValueError("the round did not begin with the rows with which the one before it ended")
        return dict(zip(ASKED, (self.crash(), self.connection(), self.open_one(), self.drive())))

    def left(self):
        """The rows that the drive had, for the round after this one."""
        rows = self.said("the drive", "confirmed") or ["none"]
        return [] if rows == ["none"] else rows


def series(folder):
    """The answers of each round that was played, in order, and what the rows of the last one were."""
    told = json.loads((folder / "series.json").read_text())
    if told["rounds"] < 1:
        raise ValueError("a series of no rounds says nothing")
    commit_keys.searched(folder)
    rows, found = [], []
    for n in range(1, told["rounds"] + 1):
        if not (folder / str(n) / "times.json").exists():
            break
        one = Round(folder / str(n), told["kind"], rows)
        found.append(one.answers())
        rows = one.left()
    return told, found, rows


def main(folder):
    told, found, rows = series(Path(folder))
    wanted = dict(zip(ASKED, EXPECTED[told["kind"]]))
    for n, answers in enumerate(found, 1):
        if answers != wanted:
            print(f"round {n}: " + ", ".join(f"{name}: {'yes' if so else 'NO'}" for name, so in answers.items()))
    good = sum(answers == wanted for answers in found)
    print(f"{told['kind']}: {told['rounds']} rounds were to be played, {len(found)} were, and {good} ended as expected ("
          + ", ".join(f"{name}: {'yes' if so else 'no'}" for name, so in wanted.items()) + ")")
    for name in ASKED:
        print(f"  {name}: yes in {sum(answers[name] for answers in found)} of {len(found)}")
    print(f"  rows on the drive at the end: {len(rows)}")
    return 0 if good == told["rounds"] else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    raise SystemExit(main(sys.argv[1]))
