#!/usr/bin/env python3
"""Does count.py see what is wrong? It gets a round that is right, and the same one with one thing changed each time."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
STOP, PAUSE = 100, 2000  # The number of the last line before the crash, and the pause in ms.
STEP = 25  # Ms between two lines; a case widens it to reach a standstill of some seconds before the crash.
DATE = 1_798_000_000_000_000_000
PANIC = (
    "[   27.8] sysrq: Trigger a crash\n"
    "[   27.8] Kernel panic - not syncing: sysrq triggered crash\n"
    "[   27.9] Call Trace:\n"
    "[    0.0] No irq handler for 0.35\n"
)
INTERRUPTED = PANIC.replace("sysrq: Trigger a crash", "Uhhuh. NMI received for unknown reason 30 on CPU 0.").replace(
    "sysrq triggered crash", "NMI: Not continuing")
LISTS = ("work", "tick", "late", "struck", "ran")


def line(number, processors):
    """What the machine says at its line of this number; there are 25 ms between two of them, and once the pause."""
    up = STEP * number + (PAUSE if number > STOP else 0)
    said = {
        "me": "2ba4", "clock": "tsc", "used": 2500 * number, "stat": number // 4, "disk": number, "got": number - 1,
        "bad_registers": 0, "bad_rights": 0, "bad_traps": 0, "bad_blocks": 0, "bad_words": 0, "bad_alarms": 0,
        "alarms": number // 2, "due": 1_000_000, "rang": 1_100_000,
        "work": [number] * processors, "tick": [5 * number] * processors, "late": [40] * processors,
        "struck": [9 * number] * processors, "ran": [2000 * number] * processors,
        "date": DATE + up * 1_000_000, "up": up * 1_000_000, "own": up * 1_000_000,
    }
    if number > STOP + 1:
        said |= {"due": (25 * STOP + 20) * 1_000_000, "rang": (25 * STOP + PAUSE + 26) * 1_000_000}
    return said


def words(said):
    return " ".join(f"{name}={','.join(map(str, value)) if name in LISTS else value}" for name, value in said.items())


class Case:
    """A right round. `change` gets each line of the machine and may change it, or give None to leave it out."""

    def __init__(self, processors=1):
        self.processors = processors
        self.about = {"kind": f"{processors}-quiet", "processors": processors, "crash": 1, "boot": "b1",
                      "notifiers": "N", "kept": f"0x1 {processors}", "faults": 0}
        self.files = {
            "arm.txt": "2 machines can be kept\n",
            "wake.jsonl": json.dumps({"boot": "b1", "went_on": True, "reasons": []}) + "\n",
            "vectors.txt": "0.35 60 nvme0q1\n1.35 61 virtio0-input.0\n",
            "tap.txt": "02:00:00:00:00:91\n",
        }
        self.second = ["round: kernel <0> No irq handler for 0.35"]
        self.panic = PANIC
        self.after = ""
        self.never = None  # What the judge must not say.
        self.stopped = 1250  # So many ms before the second Linux says so. It goes on with the machine 677 ms after that.
        self.step = STEP  # A case widens this to make a standstill of some seconds before the crash.
        self.runs = 12684  # When it says that the machine still runs, or None.
        self.stop = {"me": "2ba4", "sent": STOP, "got": STOP - 1, "lines": STOP // 10, "disk": STOP,
                     "work": [STOP] * processors, "tick": [5 * STOP] * processors, "holds": [0] * processors}
        self.heard = lambda said, number: said
        self.shown = lambda said, number: said
        self.late = 0  # The last line before the crash comes so many ms late.
        self.odd = None  # What the machine without a Linux says, before the crash and after it.

    def judged(self, folder):
        global STEP
        STEP = self.step
        try:
            return self._judged(folder)
        finally:
            STEP = 25

    def _judged(self, folder):
        far, before, after = ["1 called"], [], []
        for number in range(1, 571):
            came = line(number, self.processors)["date"] + 1_000_000 + (self.late * 1_000_000 if number == STOP else 0)
            said = self.heard(line(number, self.processors), number)
            if said:
                far.append(f"{came} n={number} {words(said)}")
            if number % 10 == 0:
                said = self.shown(line(number, self.processors), number)
                if said:
                    (before if number <= STOP else after).append(f"guest: line={number // 10} {words(said)}")
        console = "\n".join(before) + "\n" + self.panic
        if self.stop:
            exits = [[0, 0, 1]] * self.processors
            console += f"raise-first: all 4 processors of the dead Linux stopped, {self.stopped} ms ago; processor 1 had crashed\n"
            console += f"round: stop {json.dumps(self.stop)}\nround: exits {exits}\nround:   677 ms went on\n"
        runs = f"round: {self.runs} ms still runs\n" if self.runs else ""
        console += "\n".join(after) + "\n" + runs + "\n".join(self.second) + "\n" + self.after
        if self.odd:
            self.files["start.txt"] = "\n".join(self.odd[0]) + "\n"
            second = self.second if self.about and self.about["kind"].endswith("-unlisted") else [
                "round: exits [[96, false, true]]", "round:   677 ms went on"]
            console = (f"{self.panic}raise-first: all 4 processors of the dead Linux stopped, {self.stopped} ms ago\n"
                       + "\n".join([*second, *self.odd[1]]) + f"\n{runs}")
        if self.about and self.about["kind"].endswith("-installed"):
            console = f"{self.panic}raise-first: all 4 processors of the dead Linux stopped, {self.stopped} ms ago\n"
            for name, turns, said in zip(("before.txt", "after.txt"), (range(64, 257, 64), range(640, 1089, 64)), self.odd):
                # Heard from the middle of a line on, and to the middle of one.
                piece = [line.replace("odd: ", "odd: again: ", 1) for line in said if not line.startswith("odd: turn=")]
                wrong = sum("WRONG" in line for line in said)
                whole = [line for turn in turns for line in [*piece, f"odd: turn={turn} right={turn - bool(wrong)} wrong={wrong}"]]
                self.files[name] = "\n".join(["ain: holds r", *whole, "odd: again: hol"])
        for name, text in (self.files | {"round.json": json.dumps(self.about), "far.txt": "\n".join(far) + "\n",
                                         "console.txt": console}).items():
            if name == "far.txt" and self.odd:
                continue
            if name != "round.json" or self.about:
                (folder / name).write_text(text)
        count = [sys.executable, "-I", str(HERE / "count.py"), str(folder)]
        done = subprocess.run(count, capture_output=True, text=True)
        said = done.stdout + done.stderr
        return done.returncode, f"{self.never!r} was said\n{said}" if self.never and self.never in said else said


def frozen(name, at=None):
    """From the crash on, this number stands where it stood."""
    def change(said, number):
        if number > STOP:
            was = line(STOP, len(said["work"]))[name]
            said[name] = was if at is None else [was[i] if i == at else value for i, value in enumerate(said[name])]
        return said
    return change


def shifted(names, ms):
    """From the crash on, these clocks are that much ahead."""
    def change(said, number):
        for name in names if number > STOP else ():
            said[name] += ms * 1_000_000
        return said
    return change


def deaf(first, last):
    """In these lines the machine hears nothing: the caller sends again what was lost, and each time waits twice as long."""
    def change(said, number):
        if first <= number < last:
            said["got"] = first - 1
        return said
    return change


def stalled(name, at, *stalls):
    """From this line on, this number of that processor stands for so many lines."""
    def change(said, number):
        for first, lines in stalls:
            if first <= number < first + lines:
                said[name][at] = line(first - 1, len(said[name]))[name][at]
        return said
    return change


def put(name, value):
    return lambda said, number: said | ({name: value} if number > STOP + 1 else {})


CASES = []


def case(name, code, words, processors=1):
    def add(change):
        CASES.append((name, code, words, processors, change))
    return add


def wrong(name, words, processors=1, **given):
    """A case that only sets fields of the round."""
    CASES.append((name, 1, words, processors, lambda this: vars(this).update(given)))


wrong("the program of a processor", "program of processor 1 stands still", 2, heard=frozen("work", 1))
wrong("the timer of a processor", "timer of processor 1 stands still", 2, heard=frozen("tick", 1))
wrong("the timer as the kernel counts it", "timer of processor 1, as its kernel", 2, heard=frozen("struck", 1))
wrong("the disk", "the disk stands still", heard=frozen("disk"))
wrong("what the machine hears", "what the machine hears stands still", heard=frozen("got"))
# The pause is 2 s, and 40 lines are one second.
wrong("what the machine hears, for longer than the caller waits", "what the machine hears stood still for 3.6 s",
      heard=deaf(STOP, STOP + 146))
wrong("what the machine hears, later", "what the machine hears stood still for 2.0 s", heard=deaf(300, 381))
# A program may stand still for 1.5 s, or for as long as it did in the same round before the crash.
wrong("a program that stood for longer than before", "program of processor 1 stood still for 1.6 s after the comeback, cause open",
      2, heard=stalled("work", 1, (20, 36), (300, 64)))
wrong("a program that stood for longer than before, though that was long", "program of processor 1 stood still for 1.8 s", 2,
      heard=stalled("work", 1, (20, 68), (300, 72)))
wrong("a program that stood, and before the crash another one", "program of processor 1 stood still for 1.6 s", 2,
      heard=lambda said, number: stalled("work", 0, (20, 68))(stalled("work", 1, (300, 64))(said, number), number))
wrong("a program that had not begun for long", "program of processor 1 stood still for 1.6 s", 2,
      heard=stalled("work", 1, (1, 68), (300, 64)))
wrong("a timer that stood for as long as before", "timer of processor 1 stood still for 1.6 s", 2,
      heard=stalled("tick", 1, (20, 68), (300, 64)))
wrong("the console", "the console says nothing", shown=lambda said, number: said if number <= STOP + 10 else None)
wrong("the connection", "connection says nothing", heard=lambda said, number: said if number <= STOP + 1 else None)
wrong("a line that is missing", "not one after the other", heard=lambda said, number: said if number != 300 else None)
wrong("another machine", "another machine answers", heard=put("me", "77"))
wrong("a register", "registers: 1 wrong", heard=put("bad_registers", 1))
wrong("a block", "blocks: 2 wrong", heard=put("bad_blocks", 2))
wrong("an alarm that rang twice", "alarms: 1 wrong", heard=put("bad_alarms", 1))
wrong("an alarm that rang late", "rang 900.0 ms after", heard=put("rang", (25 * (STOP + 2) + PAUSE + 900) * 1_000_000))
wrong("an alarm that the machine had lost before", "for 2.5 s before the crash", heard=put("due", 5_000_000))
wrong("alarms that stopped", "no alarm of the machine rang", heard=frozen("alarms"))
wrong("a time that stood still", "date is -2000.0 ms off", heard=shifted(["date", "up", "own"], -PAUSE))
wrong("a date alone", "date is 40.0 ms off", heard=shifted(["date"], 40))
wrong("an uptime alone", "uptime is -3.0 ms off", heard=shifted(["up"], -3))
wrong("another clock", "clock was kvm-clock and tsc and not tsc", heard=put("clock", "kvm-clock"))
wrong("programs that were charged", "all programs: charged 2", heard=lambda said, number: said | (
    {"used": said["used"] + 2_000_000} if number > STOP else {}))
wrong("programs that were charged, as /proc says it", "as /proc says it: charged 2", heard=lambda said, number: said | (
    {"stat": said["stat"] + 200} if number > STOP else {}))
wrong("one program that was charged", "the program of processor 1: charged 2", 2, heard=lambda said, number: said | (
    {"ran": [said["ran"][0], said["ran"][1] + 2_000_000]} if number > STOP else {}))
# 2050 ms lie between the last line before the crash and the first one after it, and in 1123 of them this machine ran.
def charged(ms):
    return {"stopped": 250, "heard": lambda said, number: said | ({"used": said["used"] + ms * 1000} if number > STOP else {})}


wrong("programs that were charged for more than the time in which they could run", "all programs: charged 1255", **charged(1250))
CASES.append(("programs of a machine that ran for long before it made a line", 0, "RIGHT", 1, lambda this: vars(this).update(charged(1000))))
wrong("a stall in the machine", "rcu: INFO", after="[   30.1] rcu: INFO: rcu_preempt detected stalls\n")
wrong("a second panic", "Kernel panic - not syncing: F", after="[    9.1] Kernel panic - not syncing: Fatal exception\n")
wrong("a fault before the crash", "general protection", panic="[   26.1] Oops: general protection fault\n" + PANIC)
wrong("an interrupt that no card explains", "for 0.36", second=["round: kernel <0> No irq handler for 0.36"])
wrong("a machine that was refused", "was not started again", stop=None)


RESTART = (
    "[   16.2] Kernel panic - not syncing: Attempted to kill init! exitcode=0x00000005\n"
    "INFO virtax_vmm::orders: the machine restarts itself machine=one\n"
)


def ends_at(last):
    """The machine makes no line behind this one."""
    return lambda said, number: said if number <= last else None


@case("a machine that started again", 1, "started again after the comeback: Kernel panic - not syncing: Attempted")
def _(this):
    this.heard = this.shown = ends_at(STOP + 6)
    this.after = RESTART
    this.never = "stands still"


@case("one that started again before it made a line", 1, "started again after the comeback: ")
def _(this):
    this.heard = this.shown = ends_at(STOP)
    this.after = "INFO virtax_vmm::orders: the machine restarts itself machine=one\n"


@case("a machine that stands still is not one that started again", 1, "the program of processor 0 stands still")
def _(this):
    this.heard = this.shown = frozen("work")
    this.never = "started again"


@case("a machine that fell silent at once while its monitor says that it runs", 1, "nothing came from the machine in the last")
def _(this):
    this.heard = this.shown = ends_at(STOP + 6)


@case("one that fell silent after eight seconds", 1, "nothing came from the machine in the last 3.9 s")
def _(this):
    this.heard = this.shown = ends_at(STOP + 320)


@case("one whose last line before the crash comes only after the comeback", 0, "RIGHT")
def _(this):
    this.late = PAUSE + 20


@case("a second Linux that gave up", 1, "did not go on")
def _(this):
    this.files["wake.jsonl"] = json.dumps({"went_on": False, "reasons": ["a card"]}) + "\n"


@case("a late interrupt of a card that was moved away", 1, "No irq handler for 0.35")
def _(this):
    this.about["kind"] = "1-quiet-moved"


@case("a crash path that was not ready", 2, "not made ready")
def _(this):
    this.files["arm.txt"] = "refused\n"


@case("a machine that the module does not list", 2, "listed '0x1 1'", 2)
def _(this):
    this.about["kept"] = "0x1 1"


@case("an alarm whose program had to wait for a processor when the server crashed", 0, "RIGHT")
def _(this):
    this.heard = put("due", (25 * STOP - 70) * 1_000_000)


@case("a crash while no alarm was set, and a later one that rang late", 2, "no alarm was waiting")
def _(this):
    due = (25 * 200 + PAUSE) * 1_000_000
    this.heard = lambda said, number: said | ({"due": due, "rang": due + 100_000_000} if number > 210 else {})


@case("a crash while no alarm was set, and an earlier one that rang late", 2, "no alarm was waiting")
def _(this):
    this.heard = lambda said, number: said | {"due": 1_000_000_000, "rang": 1_100_000_000}


@case("the same with a wrong register", 1, "registers: 1 wrong")
def _(this):
    this.heard = lambda said, number: said | {"due": 1_000_000_000, "rang": 1_100_000_000, "bad_registers": 1}


@case("a caller that sends again late", 0, "")
def _(this):
    this.heard = deaf(STOP, STOP + 120)


@case("one that may get more processors than it has", 0, "", 2)
def _(this):
    this.about["most"], this.about["kept"] = 4, "0x1 4"


@case("one of which only the processors that are on are listed", 2, "listed '0x1 2'", 2)
def _(this):
    this.about["most"] = 4


@case("a panic with notifiers", 2, "notifiers was Y")
def _(this):
    this.about["notifiers"] = "Y"


STANDS = 'planted: processor 2 has a machine\'s at "gone", kvm_apic_ack_interrupt+0x8b, for the 7th time'


@case("a processor that stood at an instruction of KVM", 0, '"at": "gone"')
def _(this):
    this.about["kind"] = "1-busy-at-gone"
    this.panic = PANIC.replace("sysrq triggered crash", STANDS)


@case("a processor that stood at another one than the round is about", 2, "no processor stood at 'marked'")
def _(this):
    this.about["kind"] = "1-busy-at-marked"
    this.panic = PANIC.replace("sysrq triggered crash", STANDS)


@case("a place where none came", 2, "no processor stood at 'gone'")
def _(this):
    this.about["kind"] = "1-busy-at-gone"
    this.panic = PANIC.replace("sysrq triggered crash", "planted: a machine's processor came to \"gone\" 0 times, not 7")


REFUSED = "round: FAILED refused: processor 1: the server's processor 3 stopped only when the copying had begun"
LATE = "planted: processor 3 gets no time"


def late(this, stopped, *said):
    this.about["kind"] = "2-busy-late"
    this.panic = PANIC.replace("sysrq triggered crash", LATE)
    this.second = ["raise-first: up", f"round: stopped {json.dumps(stopped)}", *said]


def away(this, why=REFUSED):
    """Refused, and nothing comes from the machine after the crash: not from its monitor, its console or its connection."""
    late(this, [[1, None, 900_000], [2, 0, 910_000], [3, 1, -1_500_000_000]], why)
    this.stop = this.runs = None
    this.heard = this.shown = lambda said, number: said if number <= STOP else None


@case("a machine that stays away because a processor stopped during the copying", 0, ": refused, as it has to be", 2)
def _(this):
    away(this)


@case("one that is refused, and whose monitor says that it was started", 1, "it was refused, and goes on: the monitor says so", 2)
def _(this):
    away(this)
    this.second.append("round:   677 ms went on")


@case("one that is refused, and still runs", 1, "it was refused, and goes on: the monitor says so", 2)
def _(this):
    away(this)
    this.runs = 12684


@case("one that is refused, and writes on its console", 1, "it was refused, and goes on: its console says so", 2)
def _(this):
    away(this)
    this.second.append(f"guest: line=11 {words(line(110, 2))}")


@case("one that is refused, and speaks over its connection", 1, "it was refused, and goes on: a line came 2025 ms after", 2)
def _(this):
    away(this)
    this.heard = lambda said, number: said


@case("one that goes on all the same", 1, "processor 3 of the server stopped only during the copying, and nothing says so", 2)
def _(this):
    late(this, [[1, None, 900_000], [2, 0, 910_000], [3, 1, -1_500_000_000]])


@case("one that stays away for another reason", 1, "nothing says so", 2)
def _(this):
    away(this, "round: FAILED refused: its state is encrypted")


@case("a round in which no processor was late", 2, "no processor of the machine stopped during the copying", 2)
def _(this):
    late(this, [[1, None, 900_000], [2, 0, 910_000], [3, 1, 920_000]])


@case("one in which the late processor had none of the machine's", 2, "no processor of the machine stopped", 2)
def _(this):
    late(this, [[1, None, 900_000], [2, 0, 910_000], [3, None, -1_500_000_000]])


@case("how long before the copying the last processor stopped", 0, "had stopped 512.3 to 512.3 us before", 2)
def _(this):
    this.second.append("round: stopped [[0, null, 700000], [2, 0, 512345], [3, 1, 600000]]")


@case("such a panic in a round that did not plant it", 1, "planted: processor 2")
def _(this):
    this.panic = PANIC.replace("sysrq triggered crash", STANDS)


@case("a control without what the module noted", 0, "the timer of processor 0", 1)
def _(this):
    this.about["kind"] = "CONTROL-notes-at-gone"
    this.panic = PANIC.replace("sysrq triggered crash", STANDS)
    this.second.append("round: planted by this test: Notes")
    this.heard = frozen("tick", 0)


def silent(this, stands, name="2ba4"):
    """No line comes through after the crash, and the second Linux says what the machine's memory has at the end."""
    this.heard = lambda said, number: said if number <= STOP + 1 else None
    end = this.stop | {"me": name, "disk": 9 * STOP, "got": STOP}
    end |= {what: [value if (what, at) in stands else 9 * value for at, value in enumerate(end[what])]
            for what in ("work", "tick")}
    this.second.append(f"round: end {json.dumps(end)}")


