"""The parts of the three-server test that need no server: whose network it is, and when three crashes count as one."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time

import pytest

QEMU = Path(__file__).resolve().parents[1] / "qemu"
sys.path.insert(0, str(QEMU))
import cluster
import cluster_crash
from cluster_crash import SEC, apart, bound, comeback, planned

NET = "199"
# It notes what it is asked for. A server that was told to start is a server on somebody's bridge.
SERVER = """#!/usr/bin/env bash
echo "$1 $2" >> "$AYW_STATE/asked"
case $1 in show) echo pid= ;; up) exit 9 ;; esac
"""
RELEASE = "9.9.9"
IMAGE = f"""#!/usr/bin/env bash
echo "$AYW_CACHE/virtax-{RELEASE}"
"""


class Lane:
    """cluster.sh in a network of its own, with a server.sh that only takes notes."""

    def __init__(self, folder):
        self.tools, self.state, self.cache = (folder / n for n in ("tools", "state", "cache"))
        for path in (self.state, self.cache, self.cache / f"virtax-{RELEASE}/releases/{RELEASE}"):
            path.mkdir(mode=0o700, parents=True)
        for path in self.cache.rglob("*"):
            path.chmod(0o700)
        self.tools.mkdir()
        for name in ("cluster.sh", "common.sh"):
            shutil.copy(QEMU / name, self.tools)
        (self.tools / "virtax.txt").write_text(f"version {RELEASE}\nsums 00\n")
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
    ours = f"'as-you-were {lane.owned().state}/ayw{NET}-61' && ip link set ayw{NET}-61 master ayw{NET}"
    done, ups = lane.run(f"{BRIDGE}as-you-were && {CABLE}{ours} && ip link add other type dummy "
                         f"&& ip link set other master ayw{NET}", "up", "3")
    assert ups == [] and done.returncode == 1
    assert "the cable other of somebody else" in done.stderr


@pytest.mark.parametrize("before", ["true", "ours"])
def test_a_network_that_is_free_or_ours(lane, before):
    """server.sh makes the bridge and the cables, so it is asked for the first server. That one does not come up here."""
    if before == "ours":
        before = (f"{BRIDGE}as-you-were && {CABLE}'as-you-were {lane.owned().state}/ayw{NET}-61' "
                  f"&& ip link set ayw{NET}-61 master ayw{NET}")
    done, ups = lane.run(before, "up", "3")
    assert ups == ["up 63"] and done.returncode == 9


def test_down_leaves_what_is_not_ours(lane):
    lane.owned()
    done, _ = lane.run(BRIDGE + "as-you-were", "down")
    assert done.returncode == 0 and "down" not in lane.asked
    assert f"ayw{NET}" in done.stdout


def three(**last):
    """Three servers that crashed in the same moment, the last one with other times."""
    rows = [dict(server=i, asked_ns=str(i), panic_seen_ns=i+1, back="reset", back_ns=2 * SEC + i) for i in (1, 2, 3)]
    rows[-1].update(last)
    return rows


def test_panic_window():
    assert bound(three(panic_seen_ns=SEC)) == SEC - 1
    assert bound(three(panic_seen_ns=SEC + 1)) == SEC
    with pytest.raises(ValueError, match="panic"):
        bound(three(panic_seen_ns=SEC + 2))
    with pytest.raises(ValueError, match="missing server"):
        bound(three()[:-1])


@pytest.mark.parametrize("back", ["reset", "second_linux"])
def test_a_comeback_long_after_the_others(back):
    """All three panicked together, and one of them went on standing there before it started again."""
    rows = three(back_ns=3 * SEC + 1)
    assert bound([dict(r, back=back) for r in rows]) == 3
    rows[-1]["back_ns"] += 1
    with pytest.raises(ValueError, match=back):
        bound([dict(r, back=back) for r in rows])


def test_two_ways_to_come_back():
    """A start of the whole computer takes longer than one of a second Linux. All three were away together all the same."""
    assert bound(three(back="second_linux", back_ns=5)) == 3
    with pytest.raises(ValueError, match="one was back before"):
        bound(three(back="second_linux", back_ns=4))


def test_the_firmware_of_a_rented_server_takes_its_own_time():
    """There only those that come back by a second Linux have to be back together."""
    rows = [dict(r, rig="metal") for r in three(back_ns=90 * SEC)]
    assert bound(rows) == 3
    with pytest.raises(ValueError, match="second_linux"):
        bound([dict(r, back="second_linux") for r in rows])


def test_each_server_has_its_time_in_the_words():
    assert list(planned(["2@0", "1@1.5", "3@20"]).items()) == [(2, 0), (1, 1.5), (3, 20)]
    assert planned(["1@0", "2@0", "3@60"]) == {1: 0, 2: 0, 3: 60}


@pytest.mark.parametrize("words", ["2@0", "2@0 1@1", "2@0 1@1 2@3", "2@1 1@2 3@3", "2@0 1@9 3@8", "2@0 1@1 3@60.1", "2@0 1@1 3@x",
                                   "2@0 1@-1 3@4", "2@0 1@1 4@4", "2@0 1@1 3", "2@0 1@1 3@4 1@5"])
def test_a_time_that_is_no_plan(words):
    with pytest.raises(ValueError, match="each of the three servers once"):
        planned(words.split())


def spread(**last):
    rows = [dict(server=n, asked_ns=str(at * SEC), panic_seen_ns=at * SEC + 9, back_ns=(at + 2) * SEC) for n, at in ((1, 106), (2, 100), (3, 120))]
    rows[-1].update(last)
    return rows


def test_three_crashes_each_at_its_time():
    plan = {2: 0, 1: 5.5, 3: 20}
    assert apart(spread(), plan) == {2: 0, 1: 6, 3: 20}
    assert apart(spread(asked_ns=121 * SEC, panic_seen_ns=122 * SEC, back_ns=122 * SEC + 1), plan)[3] == 21
    for last, why in ((dict(asked_ns=121 * SEC + 1, panic_seen_ns=122 * SEC, back_ns=123 * SEC), "server 3 crashed 21.0 s after"),
                      (dict(asked_ns=118 * SEC, panic_seen_ns=118 * SEC), "server 3 crashed 18.0 s after"),
                      (dict(panic_seen_ns=120 * SEC - 1), "invalid panic of server 3"),
                      (dict(panic_seen_ns=121 * SEC + 1), "invalid panic of server 3"),
                      (dict(back_ns=120 * SEC + 9), "invalid panic of server 3")):
        with pytest.raises(ValueError, match=why):
            apart(spread(**last), plan)
    for rows, times in ((spread()[:-1], plan), (spread(), {}), (spread(), {2: 0, 1: 5.5})):
        with pytest.raises(ValueError, match="missing server"):
            apart(rows, times)


def test_the_driver_crashes_each_server_at_its_time(tmp_path, monkeypatch, capsys):
    (tmp_path / "cluster-199").mkdir()
    (tmp_path / "cluster-199/owner").touch()
    monkeypatch.setenv("AYW_STATE", str(tmp_path))
    monkeypatch.setenv("AYW_NET", "199")
    monkeypatch.setattr(cluster_crash, "monitor", lambda n, stack: n)

    def observe(n, watched):
        assert n == watched
        now = cluster_crash.clock()
        return dict(server=n - 59, asked_ns=now, panic_seen_ns=now, back_ns=now + 1)

    monkeypatch.setattr(cluster_crash, "observe", observe)
    cluster_crash.main(["2@0", "1@0.3", "3@1.2"])
    *rows, last = map(json.loads, capsys.readouterr().out.splitlines())
    assert [row["server"] for row in rows] == [1, 2, 3]
    after = last["after_s"]
    assert after["2"] == 0 and .3 <= after["1"] + .05 < .8 and 1.2 <= after["3"] + .05 < 1.7
    with pytest.raises(SystemExit, match="each of the three servers once"):
        cluster_crash.main(["2@0", "1@0.3"])


class Dying:
    """The console of a server that just crashed, and the line on which its own computer tells of a reset."""

    def __init__(self, folder):
        self.console = folder / "console.txt"
        self.console.write_text("[    0.000000] Kernel command line: of an earlier crash elfcorehdr=0x1000\n")
        self.start = self.console.stat().st_size
        self.near, self.far = socket.socketpair()
        self.near.settimeout(30)  # as it is after the greeting

    def prints(self, line):
        with self.console.open("a") as f:
            f.write("[    0.000000] " + line + "\n")

    def event(self, name, guest=True):
        self.far.sendall(json.dumps(dict(event=name, data=dict(guest=guest, reason="guest-reset"))).encode() + b"\n")

    def comes(self):
        return comeback(self.near, bytearray(), self.console, self.start, seconds=.2)["back"]


@pytest.fixture
def dying(tmp_path):
    server = Dying(tmp_path)
    with server.near, server.far:
        yield server


def test_how_a_server_came_back(dying):
    dying.event("RTC_CHANGE")
    dying.prints("Kernel command line: root=/dev/vda1 elf")
    with pytest.raises(ValueError, match="did not come back"):
        dying.comes()
    dying.event("RESET")
    assert dying.comes() == "reset"
    dying.prints("Kernel command line: root=/dev/vda1 elfcorehdr=0x34000000")
    assert dying.comes() == "second_linux"


def test_a_reset_from_outside_is_no_crash(dying):
    dying.event("RESET", guest=False)
    with pytest.raises(ValueError, match="from outside"):
        dying.comes()


def test_a_server_that_ended_did_not_come_back(dying):
    dying.far.close()
    with pytest.raises(ValueError, match="ended"):
        dying.comes()


class Told:
    """Eight machines, of which one was never made and one does not hear us."""

    def __init__(self, i, said):
        self.i, self.said, self.machine = i, said, None if i == 2 else f"m-{i}"

    def stop(self):
        if self.i == 5:
            raise RuntimeError("vx machine stop")
        self.said.append(self.i)

    def remove(self):
        self.said.append("removed")


def test_all_are_told_to_stop_before_one_is_waited_for():
    """Also when the round broke off in the middle of it."""
    said = []
    rigs = [Told(i, said) for i in range(8)]
    with pytest.raises(TimeoutError), ExitStack() as stack:
        for rig in rigs:
            stack.callback(rig.remove)
        pool = stack.enter_context(ThreadPoolExecutor(8))
        stack.callback(cluster.stop_all, rigs, pool)
        raise TimeoutError("a machine that never answered")
    assert sorted(said[:6]) == [0, 1, 3, 4, 6, 7] and said[6:] == ["removed"] * 8


@pytest.mark.parametrize("words", [["--wait"], []])
def test_a_machine_is_waited_for_only_when_asked(monkeypatch, words):
    """A worker that does not follow the cluster never runs the machine that it is given: that is what behind.py measures."""
    asked, phases = [], iter(["starting", "running"])
    monkeypatch.setattr(cluster.Rig, "make", lambda self, owner, kind, *args, command=(): asked.append(args) or {"id": "m-1"})
    monkeypatch.setattr(cluster.Rig, "vx", lambda self, *args, timeout=60: json.dumps(dict(phase=next(phases))))
    assert cluster.Machine(2).make(None, "machine", "create", "d-1", *words) == {"id": "m-1"}
    assert asked == [("create", "d-1", "--on", "worker-3")] and list(phases) == ([] if words else ["starting", "running"])


def test_a_machine_that_is_moved_before_the_crash(monkeypatch):
    said, places = [], iter(["worker-3", "worker-3", "worker-2"])

    def vx(self, *args, timeout=60):
        said.append(args[:2])
        return json.dumps(dict(on=next(places), phase="running")) if args[1] == "get" else ""

    monkeypatch.setattr(cluster.Rig, "vx", vx)
    monkeypatch.setattr(cluster.Rig, "inspection", lambda self: said.append("it answers"))
    monkeypatch.setattr(cluster.time, "sleep", lambda seconds: None)
    at_home, moved = cluster.Machine(0), cluster.Machine(0, moved=True)
    assert (at_home.worker, at_home.made_on) == ("worker-2",) * 2
    assert (moved.worker, moved.made_on) == ("worker-2", "worker-3")
    at_home.arrive()
    assert not said
    moved.machine = "m-1"
    moved.arrive()
    assert said == [("machine", "move"), *[("machine", "get")] * 3, "it answers"]


@pytest.mark.parametrize("kind", ["qemu", "metal"])
def test_the_keys_of_all_four_servers_are_searched_for(tmp_path, monkeypatch, kind):
    """Of a server on this computer the key files lie here. Each server says its own ones besides, and the desk what virtax has."""
    monkeypatch.setenv("AYW_RIG", kind)
    asked = []

    def call(self, action, *words, timeout=0):
        if action == "show":
            return f"login_file={tmp_path}/login-{self.number}\n"
        asked.append((self.number, *words))
        return f"what only {self.number} says to {words[0].rpartition('/')[2]}\n"
    monkeypatch.setattr(cluster.Rig, "call", call)
    for n in (60, 61, 62, 63):
        (tmp_path / f"ayw160-{n}").mkdir()
        (tmp_path / f"ayw160-{n}/ssh_host_ed25519_key").touch()
    with cluster.Machine(0).keys(tmp_path / "ayw160-63") as keys:
        *files, own = keys
        said = own.read_text()
        assert own.stat().st_mode & 0o77 == 0
    here = ["key", *(f"ayw160-{n}/ssh_host_ed25519_key" for n in (60, 61, 62, 63))]
    assert files == [tmp_path / name for name in (here if kind == "qemu" else [f"login-{n}" for n in (60, 61, 62, 63)])]
    assert not own.exists() and len(said.splitlines()) == len(asked) == 9
    assert {number for number, _ in asked[:5]} == {"63"} and [name.rpartition("/")[2] for _, name in asked[:5]] == [
        "api-key", "kek", "node-key", "ca-key.pem", "id_ed25519"]
    assert asked[5:] == [(str(n), "cat /etc/ssh/ssh_host_*_key") for n in (60, 61, 62, 63)]


def test_a_machine_from_a_point_of_another_one(monkeypatch):
    """The one that the point was taken of is stopped before the other one begins, so that each worker has its four."""
    said = []

    class Owner:
        def provision(self, kind, send):
            return send("label")

    def make(self, owner, kind, *args, command=()):
        said.append((kind, *args))
        return {"id": f"{kind}-{sum(row[0] == kind and row[1] in ('create', 'copy') for row in said)}"}

    def vx(self, *args, timeout=60):
        said.append(args)
        return json.dumps(dict(id="p-1", disks=[dict(name="other", disk="d-8"), dict(name="boot", disk="d-9")]))

    monkeypatch.setattr(cluster.Rig, "make", make)
    monkeypatch.setattr(cluster.Machine, "vx", vx)
    monkeypatch.setattr(cluster.Machine, "until", lambda self, kind, ident, there: said.append(("until", ident, *(
        phase for phase in ("running", "stopped") if there(dict(phase=phase))))))
    monkeypatch.setattr(cluster.time, "sleep", lambda seconds: None)
    made = cluster.Machine(5, point=True).make(Owner(), "machine", "create", "d-1", "--net", "eth0=n-1", "--wait")
    assert made == {"id": "machine-2"}
    place = ("--net", "eth0=n-1", "--on", "worker-2")
    assert said == [
        ("machine", "create", "d-1", *place), ("until", "machine-1", "running"),
        ("machine", "capture", "machine-1", "--label", "witness=label", "--json"), ("point", "wait", "p-1"),
        ("point", "get", "p-1", "--json"), ("disk", "copy", "d-9"), ("disk", "wait", "disk-1"),
        ("machine", "stop", "machine-1", "--force"), ("until", "machine-1", "stopped"),
        ("machine", "create", "disk-1", "--point", "p-1", *place), ("until", "machine-2", "running")]


def test_a_worker_that_takes_no_machine_yet_is_asked_again(monkeypatch):
    """Only this refusal, and only for a new machine: virtax has made nothing then."""
    said, naps = [], []

    def vx(self, *args, timeout=60):
        said.append(args)
        if len(said) < 3:
            raise RuntimeError("vx " + " ".join(args[:2])) from RuntimeError(cause)
        return "made"

    monkeypatch.setattr(cluster.Rig, "vx", vx)
    monkeypatch.setattr(cluster.time, "sleep", naps.append)
    cause = "ssh failed (5)"
    assert cluster.Machine(0).vx("machine", "create", "d-1") == "made" and len(said) == 3 and naps == [1, 1]
    for args, cause in ((("machine", "create"), "ssh failed (1)"), (("machine", "stop"), "ssh failed (5)")):
        said.clear()
        with pytest.raises(RuntimeError):
            cluster.Machine(0).vx(*args)
        assert len(said) == 1


def test_a_new_machine_for_which_there_is_no_room(tmp_path, monkeypatch):
    """It is asked for as long as virtax may need, and then the row says what virtax had of that worker. Nothing is looked
    for afterwards, because nothing was made."""
    said, now = [], iter(range(0, 9000, 25))

    def vx(self, *args, timeout=60):
        said.append(args[:2])
        if args[:2] == ("machine", "create"):
            assert args[args.index("--cpus") + 1] == "1"  # As many as such a server has for sure after a crash.
            raise RuntimeError("vx machine create") from RuntimeError(cluster.NO_ROOM)
        return json.dumps(dict(members=[dict(name="worker-2", memoryTotal=1),
                                        dict(name="worker-3", cpus=1, memoryTotal=5, overcommit="1.4", at="there")]))

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cluster.Rig, "vx", vx)
    monkeypatch.setattr(cluster.Rig, "create", lambda self, owner: self.make(
        owner, "machine", "create", "d-1", "--cpus", str(self.cpus), "--wait"))
    monkeypatch.setattr(cluster.time, "monotonic", lambda: next(now))
    monkeypatch.setattr(cluster.time, "sleep", lambda seconds: None)
    root = tmp_path / "run-1"
    root.mkdir()
    with ExitStack() as stack:
        rigs, args = [], argparse.Namespace(new="worker-3", takeover=True)
        assert cluster.one_more(root, args, dict(round=17), rigs, {}, None, stack) is None
    row = json.loads((root / "new.jsonl").read_text())
    room = dict(health=None, placement=None, cpus=1, memoryTotal=5, memoryInUse=None, memoryGiven=None, overcommit="1.4")
    assert row["error"] == "Refused: virtax had no room for it on worker-3 for 60 s" and row["id"] is None
    assert row["room"] == row["room_after"] == room and len(rigs) == 1
    assert set(said) == {("node", "list"), ("machine", "create")} and said.count(("machine", "create")) == 3


@pytest.mark.parametrize("all_went_on", [True, False])
def test_what_a_user_sees_is_kept(tmp_path, monkeypatch, all_went_on):
    crash = cluster.Crash(tmp_path, 1, [3])
    crash.rows.append(dict(server=3, back_ns=cluster.clock()))
    crash.over.set()
    rig, done = cluster.Machine(2), threading.Event()
    rig.machine = "mch_1"

    def call(self, action, command, timeout):
        assert self.number == str(cluster.DESK)
        if all_went_on:
            done.set()  # The rounds end while the look goes on.
        return "{}" if "--json" in command else command.split(";")[0]

    monkeypatch.setattr(cluster.Rig, "call", call)
    monkeypatch.setattr(cluster, "LOOKS", (0, .1))
    cluster.look_up(tmp_path, crash, [rig], done)
    rows = [json.loads(line) for line in (tmp_path / "looked-up.jsonl").read_text().splitlines()]
    assert [row["after_s"] for row in rows] == ([0] if all_went_on else [0, .1])
    assert all((row["id"], row["json"], row["text"]) == ("mch_1", "{}", "timeout 5 vx machine get mch_1 2>&1") for row in rows)


def test_a_machine_whose_making_broke_off_is_stopped_too(monkeypatch):
    """It runs, but it never got a port, so the round has no name for it. The journal has."""
    said, phases = [], iter(["stopping", "stopped"])

    def vx(self, *args, timeout=60):
        said.append(args)
        return json.dumps(dict(id="m-1", phase=next(phases))) if args[1] == "get" else ""

    monkeypatch.setattr(cluster.Rig, "vx", vx)
    monkeypatch.setattr(cluster.Rig, "remove", lambda self, kind, row, end: said.append(("removed", row["phase"])))
    rig = cluster.Machine(0)
    assert rig.machine is None
    rig.remove("machine", dict(id="m-1", phase="running"), time.monotonic() + 9)
    assert said[0] == ("machine", "stop", "m-1", "--force") and said[-1] == ("removed", "stopped")


def test_a_worker_whose_machines_cannot_get_out_is_named_before_the_round(monkeypatch):
    # What `ip -j address` says of the device, with the address that udev had put there on a virtual server.
    own = [dict(family="inet6", local="fe80::1"), dict(family="inet", local="10.64.0.1")]
    good = dict(address="02:00:0a:40:00:01", addr_info=own)
    said = {61: good, 62: good}

    class Server:
        def __init__(self, n):
            self.n = n

        def call(self, *_, **__):
            return json.dumps([said[self.n]])

    monkeypatch.setattr(cluster, "Rig", Server)
    cluster.gateways()
    said[62] = dict(good, address="2a:df:d1:d4:c2:fa")
    with pytest.raises(ValueError, match="server 3: virtax-net0 has the hardware address 2a:df:d1:d4:c2:fa"):
        cluster.gateways()
