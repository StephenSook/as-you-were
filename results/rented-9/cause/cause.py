#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""After the row of results/rented-9 was lost with its second crash: some more ordered crashes, not counted, to find the cause. real.py as it
was in that row, both machines, the load and the looks too, with these differences and nothing else:

 1. The processor of each crash is not drawn but taken from ORDER, and the wait is 5 s. The first one of a start is that of a usual Linux.
 2. At most ten crashes in all (orders-cause.txt). It ends at the first comeback that fails, as the row did, and may be started again."""
import os
import sys
from pathlib import Path

import real
from real import now

ORDER = [int(one) for one in os.environ["ORDER"].split(",")]
real.ORDERS = Path(real.HERE) / "orders-cause.txt"
real.MOST["row"] = 10


def moment(self, number, before):
    real.time.sleep(1)
    return now() + 5 * 10**9, ORDER[number - 1]


real.Real.moment = moment
if __name__ == "__main__":
    sys.exit(real.main())
