"""One page of a machine's memory is broken, and the hardware says so. Who ends, who goes on, and who gets the page next?

QEMU reports the error (its order `mce`), inside a virtual server. The memory below is good. So this shows what Linux, the
kernel module and virtax do when they are told, and not a real read of a broken place.

  read         a machine that computes without a pause reads its own broken page, by what the processor says. A Linux whose
               processor can recover from that ends this one machine. A broken place says so at each read, and QEMU says it once.
               So it is said again, once a second, until that machine has ended. One time is not enough: its monitor is a Rust
               program, and Rust's own handler of that signal (SIGBUS) takes itself away at the first one and lets the program go on.
               A Linux whose processor cannot recover panics, and virtual servers are of that kind. So the servers here get
               Linux' own word setcpuid=succor,overflow_recov for its command line (AYW_WORDS of three.sh), which Linux calls
               "for TESTING ONLY". Without it the panic is what this shows
  read-panic   the same, and then the server dies of a wrong write in an interrupt (die.c)
  read-at-once the same, and the server dies in the moment in which that machine's program ends, before anything can have written
               that down. Does our second Linux leave this machine out, is it said why, and can its owner start it again?
  found-panic  an error that no program has read: the hardware found it, and Linux hears of it when it looks. Then the same
               panic. The machine with the page goes on, and is stopped after that
  kernel       the server's own Linux reads the broken page, and dies of that. It has told nobody else of the page by then

In read, read-panic and found-panic new machines fill the memory that is kept for machines, until next to nothing is left of it.
The broken page may be with none of them. On a server with virtax alone Linux itself has to have marked it.

virtax promises the memory that is kept for machines once, and a third of it would then stay with none. So on a server of ours
virtax is told before these three to promise it PROMISED times, and at the end that is taken back. When a machine has ended
by its own read, it is written down what virtax says of it from then on, whether it comes back by itself, on which server, and
whether an order of its owner brings it back. Only the verdict of read-at-once asks for that. On a server of ours each control node
has to say within WORST seconds after the crash why the machine does not run (WHY, in the field `waiting`). It is not started from
its disks by itself, and `vx machine start` is refused. Once its owner has stopped it, `vx machine start` makes it work again.

  We expect that since 20:21 UTC on 26 December 2026, after the first round of read-at-once and before the second. For the first one
  we had expected that the machine is started again by itself. We had read that in the wrong place: a machine that our second Linux
  did not bring back waits for its owner, and docs/LIMITS.md says so. On a server with virtax alone, which starts again with all its
  machines, the first expectation still stands. That was not played.

With --looks our build has to look at what ended Linux (died.py). After an error of the hardware that ended it no machine goes
on, as in kernel, or in read on a processor that cannot recover. An error that it survived is no reason, as in read-panic,
read-at-once and found-panic. The build de53afe1b does not look, and is asked without this word.

Eight machines with a caller each are there all the time, four of them on this server (died.py), and are judged as in any
round.

  page.py <case> <folder> [--takeover [--looks]]     run by three.sh"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "qemu")]
import died
from cluster import (DESK, MACHINES, NO_ROOM, SERVERS, WORKERS, Machine, address, control_plane, gateways, ready, stop_all, through, up_for,
                     wait_for)
from died import HIT, SEC, SERVER
from faults import boot
from owned import Refused
from run import locked_server
from virtax import Rig, session, startup
from witness import clock, save

CASES = {"read": False, "read-panic": True, "read-at-once": True, "found-panic": True, "kernel": True}  # Does the server die?
PROCESSOR, BESIDE = 1, 8
MOST = 5  # times that the same read is reported. A machine that runs on after that does not end.
WORST = 60  # s after the crash. Written down before the first round of read-at-once, and the same for the second.
WHY = "it ran when this server's Linux ended and did not come back"  # The reason that `waiting` gives.
WAITS = 30  # s that a server waits for the end of a program with which it is to die.
# The bank of registers that reports it, its status, and the state of the processor.
# Of the status: valid, not repaired, reported, with an address, a read of data that was known to be bad. The state of the
# processor is good. And: the program can go on where it was, that place is known, and an exception is on its way.
READ = "1 0xb400080000000000 0x7"
# Valid, with an address, known to be bad, and no program has used it yet. No exception comes with that.
FOUND = "1 0x8400180000000000 0x0"
# As the first one, but the processor does not know where the program was. Linux takes that for a read of its own. Not in bank 1:
# on AMD's families 17h to 1Ah Linux takes such an error there for one of a program, whatever the processor knows (quirk_zen_ifu).
OWN = "0 0xb400080000000000 0x4"
REPORTS = {"read": READ, "read-panic": READ, "read-at-once": READ, "found-panic": FOUND, "kernel": OWN}
OWN_READ = "Uncorrected unrecoverable error in kernel context"
DAMAGED = 57  # The bit of the status that says: the state of the processor is damaged. In a real error it can be set.
# How Linux writes the status on its console, and with that into the memory that a second Linux finds.
STATUS = re.compile(r"CPU (\d+): Machine Check(?: Exception)?: \w+ Bank \d+: (\w{16})")
MIB = 1 << 20
PROMISED = 4  # times the kept region, so that the one with the page and the new ones can have all of it
SPARE = 96  # MiB of the kept region that no new machine gets, or those with a caller could stand still.
LEAST = 128  # MiB that a machine needs to run a program that fills it.
UNUSED = 120  # MiB at most of a machine's memory that such a program leaves alone.

VICTIM = """import mmap, sys
page = mmap.mmap(-1, 4096)
page[:] = sys.argv[1].encode() * 128
while True: pass"""
FULL = """import os, time
def left(): return int(next(line for line in open('/proc/meminfo') if line.startswith('MemAvailable')).split()[1])
held = []
while left() > 40 << 10: held.append(os.urandom(4 << 20))
while True: time.sleep(60)"""


class More(Machine):
    """A machine on the server that is hit, with a program that only this test needs, and without a caller."""

    def __init__(self, memory, *program):
        super().__init__(2 * (SERVER - 2))
        self.cpus, self.memory, self.program = 1, memory, program

    def vx(self, *args, **limits):
        try:
            return super().vx(*args, **limits)
        except RuntimeError as exc:
            if args[:2] == ("machine", "create") and str(exc.__cause__) == NO_ROOM:
                raise Refused("no room for it") from exc
            raise

    def create(self, owner):
        disk = self.disk(owner)
        net = self.make(owner, "network", "create")["id"]
        self.machine = self.make(owner, "machine", "create", disk, "--name", owner.run, "--cpus", "1", "--memory", f"{self.memory}M",
                                 "--net", "eth0=" + net, "--wait", command=("--", "python", "-I", "-c", *self.program))["id"]


def on_it(name, *words, rig=None, timeout=60):
    """What a program of ours says on the server that is hit, or on another one."""
    return json.loads((rig or HIT).call("ssh", shlex.join(["python3", "-I", "-c", (HERE / "next" / name).read_text(), *map(str, words)]),
                                        timeout=timeout))


def monitors(rig=None):
    return set(map(int, (rig or HIT).guests()))


def report(what, page):
    """QEMU says something only when it does not do it."""
    if said := died.qmp("human-monitor-command", {"command-line": f"mce {PROCESSOR} {what} {page * 4096:#x} 0x0"}):
        raise RuntimeError(f"QEMU does not make such an error: {said}")


def at_work():
    """Is the processor that reports still at work on the error before? It says so itself (MCIP in IA32_MCG_STATUS)."""
    said = HIT.call("ssh", "modprobe msr && " + shlex.join(["python3", "-I", "-c", f"""