@case("a control of the notes that falls silent, with a timer that stands in the machine's memory", 0,
      f"nothing that was made after the crash; the timer of processor 0 stands still: {5 * STOP} at the stop, {5 * STOP}", 2)
def _(this):
    this.about["kind"] = "CONTROL-notes-at-gone-timer"
    this.panic = PANIC.replace("sysrq triggered crash", STANDS.replace('"gone"', '"gone-timer"'))
    this.second.append("round: planted by this test: Notes")
    silent(this, {("tick", 0)})


@case("a control of the notes that falls silent with timers that go on", 1, '"tick": [', 2)
def _(this):
    this.about["kind"] = "CONTROL-notes-at-gone-timer"
    this.panic = PANIC.replace("sysrq triggered crash", STANDS.replace('"gone"', '"gone-timer"'))
    this.second.append("round: planted by this test: Notes")
    this.never = "stands still"
    silent(this, set())


@case("a silent machine whose program stands in its memory", 1, "the program of processor 1 stands still", 2)
def _(this):
    silent(this, {("work", 1)})


@case("a silent machine, and the numbers of another one in its memory", 1, "nothing that was made after the crash", 2)
def _(this):
    this.never = "stands still"
    silent(this, {("work", 1)}, name="1")


@case("a second Linux that does not say when the dead one stopped", 2, "does not say when")
def _(this):
    this.stopped = ""


