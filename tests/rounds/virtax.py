"""Run the outside controls through a dedicated QEMU server's SSH interface."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import time

from witness import Witness, inspect, save

HERE = Path(__file__).resolve().parent
SERVER = HERE.parent / "qemu/server.sh"


class Rig:
    def __init__(self, number, script=SERVER):
        if type(number) is not int or number < 1:
            raise ValueError("server number")
        self.number = str(number)
        self.script = str(script)

    def call(self, action, *args, timeout=120):
        result = subprocess.run(["bash", self.script, action, self.number, *args],
                                capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        if result.returncode:
            # A failed CLI command can include the private endpoint in stderr.
            raise RuntimeError(f"{action} failed ({result.returncode})")
        return result.stdout.decode()

    def vx(self, *args, timeout=60):
        cmd = shlex.join(["timeout", str(timeout), "vx", *args])
        try:
            return self.call("ssh", "set -e; if test -r ./env; then . ./env; fi; " + cmd,
                             timeout=timeout + 5)
        except RuntimeError as exc:
            raise RuntimeError("vx " + " ".join(args[:2])) from exc

    def create(self, label):
        tags = ["--label", "witness=" + label, "--json"]
        disk = json.loads(self.vx("disk", "from-image", "docker.io/library/python:3.12-alpine",
                                  *tags))["id"]
        self.vx("disk", "wait", disk, timeout=300)
        net = json.loads(self.vx("network", "create", *tags))["id"]
        machine = json.loads(self.vx(
            "machine", "create", disk, "--name", label, "--cpus", "2", "--memory", "512M",
            "--net", "eth0=" + net, "--wait", *tags, "--", "python", "-c",
            (HERE / "work.py").read_text(), "8080", (HERE / "guest.sh").read_text()))["id"]
        port = json.loads(self.vx("port", "allocate", "ports", "tcp",
                                  "--to", machine + ":eth0:8080", *tags))
        self.machine = machine
        self.version = self.call("ssh", "if test -r ./env; then . ./env; fi; vx version").strip()
        if not re.fullmatch(r"vx 0\.1\.18, built from 0f4ed9dc[0-9a-f]{32}\.", self.version):
            raise ValueError("unexpected virtax build")
        self.target = f"{port['address']}:{port['port']}"
        inspect(self.target)

    def state(self):
        row = json.loads(self.vx("machine", "get", self.machine, "--json"))
        if row["id"] != self.machine:
            raise ValueError("wrong machine")
        if row["phase"] != "running" or not re.fullmatch(r"[\w-]+", row["on"]):
            raise ValueError("machine not running")
        return {k: row[k] for k in ("id", "phase", "on", "made")}

    def restart(self):
        self.vx("machine", "stop", self.machine, "--force", "--wait")
        self.vx("machine", "start", self.machine, "--wait")
        return inspect(self.target)


def control(rig, path, case, first):
    before = rig.state()
    w = Witness.open(rig.target, path, first=first, timeout=5)
    try:
        w.mark("boundary", {"case": case})
        if case == "restart":
            diagnostic = rig.restart()
        elif case == "live":
            time.sleep(0.05)
            diagnostic = None
        else:
            raise ValueError("case")
        result = w.check(diagnostic=diagnostic)
        save(path / "meta.json", dict(case=case, first=first, virtax=rig.version,
             before=before, after=rig.state(),
             disk_survived=(diagnostic or result).get("disk") == w.before["disk"]), "x")
        return result
    finally:
        w.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=int, required=True)
    parser.add_argument("--run", required=True)
    parser.add_argument("--rounds", type=int, required=True)
    args = parser.parse_args()
    if not re.fullmatch("[a-z][a-z0-9-]{0,39}", args.run) or args.rounds < 1:
        parser.error("run or rounds")
    root = Path("results") / args.run
    root.mkdir(parents=True)
    rig = Rig(args.server, os.getenv("AYW_SERVER", SERVER))
    rig.create(args.run)
    good = True
    for i in range(args.rounds):
        first = ("guest", "caller")[i % 2]
        for case, expected in (("live", "continuous"), ("restart", "guest_restarted")):
            result = control(rig, root / f"{i+1}-{case}", case, first)
            print(i+1, case, first, result["verdict"], result["reason"], flush=True)
            good &= result["reason"] == expected and result["verdict"] == (
                "PASS" if case == "live" else "FAIL")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
