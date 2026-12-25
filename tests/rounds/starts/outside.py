"""outside.py <folder of the server>: a server that no login reaches any more, looked at through its QEMU. First the registers
of its processors three times and their interrupt controllers, then what its Linux says of itself on its console, asked by the
kernel's magic keys over the serial line. An interrupt that cannot be masked is the very last thing: it may end that Linux."""
import json
import pathlib
import socket
import sys
import time

folder = pathlib.Path(sys.argv[1])
orders = socket.socket(socket.AF_UNIX)
orders.settimeout(30)
orders.connect(str(folder / "qmp"))
lines = orders.makefile("rw")
lines.readline()


def order(what, **more):
    lines.write(json.dumps({"execute": what, "arguments": more}) + "\n")
    lines.flush()
    while True:
        said = json.loads(lines.readline() or '{"error": "the connection ended"}')
        if "error" in said or "return" in said:
            return said.get("return", said)


def ask(line):
    said = order("human-monitor-command", **{"command-line": line})
    print(f"=== {time.strftime('%T', time.gmtime())} {line}\n{said}", flush=True)


order("qmp_capabilities")
ask("info status")
for _ in range(3):
    ask("info registers -a")
    time.sleep(1)
for processor in range(len(order("query-cpus-fast"))):
    ask(f"info lapic {processor}")
ask("info irq")
console = folder / "console.txt"
began = console.stat().st_size
with socket.socket(socket.AF_UNIX) as keys:
    keys.connect(str(folder / "console"))
    # 9: all that it says goes to the console. l: where each processor is. t: all threads. w: those that wait for a drive.
    for key, seconds in ("9", 1), ("l", 5), ("t", 20), ("w", 5):
        print(f"=== {time.strftime('%T', time.gmtime())} break and {key}: {order('chardev-send-break', id='console')}", flush=True)
        time.sleep(0.2)
        keys.sendall(key.encode())
        time.sleep(seconds)
print(f"=== {time.strftime('%T', time.gmtime())} an interrupt that cannot be masked: {order('inject-nmi')}", flush=True)
time.sleep(10)
print(f"=== its console since the first key\n{console.read_bytes()[began:].decode(errors='replace')}")
