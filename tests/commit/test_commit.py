# SPDX-License-Identifier: Apache-2.0
"""The loop and its judge without a server. A made-up one with a made-up Postgres stands behind the loop's own door to QEMU, its
console and its network card. It goes on after a crash or starts again, and faults are planted in it. Each has to turn the one
answer to NO that it belongs to, and leave the others alone."""
from argparse import Namespace
from contextlib import contextmanager, nullcontext
from copy import deepcopy
import gzip
import json
from pathlib import Path
import random
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import commit_judge as judge  # noqa: E402
import commit_loop as loop  # noqa: E402

PORT, OWN = 5432, 40404
SECOND = "\n[ 0.000000] Linux version 7.0.0\nraise-first: all 4 processors of the dead Linux stopped\n"  # It is told to be quiet.
BOOTS = "\n[ 0.000000] Linux version 7.0.0\n[ 0.7] virtio_blk virtio2: [vda] 8 512-byte logical blocks\n"
ALL = dict.fromkeys(judge.ASKED, True)
KINDS = pytest.mark.parametrize("kind", judge.EXPECTED)


def packet(said, port=PORT, own=OWN, options=b"\1" * 12, padding=b"", protocol=6):
    tcp = struct.pack(">HHIIBBHHH", port, own, 1, 1, (20 + len(options)) << 2, 24, 512, 0, 0) + options + said
    return struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(tcp), 1, 0, 64, protocol, 0, bytes(4), bytes(4)) + tcp + padding


