"""Server 3 of the cluster dies in another way than by a panic on order, with four machines on it and four on server 2.

  reset      the computer under it presses reset
  hang       one of its processors stands still with its interrupts off, and Linux' own watchdog has to find it
  off        the computer under it switches it off in an instant, and on again after 45 seconds, when virtax has given it up

And through a fault that die.c plants, or this file:

  interrupt  a wrong write in an interrupt
  program    a wrong write in a program's call to the kernel. Ubuntu's Linux ends only that program then and runs on, so with
             virtax alone the server does not die. Our installer has it end the whole Linux (raise/install/panic.conf)
  receive    a wrong write while Linux empties a network card, with a packet from outside in its hands
  memory     a program uses up all memory, on a server that is set to panic then (vm.panic_on_oom, which Ubuntu leaves off)
  stack      a function in the kernel that calls itself, until its stack is full
  triple     a processor that has no place for its exceptions any more: it gives up, and the computer starts again
  hardware   the processor reports an error of its own that nobody can repair. QEMU makes that, and no module is in it
  firmware   the server's firmware reports an error that it calls fatal. QEMU has no such firmware for these servers, so die.c
             ends Linux with the words of the driver for it (drivers/acpi/apei/ghes.c)
  nmi        an interrupt from outside, as a person can send it through a server's own controller, on a server that is set to
             panic then (kernel.unknown_nmi_panic, which Ubuntu leaves off)

Two are only there with our build. They are about the time in which no second Linux waits:

  swap       raise arm puts one second Linux in the place of another, and the server dies between the two
  twice      it dies as by interrupt, its machines go on in the second Linux, and that one dies too

In these a server starts again by itself 10 s after its Linux has ended (kernel.panic), with our build and without. Ubuntu
leaves that at 0, and then the server stands still until somebody presses reset.

A server that nobody hears of within 90 seconds gets a reset, as a person would do it, and that is written down. Not
later: the program in each machine ends a connection on which nobody asked for 150 seconds (work.py).

With --looks our build has to look at what ended Linux. After hardware and firmware the state of a machine may be damaged, so
none goes on. An nmi can be a person's order or an error of the hardware, so they go on, and a person is told to look at the
hardware. After every other way it says nothing of this. Both have to stand on the console, and in `raise status` later. The
build de53afe1b does not look, and its rounds are played without this word.

With --stray-nmi the hang meets a Linux that panics on an NMI that it does not know, as server.sh sets it up for its own
tests. Ubuntu does not do that.

A caller asks each machine on new connections all the time, and asks on its two old ones when all is over. What we promise
for each way is in docs/LIMITS.md, and WAYS says it once more for the check: a machine goes on, or it starts again from
its disk. What is written down is what was seen, also when it is something else.

  died.py <way> <folder> [--takeover [--looks]] [--stray-nmi]     run by three.sh"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
import traceback

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "qemu")]
from cluster import DESK, GIVEN_UP, MACHINES, SERVERS, Machine, control_plane, gateways, ready, stop_all, through, up_for, wait_for
from disks import search
from disks_judge import searched
from faults import boot
from run import locked_server
from stock import KEY
from virtax import Rig, session, startup
from witness import clock, save

HIT, SERVER = Rig(62), 3
PATIENCE = 90  # s without a sign of life, then somebody presses reset
SEC = 10**9
# Does a machine of the dead server go on, with a second Linux of ours there? Without one it never does.
WAYS = dict(reset=False, hang=True, off=False, interrupt=True, program=True, receive=True, memory=True, stack=True,
            triple=False, hardware=True, firmware=True, nmi=True, swap=False, twice=False)
ONLY_OURS = ("swap", "twice")
HUNG = re.compile(b"detected hard LOCKUP")
WRONG = b"BUG: kernel NULL pointer dereference"
# What Linux itself writes on its console when it dies of the planted fault, and of no other. A triple fault leaves no word.
SAYS = dict(interrupt=re.compile(WRONG + b".*<IRQ>.*sysvec_irq_work", re.DOTALL),
            program=re.compile(WRONG + b"(?:(?!<IRQ>).)*do_init_module", re.DOTALL),
            receive=re.compile(WRONG + b".*net_rx_action", re.DOTALL),
            memory=re.compile(b"Kernel panic - not syncing: Out of memory: system-wide panic_on_oom is enabled"),
            stack=re.compile(b"stack guard page was hit"), triple=None,
            hardware=re.compile(b"Kernel panic - not syncing: Fatal local machine check"),
            firmware=re.compile(b"Kernel panic - not syncing: GHES: Fatal hardware error"),
            nmi=re.compile(b"Kernel panic - not syncing: NMI: Not continuing"),
            swap=re.compile(b"Kernel panic - not syncing: planted by a test: swap, no second Linux is loaded"),
            twice=re.compile(b"Kernel panic - not syncing: sysrq triggered crash"))
# What our second Linux says when it lets no machine go on, or when it does not know what ended the first one. And the whole of
# it after each way: after the others there is neither.
REFUSAL = re.compile(r"^raise-first: NOT GOING ON: (.+)$", re.MULTILINE)
REFUSED = {way: f"an error of the hardware ended the dead Linux ({how})"
           for way, how in dict(hardware="machine check", firmware="GHES: Fatal hardware error").items()}
UNCLEAR = re.compile(r"^raise-first: (what ended the dead Linux is not known: .+)$", re.MULTILINE)
NOT_KNOWN = dict(nmi="what ended the dead Linux is not known: "
                     "it ended for an NMI, which can be a person's order or an error of the hardware")
FIRST = 45  # s for the first of two crashes, until each machine has answered after it. Else the old connections get too old.
SWITCHES = ("kernel.panic", "kernel.panic_on_oops", "kernel.unknown_nmi_panic", "vm.panic_on_oom")
FILL = "held = []\nwhile True: held.append(b'1' * (16 << 20))"
# Processor 1, its bank 1. Of the status: valid, not repaired, reported, and the state of the processor is damaged. Then: an
# exception is on its way, and where the program was is known.
ERROR = "mce 1 1 0xb200000000000000 0x7 0x0 0x0"
HANG = """#include <linux/module.h>
#include <linux/irqflags.h>
static int __init hang(void) { local_irq_disable(); for (;;) cpu_relax(); return 0; }
module_init(hang);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("One processor stands still");
"""


def folder_of(number):
    return Path(os.environ["AYW_STATE"]).absolute() / f"ayw{os.environ['AYW_NET']}-{number}"


def folder_of_the_server():
    return folder_of(HIT.number)


@contextmanager
def searched_after(root):
    """When all is taken down, all files of this run are searched for the keys of its servers. key-scan.json has what came out, and only
    "checked" lets anybody else see the folder. With any other word the program ends with KEY, however the run itself ended."""
    broke = None
    with Rig(DESK).keys(folder_of(DESK)) as keys:
        try:
            yield
        except BaseException as error:
            broke = error
            raise
        finally:
            search([*keys, *(folder_of(n) / "ssh_host_ed25519_key" for n in SERVERS)], root)
            if (said := searched(root)) != "checked":
                if broke:
                    traceback.print_exception(broke)
                print(f"{root}: the search for keys of these servers says {said}. Keep this folder private.", flush=True)
                raise SystemExit(KEY)


def looked(after, status):
    """What our second Linux said of the end of the first one, and which of that `raise status` tells a person later."""
    said = dict(refused=REFUSAL.findall(after), unclear=UNCLEAR.findall(after))
    return dict(said, told=[why for whys in said.values() for why in whys if why in status])


def of_the_end(way):
    """The same, as it has to be."""
    said = dict(refused=[REFUSED[way]] if way in REFUSED else [], unclear=[NOT_KNOWN[way]] if way in NOT_KNOWN else [])
    return dict(said, told=said["refused"] + said["unclear"])


def status_of_the_server(root):
    """What `raise status` says there after all is over. Its exit code says whether the server is protected, which it is not."""
    text = HIT.call("ssh", "/usr/lib/raise/raise status 2>&1; true", timeout=60)
    (root / "raise-status.txt").write_text(text)
    # Its own line of each wake, with the microseconds that the look at the end of the first Linux took.
    (root / "wakes.jsonl").write_text(HIT.call("ssh", "cat /keep/raise/wakes.jsonl 2> /dev/null; true", timeout=60))
    return text


def expected(way, takeover, looks=False):
    """What becomes of the server: a second Linux goes on with the machines, it starts again as a computer does, or it lives."""
    if way == "program" and not takeover:
        return "lives"
    return "second" if takeover and WAYS[way] and not (looks and way in REFUSED) else "again"


def qmp(command, arguments=None):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(10)
        s.connect(str(folder_of_the_server() / "qmp"))
        f = s.makefile("rw")
        f.readline()
        for order in ({"execute": "qmp_capabilities"}, {"execute": command, "arguments": arguments or {}}):
            f.write(json.dumps(order) + "\n")
            f.flush()
            while "return" not in (said := json.loads(f.readline() or '{"error": "it ended"}')):
                if "error" in said:
                    raise RuntimeError(said["error"])
        return said["return"]


def reset():
    qmp("system_reset")


def make_module(call, name, source):
    """On the server itself, in /root/<name>."""
    call("ssh", f"""set -e; mkdir -p {name}; cd {name}
