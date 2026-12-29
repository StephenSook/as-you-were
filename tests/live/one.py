#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One round under the live page: round.py as it is in results/rented-13, with two differences and nothing else. slot.py starts it.

 1. The crash comes at the moment of the slot ($CRASH_AT, in seconds since 1970), and not 5 seconds after the machines are found to work. When
    they are ready later than that, it comes after those 5 seconds as there.
 2. The list of the orders is one of its own ($ORDERS), so that the crashes of that series do not count here.

That there is one crash and not two is said to round.py with --crashes 1, and the settings of the server come from $SERVER_JSON, as it wants
them. $PROGRAMS is the folder of round.py."""
import os
from pathlib import Path
import sys
import time

sys.path[0] = os.environ["PROGRAMS"]
import round as mine  # noqa: E402

real, trial = mine.real, mine.trial
AT = int(os.environ["CRASH_AT"])


def moment(self, number, before):
    return real.now() + max(round((AT - time.time()) * 1e9), 5 * 10**9), trial.ORDER[number - 1]


real.Real.moment, real.ORDERS = moment, Path(os.environ["ORDERS"])
if __name__ == "__main__":
    sys.exit(mine.main())