class World:
    """The server, its QEMU and the Postgres of its one machine."""

    def __init__(self, folder, kind, *faults):
        self.folder, self.kind, self.faults = folder, kind, faults
        self.memory, self.drive, self.kept = ({"confirmed": [], "opened": []} for _ in range(3))
        self.starts = self.orders = 0
        self.log, self.linux, self.sessions, self.missing = "", None, [], None
        # Who may log in stands in a file that the image writes at its first start and does not sync. How far has it come?
        self.written, self.lets_in = dict(machine=False, server=False, kept=False), True
        self.key = secrets.token_hex(20)
        self.start("shut down")
        self.wire, self.sender = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        folder.mkdir()
        (folder / "options").write_text("--fresh --virtax release --mem 8192 --cpus 4\n")
        (folder / "console.txt").write_text("")
        self.prints(BOOTS + "login: ")
        self.door = socket.socket(socket.AF_UNIX)
        self.door.bind(str(folder / "qmp"))
        self.door.listen()
        threading.Thread(target=self.qemu, daemon=True).start()

    def start(self, how):
        """Another start of the machine, from the drive."""
        self.starts += 1
        self.memory, self.sessions = deepcopy(self.drive), []
        self.log += f"LOG:  starting PostgreSQL 16\nLOG:  {how}\n"

    def prints(self, text):
        with (self.folder / "console.txt").open("a") as f:
            f.write(text)

    def qemu(self):
        while True:
            try:
                peer, _ = self.door.accept()
            except OSError:
                return
            with peer, peer.makefile("rw") as file:
                file.write('{"QMP": {}}\n')
                file.flush()
                for line in file:
                    try:
                        self.order(**json.loads(line))
                    except OSError:
                        break
                    file.write('{"event": "NMI"}\n{"return": {}}\n')
                    file.flush()

    def order(self, execute, arguments):
        if execute == "inject-nmi":
            why = "Fatal exception" if "by itself" in self.faults else "NMI: Not continuing"
            self.prints(f"\n[ 9.1] Kernel panic - not syncing: {why}\n")
            if "late" in self.faults:
                self.next_linux()
        elif execute == "blockdev-snapshot-sync":
            assert arguments == {"device": "virtio0", "snapshot-file": str(self.folder / "later.qcow2"), "format": "qcow2"}
            if "breaks off" in self.faults:
                raise OSError("QEMU is gone")
            self.kept = deepcopy(self.drive)
            self.written["kept"] = self.written["server" if self.kind == "plain" else "machine"]
            if "lost row" in self.faults:
                self.kept["confirmed"].pop()
            if "old row lost" in self.faults and len(self.kept["confirmed"]) > 1:
                self.kept["confirmed"].pop(0)
            if "open row kept" in self.faults:
                self.kept["opened"].append("1 open")

    def next_linux(self):
        if self.kind == "plain" or "machine lost" in self.faults:
            self.start("automatic recovery in progress")
            self.lets_in = self.written["kept"]
        elif "new process" in self.faults:
            for one in self.sessions:
                one.process += 100
        self.linux = None if self.kind == "plain" or "no second" in self.faults else {"boot": "x"}
        self.orders += 1
        self.prints(BOOTS if self.kind == "plain" else SECOND)
        if "key in the console" in self.faults:
            self.prints(f"[ 1.0] somebody said {self.key} there\n")

    def ask(self, question):
        if not self.lets_in:
            raise RuntimeError('psql ended with 2: FATAL:  no pg_hba.conf entry for host "192.168.170.1"')
        if question == "COPY (SELECT 1) TO PROGRAM 'sync'":
            self.written["machine"] = True
            return ["COPY 1"]
        if found := re.search(r"FROM (\w+)$", question):
            if found[1] == self.missing:
                raise RuntimeError("psql ended with 1")
            return self.memory[found[1]] or ["none"]
        if question.startswith("SHOW"):
            return ["on"]
        if question.startswith("CREATE"):
            self.missing = None
        return [f"start {self.starts}"] if "postmaster" in question else ["1"]

    # What the loop's rig has.
    number, script = "1", "server.sh"

    def call(self, action, *args, timeout=0):
        if action == "show":
            return f"folder={self.folder}\n"
        if action == "up":
            assert args == ("--virtax", "release", "--mem", "8192", "--cpus", "4")
            self.orders += 1
            self.linux = None
            self.drive, self.lets_in = deepcopy(self.kept), self.written["kept"]
            self.missing = "confirmed" if "table gone" in self.faults else None
            if "not anew" not in self.faults:
                self.start("the database system was shut down" if "calm" in self.faults else "automatic recovery in progress")
        if (action, *args) == ("ssh", "sync"):
            self.written["server"] = self.written["machine"]
        return f"boot {self.orders}\n"

    def again(self, ask, *args, **kind):
        return ask(*args, **kind)

    def second(self):
        return self.linux

    def desk(self, command):
        return self.log + f"LOG:  somebody said {self.key} there\n" * ("key in the log" in self.faults)

    @contextmanager
    def keys(self, folder):
        assert folder == self.folder
        path = folder / "api"
        path.write_text(self.key + "\n")
        try:
            yield [] if "no key file" in self.faults else [path]
        finally:
            path.unlink()


class Session:
    """A psql that stays open."""

    def __init__(self, world, book, name):
        self.world, self.book, self.name, self.lost, self.mine, self.early = world, book, name, False, None, False
        self.child = Namespace(pid=1)
        world.sessions.append(self)
        self.process = 70 + len(world.sessions)

    def ask(self, what, asked, timeout=0):
        try:
            return self.book.ask(self.name, what, asked, lambda: self.answer(asked))
        except loop.LOST:
            self.lost = True
            raise

    def answer(self, asked):
        world = self.world
        if self.lost or self not in world.sessions:
            raise ConnectionError("reset")
        if asked == "SET synchronous_commit = off;":
            self.early = True
            return ["SET"]
        if asked == loop.WHO:
            return [f"{self.process}|{900 + self.process}|start {world.starts}|{time.monotonic()}"]
        if found := re.fullmatch(r"INSERT INTO (\w+) VALUES \((\d+), '(\w+)'\);", asked):
            self.mine = found[1], f"{found[2]} {found[3]}"
        if asked.startswith("SELECT"):
            # A Linux that was told to crash answers on until it has stopped. In the trial that was 23 ms.
            return [] if "row gone" in world.faults else world.memory["confirmed"][-1:]
        if asked == "COMMIT;":
            table, row = self.mine
            if table == "opened" and "cannot commit" in world.faults:
                return ["ROLLBACK"]
            world.memory[table].append(row)
            if not self.early and world.kind != "plain":
                world.drive[table].append(row)
            if table == "confirmed":
                for said in (packet(loop.ANSWER, own=OWN + 1), packet(b"C\0\0\0\x0aBEGIN\0"),
                             packet(loop.ANSWER + b"Z\0\0\0\5I")):
                    world.sender.send(said)
        return [asked.split()[0].rstrip(";")]