@case("a server that an interrupt from outside made panic", 0, "RIGHT")
def _(this):
    this.about["kind"], this.panic = "1-busy-nmi", INTERRUPTED


@case("a server that panicked by such an interrupt where none was planted", 1, "NMI: Not continuing")
def _(this):
    this.panic = INTERRUPTED


@case("a server that panicked by another cause before the planted interrupt", 1, "sysrq triggered crash")
def _(this):
    this.about["kind"] = "1-busy-nmi"


@case("a sick test server", 2, "died of the computer")
def _(this):
    this.about["faults"] = 3


@case("a round that is right", 0, '"open": 0, "inside": 1')
def _(this):
    pass


@case("a machine with KVM's clock that has another", 1, "clock was tsc and not kvm-clock")
def _(this):
    this.about["kind"] = "1-quiet-kvmclock"


@case("a machine with KVM's clock, whose program is charged", 0, "RIGHT")
def _(this):
    this.about["kind"] = "1-quiet-kvmclock"
    this.heard = lambda said, number: said | {"clock": "kvm-clock"} | (
        {"used": said["used"] + 2_000_000} if number > STOP else {})


@case("the same with two processors", 0, "RIGHT", 2)
def _(this):
    pass


AT_WORK = PANIC.replace("sysrq triggered crash", 'planted: processor 1 has a machine\'s at "interrupt", '
                        "vcpu_enter_guest+0x59d/0x1100 [kvm], for the 7th time")


