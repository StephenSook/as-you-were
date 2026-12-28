#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A storage server closes the newest part of a machine's disk and begins a new one, and the cluster never hears of it. Then it ends.

virtax does that by itself in a move that goes through the pool, which is a setting of its own (`move_way = "pool"`). When the worker begins
to switch such a move, all three control nodes are held still, inside the virtual servers (missed_freeze_aim.py). So the cluster cannot take
the word of the new part. The worker waits half a minute for that, then the move fails, the machine runs on where it was, and it writes into
the new part. While the control nodes still stand, one of these comes to the server that has the machine:

  programs  virtax's storage server and its worker are killed, and systemd starts them again. The machine's monitor runs on
  linux     its Linux crashes, and the second one takes over
  restart   it is restarted as usual, and the machine starts from its disk
  stopped   the same, and the machine is stopped by order while its server is away

  missed_freeze.py run <folder> --then <one of them> [--moved] --from <server> --to <server> --seed <n> [--desk <server>]
        One round, with its raw output in the new folder. A server is a number of tests/qemu/server.sh. With `--moved` the machine is
        made on the other server, and an ordinary live move brings it to the first one before all this.
  missed_freeze.py check <folder>...
        What the raw output shows, counted again from the files.

Then the control nodes go on. In the end the machine is stopped and started from its disk alone, and reads its own lines.

It says PASS when each line that the machine had confirmed to its callers is there, whole and in its place, and FAIL with the name of each
fault: `confirmed_lost`, `disk_damaged`, `written_by_both`, `does_not_start`, and `connection_ended` when the one connection from outside
did not outlive `programs` or `linux`. It says INCOMPLETE when the fault was not made: the control nodes did not all stand before the part was
closed, by the clock of the machine's server, or the machine had confirmed fewer than 20 lines in the new part. Exit code: 0, 1 or 2,
and 3 when a server died of the computer under it. It is 4 when a file may hold a key of a server (key_search.py): then nobody else may see
the folder.

Only for the virtual servers of server.sh: the machine's port is open to everybody who can reach them."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import away  # noqa: E402
import elsewhere  # noqa: E402
from elsewhere import Incomplete, is_there, now, on, parsed, part, reach, tree  # noqa: E402
import move_crash  # noqa: E402
from move_crash import BROKE  # noqa: E402

THENS = "programs", "linux", "restart", "stopped"
CONTROLS = "60", "61", "62"
AGE, WRITES, LEFT_ALONE = (5, 15), 5, 20  # In seconds.
GIVES_UP = 60  # So long the worker may take to give the move up. It waits 30 s for the cluster to have the machine's point.
FEW = 20  # So many lines have to be confirmed in the new part.
SETTING = 'move_way = "pool" # missed_freeze.py'
CLOSED, GOES_ON = "a volume's live layer is frozen", "the disk goes on in the layer the freeze made"
ANOTHERS = "another server had the disk since it was open here"
FILES = "meta.json", "steps.jsonl", "aim.jsonl", "old.jsonl", "new.jsonl", "closed.txt"
LATER = "stages.jsonl", "moves.jsonl", "operator.jsonl", "reads.json", "started.json", "lines-running.txt", "lines-started.txt", "storage-after.txt"
STORAGE = "journalctl -a -o short-unix --no-hostname --no-pager -u virtax-storage"


