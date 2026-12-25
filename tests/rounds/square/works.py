"""works.py <folder of square.sh>: for each state and each kind of work one block: how long it took, the exits of the machine by
the server's KVM, by reason those that the KVM below handed on to the server and all that it saw, the registers (MSR) written
and read most, the processor time of the busiest units on the server, and how long the server's processors ran below. Per
second of the work, so that a state that took longer does not look busier for that alone. Nothing is judged here."""
import json
import pathlib
import sys
from collections import Counter

# What KVM on AMD calls an exit (arch/x86/include/uapi/asm/svm.h).
NAMES = {0x4e: "fault", 0x60: "interrupt", 0x61: "nmi", 0x64: "window", 0x6e: "rdtsc", 0x72: "cpuid", 0x77: "pause", 0x78: "halt",
         0x79: "invlpg", 0x7a: "invlpga", 0x7b: "port", 0x7c: "msr", 0x80: "vmrun", 0x81: "vmmcall", 0x82: "vmload", 0x83: "vmsave",
         0x84: "stgi", 0x85: "clgi", 0x87: "rdtscp", 0x89: "wbinvd", 0x8d: "xsetbv", 0x400: "page", 0x401: "avic", 0x402: "avic-no"}
folder = pathlib.Path(sys.argv[1])


def reason(key):
    number = int(key.rsplit(":", 1)[1], 16)
    return NAMES.get(number) or (f"cr{number:#x}" if number < 0x20 else f"{number:#x}")


def most(all_, start, n, per, name=lambda key: key.split(":", 1)[1]):
    found = Counter({name(k): v for k, v in all_.items() if k.startswith(start)}).most_common(n)
    return ", ".join(f"{k} {v / per:.0f}" for k, v in found) or "-"


for file in sorted(folder.glob("*/rows.jsonl")):
    rows = [json.loads(line) for line in file.open()]
    for name in sorted({r["name"] for r in rows}):
        for what in ("rest", "start", "answer", "write", "loop"):
            mine = [r for r in rows if r["name"] == name and r["what"] == what]
            if not mine:
                continue
            server, below = Counter(), Counter()
            for r in mine:
                server.update(r["server"])
                below.update(r["runner"])
            s = sum(r["took_ns"] for r in mine) / 1e9
            said = ""
            if what == "loop":
                said = f"; one turn of the loop {sum(r['said'][1] for r in mine) / sum(r['said'][0] for r in mine):.0f} ns"
            elif what in ("start", "write", "answer"):
                each = sorted(x / 1e6 for r in mine for x in r["said"])
                said = f"; middle {each[len(each) // 2]:.1f} ms, longest {each[-1]:.1f} ms, {len(each)} times"
            print(f"{file.parent.name} {name} {what}: {s:.1f} s{said}")
            print(f"    each second, by the server's KVM: exits {server['exits'] / s:.0f}, halts {server['halt_exits'] / s:.0f}, "
                  f"faults taken {server['pf_taken'] / s:.0f}, emulated {server['insn_emulation'] / s:.0f}, others' exits {server['others_exits'] / s:.0f}")
            print(f"    handed on to the server: {most(below, 'kvm_nested_vmexit:', 6, s, reason)}")
            print(f"    all exits below: {most(below, 'kvm_exit:', 8, s, reason)}")
            print(f"    registers written: {most(below, 'msr_write:', 6, s)}; read: {most(below, 'msr_read:', 4, s)}")
            print(f"    units, ms of processor each second: {most(server, 'unit_', 6, s * 1000, lambda key: key[5:])}")
            print(f"    the server's processors below: ran {below['ran_ns'] / s / 1e6:.0f} ms each second, waited {below['waited_ns'] / s / 1e6:.1f}; "
                  f"the server itself worked {server['server_work'] / s:.0f} ticks each second")