def panicked(this, on=1, registers="saved as it panicked"):
    """A round in which the server's processor 1 panicked while it was at work on the machine's."""
    this.about["kind"], this.panic = "1-busy-at-interrupt", AT_WORK
    said = {"on": on, "processor": 0, "registers": registers}
    this.second.insert(0, f"round: panicked {json.dumps(said)}")


@case("a server's processor that panicked at work on the machine's", 0, '"registers": "saved as it panicked"')
def _(this):
    panicked(this)


@case("one of which nothing says so", 2, "the record does not say that the processor that panicked was at work on the machine's")
def _(this):
    panicked(this)
    del this.second[0]


@case("one whose registers the server's Linux had put away before", 2, "the record does not say that the processor that")
def _(this):
    panicked(this, registers="in memory")


@case("another processor of the server than the one that was to panic", 2, "the record does not say that the processor that")
def _(this):
    panicked(this, on=2)


@case("a control without what was saved as the processor panicked", 0, "registers: 4 wrong")
def _(this):
    panicked(this)
    this.about["kind"] = "CONTROL-panicked-at-interrupt"
    this.second.append("round: planted by this test: Panicked")
    this.heard = put("bad_registers", 4)


@case("such a control that does not show it", 1, "RIGHT")
def _(this):
    panicked(this)
    this.about["kind"] = "CONTROL-panicked-at-interrupt"
    this.second.append("round: planted by this test: Panicked")


