#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One round under the live page: round.py as it is in results/rented-13, with these differences and nothing else. slot.py starts it.

 1. The crash comes at the moment of the slot ($CRASH_AT, in seconds since 1970), and not 5 seconds after the machines are found to work. When
    they are ready later than that, it comes after those 5 seconds as there.
 2. The list of the orders is one of its own ($ORDERS), so that the crashes of that series do not count here.

 3. While a port is being opened, and until the server has said that it is open for the one caller alone, a file in the round's folder says that
    this is not known (PORT). So it stays there when anything breaks in between.
 4. When it is told to end (SIGTERM), that is a loss like any other one, and the loop puts away what it can. The second time does nothing. Its code
    is TOLD then, whoever told it, so that slot.py does not take it for a round that came to its end.
 5. Right before the order, when the machines are ready and the moment has come, `why_not` asks once more what slot.py asked before the round: whether a
    safety check has failed since, whether my computer still signs, and whether the hashes of the private words are there. It also asks whether
    slot.py and the look at the console are still there ($ALIVE). Without them nobody would write down what came of the crash. When one of these is
    not so, no crash is ordered, and the round did not begin.
 6. It writes three files into the round's folder. ordered.txt says what is wanted. Then it asks all of that once more, because the disk can take its
    time. When nothing speaks against it, it writes sent.txt and orders the crash. For that file it does not wait for the disk, or the last look would
    be old again: the file is there also when this program is killed. When it has seen the panic, it writes panicked.txt.

That there is one crash and not two is said to round.py with --crashes 1, and the settings of the server come from $SERVER_JSON, as it wants
them. $PROGRAMS is the folder of round.py."""
import os
from pathlib import Path
import select
import signal
import sys
import time

sys.path[0] = os.environ["PROGRAMS"]
import round as mine  # noqa: E402

sys.path.append(str(Path(__file__).resolve().parent))
import now as page  # noqa: E402  (with a name of its own: real.py has a `now` too)
import private  # noqa: E402

real, trial = mine.real, mine.trial
AT = int(os.environ["CRASH_AT"])
PORT = "port-not-known.txt"
TOLD, told = 5, []
real_port, real_falls, real_crash = real.Real.port, real.Real.falls, trial.real_crash


def moment(self, number, before):
    return real.now() + max(round((AT - time.time()) * 1e9), 5 * 10**9), trial.ORDER[number - 1]


def port(self, machine):
    mark = Path(self.folder) / PORT
    mark.write_text(f"{machine}\n", encoding="utf-8")
    its = real_port(self, machine)  # It comes back only when the port is open for the one caller alone.
    mark.unlink()
    return its


def told_to_end(*_):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    told.append(True)
    raise real.Loss("it was told to end, because it took too long or because slot.py ended")


def alive():
    """Whether slot.py and the look at the console are both there. $ALIVE has a pidfd for each, which the system makes readable when that program has ended,
    also when it was killed. Without them, or on a system that has none, the answer is no."""
    files = [int(one) for one in os.environ.get("ALIVE", "").split(",") if one]
    return hasattr(os, "pidfd_open") and len(files) == 2 and not select.select(files, [], [], 0)[0]


def why_not():
    live = Path(os.environ["LIVE"])
    if why := page.stopped([], live):
        return why
    if not page.signs(live, time.time()):
        return "my computer does not sign the logins on the console any more"
    try:
        private.hashes()
    except private.NoList as no:
        return str(no)
    return None if alive() else "slot.py or its look at the console is not there any more"


def falls(self, n, processor):
    if why := why_not():
        raise real.Incomplete(f"no crash is ordered: {why}")
    return real_falls(self, n, processor)


def note(self, name, wait=True):
    with (Path(self.folder) / name).open("a", encoding="utf-8") as file:
        file.write(time.strftime("%FT%TZ\n", time.gmtime()))
        file.flush()
        if wait:
            os.fsync(file.fileno())


def ordered(self, n, processor):
    note(self, "ordered.txt")
    if why := why_not():
        self.crashed = False  # The loop says so before it orders. Nothing has crashed, so the round did not begin.
        raise real.Incomplete(f"no crash is ordered: {why}")
    note(self, "sent.txt", wait=False)
    seen = real_crash(self, n, processor)  # It comes back when the panic is on the console.
    note(self, "panicked.txt")
    return seen


real.Real.moment, real.Real.port, real.Real.falls, trial.real_crash, real.ORDERS = moment, port, falls, ordered, Path(os.environ["ORDERS"])
if __name__ == "__main__":
    signal.signal(signal.SIGTERM, told_to_end)
    try:
        code = mine.main()
    finally:
        if told:
            sys.exit(TOLD)
    sys.exit(code)
