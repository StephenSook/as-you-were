#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""trial.py against a virtual server, for practice: what practice.py of rented-9 leaves out, and that server has no such network card."""
import sys

import practice  # noqa: F401  (it changes real.py for a virtual server)
import trial

trial.ports = lambda kernel: []
if __name__ == "__main__":
    sys.exit(trial.real.main())
