# SPDX-License-Identifier: Apache-2.0
"""What page.py says of a page of memory that the hardware calls broken. The servers are written down here by hand."""
from contextlib import ExitStack, nullcontext
import json
import os
from pathlib import Path
import shlex
import struct
import subprocess
import sys

import pytest

import cluster
import died
import page

HERE = Path(__file__).resolve().parent
PAGE = 4096


def found(case, takeover=True, recovers=True, **more):
    panicked = case == "kernel" or not recovers
    kept = takeover or not (panicked or page.CASES[case])
    machines = [dict(machine=i, on=on, then_on=on, phase="running", went_on=on == "worker-2" or kept, starts=1,
                     old_connections="continuous", marker=True, silent_s=1) for i, on in enumerate(["worker-2", "worker-3"] * 4)]
    looks = [dict(has=[], beside=[n > 9 for n in range(16)], pages=9, free_mib=900, machines=0),
             dict(has=[], beside=[True] * 15 + [False], pages=99, free_mib=200, machines=2)]
    if not takeover:
        looks = [dict(look, free_mib=None, beside=[False] * 16) for look in looks]
    return dict(dict(case=case, takeover=takeover, recovers=recovers, load=1.0, page="0x140abc", times=2, panicked=panicked,
                     named=not panicked, planted=page.CASES[case] and not panicked, own_read=case == "kernel", its_monitor=77,
                     status=page.REPORTS[case].split()[1], processor=1, log=[("1", "b400080000000000")] if panicked else [],
                     ended=None if panicked else [] if case == "found-panic" else [77], marked=None if panicked else True, marked_later=None if panicked else True,
                     its_page=case == "kernel" and takeover, second_linux=takeover if panicked or page.CASES[case] else None,
                     reset_by_hand_s=None, fill=[] if panicked else looks, still=[m["went_on"] for m in machines], machines=machines), **more)


@pytest.mark.parametrize("takeover", [True, False])
@pytest.mark.parametrize("case,recovers", [*((case, True) for case in page.CASES), ("read", False)])
def test_what_a_linux_owes_to_its_machines(case, recovers, takeover):
    said = found(case, takeover, recovers)
    assert page.as_it_should_be(said) and page.words(said).endswith("\nas it should be")


SAW = died.of_the_end("hardware")


def looked(case, recovers=True, **more):
    """A build of ours that looks at what ended Linux. After an error of the hardware its machines start again."""
    panicked = case == "kernel" or not recovers
    return dict(found(case, not panicked, recovers), takeover=True, **dict(dict(looks=died.of_the_end("hardware" if panicked else "x")), **more))


@pytest.mark.parametrize("case,recovers", [("kernel", True), ("read", False)])
def test_a_build_that_looks_says_why_no_machine_goes_on(case, recovers):
    said = looked(case, recovers)
    assert page.as_it_should_be(said) and f"let no machine go on: {died.REFUSED['hardware']}" in page.words(said)
    for edit in (dict(looks=died.of_the_end("x")), dict(looks=dict(SAW, told=[])), dict(looks=dict(SAW, refused=["another"])),
                 dict(second_linux=True)):
        wrong = dict(said, **edit)
        assert not page.as_it_should_be(wrong) and page.words(wrong).endswith("\nNOT as it should be")
    # Asked without the word: it should have gone on.
    del said["looks"]
    assert not page.as_it_should_be(said)


@pytest.mark.parametrize("case", ["read", "read-panic", "found-panic"])
def test_an_error_that_linux_survived_is_no_reason(case):
    said = looked(case)
    assert page.as_it_should_be(said) and "saw no error of the hardware" in page.words(said)
    assert not page.as_it_should_be(dict(said, looks=SAW))


def test_a_machine_that_goes_on_is_no_refusal():
    for looks in (SAW, died.of_the_end("x")):
        assert not page.as_it_should_be(dict(found("kernel"), looks=looks))