@pytest.fixture
def play(tmp_path, monkeypatch):
    worlds = []

    def played(kind, *faults, rounds=2, more=(), pause=(0, 0)):
        world = World(tmp_path / "server", kind, *faults)
        worlds.append(world)
        restart = threading.Event()

        class Trigger(loop.Trigger):
            def run(self):
                super().run()
                if "kept_ns" in self.found and "late" not in faults:
                    restart.set()

        class Console(loop.Console):
            def look(self):
                # The judge needs a look after the drive was kept but before the next Linux began.
                if restart.is_set():
                    restart.clear()
                    super().look()
                    world.next_linux()
                super().look()

        monkeypatch.setattr(loop, "Trigger", Trigger)
        monkeypatch.setattr(loop, "Console", Console)
        monkeypatch.setattr(loop, "Psql", lambda stack, book, name, args: Session(world, book, name))
        monkeypatch.setattr(loop.Loop, "ask", lambda self, question: world.ask(question))
        monkeypatch.setattr(loop.Loop, "protected", lambda self: [
            "starts without room for the second Linux: 0", *[world.key] * ("key in an answer" in world.faults)])
        monkeypatch.setattr(loop.stock, "service", lambda *_, **__: ("m-1", ["127.0.0.1", str(PORT)]))
        monkeypatch.setattr(loop, "listen", lambda target: nullcontext(world.wire))
        monkeypatch.setattr(loop, "own_port", lambda process, to: OWN)
        monkeypatch.setattr(loop, "Rig", lambda number, script: world)
        monkeypatch.setattr(loop, "session", lambda name: nullcontext())
        monkeypatch.setattr(loop, "startup", nullcontext)
        monkeypatch.setattr(loop, "PAUSE", pause)
        monkeypatch.setattr(loop.Loop.there, "__defaults__", (1,))
        world.build = "1" * 40
        args = kind, str(tmp_path / "out"), "--server", "1", "--rounds", str(rounds), *more
        monkeypatch.setattr(sys, "argv", ["commit_loop.py", *args])
        code = loop.main()
        return code, *judge.series(tmp_path / "out")[1:]

    yield played
    for world in worlds:
        world.door.close()
        world.sender.close()
        world.wire.close()


@KINDS
def test_each_kind_ends_as_it_has_to(play, kind, tmp_path, capsys):
    code, found, rows = play(kind)
    assert found == [dict(zip(judge.ASKED, judge.EXPECTED[kind]))] * 2
    assert code == 0 and len(rows) == (2 if kind == "ours" else 0)
    assert judge.main(tmp_path / "out") == 0
    assert "2 were, and 2 ended as expected" in capsys.readouterr().out


def test_the_second_part_of_a_series_has_the_times_that_are_left(play, tmp_path):
    draw = random.Random(7)
    whole = [round(draw.uniform(0, 0.05), 3) for _ in range(3)]
    play("plain", rounds=2, more=("--seed", "7", "--skip", "1"), pause=(0, 0.05))
    assert [json.loads((tmp_path / "out" / n / "times.json").read_text())["pause_s"] for n in "12"] == whole[1:]
    assert json.loads((tmp_path / "out" / "series.json").read_text())["skip"] == 1


