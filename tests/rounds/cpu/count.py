"""Judges rounds of tests/rounds/cpu.sh from their raw output alone.

count.py <folder of a round>...

Everything that the machine has must go on after the crash, and each thing is measured by itself: the program and the
timer of every processor, the disk, the console and the connection. What counts as after the crash is told by numbers:
second Linux read them out of the machine's memory while it stood, so a line with a larger one was made afterwards,
however late an older line may arrive.

RIGHT    all of it went on          WRONG        something did not, or came back changed
INVALID  the test server was sick   INCOMPLETE   something was not measured
The machine of a kind with -odd has no Linux and holds an unusual value in every register. It says itself which of them
came back changed, and in which turn it stood still (cpu/odd/odd.c).

A CONTROL-<kind> has to be WRONG, and for its own reason. In a kind with -late the machine must not go on, and the reason
has to name the processor of the server that stopped too late. In one with -unlisted it must not go on either, and the reason
has to name a register that the server's KVM does not take back.
"""
import json
import pathlib
import re
import sys

# The words that a control's reasons must have. Whatever else goes wrong in it is named too.
CONTROLS = {
    "CONTROL-timer": "the timer of processor 1",
    "CONTROL-registers": "registers: ",
    "CONTROL-panicked": "registers: ",
    "CONTROL-clock": "the machine's date is -",
    "CONTROL-notes": " stands still",
    "CONTROL-odd": "registers: all ",
    "CONTROL-address": "the connection says nothing that was made after the crash",
}
TROUBLE = re.compile(r"BUG:|Oops|WARNING:|rcu: INFO|rcu_sched|soft lockup|clocksource: .*(unstable|skew)|"
                     r"Marking clocksource|hung task|Call Trace|general protection|Kernel panic")
PLANTED = "Kernel panic - not syncing: "
LISTS = ("work", "tick", "late", "struck", "ran")
# The registers of a machine's processor were in the server's processor that panicked, and only its hook has them.
AS_IT_PANICKED = "saved as it panicked"
# The machine knows its neighbour by this address (cpu/src/network.rs), and the second Linux has it too.
NEIGHBOUR = "02:00:00:00:00:91"
# So long may something of the machine stand still, in ns. On a slow computer a program does so without a crash too.
STANDS = 1.5e9
# It may stand still for longer where it did so before the crash too. When that was longer than this, the round says
# nothing for the machine: it is never RIGHT. Chosen after 1.98 s had been seen on a virtual test server of Intel, so it is
# for the rounds after that, and older ones keep their verdicts.
CAP = 3e9
# While the processor notes its last branches, the machine of odd.c does not compare these.
BRANCHES = {"BRANCH_FROM", "BRANCH_TO", "EXCEPTION_FROM", "EXCEPTION_TO"}


def values(line):
    said = dict(word.split("=", 1) for word in line.split() if "=" in word)
    for name in said:
        if name in LISTS:
            said[name] = [int(value) for value in said[name].split(",")]
        elif name not in ("me", "clock"):
            said[name] = int(said[name])
    return said


def longest(points):
    """For how long a number stayed the same at the most, from [(time, number)]."""
    most, (since, was) = 0, points[0]
    for came, value in points:
        if value > was:
            since, was = came, value
        most = max(most, came - since)
    return most


def without_the_planted_panic(console, kind):
    """The lines of the console, but for what the dying Linux says of the panic that this test made: its clock goes on
    there, and the next Linux begins at zero."""
    ours = "-at-" in kind or kind.endswith("-late")
    planted = "planted: " if ours else "NMI: Not continuing" if kind.endswith("-nmi") else "sysrq triggered crash"
    said, dying = [], None
    for line in console.splitlines():
        stamp = re.match(r"\[ *(\d+\.\d+)\]", line)
        at = float(stamp[1]) if stamp else None
        if dying is None and PLANTED + planted in line and at is not None:
            dying = at
        elif dying is not None and at is not None and at < dying:
            dying = float("-inf")
        if dying in (None, float("-inf")):
            said.append(line)
    return said


