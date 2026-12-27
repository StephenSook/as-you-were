"""PLAYED, on Linux loopback: the round of three disks from end to end. Played are the server and virtax. The two machines'
programs, the writers, their files, the file systems and what reads them are the real ones."""
import argparse
from contextlib import ExitStack, nullcontext
import json
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading

import pytest

import disks
import disks_judge
from disks_judge import DISKS, WRITERS
from stand import Stand
import run
import virtax

HERE = Path(__file__).resolve().parent
LOOK = [sys.executable, "-I", str(HERE / "disks_look.py")]
SURVIVES = dict(away=1.5, takeover=True, lingers=0.1, boots=2)


def writers(folder, boot):
    """The program of the machine. Here a flush takes no time, all folders are on one disk, and every process of this computer
    has the same boot ID, so these three are played."""
    text = (HERE / "disks_guest.py").read_text()
    for real, played in (("        os.fsync(file)\n", "        os.fsync(file)\n        time.sleep(0.02)\n"),
                         ("os.fstat(file).st_dev", "len(place := plan['place'])"),
                         ('open("/proc/sys/kernel/random/boot_id")', f"open({str(boot)!r})")):
        assert text.count(real) == 1, real
        text = text.replace(real, played)
    places = {}
    for name, plan in DISKS.items():
        place = folder / ("disk-of-the-" + name * (1 + list(DISKS).index(name)))
        place.mkdir()
        places[name] = dict(plan, place=str(place), mounted=False)
    child = subprocess.Popen([sys.executable, "-I", "-c", text, "0", json.dumps(places)], stdout=subprocess.PIPE, text=True)
    return child, int(child.stdout.readline()), places


def looked(place, folder):
    """The folder as a disk with ext4, read and looked at by the two halves of disks_look.py."""
    image = folder.with_suffix(".img")
    subprocess.run(["mke2fs", "-q", "-t", "ext4", "-d", str(place), str(image), "300M"], check=True)
    with subprocess.Popen([*LOOK, "read", str(image)], stdout=subprocess.PIPE) as reads:
        said = subprocess.run([*LOOK, "look", str(folder)], stdin=reads.stdout, capture_output=True, text=True, check=True).stdout
    return image, json.loads(said)


class Played(disks.Shared, Stand):
    """With `beside` it is another machine on the same played server."""

    def __init__(self, folder, beside=None, **kind):
        self.server, self.writers, self.other, self.waits = self, None, None, threading.Lock()
        super().__init__(folder, **kind)
        if beside:
            self.server, self.machine, beside.other = beside, "m-beside", self

    def create(self, owner):
        if self.server is self:
            boot = self.folder / "boot"
            boot.write_text(self.inspection()["boot"] + "\n")
            self.writers, port, self.places = writers(self.folder, boot)
            self.door = "localhost", port

    def call(self, action, *args, timeout=120):
        if action == "ssh" and args[0].startswith("journalctl -b"):
            return "of the server\n"
        if action != "wait":
            return super().call(action, *args, timeout=timeout)
        with self.server.waits:  # Linux starts once, whoever waits for it.
            super().call(action, *args, timeout=timeout)
            self.server.after_crash = ""
        return ""

    def strike(self):
        said = super().strike()
        self.other.dying = self.other.children[-1]
        if self.new:
            self.other.start()
        return said

    def end(self, child):
        super().end(child)
        if self.writers:
            self.halt(self.writers, signal.SIGSTOP)
            if self.away is not None:
                self.later(self.away, self.wake, self.writers)

    def stop(self):
        super().stop()
        if self.writers:
            self.writers.kill()
            self.writers.wait(timeout=5)

    def described(self):
        blocks = [dict(kind="block", name=name, disk="dsk_" + name) for name in DISKS]
        return dict(id=self.machine, phase="running", waiting=None, devices=[*blocks, dict(kind="net", name="eth0")])

    def vx(self, *args, timeout=60):
        if args[:2] != ("machine", "exec"):
            return super().vx(*args, timeout=timeout)
        lines = [(f"vd{'abc'[n]}", plan["place"]) for n, plan in enumerate(DISKS.values())]
        return "".join(f"[    1.0] EXT4-fs ({name}): mounted filesystem x r/w with ordered data mode.\n" if args[-1] == "dmesg" else
                       f"/dev/{name} {place} ext4 rw,relatime 0 0\n" for name, place in lines)

    def look(self, owner, name):
        for disk, plan in self.places.items():
            yield disk, looked(plan["place"], self.folder / f"look-{disk}")[1]


