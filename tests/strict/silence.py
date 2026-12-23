# What a caller outside sees when nobody answers for a machine's public port any more: silence, or a reset that
# ends its connection for good. One line of JSON per try.
#
#   silence.py <address> <tcp port> <machine> <file> <case> -- <command that runs its last word as a shell line on the server>
#
# Cases: "stopped" (the monitor is frozen, then let go on), "killed" (the monitor is killed), "ended" (virtax stops
# the machine). In each: a connection made before, then one line on it, then a new connection.
import json
import socket
import subprocess
import sys
import time


def main(address, port, machine, out, case, remote):
    rows = []

    def on_server(line):
        return subprocess.run(remote + [line], capture_output=True, text=True, timeout=120).stdout.strip()

    def note(what, **more):
        phase = on_server(f"vx machine get {machine} --json | jq -r .phase")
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
        on_server(f"vx machine stop {machine} --force > /dev/null 2>&1 || true")
    else:
        raise SystemExit("what is " + case)
    time.sleep(0.5)
    note("a line on the old connection, 0.5 s after", pid_found=bool(pid), **said(old, 8))
    note("a new connection", **fresh(8))
    note("a second line on the old connection", **said(old, 8))
    if case == "stopped":
        on_server(f"kill -CONT {pid}")
        note("a line on the old connection after the monitor goes on", **said(old, 8))
    with open(out, "a") as raw:
        raw.write("".join(json.dumps(row) + "\n" for row in rows))


if __name__ == "__main__":
    cut = sys.argv.index("--")
    main(*sys.argv[1:cut], sys.argv[cut + 1:])
