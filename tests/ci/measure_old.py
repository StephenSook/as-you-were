# SPDX-License-Identifier: Apache-2.0
"""Puts an old way back into the worker: measure_old.py <1 to 4>.

  1  the worker does not look at its entry in the cluster      3  a server without a region looks too
  2  it sends the same numbers with each report                4  a small region counts in the steps of a large one"""
import sys

SRC = 'virtax/worker/bin/src/'
OLD = {
    '1': (SRC + 'real.rs', "            .and_then(|member| crate::measure::recorded::off(member, &told));",
          "            .and_then(|member| crate::measure::recorded::off(member, &told))\n            .filter(|_| false);"),
    '2': (SRC + 'measure/recorded.rs', "        off.filter(|off| taken.as_ref() != Some(off))", "        off"),
    '3': (SRC + 'measure.rs', "                Kept::Nothing => cluster.usage(usage).await,\n                Kept::NotHeard | Kept::Region(_) => {",
          "                Kept::Nothing | Kept::NotHeard | Kept::Region(_) => {"),
    '4': (SRC + 'measure/recorded.rs', "    let step = (told.memory_total / STEPS).min(LONGEST);", "    let _ = STEPS;\n    let step = LONGEST;"),
}
path, new, old = OLD[sys.argv[1]]
text = open(path, newline='', encoding='utf-8').read()
assert text.count(new) == 1, (path, text.count(new))
open(path, 'w', newline='', encoding='utf-8').write(text.replace(new, old))