for its in "text", "boot", "began", "second_boot", "loaded", "after_crash", "extra":
    setattr(Played, its, property(lambda self, its=its: vars(self.server)["its " + its],
                                  lambda self, value, its=its: vars(self.server).update({"its " + its: value})))


def played(folder, crash=True, **kind):
    root = folder / "results" / "1-played"
    root.mkdir(parents=True)
    rigs, places = [], [folder / "a", folder / "b"]
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(folder)
        for place in places:
            place.mkdir(0o700)
            rigs.append(Played(place, beside=rigs[0] if rigs else None, **kind))
        bound = places[0], dict(qemu_pid=1, start_ticks=1)
        patch.setattr(run, "target", lambda rig: bound)
        patch.setattr(run, "origin", lambda: ("0" * 40, True))
        patch.setattr(disks, "region", lambda rig: dict(keeps=False))
        patch.setattr(disks, "AFTER", 2)
        try:
            with ExitStack() as stack:
                disks.play(root, argparse.Namespace(takeover=kind.get("takeover", False), crash=crash), stack, rigs, bound)
        finally:
            for rig in rigs:
                rig.stop()
    return root


@pytest.fixture(scope="session")
def survived(tmp_path_factory):
    return played(tmp_path_factory.mktemp("survived"), **SURVIVES)


@pytest.fixture
def copy(survived, tmp_path):
    return Path(shutil.copytree(survived, tmp_path / "run"))


def said(root):
    found = disks_judge.report(root)
    return found["verdict"], found["reasons"]


def test_a_machine_with_three_disks_goes_on(survived, capsys):
    assert said(survived) == ("PASS", ["three_disks_went_on"])
    assert disks_judge.expected(survived, disks_judge.report(survived))
    orders = [json.loads(line) for line in (survived.parents[1] / "a/orders.jsonl").read_text().splitlines()]
    orders += [json.loads(line) for line in (survived.parents[1] / "b/orders.jsonl").read_text().splitlines()]
    assert len(orders) == 2 and len({order["event_id"] for order in orders}) == 2
    lines = list(disks_judge.numbers(survived))
    assert [line.split(":")[0].strip() for line in lines] == list(DISKS)


def test_a_machine_that_is_gone_is_no_pass(tmp_path):
    root = played(tmp_path, new=True)
    verdict, reasons = said(root)
    assert verdict == "FAIL" and {"machine_did_not_go_on", "machine_beside_did_not_go_on"} <= set(reasons)
    assert disks_judge.expected(root, disks_judge.report(root))
    assert not (root / "machine-after.json").exists()


def test_a_round_that_is_only_tried_counts_for_nothing(tmp_path):
    root = played(tmp_path, crash=False, **SURVIVES)
    assert said(root) == ("INCOMPLETE", ["no_crash"])
    assert disks_judge.expected(root, disks_judge.report(root))


def edit(path, change):
    text = path.read_text()
    new = change(text)
    assert new != text
    path.write_text(new)


def of_json(path, change):
    def both(text):
        value = json.loads(text)
        change(value)
        return json.dumps(value)
    edit(path, both)


def without_line(text, n):
    lines = text.splitlines(keepends=True)
    return "".join(lines[:n] + lines[n + 1:])


def ended_early(root, text):
    """The connection brings nothing more from the crash on."""
    crash = disks_judge.Run(root)
    disks_judge.one_crash(crash)
    first, *rest = text.splitlines(keepends=True)
    return "".join([first, *(line for line in rest if int(line.split()[0]) < crash.seen), f"{crash.seen + 9} TimeoutError\n"])


