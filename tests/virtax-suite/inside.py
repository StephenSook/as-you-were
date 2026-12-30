# SPDX-License-Identifier: Apache-2.0
"""Runs in the machine, as its only command: virtax's own tests, one test program after the other, as `cargo test --workspace` starts them.

  inside.py <list> <folder for what it says>

The list has a line for each test program: package, kind and name of the target, folder of the package, program, and the words for it.
Each is started once, as a user without rights, in the folder of its package. Nothing is started twice, whatever comes of it.
What they say goes line by line into the file `run.txt` on the machine's own disk, with the seconds since the machine started before
it, and each line is on the disk before it is sent. One viewer from outside gets the same lines over one connection on port 8081.
The first test begins when that viewer is there. Beside it runs machine.py of tests/hundred, unchanged, for the two callers.

The lines that this program adds begin with "== ": start (boot id, a word drawn at this start, process), run (a test program begins),
over (its exit code and how long it took) and end. A second start of the machine or of this program would show as a second "== start"."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time

LIST, OUT, HERE = Path(sys.argv[1]), Path(sys.argv[2]), Path(__file__).resolve().parent
USER, PORT = "runner", 8081
BUILT = "/pool/ayw/vtests"  # build.sh made the tests there, and they know files of the source by that path. So all of it is at the same place here.
RUST = f"{BUILT}/rustup/toolchains/1.100-x86_64-unknown-linux-gnu"  # Some tests ask cargo about the workspace. It has all crates and no internet.


def up():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


OUT.mkdir(exist_ok=True)
file, viewer, one = os.open(OUT / "run.txt", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644), [], threading.Lock()


def say(line):
    line = b"%.3f " % up() + line.rstrip(b"\r\n") + b"\n"
    with one:
        os.write(file, line)
        os.fdatasync(file)
        for its in viewer:
            try:
                its.sendall(line)
            except OSError as error:
                viewer.remove(its)
                os.write(file, b"%.3f == viewer lost: %s\n" % (up(), str(error).encode()))


def run(package, kind, name, folder, program, *words):
    say(f"== run {package} {kind} {name}".encode())
    began, target = up(), Path(program).parent
    its = subprocess.Popen(["setpriv", f"--reuid={USER}", f"--regid={USER}", "--init-groups", "--", program, *words], cwd=folder, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
                           env=dict(os.environ, HOME=f"/home/{USER}", USER=USER, LOGNAME=USER, CARGO_MANIFEST_DIR=folder, CARGO_PKG_NAME=package,
                                    CARGO=f"{RUST}/bin/cargo", CARGO_HOME=f"{BUILT}/cargo", PATH=f"{RUST}/bin:{os.environ['PATH']}",
                                    LD_LIBRARY_PATH=f"{target}:{RUST}/lib"))
    for line in its.stdout:
        say(line)
    code = its.wait()
    say(f"== over {package} {kind} {name} exit {code} after {up() - began:.1f} s".encode())
    return code


boot = open("/proc/sys/kernel/random/boot_id").read().strip()
say(f"== start {boot} {secrets.token_hex(8)} {os.getpid()}".encode())
os.sync()
os.chmod("/dev/net/tun", 0o666)  # As udev has it on an Ubuntu computer. The machine has no udev.
Path("/proc/sys/net/ipv4/ip_unprivileged_port_start").write_text("0")  # What virtax's own ./check asks for: its DNS test listens on port 53.
subprocess.Popen(["python3", "-I", str(HERE / "machine.py"), "/numbers", "8080"], stdin=subprocess.DEVNULL)
door = socket.create_server(("0.0.0.0", PORT))
while not viewer:
    came, _ = door.accept()
    if came.recv(64) != b"view\n":
        came.close()  # Somebody only looked whether the port is open.
        continue
    came.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    came.sendall((OUT / "run.txt").read_bytes())
    viewer.append(came)
rows = [line.split("\t") for line in LIST.read_text().splitlines() if line and not line.startswith("#")]
codes = [run(*row[:5], *row[5:]) for row in rows]
say(f"== end {len(codes)} programs, {sum(code != 0 for code in codes)} of them did not end with 0".encode())
os.sync()
while True:
    time.sleep(60)