def scans(folder):
    return {path.parent.name: json.loads(path.read_text())["key_scan"] for path in folder.glob("*/key-scan.json")}


@KINDS
def test_the_files_of_each_round_are_searched_for_the_keys_of_the_server(play, kind, tmp_path):
    play(kind)
    assert scans(tmp_path / "out") == {"1": "checked", "2": "checked"}


@pytest.mark.parametrize("kind", ["ours", "plain"])
@pytest.mark.parametrize("fault", ["key in the console", "key in the log", "key in an answer"])
def test_a_series_ends_with_the_round_that_holds_a_key(play, kind, fault, tmp_path, capsys):
    with pytest.raises(ValueError, match="FOUND"):
        play(kind, fault)
    assert scans(tmp_path / "out") == {"1": "FOUND"} and not (tmp_path / "out/2").exists()
    assert "round 1 holds a key of its server. Keep this folder private." in capsys.readouterr().out
    with pytest.raises(ValueError, match="round 1: .*FOUND"):
        judge.series(tmp_path / "out")


@pytest.mark.parametrize("more, said", [((), "checked"), (("key in an answer",), "FOUND")])
def test_a_round_that_breaks_off_is_searched_too(play, more, said, tmp_path, capsys):
    """What broke it off is still what the loop says. The round has no times, and the judge looks at its search all the same."""
    with pytest.raises(RuntimeError, match="the crash did not go as it should"):
        play("ours", "breaks off", *more)
    assert scans(tmp_path / "out") == {"1": said} and not (tmp_path / "out/1/times.json").exists()
    assert ("holds a key of its server" in capsys.readouterr().out) == bool(more)
    if more:
        with pytest.raises(ValueError, match="round 1: .*FOUND"):
            judge.series(tmp_path / "out")
    else:
        assert judge.series(tmp_path / "out")[1] == []


def test_without_a_search_no_round_counts(play, tmp_path):
    with pytest.raises(ValueError, match="unchecked"):
        play("ours", "no key file")
    assert scans(tmp_path / "out") == {"1": "unchecked"} and not (tmp_path / "out/2").exists()


def test_a_search_that_does_not_end_is_written_down(play, tmp_path, monkeypatch):
    def never(keys, folder):
        raise subprocess.TimeoutExpired("keys.sh", 120)
    monkeypatch.setattr(loop, "key_scan", never)
    with pytest.raises(ValueError, match="TimeoutExpired"):
        play("ours")
    assert scans(tmp_path / "out") == {"1": "TimeoutExpired"}


@pytest.mark.parametrize("change", [
    Path.unlink, lambda f: f.write_text(""), lambda f: f.write_text("[]"), lambda f: f.write_text('{"key_scan": null}'),
    lambda f: f.write_text('{"key_scan": "unchecked"}'), lambda f: f.write_text('{"key_scan": "FOUND"}')])
def test_the_judge_refuses_a_round_that_was_not_searched(play, change, tmp_path):
    play("ours")
    assert judge.main(tmp_path / "out") == 0
    change(tmp_path / "out/2/key-scan.json")
    with pytest.raises(ValueError, match="round 2: "):
        judge.series(tmp_path / "out")


@pytest.mark.parametrize("fault, wrong", [
    ("by itself", "crash"), ("late", "crash"), ("no second", "crash"),
    ("row gone", "connection"), ("cannot commit", "open one"),
    ("lost row", "drive"), ("open row kept", "drive"), ("calm", "drive"), ("not anew", "drive"),
])
def test_a_planted_fault_turns_its_own_answer(play, fault, wrong, tmp_path):
    code, found, _ = play("ours", fault)
    assert (code, found) == (1, [{**ALL, wrong: False}])  # The series ends there, one round before its end.
    assert judge.main(tmp_path / "out") == 1


