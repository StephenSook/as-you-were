"""On the computer under the server, as root: traced.py <process of the server's QEMU> <its QMP socket>. For each line that comes in, one line of
JSON goes out: how often its processors have left the server or a machine in it, for each reason, by this computer's own KVM, how
often such a reason was handed on to the server's KVM, and how long the threads of these processors ran and waited."""
import json
import pathlib
import re
import socket
import sys

process, door = sys.argv[1:]
with socket.socket(socket.AF_UNIX) as asked:
    asked.settimeout(20)
    asked.connect(door)
    lines = asked.makefile("rw")
    lines.readline()
    for command in "qmp_capabilities", "query-cpus-fast":
        lines.write(json.dumps({"execute": command}) + "\n")
        lines.flush()
        while "return" not in (said := json.loads(lines.readline())):
            if "error" in said:
                raise SystemExit(f"{command}: {said['error']}")
threads = {str(one["thread-id"]) for one in said["return"]}
# An instance of its own: nobody else's tracing is touched. The count is kept in the kernel, so no event is copied out.
place = pathlib.Path("/sys/kernel/tracing/instances/ayw-look")
place.mkdir(exist_ok=True)
EVENTS = {"kvm_exit": "exit_reason", "kvm_nested_vmexit": "exit_reason", "kvm_nested_vmexit_inject": "exit_code"}
WHAT = {event: f"hist:keys=common_pid,{key}:size=8192" for event, key in EVENTS.items()}
LINE = re.compile(r"^\{ common_pid: +(\d+), exit_(?:reason|code): +(\d+) \} hitcount: +(\d+)", re.M)


def count():
    said = {}
    for event in EVENTS:
        text = (place / "events/kvm" / event / "hist").read_text()
        for pid, reason, many in LINE.findall(text):
            if pid in threads:
                name = f"{event}:{int(reason):#x}"
                said[name] = said.get(name, 0) + int(many)
        dropped = re.search(r"Dropped: (\d+)", text)
        if dropped is None or dropped[1] != "0":
            raise SystemExit(f"{event}: {'no count' if dropped is None else dropped[0]}")
    for thread in threads:
        ran, waited, _ = (pathlib.Path(f"/proc/{process}/task/{thread}/schedstat").read_text()).split()
        said["ran_ns"], said["waited_ns"] = said.get("ran_ns", 0) + int(ran), said.get("waited_ns", 0) + int(waited)
    with open("/proc/stat") as f:
        said["steal"] = int(f.readline().split()[8])
    return said


try:
    for event, what in WHAT.items():
        (place / "events/kvm" / event / "trigger").write_text(what)
    for _ in sys.stdin:
        print(json.dumps(count()), flush=True)
finally:
    for event, what in WHAT.items():
        (place / "events/kvm" / event / "trigger").write_text(f"!{what}")
