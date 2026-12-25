"""between.py <file of begin.sh for one machine> <what the machine said of its disks>: the first two lines of the file are
what server_numbers.py said before the order for the machine and after its first answer. Says in one line: what the machine's
own Linux counted for its disks, the same for the server's drives in between, the server's processor ticks by kind, the units
that used most processor time, and KVM's counts for the machine. Nothing is judged."""
import json
import sys

lines = open(sys.argv[1], encoding="utf-8", errors="replace").read().splitlines()
try:
    before, after = json.loads(lines[0]), json.loads(lines[1])
except (IndexError, ValueError):
    print("the numbers of its start were not read")
    raise SystemExit(0)
try:
    disks = json.load(open(sys.argv[2], encoding="utf-8"))
except (OSError, ValueError):
    disks = {}
# /sys/block/<disk>/stat: reads, merged, sectors, ms; writes, merged, sectors, ms; ...; flushes and their ms at 15 and 16.
inside = "; ".join(
    f"{name} reads {s[0]} in {s[3]} ms, writes {s[4]} in {s[7]} ms" + (f", flushes {s[15]} in {s[16]} ms" if len(s) > 16 else "")
    for name, s in disks.items() if int(s[0]) or int(s[4])) or "not read"
drives = {}
for name, value in after.items():
    if name.startswith("drive_"):
        drive, kind = name[6:].split("_", 1)
        moved = value - before.get(name, 0)
        if moved:
            drives.setdefault(drive, {})[kind] = moved
below = "; ".join(
    f"{drive} writes {d.get('writes', 0)} in {d.get('write_ms', 0)} ms, flushes {d.get('flushes', 0)} in {d.get('flush_ms', 0)} ms, "
    f"reads {d.get('reads', 0)} in {d.get('read_ms', 0)} ms" for drive, d in sorted(drives.items())) or "none moved"
KVM = ("exits", "irq_exits", "halt_exits", "io_exits", "mmio_exits", "pf_taken", "pf_fixed", "insn_emulation", "irq_injections",
       "signal_exits", "host_state_reload")
kvm = ", ".join(f"{name} {after[name]}" for name in KVM if after.get(name))
ticks = ", ".join(f"{kind} {after[f'cpu_{kind}'] - before[f'cpu_{kind}']}"
                  for kind in ("user", "system", "idle", "iowait", "irq", "softirq", "steal", "guest"))
used = sorted(((after[name] - before.get(name, 0), name[5:]) for name in after if name.startswith("unit_")), reverse=True)
units = ", ".join(f"{name} {usec / 1000:.0f}" for usec, name in used[:7] if usec > 0)
exits = after.get("exits", 0)
ticks_of = next((line.split()[1:] for line in lines if line.startswith("monitor ")), [])
if len(ticks_of) == 3 and exits:
    in_code, in_kernel, as_machine = (int(x) for x in ticks_of)
    monitor = (f"|the monitor's ticks: {in_code} in its code ({as_machine} of them the machine), {in_kernel} in the server's kernel; "
               f"for each exit {in_code * 10000 / exits:.0f} us and {in_kernel * 10000 / exits:.0f} us")
else:
    monitor = "|the monitor's ticks were not read"
print(f"the machine's disks: {inside}|the server's drives: {below}|the server's ticks: {ticks}|units, ms of processor: {units}"
      f"|KVM's counts for it: {kvm or 'none'}{monitor}")
