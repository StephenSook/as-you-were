# What a caller outside sees when nobody answers for a machine's public port any more: silence, or a reset that
# ends its connection for good. One line of JSON per try.
#
#   silence.py <address> <tcp port> <machine> <file> <case> -- <on the machine's server> [-- <where vx is>]
#   silence.py facts <folder of a round> <commit> <the command that made it>      writes facts.txt there
#
# Each of the two is a command that runs its last word as a shell line there; one server may be both.
# Cases: "stopped" (the monitor is frozen, then let go on), "killed" (the monitor is killed), "ended" (virtax stops
# the machine), "removed" (virtax stops it and then removes it, and the port that pointed at it stays), "off" (the
# machine's server loses its power: the shell line in SILENCE_OFF is run here).
# In each: a connection made before, then one line on it and a new connection, at once and again later.
import json
import os
import socket
import subprocess
import sys
import time


def main(address, port, machine, out, case, remote, control):
    rows = []
    began = time.monotonic()

    def on_server(line):
        return subprocess.run(remote + [line], capture_output=True, text=True, timeout=120).stdout.strip()

    def with_vx(line):
        return subprocess.run(control + [line], capture_output=True, text=True, timeout=120).stdout.strip()

    def note(what, **more):
        phase = with_vx(f"vx machine get {machine} --json | jq -r .phase")
        more["s_since_start"] = round(time.monotonic() - began, 1)
        rows.append({"case": case, "what": what, **more, "virtax_says_then": phase})
        print(json.dumps(rows[-1]), flush=True)

    def said(connection, seconds):
        started = time.monotonic()
        connection.settimeout(seconds)
        try:
            connection.sendall(b"1\n")
            got = connection.recv(64)
            saw = "an answer" if got else "the end of the connection"
        except (socket.timeout, TimeoutError):
            saw = "silence"
        except ConnectionResetError:
            saw = "a reset"
        except OSError as error:
            saw = f"an error: {error.strerror}"
        return {"saw": saw, "after_ms": round((time.monotonic() - started) * 1000)}

    def fresh(seconds):
        started = time.monotonic()
        try:
            socket.create_connection((address, int(port)), timeout=seconds).close()
            saw = "a connection"
        except (socket.timeout, TimeoutError):
            saw = "silence"
        except ConnectionRefusedError:
            saw = "a reset"
        except OSError as error:
            saw = f"an error: {error.strerror}"
        return {"saw": saw, "after_ms": round((time.monotonic() - started) * 1000)}

    for _ in range(600):
        try:
            old = socket.create_connection((address, int(port)), timeout=5)
            break
        except OSError:
            time.sleep(0.1)
    else:
        raise SystemExit("the machine's program does not listen")
    note("a line on the connection while all is well", **said(old, 5))
    monitor = "$(/root/save-cost busy /run/virtax/vmm/*.sock | cut -d' ' -f1)"
    pid = on_server(f"ss -xlpH | grep -F {monitor} | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2")
    if case == "stopped":
        on_server(f"kill -STOP {pid}")
    elif case == "killed":
        on_server(f"kill -KILL {pid}")
    elif case == "ended":
        # ignored: virtax may say that the machine is stopped already; what the caller then sees is the result
        with_vx(f"vx machine stop {machine} --force > /dev/null 2>&1 || true")
    elif case == "removed":
        with_vx(f"vx machine stop {machine} --force --wait; vx machine remove {machine}")
        there = with_vx("vx port list --json")
        if not any(row["port"] == int(port) for row in json.loads(there)["ports"]):
            raise SystemExit("the port went with the machine, so this case has nothing to ask")
        if with_vx(f"vx machine get {machine} --json"):
            raise SystemExit("the machine is still there")
    elif case == "off":
        subprocess.run(os.environ["SILENCE_OFF"], shell=True, check=False, timeout=120)
    else:
        raise SystemExit("what is " + case)
    time.sleep(0.5)
    note("a line on the old connection, 0.5 s after", pid_found=bool(pid), **said(old, 8))
    note("a new connection", **fresh(8))
    note("a second line on the old connection", **said(old, 8))
    if case == "stopped":
        on_server(f"kill -CONT {pid}")
        note("a line on the old connection after the monitor goes on", **said(old, 8))
    else:
        # What virtax's own state says changes with time: try again when it had time to notice.
        for wait in (20, 40) if case == "off" else (20,):
            time.sleep(wait)
            note(f"a new connection, {wait} s later", **fresh(8))
            note("and a line on the old connection", **said(old, 8))
    with open(out, "a") as raw:
        raw.write("".join(json.dumps(row) + "\n" for row in rows))


def facts(folder, commit, run):
    # The numbers that a public text may name: how long the silence was each time before the caller gave up, and
    # how many resets a caller saw.
    with open(f"{folder}/seen.jsonl", encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    silent = [row["after_ms"] // 1000 for row in rows if row["saw"] == "silence"]
    resets = sum(row["saw"] == "a reset" for row in rows)
    if not rows:
        raise SystemExit("nothing was seen, so there is no number to name")
    name = os.path.basename(folder)
    with open(f"{folder}/facts.txt", "w", encoding="utf-8", newline="\n") as f:
        found = [{"id": f"{name}-resets", "value": resets, "unit": "resets that a caller saw", "n": len(rows), "worst": resets}]
        if silent:
            found.insert(0, {"id": f"{name}-silence", "value": min(silent), "unit": "s of silence each time before the caller gave up",
                             "n": len(silent), "worst": max(silent)})
        for fact in found:
            f.write("FACT " + json.dumps({**fact, "commit": commit, "run": run}) + "\n")


if __name__ == "__main__":
    if sys.argv[1] == "facts":
        facts(sys.argv[2].rstrip("/"), sys.argv[3], sys.argv[4])
        raise SystemExit(0)
    cut = sys.argv.index("--")
    rest = sys.argv[cut + 1:]
    if "--" in rest:
        main(*sys.argv[1:cut], rest[:rest.index("--")], rest[rest.index("--") + 1:])
    else:
        main(*sys.argv[1:cut], rest, rest)