@pytest.mark.parametrize("fault", ["new process", "machine lost"])
def test_other_processes_of_postgres_are_not_the_same_connection(play, fault):
    code, found, _ = play("ours", fault)
    assert (code, found) == (1, [{**ALL, "connection": False, "open one": False}])


@pytest.mark.parametrize("kind, code, rounds", [("ours", 1, 1), ("plain", 0, 2)])
def test_a_table_that_is_gone_is_an_answer_too(play, kind, code, rounds):
    said, found, _ = play(kind, "table gone")
    assert said == code and [one["drive"] for one in found] == [False] * rounds


def test_a_row_of_an_earlier_round_that_is_gone_is_seen(play):
    code, found, rows = play("ours", "old row lost")
    assert (code, found) == (1, [ALL, {**ALL, "drive": False}]) and len(rows) == 1


def test_a_round_that_begins_with_other_rows_than_the_last_one_left_is_no_round(play, tmp_path):
    play("ours")
    path = tmp_path / "out/2/clients.jsonl"
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    for line in lines:
        if line["what"] == "rows before":
            line["said"] = ["none"]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    with pytest.raises(ValueError, match="did not begin with the rows"):
        judge.series(tmp_path / "out")


@pytest.mark.parametrize("name", ["synced_ns", "answer_ns", "ordered_ns", "kept_ns", "next_not_yet_ns"])
def test_a_time_that_is_missing_or_out_of_order_is_no_crash_that_counts(play, tmp_path, name):
    play("ours", rounds=1)
    path = tmp_path / "out/1/times.json"
    times = json.loads(path.read_text())
    for other in ({k: v for k, v in times.items() if k != name}, {**times, name: 1 << 62 if name in ("synced_ns", "answer_ns") else 1}):
        path.write_text(json.dumps(other))
        assert judge.series(tmp_path / "out")[1] == [{**ALL, "crash": False}]


@pytest.mark.parametrize("client, what, wrong", [
    ("one", "row after", "connection"), ("one", "who after", "connection"),
    ("two", "who after", "open one"), ("two", "commit", "open one"), ("a new one", "opened", "open one")])
def test_an_answer_from_before_the_next_linux_says_nothing(play, tmp_path, client, what, wrong):
    """In the trial with virtax alone the same connection had its row 4 ms after the order, from the Linux that was about to end."""
    play("ours", rounds=1)
    path, begun = tmp_path / "out/1/clients.jsonl", json.loads((tmp_path / "out/1/times.json").read_text())["next_ns"]
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    (line,) = [line for line in lines if (line["client"], line["what"]) == (client, what)]
    assert line["sent_ns"] > begun
    for sent, answer in ((begun + 1, True), (begun, False)):
        line["sent_ns"] = sent
        path.write_text("".join(json.dumps(line) + "\n" for line in lines))
        assert judge.series(tmp_path / "out")[1] == [{**ALL, wrong: answer}]


def test_a_drive_that_was_kept_too_late_for_virtax_alone_does_not_count(play, tmp_path):
    play("plain", rounds=1)
    path = tmp_path / "out/1/times.json"
    times = json.loads(path.read_text())
    late = times["answer_ns"] + judge.RESTART * judge.SEC
    path.write_text(json.dumps({**times, "kept_ns": late, "next_not_yet_ns": late + 1}))
    assert not judge.series(tmp_path / "out")[1][0]["crash"]


def test_what_postgres_said_at_an_earlier_start_does_not_count(play, tmp_path):
    play("ours", rounds=1)
    path = tmp_path / "out/1/postgres.txt.gz"
    log = gzip.decompress(path.read_bytes()).decode()
    path.write_bytes(gzip.compress((log + "LOG:  starting PostgreSQL 16\nLOG:  the database system was shut down\n").encode()))
    assert judge.series(tmp_path / "out")[1] == [{**ALL, "drive": False}]


