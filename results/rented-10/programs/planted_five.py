#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""five.py against a virtual server, with a planted fault: the console shows the first line of a death, and nothing dies. So neither
connection has a silence. The loop has to say after its 20 s that the callers did not notice the crash."""
import sys

import practice  # noqa: F401  (it changes real.py for a virtual server)
import five as ways

ways.Way.order = lambda self, processor: "echo '<0>Kernel panic - not syncing: die: right before a write (planted)' > /dev/kmsg; sleep 1"
if __name__ == "__main__":
    sys.exit(ways.main())
