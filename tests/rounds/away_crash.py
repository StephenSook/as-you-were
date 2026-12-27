#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A machine opens a connection to the outside and is moved to another server. Then the server that it left crashes.

virtax goes on sending such a connection out by way of the server on which it was opened, so that the other end sees no
change. What carries it there is in the memory of that server's Linux. Here only the outside sends, as in a download, and the
machine only reads: so nothing of the machine's own can put back what the crash took.

The outside sends numbered lines, a KiB about twenty times a second, and says at the end that this was all. The machine
counts and sums what it gets. So each byte is known that came, came wrong or did not come.

With `--plain` it is virtax as its makers publish it, and its server starts again by itself after the panic.

  away_crash.py run <folder> --from <server> --to <server> --seed <n> [--plain] [--desk <server>]
        One round, with its raw output in the new folder. A server is a number of tests/qemu/server.sh. The machine opens its
        connection on `--from`, which is the one that crashes, and is moved to `--to`. The seed gives how old the machine is
        at the move, and how long it is on the other server before the crash. `--desk` is where vx is, as in elsewhere.py.
  away_crash.py check <folder>...
        What the raw output shows, counted again from the files.

It says PASS when the machine has every byte that was sent, on the one connection, and heard the end. It says FAIL with the
name of each fault, and INCOMPLETE when the round did not get to the crash with such a connection open. Exit code: 0, 1 or 2,
and 3 when a server died of the computer under it. It is 4 when a file may hold a key of a server (key_search.py): then nobody
else may see the folder. The packets, as the outside had them, are in capture.pcap.

Only for the virtual servers of server.sh: the machine's port is open to everybody who can reach them."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import away  # noqa: E402
import elsewhere  # noqa: E402
from elsewhere import SERVER, Incomplete, now, on, part, tree  # noqa: E402
from outbound_reset import PORT, RST, SYN, packets  # noqa: E402

# In seconds: how long the outside goes on sending when the crashed server's worker runs again, and how long it waits for the
# end then. Linux waits two minutes at most before it sends the same bytes once more.
AFTER, LAST = 30, 150
KIB, LINE = 1024, 16
FILES = "meta.json", "crash.json", "steps.jsonl", "stages.jsonl", "old.jsonl", "far.jsonl"
BROKE = Incomplete, RuntimeError, ValueError, KeyError, OSError, subprocess.SubprocessError


