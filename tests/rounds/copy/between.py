"""between.py <file of copy.sh for one machine>: its first two lines are what server_numbers.py said before the order for the
machine and after its first answer. Says in one line: KVM's counts for the machine at its first answer, the server's
processor ticks in between by kind, and the units that used most processor time in between. Nothing is judged."""
import json
import sys

lines = open(sys.argv[1], encoding="utf-8", errors="replace").read().splitlines()
try:
    before, after = json.loads(lines[0]), json.loads(lines[1])
except (IndexError, ValueError):
    print("the numbers of its start were not read")
    raise SystemExit(0)
KVM = ("exits", "irq_exits", "halt_exits", "io_exits", "mmio_exits", "pf_taken", "pf_fixed", "insn_emulation", "irq_injections",
       "signal_exits", "host_state_reload")
kvm = ", ".join(f"{name} {after[name]}" for name in KVM if after.get(name))
ticks = ", ".join(f"{kind} {after[f'cpu_{kind}'] - before[f'cpu_{kind}']}"
                  for kind in ("user", "system", "idle", "iowait", "irq", "softirq", "steal", "guest"))
used = sorted(((after[name] - before.get(name, 0), name[5:]) for name in after if name.startswith("unit_")), reverse=True)
units = ", ".join(f"{name} {usec / 1000:.0f}" for usec, name in used[:7] if usec > 0)
assets = [line.split() for line in lines if line.startswith("asset ")]
right = sum(1 for words in assets if words[1] in (words[3], f"asset-{words[3]}"))
kept = f"|kept assets that hold what their names say: {right} of {len(assets)}" if assets else ""
print(f"KVM's counts for it: {kvm or 'none'}|the server's ticks: {ticks}|units, ms of processor: {units}{kept}")
