#!/usr/bin/env python3
"""Plugs the drives d1, d2 ... into a virtual server that runs, each behind its own port.

plug.py <QEMU's socket for orders> <how many>
"""
import json
import socket
import sys


def order(server, what, **words):
    print(json.dumps({"execute": what, "arguments": words}), file=server, flush=True)
    for line in server:
        answer = json.loads(line)
        if "error" in answer:
            sys.exit(f"{what}: {answer['error']['desc']}")
        if "return" in answer:
            return
    sys.exit(f"{what}: the virtual server ended")


def main(path, many):
    with socket.socket(socket.AF_UNIX) as line:
        line.settimeout(30)
        line.connect(path)
        with line.makefile("rw") as server:
            server.readline()
            order(server, "qmp_capabilities")
            for drive in range(1, int(many) + 1):
                order(server, "device_add", driver="nvme", serial=f"d{drive}", drive=f"d{drive}", bus=f"p{drive}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
