"""On a computer whose processor is by AMD, as root: numbers.py <seconds> <file> [--threads]. Counts how often a processor of a virtual
computer ran under a number that KVM had given to it for another real processor, or that another one held at that moment.

KVM gives each of them a number (ASID) on the real processor on which it runs, and the real processor keeps what it knows of
addresses under that number. Linux without bf260dc9e7b8 ("KVM: SVM: Trigger new ASID allocation in both VMCBs on pCPU switch",
CVE-2026-99346) can keep the number of one real processor on another one. This only reads: nothing of KVM or of a machine is
changed. But each run of a processor takes a little longer while it counts. Where a field lies is read from the kernel's own
description of its types. One line of JSON goes to the file every ten seconds, each with the sums since the start.

A second file, <file>.threads, has a line for each second: how often each processor of the server ran, whether it was in a
machine of that server, and for each thread of its QEMU its state and how long it ran. When a server falls silent, that says
whether its processors slept, ran in a circle, or waited for QEMU. Every ten seconds the line has the stack of each thread too.
With --threads nothing is counted: only these lines are written, and no run of a processor takes longer.
"""
import glob
import json
import os
import pathlib
import re
import signal
import struct
import subprocess
import sys
import time

ROOM = {1: (4, 0), 3: (12, 0), 4: (0, 12), 5: (0, 12), 6: (0, 8), 13: (0, 8), 14: (4, 0), 15: (0, 12), 17: (4, 0), 19: (0, 12)}
NOTHING_MORE = {2, 7, 8, 9, 10, 11, 12, 16, 18}


def opened(name):
    data = pathlib.Path("/sys/kernel/btf", name).read_bytes()
    magic, _, _, head, types, types_long, words, words_long = struct.unpack_from("<HBBIIIII", data)
    if magic != 0xEB9F:
        raise SystemExit(f"{name}: these are no types that this program can read")
    return data[head + types:head + types + types_long], data[head + words:head + words + words_long]