def test_only_the_answer_on_this_one_connection_counts():
    said = b"C\0\0\0\x0bCOMMIT\0Z\0\0\0\5I"
    assert loop.carried(packet(said), PORT, OWN) == said
    assert loop.carried(packet(said, options=b""), PORT, OWN) == said
    assert loop.carried(packet(b"", padding=loop.ANSWER), PORT, OWN) == b""  # What fills up a short frame is not its content.
    for other in (packet(said, own=OWN + 1), packet(said, port=PORT + 1), packet(said, port=OWN, own=PORT),
                  packet(said, protocol=17), b"\x60" + packet(said)[1:], b"", b"\x45"):
        assert loop.carried(other, PORT, OWN) == b""


def test_a_refusal_of_qemu_ends_the_round(tmp_path):
    door, (wire, sender) = socket.socket(socket.AF_UNIX), socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    door.bind(str(tmp_path / "qmp"))
    door.listen()

    def refuse():
        peer, _ = door.accept()
        with peer, peer.makefile("rw") as file:
            file.write("{}\n")
            file.flush()
            for line in file:
                ok = "blockdev" not in line
                file.write('{"return": {}}\n' if ok else '{"error": {"desc": "no room"}}\n')
                file.flush()
    threading.Thread(target=refuse, daemon=True).start()
    qemu = loop.Qemu(tmp_path / "qmp")
    trigger = loop.Trigger(wire, qemu, PORT, OWN, tmp_path / "later")
    sender.send(packet(loop.ANSWER))
    trigger.start()
    trigger.join(5)
    qemu.close()
    for one in (door, wire, sender):
        one.close()
    assert "no room" in trigger.failed and "kept_ns" not in trigger.found


def test_the_console_says_when_the_next_linux_had_not_begun_yet(tmp_path):
    """In the trial it waited for the line on the drive that Linux writes at a start. Our second Linux is told to be quiet, so that
    line never came, and the round had no crash."""
    path = tmp_path / "console.txt"
    path.write_text(BOOTS)
    console = loop.Console(path)
    for more, seen in (("", set()), ("[ 9.0] Kernel panic - not syncing: NMI: Not continuing\n", {"panic_ns"}),
                       (SECOND, {"panic_ns", "next_ns"})):
        with path.open("a") as f:
            f.write(more)
        console.look()
        assert {name for name in console.found if "not_yet" not in name} == seen
    assert console.found["panic_ns"] < console.found["next_ns"] and console.found["next_not_yet_ns"] < console.found["next_ns"]


def test_the_server_starts_again_as_it_was_started():
    assert loop.options("--fresh --virtax /root/a --mem 8448 --cpus 4") == ["--virtax", "/root/a", "--mem", "8448", "--cpus", "4"]
    assert loop.options("--virtax release\n") == ["--virtax", "release"]
    for other in ("--virtax release --append 'a b'", "--virtax release (AYW_MEM=4096)", "--virtax release --shadow-stacks"):
        with pytest.raises(ValueError):
            loop.options(other)


def test_the_port_of_a_program_is_that_of_its_one_connection():
    with socket.create_server(("127.0.0.1", 0)) as server:
        to = server.getsockname()[1]
        child = subprocess.Popen([sys.executable, "-I", "-c", "import socket, sys\n"
                                  f"s = socket.create_connection(('127.0.0.1', {to}))\nprint(s.getsockname()[1], flush=True)\n"
                                  "sys.stdin.read()"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        with child:
            its = int(child.stdout.readline())  # It is connected.
            assert loop.own_port(child.pid, to) == its
            with pytest.raises(ValueError):
                loop.own_port(child.pid, to + 1)
            child.stdin.close()


def test_the_drive_is_the_one_that_server_sh_gives_first():
    """QEMU calls it virtio0: the first -drive with if=virtio."""
    text = (HERE.parent / "qemu/server.sh").read_text()
    assert re.findall(r'-drive "file=([^,]*),if=virtio', text) == ["$1", "$dir/settings.img"]
    assert "kernel.unknown_nmi_panic = 1" in text
