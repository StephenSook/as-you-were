"""A private, locked directory per run. Never enumerate resources to delete."""
import fcntl
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import secrets
import select
import signal
import stat
import subprocess
import sys
import time

if __package__:
    from .session import bounded, SHUTDOWN
else:
    from session import bounded, SHUTDOWN

NETNS = Path("/run/netns")
BOOT = Path("/proc/sys/kernel/random/boot_id")
TAG = "user.ayw"


class Refused(Exception):
    """The other side said no and made nothing. So there is nothing to look for, and nothing to remove."""


def resolve(label, fetch):
    """Read all pages before trusting a single match to a lost create reply."""
    cursor = None
    found = []
    seen = set()
    for _ in range(32):
        rows, cursor = fetch(cursor)
        found.extend(r["id"] for r in rows if r.get("label") == label)
        if cursor is None:
            if len(found) != 1 or not found[0]:
                raise ValueError("missing or ambiguous run label")
            return found[0]
        if not cursor or cursor in seen:
            break
        seen.add(cursor)
    raise ValueError("page limit or cycle")


def check_name(name):
    if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", name) or name == "journal":
        raise ValueError("name")


def private(folder):
    st = folder.lstat()
    if (not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid()
            or stat.S_IMODE(st.st_mode) != 0o700):
        raise ValueError("unsafe session directory")


def identity(path):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise ValueError("not a private regular file")
    return [st.st_dev, st.st_ino]