HELD = "11:0 12:1 13:2 14:3"


@case("a round whose test server had a processor for each of its own", 0, "all of it went on")
def _(this):
    this.files["apart.txt"] = f"before {HELD}\nafter {HELD}\n"


@case("a round whose test server's processors ran where they liked, and it says so", 0, '"apart": "no"')
def _(this):
    this.files["apart.txt"] = "before 11:0-3 12:0-3 13:0-3 14:0-3\nafter 11:0-3 12:0-3 13:0-3 14:0-3\nloose\n"


@case("two processors of the test server on one", 2, "the test server's processors were not held apart")
def _(this):
    this.files["apart.txt"] = f"before {HELD}\nafter {HELD}\n".replace("12:1", "12:0")


@case("a processor of the test server that was let go in the round", 2, "the test server's processors were not held apart")
def _(this):
    this.files["apart.txt"] = f"before {HELD}\nafter 11:0-3 12:1 13:2 14:3\n"


@case("a round that does not say where the test server's processors were at its end", 2, "were not held apart")
def _(this):
    this.files["apart.txt"] = f"before {HELD}\n"


IN_ITS_KERNEL = "round: planted by this test: Panicked, while the machine's kernel ran"


@case("such a control in the machine's kernel that shows it", 0, "registers: 4 wrong")
def _(this):
    panicked(this)
    this.about["kind"] = "CONTROL-panicked-at-interrupt"
    this.second.append(IN_ITS_KERNEL)
    this.heard = put("bad_registers", 4)