cat > {name}.c <<'C'
{source}
C
echo 'obj-m := {name}.o' > Makefile
make -s -C /lib/modules/$(uname -r)/build M=$PWD modules > make.txt 2>&1 || {{ cat make.txt; exit 1; }}""", timeout=180)


def at_an_unknown_nmi(call, panics):
    """These servers end their Linux on an NMI from outside (server.sh), which Ubuntu does not. This Linux and the next one
    get what Ubuntu has, unless it is about that."""
    call("ssh", f"echo kernel.unknown_nmi_panic={panics:d} > /etc/sysctl.d/99-z-of-this-round.conf; "
         f"sysctl -q --system; test $(sysctl -n kernel.unknown_nmi_panic) = {panics:d}", timeout=20)


def ready_to_hang(call, stray_nmi=False):
    """The watchdog that sees such a hang is on where Linux runs on a real computer. In a virtual one Linux leaves it off by
    default, so it is switched on here."""
    make_module(call, "hang", HANG)
    at_an_unknown_nmi(call, stray_nmi)
    if call("ssh", "cd /proc/sys/kernel; echo 1 > nmi_watchdog; cat nmi_watchdog", timeout=10).strip() != "1":
        raise RuntimeError("this server has no watchdog that sees it")


def hang():
    """Loading it never comes back, and neither does the connection that it was asked over: nobody waits for that one."""
    return subprocess.Popen(
        ["timeout", "60", HERE.parent / "qemu/server.sh", "ssh", str(HIT.number), "timeout 3 insmod /root/hang/hang.ko"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ready_to_die(call, way):
    """Gives back the switches that decide what this server's Linux does when the fault comes."""
    if way not in ("memory", "hardware", "nmi"):
        make_module(call, "die", (HERE / "die.c").read_text())
    at_an_unknown_nmi(call, way == "nmi")
    call("ssh", "sysctl -qw kernel.panic=10" + (" vm.panic_on_oom=1" if way == "memory" else ""), timeout=10)
    said = call("ssh", "sysctl -n " + " ".join(SWITCHES), timeout=10).split()
    return dict(zip(SWITCHES, map(int, said), strict=True))