def ticks(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return int(fields[19])


class Owned:
    @classmethod
    def create(cls, run: str):
        check_name(run)
        self = cls()
        self.run = run
        self.provider = None
        self.root = Path.cwd() / ".lab" / "sessions" / run
        for folder in (self.root.parent.parent, self.root.parent, self.root):
            folder.mkdir(mode=0o700, exist_ok=True)
            private(folder)
        self.lock = os.open(self.root, os.O_DIRECTORY | os.O_NOFOLLOW)
        self.entries, self.children, self.leftovers = [], {}, []
        self.journal = self.root / "journal"
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fd = os.open(self.journal, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW,
                         0o600)
            self.log = os.fdopen(fd, "a+")
            self.journal_id = identity(self.journal)
            st = os.fstat(fd)
            if (st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) != 0o600
                    or [st.st_dev, st.st_ino] != self.journal_id):
                raise ValueError("unsafe session journal")
            self.log.seek(0)
            pending = {}
            for line in self.log:
                entry = json.loads(line)
                if entry["run"] != run:
                    raise ValueError("wrong run")
                check_name(entry["name"])
                state, label = entry["state"], entry["label"]
                if not re.fullmatch("[0-9a-f]{32}", label) or not line.endswith("\n"):
                    raise ValueError("invalid journal record")
                if state == "intent":
                    if label in pending:
                        raise ValueError("duplicate intent")
                else:
                    prior = pending.get(label)
                    if (not prior or state not in ("made", "done")
                            or state == "made" and prior["state"] != "intent"
                            or any(entry.get(k) != v for k, v in prior.items() if k != "state")):
                        raise ValueError("inconsistent journal")
                if state == "done":
                    pending.pop(label)
                else:
                    pending[label] = entry
            self.entries.extend(pending.values())
            os.fsync(self.lock)
            return self
        except BaseException:
            self.release()
            raise

    def release(self):
        if self.lock is not None:
            if hasattr(self, "log"):
                self.log.close()
            os.close(self.lock)
            self.lock = None

    def _record(self, entry, state, **values):
        row = dict(entry, state=state, **values)
        self.log.write(json.dumps(row) + "\n")
        self.log.flush()
        os.fsync(self.log.fileno())
        entry.update(row)

    def _intent(self, kind, name):
        check_name(name)
        entry = dict(run=self.run, label=secrets.token_hex(16), kind=kind, name=name)
        self._record(entry, "intent")
        self.entries.append(entry)
        return entry

    def _claim(self, entry, path):
        file_id = identity(path)
        os.setxattr(path, TAG, entry["label"].encode(), os.XATTR_CREATE, follow_symlinks=False)
        self._record(entry, "made", file_id=file_id)
        return path

    def _match(self, entry):
        if not self.provider or entry["name"] not in {"network", "disk", "machine", "port", "point"}:
            raise ValueError("no provider")
        label = entry["label"]
        rows = self.provider.labeled(entry["name"], label)
        # The CLI returns one complete collection. Reject unknown pagination.
        matches = [{"id": r["id"], "label": r["labels"]["witness"]} for r in rows]
        ident = resolve(label, lambda _: (matches, None))
        if entry.get("resource", ident) != ident or len(rows) != 1:
            raise ValueError("wrong resource")
        return rows[0]

    def provision(self, kind, create):
        entry = self._intent("virtax", kind)
        try:
            row = create(entry["label"])
        except Refused:
            self._record(entry, "done")
            self.entries.remove(entry)
            raise
        except (TimeoutError, subprocess.TimeoutExpired, RuntimeError, json.JSONDecodeError):
            row = self._match(entry)
        self._record(entry, "made", resource=row["id"])
        return row

    def file(self, name, data=b""):
        path = self.root / name
        check_name(name)
        if os.path.lexists(path):
            raise FileExistsError(name)
        entry = self._intent("file", name)
        with path.open("xb") as f:
            os.fchmod(f.fileno(), 0o600)
            self._claim(entry, path)
            f.write(data)
        return path

    def overlay(self, name, base, fmt="qcow2", *, digest):
        if fmt not in ("raw", "qcow2") or base.resolve() != base or not base.is_file():
            raise ValueError("base disk")
        private(base.parent)
        with base.open("rb") as f:
            if file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("base disk hash")
        path = self.file(name)
        bounded(["qemu-img", "create", "-q", "-f", "qcow2", "-F", fmt, "-b", base, path])
        return path

    def keypair(self):
        names = ("identity", "identity.pub")
        paths = tuple(self.root / name for name in names)
        if any(os.path.lexists(p) for p in paths):
            raise FileExistsError("identity")
        entries = [self._intent("file", n) for n in names]
        bounded(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", paths[0]])
        for e, p in zip(entries, paths):
            self._claim(e, p)
        return paths

    def network(self):
        name = "ayw-" + secrets.token_hex(8)
        entry = self._intent("netns", name)
        bounded(["ip", "netns", "add", name])
        self._record(entry, "made", file_id=identity(NETNS / name))
        for args in (["link", "add", "br-test", "type", "bridge"],
                     ["link", "set", "br-test", "up"], ["link", "set", "lo", "up"]):
            bounded(["ip", "-n", name, *args])
        return name

    def spawn(self, argv):
        entry = self._intent("process", "child")
        # EOF before the durable PID record means the launcher exits without exec.
        gate = ("import os,sys; go=sys.stdin.buffer.read(1); "
                "go==b'1' and os.execvp(sys.argv[1],sys.argv[1:])")
        child = subprocess.Popen([sys.executable, "-I", "-c", gate, *argv],
                                 stdin=subprocess.PIPE, env=dict(os.environ, AYW_LABEL=entry["label"]))
        self.children[entry["label"]] = child
        with child.stdin:
            self._record(entry, "made", pid=child.pid, ticks=ticks(child.pid),
                         boot=BOOT.read_text().strip())
            child.stdin.write(b"1")
        return child

    def _terminate(self, e, end):
        child = self.children.get(e["label"])
        if "pid" not in e or (child and child.poll() is not None):
            return
        pid = e["pid"]
        fd = os.pidfd_open(pid)
        try:
            watch = select.poll()
            watch.register(fd, select.POLLIN)
            if watch.poll(0):
                return
            label = b"AYW_LABEL=" + e["label"].encode()
            if (ticks(pid) != e["ticks"] or BOOT.read_text().strip() != e["boot"]
                    or label not in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")):
                raise ValueError("process identity")
            for sig, limit in ((signal.SIGTERM, 2), (signal.SIGKILL, SHUTDOWN)):
                signal.pidfd_send_signal(fd, sig)
                if watch.poll(max(0, int(1000 * min(limit, end - time.monotonic())))):
                    if child:
                        child.wait(timeout=max(0, end - time.monotonic()))
                    return
            raise TimeoutError("process")
        finally:
            os.close(fd)

    def _undo(self, e, end):
        if e["kind"] == "virtax":
            if self.provider is None:
                raise ValueError("provider unavailable")
            self.provider.deadline = end
            try:
                # It had been made and is gone: an earlier cleanup came as far as this and no further. Where the answer
                # to the making never came, "not there" may only be "not there yet".
                if "resource" in e and self.provider.labeled(e["name"], e["label"]) == []:
                    return
                row = self._match(e)
                self.provider.remove(e["name"], row, end)
                if self.provider.labeled(e["name"], e["label"]):
                    raise ValueError("resource still present")
            except (OSError, KeyError, TypeError) as exc:
                raise ValueError("unverified removal") from exc
            return
        if e["kind"] == "process":
            self._terminate(e, end)
            return
        network = e["kind"] == "netns"
        path = (NETNS if network else self.root) / e["name"]
        actual = identity(path)
        if actual != e.get("file_id"):
            raise ValueError("replaced or unconfirmed")
        if network:
            bounded(["ip", "netns", "delete", e["name"]], end - time.monotonic())
        elif e["kind"] == "file" and os.getxattr(path, TAG, follow_symlinks=False) == e["label"].encode():
            path.unlink()
        else:
            raise ValueError("file label")

    def stop(self) -> list[str]:
        if self.lock is None:
            return self.leftovers.copy()
        end = time.monotonic() + SHUTDOWN
        try:
            if self.root.resolve() != self.root or not os.path.samestat(
                    os.fstat(self.lock), self.root.lstat()):
                raise ValueError("session replaced")
            for e in reversed(self.entries):
                try:
                    if time.monotonic() >= end:
                        raise TimeoutError("shutdown")
                    self._undo(e, end)
                except (ProcessLookupError, FileNotFoundError):
                    pass
                except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
                    self.leftovers.append(e["name"])
                    continue
                self._record(e, "done")
            if not self.leftovers:
                if identity(self.journal) != self.journal_id or set(self.root.iterdir()) != {self.journal}:
                    self.leftovers.append("session contents")
                else:
                    self.journal.unlink()
                    self.root.rmdir()
        finally:
            self.release()
        return self.leftovers.copy()