@pytest.mark.parametrize("disk", DISKS)
def test_a_number_that_is_missing_on_one_connection_is_found(copy, disk):
    edit(copy / f"heard-{disk}-0.txt", lambda text: without_line(text, 9))
    verdict, reasons = said(copy)
    assert verdict == "FAIL" and f"numbers_of_{disk}" in reasons and f"lines_wrong_on_{disk}" in reasons


def moved(text, n, at):
    """Line n of this connection came at this time."""
    lines = text.splitlines(keepends=True)
    lines[n] = f"{at} {lines[n].split(' ', 1)[1]}"
    return "".join(lines)


@pytest.mark.parametrize("disk", DISKS)
@pytest.mark.parametrize("n", [2, -3, -1])
def test_a_time_that_goes_back_on_one_connection_is_found(copy, disk, n):
    """A line of after the crash that is put where the dying Linux still answers. The last one is how the connection ended."""
    crash = disks_judge.Run(copy)
    disks_judge.one_crash(crash)
    edit(copy / f"heard-{disk}-1.txt", lambda text: moved(text, n, 1 if n == 2 else crash.asked + 20))
    assert said(copy) == ("FAIL", [f"times_of_{disk}_go_back"])


@pytest.mark.parametrize("name", ["three-disks-1", "three-disks-2", "three-disks-3"])
def test_a_line_of_the_dying_linux_in_a_counted_round_is_refused(tmp_path, name):
    """In copies of the counted rounds, for a writer of each disk: one line of after the crash, then all of them. The round itself passes."""
    counted = HERE.parents[1] / "results/three-disks" / name
    assert said(counted) == ("PASS", ["three_disks_went_on"])
    crash, root = disks_judge.Run(counted), Path(shutil.copytree(counted, tmp_path / name))
    disks_judge.one_crash(crash)
    for disk in DISKS:
        path = root / f"heard-{disk}-0.txt"
        whole = path.read_text()
        lines = whole.splitlines(keepends=True)
        late = [n for n, line in enumerate(lines) if n and int(line.split()[0]) > crash.back and line.split()[1].isdecimal()]
        assert len(late) > 90
        for n in late[0], late[len(late) // 2], late[-1]:
            path.write_text(moved(whole, n, crash.asked + 20))
            verdict, reasons = said(root)
            assert verdict == "FAIL" and f"times_of_{disk}_go_back" in reasons
        path.write_text("".join(f"{crash.asked + 20} {line.split(' ', 1)[1]}" if n and int(line.split()[0]) > crash.asked + 20 else line
                                for n, line in enumerate(lines)))
        assert f"writer_of_{disk}_did_not_go_on" in said(root)[1]
        path.write_text(whole)


@pytest.mark.parametrize("disk", DISKS)
def test_a_disk_that_stands_still_is_found(copy, disk):
    edit(copy / f"heard-{disk}-0.txt", lambda text: ended_early(copy, text))
    verdict, reasons = said(copy)
    assert verdict == "FAIL" and {f"writer_of_{disk}_ended", f"writer_of_{disk}_did_not_go_on"} <= set(reasons)


@pytest.mark.parametrize("change,reason", [
    (lambda d: d["tags"].update({"0" * 32 + " more": 1}), "line_of_another_disk_on_data"),
    (lambda d: d["file_system"].update(code=4), "file_system_of_data"),
    (lambda d: d["journal"].update(code=8), "file_system_of_data"),
    (lambda d: d["files"].pop("lines-data-1"), "files_of_data"),
    (lambda d: d["files"].update({"lines-more-0": {}}), "files_of_data"),
    (lambda d: d["files"]["lines-data-1"].update(sha256="0" * 64), "lines_wrong_on_data"),
    (lambda d: d["files"]["lines-data-1"].update(size=d["files"]["lines-data-1"]["size"] + 8192), "lines_wrong_on_data")])
def test_what_is_wrong_on_a_disk_is_found(copy, change, reason):
    of_json(copy / "disk-data.json", change)
    verdict, reasons = said(copy)
    assert verdict == "FAIL" and reason in reasons


def test_a_search_that_finds_too_little_says_nothing(copy):
    of_json(copy / "disk-more.json", lambda d: d["tags"].update({name: 3 for name in d["tags"]}))
    assert said(copy) == ("INCOMPLETE", ["the_search_found_too_little"])


@pytest.mark.parametrize("line", [
    "EXT4-fs error (device vdb): ext4_find_entry:1683: inode #2: comm python: reading directory lblock 0",
    "I/O error, dev vdc, sector 2048 op 0x1:(WRITE) flags 0x800 phys_seg 1 prio class 2",
    "Buffer I/O error on dev vdb, logical block 1", "EXT4-fs (vdc): Remounting filesystem read-only",
    "Aborting journal on device vdb-8."])
def test_an_error_that_the_machine_saw_is_found(copy, line):
    edit(copy / "dmesg.txt", lambda text: text + f"[  50.0] {line}\n")
    assert said(copy) == ("FAIL", ["disk_error_in_the_machine"])


@pytest.mark.parametrize("file,change,verdict,reason", [
    ("mounts.txt", lambda text: text.replace("/more ext4 rw", "/more ext4 ro"), "FAIL", "more_is_not_mounted"),
    ("dmesg.txt", lambda text: without_line(text, 1), "INCOMPLETE", "missing_log_of_the_machine"),
    ("machine-after.json", lambda text: text.replace("dsk_more", "dsk_none"), "FAIL", "a_disk_is_not_the_machines_any_more"),
    ("machine-before.json", lambda text: text.replace("dsk_more", "dsk_data"), "INCOMPLETE", "not_three_disks")])
def test_what_virtax_and_the_machine_say_counts(copy, file, change, verdict, reason):
    edit(copy / file, change)
    found = said(copy)
    assert found[0] == verdict and reason in found[1]


def test_two_names_of_one_disk_are_not_two_disks(copy):
    first = json.loads((copy / "heard-data-0.txt").read_text().splitlines()[0])["device"]
    for n in range(DISKS["more"]["writers"]):
        path = copy / f"heard-more-{n}.txt"
        hello, rest = path.read_text().split("\n", 1)
        path.write_text(json.dumps(dict(json.loads(hello), device=first)) + "\n" + rest)
    assert said(copy) == ("INCOMPLETE", ["not_three_disks"])


def test_a_disk_on_which_nothing_was_open_is_no_pass(copy):
    for path in copy.glob("heard-data-*.txt"):
        lines = [line.split() for line in path.read_text().splitlines()[1:]]
        hello = path.read_text().splitlines()[0]
        path.write_text("\n".join([hello, *(" ".join([*line[:2], "900"] if line[1].isdecimal() else line) for line in lines)]) + "\n")
    assert said(copy) == ("INCOMPLETE", ["nothing_was_open_on_a_disk"])


def test_a_long_line_that_was_begun_after_the_crash_was_not_open_in_it(copy):
    run = disks_judge.Run(copy)
    disks_judge.one_crash(run)
    _, end = disks_judge.down(run)
    late = 0
    for path in copy.glob("heard-boot-*.txt"):
        hello, *lines = path.read_text().splitlines()
        rows = [line.split() for line in lines]
        for row in rows:
            if row[1].isdecimal():
                long = int(row[0]) > end + 400
                late, row[2] = late + long, "300000" if long else "900"
        path.write_text("\n".join([hello, *map(" ".join, rows)]) + "\n")
    assert late
    assert said(copy) == ("INCOMPLETE", ["nothing_was_open_on_a_disk"])


@pytest.mark.parametrize("name", ["dmesg.txt", "disk-boot.json", "heard-more-2.txt", "machine-after.json", "2-panic"])
def test_what_is_not_there_is_no_pass(copy, name):
    path = copy / name
    shutil.rmtree(path) if path.is_dir() else path.unlink()
    assert said(copy)[0] == "INCOMPLETE"


def test_two_crashes_are_not_one(copy):
    def later(text):
        rows = [json.loads(line) for line in text.splitlines()]
        for row in rows:
            if row["step"] == "panic":
                row["data"]["asked_ns"] += 1
        return "".join(json.dumps(row) + "\n" for row in rows)
    edit(copy / "2-panic/events.jsonl", later)
    assert "not_one_crash" in said(copy)[1]


@pytest.mark.parametrize("lost", [False, True])
def test_the_disk_itself_is_read(tmp_path, lost):
    """One block of a line that is not on the disk any more. The name of the file and its size stay."""
    place = tmp_path / "place"
    place.mkdir()
    life, whole = "a" * 32, b""
    for number in range(1, 41):
        whole += disks_judge.record(life, "data", 0, number, 8192)
    (place / "lines-data-0").write_bytes(whole)
    image, first = looked(place, tmp_path / "first")
    writer = disks_judge.Writer.__new__(disks_judge.Writer)
    writer.__dict__.update(disk="data", writer=0, size=8192, hello=dict(life=life), heard=[(0, n, 1) for n in range(1, 41)])
    assert first["files"] == {"lines-data-0": writer.wanted()} and first["tags"] == {life + " data": 40}
    assert first["file_system"]["code"] == 0 and first["bytes"] == image.stat().st_size
    if lost:
        raw = image.read_bytes()
        at = raw.index(f"{life} data 0 7 ".encode())
        with image.open("r+b") as f:
            f.seek(at)
            f.write(f"{life} more 2 9 ".encode() + b"0" * 4000)
        subprocess.run(" ".join([*LOOK, "read", str(image), "|", *LOOK, "look", str(tmp_path / "again")]) + "> again.json",
                       shell=True, check=True, cwd=tmp_path)
        again = json.loads((tmp_path / "again.json").read_text())
        assert again["files"] != first["files"] and again["tags"] == {life + " data": 39, life + " more": 1}


def test_a_disk_that_was_not_read_to_its_end_is_none(tmp_path):
    image = tmp_path / "image"
    image.write_bytes(b"x" * 3 * (1 << 20))
    whole = subprocess.run([*LOOK, "read", str(image)], capture_output=True, check=True).stdout
    for part in whole[:-12], whole[:5000], b"":
        ended = subprocess.run([*LOOK, "look", str(tmp_path / f"to-{len(part)}")], input=part, capture_output=True)
        assert ended.returncode and b"not read to its end" in ended.stderr


class Asked(disks.Three):
    """What virtax is asked for, in this order."""

    def __init__(self):
        super().__init__(7)
        self.words, self.takeover = [], True

    def call(self, action, *args, timeout=120):
        return ""

    def vx(self, *args, timeout=60):
        self.words.append(args)
        name = f"{args[0]}-{len(self.words)}"
        return json.dumps(dict(id=name, address="192.0.2.1", port=20000 + len(self.words)))

    def right_release(self):
        pass

    def inspection(self, timeout=15):
        pass


class Owner:
    run = "disks-x-a"

    def __init__(self):
        self.entries = []

    def provision(self, kind, create):
        row = create("label")
        self.entries.append(dict(name=kind, resource=row["id"]))
        return row


def test_the_disks_are_read_when_their_machine_is_gone(monkeypatch):
    """virtax refuses a disk that another machine has, also when that one is stopped."""
    rig, owner = Asked(), Owner()
    rig.create(owner)
    ports, blocks = [entry["resource"] for entry in owner.entries if entry["name"] == "port"], dict(rig.disks)
    rig.words.clear()
    monkeypatch.setattr(rig, "desk", lambda command, timeout=60: "{}" if "disks_look" in command or " look " in command else "")
    assert dict(rig.look(owner, "x")) == {name: {} for name in DISKS}
    assert rig.words[0] == ("machine", "stop", rig.machine, "--wait")
    assert rig.words[1:4] == [*(("port", "release", port) for port in ports), ("machine", "remove", rig.machine)]
    made, = [words for words in rig.words[4:] if words[:2] == ("machine", "create")]
    assert [made[at + 1] for at, word in enumerate(made) if word == "--block"] == [f"{name}-of-it={disk}" for name, disk in blocks.items()]


def test_the_third_disk_comes_when_the_machine_runs(monkeypatch):
    rig = Asked()
    rig.create(Owner())
    kinds = [words[:2] for words in rig.words]
    assert kinds.index(("machine", "create")) < kinds.index(("machine", "plug"))
    made, = [words for words in rig.words if words[:2] == ("machine", "create")]
    assert made[2] == rig.disks["boot"] and made[made.index("--block") + 1] == f"data={rig.disks['data']}:/data"
    assert "--wait" in made and rig.disks["more"] not in " ".join(made)
    plug, = [words for words in rig.words if words[:2] == ("machine", "plug")]
    assert plug == ("machine", "plug", rig.machine, "block", "more", rig.disks["more"], "--mount", "/more")
    # The program of every other round runs as it is there, with the writers beside it.
    command = made[made.index("--") + 1:]
    assert command[:4] == ("python", "-I", "-c", disks.BESIDE)
    assert command[7:] == ((HERE / "work.py").read_text(), "8080", (HERE / "guest.sh").read_text(), "/dev/console")
    assert command[4] == (HERE / "disks_guest.py").read_text() and json.loads(command[6]) == DISKS


def test_both_programs_of_the_machine_run(tmp_path):
    fake = tmp_path / "python"
    fake.write_text(f"#!/bin/sh\nshift 2\nexec {sys.executable} -I -c \"$@\"\n")
    fake.chmod(0o755)
    done = subprocess.run([sys.executable, "-I", "-c", disks.BESIDE, "import sys; print('writers', sys.argv)", "8081", "{}",
                           "import sys, time; time.sleep(1); print('work', sys.argv)", "8080", "sh", "/dev/console"],
                          capture_output=True, text=True, env=dict(PATH=str(tmp_path)))
    assert done.stdout.splitlines() == ["writers ['-c', '8081', '{}']", "work ['-c', '8080', 'sh', '/dev/console']"]


@pytest.mark.parametrize("waiting,read,why", [
    ("not protected: block more: x", dict(keeps=False), "not protected"),
    (None, dict(keeps=True, pages=2 << 30, machines=[512 << 20] * 3), "too small")])
def test_no_crash_is_ordered_when_a_machine_would_not_outlive_it(tmp_path, monkeypatch, waiting, read, why):
    class Refuses:
        def described(self):
            return dict(waiting=waiting)

        def call(self, *_, **__):
            return "status\n"
    monkeypatch.setattr(disks, "region", lambda rig: read)
    with pytest.raises(virtax.Told, match=why):
        disks.protected(tmp_path, [Refuses(), Refuses()], True)
    assert (tmp_path / "status.txt").read_text() == "status\n"


def test_the_order_goes_out_once_for_both():
    told, orders, crash = [], [], None
    crash = disks.Crash(lambda: orders.append(1) or "said")
    both = [threading.Thread(target=lambda: told.append(crash.wait())) for _ in range(2)]
    both[0].start()
    both[0].join(0.2)
    assert not orders and both[0].is_alive()
    both[1].start()
    for thread in both:
        thread.join(5)
    assert (orders, told) == ([1], ["said", "said"])


def test_a_round_that_breaks_off_lets_the_other_go():
    crash = disks.Crash(lambda: "said")
    crash.both.abort()
    with pytest.raises(RuntimeError, match="no answer"):
        crash.wait()


class Ends:
    """`play` in place of the real one: what it leaves behind and how it ends."""

    def __init__(self, monkeypatch, scan, error=None):
        def play(root, args, stack, rigs, bound):
            stack.callback(disks.search, ["a key"], root)
            if error:
                raise error
        monkeypatch.setattr(disks, "play", play)
        monkeypatch.setattr(disks, "locked_server", nullcontext)
        monkeypatch.setattr(disks, "Three", lambda number: None)
        monkeypatch.setattr(disks, "One", lambda number: None)
        monkeypatch.setattr(disks, "key_scan", scan)
        monkeypatch.setattr(disks, "report", lambda root: dict(verdict="PASS", reasons=["three_disks_went_on"]))
        monkeypatch.setattr(disks, "expected", lambda root, said: True)

    @staticmethod
    def of(root):
        return disks.ended(root, argparse.Namespace(server=7, run="x", crash=False, takeover=True))


def no_time(keys, root):
    raise subprocess.TimeoutExpired(["bash", "the file of a key"], 120)


@pytest.mark.parametrize("scan,word", [(lambda *_: "FOUND", "FOUND"), (lambda *_: "unchecked", "unchecked"), (no_time, "TimeoutExpired")])
@pytest.mark.parametrize("error", [None, virtax.Told("too small"), RuntimeError("something else")], ids=["ended", "told", "error"])
def test_a_folder_that_may_hold_a_key_is_never_a_good_end(tmp_path, monkeypatch, capsys, scan, word, error):
    assert Ends(monkeypatch, scan, error).of(tmp_path) == disks.KEY
    assert json.loads((tmp_path / disks_judge.SCAN).read_text()) == dict(key_scan=word)
    said = capsys.readouterr()
    assert "Keep this folder private" in said.out and "the file of a key" not in said.out + said.err


@pytest.mark.parametrize("error,code", [(None, 0), (virtax.Told("too small"), disks.SMALL), (RuntimeError("something else"), 1)])
def test_a_folder_that_was_searched_ends_as_its_run(tmp_path, monkeypatch, error, code):
    assert Ends(monkeypatch, lambda *_: "checked", error).of(tmp_path) == code


def test_a_run_that_was_never_searched_is_not_for_others(tmp_path, monkeypatch):
    ends = Ends(monkeypatch, lambda *_: "checked")
    monkeypatch.setattr(disks, "play", lambda *_: None)
    assert ends.of(tmp_path) == disks.KEY


@pytest.mark.parametrize("change", [lambda f: f.unlink(), lambda f: f.write_text("{}"), lambda f: f.write_text("[]"), lambda f: f.write_text(""),
                                    lambda f: f.write_text('{"key_scan": "FOUND"}'), lambda f: f.write_text('{"key_scan": "unchecked"}')])
def test_without_a_search_for_keys_there_is_no_pass(copy, change):
    change(copy / disks_judge.SCAN)
    assert said(copy) == ("INCOMPLETE", ["not_searched_for_keys"])
    assert not disks_judge.expected(copy, disks_judge.report(copy))


def test_the_search_is_the_last_thing_that_happens(survived):
    """Whatever is written into the folder behind it was not searched. The verdict alone comes later."""
    last = (survived / disks_judge.SCAN).stat().st_mtime_ns
    assert all(file.stat().st_mtime_ns <= last for file in survived.rglob("*") if file.is_file())


def test_what_names_things_of_the_server_is_not_in_the_folder_of_the_run(survived):
    private = survived.parents[1] / "a" / f"after-{survived.name}"
    assert {file.name for file in private.iterdir()} == {"steps.txt", "kept.txt", "journal.txt"}
    assert private.stat().st_mode & 0o777 == 0o700
    text = (private / "journal.txt").read_text()
    assert text == "of the server\n"
    assert not [file for file in survived.rglob("*") if file.is_file() and text.encode() in file.read_bytes()]


def test_every_writer_has_its_place():
    assert WRITERS == [("boot", 0), ("boot", 1), ("data", 0), ("data", 1), ("more", 0), ("more", 1), ("more", 2)]
    assert all(plan["size"] % 4096 == 0 for plan in DISKS.values())