import os
print(int.from_bytes(os.pread(os.open("/dev/cpu/{PROCESSOR}/msr", os.O_RDONLY), 8, 0x17a), "little"))"""]), timeout=20)
    return bool(int(said) & 4)


def is_free():
    """A second error while it is at work on the first resets a processor, and the server with it. QEMU does the same, and that ended
    read-panic-2 of 27 December, one second after the report before: "Previous MCE still in progress, raising triple fault"."""
    return bool(wait_for(lambda: not at_work(), time.monotonic() + WAITS)[1])


def dealt_with(page):
    """When Linux said what it did about this very page, or that it dies."""
    return re.compile(rb"Memory failure: %#x: recovery action|Kernel panic - not syncing" % page)


def of_the_hardware(text):
    """Did Linux panic because of the error, and not because of the fault that this test planted after it?"""
    return "Kernel panic" in text.split("die: planted by a test")[0]


def marked(page):
    """Is it marked as broken? The kernel says it of ordinary memory, and our module of the kept region, once it can."""
    return HIT.call("ssh", shlex.join(["python3", "-I", "-c", f"""
import pathlib, struct
kept = pathlib.Path("/sys/module/virtax_host/parameters/keep_broken")
with open("/proc/kpageflags", "rb", buffering=0) as flags:
    flags.seek({page} * 8)
    said = flags.read(8)
