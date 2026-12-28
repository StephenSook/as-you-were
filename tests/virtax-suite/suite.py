#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""virtax's own tests run in one machine, while the server under it crashes again and again with no restart in between.

  suite.py run <new folder> --server <n> --seed <n> --crashes <n> --pause <least> <most> [--cpus <n>] [--memory <size>]
        The machine starts once. In it inside.py starts virtax's test programs, one after the other, each once. The server's Linux panics
        when the seed says so (seed.py moments), the second Linux runs the machine on, and so on. The first pause begins when the first
        test program does. The processor is taken from as many as the server has then. After the last crash this waits until the tests
        are over. With --crashes 0 nothing crashes: that is the run to compare with.
  suite.py control <new folder> --server <n> ...
        One crash, with the second Linux taken out before it. The machine and its tests have to be lost.

The loop, the machine's two callers, the crash and what is asked of the server after it are those of ../chain/chain.py and
../hundred/loop.py, unchanged. New here: the machine's disk and its size, the list of the tests, a third connection that only hears what the
tests say (viewed.txt), and the wait for their end. What the tests said is judged from the files, by judge.py."""
import argparse
import os
from pathlib import Path
import secrets
import socket
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "chain"), str(HERE)]
import chain  # noqa: E402
import seed  # noqa: E402
from chain import hundred  # noqa: E402
from elsewhere import Incomplete, now, on  # noqa: E402
from loop import Caller, Listener, Loss  # noqa: E402

ENDS = 3600  # s. The tests have to be over this long after the last crash, or the run is given up.


class Viewer(threading.Thread):
    """Hears what the tests say, over one connection that is opened once. Each line is in the file with this computer's raw clock before it."""

    def __init__(self, to, folder):
        super().__init__(daemon=True)
        self.to, self.path, self.over, self.ended, self.port, self.lines = to, folder / "viewed.txt", False, None, None, 0

    def run(self):
        with open(self.path, "xb", buffering=0) as out:
            try:
                with socket.create_connection(self.to, 10) as s:
                    s.settimeout(None)
                    self.port = s.getsockname()[1]
                    s.sendall(b"view\n")
                    for line in s.makefile("rb"):
                        out.write(b"%d %s" % (now(), line))
                        self.lines += 1
                        if line.split(b" ", 2)[1:] and line.split(b" ", 1)[1].startswith(b"== end "):
                            self.over = True
                            return
                self.ended = "closed by the other side"
            except OSError as error:
                self.ended = f"{type(error).__name__}: {error}"


class Row(chain.Row):
    viewer = None

    def still(self):
        super().still()
        if self.watched and self.viewer and self.viewer.ended:
            raise Loss(f"the connection that hears the tests ended: {self.viewer.ended}")

    def make(self, worker):
        """As in ../hundred/loop.py, with another disk, another size and one port more."""
        source, name = on(self.desk, "cat suite.disk").strip(), f"suite-{secrets.token_hex(4)}"
        disk = self.vx("disk", "copy", source, "--name", name)["id"]
        self.made.append(("disk", "remove", disk))
        self.until("the machine's disk is ready", lambda: self.vx("disk", "get", disk)["ready"], 120)
        net = self.vx("network", "create", "--name", name)["id"]
        self.made.append(("network", "remove", net))
        self.machine = self.vx("machine", "create", disk, "--name", name, "--cpus", str(self.args.cpus), "--memory", self.args.memory, "--net", f"eth0={net}",
                               "--on", worker, "--", "python3", "-I", "/suite/inside.py", "/suite/programs.tsv", "/suite/out")["id"]
        self.made.append(("machine", "remove", self.machine))
        ports = {}
        for inner in 8080, 8081:
            port = self.vx("port", "allocate", "ports", "tcp", "--to", f"{self.machine}:eth0:{inner}")
            self.made.append(("port", "release", port["id"]))
            ports[inner] = (port["address"], int(port["port"]))
        self.until("the machine runs", lambda: self.on_worker(worker), 120)
        for at in ports.values():
            self.until("its ports are open", lambda: socket.create_connection(at, 2).close() is None, 60)
        self.caller, self.listener = self.watched = [Caller(ports[8080], self.folder), Listener(ports[8080], self.folder)]
        for one in self.watched:
            one.start()
        self.until("the machine answers, speaks and has looked at its memory", lambda: min(one.own.looks for one in self.watched) > 1, 60)
        self.viewer = Viewer(ports[8081], self.folder)
        self.viewer.start()
        self.until("the first test program begins", lambda: self.viewer.lines > 1, 30)

    def moment(self, number, before):
        pause, processor = seed.moments(self.args.seed, self.args.rounds, self.args.pause, self.args.cpus)[number - 1]
        return before + pause * 10**9, processor

    def run(self):
        super().run()
        self.meta.update(pause=self.args.pause, machine_cpus=self.args.cpus, machine_memory=self.args.memory, viewer=self.viewer.port)
        if self.args.what == "run":
            self.until("the tests are over", lambda: self.viewer.over, ENDS, 1)
            self.meta.update(server_at_the_end=dict(boot=self.boot_of(self.n)))

    def end(self, lost):
        if self.machine and self.args.what == "run":
            self.tidy(self.said)
        return super().end(lost)

    def from_its_disk(self):
        super().from_its_disk()
        self.said()

    def said(self):
        """What the tests said, from the machine's own disk."""
        (self.folder / "run.txt").write_bytes(self.inside("cat", "/suite/out/run.txt", seconds=120))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    does = p.add_subparsers(dest="what", required=True)
    draws = argparse.ArgumentParser(add_help=False)
    draws.add_argument("--seed", type=int, required=True)
    draws.add_argument("--crashes", type=int, required=True, dest="rounds", metavar="N")
    draws.add_argument("--pause", type=int, nargs=2, required=True)
    draws.add_argument("--cpus", type=int, default=4)
    plays = argparse.ArgumentParser(add_help=False)
    plays.add_argument("folder", type=Path)
    plays.add_argument("--server", required=True)
    plays.add_argument("--memory", default="4G")
    does.add_parser("run", parents=[plays, draws])
    does.add_parser("control", parents=[plays, draws])
    args = p.parse_args()
    if args.what == "control" and args.rounds != 1:
        p.error("a control has one crash")
    if not (args.server.isdigit() and chain.virtual()):
        p.error("only a virtual server of tests/qemu/server.sh: the machine's ports are open to everybody who can reach them")
    args.servers, args.desk, args.without, args.planted, args.beacon, args.hours = [args.server], args.server, "second", False, None, None
    os.umask(0o077)
    hundred.Loop = Row
    return hundred.run(args.folder, args)


if __name__ == "__main__":
    sys.exit(main())
