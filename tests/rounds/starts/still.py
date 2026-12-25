# Runs as root on a server with one machine that has fallen silent, before anything is stopped. It asks the machine over its own
# network card and says what still moves on the way of a question and of its answer. It changes nothing in the machine and starts
# nothing in it but one shell through `vx machine exec`, which goes neither over that card nor over a drive.
#
#   python3 -I stands_still.py [<seconds of watching, 8>]
import glob
import os
import pathlib
import re
import struct
import subprocess
import sys
import time

seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 8


def read(path):
    return pathlib.Path(path).read_text(errors="replace")


def say(what, text=""):
    print(f"=== {time.strftime('%T', time.gmtime())} {what}\n{text}".rstrip(), flush=True)


def run(line, most=20):
    try:
        done = subprocess.run(["bash", "-c", line], capture_output=True, text=True, errors="replace", timeout=most, check=False)
        return done.stdout + done.stderr + (f"--- code {done.returncode}\n" if done.returncode else "")
    except subprocess.TimeoutExpired as over:
        return (over.stdout or b"").decode(errors="replace") + f"--- no end after {most} s\n"


class Types:
    """Where the parts of the running kernel's structures lie, from its own type information."""

    def __init__(self, modules):
        self.members, self.sizes = {}, {}
        base = self.read("/sys/kernel/btf/vmlinux", 1, b"")
        for module in modules:
            self.read(f"/sys/kernel/btf/{module}", *base)

    def read(self, path, first, words):
        data = pathlib.Path(path).read_bytes()
        head, types, types_size, names, names_size = struct.unpack_from("<4x5I", data)
        words, at, end, one = words + data[head + names:head + names + names_size], head + types, head + types + types_size, first
        name = lambda where: words[where:words.index(b"\0", where)].decode()
        extra = {1: 4, 3: 12, 14: 4, 17: 4}
        each = {4: 12, 5: 12, 6: 8, 13: 8, 15: 12, 19: 12}
        while at < end:
            called, info, long = struct.unpack_from("<3I", data, at)
            kind, count = info >> 24 & 31, info & 0xFFFF
            if kind == 4 and called:
                parts = {}
                for n in range(count):
                    part, _, offset = struct.unpack_from("<3I", data, at + 12 + 12 * n)
                    parts[name(part)] = (offset & 0xFFFFFF if info >> 31 else offset) // 8
                self.members.setdefault(name(called), parts)
                self.sizes.setdefault(name(called), long)
            at += 12 + extra.get(kind, 0) + each.get(kind, 0) * count
            one += 1
        return one, words

    def __call__(self, struct_name, part):
        return self.members[struct_name][part]


monitors = [int(re.search(r"/(\d+)-\d+$", d).group(1)) for d in glob.glob("/sys/kernel/debug/kvm/*-*") if re.search(r"/\d+-\d+$", d)]
if not monitors:
    sys.exit("no machine runs here, or /sys/kernel/debug is not mounted")
pid = monitors[0]
tap = next((line.split()[1] for f in glob.glob(f"/proc/{pid}/fdinfo/*") for line in read(f).splitlines() if line.startswith("iff:")), None)
machine = run("vx machine list --json | jq -r '.machines[] | select(.phase == \"running\") | .id' | head -1").strip()
inner = run(f"vx machine get {machine} --json | jq -r '.shape.devices[] | select(.kind == \"net\") | .address' | head -1").strip()
say("the machine", f"{machine}, its monitor is {pid} of {monitors}, its card is {tap}, its address is {inner}")


def counts():
    found = {}
    for path in glob.glob(f"/sys/kernel/debug/kvm/{pid}-*/**", recursive=True):
        name = path.split("/", 6)[-1]
        if os.path.isfile(path) and "hist" not in name:
            try:
                found[name] = int(read(path))
            except (OSError, ValueError):
                pass
    for name in ("rx_packets", "tx_packets", "tx_dropped", "rx_dropped"):
        found[f"card {name}"] = int(read(f"/sys/class/net/{tap}/statistics/{name}")) if tap else -1
    for task in glob.glob(f"/proc/{pid}/task/*"):
        stat = read(f"{task}/stat")
        rest = stat.rsplit(") ", 1)[1].split()
        found[f"ticks of {stat.split('(', 1)[1].rsplit(')', 1)[0]} {os.path.basename(task)}"] = int(rest[11]) + int(rest[12])
    return found


types = Types(["kvm", "vhost", "vhost_net"])
vq = lambda part: types("vhost_virtqueue", part)
rings = types("vhost_net", "vqs")
ring = types.members["vhost_net_virtqueue"]
whole = types.sizes["vhost_net_virtqueue"]
regs = lambda at: f"+{at}(+{types('kvm_lapic', 'regs')}(+{types('kvm_vcpu', 'arch') + types('kvm_vcpu_arch', 'apic')}($arg1)))"
trace = "/sys/kernel/tracing"
one = f"{trace}/instances/stands-still"


def write(path, text, more=os.O_TRUNC):
    # Not with open(path, "a"): that asks for the end of the file, and the file of the probes has none.
    file = os.open(path, os.O_WRONLY | more)
    try:
        os.write(file, text.encode())
    finally:
        os.close(file)


