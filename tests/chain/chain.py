#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One server, one machine and two connections from outside, and crash after crash with no restart in between.

  chain.py plan [--seed <n>] [--crashes <n>]
        What the seed says of each crash: how long after the one before, and on which processor. The number is of four, and is
        taken from as many as the server has then.
  chain.py run <new folder> --server <n> [--seed <n>] [--crashes <n>]
        The Linux of the server panics, the second Linux runs the machine on, `raise grow` takes the dead one's memory and loads
        the next second Linux, and then that Linux panics. The next crash comes when the seed says so, and later when the server
        does not call itself protected yet. One that does not within PROTECTED seconds is not crashed, and the row ends there.
  chain.py run <new folder> --server <n> --beacon <folder> [--crashes <n>] [--hours <h>]
        The same, and a public beacon says when each crash comes and on which processor, not a seed (beacon.py). Each draw is
        in draws.jsonl. With --hours no draw begins later than that after the start of the row, and then it ends as planned.
  chain.py control <new folder> --server <n>
        Two crashes, and before the second one the next second Linux is taken out again. So the first has to be held, and with the
        second the start of the machine and both connections have to be lost.
  chain.py planted <new folder> --server <n>
        One crash, and a second one has to come by itself before the next second Linux is loaded: second-panic.sh has planted it.
        So the start of the machine and both connections have to be lost, as in a control.
  chain.py check <folder>
        The loop's own count, once more from the files.