@case("such a control in the machine's kernel that does not", 2, "its program may have put its registers away before")
def _(this):
    panicked(this)
    this.about["kind"] = "CONTROL-panicked-at-interrupt"
    this.second.append(IN_ITS_KERNEL)


PLANTED = "round: planted by this test: Registers"


@case("a control that shows its fault", 0, "REGISTERS of processor 1", 2)
def _(this):
    this.about["kind"] = "CONTROL-registers"
    this.second.append(PLANTED)
    this.after = "guest: REGISTERS of processor 1 turn 9: 4 wrong\n"
    this.heard = put("bad_registers", 4)


@case("a control that does not", 1, "RIGHT", 2)
def _(this):
    this.about["kind"] = "CONTROL-registers"
    this.second.append(PLANTED)


@case("a program that stood for no longer than before", 0,
      '"the program of processor 1": {"before_ms": 1700, "after_ms": 1600, "limit_ms": 1700}', 2)
def _(this):
    this.heard = stalled("work", 1, (20, 68), (300, 64))


@case("the numbers of a round in which no program stood", 0,
      '"the program of processor 0": {"before_ms": 0, "after_ms": 0, "limit_ms": 1500}')
def _(this):
    pass


@case("a round with few lines before the crash", 2, "40 lines came before the crash, too few for a limit of its own: 1.5 s")
def _(this):
    this.stop["sent"] = 40


@case("a standstill right after the comeback, in the table", 1, "before the crash in 0 of 1 rounds, "
      "in the first piece after it in 1, in the last in 0; left out 0", 2)
def _(this):
    this.heard = stalled("work", 1, (102, 64))


@case("a standstill at the end, in the table", 1, "before the crash in 0 of 1 rounds, "
      "in the first piece after it in 0, in the last in 1; left out 0", 2)
def _(this):
    this.heard = stalled("work", 1, (500, 64))


@case("a neighbour that udev gave another address", 2, "the tap had the address 02:00:00:00:00:92 before the crash")
def _(this):
    this.files["tap.txt"] = "02:00:00:00:00:92\n"


@case("a round that did not write down the neighbour's address", 0, '"tap": "not recorded"')
def _(this):
    del this.files["tap.txt"]


@case("a planted wrong address, judged as the control and not voided", 0,
      "the connection says nothing that was made after the crash", 2)
def _(this):
    this.about["kind"] = "CONTROL-address"
    this.files["tap.txt"] = "02:00:00:00:00:92\n"
    this.second.append("round: planted by this test: Address")
    this.heard = lambda said, number: said if number <= STOP + 1 else None


# The cap on how long a program may have stood still before the crash: 3.0 s (count.py CAP). A case widens STEP so the
# standstill before the crash can reach some seconds within the 100 lines before it.
def long_step(this):
    this.step = 40  # 100 lines before the crash span 4.0 s.


@case("a program that stood for more than the cap before the crash", 2,
      "the program of processor 0 stood still for 3.2 s before the crash, too long to judge")
def _(this):
    long_step(this)
    this.heard = stalled("work", 0, (20, 81))  # lines 20..100 frozen: about 3.2 s before the crash


@case("a program just under the cap, and after the crash no longer than before", 0,
      '"the program of processor 0": {"before_ms": 2840, "after_ms": 0, "limit_ms": 2840}')
def _(this):
    long_step(this)
    this.heard = stalled("work", 0, (30, 71))  # lines 30..100 frozen: about 2.8 s, under the cap


@case("a program just under the cap, and after the crash longer than before", 1,
      "the program of processor 0 stood still for 3.2 s after the comeback, cause open")
def _(this):
    long_step(this)
    this.heard = stalled("work", 0, (30, 71), (110, 81))  # 2.8 s before, about 3.2 s after


@case("a program over the cap, and a wrong register besides", 1, "registers: 1 wrong; the program of processor 0 stood")
def _(this):
    long_step(this)
    this.heard = lambda said, number: put("bad_registers", 1)(stalled("work", 0, (20, 81))(said, number), number)


@case("a program over the cap, that never goes on after the crash", 1, "the program of processor 1 stands still: 100", 2)
def _(this):
    long_step(this)
    this.heard = lambda said, number: frozen("work", 1)(stalled("work", 1, (20, 81))(said, number), number)


@case("a program over the cap, and after the crash longer than before", 1,
      "the program of processor 0 stood still for 3.6 s after the comeback, cause open")
def _(this):
    long_step(this)
    this.heard = stalled("work", 0, (20, 81), (110, 91))


@case("a server that crashed and on which no second Linux came", 1, "no second Linux woke up")
def _(this):
    this.files["wake.jsonl"], this.second, this.stop = "", [], None


@case("a second Linux whose own note is lost", 2, "wake.jsonl is not there or empty")
def _(this):
    this.files["wake.jsonl"] = ""


# The machine without a Linux (odd/odd.c).
REGISTERS = ["rax", "CR8", "PKRU", "TSC_AUX", "BRANCH_FROM", "BRANCH_TO", "EXCEPTION_FROM", "EXCEPTION_TO"]