print("yes" if said and struct.unpack("Q", said)[0] >> 19 & 1 or
      kept.exists() and {page * 4096} in [int(at, 16) for at in kept.read_text().split()] else "no")"""]), timeout=20).strip() == "yes"


def left(takeover):
    """MiB of the kept region that no machine has, or None on a server with virtax alone, which keeps none."""
    said = on_it("region.py", "alone")
    if said["keeps"] != takeover:
        raise RuntimeError(f"the server says of its kept region: {said}")
    return said["free"] // MIB if takeover else None


def read_again(page, its):
    """How often the machine has read its broken page when it has ended, or when that was enough."""
    times = 1
    while its in monitors() and times < MOST:
        if not is_free():
            raise RuntimeError("the processor is still at work on the error before")
        report(READ, page)
        times += 1
        time.sleep(1)
    return times


def dies_with(pid):
    """The server dies as soon as this program has ended. It waits for that itself, and gives up after a while."""
    text = f"""import os, select
wait = select.poll()
wait.register(os.pidfd_open({pid}), select.POLLIN)
print('waits', flush=True)
if wait.poll({WAITS * 1000}):
    os.execvp('insmod', ['insmod', '/root/die/die.ko', 'way=interrupt', 'wait=0'])"""
    waits = subprocess.Popen(["timeout", str(3 * WAITS), HERE.parent / "qemu/server.sh", "ssh", str(HIT.number),
                              shlex.join(["python3", "-I", "-c", text])], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True)
    if waits.stdout.readline() != "waits\n":
        raise RuntimeError("nothing on the server waits for the end of that machine's program")
    return waits


def read_to_the_end(page, begun):
    """As read_again, for a server that dies with that program. And when it said on its console that it dies."""
    def dead(wait):
        return died.alarm(begun, lambda probe, _: wait_for(probe, time.monotonic() + wait), re.compile(rb"die: planted by a test"))

    times = 1
    while (when := dead(2)) is None:
        if times == MOST:
            dead(WAITS)  # By then nothing waits there any more, and the machine can be stopped.
            raise RuntimeError("the machine with the page does not end")
        if not is_free():
            if (when := dead(2)) is None:
                raise RuntimeError("the processor is still at work on the error before")
            break
        report(READ, page)
        times += 1
    return times, when


def standing(ask, most=None, wait=time.sleep, looks=60):
    """What it says when it says nearly the same twice, and no more than `most`: a new machine takes its time to begin."""
    was = ask()
    for _ in range(looks):
        wait(1.5)
        now = ask()
        if now is None or abs(now - was) < 2 and (most is None or now <= most):
            return now
        was = now
    raise TimeoutError("the kept region does not come to rest")


def room():
    """What virtax says that this server has for machines, and what its own Linux has free. By these two it refuses a machine."""
    node = json.loads(Rig(DESK).vx("node", "get", f"worker-{SERVER}", "--json", timeout=6))
    free = HIT.call("ssh", "awk '/^MemAvailable:/ {print $2}' /proc/meminfo", timeout=10)
    return dict(overcommit=node.get("overcommit"), linux_free_mib=int(free) >> 10,
                **{of + "_mib": (node.get("memory" + name) or 0) // MIB
                   for of, name in (("total", "Total"), ("in_use", "InUse"), ("given", "Given"))})


def promise(times):
    """virtax promises the kept region of this server so many times, or as its own file says when that is None."""
    line = f"; /^\\[own\\]$/a overcommit = {times}.0 # page.py" if times else ""
    HIT.call("ssh", f"sed -i '/ # page[.]py$/d{line}' /etc/virtax/worker.toml && sync /etc/virtax/worker.toml", timeout=20)
    if not times:
        return  # The servers end after it, and a worker reads that file when it starts.
    HIT.call("ssh", "systemctl restart virtax-worker", timeout=60)
    there, _ = wait_for(lambda: room()["overcommit"] == times, time.monotonic() + 60)
    if not there:
        raise RuntimeError(f"virtax does not promise the kept region {times} times")
    armed, _ = wait_for(lambda: HIT.call("ssh", "/usr/lib/raise/raise loaded && echo yes", timeout=20).strip().endswith("yes"),
                        time.monotonic() + 90)
    if not armed:
        raise RuntimeError("no second Linux waits after the new start of virtax's worker")


def listen(ask, said, over):
    """Keeps each word of virtax on a machine that is another one than the word before, with its time."""
    while not over.wait(1):
        at = clock()
        try:
            now = {k: v for k, v in json.loads(ask()).items() if k not in ("id", "name", "made", "shape", "labels", "inside")}
        except (RuntimeError, ValueError, subprocess.SubprocessError):
            now = dict(phase=None)
        if not said or now != {k: v for k, v in said[-1].items() if k != "at_ns"}:
            said.append(dict(at_ns=at, **now))


def by_itself(control, machine):
    """What this one control node says of the machine."""
    return Rig(DESK).call("ssh", f"VIRTAX_API={address(control)} timeout 5 vx machine get {machine} --json", timeout=10)


def runs_where(text):
    """The server on which that machine's program has written its page again, and for how long its monitor has been there. It is
    looked for on both servers with machines, whatever virtax says: virtax may have chosen another one than before."""
    for name in sorted(WORKERS, reverse=True):
        rig = Rig(WORKERS[name])
        for pid in monitors(rig):
            if on_it("pages.py", "find", pid, text, rig=rig) is not None:
                return dict(on=name, age_s=int(rig.call("ssh", f"ps -o etimes= -p {pid}", timeout=10)))
    return None


def wanted_back(rig, text):
    """Does a machine that ended run again, by itself or by an order of its owner? Its program writes the same page again."""
    asked = clock()
    ran, there = wait_for(lambda: runs_where(text), time.monotonic() + 45)
    if ran:
        return [dict(order="none", asked_ns=asked, ran_ns=ran, said="", **there)]
    steps = []
    for verb, words in (("start", ""), ("stop", " --force --wait"), ("start", "")):
        asked = clock()
        said = rig.desk("if test -r ./env; then . ./env; fi; "
                        f"timeout 30 vx machine {verb} {rig.machine}{words} 2>&1; echo \"it ended with $?\"", timeout=40)
        ran, there = wait_for(lambda: runs_where(text), time.monotonic() + 30) if verb == "start" else (None, None)
        steps.append(dict(order=verb + words, asked_ns=asked, ran_ns=ran, said=said.strip()[-600:], **(there or {})))
        if ran:
            break
    return steps


def fill(stack, name, page, takeover):
    """New machines take what is left, one after the other. Ends as soon as one of all machines has the page, or when virtax
    gives this server no more machines: after a crash its Linux can be too small for one more, whatever the region has left."""
    looks, before, most = [], monitors(), None
    while True:
        free = standing(lambda: left(takeover), most)
        now = on_it("pages.py", "who", page, BESIDE)
        looks.append(dict(now, free_mib=free, machines=len(monitors() - before)))
        print(f"new machines: {looks[-1]['machines']}, left of the kept region: {free} MiB, "
              f"the page is with {now['has'] or 'no machine'}", flush=True)
        size = min(768, free - SPARE) if free is not None else 512
        if now["has"] or size < LEAST or free is None and len(looks) > 3:
            return looks
        rig = More(size, FULL)
        owner = stack.enter_context(session(f"{name}-{MACHINES + 1 + len(looks)}"))
        try:
            rig.create(owner)
        except (Refused, RuntimeError, TimeoutError, subprocess.TimeoutExpired) as error:
            looks[-1].update(refused=f"{size} MiB: {type(error).__name__}", room=room() if takeover else None)
            print(f"no further machine of {size} MiB came up there", flush=True)
            return looks
        if free is None:
            time.sleep(15)
        else:
            most = free - size + UNUSED


def run(args, stack):
    root, dies = args.folder, CASES[args.case]
    for n in (*SERVERS, DESK):
        stack.enter_context(locked_server(Rig(n)))
    recovers = "succor" in HIT.call("ssh", "grep -m1 ^flags /proc/cpuinfo", timeout=10).split()
    if args.case in ("read-panic", "read-at-once", "kernel") and not recovers:
        raise ValueError("this server's Linux panics on any such error: its processor cannot recover from one")
    died.ready_to_die(HIT.call, "interrupt")
    HIT.call("ssh", "echo 1 > /sys/devices/system/machinecheck/machinecheck0/check_interval", timeout=10)
    if args.takeover and args.case not in ("read-at-once", "kernel"):
        stack.callback(promise, None)
        promise(PROMISED)
    rigs = died.made_for(args.takeover)
    owners = [stack.enter_context(session(f"{root.name}-{i + 1}")) for i in range(MACHINES)]
    pool = stack.enter_context(ThreadPoolExecutor(MACHINES))
    stack.callback(stop_all, rigs, pool)
    gateways()
    with startup(), ThreadPoolExecutor(4) as some:
        list(some.map(lambda rig, owner: rig.create(owner), rigs, owners))
    text, first = secrets.token_hex(16), monitors()
    victim = More(256, VICTIM, text)
    owner = stack.enter_context(session(f"{root.name}-{MACHINES + 1}"))
    with startup():
        victim.create(owner)
    its, = monitors() - first
    print("nine machines run", flush=True)
    up_for(args.crash_at)
    if (page := on_it("pages.py", "find", its, text)) is None:
        raise RuntimeError("the machine has no page, or more than one, with what its program wrote")
    # The processor that hears of the error is one where this machine computes.
    HIT.call("ssh", f"for t in /proc/{its}/task/*; do taskset -pc {PROCESSOR} ${{t##*/}}; done > /dev/null", timeout=10)
    args.only, args.normal = SERVER, None
    ready(root, args)
    control_plane(root, "before")
    event, before = died.Event(MACHINES), boot(HIT)
    witnesses = [through(rig, rig.witness(root / str(i), ("guest", "caller")[i % 2]), event, root / f"{i}.jsonl")
                 for i, rig in enumerate(rigs)]
    for w in witnesses:
        stack.callback(w.close)
        w.mark("boundary", {"case": args.case})
    asks = [pool.submit(w.check) for w in witnesses]
    event.beside.wait(timeout=120)
    begun = (died.folder_of_the_server() / "console.txt").stat().st_size
    if args.takeover:
        left(True)  # Before anything is broken: can it be asked?
    ended = first_marked = crashed = None
    at_once = args.case == "read-at-once"
    times, its_words, its_nodes, over = 1, [], {}, threading.Event()
    ears = [threading.Thread(target=listen, daemon=True, args=(
        lambda: victim.vx("machine", "get", victim.machine, "--json", timeout=6), its_words, over))]
    for n in (1, 2, 3) if at_once else ():
        its_nodes[f"ctl-{n}"] = []
        ears.append(threading.Thread(target=listen, daemon=True, args=(
            lambda n=n: by_itself(n, victim.machine), its_nodes[f"ctl-{n}"], over)))
    for ear in ears:
        ear.start()
    stack.callback(over.set)
    if at_once:
        time.sleep(4)  # Each control node has answered by then.
        stack.callback(dies_with(its).kill)
    with died.dying(event):
        print(f"now server {SERVER}: page {page:#x} of one machine is broken ({args.case})", flush=True)
        report(REPORTS[args.case], page)
        heard = died.alarm(begun, words=dealt_with(page))
        if not at_once:
            time.sleep(3)
        panicked = of_the_hardware(died.both_words(begun)[0])
        if not panicked:
            if args.case in ("read", "read-panic"):
                times = read_again(page, its)
            if at_once:
                times, crashed = read_to_the_end(page, begun)
            else:
                ended, first_marked = sorted((first | {its}) - monitors()), marked(page)
            if dies and not at_once:
                crashed = clock()
                died.die("interrupt", HIT.call)
        there, pressed = died.came_back(before) if panicked or dies else (None, None)
        works, _ = wait_for(lambda: HIT.call("ssh", "systemctl is-active virtax-worker || true",  # ignored: the word counts
                                             timeout=6).strip() == "active", time.monotonic() + 120)
        second = bool(HIT.second()) if there else None
        event.back = works
    if at_once and there:
        # The server died because this program had ended. What became of the others is seen by their callers.
        ended, first_marked = [its], marked(page)
    results = [ask.result() for ask in asks]
    control_plane(root, "after", seconds=120)
    rows = [died.seen(root, rig, i, w, event.asked, said) for i, (rig, w, said) in enumerate(zip(rigs, witnesses, results))]
    last, after = died.both_words(begun)
    (root / "last-words.txt").write_text(last)
    (root / "next-words.txt").write_text(after)
    its_phase, looks = victim.phase()["phase"], []
    # Does the machine still have the page, at the place where it was and with what was in it?
    now = on_it("pages.py", "who", page, BESIDE)["has"]
    its_page = len(now) == 1 and on_it("pages.py", "find", now[0], text) == page
    its_new_start = wanted_back(victim, text) if its in (ended or []) else None
    over.set()
    for ear in ears:
        ear.join(20)
    listened = clock()
    if not panicked and not at_once:
        if args.case == "found-panic":
            victim.stop()
            victim.until("machine", victim.machine, lambda now: now["phase"] == "stopped")
        looks = fill(stack, root.name, page, args.takeover)
    # After all of that each one is asked once more: is it still the start that it was?
    still = [rig.inspection()["boot"] == w.identity["boot"] for rig, w in zip(rigs, witnesses)]
    found = dict(case=args.case, takeover=args.takeover, recovers=recovers, asked_ns=event.asked, load=os.getloadavg()[0],
                 crashed_ns=crashed, its_words=its_words, its_nodes=its_nodes, listened_ns=listened, its_new_start=its_new_start,
                 page=hex(page), times=times, dealt_s=heard and round((heard - event.asked) / SEC, 1), panicked=panicked,
                 named=f"Memory failure: {page:#x}: recovery action" in last, planted="die: planted by a test: interrupt" in last,
                 its_monitor=its, ended=ended, marked=first_marked, marked_later=None if panicked else marked(page),
                 its_phase=its_phase, its_page=its_page, own_read=OWN_READ in last, status=REPORTS[args.case].split()[1],
                 processor=PROCESSOR, log=STATUS.findall(last), second_linux=second,
                 reset_by_hand_s=pressed and round((pressed - event.asked) / SEC, 1),
                 login_s=there and round((there - event.asked) / SEC, 1), fill=looks, still=still, machines=rows)
    status = died.status_of_the_server(root) if args.takeover else ""
    if args.looks:
        found["looks"] = died.looked(after, status)
    save(root / "page.json", found, "x")
    return found


def why_after(found):
    """For each control node: from which second after the crash on it said why the machine does not run, and whether the server crashed
    in time, before this node had heard that the program had ended. Else the round is about another case."""
    said, crashed = {}, found["crashed_ns"]
    for name, rows in found["its_nodes"].items():
        said[name] = dict(in_time=next((row["phase"] for row in reversed(rows) if row["at_ns"] <= crashed), None) == "running",
                          why_s=next((round((row["at_ns"] - crashed) / SEC, 1) for row in rows
                                      if row["at_ns"] > crashed and WHY in row.get("waiting", "")), None))
    return said


def refused(step):
    return re.search(r"it ended with [1-9]\d*$", step["said"]) is not None


def waited_for_its_owner(found):
    """The machine did not run again by itself nor by a start, and it did after a stop and a start."""
    steps = found["its_new_start"]
    if [step["order"] for step in steps] != ["start", "stop --force --wait", "start"]:
        return False
    first, stop, last = steps
    return refused(first) and not first["ran_ns"] and stop["said"].endswith("it ended with 0") and bool(last["ran_ns"])


def as_it_should_be(found):
    """What a Linux with a broken page owes to its machines. Not: what each of our builds does. Whether they may go on after the
    error has ended it is what a build is asked for (--looks)."""
    mine = [m for m in found["machines"] if m["on"] == f"worker-{SERVER}"]
    others = [m for m in found["machines"] if m not in mine]
    dies = found["panicked"] or CASES[found["case"]]
    looks = found.get("looks")
    if looks is not None and looks != died.of_the_end("hardware" if found["panicked"] else "interrupt"):
        return False
    kept = found["takeover"] and not (looks and found["panicked"]) or not dies
    if not (len(mine) == len(others) == MACHINES // 2 and all(m["went_on"] and m["marker"] for m in others)
            and all(m["went_on"] == kept and m["marker"] and m["phase"] == "running" for m in mine)
            and found["still"] == [m in others or kept for m in found["machines"]]
            and bool(found["second_linux"]) == (dies and kept) and not found["reset_by_hand_s"]):
        return False
    if found["case"] == "kernel":
        return found["panicked"] and found["own_read"] and found["its_page"] == kept
    if found["panicked"]:  # Only a processor that cannot recover is a reason for that.
        return found["case"] == "read" and not found["recovers"]
    if found["case"] == "read-at-once":
        return bool(found["named"] and found["planted"] and found["ended"] == [found["its_monitor"]] and len(found["its_nodes"]) == 3
                    and (found["marked"] and found["marked_later"] or not found["takeover"])
                    and (waited_for_its_owner(found) if found["takeover"] else found["its_new_start"][0]["order"] == "none")
                    and all(node["in_time"] and (not found["takeover"] or node["why_s"] is not None and node["why_s"] <= WORST)
                            for node in why_after(found).values()))
    last, waits = found["fill"][-1], found["case"] == "found-panic"
    # Without the whole region given out it is the mark alone that says that nobody gets the page. words() says so.
    small = bool(last.get("refused") and found["second_linux"])
    return bool(found["named"] and found["planted"] == dies and found["ended"] == ([] if waits else [found["its_monitor"]])
                and found["marked"] and (found["marked_later"] or not found["takeover"])
                and not any(look["has"] for look in found["fill"])
                # Whoever gives pages out was there: most of those beside it have an owner.
                and (small or not last.get("refused") and len(found["fill"]) > 1
                     and (last["free_mib"] is None or sum(last["beside"]) > BESIDE)))


def of_its_owner(found):
    """What brought the machine with the page back. Before that, what virtax said of it from the first report on, when its program ended
    on a server that ran. When the server dies with that program, why_after() has what counts."""
    begun, of = (found["crashed_ns"], "the crash") if found.get("crashed_ns") else (found["asked_ns"], "the first report")
    lines, was, at_once = [], None, found["case"] == "read-at-once"
    for said in found["its_words"] if not at_once else ():
        if not lines or said["phase"] != was:
            after = (said["at_ns"] - begun) / SEC
            lines.append(f"{said['phase'] or 'no answer'} {abs(after):.1f} s {'after' if after >= 0 else 'before'} "
                         + (of if not lines else "it"))
        was = said["phase"]
    text = "its machine" if at_once else "what virtax said of its machine: " + ", ".join(lines)
    for step in found["its_new_start"]:
        if step["order"] == "none":
            text += f"; its program ran again by itself, on {step['on']}, in a monitor that was {step['age_s']} s old when that was seen"
        elif step["order"] == "start":
            text += "; `vx machine start`: " + (
                f"its program ran {(step['ran_ns'] - step['asked_ns']) / SEC:.1f} s later on {step['on']}" if step["ran_ns"] else
                "refused (" + step["said"].splitlines()[0].removeprefix("error: ") + ")" if refused(step) else
                "its program did NOT run on any server within 30 s")
        else:
            text += f"; `vx machine {step['order']}`"
    for name, node in why_after(found).items() if at_once else ():
        text += f"\n{name} " + (
            "had not heard of its end when the server crashed, "
            + (f"and said why it does not run from {node['why_s']} s on" if node["why_s"] is not None else "and did not say why it does not run")
            if node["in_time"] else "gave no answer at the crash, or had heard of its end. So this round does NOT show what becomes of such a machine")
    return text


def words(found):
    lines = [f"{found['case']} on server {SERVER}, reported by processor {found['processor']}, whose state QEMU called "
             + ("damaged, " if int(found["status"], 16) >> DAMAGED & 1 else "whole, ")
             + ("with" if found["takeover"] else "without") + " a second Linux of ours, "
             + f"on a processor that {'can' if found['recovers'] else 'cannot'} recover: "
             + ("its Linux panicked" if found["panicked"] else
                "its Linux ran on" + (" until the planted panic" if found["planted"] else ""))
             + f", load {found['load']:.0f}"]
    if found["panicked"]:
        lines.append(f"page {found['page']}: " + ("its machine has it again, with what was in it" if found["its_page"] else
                                                  "no machine has it with what was in it"))
    else:
        others = [pid for pid in found["ended"] if pid != found["its_monitor"]]
        lines.append(f"page {found['page']}, reported {found['times']} times: its machine "
                     + ("ended" if found["its_monitor"] in found["ended"] else "went on")
                     + (", and the server with it" if found["case"] == "read-at-once" else
                        f", and {len(others)} more ended with it" if others else ", and no other one ended with it")
                     + f"; {'marked' if found['marked'] else 'NOT marked'} as broken")
    if found["fill"]:
        last = found["fill"][-1]
        lines.append(f"{last['machines']} new machines after it, {last['free_mib']} MiB of the kept region left, "
                     + f"{sum(last['beside'])} of the {len(last['beside'])} pages beside it in use: "
                     + ("the broken page was GIVEN to a machine again" if last["has"] else "no machine has the broken page")
                     + (". The server took no more machines, so this does NOT show whether one would get it"
                        if last.get("refused") else "")
                     + (": its own Linux had {linux_free_mib} MiB free, and {given_mib} of {overcommit} times {total_mib} MiB were promised"
                        .format(**last["room"]) if last.get("room") else "")
                     + ("" if found["marked_later"] == found["marked"] else
                        f". At the end it was {'marked' if found['marked_later'] else 'NOT marked'}"))
    if found.get("its_new_start"):
        lines.append(of_its_owner(found))
    if (looks := found.get("looks")) is not None:
        lines.append(died.of_what_it_said(looks))
    for m, still in zip(found["machines"], found["still"]):
        lines.append(f"machine {m['machine']} on {m['on']}: "
                     + ("went on" if m["went_on"] and still else f"did not go on ({m['old_connections']})")
                     + f"; no answer for at most {m['silent_s']} s; marker on its disk {m['marker']}")
    if found["panicked"]:
        lines.append("what the dying Linux wrote down of it: "
                     + (", ".join(f"processor {n}, status {status}" for n, status in found["log"]) or "nothing"))
    lines.append("as it should be" if as_it_should_be(found) else "NOT as it should be")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("case", choices=list(CASES))
    p.add_argument("folder", type=Path)
    p.add_argument("--takeover", action="store_true")
    p.add_argument("--looks", action="store_true")
    p.add_argument("--crash-at", type=float, default=90, help="not before the servers are up for so many seconds")
    args = p.parse_args()
    if args.looks and not args.takeover:
        p.error("--looks is about our second Linux")
    os.umask(0o077)
    args.folder.mkdir(parents=True)
    with died.searched_after(args.folder), ExitStack() as stack:
        found = run(args, stack)
    print(words(found))
    return 0 if as_it_should_be(found) else 1


if __name__ == "__main__":
    raise SystemExit(main())