class Round(move_crash.Round):
    def __init__(self, folder, args):
        super().__init__(folder, args)
        self.then, self.moved, self.held = args.then, args.moved, False
        self.age = round(random.Random(args.seed).uniform(*AGE), 1)

    def setting(self, on_):
        """The worker of the first server moves machines through the pool, or as before."""
        file = "/etc/virtax/worker.toml"
        does = f"sed -i '/^\\[own\\]$/a {SETTING}' {file}" if on_ else f"sed -i '/ # missed_freeze[.]py$/d' {file}"
        on(self.source, f"{does} && systemctl restart virtax-worker", 90)
        found = on(self.source, f"grep -xF '{SETTING}' {file} | wc -l").strip()
        if found != ("1" if on_ else "0"):
            raise Incomplete(f"the setting stands {found} times in {file}")
        self.until("the first server's worker runs again", lambda: self.health(self.meta["a"]["worker"]) == "alive"
                   and on(self.source, "systemctl is-active virtax-worker").strip() == "active", 90)

    def aim(self):
        """A program in each server with a control node that can hold it, and one beside the machine that says when."""
        outside = on(self.source, 'echo "$SSH_CONNECTION"').split()[0]
        at = [on(server, 'echo "$SSH_CONNECTION"').split()[2] for server in CONTROLS]
        self.heard = move_crash.Heard(self.folder / "aim.jsonl")
        self.heard.start()
        does = [(server, f"hold {server} {outside}") for server in CONTROLS]
        for server, words in (*does, (self.source, f"aim {self.machine} {outside} {' '.join(at)}")):
            child = subprocess.Popen(reach(server, f"python3 -I - {words}"), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     stderr=(self.folder / f"aim-{words.split()[0]}-{server}.txt").open("w"), text=True, start_new_session=True)
            child.stdin.write((HERE / "missed_freeze_aim.py").read_text())
            child.stdin.close()
            self.aims.append(child)
        for name in (*CONTROLS, "a"):
            self.until(f"the program {name} listens", lambda n=name: self.heard.has(n, listens=True), 30)

    def free(self):
        """The control nodes go on, each that is still there."""
        if self.held:
            self.held = False
            for server in sorted(CONTROLS, key=lambda one: one == self.source):  # That one may be gone, and it takes a while to find out.
                try:
                    on(server, "systemctl kill -s CONT virtax-control.service", 20)
                except (RuntimeError, subprocess.TimeoutExpired) as error:
                    self.note(f"the control node of server {server} was not let go: {str(error)[-200:]}")
            self.note("the control nodes go on")

    def tried(self, what, true, seconds):
        """As `until`, but the round goes on when it does not come: a build with the fault may never get there."""
        try:
            found = self.until(what, true, seconds)
        except Incomplete as error:
            found = None
            self.note(f"not seen: {error}")
        return found

    def run(self):
        self.begun = int(time.time())
        a, b = part(self.source, "facts"), part(self.target, "facts")
        self.meta = dict(utc=time.strftime("%FT%TZ", time.gmtime()), a=a, b=b, then=self.then, moved=self.moved, seed=self.seed,
                         age=self.age, tree=tree(), leader=self.vx("node", "list")["leader"], load_before=os.getloadavg())
        if {a["second"], b["second"]} != {"1"}:
            raise Incomplete("both servers need a second Linux of ours that waits")
        self.setting(True)
        self.make((b if self.moved else a)["worker"])
        self.meta["machine"] = self.machine
        if self.moved:
            self.move(a["worker"], "to the first server")
        self.watched["a"] = move_crash.Watch(self.source, self.machine, self.folder / "watch-a.jsonl")
        self.watched["a"].start()
        time.sleep(self.age)
        self.stage("before")
        self.aim()
        self.held = True  # From here on they are let go whatever happens.
        self.note("the order to move")
        self.order(b["worker"])
        self.until("all control nodes stand", lambda: any("all_held" in row for row in self.heard.rows), 60)
        self.note("the control nodes stand")
        self.until("the storage server closed a part", lambda: CLOSED in on(self.source, f"{STORAGE} --since @{int(time.time()) - 60}"), 20)
        self.answered(now(), GIVES_UP)
        line = self.old.last["line"]
        self.until("the machine writes on", lambda: self.old.last["line"] >= line + 2 * FEW, 30)
        time.sleep(WRITES)
        self.save("closed.txt", on(self.source, f"{STORAGE} --since @{self.begun}", 60))
        try:
            self.trip(a["worker"], a["boot"])
        except BROKE as error:
            # From here on the round counts, whatever ended it.
            self.save("stopped.txt", f"{error}" if isinstance(error, Incomplete) else f"{type(error).__name__}: {error}")

    def trip(self, worker, boot):
        self.note("then", then=self.then)
        since = int(time.time())
        if self.then == "programs":
            # Both: a worker that lives on still has the word, and tells it to the next storage server. And no monitor of a machine, which
            # is in the worker's unit too.
            before = self.programs()
            on(self.source, "systemctl kill --kill-whom=main -s KILL virtax-worker.service virtax-storage.service")
            self.until("both programs are gone", lambda: not before & self.programs(), 20)
            self.free()
            self.tried("both programs run again", lambda: len(self.programs() - before) == 2, 60)
            self.tried("the machine answers after that", lambda: self.old.ended or (self.old.at_ns or 0) > now() - 1e9, 60)
        else:
            crash = "echo c > /proc/sysrq-trigger" if self.then == "linux" else "systemctl reboot"
            try:
                subprocess.run(reach(self.source, crash), capture_output=True, timeout=15)
            except subprocess.TimeoutExpired:
                pass  # The login ends with the server.
            self.until("the first server's Linux is gone", self.gone, 200)
            self.watched["a"].again()
            self.free()
            if self.then == "stopped":
                asked = threading.Thread(target=self.says, args=("stop", self.machine), kwargs=dict(seconds=400), daemon=True)
                asked.start()
            self.back("a", boot)
            if self.then == "stopped":
                asked.join(120)
                self.until("the machine is stopped", lambda: self.get().get("phase") == "stopped", 120)
        time.sleep(LEFT_ALONE)
        self.stage("after")
        self.journals("after")
        self.save("storage-after.txt", on(self.source, f"{STORAGE} --since @{since}", 60))
        self.operate()

    def programs(self):
        """The numbers of the storage server and the worker there, each that runs."""
        said = on(self.source, "systemctl show -p MainPID --value virtax-storage.service virtax-worker.service", 20)
        return {int(one) for one in said.split()} - {0}

    def gone(self):
        """Whether nobody can log in there any more, or it is another Linux already."""
        try:
            return on(self.source, "cat /proc/sys/kernel/random/boot_id", 3).strip() != self.meta["a"]["boot"]
        except (RuntimeError, subprocess.TimeoutExpired):
            return True

    def operate(self):
        """The machine reads its lines as it runs, when it does, and once more after it was stopped and started from its disk."""
        reads = {}
        if self.get().get("phase") == "running":
            try:
                reads["running"] = self.lines("lines-running.txt")
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                self.note(f"its lines could not be read as it runs: {str(error)[-200:]}")
        self.old.over.set()
        self.new.over.set()
        if self.get().get("phase") != "stopped" and self.says("stop", self.machine):
            self.says("stop", self.machine, "--force")
        self.until("the machine is stopped", lambda: self.get().get("phase") == "stopped", 60)
        if self.server(self.source)["second"]:
            self.restart("a")
        self.tried("the machine may start", lambda: not self.says("start", self.machine), 60)
        started = self.tried("the machine answers after a start from its disk", self.ask, 90)
        if started:
            self.save("started.json", started)
            reads["started"] = self.lines("lines-started.txt")
        self.save("reads.json", reads)

    def end(self):
        try:
            self.free()
            if self.meta.get("a"):
                self.setting(False)
        except BROKE as error:
            print(f"the first server is not as it was: {error}", flush=True)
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