def odd(name, code, words, never=None, kind="1-odd"):
    """A round with that machine. `change` gets what it says before the crash and after it."""
    def add(change):
        def whole(this):
            before = ["odd: BEGIN seed=77 calls=0", *(f"odd: holds {held}" for held in REGISTERS), "odd: has no XSS",
                      "odd: spins 1 2 3 4", "odd: turn=1 right=1 wrong=0", "odd: turn=64 right=64 wrong=0"]
            after = ["odd: STOOD turn=100 cycles=6000000000 held=8",
                     *(f"odd: turn={turn} right={turn} wrong=0" for turn in range(128, 577, 64))]
            this.about |= {"kind": kind, "seed": 77}
            this.never, this.odd = never, (before, after)
            change(this, before, after)
        CASES.append((name, code, words, 1, whole))
    return add


def named(after, names, turn=100, stood=0):
    """The machine names these in this turn, and counts so from then on."""
    for at, said in enumerate(after):
        if said.startswith("odd: turn="):
            now = int(said.split("=")[1].split()[0])
            after[at] = f"odd: turn={now} right={now - 1} wrong={len(names)}"
    after[stood:stood] = [f"odd: WRONG turn={turn} {name} was=1 is=2" for name in names]


@odd("a machine without a Linux", 0, '"compared": 8, "turns_since": 476')
def _(this, before, after):
    pass


@odd("the same while it notes its last branches", 0, '"compared": 4')
def _(this, before, after):
    after[0] = after[0].replace("held=8", "held=4")


@odd("the same when it calls its monitor", 0, "all of it went on", kind="1-odd-calls-nmi")
def _(this, before, after):
    this.panic = INTERRUPTED


LOST = ("round: FAILED refused: processor 0: it has a value in the register 0x1db, and this kernel's KVM does not take it back")


def unlisted(name, code, words, said=LOST):
    """The same machine on a server whose KVM does not list its last branches: it has to stay away."""
    def add(change):
        @odd(name, code, words, kind="1-odd-unlisted")
        def whole(this, before, after):
            before[1:1] = ["odd: holds DEBUGCTL bits=1"]
            after.clear()
            this.second, this.stop, this.runs = [said], None, None
            change(this, before, after)
    return add


@unlisted("a machine whose last branches this KVM does not take back", 0, ": refused, as it has to be")
def _(this, before, after):
    pass


@unlisted("the same, and nothing says why it stays away", 1, "nothing says so", said="round: FAILED refused: its state is encrypted")
def _(this, before, after):
    pass


@unlisted("the same, and the reason names a register that is no part of it", 1, "nothing says so", said=LOST.replace("0x1db", "0x1da"))
def _(this, before, after):
    pass


@unlisted("one that goes on all the same", 1, "it has to be refused, and goes on: the monitor says so")
def _(this, before, after):
    this.runs = 12684


@unlisted("one that writes on its console afterwards", 1, "it has to be refused, and goes on: its console says so")
def _(this, before, after):
    after.append("odd: turn=128 right=128 wrong=0")


@unlisted("one that held none of them", 2, "the machine did not hold the last branches before the crash")
def _(this, before, after):
    before.remove("odd: holds BRANCH_FROM")


def installed(name, code, words, never=None):
    """The same machine on a server on which a release is installed (installed.sh). In its memory lies what it said before."""
    def add(change):
        @odd(name, code, words, never, kind="1-odd-installed")
        def whole(this, before, after):
            this.about |= {"seed": 0, "watched_ms": 12000}
            before[0] = "odd: BEGIN seed=0 calls=0"
            after[:] = [*(line for line in before if not line.startswith(("odd: turn=", "odd: spins"))),
                        "odd: STOOD turn=300 cycles=6000000000 held=8"]
            this.files["status.txt"] = "yes: this server keeps machines: 1 now\nraise status ends with 0\n"
            this.files["where.txt"] = f"7.0.0-56-generic\n{'a' * 64}  virtax-vmm\n{'b' * 64}  virtax-worker\n"
            this.files["monitors.txt"] = f"{'a' * 64}  -\n/usr/bin/virtax-vmm --orders one\n" * 2
            change(this, before, after)
    return add


@installed("a machine on a server with a release", 0, '"registers": 8, "not_there": ["XSS"]')
def _(this, before, after):
    pass


@installed("a register that came back changed there", 1, "registers: 1 changed in turn 300: TSC_AUX")
def _(this, before, after):
    after.append("odd: WRONG turn=300 TSC_AUX was=1 is=2")


@installed("a machine there that began again", 1, "the machine does not say that it stood still")
def _(this, before, after):
    after.pop()


@installed("one there that began again and stood still later", 1, "it stood in turn 9, and had done 256 before the crash")
def _(this, before, after):
    after[-1] = "odd: STOOD turn=9 cycles=6000000000 held=8"


@installed("a crash between two turns there", 2, "did not hold all of its registers")
def _(this, before, after):
    after[-1] = "odd: BETWEEN turn=300 cycles=6000000000"


@installed("a pause there that was before the crash", 1, "does not say that it stood still")
def _(this, before, after):
    before.append("odd: STOOD turn=300 cycles=6000000000 held=8")


@installed("a server that keeps nothing", 2, "did not say that it keeps this one machine")
def _(this, before, after):
    this.files["status.txt"] = "no: this server keeps machines: 1 now\nraise status ends with 1\n"


