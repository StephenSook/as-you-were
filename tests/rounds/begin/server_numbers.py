"""On the server, as root. For each line that comes in, one line of JSON goes out.
The process of a machine's monitor, or "-" for none: all numbers that KVM has for that machine, the exits of all other machines, and what the
server itself has counted: interrupts by their kind, changes from one program to another, what was taken from it (steal), and
the processor time of each unit.
"loop": how many ns one turn of an empty loop took on this server just now."""
import glob
import json
import sys
import time


def number(path):
    try:
        with open(path) as f:
            return int(f.read())
    except (OSError, ValueError):
        return None


def kvm(pid):
    said, others = {}, 0
    for folder in glob.glob("/sys/kernel/debug/kvm/[0-9]*-*"):
        if folder.rsplit("/", 1)[1].split("-")[0] != pid:
            others += number(f"{folder}/exits") or 0
            continue
        for path in glob.glob(f"{folder}/*"):
            n = number(path)
            if n is not None:
                said[path.rsplit("/", 1)[1]] = n
    if not said and pid != "-":
        raise SystemExit(f"KVM knows no machine of process {pid}")
    return said | {"others_exits": others}


def server():
    said = {}
    with open("/proc/stat") as f:
        for line in f:
            name, *all_ = line.split()
            if name == "cpu":
                said["server_steal"], said["server_work"] = int(all_[7]), sum(map(int, all_[:3])) + sum(map(int, all_[5:7]))
                # All of the line, in ticks: who had the processors.
                for kind, ticks in zip(("user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal", "guest"), all_):
                    said[f"cpu_{kind}"] = int(ticks)
            elif name in ("intr", "ctxt"):
                said[f"server_{name}"] = int(all_[0])
    with open("/proc/interrupts") as f:
        f.readline()
        for line in f:
            name, *all_ = line.split()
            many = sum(int(x) for x in all_ if x.isdigit())
            # Those of cards have numbers for names. Which card it is says the last word.
            name = f"card:{all_[-1]}" if name[:-1].isdigit() else name[:-1]
            said[f"irq_{name}"] = said.get(f"irq_{name}", 0) + many
    # The server's own drives: writes done, sectors written, ms spent writing, flushes and ms spent on them.
    with open("/proc/diskstats") as f:
        for line in f:
            word = line.split()
            if len(word) >= 20 and not word[2].startswith(("loop", "ram")):
                for kind, at in (("reads", 3), ("read_ms", 6), ("writes", 7), ("sectors_written", 9), ("write_ms", 10), ("flushes", 18), ("flush_ms", 19)):
                    said[f"drive_{word[2]}_{kind}"] = int(word[at])
    # The processor time of each unit, in microseconds: who of ours is busy beside the machine.
    for path in ["/sys/fs/cgroup/cpu.stat"] + glob.glob("/sys/fs/cgroup/*/cpu.stat") + glob.glob("/sys/fs/cgroup/*/*/cpu.stat"):
        try:
            with open(path) as f:
                used = f.readline().split()
        except OSError:
            continue
        if used[:1] == ["usage_usec"]:
            said["unit_" + (path[len("/sys/fs/cgroup/"):-len("/cpu.stat")] or "all")] = int(used[1])
    return said


def loop(seconds=0.5):
    n, began = 0, time.monotonic_ns()
    while time.monotonic_ns() - began < seconds * 1e9:
        for _ in range(10000):
            n += 1
    return (time.monotonic_ns() - began) / n


if __name__ == "__main__":
    for line in sys.stdin:
        print(json.dumps({"loop_ns": loop()} if line == "loop\n" else kvm(line.strip()) | server()), flush=True)
