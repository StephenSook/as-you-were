# SPDX-License-Identifier: Apache-2.0
"""Is a key of its servers in the files of a run? For the programs that play on servers of tests/qemu/server.sh or tests/metal/server.sh
and keep what they saw in a folder.

searched_after() goes around the run: when all is over, the folder is shut, all files are searched, and key-scan.json in the folder has
what came out. Only "checked" lets anybody else see the folder. why_not() is for whoever judges, counts or packs such a folder.

The runs of searched-before.txt were played before their program did this. Each is known by the SHA-256 of the one file that nobody can
have twice, so no other run passes for one of them."""
from contextlib import contextmanager, suppress
from hashlib import sha256
import os
from pathlib import Path
import sys
import time
import traceback

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "qemu")]
from disks_judge import SCAN, searched  # noqa: E402

BEFORE = HERE / "searched-before.txt"
KEY = 3  # How a program ends whose files may hold a key, however the run itself ended. As in stock.py
MOVED = 4  # The same for elsewhere.py and those after it. There 3 says that a server died of the computer under it.
SHUT = set()  # The folders into which this program writes no more, but for these two files:
LAST = (SCAN, "SHA256SUMS")
PATIENCE = 10  # s for whoever still writes into a folder that is shut.


def known_as(path):
    return sha256(path.read_bytes()).hexdigest()


def why_not(root, mark):
    """Why nobody else may see this folder, or nothing. `mark` is the file by which a run from before the search is known."""
    if (said := searched(root)) == "checked":
        return None
    if not (root / SCAN).exists() and (root / mark).is_file():
        if known_as(root / mark) in {line.split()[0] for line in BEFORE.read_text().splitlines() if line[:1] != "#"}:
            return None
    return f"the search for keys of its servers says {said}. Keep this folder private"


def refuse(event, args):
    """Python calls this before it opens any file, for whichever thread and by whatever function (sys.addaudithook)."""
    if event != "open" or isinstance(args[0], int) or not args[2] & os.O_ACCMODE:
        return
    path = Path(os.path.realpath(os.fsdecode(args[0])))
    if path.name not in LAST and not SHUT.isdisjoint(path.parents):
        raise PermissionError(f"{path} is written too late: the run is over")


def writers(root):
    """The programs that have a file in there open to write, this one or another."""
    found = set()
    for pid in filter(str.isdigit, os.listdir("/proc")):
        with suppress(OSError):  # It ended meanwhile, or it is not ours to look at.
            for fd in os.listdir(f"/proc/{pid}/fd"):
                with suppress(OSError):  # It was closed meanwhile.
                    if root in Path(os.readlink(f"/proc/{pid}/fd/{fd}")).parents:
                        flags = next(line for line in Path(f"/proc/{pid}/fdinfo/{fd}").read_text().splitlines() if line.startswith("flags:"))
                        if int(flags.split()[1], 8) & os.O_ACCMODE:
                            found.add(int(pid))
    return sorted(found)


def shut(root):
    """From now on this program opens no file in there to write. Whoever still has one open gets a moment to come to its end. True
    when none of them is left."""
    root = Path(root).resolve()
    if not SHUT:
        sys.addaudithook(refuse)  # It cannot be taken away again, so it comes only once, and not before a run is over.
    SHUT.add(root)
    end = time.monotonic() + PATIENCE
    while True:
        time.sleep(.1)  # Before the first look, too: a file can be on its way of being opened.
        if not (left := writers(root)):
            return True
        if time.monotonic() > end:
            print(f"{root}: process {', '.join(map(str, left))} still has a file open there to write", flush=True)
            return False


@contextmanager
def keys_of(desk, others, script):
    """Files with all keys of these servers. vx is on the desk, and there lies what virtax keeps for itself."""
    from virtax import Rig  # Here and not above: whoever only judges needs no server.

    class Servers(Rig):
        def servers(self):
            return [self, *(Rig(int(n), script) for n in others if str(n) != self.number)]

        def key_files(self, folder):
            here = {key for rig in self.servers() for key in Rig.key_files(rig, place(rig))}
            return sorted(here | set(folder.parent.glob("ayw*/ssh_host_ed25519_key")))  # Also of one that nobody named.

    def place(rig):
        return Path(dict(line.split("=", 1) for line in rig.call("show", timeout=30).splitlines())["folder"])
    if not all(str(n).isdigit() for n in (desk, *others)):
        yield []  # Of another server than those of server.sh no key is known here. Then the search says "unchecked".
        return
    rig = Servers(int(desk), script)
    with rig.keys(place(rig)) as keys:
        yield keys


@contextmanager
def searched_after(root, desk=None, others=None, script=None, code=KEY):
    """Around all that writes into `root`. The servers are those of cluster.py, if no others are named."""
    from cluster import DESK, SERVERS
    from disks import search
    broke = None
    with keys_of(desk or DESK, SERVERS if others is None else others, script) as keys:
        try:
            yield
        except BaseException as error:
            broke = error
            raise
        finally:
            search(keys if shut(root) else (), root)  # Without a key the search says "unchecked".
            if (said := searched(root)) != "checked":
                if broke:
                    traceback.print_exception(broke)
                print(f"{root}: the search for keys of these servers says {said}. Keep this folder private.", flush=True)
                raise SystemExit(code)


def of(args):
    """The same for elsewhere.py and those after it. The servers that their command line names are asked in any case. Where the desk is
    the one of cluster.py, all servers of that cluster are there too. Those of another cluster are known by their key files alone."""
    from cluster import DESK, SERVERS
    there = map(str, SERVERS) if args.desk == str(DESK) else ()
    return dict(code=MOVED, desk=args.desk, others=list(dict.fromkeys([*there, args.source, args.to])))