def test_only_our_build_looks(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr("sys.argv", ["page.py", "kernel", str(tmp_path / "new"), "--looks"])
    with pytest.raises(SystemExit) as end:
        page.main()
    assert end.value.code == 2 and "--looks is about" in capsys.readouterr().err and not (tmp_path / "new").exists()


GIVEN = [dict(has=[], beside=[True] * 16, pages=9, free_mib=900, machines=0),
         dict(has=[88], beside=[True] * 16, pages=99, free_mib=500, machines=1)]
FEW = [dict(has=[], beside=[False] * 16, pages=9, free_mib=900, machines=0),
       dict(has=[], beside=[True] * 8 + [False] * 8, pages=99, free_mib=200, machines=2)]

ROOM = dict(overcommit=4, linux_free_mib=700, total_mib=3072, in_use_mib=700, given_mib=2304)
SMALL = [dict(has=[], beside=[False] * 16, pages=9, free_mib=900, machines=0, refused="768 MiB: Refused", room=ROOM)]


def test_a_server_that_takes_no_more_machines_after_a_crash():
    said = found("read-panic", fill=SMALL)
    assert page.as_it_should_be(said) and "does NOT show whether one would get it" in page.words(said)
    assert "its own Linux had 700 MiB free, and 2304 of 4 times 3072 MiB were promised" in page.words(said)
    assert "At the end it was NOT marked" in page.words(found("read-panic", marked_later=False))


@pytest.mark.parametrize("case,takeover,edit", [
    ("read", True, dict(fill=GIVEN)), ("read-panic", True, dict(fill=GIVEN)), ("found-panic", True, dict(fill=GIVEN)),
    ("read", True, dict(fill=FEW)), ("read", False, dict(fill=GIVEN[:1])),
    ("read", True, dict(ended=[77, 78])), ("read", True, dict(ended=[])), ("found-panic", True, dict(ended=[77])),
    ("read-panic", True, dict(marked_later=False)), ("read", True, dict(fill=SMALL)), ("read-panic", True, dict(fill=SMALL, marked=False)),
    ("read-panic", True, dict(fill=SMALL, marked_later=False)),
    ("read", True, dict(marked=False)), ("read", False, dict(marked=False)), ("read", True, dict(named=False)),
    ("read-panic", True, dict(planted=False)), ("read", True, dict(planted=True)),
    ("read", True, dict(panicked=True, second_linux=True)), ("found-panic", True, dict(second_linux=False)),
    ("kernel", True, dict(panicked=False)), ("kernel", True, dict(own_read=False)), ("kernel", True, dict(its_page=False)),
    ("kernel", True, dict(reset_by_hand_s=90)), ("read", True, dict(still=[True] * 7 + [False]))])
def test_what_is_not_as_it_should_be(case, takeover, edit):
    said = dict(found(case, takeover), **edit)
    assert not page.as_it_should_be(said) and page.words(dict(said, fill=said["fill"] or GIVEN, ended=said["ended"] or [])).endswith("\nNOT as it should be")


@pytest.mark.parametrize("machine,edit", [(1, dict(went_on=False)), (0, dict(went_on=False)), (1, dict(marker=False)),
                                          (0, dict(marker=False)), (3, dict(phase="stopped"))])
def test_a_machine_with_a_caller_that_suffered(machine, edit):
    said = found("read-panic")
    said["machines"][machine].update(edit)
    assert not page.as_it_should_be(said)


def test_the_words_name_who_got_the_page():
    assert "GIVEN to a machine again" in page.words(found("read", fill=GIVEN))
    said = page.words(found("read"))
    assert "no machine has the broken page" in said and "15 of the 16 pages beside it in use" in said
    assert "and 1 more ended with it" in page.words(found("read", ended=[77, 78]))
    assert "its machine has it again" in page.words(found("kernel"))


@pytest.mark.parametrize("case,status", list(page.REPORTS.items()))
def test_the_error_is_what_the_text_says(monkeypatch, case, status):
    """The bits as Linux names them in arch/x86/include/asm/mce.h."""
    asked = []
    monkeypatch.setattr(page.died, "qmp", lambda command, arguments: asked.append(arguments["command-line"]) or "")
    page.report(status, 0x140abc)
    mce, processor, bank, bits, state, address, misc = asked[0].split()
    has = {name for name, bit in dict(valid=63, over=62, uncorrected=61, address=58, damaged=57, deferred=44, poison=43).items()
           if int(bits, 16) >> bit & 1}
    assert has == {"valid", "address", "poison", "deferred" if case == "found-panic" else "uncorrected"}
    assert int(state, 16) == {"found-panic": 0, "kernel": 4}.get(case, 7)
    # An error of poison in bank 1 is always one of a program for Linux on a processor of AMD's families 17h to 1Ah
    # (quirk_zen_ifu in arch/x86/kernel/cpu/mce/core.c), so there it cannot be the kernel's own read.
    assert (mce, processor, address, misc) == ("mce", "1", "0x140abc000", "0x0") and (bank == "1") == (case != "kernel")


@pytest.mark.parametrize("ends_at,times", [(1, 1), (2, 2), (99, page.MOST)])
def test_the_read_is_reported_again_until_the_machine_has_ended(monkeypatch, ends_at, times):
    """As a broken place would. Rust's handler swallows the first signal, so the first uncounted run on a server ended nobody."""
    said = [page.READ]
    monkeypatch.setattr(page, "report", lambda what, at: said.append(what))
    monkeypatch.setattr(page, "monitors", lambda: {5, 77} if len(said) < ends_at else {5})
    monkeypatch.setattr(page.time, "sleep", lambda _: None)
    assert page.read_again(7, 77) == times and said == [page.READ] * times


def test_a_region_that_does_not_answer_is_no_empty_one(monkeypatch):
    """The first uncounted run took a question that failed for a server that keeps nothing."""
    says = dict(keeps=True, free=900 << 20)
    monkeypatch.setattr(page, "on_it", lambda name, *words: says)
    assert page.left(True) == 900
    says = dict(keeps=False, error="CalledProcessError: vx")
    with pytest.raises(RuntimeError, match="CalledProcessError"):
        page.left(True)
    assert page.left(False) is None


def test_an_error_that_qemu_cannot_make_ends_the_run(monkeypatch):
    monkeypatch.setattr(page.died, "qmp", lambda *_: "MCE injection not supported")
    with pytest.raises(RuntimeError, match="does not make such an error"):
        page.report(page.READ, 1)


def test_the_state_of_the_processor_is_named():
    """A real error can come with a damaged one, and then the registers of a machine on it are in doubt."""
    said = found("kernel")
    assert "processor 1, whose state QEMU called whole" in page.words(said) and "status b400080000000000" in page.words(said)
    assert "called damaged" in page.words(dict(said, status="0xb600080000000000"))
    line = "[  91.1] mce: [Hardware Error]: CPU 1: Machine Check Exception: 4 Bank 1: b400080000000000\n"
    assert page.STATUS.findall(line) == [("1", "b400080000000000")]
    assert not [status for status in page.REPORTS.values() if int(status.split()[1], 16) >> page.DAMAGED & 1]


def test_linux_word_of_this_page_and_of_no_other():
    words = page.dealt_with(0x140abc)
    assert words.search(b"[ 91.1] Memory failure: 0x140abc: recovery action for dax page: Failed")
    assert words.search(b"Kernel panic - not syncing: Fatal local machine check")
    assert not words.search(b"Memory failure: 0x140abd: recovery action for dax page: Failed")


def test_a_new_machine_takes_its_time():
    """It begins some seconds after virtax has made it, and until then nothing changes in the region."""
    def says(*numbers):
        left = iter(numbers)
        return lambda: next(left)
    quiet = dict(wait=lambda _: None)
    assert page.standing(says(900, 900), **quiet) == 900
    assert page.standing(says(900, 900, 900, 400, 250, 250), most=300, **quiet) == 250
    assert page.standing(says(None, None), **quiet) is None
    with pytest.raises(TimeoutError):
        page.standing(says(*[900] * 61), most=300, **quiet)


@pytest.mark.parametrize("gives_at,machines", [(None, 3), (2, 2)])
def test_the_region_is_filled_until_the_page_has_an_owner_or_little_is_left(monkeypatch, gives_at, machines):
    made, room = [], [1700]

    class More:
        def __init__(self, memory, *program):
            self.memory = memory

        def create(self, owner):
            assert self.memory <= room[0] - page.SPARE
            made.append(owner)
            room[0] -= self.memory - 60

    monkeypatch.setattr(page, "More", More)
    monkeypatch.setattr(page, "session", nullcontext)
    monkeypatch.setattr(page, "left", lambda takeover: room[0])
    monkeypatch.setattr(page.time, "sleep", lambda _: None)
    monkeypatch.setattr(page, "standing", lambda ask, most=None: ask() if most is None or ask() <= most else pytest.fail("not full"))
    monkeypatch.setattr(page, "monitors", lambda: set(range(5 + len(made))))
    monkeypatch.setattr(page, "on_it", lambda *_: dict(has=[5] if len(made) == gives_at else [], beside=[True] * 16, pages=1))

    class Stack:
        def enter_context(self, context):
            return context.__enter__()

    looks = page.fill(Stack(), "read-1", 7, True)
    assert [look["machines"] for look in looks] == list(range(machines + 1)) and bool(looks[-1]["has"]) == bool(gives_at)
    assert gives_at or looks[-1]["free_mib"] - page.SPARE < page.LEAST
    assert len(set(made)) == len(made)


@pytest.mark.parametrize("why", ["Refused", "TimeoutError"])
def test_the_filling_ends_when_no_machine_comes_up(monkeypatch, tmp_path, why):
    """virtax says that it has no room, and has made nothing then. Or it makes the machine, and that never runs. Nothing of either
    may stay behind, and neither may end the test. Only what the server is asked is left out here."""
    rows, passed = [], []

    def desk(rig, command, timeout=120):
        kind, what, *words = shlex.split(command.split("; ")[-1])[3:]
        if what == "list":
            return json.dumps({kind + "s": [row for row in rows if row["labels"]["witness"] == words[1].partition("=")[2]]})
        if what == "create":
            if kind == "machine" and why == "Refused":
                raise RuntimeError(cluster.NO_ROOM)
            rows.append(dict(id=f"{kind}-1", labels=dict(witness=words[words.index("--label") + 1].partition("=")[2]), phase="starting"))
            return json.dumps(rows[-1])
        row, = (row for row in rows if row["id"] == words[0])
        if what == "stop":
            row["phase"] = "stopped"
        if what == "remove":
            rows.remove(row)
        return json.dumps(row)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(page.More, "desk", desk)
    monkeypatch.setattr(page.More, "disk", lambda self, owner: "disk-1")
    monkeypatch.setattr(page, "standing", lambda ask, most=None: 900)
    monkeypatch.setattr(page, "monitors", lambda: {1})
    monkeypatch.setattr(page, "on_it", lambda *_: dict(has=[], beside=[False] * 16, pages=1))
    monkeypatch.setattr(page, "room", lambda: ROOM)
    monkeypatch.setattr(cluster.time, "sleep", passed.append)
    monkeypatch.setattr(cluster.time, "monotonic", lambda: 1000 + sum(passed))
    with ExitStack() as stack:
        look, = page.fill(stack, "read-1", 7, True)
        assert [row["id"] for row in rows] == ["network-1"] + ["machine-1"] * (why != "Refused")
    assert look["refused"] == "768 MiB: " + why and look["free_mib"] == 900 and look["machines"] == 0 and look["room"] == ROOM
    assert rows == [] and sum(passed) >= 60 and list((tmp_path / ".lab/sessions").iterdir()) == []


def test_what_a_server_can_still_give(monkeypatch):
    """The two numbers that virtax refuses by: what it has promised of the region, and what the server's own Linux has free."""
    says = dict(memoryTotal=3 << 30, memoryInUse=1 << 30, memoryGiven=2304 << 20, overcommit=1)
    monkeypatch.setattr(page.Rig, "call", lambda self, action, command, **_: json.dumps(says) if "node get worker-3" in command else "1234944\n")
    monkeypatch.setattr(page, "HIT", page.Rig(62))
    assert page.room() == dict(overcommit=1, linux_free_mib=1206, total_mib=3072, in_use_mib=1024, given_mib=2304)


def test_the_region_is_promised_more_than_once_and_then_as_before(monkeypatch, tmp_path):
    """Of a region that is promised once a third would stay with no machine, and the broken page may lie there."""
    toml, asked = tmp_path / "worker.toml", []
    toml.write_text(was := "[common]\novercommit = 1.5\n\n[own]\nname = \"worker-3\"\n")

    def call(action, command, **_):
        asked.append(command)
        if "sed" not in command:
            return "yes\n" if "raise loaded" in command else ""
        return subprocess.run(["bash", "-c", command.replace("/etc/virtax/worker.toml", shlex.quote(str(toml)))], check=True,
                              capture_output=True, text=True).stdout

    class Hit:
        pass

    Hit.call = staticmethod(call)
    monkeypatch.setattr(page, "HIT", Hit)
    monkeypatch.setattr(page, "room", lambda: dict(overcommit=4 if "overcommit = 4.0" in toml.read_text() else 1))
    page.promise(4)
    page.promise(4)
    assert toml.read_text() == was.replace("[own]\n", "[own]\novercommit = 4.0 # page.py\n")
    assert sum("systemctl restart virtax-worker" in command for command in asked) == 2 and "raise loaded" in asked[-1]
    page.promise(None)
    assert toml.read_text() == was
    # The worker did not take it: nothing may be filled then.
    monkeypatch.setattr(page, "room", lambda: dict(overcommit=1))
    monkeypatch.setattr(page, "wait_for", lambda ask, end: (None, ask() and None))
    with pytest.raises(RuntimeError, match="promise"):
        page.promise(4)


class Ended:
    """A machine whose program has ended, as virtax tells of it."""
    machine = "mch_1"

    def __init__(self, *says):
        self.says, self.orders = iter(says), []

    def vx(self, *args, **_):
        now = next(self.says)
        if now is None:
            raise RuntimeError("vx machine get")
        return json.dumps(dict(id="mch_1", shape={}, wanted="running", phase=now))


def test_each_new_word_of_virtax_on_the_machine_is_kept(monkeypatch):
    class Over:
        times = 0

        def wait(self, _):
            self.times += 1
            return self.times > 5

    clocks = iter(range(100))
    monkeypatch.setattr(page, "clock", lambda: next(clocks))
    said = []
    page.listen(Ended("running", "running", None, None, "stopped"), said, Over())
    assert said == [dict(at_ns=0, phase="running", wanted="running"), dict(at_ns=2, phase=None), dict(at_ns=4, phase="stopped", wanted="running")]


@pytest.mark.parametrize("runs_after,orders", [(0, []), (1, ["start"]), (3, ["start", "stop --force --wait", "start"]),
                                               (9, ["start", "stop --force --wait", "start"])])
def test_its_owner_wants_the_machine_back(monkeypatch, runs_after, orders):
    """What an owner would do, one after the other. Nothing of that is ordered when it runs by itself."""
    given = []

    class Rig:
        machine = "mch_1"

        def desk(self, command, **_):
            given.append(" ".join(command.split("vx machine ")[1].split(" 2>&1")[0].split()))
            return "error: it is running\nit ended with 1\n"

    monkeypatch.setattr(page, "monitors", lambda: {5, 77})
    monkeypatch.setattr(page, "on_it", lambda name, what, pid, text: 9 if pid == 77 and len(given) >= runs_after else None)
    monkeypatch.setattr(page, "wait_for", lambda ask, end: (7, True) if ask() else (None, None))
    steps = page.wanted_back(Rig(), "text")
    assert [step["order"] for step in steps] == (orders or ["none"])
    assert given == [order.replace(" ", " mch_1 ", 1) if " " in order else order + " mch_1" for order in orders]
    assert bool(steps[-1]["ran_ns"]) == (runs_after < 9)
    assert not orders or steps[0]["said"] == "error: it is running\nit ended with 1"


def test_the_words_say_what_its_owner_sees():
    said = found("read-panic", asked_ns=0, crashed_ns=5 * 10**9, its_words=[dict(at_ns=1, phase="running"), dict(at_ns=17 * 10**9, phase="stopped")],
                 its_new_start=[dict(order="start", asked_ns=60 * 10**9, ran_ns=63 * 10**9, said="it ended with 0")])
    text = page.words(said)
    assert "running 5.0 s before the crash, stopped 12.0 s after it" in text and "`vx machine start`: it ran 3.0 s later" in text
    said["its_new_start"][0].update(ran_ns=None)
    assert "`vx machine start`: it did NOT run" in page.words(said) and page.as_it_should_be(said)
    said.update(its_words=said["its_words"][:1], its_new_start=[dict(order="none", asked_ns=1, ran_ns=2, said="")])
    assert "it ran again by itself" in page.words(said) and "stopped" not in page.words(said)
    # Without a crash the time is that of the first report.
    assert "running 0.0 s after the first report" in page.words(dict(said, case="read", planted=False, second_linux=None, crashed_ns=None))


def monitor(proc, pid, memory, comm="virtax-vmm", vcpu=True):
    """A program with one piece of memory: at each place the number of its page and what is in that, or nothing."""
    of = proc / str(pid)
    (of / "fd").mkdir(parents=True)
    (of / "fd/9").symlink_to("anon_inode:kvm-vcpu:0" if vcpu else "/dev/null")
    (of / "comm").write_text(comm + "\n")
    first = 0x10
    (of / "maps").write_text(f"{8 * PAGE:x}-{9 * PAGE:x} rw-p 00000000 00:00 0 [heap]\n"
                             f"{first * PAGE:x}-{(first + len(memory)) * PAGE:x} rw-s 00000000 00:06 90 /dev/virtax-memory\n")
    table, data = bytearray(first * 8), bytearray(first * PAGE)
    for one in memory:
        table += struct.pack("<Q", 1 << 63 | 1 << 55 | one[0] if one else 0)
        data += one[1] if one else bytes(PAGE)
    (of / "pagemap").write_bytes(table)
    (of / "mem").write_bytes(data)


def asked(proc, *words):
    """The program as it runs on a server, with another folder in the place of /proc."""
    text = (HERE / "next/pages.py").read_text().replace('Path("/proc")', f"Path({str(proc)!r})")
    done = subprocess.run([sys.executable, "-I", "-c", text, *map(str, words)], capture_output=True, text=True, timeout=20)
    return json.loads(done.stdout) if not done.returncode else done.stderr


def test_the_pages_of_the_machines(tmp_path):
    text = os.urandom(16).hex()
    whole = text.encode() * 128
    monitor(tmp_path, 12, [(500, bytes(PAGE)), None, (700, whole), (701, whole[1:] + whole[:1])])
    monitor(tmp_path, 9, [(702, bytes(PAGE)), (900, bytes(PAGE))])
    monitor(tmp_path, 13, [(699, bytes(PAGE))], vcpu=False)
    monitor(tmp_path, 14, [(698, bytes(PAGE))], comm="virtax-worker")
    assert asked(tmp_path, "find", 12, text) == 700
    assert asked(tmp_path, "find", 9, text) is None
    assert asked(tmp_path, "who", 700, 2) == dict(has=[12], beside=[False, False, True, True], pages=5)
    assert asked(tmp_path, "who", 703, 1) == dict(has=[], beside=[True, False], pages=5)


def test_a_kernel_that_does_not_say_which_page_it_is(tmp_path):
    """It says so to root alone, and else it gives a 0 that looks like an answer."""
    monitor(tmp_path, 12, [(0, bytes(PAGE))])
    assert "does not say which page" in asked(tmp_path, "who", 700, 2)


def test_the_programs_of_the_machines_are_python():
    for text in (page.VICTIM, page.FULL):
        compile(text, "machine", "exec")
