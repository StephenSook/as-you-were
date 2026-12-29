# SPDX-License-Identifier: Apache-2.0
"""What the live page may show of a server's console: the lines of SHOWN as they are, and no others."""
import re

SHOWN = (r"sysrq: Trigger a crash", r"Kernel panic - not syncing: .*", r"raise-first: all \d+ processors of the dead Linux stopped.*",
         r"raise-next: +\d+ ms machine mch_[0-9a-f]+ goes on", r"raise-first: it went on in a second Linux with .*")
STAMP = r"(?:\[ *\d+\.\d+\] )?"
# An address of a server has no place on a public page. None of these lines has one, and one that does is left out: an address with four
# numbers, the hardware address of a card, and an address with colons (eight groups, or fewer with "::" in it).
ADDRESS = re.compile(r"\d+\.\d+\.\d+\.\d+|(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}|(?<![\w:])(?=[0-9a-f:]*::|(?:[0-9a-f]{1,4}:){7})[0-9a-f:]{2,}", re.I)


def shown(console):
    every = [line.rstrip() for line in console.replace("\r", "").replace("\0", "").split("\n")]
    return [line for line in every if any(re.fullmatch(STAMP + one, line) for one in SHOWN) and not ADDRESS.search(line)]
