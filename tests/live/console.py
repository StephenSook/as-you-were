# SPDX-License-Identifier: Apache-2.0
"""What the live page may show of a server's console: the lines of SHOWN as they are, and no others. Each has its whole end here, and each end
was seen on a real server in results/. So a name or an address that a kernel puts behind such words is not shown, and neither is a line that
says more of a machine than that it goes on."""
import re

MACHINE = r"mch_[0-9a-f]+"
SHOWN = (r"sysrq: Trigger a crash", r"Kernel panic - not syncing: (?:sysrq triggered crash|Fatal exception|Hard LOCKUP|NMI: Not continuing)",
         r"raise-first: all \d+ processors of the dead Linux stopped, \d+ ms ago; processor \d+ had crashed",
         rf"raise-next: +\d+ ms machine {MACHINE} goes on", r"raise-first: it went on in a second Linux with \d+ of \d+ machines")
# Where a server always says its own name: the prompt for a login, which is on the console in 59 of the 60 rounds of results/rented-10 to rented-12, and
# all that a usual start says.
LOGIN = (r"Ubuntu \S+ (?:LTS )?\S+ tty\w+", r"\S+ login:")
USUAL = "Command line: BOOT_IMAGE="
STAMP = r"(?:\[ *\d+\.\d+\] )?"
# An address of a server has no place on a public page. None of these lines has one, and one that does is left out: an address with four
# numbers, with dots or with hyphens, the hardware address of a card in its three forms, and an address with colons, wherever it stands.
ADDRESS = re.compile(r"\d+\.\d+\.\d+\.\d+|(?<!\d)\d{1,3}(?:[-_]\d{1,3}){3}(?!\d)|(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}|(?:[0-9a-f]{4}\.){2}[0-9a-f]{4}|::|(?:[0-9a-f]{1,4}:){7}[0-9a-f]", re.I)


def lines(console):
    return [line.rstrip() for line in console.replace("\r", "").replace("\0", "").split("\n")]


def shown(console):
    return [line for line in lines(console) if any(re.fullmatch(STAMP + one, line) for one in SHOWN) and not ADDRESS.search(line)]


def unasked(console):
    """All that the console said but where a server always says its own name. news.py looks for the private words in it. None of it is shown for that."""
    before = []
    for line in lines(console):
        if USUAL in line:
            break
        if not any(re.fullmatch(one, line) for one in LOGIN):
            before.append(line)
    return "\n".join(before)