def die(way, call):
    """Plants the fault. The server says so on its console before, in the words of die.c."""
    order = f"timeout 3 insmod /root/die/die.ko way={way}"
    if way == "swap":
        order += " && exec /usr/lib/raise/raise arm"
    if way == "twice":
        # This Linux is the second one. It must be so that no other one waits behind it, or this is another test.
        call("ssh", "sysctl -qw kernel.panic=10; test $(cat /sys/kernel/kexec_crash_loaded) = 0", timeout=10)
        order = f"echo '<0>die: planted by a test: {way}' > /dev/kmsg; sleep .2; echo c > /proc/sysrq-trigger"
    if way in ("memory", "hardware", "nmi"):
        call("ssh", f"echo '<0>die: planted by a test: {way}' > /dev/kmsg", timeout=10)
        order = f'exec python3 -I -c "{FILL}"'
    if way == "hardware":
        if said := qmp("human-monitor-command", {"command-line": ERROR}):
            raise RuntimeError(f"QEMU does not make such an error: {said}")
        return None
    if way == "nmi":
        qmp("inject-nmi")
        return None
    # Nobody waits for this connection either.
    return subprocess.Popen(["timeout", "60", HERE.parent / "qemu/server.sh", "ssh", str(HIT.number), order],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def alarm(begun, wait=wait_for, words=HUNG):
    """When Linux said on its console that a processor hangs, or that it dies of the planted fault, however it goes on after
    that."""
    def said():
        with (folder_of_the_server() / "console.txt").open("rb") as f:
            f.seek(begun)
            return bool(words.search(f.read()))
    return wait(said, time.monotonic() + PATIENCE)[0]


def both_words(begun):
    """What the server's Linux wrote on its console from then on, and all that the next one wrote after it."""
    with (folder_of_the_server() / "console.txt").open("rb") as f:
        f.seek(begun)
        text = f.read().replace(b"\0", b"").replace(b"\r", b"").decode(errors="replace")
    last, *after = re.split(r"^(?=.*\bLinux version \d)", text, maxsplit=1, flags=re.MULTILINE)
    return last, "".join(after)


def of_the_fault(way, text):
    """Does the console show that it was planted, and does Linux name it there?"""
    return f"die: planted by a test: {way}" in text, bool(SAYS[way] and SAYS[way].search(text.encode()))


def off():
    up = [HERE.parent / "qemu/server.sh", "up", str(HIT.number), *(folder_of_the_server() / "options").read_text().split()]
    try:
        qmp("quit")
    except (OSError, ValueError, RuntimeError):
        pass  # It can be gone before it has answered.
    time.sleep(45)
    subprocess.Popen(up, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)


class Event:
    """What cluster.through() wants to know of it."""

    def __init__(self, machines):
        self.beside, self.asked, self.back = threading.Barrier(machines + 1), None, None

    def past(self):
        """Virtax would have given the server up, and the server has been there again for a while."""
        return (self.asked is not None and self.back is not None
                and clock() > max(self.asked + GIVEN_UP * SEC, self.back + 15 * SEC))


@contextmanager
def dying(event):
    """The callers ask until they hear that the server is back. They hear it also when something goes wrong here, or they
    would ask without end, and so would this program."""
    event.asked = clock()
    try:
        yield
    finally:
        event.back = event.back or clock()


def came_back(before, wait=wait_for):
    """When the server was there as another Linux, and when somebody had to press reset for that."""
    there, _ = wait(lambda: boot(HIT) != before, time.monotonic() + PATIENCE)
    if there:
        return there, None
    pressed = clock()
    print(f"server {SERVER} gave no sign of life for {PATIENCE} seconds and gets a reset by hand", flush=True)
    reset()
    return wait(lambda: boot(HIT) != before, time.monotonic() + 180)[0], pressed


def answers(root, i, since):
    """From which of its starts a machine answered last, if it did after that time."""
    looks = [json.loads(line) for line in (root / f"{i}.jsonl").read_text().splitlines()]
    return next((r["boot"] for r in reversed(looks) if r["boot"] and r["at_ns"] > since), None)


def first_of_two(root, before, mine, call, wait=wait_for):
    """The crash that our second Linux goes on from. The second one is about nothing if a machine is not there before it, so
    a run in which one is missing breaks off here. Mine: the start of each machine on this server, by its number."""
    asked, begun = clock(), (folder_of_the_server() / "console.txt").stat().st_size
    end = time.monotonic() + FIRST
    die("interrupt", call)
    there, _ = wait(lambda: boot(HIT) != before and HIT.second(), end)
    every, _ = wait(lambda: there and all(answers(root, i, there) == start for i, start in mine.items()), end)
    text, _ = both_words(begun)
    (root / "first-words.txt").write_text(text)
    planted, named = of_the_fault("interrupt", text)
    if not (every and planted and named):
        raise RuntimeError(f"the first of the two crashes did not end as it should: second Linux {bool(there)}, "
                           f"its machines went on {bool(every)}, planted {planted}, named {named}")
    return dict(login_s=round((there - asked) / SEC, 1), answered_s=round((every - asked) / SEC, 1))


def made_for(takeover):
    """The eight machines. Each asks virtax for its version, and which one is right depends on whose build it is."""
    rigs = [Machine(i) for i in range(MACHINES)]
    for rig in rigs:
        rig.takeover = takeover
    return rigs


def seen(root, rig, i, w, asked, result):
    """What became of one machine, from what its caller wrote down."""
    looks = [json.loads(line) for line in (root / f"{i}.jsonl").read_text().splitlines()]
    good = [r for r in looks if r["boot"] and r["at_ns"] > asked]
    # The longest time from one good answer to the end of the next one.
    ends = [asked] + [r["at_ns"] + r["took_ms"] * 1_000_000 for r in good]
    starts = [w.identity["boot"]]
    for r in good:
        if r["boot"] != starts[-1]:
            starts.append(r["boot"])
    last = rig.state(after=True)
    return dict(machine=i, on=rig.worker, then_on=last.get("on"), phase=last["phase"],
                went_on=result["verdict"] == "PASS" and len(starts) == 1, starts=len(starts),
                old_connections=result["reason"], marker=looks[-1].get("disk") == w.before["disk"],
                silent_s=round(max(b - a for a, b in zip(ends, ends[1:])) / SEC, 1) if good else None)


def run(args, stack):
    root = args.folder
    if args.way != "off":  # server.sh starts it anew, and does not while somebody holds it.
        for n in (*SERVERS, DESK):
            stack.enter_context(locked_server(Rig(n)))
    switches, lives = None, expected(args.way, args.takeover) == "lives"
    if args.way == "hang":
        ready_to_hang(HIT.call, args.stray_nmi)
    elif args.way in SAYS:
        switches = ready_to_die(HIT.call, args.way)
    rigs = made_for(args.takeover)
    owners = [stack.enter_context(session(f"{root.name}-{i + 1}")) for i in range(MACHINES)]
    pool = stack.enter_context(ThreadPoolExecutor(MACHINES))
    stack.callback(stop_all, rigs, pool)
    gateways()
    with startup(), ThreadPoolExecutor(4) as some:
        list(some.map(lambda rig, owner: rig.create(owner), rigs, owners))
    print("eight machines run", flush=True)
    up_for(args.crash_at)
    args.only, args.normal = SERVER, None
    ready(root, args)
    control_plane(root, "before")
    event, before = Event(MACHINES), boot(HIT)
    witnesses = [through(rig, rig.witness(root / str(i), ("guest", "caller")[i % 2]), event, root / f"{i}.jsonl")
                 for i, rig in enumerate(rigs)]
    for w in witnesses:
        stack.callback(w.close)
        w.mark("boundary", {"case": args.way})
    asks = [pool.submit(w.check) for w in witnesses]
    event.beside.wait(timeout=120)
    begun, heard = (folder_of_the_server() / "console.txt").stat().st_size, None
    its_words = HUNG if args.way == "hang" else SAYS.get(args.way)
    first = None
    with dying(event):
        print(f"now server {SERVER}: {args.way}", flush=True)
        if args.way == "twice":
            first = first_of_two(root, before, {i: w.identity["boot"] for i, (rig, w) in enumerate(zip(rigs, witnesses))
                                                if rig.worker == f"worker-{SERVER}"}, HIT.call)
            begun, before, event.asked = (folder_of_the_server() / "console.txt").stat().st_size, boot(HIT), clock()
        {"reset": reset, "hang": hang, "off": off}.get(args.way, lambda: die(args.way, HIT.call))()
        if its_words:
            heard = stack.enter_context(ThreadPoolExecutor(1)).submit(alarm, begun, words=its_words)
        if lives:
            heard.result()
        there, pressed = (None, None) if lives else came_back(before)
        # ignored: the word it says is looked at, whatever the exit code
        works, _ = wait_for(lambda: HIT.call("ssh", "systemctl is-active virtax-worker || true",
                                             timeout=6).strip() == "active", time.monotonic() + 120)
        second = bool(HIT.second()) if there or lives else None
        event.back = works
    results = [ask.result() for ask in asks]
    heard = heard and heard.result()
    control_plane(root, "after", seconds=120)
    rows = [seen(root, rig, i, w, event.asked, said) for i, (rig, w, said) in enumerate(zip(rigs, witnesses, results))]
    control = [json.loads(line) for line in (root / "control.jsonl").read_text().splitlines()]
    heard = heard and round((heard - event.asked) / SEC, 1)
    more = dict(alarm_s=heard)
    if args.way in SAYS:
        text, after = both_words(begun)
        (root / "last-words.txt").write_text(text)
        (root / "next-words.txt").write_text(after)
        planted, named = of_the_fault(args.way, text)
        more = dict(said_s=heard, switches=switches, lived=boot(HIT) == before, planted=planted, named=named,
                    **(dict(first=first) if first else {}), **(dict(looks=looked(after, status_of_the_server(root))) if args.looks else {}))
    found = dict(way=args.way, takeover=args.takeover, stray_nmi=args.stray_nmi, asked_ns=event.asked, second_linux=second, load=os.getloadavg()[0],
                 reset_by_hand_s=pressed and round((pressed - event.asked) / SEC, 1), **more,
                 login_s=there and round((there - event.asked) / SEC, 1),
                 worker_s=works and round((works - event.asked) / SEC, 1),
                 leader=[row["said"]["ctl-1"] and row["said"]["ctl-1"]["leader"] for row in control],
                 guests=[row["guests"] for row in control], machines=rows)
    save(root / "way.json", found, "x")
    return found


def as_promised(found):
    """Is it what docs/LIMITS.md says? A machine of the other server never stops, and nothing runs twice."""
    way, looks = found["way"], found.get("looks")
    becomes = expected(way, found["takeover"], looks is not None)
    goes_on = becomes != "again"
    mine = [m for m in found["machines"] if m["on"] == "worker-3"]
    if found["takeover"] and found.get("reset_by_hand_s"):
        return False
    # Another reason would have stopped the machines as well, and then nothing shows what this one does.
    if looks is not None and looks != of_the_end(way):
        return False
    if way in SAYS:
        # On a full stack Linux puts its words off, and with a second Linux nothing prints them any more.
        silent = SAYS[way] is None or way == "stack" and becomes == "second"
        if not found["planted"] or not (found["named"] or silent) or found["lived"] != (becomes == "lives"):
            return False
        if (way == "twice") != bool(found.get("first")) or not all(m["marker"] for m in found["machines"]):
            return False
    return (all(m["went_on"] and m["starts"] == 1 for m in found["machines"] if m["on"] != "worker-3")
            and all(m["went_on"] == goes_on and m["phase"] == "running" for m in mine)
            and bool(found["second_linux"]) == (becomes == "second")
            and None not in found["leader"] and sum(found["guests"][1].values()) == len(found["machines"]))


def of_what_it_said(looks):
    said = [*("our second Linux let no machine go on: " + why for why in looks["refused"]), *looks["unclear"]]
    if not said:
        return "Our second Linux saw no error of the hardware in the end of the first one"
    return "; ".join(said) + ("" if len(looks["told"]) == len(said) else ". `raise status` does NOT say all of that")


def words(found):
    lines = [f"{found['way']} of server {SERVER}, " + ("with" if found["takeover"] else "without") + " a second Linux of ours: "
             + ("that one came up" if found["second_linux"] else "its Linux ran on" if found.get("lived") else
                "the server started again as a computer does")
             + (f" after Linux' alarm at {found['alarm_s']} s" if found.get("alarm_s") else "")
             + (f" after Linux' words of the fault at {found['said_s']} s" if found.get("said_s") is not None else "")
             + (f" after a reset by hand at {found['reset_by_hand_s']} s" if found.get("reset_by_hand_s") else "")
             + ("" if found.get("lived") else
                f", login after {found['login_s']} s, virtax's worker after {found['worker_s']} s") + f", load {found['load']:.0f}"]
    if first := found.get("first"):
        lines[0] += (f". Before that it had died as by interrupt: login after {first['login_s']} s, and each of its machines had "
                     f"answered and gone on after {first['answered_s']} s")
    if (looks := found.get("looks")) is not None:
        lines[0] += ". " + of_what_it_said(looks)
    if not found.get("planted", True):
        lines[0] += ". Its console does not show the planted fault"
    for m in found["machines"]:
        lines.append(f"machine {m['machine']} on {m['on']}, then on {m['then_on']}: "
                     + ("went on" if m["went_on"] else f"started again ({m['old_connections']})" if m["starts"] > 1 else
                        f"did not start again, but its old connections ended ({m['old_connections']})")
                     + f"; no answer for at most {m['silent_s']} s; marker on its disk {m['marker']}")
    lines.append(("as " if as_promised(found) else "NOT as ") + ("expected" if found["way"] in SAYS else "docs/LIMITS.md says"))
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("way", choices=sorted(WAYS))
    p.add_argument("folder", type=Path)
    p.add_argument("--takeover", action="store_true")
    p.add_argument("--looks", action="store_true")
    p.add_argument("--stray-nmi", action="store_true")
    p.add_argument("--crash-at", type=float, default=90, help="not before the servers are up for so many seconds")
    args = p.parse_args()
    if args.way in ONLY_OURS and not args.takeover:
        p.error(f"{args.way} is about our second Linux, so it needs our release")
    if args.looks and not (args.takeover and args.way in SAYS):
        p.error(f"--looks is about our second Linux after {', '.join(SAYS)}")
    os.umask(0o077)
    args.folder.mkdir(parents=True)
    with searched_after(args.folder), ExitStack() as stack:
        found = run(args, stack)
    print(words(found))
    return 0 if as_promised(found) else 1


if __name__ == "__main__":
    raise SystemExit(main())
