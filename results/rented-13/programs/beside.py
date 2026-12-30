#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One crash seen by two machines with Postgres on the same server: one is kept, and one is not. On the server that asks, with psql on the PATH.

  beside.py play <folder> <the order that crashes the server> ...   nothing after <folder>: a round in which nothing is crashed
                                                                    It ends with 4 when it is too late or when the 50
                                                                    rounds are not all held (series.py), and with 5
                                                                    when a machine has not confirmed enough numbers
  beside.py judge <folder>                                          the word of each machine and of the round, out of the files alone

<folder> has the files kept.where and plain.where, each with an address and a port. They are never shown. Each machine has two connections.
One opens a transaction before the crash. The other one writes a number, waits until it is confirmed, and writes the next one. The open
transactions are committed only when both writers have been silent for a second, so no commit can arrive before the crash. psql ends when its
connection does, so a connection that went on was never made anew.

judge also wants kept-checks.txt and plain-checks.txt there, what database-checks.sh said in each machine. The last moments for a round and
for an order are those of server.json. SERVER_JSON in the environment names another one, for practice."""
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

import series

BOTH, PAUSE, MOST, BEFORE, AFTER = ("kept", "plain"), 0.1, float(os.environ.get("MOST", 240)), float(os.environ.get("BEFORE", 10)), 20
FIRST_NUMBERS = 20
SILENT, CHECKED = 1.0, "THE DATABASE'S OWN CHECKS FIND NOTHING"
SETUP = "CREATE TABLE note (line text); CREATE TABLE number (n int PRIMARY KEY)"
QUESTION = "SELECT line, xmin, pg_backend_pid(), inet_client_port(), pg_postmaster_start_time() FROM note"
SINCE = "SELECT pg_postmaster_start_time()"


class Ended(Exception):
    """The connection, or the time for an answer, is over."""


class Talk:
    def __init__(self, where):
        host, port = where
        env = dict(os.environ, PGHOST=host, PGPORT=port, PGUSER="postgres", PGCONNECT_TIMEOUT="3")
        self.it = subprocess.Popen(["psql", "-XqAtw", "-v", "ON_ERROR_STOP=1"], env=env, text=True, bufsize=1, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.said, self.count = queue.Queue(), 0
        threading.Thread(target=self.listen, daemon=True).start()

    def listen(self):
        for line in self.it.stdout:
            self.said.put(line.rstrip("\n"))
        self.said.put(None)

    def ask(self, words, most):
        """What psql answers to these words."""
        self.count += 1
        mark, lines, end = f"-- answer {self.count} is over --", [], time.monotonic() + most
        try:
            self.it.stdin.write(f"{words};\n\\echo '{mark}'\n")
        except OSError as error:
            raise Ended(f"psql has ended: {error}") from None
        while True:
            try:
                line = self.said.get(timeout=max(0, end - time.monotonic()))
            except queue.Empty:
                raise Ended(f"no answer within {most:.0f} s") from None
            if line is None:
                raise Ended("; ".join(lines) or "psql has ended")
            if line == mark:
                return lines
            lines.append(line)

    def close(self):
        self.it.kill()
        self.it.wait()


class Machine:
    def __init__(self, folder, name):
        self.name, self.where, self.file = name, (folder / f"{name}.where").read_text().split(), (folder / f"{name}.jsonl").open("x")
        self.lock, self.over, self.confirmed, self.n, self.many = threading.Lock(), threading.Event(), None, 0, 0

    def tell(self, what, **more):
        with self.lock:
            self.file.write(json.dumps(dict(at=round(time.monotonic(), 4), what=what, **more)) + "\n")
            self.file.flush()

    def anew(self):
        """A new connection, as soon as there is one."""
        while not self.over.is_set():
            talk = Talk(self.where)
            try:
                return talk, talk.ask(SINCE, 5)
            except Ended:
                talk.close()
                time.sleep(0.5)
        raise Ended("the round is over")

    def write(self):
        talk = Talk(self.where)
        try:
            while not self.over.is_set():
                try:
                    self.tell("sent", n=self.n + 1)
                    back = talk.ask(f"INSERT INTO number VALUES ({self.n + 1}) RETURNING n", MOST)
                    if back != [str(self.n + 1)]:
                        raise Ended("; ".join(back))
                    self.n, self.many, self.confirmed = self.n + 1, self.many + 1, time.monotonic()
                    self.tell("confirmed", n=self.n)
                    time.sleep(PAUSE)
                except Ended as why:
                    self.tell("the writing connection ended", why=self.hide(why))
                    talk.close()
                    talk, since = self.anew()
                    self.n += 1  # Whether the one that was under way is there is asked at the end.
                    self.tell("a new connection has an answer", since=since)
        except Ended:
            pass
        talk.close()

    def hide(self, why):
        text = str(why)
        for one in self.where:
            text = text.replace(one, "(hidden)")
        return text


def hold(machine, talk, ordered, both, crash):
    """The transaction that is open over the crash."""
    ordered.wait()
    end = time.monotonic() + (60 if crash else 1)
    while time.monotonic() < end and not (crash and all(m.confirmed and time.monotonic() - m.confirmed > SILENT + 0.05 for m in both)):
        time.sleep(0.02)
    try:
        machine.tell("COMMIT is sent")
        machine.tell("COMMIT", said=talk.ask("COMMIT;\nSELECT 'it is committed'", MOST))
        machine.tell("after", row=talk.ask(QUESTION, 60))
    except Ended as why:
        machine.tell("the connection of the transaction ended", why=machine.hide(why))
    talk.close()


def moments():
    its = json.loads(Path(os.environ.get("SERVER_JSON") or Path(__file__).resolve().parent / "server.json").read_text())
    return its["last_begin"], its["last_order"]


def play(folder, order):
    if order and time.time() > moments()[0]:
        print("no round begins any more")
        return 4
    if order and (why := series.not_whole()):  # This plan orders no crash after a series that ended early.
        print(f"no crash is ordered: {why}")
        return 4
    both, ordered, threads = [Machine(folder, name) for name in BOTH], threading.Event(), []
    for machine in both:
        machine.where = tuple(machine.where)
        first = Talk(machine.where)
        first.ask(SETUP, 30)
        first.close()
        talk = Talk(machine.where)
        talk.ask("BEGIN; INSERT INTO note VALUES ('before the crash')", 30)
        machine.tell("before", row=talk.ask(QUESTION, 30))
        threads += [threading.Thread(target=hold, args=(machine, talk, ordered, both, bool(order))), threading.Thread(target=machine.write)]
    for thread in threads:
        thread.start()
    time.sleep(BEFORE)
    if order and any(machine.many < FIRST_NUMBERS for machine in both):  # Or the silence before the commit would show nothing.
        print(f"no crash is ordered: the numbers confirmed so far are {[machine.many for machine in both]}, and each machine needs {FIRST_NUMBERS}", flush=True)
        os._exit(5)  # Both machines are taken away and made anew before the next start, so nothing is put in order here.
    if order and time.time() > moments()[1]:  # Asked once more, right before it. Without the order nothing is crashed.
        order = []
        for machine in both:
            machine.tell("too late for an order")
    for machine in both:
        machine.tell("ordered", crash=bool(order))
    went, at = subprocess.Popen(order, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if order else None, time.monotonic()
    ordered.set()
    # Over when each of the two has had its numbers confirmed for some seconds, at the earliest 20 s after the order.
    good = None
    while time.monotonic() < at + MOST:
        fresh = all(m.confirmed and time.monotonic() - m.confirmed < 2 for m in both)
        good = (good or time.monotonic()) if fresh else None
        if good and time.monotonic() > max(good + 10, at + AFTER):
            break
        time.sleep(0.2)
    for machine in both:
        machine.over.set()
    for thread in threads:
        thread.join(MOST + 90)
    if went:
        went.kill()
        went.wait()
    for machine in both:
        machine.over.clear()
        limit = threading.Timer(60, machine.over.set)
        limit.daemon = True  # Or the program would stay for this minute after its end.
        limit.start()
        try:
            talk, since = machine.anew()
            machine.tell("at the end", since=since, numbers=[int(n) for n in talk.ask("SELECT n FROM number ORDER BY n", 60)], notes=talk.ask("SELECT line FROM note", 60))
            talk.close()
        except Ended as why:
            machine.tell("no answer at the end", why=machine.hide(why))
        machine.over.set()


def read(folder, name):
    """The word of one machine: WENT ON, STARTED ANEW, or what does not fit either."""
    events = [json.loads(line) for line in (folder / f"{name}.jsonl").read_text().splitlines()]
    one = lambda what: next((e for e in events if e["what"] == what), None)
    before, after, commit, end, order = one("before"), one("after"), one("COMMIT"), one("at the end"), one("ordered")
    ended = [e["what"] for e in events if "ended" in e["what"]]
    if not (before and order and len(before["row"]) == 1):
        return "NOT KNOWN", "the begin is missing", {}
    if not end:
        return "NOT KNOWN", "it gave no answer at the end", {}
    confirmed = [e["n"] for e in events if e["what"] == "confirmed"]
    times = [e["at"] for e in events if e["what"] == "confirmed"]
    late = [t for t in times if t > order["at"]]
    sent = one("COMMIT is sent")
    silent = round(sent["at"] - max((t for t in times if t <= sent["at"]), default=0), 2) if sent else 0
    facts = dict(confirmed=len(confirmed), missing=len(set(confirmed) - set(end["numbers"])), silent_before_the_commit_s=silent, longest_silence_s=round(max((b - a for a, b in zip(times, times[1:])), default=0), 1),
                 same_postgres=before["row"][0].split("|")[-1] == end["since"][0], open_row_is_there=end["notes"] == ["before the crash"], connections_ended=len(ended))
    if anew := one("a new connection has an answer"):
        facts["new_connection_after_s"] = round(anew["at"] - order["at"], 1)
    on = not ended and commit and commit["said"] == ["it is committed"] and after and after["row"] == before["row"] and facts["same_postgres"] and facts["open_row_is_there"] and not facts["missing"] and late
    if on:
        return "WENT ON", "", facts
    if len(ended) == 2 and not facts["same_postgres"] and not facts["open_row_is_there"]:
        return "STARTED ANEW", "", facts
    return "OTHER", "neither all that belongs to going on nor all that belongs to a new start", facts


def judge(folder):
    words = {name: read(folder, name) for name in BOTH}
    for name, (word, why, facts) in words.items():
        print(f"{name}: {word}{': ' + why if why else ''} {json.dumps(facts)}")
    crash = any(json.loads(line).get("crash") for line in (folder / "kept.jsonl").read_text().splitlines())
    wanted = ("WENT ON", "STARTED ANEW" if crash else "WENT ON")
    lost = [name for name, (_, _, facts) in words.items() if facts.get("missing")]
    checks = {name: (folder / f"{name}-checks.txt").read_text().strip().splitlines()[-1:] if (folder / f"{name}-checks.txt").exists() else ["there are none"] for name in BOTH}
    unsure = [name for name in BOTH if checks[name] != [CHECKED]]
    early = [name for name, (_, _, facts) in words.items() if crash and facts and facts["silent_before_the_commit_s"] < SILENT]
    if any("too late" in line for line in (folder / "kept.jsonl").read_text().splitlines()):
        print("NOT BEGUN: it was too late for the order")
        return 3
    for name in unsure:
        print(f"{name}: Postgres's own checks: {' '.join(checks[name]) or 'nothing'}")
    if early:
        print(f"THE COMMIT WAS SENT TOO EARLY: {', '.join(early)}")
    if lost:
        print(f"CONFIRMED NUMBERS ARE MISSING: {', '.join(lost)}")
    fine = tuple(words[name][0] for name in BOTH) == wanted and not lost and not unsure and not early
    print(("BOTH AS SAID" if crash else "BOTH WENT ON, NOTHING WAS CRASHED") if fine else "NOT AS SAID")
    return not fine


if __name__ == "__main__":
    if sys.argv[1:2] == ["play"] and len(sys.argv) > 2:
        sys.exit(play(Path(sys.argv[2]), sys.argv[3:]))
    elif sys.argv[1:2] == ["judge"] and len(sys.argv) == 3:
        sys.exit(judge(Path(sys.argv[2])))
    else:
        sys.exit(__doc__)