def goes_on_after_all(console, far):
    """What shows that a machine which was refused runs in the second Linux. With a late processor Linux waits a second
    before anything else, so whatever the machine says after the crash comes at least a second after its last line."""
    if re.search(r"^round: +\d+ ms (?:went on|still runs)$", console, re.M):
        yield "the monitor says so"
    if re.search(r"^guest: ", console.partition("\nraise-first: ")[2], re.M):
        yield "its console says so"
    came = [int(line.split(" ", 1)[0]) for line in far.splitlines() if re.match(r"\d+ n=", line)]
    pause = max((after - before for before, after in zip(came, came[1:])), default=0)
    if pause >= 1e9:
        yield f"a line came {pause / 1e6:.0f} ms after the one before it"


class Round:
    def __init__(self, folder):
        self.folder = pathlib.Path(folder)
        self.wrong, self.missing, self.facts = [], [], {}
        # The longest standstill of a program before the crash, and in the first and the last piece of that length after it.
        self.pieces = None
        # It is written last, so a round that was broken off has none.
        about = self.folder / "round.json"
        self.ended = about.exists()
        self.about = json.loads(about.read_text()) if self.ended else {"kind": self.folder.name.rpartition("-")[0]}
        # Where a processor of the machine stood still at the crash (cpu/places).
        self.at = self.about["kind"].partition("-at-")[2]
        self.odd = "odd" in self.about["kind"].split("-")

    def text(self, name):
        path = self.folder / name
        if not path.exists() or not path.stat().st_size:
            self.missing.append(f"{name} is not there or empty")
            return ""
        return path.read_text(errors="replace")

    def held_apart(self, said):
        """Did each processor of the test server have one of the real server for itself, from before to after?"""
        self.facts["apart"] = "no" if "loose" in said.split() else "yes"
        if self.facts["apart"] == "no":
            return
        places = [re.findall(r"\d+:(\S+)", line) for line in said.splitlines()]
        one_each = [line for line in places if len(line) == 4 and len(set(line)) == 4 and all(core.isdigit() for core in line)]
        if len(places) != 2 or len(one_each) != 2 or places[0] != places[1]:
            self.missing.append("the test server's processors were not held apart")

    def judge(self):
        if not self.ended:
            return "INCOMPLETE", ["the round was broken off, and nothing of it was judged"]
        about, console = self.about, self.text("console.txt")
        far = "" if self.odd else self.text("far.txt")
        if about["faults"]:
            return "INVALID", ["programs of the test server died of the computer under it"]
        if about["kind"].endswith("-installed"):
            return self.with_a_release(console)
        # Rounds from before this was written down have no such file.
        tap = self.folder / "tap.txt"
        self.facts["tap"] = tap.read_text().strip() if tap.exists() else "not recorded"
        # A round that planted the address on purpose is a control, not a rig that let udev win: it is judged, not voided.
        if tap.exists() and self.facts["tap"] != NEIGHBOUR and not self.about["kind"].startswith("CONTROL-address"):
            return "INVALID", [f"the tap had the address {self.facts['tap'] or '(none)'} before the crash and not {NEIGHBOUR}: "
                               "the machine looks for a neighbour that the second Linux does not have"]
        # Rounds from before this was written down have no such file. See apart in cpu.sh.
        apart = self.folder / "apart.txt"
        if apart.exists():
            self.held_apart(apart.read_text())
        if about["notifiers"] != "N":
            self.missing.append(f"crash_kexec_post_notifiers was {about['notifiers']}")
        if about["kept"].split()[1:] != [str(about.get("most", about["processors"]))]:
            self.missing.append(f"the module listed {about['kept']!r} before the crash")
        # A record of an earlier crash may still lie there when the crash path was not made ready in this life.
        if "machines can be kept" not in self.text("arm.txt"):
            self.missing.append("the crash path was not made ready")
        if console and not re.search(r"^raise-first: ", console, re.M):
            self.wrong.append("no second Linux woke up")
        else:
            self.woke()
        self.stopped(console)
        if about["kind"].endswith("-late") and self.refused(console, far):
            return self.verdict()
        if about["kind"].endswith("-unlisted"):
            self.not_taken_back(console)
            return self.verdict()
        # What a card of the dead Linux had still under way comes to the second one, which has no use for it.
        late = re.compile(r"No irq handler for 0\.(\d+)")
        names = dict(line.split(" ", 1) for line in self.text("vectors.txt").splitlines())
        for line in re.findall(r"^round: (?:FAILED|the monitor|kernel <[0-3]>) .*", console, re.M):
            number = late.search(line)
            name = names.get(f"{about['crash']}.{number[1]}") if number else None
            if name and not about["kind"].endswith("-moved"):
                self.facts.setdefault("late_interrupts", []).append(f"{number[1]}: {name}")
            else:
                self.wrong.append(line)
        stop = re.search(r"^round: stop (.*)$", console, re.M)
        went = re.search(r"^round: +(\d+) ms went on$", console, re.M)
        if not (stop or self.odd) or not went:
            self.wrong.append("the machine was not started again")
        runs = re.search(r"^round: +(\d+) ms still runs$", console, re.M)
        if (stop or self.odd) and went and not runs:
            self.wrong.append("the machine did not run to the end of the round")
        if about["kind"].startswith("CONTROL-") and not re.search(r"^round: planted by this test: ", console, re.M):
            self.missing.append("nothing was planted")
        if self.at and not re.search(rf"{PLANTED}planted: .* has a machine's at \"{self.at}\",", console):
            self.missing.append(f"no processor stood at {self.at!r}")
        # What the server's processor that panicked had to save of a machine, by the second Linux's own reading of it.
        panicked = re.search(r"^round: panicked (.*)$", console, re.M)
        panicked = json.loads(panicked[1]) if panicked else {}
        if panicked:
            self.facts["panicked"] = panicked
        if self.at == "interrupt" and (panicked.get("on"), panicked.get("registers")) != (about["crash"], AS_IT_PANICKED):
            self.missing.append("the record does not say that the processor that panicked was at work on the machine's")
        # For so long nothing of the machine ran, by the time that both Linuxes count.
        stopped = re.findall(r"^raise-first: all \d+ processors of the dead Linux stopped, (\d+) ms ago", console, re.M)
        if went and not stopped:
            self.missing.append("the second Linux does not say when the dead one stopped")
        if self.missing:
            # Such a round was not the one that was asked for, so nothing in it speaks against the machine either.
            return "INCOMPLETE", self.missing + self.wrong
        # For so long the second Linux watched the machine, whatever that said.
        watched = int(runs[1]) - int(went[1]) if runs and went else None
        if self.odd:
            self.registers(console, watched)
        elif stop:
            self.after(json.loads(stop[1]), console, far, int(stopped[-1]) + int(went[1]) if went else 0, watched)
        # Then what was taken away was of no use to the machine any more, or it was: only a wrong one says which.
        if not self.wrong and re.search(r"^round: planted by this test: .*, while the machine's kernel ran$", console, re.M):
            self.missing.append("the machine's kernel ran, and its program may have put its registers away before")
        return self.verdict()

    def woke(self):
        wakes = [json.loads(line) for line in self.text("wake.jsonl").splitlines()]
        if len(wakes) != 1:
            self.missing.append(f"{len(wakes)} second Linuxes woke up")
        elif not wakes[0]["went_on"]:
            self.wrong.append(f"the second Linux did not go on: {wakes[0]['reasons']}")

    def with_a_release(self, console):
        """A server on which a release is installed (installed.sh). Its own second Linux has brought the machine back, and
        none of the words of this test's program are there. The machine's console is heard later than it began, so it says
        everything again, and here that counts once."""
        if self.about["notifiers"] != "N":
            self.missing.append(f"crash_kexec_post_notifiers was {self.about['notifiers']}")
        status = self.text("status.txt")
        if not re.search(r"^raise status ends with 0$", status, re.M) or "keeps machines: 1 now" not in status:
            self.missing.append("the server did not say that it keeps this one machine")
        # The list of the release has the sums of its programs, and what runs after the crash is asked for its own.
        released = re.findall(r"^([0-9a-f]{64})  virtax-vmm$", self.text("where.txt"), re.M)
        runs = set(re.findall(r"^([0-9a-f]{64})  -$", self.text("monitors.txt"), re.M))
        if len(released) != 1 or runs != set(released):
            self.missing.append("the monitors that run after the crash are not those of the release")
        if console and not re.search(r"^raise-first: ", console, re.M):
            self.wrong.append("no second Linux woke up")
        else:
            self.woke()
        before, after = (self.said_again(self.text(name)) for name in ("before.txt", "after.txt"))
        if self.missing:
            return "INCOMPLETE", self.missing + self.wrong
        # What it had said before the crash lies in its memory, and it says that again too.
        self.registers(console, self.about["watched_ms"], "\n".join(before), "\n".join(line for line in after if line not in before))
        return self.verdict()

    @staticmethod
    def said_again(text):
        """Each line once, and without the first and the last one, which may be parts."""
        return list(dict.fromkeys(line.replace("odd: again: ", "odd: ", 1) for line in text.splitlines()[1:-1]))

    def stopped(self, console):
        """How long before the copying began the last of the server's processors had stopped."""
        said = re.search(r"^round: stopped (.*)$", console, re.M)
        self.processors = json.loads(said[1]) if said else []
        if self.processors:
            self.facts["last_stop_us"] = round(min(before for _, _, before in self.processors) / 1000, 1)

    def refused(self, console, far):
        """Whether the machine stays away because one of its processors was still running when the copying began."""
        fell = [at for at, machines, before in self.processors if machines is not None and before < 0]
        if len(fell) != 1 or f"{PLANTED}planted: processor {fell[0]} gets no time" not in console:
            self.missing.append("no processor of the machine stopped during the copying")
            return True
        why = re.search(rf"^round: FAILED refused: processor \d+: the server's processor {fell[0]} stopped only .*", console, re.M)
        if why:
            self.facts["refused"] = why[0].partition("refused: ")[2]
            self.wrong += [f"it was refused, and goes on: {how}" for how in goes_on_after_all(console, far)]
            return True
        self.wrong.append(f"processor {fell[0]} of the server stopped only during the copying, and nothing says so")
        return False

    def not_taken_back(self, console):
        """Whether the machine without a Linux stays away because it has a value in a register that this KVM does not list."""
        before, after = self.text("start.txt"), console.partition("\nraise-first: ")[2]
        held = set(re.findall(r"^odd: holds (\S+)", before, re.M))
        if not {"DEBUGCTL"} | BRANCHES <= held or not re.search(r"^odd: turn=(\d+) right=\1 wrong=0$", before, re.M):
            self.missing.append("the machine did not hold the last branches before the crash")
        why = re.search(r"^round: FAILED refused: (processor 0: it has a value in the register 0x1d[9b-e], "
                        r"and this kernel's KVM does not take it back)$", console, re.M)
        if why:
            self.facts["refused"] = why[1]
        else:
            self.wrong.append("the machine has values that this KVM does not take back, and nothing says so")
        self.wrong += [f"it has to be refused, and goes on: {how}" for how in goes_on_after_all(console, "")]
        if re.search(r"^odd: ", after, re.M):
            self.wrong.append("it has to be refused, and goes on: its console says so")

    def exits(self, console):
        # Of each processor: why it had last left the guest, whether that was still to be answered, and whether it was
        # inside KVM_RUN.
        exits = re.search(r"^round: exits (.*)$", console, re.M)
        if exits:
            exits = json.loads(exits[1])
            self.facts |= {"exits": [exit[0] for exit in exits], "open": sum(exit[1] for exit in exits),
                           "inside": sum(exit[2] for exit in exits)}
        if self.at:
            self.facts["at"] = self.at

    def registers(self, console, watched, before=None, after=None):
        """The machine without a Linux. It was held to its values before the crash, stood still while it held them, and
        has compared each one since."""
        self.exits(console)
        if before is None:
            before, after = self.text("start.txt"), console.partition("\nraise-first: ")[2]
        held = re.findall(r"^odd: holds (\S+)", before, re.M)
        self.facts |= {"registers": len(held), "not_there": re.findall(r"^odd: has no (\S+)$", before, re.M)}
        if re.findall(r"^odd: BEGIN seed=(\d+) ", before, re.M) != [str(self.about["seed"])]:
            self.missing.append("the machine did not begin once with the seed of this round")
        done = [int(turn) for turn in re.findall(r"^odd: turn=(\d+) right=\1 wrong=0$", before, re.M)]
        if not held or not done:
            self.missing.append("the machine had not compared its registers before the crash")
        self.missing += [f"before the crash: {line}" for line in re.findall(r"^odd: (?:WRONG|FAULT) .*", before, re.M)]
        self.wrong += re.findall(r"^odd: FAULT .*", after, re.M)
        if re.search(r"^odd: BEGIN ", after, re.M) or self.started_again(console) is not None:
            self.wrong.append("the machine started again after the comeback")
        for line in without_the_planted_panic(console, self.about["kind"]):
            if TROUBLE.search(line):
                self.wrong.append(line.strip()[:200])
        # It runs in the second Linux from the very place at which it stood, so its first word of a pause is of this one.
        pause = re.search(r"^odd: (STOOD|BETWEEN) turn=(\d+) cycles=(\d+)(?: held=(\d+))?$", after, re.M)
        changed = {}
        for turn, name in re.findall(r"^odd: WRONG turn=(\d+) (\S+)", after, re.M):
            changed.setdefault(int(turn), []).append(name)
        turns = [tuple(map(int, line)) for line in re.findall(r"^odd: turn=(\d+) right=(\d+) wrong=(\d+)$", after, re.M)]
        if not pause:
            self.wrong.append("the machine does not say that it stood still")
        else:
            stood = int(pause[2])
            self.facts |= {"stood_in_turn": stood, "cycles": int(pause[3])}
            if done and stood < max(done):
                self.wrong.append(f"the machine began again: it stood in turn {stood}, and had done {max(done)} before the crash")
            if pause[1] == "BETWEEN":
                self.missing.append("the server crashed while the machine did not hold all of its registers")
            else:
                compared = [name for name in held if int(pause[4]) == len(held) or name not in BRANCHES]
                self.facts["compared"] = len(compared)
                if len(compared) != int(pause[4]):
                    self.missing.append(f"the machine compared {pause[4]} registers, and not those that it had named")
                if compared and set(changed.get(stood, [])) == set(compared):
                    self.wrong.append(f"registers: all {len(compared)} that it held came back changed")
            if not turns or turns[-1][0] < stood + 100:
                self.wrong.append(f"the machine has done {turns[-1][0] - stood if turns else 0} turns since, and not 100")
        for turn, names in changed.items():
            self.wrong.append(f"registers: {len(names)} changed in turn {turn}: {', '.join(names)}")
        if turns:
            turn, right, _ = turns[-1]
            self.facts["turns_since"] = turn - int(pause[2]) if pause else None
            if turn - right != len(changed):
                self.wrong.append(f"the machine counts {turn - right} turns that were not right, and has named {len(changed)}")
        if watched is not None and watched < 5000:
            self.missing.append(f"the machine was watched for only {watched / 1e3:.1f} s")

    def after(self, stop, console, far, stood, watched):
        self.exits(console)
        lines = []
        for line in far.splitlines():
            came, _, rest = line.partition(" ")
            if rest.startswith("n="):
                lines.append(values(rest) | {"came": int(came)})
            elif rest != "called":
                self.facts["ended"] = rest
        if [line["n"] for line in lines] != list(range(1, len(lines) + 1)):
            self.wrong.append("the connection's numbers are not one after the other")
        if {line["me"] for line in lines} != {stop["me"]}:
            self.wrong.append("another machine answers")
        again = self.started_again(console)
        if again is not None:
            self.wrong.append(f"the machine started again after the comeback: {again or 'and does not say why'}")
        # The line that was being made at the stop has the next number; it may have been made before.
        before = [line for line in lines if line["n"] <= stop["sent"]]
        after = [line for line in lines if line["n"] > stop["sent"] + 1]
        if len(before) < 50:
            self.missing.append(f"{len(before)} lines came before the crash, too few for a limit of its own: 1.5 s")
        if not before:
            return
        if not after:
            self.wrong.append("the connection says nothing that was made after the crash")
            self.silent(stop, console)
            return
        first, last = after[0], after[-1]
        seconds = (last["came"] - first["came"]) / 1e9
        self.facts |= {"held_registers": stop["holds"], "after_s": round(seconds, 1), "lines_after": len(after),
                       "pause_ms": round((first["came"] - before[-1]["came"]) / 1e6) if before else None}
        if watched is not None and again is None:
            if watched < 5000:
                self.missing.append(f"the machine was watched for only {watched / 1e3:.1f} s")
            # Its lines have to come for as long as its monitor says that it runs. The crash was a little later than the machine
            # made the last line before it, so this is the least that it can be. That line itself may come after the pause.
            made = before[-1]["up"] + min(line["came"] - line["up"] for line in before[-200:]) if before else last["came"]
            silent = (made - last["came"]) / 1e6 + stood + watched
            if silent > 1500:
                self.wrong.append(f"nothing came from the machine in the last {silent / 1e3:.1f} s of the round")

        def goes_on(what, at_stop, values, first=0, limit=STANDS, cause=""):
            """It must be past where it stood, and never stand still again for as long as it is watched. `first` is how
            much longer a standstill may take that began with the comeback. A machine that started again has another
            fault, and its old numbers say nothing."""
            if again is not None:
                return
            if values[-1][1] <= at_stop + 1:
                self.wrong.append(f"{what} stands still: {at_stop} at the stop, {values[-1][1]} at the end")
                return
            still, since, was = [0, 0], values[0][0], values[0][1]
            for came, value in values:
                if value > was:
                    since, was = came, value
                later = since - values[0][0] > 5e8
                still[later] = max(still[later], came - since)
            self.facts.setdefault("longest_ms", {})[what] = round(max(still) / 1e6)
            for time, most in zip(still, (limit + first, limit)):
                if time > most:
                    self.wrong.append(f"{what} stood still for {time / 1e9:.1f} s after the comeback{cause}")

        def program(at):
            """It may stand still for as long as it did in this round before the crash, over a piece that is no longer than
            the one after it, and from when it had begun."""
            what, new = f"the program of processor {at}", [(l["came"], l["work"][at]) for l in after]
            old = [(l["came"], l["work"][at]) for l in before if l["work"][at]]
            old = [point for point in old if point[0] >= old[-1][0] - (new[-1][0] - new[0][0])]
            known = longest(old) if len(before) >= 50 and old else None
            limit = max(STANDS, known or 0)
            goes_on(what, stop["work"][at], new, limit=limit, cause=", cause open")
            if limit > CAP:
                self.missing.append(f"{what} stood still for {known / 1e9:.1f} s before the crash, too long to judge")
            self.facts.setdefault("standstill", {})[what] = {
                "before_ms": None if known is None else round(known / 1e6), "after_ms": round(longest(new) / 1e6),
                "limit_ms": round(limit / 1e6)}
            if known is not None and again is None:
                same = min(old[-1][0] - old[0][0], new[-1][0] - new[0][0])
                piece = (longest([point for point in old if point[0] >= old[-1][0] - same]),
                         longest([point for point in new if point[0] <= new[0][0] + same]),
                         longest([point for point in new if point[0] >= new[-1][0] - same]))
                self.pieces = piece if self.pieces is None else tuple(map(max, self.pieces, piece))

        count = self.about["processors"]
        if any(len(line[name]) != count for line in after for name in LISTS):
            self.missing.append("a line does not speak of every processor")
            return
        for at in range(count):
            program(at)
            goes_on(f"the timer of processor {at}", stop["tick"][at], [(l["came"], l["tick"][at]) for l in after])
            goes_on(f"the timer of processor {at}, as its kernel counts it", before[-1]["struck"][at],
                    [(l["came"], l["struck"][at]) for l in after])
        goes_on("the disk", stop["disk"], [(l["came"], l["disk"]) for l in after])
        # What the caller sent in the pause is lost. It sends it again, and each time it waits twice as long as before: the
        # next time comes when the same time again has gone by.
        pause = first["came"] - before[-1]["came"] if before else 0
        goes_on("what the machine hears", stop["got"], [(l["came"], l["got"]) for l in after], pause)

        # The console, with the machine's own time of each line.
        said = [values(line) for line in re.findall(r"^(?:guest: )(line=.*own=\d+)$", console, re.M)]
        new = [line for line in said if line["line"] > stop["lines"] + 1]
        if new:
            goes_on("the console", stop["lines"], [(line["up"], line["line"]) for line in new])
        else:
            self.wrong.append("the console says nothing that was made after the crash")
        for line in re.findall(r"^guest: [A-Z].*", console, re.M):
            self.wrong.append(line)
        waited = self.alarm(before, after)
        for name in ("bad_registers", "bad_rights", "bad_traps", "bad_blocks", "bad_words", "bad_alarms"):
            if last[name] or before[-1][name]:
                self.wrong.append(f"{name.replace('bad_', '')}: {last[name]} wrong")
        for line in without_the_planted_panic(console, self.about["kind"]):
            if TROUBLE.search(line):
                self.wrong.append(line.strip()[:200])
        self.clocks(before, after, stood)
        if not waited and not self.wrong:
            self.missing.append("no alarm was waiting when the server crashed")

    def started_again(self, console):
        """Why the machine that had come back ended and started anew, "" where it does not say so, or None when it did
        not: that looks like a machine that stands still, since its old numbers never change again."""
        back = re.split(r"^round: +\d+ ms went on$", console, maxsplit=1, flags=re.M)[-1]
        said, restart, _ = back.partition("the machine restarts itself")
        if not restart:
            return None
        why = re.findall(r"Kernel panic - .*", said)
        return why[-1].strip()[:200] if why else ""

    def alarm(self, before, after):
        """The machine sets its alarms long before they are due, and says which one rang latest. That one waited while the
        machine stood. It rings as soon as the machine goes on, and once: the machine itself counts how often each rang
        (bad_alarms). Its program may have had no processor when it was due shortly before the crash. False when no alarm
        was waiting."""
        if after[-1]["alarms"] <= before[-1]["alarms"] + 1:
            self.wrong.append("no alarm of the machine rang after the crash")
        due, rang, stood = after[-1]["due"], after[-1]["rang"], before[-1]["up"]
        self.facts["alarm_late_ms"] = round((rang - due) / 1e6)
        if due > after[0]["up"] or rang < stood:
            return False
        if due < stood - 1.5e9:
            self.wrong.append(f"an alarm that was due had not rung for {(stood - due) / 1e9:.1f} s before the crash")
        elif rang > after[0]["up"] + 50_000_000:
            self.wrong.append(f"the alarm that was due in the pause rang {(rang - after[0]['up']) / 1e6:.1f} ms after "
                              "the first line")
        return True

    def clocks(self, before, after, stood):
        """The far end's clock never stopped. The shortest way of a line is taken for both sides of the crash. The machine
        stood for so many ms of it."""
        for name, called in (("date", "date"), ("up", "uptime"), ("own", "own count of time")):
            way = [min(line["came"] - line[name] for line in lines) for lines in (before[-200:], after[:200])]
            self.facts[f"{name}_off_us"] = round((way[1] - way[0]) / 1000)
            if abs(way[1] - way[0]) > 1_000_000:
                self.wrong.append(f"the machine's {called} is {(way[0] - way[1]) / 1e6:.1f} ms off after the crash")
            run = [line[name] for line in before + after]
            if run != sorted(run):
                self.wrong.append(f"the machine's clock {name!r} went back")
        clocks = {line["clock"] for line in before + after}
        self.facts["clock"] = ",".join(sorted(clocks))
        wanted = "kvm-clock" if self.about["kind"].endswith("-kvmclock") else "tsc"
        if clocks != {wanted}:
            self.wrong.append(f"the machine's clock was {' and '.join(sorted(clocks))} and not {wanted}")
        # A program is charged for what it ran, never for the time in which nothing did. That is over before the first line
        # comes, and on a slow computer long before. Where the machine's date is KVM's clock, its scheduler has the same
        # one, and the pause is charged to who ran (docs/LIMITS.md): it is only said.
        gap = (after[0]["up"] - before[-1]["up"]) / 1e6
        ran = max(gap - stood, 0)
        self.facts |= {"gap_ms": round(gap), "ran_in_it_ms": round(ran)}
        count = self.about["processors"]
        ways = {"all programs": (count, lambda line: line["used"] / 1e3),
                "all programs, as /proc says it": (count, lambda line: line["stat"] * 10)}
        for at in range(count):
            ways[f"the program of processor {at}"] = 1, lambda line, at=at: line["ran"][at] / 1e3
        for name, (on, way) in ways.items():
            charged = way(after[0]) - way(before[-1])
            share = (way(before[-1]) - way(before[0])) * 1e6 / (before[-1]["up"] - before[0]["up"])
            self.facts.setdefault("charged_ms", {})[name] = [round(charged), round(share, 2)]
            if charged > ran * on + 100 and wanted == "tsc":
                self.wrong.append(f"{name}: charged {charged:.0f} ms for the {gap:.0f} ms around the crash, of which the "
                                  f"machine ran {ran:.0f} ms")

    def silent(self, stop, console):
        """No line came through, so what the second Linux found in the machine's own memory at the end says what stood."""
        end = re.search(r"^round: end (\{.*)$", console, re.M)
        end = json.loads(end[1]) if end else {}
        if end.get("me") != stop["me"]:
            return
        self.facts["from_stop_to_end"] = {
            name: [was, end[name]] for name, was in stop.items() if name in ("work", "tick", "disk", "got")}
        for name, what in (("work", "program"), ("tick", "timer")):
            for at, (was, now) in enumerate(zip(stop[name], end[name])):
                if now <= was + 1:
                    self.wrong.append(f"the {what} of processor {at} stands still: {was} at the stop, {now} at the end")

    def verdict(self):
        """What was seen to be wrong stays so, however little was seen."""
        if self.wrong:
            return "WRONG", self.wrong + self.missing
        return ("INCOMPLETE" if self.missing else "RIGHT"), self.missing


