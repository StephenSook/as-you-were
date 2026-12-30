"""Does a machine with three disks go on after a crash of its server, with every line that it had confirmed on each of them?
Read from what disks.py wrote down.

  disks_judge.py <folder>...        the folder of a run

PASS: both machines went on, as judge.py says it of each, and for each of the three disks: the connections of its writers were
never opened again and miss no number, new lines were confirmed after the crash, and when the machine had been stopped the disk
itself was read. On it are the lines that were confirmed, all of them and in their order, no line of another disk is anywhere
on it, and e2fsck finds nothing to repair."""
from hashlib import sha256
from itertools import pairwise
import json
from pathlib import Path
import re
import sys

if __package__:
    from . import judge
    from .disks_guest import record
    from .run import observed
    from .witness import Missing
else:
    import judge
    from disks_guest import record
    from run import observed
    from witness import Missing

# The disk that the machine starts from, one that it was made with, and one that was attached while it ran. Each has another
# number of writers and lines of another size, so that not the same is open on them when the server dies.
DISKS = {"boot": dict(place="/", mounted=False, writers=2, size=4096),
         "data": dict(place="/data", mounted=True, writers=2, size=8192),
         "more": dict(place="/more", mounted=True, writers=3, size=32768)}
WRITERS = [(disk, writer) for disk, plan in DISKS.items() for writer in range(plan["writers"])]
LEAST = 20  # So many lines of each writer are confirmed before the crash, and so many after it.
SCAN = "key-scan.json"  # What the search for keys of the server in all files of the run said.
OPEN = 200  # ms. A line that was open while the server was down took longer than this.
WAS_THERE = re.compile(r"EXT4-fs \((vd[a-z]+)\): (?:re-)?mounted filesystem")
DISK_ERROR = re.compile(r"EXT4-fs (?:error|warning)|I/O error|Aborting journal|Remounting filesystem read-only|JBD2: .*(?:error|failed)", re.I)


class Wrong(Exception):
    """All that a check found wrong."""


def fail(*found):
    """Each is (is it wrong, its name)."""
    names = list(dict.fromkeys(name for wrong, name in found if wrong))
    if names:
        raise Wrong(*names)


class Writer:
    """What the caller heard on one connection. A line of the file has the time of the caller's clock in ms, and then the word
    of the machine: a number and how many microseconds its line took, or how it ended."""

    def __init__(self, folder, disk, writer):
        self.disk, self.writer, self.size = disk, writer, DISKS[disk]["size"]
        first, *lines = (folder / f"heard-{disk}-{writer}.txt").read_text().splitlines()
        self.hello, self.heard, self.end, self.times = json.loads(first), [], "nothing", []
        for line in lines:
            at, *word = line.split()
            self.times.append(int(at))
            if word[0].isdecimal():
                self.heard.append((int(at), int(word[0]), int(word[1])))
            else:
                self.end = " ".join(word)

    def numbers(self):
        return [number for _, number, _ in self.heard]

    def between(self, start, end):
        return [row for row in self.heard if start <= row[0] < end]

    def wanted(self):
        """The hash of the file that has to be on the disk: every confirmed line and nothing else."""
        whole = sha256()
        for number in self.numbers():
            whole.update(record(self.hello["life"], self.disk, self.writer, number, self.size))
        return dict(size=len(self.heard) * self.size, sha256=whole.hexdigest())


class Run:
    def __init__(self, root):
        self.root = Path(root)
        self.trials = json.loads((self.root / "cases.json").read_text())
        self.takeover = self.trials[0]["takeover"]
        self.first, self.last = self.trials[:2], self.trials[2:]
        self.practice = [t["case"] for t in self.last] != ["panic", "panic"]
        self.asked, self.seen, self.back = None, None, None

    def path(self, trial):
        return self.root / f"{trial['round']}-{trial['case']}"

    def writers(self):
        return [Writer(self.root, *one) for one in WRITERS]

    def saved(self, name):
        return json.loads((self.root / name).read_text())


def searched(root):
    """Only "checked" lets anybody else see the files. No file, or one that says nothing, is as bad as a key."""
    try:
        return str(json.loads((Path(root) / SCAN).read_text())["key_scan"])
    except (OSError, ValueError, KeyError, TypeError):
        return "nothing"


def no_key(run):
    if searched(run.root) != "checked":
        raise Missing("not_searched_for_keys")