def queue(which):
    """What a queue looks like when the server's side begins to work on it (0 to receive, 1 to send): how far the machine has
    offered buffers, how far they are taken, how far given back, and up to which one the machine was told by an interrupt. The
    index of what is given back is read where the machine reads it, too."""
    at = lambda part: f"+{rings + which * whole + ring['vq'] + vq(part)}($arg1)"
    return (f"offered=+u2({at('avail')}):u16 taken={at('last_avail_idx')}:u16 given_back={at('last_used_idx')}:u16 "
            f"used_index=+u2({at('used')}):u16 told={at('signalled_used')}:u16")


probes = [
    f"p:still/receive vhost_net:handle_rx {queue(0)}",
    f"p:still/send vhost_net:handle_tx {queue(1)}",
    # KVM asks this each time it is about to let a processor sleep.
    f"p:still/sleeps kvm:kvm_arch_vcpu_runnable processor=+{types('kvm_vcpu', 'vcpu_id')}($arg1):s32 "
    + " ".join(f"{name}{n}={regs(at + 16 * n)}:x32" for name, at in (("waits", 0x200), ("served", 0x100)) for n in range(8)),
]
os.makedirs(one, exist_ok=True)
failed = []
for probe in probes:
    try:
        write(f"{trace}/kprobe_events", probe + "\n", os.O_APPEND)
    except OSError as error:
        failed.append(f"{probe.split()[0]}: {error}")
say("what cannot be watched", "\n".join(failed) or "nothing")
write(f"{one}/buffer_size_kb", "16384")
watched = ["kvm/kvm_apic_accept_irq", "kvm/kvm_msi_set_irq", "kvm/kvm_inj_virq", "kvm/kvm_eoi", "kvm/kvm_vcpu_wakeup", "kvm/kvm_msr",
           "kvm/kvm_exit", "kvm/kvm_halt_poll_ns"] + [f"still/{p.split()[0].split('/')[1]}" for p in probes]
before = counts()
packets = subprocess.Popen(["timeout", str(seconds + 1), "tcpdump", "-nni", "any", "-tttt", "-c", "400", f"host {inner}"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
for event in watched:
    try:
        write(f"{one}/events/{event}/enable", "1")
    except OSError as error:
        print(f"not watched: {event}: {error}")
answered = run(f"ping -c {seconds - 2} -W 1 {inner}", seconds + 5)
time.sleep(1)
write(f"{one}/tracing_on", "0")
after = counts()
lines = read(f"{one}/trace").splitlines()
for event in watched:
    if os.path.exists(f"{one}/events/{event}/enable"):
        write(f"{one}/events/{event}/enable", "0")
os.rmdir(one)
for probe in probes:
    try:
        write(f"{trace}/kprobe_events", "-:" + probe.split()[0][2:] + "\n", os.O_APPEND)
    except OSError:
        pass  # it was not made

say("1 and 2, packets at the server's own cards and at the machine's", packets.communicate()[0])
say("the machine asked over its card by its own server", answered)
say(f"what moved in {seconds} s", "\n".join(f"{k}: {before.get(k)} {after[k]}, {after[k] - before.get(k, 0):+d}" for k in sorted(after)
                                        if after[k] != before.get(k) or k.startswith(("card", "ticks"))))
kinds = {}
for line in lines:
    found = re.search(r": (\w+): (.*)", line)
    if found and not line.startswith("#"):
        key = found.group(1)
        extra = re.search(r"(?:vec|vector|irq|IRQ)[ =](\d+|0x[0-9a-f]+)", found.group(2)) if key not in ("kvm_exit", "kvm_msr") else \
            re.search(r"reason (\w+)|(msr_\w+ [0-9a-f]+)", found.group(2))
        kinds[key + (" " + extra.group(0) if extra else "")] = kinds.get(key + (" " + extra.group(0) if extra else ""), 0) + 1
say("3 to 6, how often each thing was seen: the queues, the interrupts, the machine's own clock (msr 6e0 or its timer's vector)",
    "\n".join(f"{n:7d} {k}" for k, n in sorted(kinds.items(), key=lambda x: -x[1])))


def vectors(line, name):
    words = [int(word, 16) for word in re.findall(rf" {name}\d=(0x[0-9a-f]+)", line)]
    return [32 * n + bit for n, word in enumerate(words) for bit in range(32) if word >> bit & 1]


for kind in ("receive", "send", "sleeps", "kvm_inj_virq", "kvm_eoi", "kvm_exit"):
    last = [line for line in lines if f": {kind}: " in line][-12:]
    if kind == "sleeps":
        last = [f"{line.split(' waits0=')[0]} interrupts that wait: {vectors(line, 'waits')}, being served: {vectors(line, 'served')}"
                for line in last]
    say(f"the last of {kind}", "\n".join(re.sub(r" \(\w+\+0x0/\w+ \[\w+\]\)", "", line) for line in last))
say("in the machine, by a way that needs neither its card nor a drive", run(
    f"timeout 20 vx machine exec {machine} -- sh -c '" + r"""cat /proc/uptime /proc/loadavg; grep -E "virtio|LOC|RES|CAL" /proc/interrupts
sleep 2; cat /proc/uptime; grep -E "virtio|LOC|RES|CAL" /proc/interrupts; cat /proc/net/tcp /proc/net/softnet_stat
for p in /proc/[0-9]*; do line=$(tr "\0" " " < $p/cmdline | cut -c1-60); [ -z "$line" ] || echo "${p#/proc/} $line $(cut -d" " -f3,14,15 $p/stat) $(cat $p/wchan) $(cat $p/syscall)"; done""" + "'", 25))
say("done")