def main():
    if not sys.argv[1:]:
        sys.exit("count.py <folder of a round>...: no round was given")
    worst, kinds, stood, last = 0, {}, {}, []
    for folder in sys.argv[1:]:
        this = Round(folder)
        kind = this.about["kind"]
        verdict, reasons = this.judge()
        control = CONTROLS.get(kind.partition("-at-")[0])
        good = verdict == "RIGHT"
        if control:
            good = verdict == "WRONG" and any(control in reason for reason in reasons)
        right = "refused, as it has to be" if "refused" in this.facts else "all of it went on"
        print(f"{verdict:10} {this.folder.name}: {'; '.join(reasons[:4]) or right}"
              f"{f' and {len(reasons) - 4} more' if len(reasons) > 4 else ''}")
        print(f"{'':10} {json.dumps(this.facts)}")
        if good and "last_stop_us" in this.facts and not kind.endswith("-late"):
            last.append(this.facts["last_stop_us"])
        tally = kinds.setdefault(kind, dict.fromkeys(("rounds", "as it has to be", "INVALID", "INCOMPLETE"), 0))
        tally["rounds"] += 1
        if verdict in tally:
            tally[verdict] += 1
        elif good:
            tally["as it has to be"] += 1
        stood.setdefault(kind, []).append((this.folder.name, this.pieces, reasons))
        worst = max(worst, 2 if verdict in ("INVALID", "INCOMPLETE") else 0 if good else 1)
    for kind, tally in kinds.items():
        print(f"{kind}: " + ", ".join(f"{count} {name}" for name, count in tally.items()))
    # Beside the verdicts, as a standstill after the comeback says little where there are such ones without a crash.
    for kind, rounds in stood.items():
        if "odd" in kind.split("-"):
            continue
        pieces = [pieces for _, pieces, _ in rounds if pieces]
        before, first, end = (sum(piece[at] > STANDS for piece in pieces) for at in range(3))
        out = [f"{name} ({reasons[0] if reasons else 'nothing to compare'})" for name, piece, reasons in rounds if not piece]
        print(f"{kind}: a program stood still for more than 1.5 s, in pieces of the same length: before the crash in {before} "
              f"of {len(pieces)} rounds, in the first piece after it in {first}, in the last in {end}; "
              f"left out {len(out)}{': ' if out else ''}{', '.join(out)}")
    if last:
        print(f"the last processor of the server had stopped {min(last)} to {max(last)} us before the copying began, "
              f"in {len(last)} rounds")
    sys.exit(worst)


main()
