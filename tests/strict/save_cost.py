# drive: one question to the machine (write N pages), then one save, again and again. sum: the raw lines counted.
import json
import re
import socket
import subprocess
import sys
import time
from pathlib import Path


def drive(address, port, pages, saves, out, command):
    for _ in range(600):  # its program needs a moment until it listens
        try:
            connection = socket.create_connection((address, int(port)), timeout=60)
            break
        except OSError:
            time.sleep(0.1)
    else:
        raise SystemExit("the machine's program does not listen")
    asker = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    with connection, open(out, "x") as raw:
        guest = connection.makefile("rw")

        def step(word, n):
            guest.write(f"{n}\n")
            guest.flush()
            count = guest.readline().strip()
            asker.stdin.write(word + "\n")
            line = asker.stdout.readline()
            if not line:
                raise SystemExit("the asker on the server ended")
            return count, line

        step("written", 0)  # what was written before this series is not its matter
        for _ in range(5):
            step("save", int(pages))
        for _ in range(int(saves)):
            count, line = step("save", int(pages))
            raw.write(json.dumps({"asked_pages": int(pages), "guest_count": int(count), **json.loads(line)}) + "\n")
    asker.stdin.write("quit\n")
    asker.wait(timeout=30)


def at(values, share):
    values = sorted(values)
    return values[round(share * (len(values) - 1))] if values else None


def summed(folder):
    folder = Path(folder)
    print("asked pages | saves | pages told (middle) | pause us | state us | state bytes | written us | go on us | whole us    (middle / worst 1 %)")
    for file in sorted(folder.glob("saves-*.jsonl"), key=lambda f: int(f.stem.split("-")[1])):
        every = [json.loads(line) for line in file.read_text().splitlines()]
        rows = [row for row in every if "broken" not in row]
        broken = len(every) - len(rows)
        both = lambda key: f"{at([r[key] for r in rows], 0.5)} / {at([r[key] for r in rows], 0.99)}"
        print(f"{rows[0]['asked_pages']} | {len(rows)} | {at([r['pages'] for r in rows], 0.5)} | {both('pause_us')} | {both('save_us')} | "
              f"{at([r['state_bytes'] for r in rows], 0.5)} | {both('written_us')} | {both('resume_us')} | {both('whole_us')}"
              + (f" | {broken} more broken by the worker, left out" if broken else ""))
    lines = (folder / "vmm-steps.txt").read_text().splitlines() if (folder / "vmm-steps.txt").exists() else []
    steps = {}
    for line in lines:
        pairs = [(name, int(took)) for name, took in re.findall(r"(\w[\w.:-]*)=(\d+)", line)]
        names = [name for name, _ in pairs]
        if "quiesce" not in names:
            continue
        quiet = names.index("quiesce")
        state = 0
        for place, (name, took) in enumerate(pairs):
            if name == "pause":
                key = "stop the processors (the Pause order before)"
            elif place < quiet:
                key = f"quiet the device {name} (all devices at once, inside the next line)"
            elif name.startswith("cpu"):
                key = f"read processor {name[3:]} (inside 'processors')"
            else:
                key = {"quiesce": "quiet all devices", "save": "read the devices", "processors": "read all processors",
                       "chips": "read the interrupt chips", "assets": "name the machine's files", "encode": "encode the state"}.get(name, name)
                state += took
            steps.setdefault(key, []).append(took)
        steps.setdefault("THE STATE AS THE VMM COUNTS IT (devices, processors, chips, files, encoding)", []).append(state)
    print(f"the vmm's own word on its steps (Vm::save_timed), {len(lines)} states, us middle / worst 1 %:")
    for name, took in steps.items():
        print(f"  {name}: {at(took, 0.5)} / {at(took, 0.99)}")


if __name__ == "__main__":
    if sys.argv[1] == "drive":
        cut = sys.argv.index("--")
        drive(*sys.argv[2:cut], sys.argv[cut + 1:])
    elif sys.argv[1] == "sum":
        summed(sys.argv[2])
    else:
        raise SystemExit("drive <address> <port> <pages> <saves> <file> -- <command> | sum <folder>")
