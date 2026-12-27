"""What a second Linux used at the most, as one line for tests/qemu/size.jsonl.

memory.py <file> <name of the round> <MiB asked with crashkernel=> <machines on the server when it crashed>

The file was written in the second Linux: "M <seconds> <fields of /proc/meminfo>" twice a second, and once
"K <min_free_kbytes> ... <n> processors; <its command line>".
"""
import hashlib
import json
import re
import sys

file, name, asked, machines = sys.argv[1:]
with open(file, "rb") as source:
    raw = source.read()
lines = raw.decode().splitlines()
memory = [dict(field.split("=") for field in line.split()[2:]) for line in lines if line.startswith("M ")]
told = next(line for line in lines if line.startswith("K "))
least = min(int(fields["MemAvailable"]) for fields in memory)
# Above 4 GiB Linux sets 256 MiB more aside, below it, for old devices.
low = 256 if int(re.search(r"elfcorehdr=(\w+)", told)[1], 16) >= 1 << 32 else 0


def gib(mark):
    area = re.search(rf"memmap=(\d+)M{mark}", told)
    return int(area[1]) // 1024 if area else 0


print(json.dumps({
    "round": name,
    "asked": int(asked),
    "low": low,
    "region": gib(r"\$"),
    "keep": gib("!"),
    "machines": int(machines),
    "processors": int(re.search(r"(\d+) processors", told)[1]),
    "measured": len(memory),
    "least_available_kib": least,
    "used": int(asked) + low - least // 1024,
    "sha256": hashlib.sha256(raw).hexdigest(),
}))
