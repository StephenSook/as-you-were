"""Run the outside controls through a dedicated QEMU server's SSH interface."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
SERVER = HERE.parent / "qemu/server.sh"
if __package__:
    from .judge import SCHEMA, platform_faults, totals
    from .witness import Witness, inspect, save
    from ..qemu.session import recovery, session, startup
else:
    sys.path.insert(0, str(SERVER.parent))
    from session import recovery, session, startup
    from judge import SCHEMA, platform_faults, totals
    from witness import Witness, inspect, save


class Rig:
    image = ("docker.io/library/python:3.12-alpine@sha256:"
             "3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc")

    def __init__(self, number, script=SERVER):
        if type(number) is not int or number < 1:
            raise ValueError("server number")
        self.number = str(number)
        self.script = str(script)
        self.deadline = None

    def call(self, action, *args, timeout=120):
        if self.deadline:
            timeout = min(timeout, self.deadline - time.monotonic())
            if timeout <= 0:
                raise TimeoutError("shutdown")
        result = subprocess.run(["bash", self.script, action, self.number, *args],
                                capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        if result.returncode:
            # A failed CLI command can include the private endpoint in stderr.
            raise RuntimeError(f"{action} failed ({result.returncode})")
        return result.stdout.decode(errors="replace" if action == "console" else "strict")

    def scan(self, path, offset):
        path.mkdir(parents=True, exist_ok=True)
        try:
            console = self.call("console", "--from", str(offset), timeout=10)
            end = int(self.call("console", "--size", timeout=5))
            if offset < 0 or end < offset or (end > offset and not console):
                raise ValueError("console changed during scan")
            hits = platform_faults(console)
            status = "INVALID" if hits else "checked"
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            status, hits = "unchecked", []
        with (path / "console-scan.log").open("x") as f:
            f.write(f"{status} from {offset}\n")
            for hit in hits:
                # Keep the error code, never the fault address.
                f.write(re.sub(r"segfault at .* error ", "segfault at redacted error ", hit) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return status

    def vx(self, *args, timeout=60):
        cmd = shlex.join(["timeout", str(timeout), "vx", *args])
        try:
            return self.call("ssh", "set -e; if test -r ./env; then . ./env; fi; " + cmd,
                             timeout=timeout + 5)
        except RuntimeError as exc:
            raise RuntimeError("vx " + " ".join(args[:2])) from exc

    def labeled(self, kind, label):
        page = json.loads(self.vx(kind, "list", "--label", "witness=" + label, "--json"))
        if page.keys() != {kind + "s"}:
            raise ValueError("unexpected list fields")
        return page[kind + "s"]

    def remove(self, kind, row, end):
        ident = row["id"]
        if kind == "machine" and row["phase"] != "stopped":
            self.vx("machine", "stop", ident, "--wait", "--force")
        self.vx(kind, "release" if kind == "port" else "remove", ident)

    def make(self, owner, kind, *args, command=()):
        owner.provider = self

        def send(label):
            return json.loads(self.vx(kind, *args, "--label", "witness=" + label,
                                      "--json", *command))
        return owner.provision(kind, send)

    def create(self, owner):
        def make(kind, *args, command=()):
            return self.make(owner, kind, *args, command=command)

        base = self.call("ssh", 'if test -s "$HOME/python.disk"; then cat "$HOME/python.disk"; fi')
        if base:
            disk = make("disk", "copy", base.strip())["id"]
        else:
            disk = make("disk", "from-image", self.image)["id"]
        self.vx("disk", "wait", disk, timeout=300)
        net = make("network", "create")["id"]
        machine = make(
            "machine", "create", disk, "--name", owner.run, "--cpus", "2", "--memory", "512M",
            "--net", "eth0=" + net, "--wait", command=("--", "python", "-I", "-c",
            (HERE / "work.py").read_text(), "8080", (HERE / "guest.sh").read_text()))["id"]
        port = make("port", "allocate", "ports", "tcp", "--to", machine + ":eth0:8080")
        self.machine = machine
        self.version = self.call("ssh", "if test -r ./env; then . ./env; fi; vx version").strip()
        if not re.fullmatch(r"vx 0\.1\.18, built from 0f4ed9dc[0-9a-f]{32}\.", self.version):
            raise ValueError("unexpected virtax build")
        self.target = f"{port['address']}:{port['port']}"
        self.inspection()

    def console(self, line):
        try:
            logs = self.vx("machine", "logs", self.machine, "--tail", "64", timeout=5)
        except (RuntimeError, OSError, subprocess.SubprocessError):
            return None
        return logs.splitlines().count(line) == 1

    def inspection(self, timeout=15):
        data = inspect(self.target, timeout)
        data["printed"] = self.console(data["devices"]["console"])
        return data

    def witness(self, path, first):
        return Witness.open(self.target, path, first=first, timeout=5,
                            cpus=2, console=self.console)

    def state(self, after=False):
        """A guest that is down after a crash is a result. Before one it stops the run."""
        try:
            row = json.loads(self.vx("machine", "get", self.machine, "--json"))
        except RuntimeError:
            if not after:
                raise
            return {"id": self.machine, "phase": "unknown"}
        if row["id"] != self.machine:
            raise ValueError("wrong machine")
        if row["phase"] != "running" or not re.fullmatch(r"[\w-]+", row["on"]):
            if not after:
                raise ValueError("machine not running")
            return {k: row[k] for k in ("id", "phase")}
        return {k: row[k] for k in ("id", "phase", "on", "made")}

    def revive(self):
        """A guest that was lost in one round has to run again for the next."""
        try:
            self.vx("machine", "stop", self.machine, "--force", "--wait")
        except RuntimeError:
            pass  # One that is down already needs no stop. The start below has to work.
        self.vx("machine", "start", self.machine, "--wait")
        self.inspection()

    def restart(self):
        self.vx("machine", "stop", self.machine, "--force", "--wait")
        self.vx("machine", "start", self.machine, "--wait")
        return self.inspection()


def control(rig, path, case, first):
    before = rig.state()
    w = rig.witness(path, first)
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
        save(path / "meta.json", dict(case=case, first=first, virtax=rig.version, schema=SCHEMA,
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
    with session(args.run) as owner:
        with startup():
            rig.create(owner)
        return controls(args, rig, root)


def controls(args, rig, root):
    good = True
    answers = []
    for i in range(args.rounds):
        first = ("guest", "caller")[i % 2]
        for case, expected in (("live", "continuous"), ("restart", "guest_restarted")):
            out = root / f"{i+1}-{case}"
            offset = int(rig.call("console", "--size", timeout=5))
            try:
                result = control(rig, out, case, first)
            finally:
                scan = rig.scan(out, offset)
            if scan != "checked":
                result = dict(verdict="INVALID" if scan == "INVALID" else "INCOMPLETE", reason=scan)
            answers.append(result["verdict"])
            print(i+1, case, first, result["verdict"], result["reason"], flush=True)
            good &= result["reason"] == expected and result["verdict"] == (
                "PASS" if case == "live" else "FAIL")
    save(root / "totals.json", totals(answers), "x")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
