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
 5. Right before the order, when the machines are ready and the moment has come, it looks once more whether a safety check has failed since the round
    began ($LIVE/safety.txt). Then no crash is ordered, and the round did not begin. That my computer still sees the console is asked right before
    that by real.py itself: a new mark has to be heard on it.

That there is one crash and not two is said to round.py with --crashes 1, and the settings of the server come from $SERVER_JSON, as it wants
them. $PROGRAMS is the folder of round.py."""
import os
from pathlib import Path
import signal
import sys
import time

sys.path[0] = os.environ["PROGRAMS"]
import round as mine  # noqa: E402

real, trial = mine.real, mine.trial
AT = int(os.environ["CRASH_AT"])
PORT = "port-not-known.txt"
TOLD, told = 5, []
real_port, real_falls = real.Real.port, real.Real.falls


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


def falls(self, n, processor):
    if os.path.lexists(Path(os.environ["LIVE"]) / "safety.txt"):
        raise real.Incomplete("no crash is ordered: a safety check failed after the round had begun")
    return real_falls(self, n, processor)


real.Real.moment, real.Real.port, real.Real.falls, real.ORDERS = moment, port, falls, Path(os.environ["ORDERS"])
if __name__ == "__main__":
    signal.signal(signal.SIGTERM, told_to_end)
    try:
        code = mine.main()
    finally:
        if told:
            sys.exit(TOLD)
    sys.exit(code)
