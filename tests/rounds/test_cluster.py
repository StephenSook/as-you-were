"""The parts of the three-server test that need no server: whose network it is, and when three crashes count as one."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

QEMU = Path(__file__).resolve().parents[1] / "qemu"
sys.path.insert(0, str(QEMU))
from cluster_crash import bound

NET = "199"
# It notes what it is asked for. A server that was told to start is a server on somebody's bridge.
SERVER = """#!/usr/bin/env bash
echo "$1 $2" >> "$AYW_STATE/asked"
case $1 in show) echo pid= ;; up) exit 9 ;; esac
"""
IMAGE = """#!/usr/bin/env bash
echo "$AYW_CACHE"
"""


class Lane:
    """cluster.sh in a network of its own, with a server.sh that only takes notes."""

    def __init__(self, folder):
        self.tools, self.state, self.cache = (folder / n for n in ("tools", "state", "cache"))
        for path in (self.state, self.cache, self.cache / "virtax-0.1.18/releases/0.1.18"):
            path.mkdir(mode=0o700, parents=True)
        for path in self.cache.rglob("*"):
            path.chmod(0o700)
        self.tools.mkdir()
        for name in ("cluster.sh", "common.sh"):
            shutil.copy(QEMU / name, self.tools)
        for name, text in (("server.sh", SERVER), ("image.sh", IMAGE)):
            (self.tools / name).write_text(text)
            (self.tools / name).chmod(0o755)

    def run(self, before, *asked):
        """`before` is what somebody else does to the network. What is there afterwards comes back too."""
        sudo = ["sudo", "-n", "--preserve-env=AYW_NET,AYW_STATE,AYW_CACHE"] * bool(os.geteuid())
        # The script takes only folders of the user who runs it, and the network needs root.
        ours = f"-R {{}} '{self.state}' '{self.cache}'"
        script = ("mount -t sysfs sysfs /sys\n" + before + f"\nchown {ours.format(0)}\n"
                  f"code=0; bash '{self.tools}/cluster.sh' {' '.join(asked)} || code=$?\n"
                  f"chown {ours.format(os.geteuid())}; ip -br link show; exit $code")
        done = subprocess.run(
            [*sudo, "unshare", "--net", "--mount", "--propagation", "private", "bash", "-c", script],
            capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
            env=dict(os.environ, AYW_NET=NET, AYW_STATE=str(self.state), AYW_CACHE=str(self.cache)))
        notes = self.state / "asked"
        self.asked = notes.read_text() if notes.exists() else ""
        notes.unlink(missing_ok=True)
        return done, [s for s in self.asked.splitlines() if s.startswith("up")]

    def owned(self):
        """As an earlier `up` and `down` of this same folder leave it."""
        work = self.state / f"cluster-{NET}"
        work.mkdir(mode=0o700)
        (work / "owner").touch()
        with (work / "pool.img").open("wb") as f:
            f.truncate(192 << 30)
        return self


@pytest.fixture
def lane(tmp_path):
    return Lane(tmp_path)


BRIDGE = f"ip link add ayw{NET} type bridge && ip link set ayw{NET} alias "
CABLE = f"ip tuntap add dev ayw{NET}-61 mode tap && ip link set ayw{NET}-61 alias "


@pytest.mark.parametrize("before", [
    BRIDGE + "as-you-were", BRIDGE + "'as-you-were /somebody/else'", BRIDGE + "''",
    CABLE + "'as-you-were /somebody/else/ayw199-61'", CABLE + "''"],
    ids=["our word alone", "another folder", "no name", "another folder's cable", "a cable without a name"])
@pytest.mark.parametrize("again", [False, True], ids=["new", "again"])
def test_a_network_of_somebody_else(lane, before, again):
    """Also at a second `up` of the same folder: in between somebody else can have taken the number."""
    if again:
        lane.owned()
    done, ups = lane.run(before, "up", "3")
    assert ups == [] and done.returncode == 1
    assert "somebody else" in done.stderr
    assert f"ayw{NET}" in done.stdout


def test_a_cable_of_somebody_else_on_our_bridge(lane):
    alias = f"'as-you-were {lane.owned().state}/cluster-{NET}'"
    done, ups = lane.run(BRIDGE + alias + f" && ip link add other type dummy && ip link set other master ayw{NET}",
                         "up", "3")
    assert ups == [] and done.returncode == 1
    assert "the cable other of somebody else" in done.stderr


def test_a_start_that_breaks_off_leaves_no_bridge(lane):
    """The first server does not come up here. Our own bridge was there by then."""
    done, ups = lane.run("true", "up", "3")
    assert ups == ["up 63"] and done.returncode == 9
    assert f"ayw{NET}" not in done.stdout


def test_down_leaves_what_is_not_ours(lane):
    lane.owned()
    done, _ = lane.run(BRIDGE + "as-you-were", "down")
    assert done.returncode == 0 and "down" not in lane.asked
    assert f"ayw{NET}" in done.stdout


def three(**last):
    """Three servers that crashed in the same moment, the last one with other times."""
    rows = [dict(server=i, asked_ns=str(i), panic_seen_ns=i+1, reset_ns=10**9 + i) for i in (1, 2, 3)]
    rows[-1].update(last)
    return rows


def test_panic_window():
    assert bound(three(panic_seen_ns=1_000_000_000)) == 999_999_999
    assert bound(three(panic_seen_ns=1_000_000_001)) == 1_000_000_000
    with pytest.raises(ValueError, match="panic"):
        bound(three(panic_seen_ns=1_000_000_002))
    with pytest.raises(ValueError, match="missing server"):
        bound(three()[:-1])


def test_a_reset_long_after_the_others():
    """All three panicked together, and one of them went on standing there before it started again."""
    assert bound(three(reset_ns=2 * 10**9 + 1)) == 3
    with pytest.raises(ValueError, match="reset"):
        bound(three(reset_ns=2 * 10**9 + 2))
    with pytest.raises(ValueError, match="reset"):
        bound(three(reset_ns=3))