def closings(said):
    """Each part that the storage server says it closed: when by its own clock, which part, and the new one."""
    found = []
    for line in re.sub(r"\x1b\[[0-9;]*m", "", said).splitlines():
        if CLOSED in line:
            names = dict(re.findall(r"\b(volume|frozen|live)=(\S+)", line))
            found.append(dict(at=float(line.split()[0]), **names))
    return found


def judge(files):
    faults, notes, numbers, meta = [], [], {}, files["meta"]
    held = [row for row in files["aim"] if "all_held" in row]
    if not held:
        raise Incomplete("the control nodes did not all stand")
    if missing := set(CONTROLS) - {row["server"] for row in files["aim"] if row.get("held")}:
        raise Incomplete(f"no word that the control node of {', '.join(sorted(missing))} stood")
    closed = [one for one in closings(files["closed"]) if one["at"] >= min(row["switches"] for row in files["aim"] if "switches" in row)]
    if len(closed) != 1:
        raise Incomplete(f"the storage server closed {len(closed)} parts in the move, and not one")
    after = closed[0]["at"] - held[0]["all_held"]
    if after <= 0:
        raise Incomplete(f"the part was closed {-after * 1000:.1f} ms before all control nodes stood: the cluster may have heard of it")
    numbers["closed_after_held_ms"] = round(after * 1000, 1)
    then = next(row["ns"] for row in files["steps"] if row["what"] == "then")
    went = next((row["ns"] for row in files["steps"] if row["what"] == "the control nodes go on"), None)
    if went is None or went < then:
        raise Incomplete("the control nodes went on too soon")
    answers = [row for row in files["old"] + files["new"] if "answer" in row]
    # By this computer's clock, and 50 ms later: the word that all of them stood took a moment to come here.
    begun = held[0]["ns"] + round(after * 1e9) + 50_000_000
    old = max((row["answer"]["line"] for row in answers if row["ns"] <= begun), default=0)
    numbers["lines_in_the_new_part"] = len({row["answer"]["line"] for row in answers if begun < row["ns"] < then and row["answer"]["line"] > old + 1})
    if numbers["lines_in_the_new_part"] < FEW:
        raise Incomplete(f"only {numbers['lines_in_the_new_part']} lines were confirmed in the new part")
    notes.append(f"{closed[0].get('frozen')} was closed {numbers['closed_after_held_ms']} ms after all control nodes stood, and "
                 f"{closed[0].get('live')} was begun; the machine confirmed {numbers['lines_in_the_new_part']} lines more until {meta['then']!r}")
    if "storage-after" in files:
        notes.append("the storage server says that the cluster did not hear of it" if GOES_ON in files["storage-after"]
                     else "the storage server says nothing of a part that the cluster did not hear of")
        if ANOTHERS in files["storage-after"]:
            notes.append("the storage server says that another server had the disk")
    if meta.get("moved") and not any(row["name"] == "to the first server" and row["code"] == 0 for row in files["moves"]):
        raise Incomplete("no live move had brought the machine")
    if meta["then"] in ("programs", "linux") and (ends := [row for row in files["old"] if "error" in row]):
        faults.append(("connection_ended", ends[0]["error"]))
    if "stopped" in files:
        faults.append(("does_not_start", files["stopped"].strip()[-300:]))
    elif "started" not in files:
        faults.append(("does_not_start", "the machine did not answer after a start from its disk"))
    elif files["started"]["boot"] == next(row["answer"]["boot"] for row in answers):
        raise ValueError("the machine was not started again at the end")
    for name in ("running", "started"):
        if name not in files.get("reads", {}):
            continue
        there, wrong = parsed(f"lines-{name}.txt", files[f"lines-{name}"])
        faults += wrong
        heard = [row["answer"] for row in answers if row["ns"] <= files["reads"][name]]
        lost = {one["line"] for one in heard if not is_there(one, there)}
        total = len({one["line"] for one in heard})
        numbers[f"lost_{name}"], numbers["confirmed"] = len(lost), total
        if lost and not wrong:
            faults.append(("confirmed_lost", f"lines-{name}.txt lacks {len(lost)} of {total} confirmed lines, the lowest is {min(lost)}"))
        notes.append(f"{'as it runs' if name == 'running' else 'after a start from the disk alone'}: {len(there)} lines, and "
                     f"{total - len(lost)} of {total} that were confirmed outside")
    return faults, notes, numbers


def read(folder):
    files = {}
    for name in (*FILES, *LATER, "stopped.txt"):
        if not (folder / name).exists() and name not in FILES:
            continue
        said, (stem, kind) = (folder / name).read_text(errors="replace"), name.rsplit(".", 1)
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
        faults, notes, numbers = judge(read(folder))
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
    r.add_argument("--then", choices=THENS, required=True)
    r.add_argument("--moved", action="store_true")
    r.add_argument("--from", dest="source", required=True)
    r.add_argument("--to", required=True)
    r.add_argument("--seed", type=int, required=True)
    r.add_argument("--desk", default="63")
    r.set_defaults(plain=False, settle=0, step="none", alone=True, cut=False, returned=False, held=False, start=False, empty=True)
    c = does.add_parser("check")
    c.add_argument("folders", nargs="+", type=Path)
    args = p.parse_args()
    if args.what == "check":
        return max(check(folder) for folder in args.folders)
    if not (args.source in CONTROLS and args.to in CONTROLS and elsewhere.virtual()):
        p.error("only the virtual servers of tests/qemu/cluster.sh")
    os.umask(0o077)
    return run(args.folder, args)


if __name__ == "__main__":
    sys.exit(main())
