#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""tests/chain/beacon.py check, for a server that has 12 processors before its first crash and not 4. draws.py <folder of a part> [--ask]

It also names each round that was not used (unused-draws.jsonl): only an answer other than "not there yet" may be the reason."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(one / "tests/chain") for one in (HERE, *HERE.parents) if (one / "tests/chain/beacon.py").exists()][:1]
import beacon  # noqa: E402

beacon.PROCESSORS = 12
unused, faults = Path(sys.argv[1]) / "unused-draws.jsonl", 0
for one in map(json.loads, unused.read_text().splitlines()) if unused.exists() else ():
    right = one["before"] != beacon.TOO_EARLY and beacon.drawn(one["signature"]) == (one["pause"], one["processor"])
    faults += not right
    print(f"not used, before crash {one['crash']}: round {one['round']}, of which the beacon said {one['before']} before its time" + ("" if right else ". WRONG"))
sys.argv[1:1] = ["check"]
sys.exit(beacon.main() or bool(faults))