def stream(begin, end):
    """These bytes of what the outside sends: lines with their numbers, each LINE bytes long."""
    first = begin // LINE
    return b"".join(b"%015d\n" % n for n in range(first, -(-end // LINE)))[begin - first * LINE:end - first * LINE]


class Outside(threading.Thread):
    """Waits for the one connection of the machine and sends on it until it is told that this was enough."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.path, self.door, self.enough, self.sent = path, socket.create_server(("0.0.0.0", PORT)), threading.Event(), 0

    def run(self):
        with elsewhere.Lines(self.path) as out:
            def write(**more):
                out.write(json.dumps(dict(ns=now(), **more)) + "\n")
            try:
                connection, address = self.door.accept()
            except OSError:
                return
            with connection:
                write(opened=address)
                try:
                    while not self.enough.is_set():
                        self.sent += connection.send(stream(self.sent, self.sent + KIB))
                        write(sent=self.sent)
                        time.sleep(0.05)
                    connection.shutdown(socket.SHUT_WR)
                    write(all=self.sent)
                    connection.settimeout(LAST)
                    ended = "something came back" if connection.recv(1) else "closed by the machine"
                except OSError as error:
                    ended = f"{type(error).__name__}: {error}"
                write(ended=ended)


class Round(away.Round):
    def __init__(self, folder, args):
        super().__init__(folder, args)
        self.watcher = None

    def watch(self):
        """The packets of the connection, and when each server's address answers."""
        wanted = f"arp or tcp port {PORT} or (tcp port 22 and tcp[13] & 7 != 0)"
        with (self.folder / "capture.txt").open("w") as said:
            self.watcher = subprocess.Popen(["tcpdump", "-Z", "root", "-i", "any", "-n", "-U", "-s", "128", "-w",
                                             str(self.folder / "capture.pcap"), wanted], stderr=said)
        self.until("tcpdump listens", lambda: "listening on" in (self.folder / "capture.txt").read_text(), 20)

    def make(self, worker):
        here = on(self.source, 'echo "$SSH_CONNECTION"').split()[0]  # Our address, as the servers see it.
        self.far = Outside(self.folder / "far.jsonl")
        self.far.start()
        source, name = on(self.desk, "cat python.disk").strip(), f"away-crash-{secrets.token_hex(4)}"
        disk = self.vx("disk", "copy", source, "--name", name)["id"]
        self.made.append(("disk", "remove", disk))
        self.until("the machine's disk is ready", lambda: self.vx("disk", "get", disk)["ready"], 120)
        net = self.vx("network", "create", "--name", name)["id"]
        self.made.append(("network", "remove", net))
        self.machine = self.vx("machine", "create", disk, "--name", name, "--cpus", "2", "--memory", "512M", "--net", f"eth0={net}",
                               "--on", worker, "--", "python", "-I", "-c", (HERE / "away_crash_guest.py").read_text(), here, str(PORT))["id"]
        self.made.append(("machine", "remove", self.machine))
        port = self.vx("port", "allocate", "ports", "tcp", "--to", f"{self.machine}:eth0:8080")
        self.made.append(("port", "release", port["id"]))
        self.port = (port["address"], port["port"])
        self.until("the machine runs", lambda: self.on_worker(worker), 120)
        self.until("the machine answers", self.ask, 90)
        self.old = away.Old(*self.port, self.folder / "old.jsonl")
        self.old.start()
        self.until("the machine reads what the outside sends", lambda: (self.old.last or {}).get("got", 0) > KIB, 60)

    def run(self):
        a, b = part(self.source, "facts"), part(self.target, "facts")
        self.meta = dict(utc=time.strftime("%FT%TZ", time.gmtime()), a=a, b=b, plain=self.plain, seed=self.seed, age=self.age,
                         rest=self.rest, tree=tree(), leader=self.vx("node", "list")["leader"], load_before=os.getloadavg(),
                         address=on(self.source, 'echo "$SSH_CONNECTION"').split()[2])
        if {a["second"], b["second"]} != ({"0"} if self.plain else {"1"}):
            raise Incomplete("both servers need a second Linux of ours that waits, and with --plain neither may have one")
        self.watch()
        self.make(a["worker"])
        time.sleep(self.age)
        self.stage("opened")
        self.move(b["worker"], "away")
        self.answered(now(), 60)
        time.sleep(self.rest)
        self.stage("away")
        # The capture has the time of day, and everything else the clock of now().
        self.meta.update(machine=self.machine, day_ns=time.time_ns() - now())
        try:
            self.trip(a)
        except BROKE as error:
            # From here on the round counts, whatever ended it.
            self.save("stopped.txt", f"{error}" if isinstance(error, Incomplete) else f"{type(error).__name__}: {error}")

    def trip(self, a):
        """With virtax alone the server is told before to start again 10 s after a panic, as in elsewhere.py: it would stand still."""
        said = subprocess.run(["bash", str(SERVER), "crash", self.source, *(["--restart", "10"] if self.plain else [])],
                              capture_output=True, text=True, timeout=60)
        self.save("crash.json", dict(line.split("=", 1) for line in said.stdout.splitlines() if "=" in line))
        if said.returncode:
            raise Incomplete(f"the first server did not crash: {said.stderr.strip()[-300:]}")
        self.note("crashed")
        self.another_linux(a["boot"], a["worker"])
        self.note("its worker runs again")
        time.sleep(AFTER)
        self.stage("back")
        self.far.enough.set()
        self.far.join(LAST + 10)
        self.note("the outside is done")
        time.sleep(2)
        self.stage("end")
        self.journals("end")

    def end(self):
        if self.watcher:
            self.watcher.terminate()
            self.watcher.wait()
        super().end()


def run(folder, args):
    folder.mkdir()
    with elsewhere.searched_after(folder, args):
        one, broke = Round(folder, args), None
        one.meta = {}
        try:
            one.run()
        except BROKE as error:
            broke = f"{type(error).__name__}: {error}"
        finally:
            one.end()
        if broke:
            (folder / "broke_off.txt").write_text(broke + "\n")
    elsewhere.sums(folder)
    return check(folder)


# ---- What the output shows.

def judge(files, got):
    """The faults, each with a name and what shows it, what else is worth a line, and the numbers. Raises Incomplete."""
    faults, notes, numbers = [], [], {}

    def fault(name, why):
        faults.append((name, why))

    meta, crash, plain = files["meta"], files.get("crash", {}), files["meta"]["plain"]
    a, b, stages = meta["a"]["worker"], meta["b"]["worker"], {row["stage"]: row for row in files["stages"]}
    if not crash.get("panic"):
        raise Incomplete("the first server did not crash")
    asked, panic = int(crash["asked_ns"]), int(crash["panic_after_ns"])
    old = [row for row in files["old"] if "answer" in row]
    if not any(asked - 1e9 < row["ns"] <= asked for row in old):
        raise Incomplete("the caller had no answer in the second before the order to crash")

    # At the crash: the machine is on the other server, and what it opened on the first one still goes by way of that.
    opened = [row["opened"] for row in files["far"] if "opened" in row]
    out = [p for p in got if p["what"] == "tcp" and p["dport"] == PORT]
    begins = [p for p in out if p["flags"] & SYN]
    first = bytes(map(int, meta["address"].split(".")))
    if len(opened) != 1 or not begins or any((p["src"], p["sport"]) != (first, opened[0][1]) for p in begins):
        raise Incomplete("it was not one connection that the machine opened by way of the first server")
    moved = next(row["there"] for row in files["steps"] if row["what"] == "moved away")
    at = lambda p: p["at"] * 1e9 - meta["day_ns"]  # noqa: E731
    out = [p for p in out if (p["src"], p["sport"]) == (first, opened[0][1])]
    for name, worker, monitors in (("opened", a, (1, 0)), ("away", b, (0, 1))):
        row = stages[name]
        if (row["get"].get("on"), *(len(row[server]["monitors"]) for server in "ab")) != (worker, *monitors) or row["look"]["ended"]:
            raise Incomplete(f"{name}: the machine was not on the right server with its connection open")
    if not stages["opened"]["look"]["got"] < stages["away"]["look"]["got"] or not any(moved < at(p) < asked for p in out):
        raise Incomplete("the connection did not go on by way of the first server after the move")

    # The connection, as the outside had it, and as the machine did.
    sent = max(row["sent"] for row in files["far"] if "sent" in row)
    ended = next((row["ended"] for row in files["far"] if "ended" in row), "not at all")
    if ended != "closed by the machine":
        fault("connection_ended", f"for the outside it ended like this: {ended}")
    if resets := [p for p in out if p["flags"] & RST and at(p) > panic]:
        whose = "of that server itself" if resets[0]["ttl"] == 64 else "of the machine"
        fault("reset", f"{(at(resets[0]) - panic) / 1e9:.2f} s after the panic a reset came from the first server's address, one {whose} "
                       f"(TTL {resets[0]['ttl']})")
        numbers["reset_s"] = round((at(resets[0]) - panic) / 1e9, 2)
    answers = [row["answer"] for row in old] + [row["look"] for row in stages.values() if "got" in row["look"]]
    if len({(one["boot"], one["run"]) for one in answers}) != 1:
        fault("started_anew", "more than one start of the machine or of its program answered")
    said = max(answers, key=lambda one: one["count"])
    numbers |= dict(sent=sent, missing=sent - said["got"])
    if said["got"] != sent:
        fault("bytes_missing", f"the machine has {said['got']} of the {sent} bytes that the outside sent, {sent - said['got']} are missing, and "
                               + (f"its side ended like this: {said['ended']}" if said["ended"] else "it still waits for more"))
    elif said["ended"] != "the outside said that this was all":
        fault("connection_ended", f"for the machine it ended like this: {said['ended']}")
    if hashlib.sha256(stream(0, said["got"])).hexdigest() != said["sum"]:
        fault("wrong_bytes", f"the {said['got']} bytes that the machine has are not the ones that the outside sent")
    if "stopped" in files:
        fault("stopped", files["stopped"].strip())
        return faults, notes, numbers

    # The servers, when it was over.
    row = stages["end"]
    if (row["get"].get("on"), row["get"].get("phase"), *(len(row[server].get("monitors", ())) for server in "ab")) != (b, "running", 0, 1):
        fault("wrong_place", f"at the end virtax has the machine on {row['get'].get('on')} and {row['get'].get('phase')}")
    if stages["away"]["a"]["boot"] == row["a"].get("boot") or row["a"].get("second") != (0 if plain else 1):
        fault("wrong_linux", "after the crash the first server did not run the Linux that it should")
    if stages["away"]["b"]["boot"] != row["b"].get("boot"):
        fault("wrong_linux", "the other server had a new start too")

    # How long the machine got nothing new, by what it told the caller, and how long that one itself had no answer meanwhile.
    grew = [y["ns"] for x, y in zip(old, old[1:]) if y["answer"]["got"] > x["answer"]["got"]]
    news = [two for two in zip(grew, grew[1:]) if two[1] > panic]
    numbers["back_s"] = round((next(row["ns"] for row in files["steps"] if row["what"] == "its worker runs again") - panic) / 1e9, 1)
    if news and not faults:
        begin, end = max(news, key=lambda two: two[1] - two[0])
        numbers["silent_s"] = round((end - begin) / 1e9, 2)
        numbers["caller_silent_s"] = round(away.longest([row["ns"] for row in old], panic, end) / 1e3, 2)
        notes.append(f"the longest time without a new byte at the machine was {numbers['silent_s']} s, and the caller's own connection was "
                     f"silent for {numbers['caller_silent_s']} s at most in that time")
    notes.append(f"the first server's worker ran again {numbers['back_s']} s after the panic")
    if not faults:
        notes.insert(0, f"the machine has all {sent} bytes that the outside sent, and heard the end")
    return faults, notes, numbers


def read(folder):
    files = {}
    for name in (*FILES, "stopped.txt"):
        if not (folder / name).exists() and name in ("crash.json", "stopped.txt"):
            continue
        said, (stem, kind) = (folder / name).read_text(), name.rsplit(".", 1)
        files[stem] = said if kind == "txt" else json.loads(said) if kind == "json" else [json.loads(x) for x in said.splitlines()]
    return files


def look(folder):
    """What the files of a round say: 0, 1, 2 or 3 as at the top, the names of its faults, all of it in words, and the numbers."""
    folder = Path(folder)
    try:
        for line in (folder / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split("  ")
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
                raise Incomplete(f"{name} was changed")
        elsewhere.for_others(folder)
        if (folder / "faults.txt").read_text().strip():
            return 3, [], f"INVALID {folder.name}: a server died of the computer under it", {}
        if (folder / "broke_off.txt").exists():
            raise Incomplete((folder / "broke_off.txt").read_text().strip())
        faults, notes, numbers = judge(read(folder), list(packets(folder / "capture.pcap")))
    except (Incomplete, OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, StopIteration) as error:
        return 2, [], f"INCOMPLETE {folder.name}: {error if isinstance(error, Incomplete) else f'{type(error).__name__}: {error}'}", {}
    names = sorted({name for name, _ in faults})
    lines = [f"{'FAIL' if faults else 'PASS'} {folder.name}{': ' + ' '.join(names) if faults else ''}"]
    lines += ["  " + line for line in (*(f"{name}: {why}" for name, why in faults), *notes)]
    return 1 if faults else 0, names, "\n".join(lines), numbers


def check(folder):
    code, _, words, numbers = look(folder)
    print(words)
    if numbers:
        print("  " + json.dumps(numbers))
    return code


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    does = p.add_subparsers(dest="what", required=True)
    r = does.add_parser("run")
    r.add_argument("folder", type=Path)
    r.add_argument("--from", dest="source", required=True)
    r.add_argument("--to", required=True)
    r.add_argument("--seed", type=int, required=True)
    r.add_argument("--desk", default="63")
    r.add_argument("--plain", action="store_true")
    r.set_defaults(settle=0)
    c = does.add_parser("check")
    c.add_argument("folders", nargs="+", type=Path)
    args = p.parse_args()
    if args.what == "check":
        return max(check(folder) for folder in args.folders)
    if not (args.source.isdigit() and args.to.isdigit() and elsewhere.virtual()):
        p.error("only virtual servers of tests/qemu/server.sh: the machine's port is open to everybody who can reach them")
    os.umask(0o077)
    return run(args.folder, args)


if __name__ == "__main__":
    sys.exit(main())
