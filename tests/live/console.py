# SPDX-License-Identifier: Apache-2.0
"""What the live page may show of a server's console: the lines of SHOWN as they are, and no others. Each has its whole end here, and each end
was seen on a real server in results/. So a name or an address that a kernel puts behind such words is not shown, and neither is a line that
says more of a machine than that it goes on."""
import re

MACHINE = r"mch_[0-9a-f]+"
SHOWN = (r"sysrq: Trigger a crash", r"Kernel panic - not syncing: (?:sysrq triggered crash|Fatal exception|Hard LOCKUP|NMI: Not continuing)",
         r"raise-first: all \d+ processors of the dead Linux stopped, \d+ ms ago; processor \d+ had crashed",
         rf"raise-next: +\d+ ms machine {MACHINE} goes on", r"raise-first: it went on in a second Linux with \d+ of \d+ machines")
# The prompt for a login, which is on the console in 59 of the 60 rounds of results/rented-10 to rented-12. The server says its own name there.
LOGIN = (r"(Ubuntu \d+\.\d+(?:\.\d+)? LTS )(\S+)( ttyS\d+)", r"()(\S+)( login:)")
STAMP = r"(?:\[ *\d+\.\d+\] )?"
# An address of a server has no place on a public page. None of these lines has one, and one that does is left out: an address with four
# numbers, with dots or with hyphens, the hardware address of a card in its three forms, and an address with colons, wherever it stands.
ADDRESS = re.compile(r"\d+\.\d+\.\d+\.\d+|(?<!\d)\d{1,3}(?:[-_]\d{1,3}){3}(?!\d)|(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}|(?:[0-9a-f]{4}\.){2}[0-9a-f]{4}|::|(?:[0-9a-f]{1,4}:){7}[0-9a-f]", re.I)


def lines(console):
    return [line.rstrip() for line in console.replace("\r", "").replace("\0", "").split("\n")]


def shown(console):
    return [line for line in lines(console) if any(re.fullmatch(STAMP + one, line) for one in SHOWN) and not ADDRESS.search(line)]


def unasked(console, own):
    """All that the console said, without the server's own name in its prompt and nowhere else. news.py looks for the private words in it. `own` says
    whether a name is that one."""
    every = []
    for line in lines(console):
        found = next(filter(None, (re.fullmatch(one, line) for one in LOGIN)), None)
        every.append(found[1] + found[3] if found and own(found[2]) else line)
    return "\n".join(every)