What a fault is, how the machine and its two callers work and what the exit codes mean is in ../hundred/loop.py, whose loop this
is with another round. Beside that each Linux is asked for its memory, its processors and what stays away
(../rounds/next/whole.py). A server that is not whole again is no loss of the machine: the row goes on, and whole.txt says it."""
import argparse
import json
import os
from pathlib import Path
import random
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "hundred"), str(HERE.parent / "rounds/next"), str(HERE.parent / "rounds"), str(HERE)]
import beacon  # noqa: E402
import loop as hundred  # noqa: E402
import whole  # noqa: E402
from elsewhere import Incomplete, now, on, part, tree, virtual  # noqa: E402
from loop import NONE, Loss, utc  # noqa: E402

PAUSES, PROCESSORS = (45, 75), 4  # s from one crash to the next, and how many processors the server has before the first one
# In seconds: how long a server may take after a crash until it calls itself protected again, and then until it is whole.
PROTECTED, WHOLE = 240, 60
# What a control leaves out before its second crash. Then the server restarts as it would with virtax alone.
LEAVES_OUT = "systemctl stop raise-watch.timer; sysctl -qw kernel.panic=2; /usr/lib/raise/raise disarm; grep -qx 0 /sys/kernel/kexec_crash_loaded"
LOADED = "/usr/lib/raise/raise loaded 2>&1; echo $?; cut -d' ' -f1 /proc/uptime"


def plan(seed, crashes):
    """For each crash the pause since the one before in seconds, and a processor."""
    draw = random.Random(seed)
    return [(draw.randint(*PAUSES), draw.randrange(PROCESSORS)) for _ in range(crashes)]


class Row(hundred.Loop):
    def __init__(self, folder, args):
        super().__init__(folder, args)
        (folder / "looks").mkdir()
        self.n, self.linuxes = args.server, []

    def loaded(self):
        """The words of `raise loaded`, whether it says yes, and how long that Linux had run then."""
        *said, code, up = self.until("raise loaded can be asked", lambda: on(self.n, LOADED, 60), 60).splitlines()
        return said, code == "0", float(up)

    def look(self, number):
        """Keeps what this Linux has. Waits a while for all of it, and says what is still wrong then."""
        end = time.monotonic() + WHOLE
        while True:
            its = json.loads(self.until("the server says what it has", lambda: on(self.n, "python3 -I - look", 60, input=Path(whole.__file__).read_text()), 60))
            sizes = {one["boot"]: one["block"] for one in [*self.linuxes, its]}
            wrong, away = whole.wrong(self.linuxes[0], its, sizes) if self.linuxes else ([], 0)
            if not wrong or time.monotonic() > end:
                break
            time.sleep(1)
        self.linuxes.append(its)
        (self.folder / "looks" / f"{number}.json").write_text(json.dumps(its) + "\n")
        return its, wrong, away

    def moment(self, number, before):
        """When the next crash is due, and the processor that was drawn for it: by the seed, or by the public beacon."""
        if self.args.beacon is None:
            pause, processor = plan(self.args.seed, self.args.rounds)[number - 1]
            return before + pause * 10**9, processor
        at, its = beacon.draw(self.args.beacon, number, self.still)
        self.save("draws.jsonl", its)
        return now() + round((at - time.time()) * 1e9), its["processor"]

    def round(self, number, due, drawn):
        """Plays one crash, and says when it was."""
        began, control = now(), self.args.what == "control"
        if not self.loaded()[1]:
            raise (Loss if self.crashed else Incomplete)(f"the server is not protected before crash {number}")
        has = int(on(self.n, "nproc"))
        processor = drawn % has
        self.args.what = "run"  # The first crash of a control is as any other one.
        if control and number == self.args.rounds:
            if not self.args.planted:
                on(self.n, LEAVES_OUT)
            self.args.what = "control"
        while now() < due:
            self.still()
            time.sleep(0.05)
        late, before, load = (now() - due) / 1e9, self.caller.own.count, os.getloadavg()
        panic, silent, quiet, goes_on, took = self.falls(self.n, processor)
        self.args.what = "control" if control else "run"

        def step(name):
            took[name] = round((now() - panic) / 1e6)
        first, there, up = self.loaded()
        step("asked")
        words = first
        while not there:
            if (now() - panic) / 1e9 > PROTECTED:
                raise Loss(f"the server is not protected {PROTECTED} s after crash {number}: {' '.join(words)}")
            self.still()
            time.sleep(0.2)
            words, there, up = self.loaded()
        step("protected")
        worker = self.facts["A"]["worker"]
        self.until("the server's worker runs again", lambda: self.health(worker) == "alive", 120)
        self.until("the cluster has the machine there", lambda: self.on_worker(worker), 60)
        step("in_cluster")
        its, wrong, away = self.look(number)
        step("whole")
        self.looked()
        self.held(number, "A", "after its comeback")
        row = dict(crash=number, processor=processor, of=has, panic_utc=utc(panic), late_s=round(late, 1), silent_ms=silent, listener_silent_ms=quiet, goes_on_ms=goes_on,
                   first_word=first, protected_up_s=up, after_panic_ms=took, processors=its["processors"], memory_kb=its["total_kb"],
                   away_mib=None if away is None else round(away, 1), left=(its["grown"] or {}).get("left"), wrong=wrong, ways=its["ways"],
                   lines=[before, self.caller.own.count], said=self.listener.own.count, up_s=self.caller.own.up, looks=self.caller.own.looks,
                   connections=[one.port for one in self.watched], whole_s=round((now() - began) / 1e9, 1), load=[round(one, 2) for one in load])
        self.rounds.append(row)
        self.save("rounds.jsonl", row)
        text = (f"{number:3}  panic {row['panic_utc']} on processor {processor} of {has}, silent {silent:,} and {quiet:,} ms, protected again after {took['protected'] / 1000:.1f} s, "
                f"{its['processors']} processors, {its['total_kb'] >> 10:,} MiB, {'nobody knows how much' if away is None else f'{away:,.0f} MiB'} stays away, "
                f"lines to {row['lines'][1]:,} and {row['said']:,}, up {row['up_s']:,.0f} s" + (f". NOT WHOLE: {'; '.join(wrong)}" if wrong else ""))
        print(text, flush=True)
        with (self.folder / "rounds.txt").open("a") as file:
            file.write(text + "\n")
        for one in self.watched:
            one.forget(panic)
        return panic

    def run(self):
        self.consoles["A"], self.facts["A"] = self.ends(self.n), part(self.n, "facts")
        if self.facts["A"]["second"] != "1" or not self.facts["A"]["keeps"]:
            raise Incomplete("the server has no second Linux of ours that waits")
        if NONE not in self.status(self.n)["lines"]:
            raise Incomplete("the server keeps machines of somebody else, perhaps of an earlier start of this program")
        its, _, _ = self.look(0)
        if " raise.boot=" in its["line"]:
            raise Incomplete("the server has crashed since its last start, and a row begins with the Linux of a start")
        self.meta.update(utc=time.strftime("%FT%TZ", time.gmtime()), what=self.args.what, seed=self.args.seed, beacon=self.args.beacon and beacon.URL, hours=self.args.hours, crashes_asked=self.args.rounds, server=self.facts["A"],
                         tree=tree(), load_before=os.getloadavg(), first=dict(boot=its["boot"], line=its["line"], memory_kb=its["total_kb"], processors=its["processors"]))
        self.make(self.facts["A"]["worker"])
        self.meta.update(machine=self.machine, start=self.caller.own.who, connections=[one.port for one in self.watched])
        before = began = now()
        for number in range(1, self.args.rounds + 1):
            if self.args.hours and now() - began >= self.args.hours * 3600 * 10**9:
                break
            before = self.round(number, *self.moment(number, before))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    does = p.add_subparsers(dest="what", required=True)
    draws = argparse.ArgumentParser(add_help=False)
    draws.add_argument("--seed", type=int, default=1)
    draws.add_argument("--crashes", type=int, default=10, dest="rounds", metavar="N")
    plays = argparse.ArgumentParser(add_help=False)
    plays.add_argument("folder", type=Path)
    plays.add_argument("--server", required=True)
    does.add_parser("plan", parents=[draws])
    runs = does.add_parser("run", parents=[plays, draws])
    runs.add_argument("--beacon", type=Path)
    runs.add_argument("--hours", type=float)
    does.add_parser("control", parents=[plays])
    does.add_parser("planted", parents=[plays])
    does.add_parser("check").add_argument("folder", type=Path)
    args = p.parse_args()
    if args.what == "plan":
        print("\n".join(f"{number:3}  pause {pause} s, processor {processor}" for number, (pause, processor) in enumerate(plan(args.seed, args.rounds), 1)))
        return 0
    if args.what == "check":
        found = [hundred.again(args.folder, name) for name in hundred.CONNECTIONS]
        print("\n".join(text for text, _ in found))
        return 0 if all(good for _, good in found) else 1
    args.planted = args.what == "planted"
    if args.what in ("control", "planted"):
        args.what, args.seed, args.rounds, args.without, args.beacon, args.hours = "control", 1, 1 if args.planted else 2, "second", None, None
    if args.beacon:
        args.seed = None
    if not (args.server.isdigit() and virtual()):
        p.error("only a virtual server of tests/qemu/server.sh: the machine's port is open to everybody who can reach it")
    args.servers, args.desk = [args.server], args.server
    os.umask(0o077)
    hundred.Loop = Row  # Its `run` makes one of these, ends it, counts its lines and says how it ended.
    return hundred.run(args.folder, args)


if __name__ == "__main__":
    sys.exit(main())