def fields(module, wanted):
    """{structure: {field: its place in bytes}} for the wanted structures of this module"""
    words = opened("vmlinux")[1]
    types, more = opened(module)
    words += more
    name = lambda at: words[at:words.index(b"\0", at)].decode()
    found, at = {}, 0
    while at < len(types):
        called, info, _ = struct.unpack_from("<III", types, at)
        kind, many = info >> 24 & 31, info & 0xFFFF
        at += 12
        if kind == 4 and name(called) in wanted:
            members = [struct.unpack_from("<III", types, at + 12 * i) for i in range(many)]
            found[name(called)] = {name(m[0]): (m[2] & 0xFFFFFF if info >> 31 else m[2]) // 8 for m in members}
        if kind not in ROOM and kind not in NOTHING_MORE:
            raise SystemExit(f"{module}: a type of kind {kind}, which this program does not know")
        one, each = ROOM.get(kind, (0, 0))
        at += one + each * many
    return found


PROGRAM = """
kprobe:svm_vcpu_run {
  $c = *(uint64 *)(arg0 + CURRENT);
  @who[tid] = arg0; @before[tid] = *(uint64 *)($c + GENERATION); @on[tid] = (int64)*(int32 *)($c + CPU);
}
kretprobe:svm_vcpu_run /@who[tid]/ {
  $s = @who[tid]; $c = *(uint64 *)($s + CURRENT); $number = *(uint32 *)($s + ASID); $generation = *(uint64 *)($c + GENERATION);
  @runs = count(); @each[tid] = count(); @highest = max($number);
  if (@last[$s] != cpu + 1) { @moved = count(); @last[$s] = cpu + 1; }
  if (@on[tid] != (int64)cpu || @before[tid] != $generation) { @given = count(); @home[$s] = cpu + 1; }
  else if (@home[$s] != 0 && @home[$s] != cpu + 1) { @elsewhere = count(); }
  if (@generation[cpu, $number] != $generation) { @generation[cpu, $number] = $generation; @holder[cpu, $number] = $s; }
  else if (@holder[cpu, $number] != $s) { @shared = count(); }
}
interval:s:1 { print(@each); clear(@each); printf("SECOND\\n"); }
interval:s:10 { print(@runs); print(@moved); print(@given); print(@elsewhere); print(@shared); print(@highest); printf("NOW\\n"); }
END { clear(@each); clear(@who); clear(@before); clear(@on); clear(@last); clear(@home); clear(@generation); clear(@holder); }
"""


def read(file):
    try:
        return pathlib.Path(file).read_text()
    except OSError:
        return ""  # ignored: that thread or that server has just ended


def threads(each, whole):
    """Each thread of each server's QEMU now: its name, state, the milliseconds that it ran and waited since it began"""
    processors = {read(file).strip(): file.split("/")[-2] for file in glob.glob("/sys/kernel/debug/kvm/*/vcpu*/pid")}
    found = {}
    for process in {file.split("/")[-1].split("-")[0] for file in glob.glob("/sys/kernel/debug/kvm/*-*")}:
        for task in glob.glob(f"/proc/{process}/task/*"):
            thread, stat, ran = task.split("/")[-1], read(f"{task}/stat"), read(f"{task}/schedstat").split()
            if not stat or len(ran) < 2:
                continue
            found[thread] = {"name": processors.get(thread) or stat[stat.index("(") + 1:stat.rindex(")")], "state": stat[stat.rindex(")") + 2],
                             "ran_ms": int(ran[0]) // 10**6, "waited_ms": int(ran[1]) // 10**6}
            if thread in processors:
                found[thread]["runs"] = each.get(thread, 0)
            if whole:
                found[thread]["stack"] = [line.split("] ")[-1] for line in read(f"{task}/stack").splitlines()[:12]]
    inside = {file.split("/")[-2]: read(file).strip() for file in glob.glob("/sys/kernel/debug/kvm/*/vcpu*/guest_mode")}
    kept = {name: read(file).strip() for name in ("exits", "halt_exits", "halt_wakeup", "irq_injections", "nested_run")
            for file in glob.glob(f"/sys/kernel/debug/kvm/*-*/{name}")}
    return {"inside": inside, "kvm": kept, "threads": found}


def only_threads(seconds, file):
    going, second = [True], 0
    for end in signal.SIGTERM, signal.SIGINT, signal.SIGALRM:
        signal.signal(end, lambda *_: going.clear())
    signal.alarm(seconds)
    with open(file, "x", buffering=1) as out, open(f"{file}.threads", "x", buffering=1) as beside:
        out.write(json.dumps({"process": os.getpid(), "ready": "it counts nothing"}) + "\n")
        while going:
            second += 1
            beside.write(json.dumps({"at": round(time.time(), 2), **threads({}, second % 10 == 0)}) + "\n")
            time.sleep(1)
        out.write(json.dumps({"ended": 0}) + "\n")


def main(seconds, file):
    of = fields("kvm_amd", {"vcpu_svm", "kvm_vmcb_info"})
    svm, info = of["vcpu_svm"], of["kvm_vmcb_info"]
    places = {"CURRENT": svm["current_vmcb"], "ASID": svm["asid"], "GENERATION": info["asid_generation"], "CPU": info["cpu"]}
    program = re.sub(r"\b(" + "|".join(places) + r")\b", lambda m: str(places[m[0]]), PROGRAM)
    with open(file, "x", buffering=1) as out, open(f"{file}.threads", "x", buffering=1) as beside:
        note = lambda what: out.write(json.dumps({"at": round(time.time(), 1), **what}) + "\n")
        note({"process": os.getpid(), "kernel": pathlib.Path("/proc/sys/kernel/osrelease").read_text().strip(), "places": places})
        tool = subprocess.Popen(["bpftrace", "-e", program], env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "BPFTRACE_MAX_MAP_KEYS": "500000"},
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        stop = lambda *_: tool.send_signal(signal.SIGINT)
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        signal.signal(signal.SIGALRM, stop)
        signal.alarm(seconds)
        sums = dict.fromkeys(("runs", "moved", "given", "elsewhere", "shared", "highest"), 0)
        each, second = {}, 0
        for line in tool.stdout:
            if found := re.match(r"@each\[(\d+)\]: (\d+)$", line):
                each[found[1]] = int(found[2])
                continue
            if line.strip() == "SECOND":
                second += 1
                if second == 1:
                    note({"ready": "it counts"})
                beside.write(json.dumps({"at": round(time.time(), 2), **threads(each, second % 10 == 0)}) + "\n")
                each = {}
                continue
            if found := re.match(r"@(\w+): (\d+)$", line):
                sums[found[1]] = int(found[2])
            elif line.strip() and line.strip() != "NOW":
                note({"tool": line.strip()})
            if line.strip() == "NOW":
                note(sums)
        note({**sums, "ended": tool.wait()})


if __name__ == "__main__":
    (only_threads if sys.argv[3:] == ["--threads"] else main)(int(sys.argv[1]), sys.argv[2])