def witness(run):
    """Both machines, each with the files of a round of its own and by the judge of every other round."""
    if ([(t["round"], t["case"]) for t in run.trials] != [(1, "live"), (2, "live"), *([(3, "live"), (4, "live")] if run.practice
                                                          else [(1, "panic"), (2, "panic")])]):
        raise Missing("another_plan")
    said = [judge.report(run.path(t)) for t in run.trials]
    if not all(observed(run.path(t), t) for t in run.trials) or any(s["verdict"] != "PASS" for s in said[:2]):
        raise Missing("witness_incomplete")
    fail(*[(s["verdict"] != "PASS", name) for s, name in zip(said[2:], ("machine_did_not_go_on", "machine_beside_did_not_go_on"))])


def one_crash(run):
    """The two rounds tell of the same crash of the same server, and of two machines."""
    if run.practice:
        raise Missing("no_crash")
    rounds = [judge.Round(run.path(t)) for t in run.last]
    panics = [r.steps["panic"] for r in rounds]
    boots = {(r.meta["server"], r.meta["server_boot_before"], r.meta["server_boot_after"]) for r in rounds}
    if len({(p["asked_ns"], p["console_from"], p["line"]) for p in panics}) != 1 or len(boots) != 1:
        raise Missing("not_one_crash")
    if len({r.meta["before"]["id"] for r in rounds}) != 2 or len({r.open["boot"] for r in rounds}) != 2:
        raise Missing("not_two_machines")
    run.asked = panics[0]["asked_ns"] // 1_000_000
    run.seen = max(r.meta["start_ns"] // 1_000_000 + r.steps["panic"]["seen_ms"] for r in rounds)
    run.back = max(r.meta["start_ns"] // 1_000_000 + r.stamps["kernel_changed"] for r in rounds)


def three_disks(run):
    """The writers wrote in the machine of the first round, all in one life of it, and each disk is another one."""
    hello = [w.hello for w in run.writers()]
    boot = judge.Round(run.path(run.last[0])).open["boot"]
    devices = {(h["disk"], h["device"]) for h in hello}
    if ({h["boot"] for h in hello} != {boot} or len({h["life"] for h in hello}) != 1 or len(devices) != 3
            or len({device for _, device in devices}) != 3 or [(h["disk"], h["writer"]) for h in hello] != WRITERS):
        raise Missing("not_three_disks")
    blocks = [{d["name"]: d["disk"] for d in run.saved(f"machine-{when}.json")["devices"] if d["kind"] == "block"}
              for when in ("before", "after")]
    if set(blocks[0]) != set(DISKS) or len(set(blocks[0].values())) != 3:
        raise Missing("not_three_disks")
    fail((blocks[1] != blocks[0], "a_disk_is_not_the_machines_any_more"))


def confirmed(run):
    """Each connection has every number once and in order, also through the crash, and brought new ones after it. The time at which
    each came never goes back: else a line of the dying Linux could stand among those of after the crash."""
    writers = run.writers()
    fail(*[(w.numbers() != list(range(1, len(w.heard) + 1)), f"numbers_of_{w.disk}") for w in writers],
         *[(w.times != sorted(w.times), f"times_of_{w.disk}_go_back") for w in writers],
         *[(w.end != f"end {len(w.heard)}", f"writer_of_{w.disk}_ended") for w in writers],
         *[(len(w.between(run.back, float("inf"))) < LEAST, f"writer_of_{w.disk}_did_not_go_on") for w in writers if run.back])
    if any(len(w.between(0, run.asked or float("inf"))) < LEAST for w in writers):
        raise Missing("too_few_lines_before")


def down(run):
    """From when to when the machine stood still, by its writers: the longest time around the crash without a word of any of
    them. The server's last line is not the end, the machine runs on for a moment after it."""
    said = sorted(at for w in run.writers() for at, _, _ in w.heard)
    return max(((before, then) for before, then in pairwise(said) if then > run.seen and before < run.back),
               key=lambda pause: pause[1] - pause[0], default=(0, 0))


def through(run):
    """For each disk how long the line took that was open while the server was down, in ms. With more than one it is the longest.
    The machine does nothing in that time, so a line that was begun before its middle was begun before the crash. The machine's
    clock counts the time."""
    longest = dict.fromkeys(DISKS, 0)
    begin, end = down(run)
    for w in run.writers():
        met = [took // 1000 for at, _, took in w.heard if at >= end and at - took / 1000 < (begin + end) / 2]
        longest[w.disk] = max([longest[w.disk], *met])
    return longest


def still_open(run):
    """On each disk something was open when the server died, and it came to its end when the machine went on."""
    if run.seen and any(took < OPEN for took in through(run).values()):
        raise Missing("nothing_was_open_on_a_disk")


def on_the_disk(run):
    """The disk was read after the machine had been stopped, so no memory of the machine can stand in for it."""
    writers = run.writers()
    for disk in DISKS:
        said, mine = run.saved(f"disk-{disk}.json"), [w for w in writers if w.disk == disk]
        own = said["tags"].pop(f"{mine[0].hello['life']} {disk}", 0)
        fail((bool(said["tags"]), f"line_of_another_disk_on_{disk}"),
             (set(said["files"]) != {f"lines-{disk}-{w.writer}" for w in mine}, f"files_of_{disk}"),
             *[(said["files"].get(f"lines-{disk}-{w.writer}") != w.wanted(), f"lines_wrong_on_{disk}") for w in mine],
             (said["journal"]["code"] not in (0, 1) or said["file_system"]["code"] != 0, f"file_system_of_{disk}"))
        if own < sum(len(w.heard) for w in mine):  # Then it would not have found a line of another disk either.
            raise Missing("the_search_found_too_little")


def its_linux(run):
    """The machine's own Linux had all three mounted for writing to the end, and names no error of a disk."""
    log, mounts = (run.root / "dmesg.txt").read_text(), (run.root / "mounts.txt").read_text()
    if len(set(WAS_THERE.findall(log))) < 3:
        raise Missing("missing_log_of_the_machine")
    fail((bool(DISK_ERROR.search(log)), "disk_error_in_the_machine"),
         *[(not re.search(rf"(?m)^\S+ {plan['place']} ext4 rw[, ]", mounts), f"{disk}_is_not_mounted") for disk, plan in DISKS.items()])


CHECKS = no_key, witness, one_crash, three_disks, confirmed, still_open, on_the_disk, its_linux


def report(root):
    """All that is wrong, side by side. With nothing wrong, the first thing that is missing."""
    wrong, missing = [], []
    try:
        run = Run(root)
        for check in CHECKS:
            try:
                check(run)
            except Wrong as e:
                wrong += e.args
            except Missing as e:
                missing += e.args or [f"missing_{check.__name__}"]
            except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
                missing.append(f"missing_{check.__name__}")
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        missing.append("missing_plan")
    if wrong:
        return dict(verdict="FAIL", reasons=wrong + missing)
    return dict(verdict="INCOMPLETE", reasons=missing) if missing else dict(verdict="PASS", reasons=["three_disks_went_on"])


def expected(root, said):
    """With virtax alone both machines are gone after the crash, and with them every connection. What is on the disks then is
    not asked."""
    run = Run(root)
    if searched(root) != "checked":
        return False
    if run.practice:
        return said == dict(verdict="INCOMPLETE", reasons=["no_crash"])
    if run.takeover:
        return said["verdict"] == "PASS"
    return said["verdict"] == "FAIL" and {"machine_did_not_go_on", "machine_beside_did_not_go_on"} <= set(said["reasons"])


def numbers(root):
    """One line for each disk: its lines before and after the crash, and what was open in it."""
    run = Run(root)
    one_crash(run)
    longest = through(run)
    for disk in DISKS:
        mine = [w for w in run.writers() if w.disk == disk]
        ordinary = sorted(took for w in mine for _, _, took in w.between(0, run.asked))
        yield (f"  {disk}: {sum(len(w.between(0, run.asked)) for w in mine)} lines confirmed before the order to crash, "
               f"{sum(len(w.between(run.back, float('inf'))) for w in mine)} after the server was back. A line took "
               f"{ordinary[len(ordinary) // 2] / 1000:.1f} ms in the middle, and one that the crash met {longest[disk]} ms")


def main():
    good = True
    for root in sys.argv[1:]:
        said = report(root)
        good &= expected(root, said)
        print(Path(root).name, said["verdict"], *said["reasons"])
        try:
            print(*numbers(root), sep="\n")
        except (Missing, OSError, ValueError, KeyError, IndexError):
            pass  # A run without a crash or without its files has no such lines, and the verdict says so.
    return 0 if good and sys.argv[1:] else 1


if __name__ == "__main__":
    raise SystemExit(main())