@installed("a monitor there that is none of the release", 2, "are not those of the release")
def _(this, before, after):
    this.files["monitors.txt"] += f"{'b' * 64}  -\n/tmp/virtax-vmm --orders two\n"


@installed("a second Linux that did not go on there", 1, "the second Linux did not go on: ['x']")
def _(this, before, after):
    this.files["wake.jsonl"] = json.dumps({"went_on": False, "reasons": ["x"]}) + "\n"


@odd("a register that came back changed", 1, "registers: 1 changed in turn 100: TSC_AUX", "registers: all ")
def _(this, before, after):
    named(after, ["TSC_AUX"])


@odd("one that changes long after the comeback", 1, "registers: 1 changed in turn 300: PKRU")
def _(this, before, after):
    named(after, ["PKRU"], 300, 4)


@odd("a line of a changed register that was lost", 1, "counts 1 turns that were not right, and has named 0")
def _(this, before, after):
    named(after, [])


@odd("a crash between two turns", 2, "did not hold all of its registers")
def _(this, before, after):
    after[0] = "odd: BETWEEN turn=100 cycles=6000000000"


@odd("a register changed though the crash was between two turns", 1, "registers: 1 changed in turn 100: CR8")
def _(this, before, after):
    after[0] = "odd: BETWEEN turn=100 cycles=6000000000"
    named(after, ["CR8"])


@odd("a machine that names fewer than it compared", 2, "compared 7 registers")
def _(this, before, after):
    after[0] = after[0].replace("held=8", "held=7")


@odd("a machine that does not go on", 1, "does not say that it stood still")
def _(this, before, after):
    del after[:]


@odd("one that ends soon after", 1, "has done 28 turns since")
def _(this, before, after):
    del after[2:]


@odd("a trap that nothing asked for", 1, "odd: FAULT turn=100 vector=13")
def _(this, before, after):
    after[1:] = ["odd: FAULT turn=100 vector=13 error=0 rip=1 cr2=2"]


@odd("one that begins again", 1, "the machine started again")
def _(this, before, after):
    after.insert(1, "odd: BEGIN seed=77 calls=0")


@odd("a register that was wrong before the crash", 2, "before the crash: odd: WRONG turn=9 CR2")
def _(this, before, after):
    before.append("odd: WRONG turn=9 CR2 was=1 is=2")


@odd("a machine with another seed", 2, "did not begin once with the seed of this round")
def _(this, before, after):
    before[0] = "odd: BEGIN seed=78 calls=0"


@odd("a machine that had compared nothing", 2, "had not compared its registers before the crash")
def _(this, before, after):
    del before[-2:]


@odd("the control in which every register is another one", 0, "registers: all 8 that it held came back changed", kind="CONTROL-odd")
def _(this, before, after):
    after.insert(0, "round: planted by this test: Odd")
    named(after, REGISTERS, stood=1)


@odd("the same without the last branches", 0, "registers: all 4 that it held came back changed", kind="CONTROL-odd")
def _(this, before, after):
    after[0] = after[0].replace("held=8", "held=4")
    after.insert(0, "round: planted by this test: Odd")
    named(after, REGISTERS[:4], stood=1)


@odd("that control with one register that is not named", 1, "registers: 7 changed in turn 100", "registers: all ", "CONTROL-odd")
def _(this, before, after):
    after.insert(0, "round: planted by this test: Odd")
    named(after, REGISTERS[:3] + REGISTERS[4:], stood=1)


# What was seen to be wrong stays so, however little was seen.
def ended_early(this):
    this.heard = lambda said, number: said if number <= STOP + 121 else None


@case("a round of which little was seen", 2, "the machine was watched for only 3.0 s")
def _(this):
    ended_early(this)
    this.runs = 3677


@case("a machine that ended three seconds after its comeback", 1, "the machine did not run to the end of the round")
def _(this):
    ended_early(this)
    this.runs = None


@case("a wrong register in a round of which little was seen", 1, "registers: 1 wrong; the machine was watched for only 3.0 s")
def _(this):
    this.heard = lambda said, number: put("bad_registers", 1)(said, number) if number <= STOP + 121 else None
    this.runs = 3677


@case("a wrong register after few lines before the crash", 1, "registers: 1 wrong")
def _(this):
    this.stop["sent"] = 40
    this.heard = put("bad_registers", 1)


@case("a round without a line before the crash", 2, "0 lines came before the crash")
def _(this):
    this.stop["sent"] = 0


@case("a round that was broken off", 2, "INCOMPLETE")
def _(this):
    this.about = None


@case("a control in which nothing was planted", 2, "nothing was planted", 2)
def _(this):
    this.about["kind"] = "CONTROL-registers"


def main():
    failed = 0
    for name, code, words_wanted, processors, change in CASES:
        this = Case(processors)
        change(this)
        with tempfile.TemporaryDirectory() as folder:
            got, said = this.judged(Path(folder))
        if got != code or words_wanted not in said or said.startswith(repr(this.never)):
            failed += 1
            print(f"FAILED {name}: ended with {got} and not {code}, or without {words_wanted!r}\n{said}")
    print(f"{len(CASES) - failed} of {len(CASES)} as they have to be")
    sys.exit(failed != 0)


if __name__ == "__main__":
    main()
