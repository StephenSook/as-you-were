#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""five.py against a virtual server, for practice: what practice.py of rented-9 leaves out, and the drive has fewer writes on their way."""
import sys

import practice  # noqa: F401  (it changes real.py for a virtual server)
import five as ways

ways.LEAST = 2
if __name__ == "__main__":
    sys.exit(ways.main())
