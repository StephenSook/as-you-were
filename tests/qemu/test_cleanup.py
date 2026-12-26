from hashlib import sha256
import json
import signal
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from owned import Owned, Refused, resolve
from session import bounded, session
from tests.metal.targets import require_target


@pytest.fixture(autouse=True)
def local(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize("stop_after", range(4))
def test_interrupt_each_step(tmp_path, stop_after):
    foreign = tmp_path / "foreign.disk"
    foreign.write_bytes(b"keep")
    child = subprocess.Popen(["sleep", "60"])
    try:
        before = set(tmp_path.iterdir())
        with pytest.raises(KeyboardInterrupt):
            with session("interrupted") as owner:
                if stop_after > 0:
                    owner.file("overlay", b"owned")
                if stop_after > 1:
                    running = owner.spawn(["sleep", "60"])
                if stop_after > 2:
                    owner.file("key", b"private")
                raise KeyboardInterrupt
        assert owner.stop() == []
        assert set(tmp_path.iterdir()) - {tmp_path / ".lab"} == before
        assert not owner.root.exists()
        assert foreign.read_bytes() == b"keep"
        assert child.poll() is None
        if stop_after > 1:
            assert running.poll() is not None
    finally:
        child.terminate()
        child.wait(timeout=5)


def test_lock_and_reopen():
    owner = Owned.create("lock")
    with pytest.raises(BlockingIOError):
        Owned.create("lock")
    path = owner.file("disk")
    owner.release()
    recovered = Owned.create("lock")
    assert recovered.stop() == recovered.stop() == []
    assert not path.exists()


@pytest.mark.parametrize("replace", ["symlink", "file"])
def test_foreign_replacement(tmp_path, replace):
    owner = Owned.create("foreign")
    path = owner.file("overlay")
    path.unlink()
    other = tmp_path / "other"
    other.write_bytes(b"keep")
    if replace == "symlink":
        path.symlink_to(other)
    else:
        path.write_bytes(b"keep")
    assert owner.stop()
    assert path.read_bytes() == other.read_bytes() == b"keep"
    assert owner.stop()


def test_reused_pid():
    owner = Owned.create("pid")
    p = owner.spawn(["sleep", "60"])
    try:
        owner.entries[-1]["ticks"] += 1
        assert owner.stop()
        assert p.poll() is None
    finally:
        p.terminate()
        p.wait(timeout=5)


def test_lost_reply():
    page = [{"id": "foreign", "label": "other"}]
    found = {"id": "ours", "label": "r-a"}
    assert resolve("r-a", lambda cursor: (page, "next") if not cursor else ([found], None)) == "ours"
    with pytest.raises(ValueError, match="ambiguous"):
        resolve("r-a", lambda cursor: ([found, dict(found, id="other")], None))
    with pytest.raises(ValueError, match="page"):
        resolve("r-a", lambda cursor: (page, "same"))
    with pytest.raises(ValueError, match="page"):
        resolve("r-a", lambda cursor: (page, str(int(cursor or 0) + 1)))


def test_child_bounds():
    assert len(bounded([sys.executable, "-c", "print('x'*1000000,end='')"])) == 1000000
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        bounded(["sleep", "60"], timeout=0.1)
    assert time.monotonic() - start < 5
    with pytest.raises(ValueError):
        bounded(["true"], timeout=0)


def test_isolation(tmp_path):
    base = tmp_path / "base.raw"
    base.write_bytes(b"x" * 4096)
    before = set(Path("/run/netns").glob("*"))
    with session("isolated") as owner:
        namespace = owner.network()
        assert namespace not in {p.name for p in before}
        assert b"br-test" in bounded(["ip", "-n", namespace, "link", "show"])
        pin = sha256(base.read_bytes()).hexdigest()
        image = owner.overlay("guest.qcow2", base, "raw", digest=pin)
        assert image.read_bytes()[:4] == b"QFI\xfb"
        private, public = owner.keypair()
        assert private.stat().st_mode & 0o077 == 0
        assert public.read_bytes().startswith(b"ssh-ed25519 ")
    assert not (Path("/run/netns") / namespace).exists()
    assert base.read_bytes() == b"x" * 4096
    assert owner.stop() == []


def test_paths(tmp_path):
    with pytest.raises(ValueError):
        Owned.create("../no")
    (tmp_path / ".lab").symlink_to(tmp_path)
    with pytest.raises((ValueError, OSError)):
        Owned.create("bad")


def test_targets(tmp_path, monkeypatch):
    path = tmp_path / "private"
    monkeypatch.setenv("AYW_ALLOWLIST", str(path))
    target = os.getenv("TEST_METAL_NAME", "metal-1")
    row = dict(run="run-A-metal", name=target, identity="inventory-7", role="server",
               console="serial-7", card_required=True)
    seen = dict(identity=row["identity"], console=row["console"], outside=True,
                watchdog=True, crash_kernel=True, kdump=False, pinned_bytes=4096, card=True)
    def check(run, name, obs=seen):
        return require_target(run, name, probe=lambda _: obs)

    path.write_text(json.dumps([row]))
    path.chmod(0o600)
    for name in ("unknown", "caller", "pool", target, "", "0"):
        with pytest.raises(ValueError):
            check("other", name)
    assert check(row["run"], target).name == target
    # The probe has to find the rest out by itself. With the approved row in hand it could repeat it.
    given = []
    assert require_target(row["run"], target, probe=lambda *a: given.append(a) or seen)
    assert given == [(target,)]
    for key, value in seen.items():
        bad = not value if type(value) is bool else 0
        with pytest.raises(ValueError, match=key):
            check(row["run"], target, dict(seen, **{key: bad}))
    with pytest.raises(ValueError):
        check(row["run"], target, dict(seen, watchdg=True))
    with pytest.raises(ValueError):
        require_target(row["run"], target)
    for key in ("run", "identity", "console"):
        bad = dict(row, **{key: "000"})
        path.write_text(json.dumps([bad]))
        with pytest.raises(ValueError):
            check(bad["run"], target, dict(seen, **{key: "000"}) if key != "run" else seen)
    path.write_text(json.dumps([row]))
    path.chmod(0o644)
    with pytest.raises(ValueError):
        check(row["run"], target)


def test_reply_recovery_is_journaled():
    class Provider:
        def __init__(self):
            self.rows = []

        def labeled(self, kind, label):
            return [row for row in self.rows if row["labels"]["witness"] == label]

        def remove(self, kind, row, end):
            assert end > time.monotonic()
            self.rows.remove(row)

    provider = Provider()

    def create(label):
        provider.rows.append({"id": "one", "labels": {"witness": label}})
        raise TimeoutError

    with session("reply") as owner:
        owner.provider = provider
        assert owner.provision("network", create)["id"] == "one"
        recorded = [json.loads(r) for r in owner.journal.read_text().splitlines()]
        assert [r["state"] for r in recorded] == ["intent", "made"]
        assert recorded[-1]["resource"] == "one"
    assert provider.rows == []


def test_what_was_refused_is_not_looked_for():
    """Nothing was made, so the cleanup has nothing to find. Not finding it would else be a cleanup that broke off."""
    def create(label):
        raise Refused("no room")

    with session("refused") as owner:
        with pytest.raises(Refused, match="no room"):
            owner.provision("machine", create)
        assert [json.loads(line)["state"] for line in owner.journal.read_text().splitlines()] == ["intent", "done"]
        owner.release()
        again = Owned.create("refused")
        assert again.entries == [] and again.stop() == []
    assert owner.stop() == []


def test_wrong_run_refuses_recovery():
    owner = Owned.create("own")
    owner.file("disk")
    owner.release()
    journal = owner.journal
    journal.write_text(journal.read_text().replace('"own"', '"foreign"'))
    with pytest.raises(ValueError):
        Owned.create("own")
    assert (owner.root / "disk").exists()


def test_private_state(tmp_path):
    parent = tmp_path / ".lab"
    parent.mkdir()
    parent.chmod(0o755)
    with pytest.raises(ValueError, match="unsafe"):
        Owned.create("shared")


def test_cached_disk_checked_on_every_use(tmp_path):
    base = tmp_path / "base.raw"
    base.write_bytes(b"d" * 4096)
    pin = sha256(base.read_bytes()).hexdigest()
    with session("cache") as owner:
        owner.overlay("verified", base, "raw", digest=pin)
        base.write_bytes(b"e" * 4096)
        with pytest.raises(ValueError, match="hash"):
            owner.overlay("changed", base, "raw", digest=pin)
        assert not (owner.root / "changed").exists()
        tmp_path.chmod(0o755)
        try:
            with pytest.raises(ValueError, match="unsafe"):
                owner.overlay("public", base, "raw", digest=sha256(base.read_bytes()).hexdigest())
        finally:
            tmp_path.chmod(0o700)


def test_real_termination():
    with pytest.raises(KeyboardInterrupt, match="SIGTERM"):
        with session("term") as owner:
            child = owner.spawn(["sleep", "60"])
            os.kill(os.getpid(), signal.SIGTERM)
    assert owner.stop() == []
    assert not owner.root.exists()
    assert child.poll() is not None


def test_recovery_has_one_budget():
    from session import Deadline, deadline
    with pytest.raises(Deadline, match="recovery"):
        with deadline("recovery", 0.05):
            try:
                bounded(["sleep", "60"])
            except TimeoutError:
                pytest.fail("a reply timeout handler caught the total deadline")
    assert not signal.getitimer(signal.ITIMER_REAL)[0]


def test_interrupted_isolation(tmp_path):
    other = tmp_path / "base.raw"
    other.write_bytes(b"k" * 4096)
    with pytest.raises(KeyboardInterrupt):
        with session("isolated") as owner:
            namespace = owner.network()
            owner.keypair()
            owner.overlay("guest", other, "raw", digest=sha256(other.read_bytes()).hexdigest())
            raise KeyboardInterrupt
    assert not (Path("/run/netns") / namespace).exists()
    assert owner.stop() == []
    assert other.read_bytes() == b"k" * 4096
    assert not owner.root.exists()


def test_corrupt_record_cannot_release_foreign_state():
    owner = Owned.create("damaged")
    disk = owner.file("overlay")
    owner.release()
    rows = owner.journal.read_text().splitlines()
    made = json.loads(rows[1])
    made.update(state="unknown")
    owner.journal.write_text(rows[0] + "\n" + json.dumps(made) + "\n")
    with pytest.raises(ValueError):
        Owned.create("damaged")
    assert disk.exists()
