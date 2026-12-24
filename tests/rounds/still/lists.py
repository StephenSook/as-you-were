#!/usr/bin/env python3
"""How long a crash would start no second Linux while `raise grow` works. With each block of memory the kernel writes its
list for that Linux anew. Until it is done it holds a lock, and a crash then finds that taken and starts nothing
(kernel/crash_core.c, crash_handle_hotplug_event and __crash_kexec in Linux 7.0).

Usage: lists.py begin | end     around `raise grow`, as root. `end` prints the sum."""

import re
import sys
from pathlib import Path

TRACE = Path("/sys/kernel/tracing")
WHERE = "crash_handle_hotplug_event"
LINE = re.compile(r"-(\d+)\s.*?\s(\d+)\.(\d{6}): (list_begin|list_end): ")


def spans(text):
    """The time of each one, in microseconds. One that began and did not end is an error: the sum would be too small."""
    begun, all_of_them = {}, []
    for process, seconds, micros, what in LINE.findall(text):
        now = int(seconds) * 1_000_000 + int(micros)
        if (what == "list_begin") == (process in begun):
            raise ValueError(f"{what} of {process} without its other half")
        if what == "list_begin":
            begun[process] = now
        else:
            all_of_them.append(now - begun.pop(process))
    if begun or not all_of_them:
        raise ValueError(f"{len(begun)} did not end, {len(all_of_them)} did")
    return all_of_them


def main():
    events = TRACE / "kprobe_events"
    enable = TRACE / "events/kprobes/enable"
    if sys.argv[1:] == ["begin"]:
        events.write_text(f"p:list_begin {WHERE}\nr:list_end {WHERE}\n")
        (TRACE / "trace").write_text("")
        enable.write_text("1")
    elif sys.argv[1:] == ["end"]:
        enable.write_text("0")
        text = (TRACE / "trace").read_text()
        events.write_text("")
        found = spans(text)
        print(f"lists: {len(found)} times, the longest {max(found)} us, together {sum(found)} us")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
