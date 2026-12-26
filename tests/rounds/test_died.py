"""What died.py says of a server that died of something else than a panic. The machines are written down here by hand."""
from contextlib import nullcontext
import json
from pathlib import Path
import re
from types import SimpleNamespace

import pytest

import died
from virtax import TODAY
from witness import save
import work

SEC = died.SEC
PLANTED = sorted(died.SAYS)
STOPS = Path(__file__).resolve().parents[2] / "results/stop-check/2"


def found(way, takeover=True, **more):
    becomes = died.expected(way, takeover, "looks" in more)
    goes_on = becomes != "again"
    machines = [dict(machine=i, on=on, then_on=on, phase="running", went_on=on == "worker-2" or goes_on,
                     starts=1 if on == "worker-2" or goes_on else 2, old_connections="continuous", marker=True, silent_s=1)
                for i, on in enumerate(["worker-2", "worker-3"] * 4)]
    if way in died.SAYS:
        no_word = way == "triple" or way == "stack" and takeover
        first = dict(first=dict(login_s=9.0, answered_s=11.0)) if way == "twice" else {}
        more = dict(dict(planted=True, named=not no_word, said_s=None if no_word else 0.0, lived=becomes == "lives", **first), **more)
    return dict(dict(way=way, takeover=takeover, second_linux=becomes == "second", load=1.0, login_s=9.0, worker_s=11.0,
                     leader=["ctl-1", "ctl-2"], guests=[{"worker-2": 4, "worker-3": 4}] * 2, machines=machines), **more)


@pytest.mark.parametrize("way", sorted(died.WAYS))
@pytest.mark.parametrize("takeover", [True, False])
def test_as_the_limits_say(way, takeover):
    said = found(way, takeover)
    assert died.as_promised(said)
    assert died.words(said).endswith("\nas expected" if way in PLANTED else "\nas docs/LIMITS.md says")


def test_what_becomes_of_a_server():
    """Only a wrong write in a program's call is nothing that a server as Ubuntu sets it up dies of."""
    assert {way for way in died.WAYS if died.expected(way, False) != "again"} == {"program"}
    assert {way for way in died.WAYS if died.expected(way, True) == "again"} == {"reset", "off", "triple", "swap", "twice"}
    assert "its Linux ran on after" in died.words(found("program", False)) and "login" not in died.words(found("program", False))


@pytest.mark.parametrize("way,takeover,edit", [
    ("interrupt", True, dict(planted=False)), ("interrupt", False, dict(named=False)), ("hardware", True, dict(named=False)),
    ("stack", False, dict(named=False)), ("triple", True, dict(planted=False)), ("program", False, dict(lived=False)),
    ("receive", False, dict(lived=True)), ("memory", True, dict(second_linux=False)), ("triple", True, dict(second_linux=True)),
    ("program", True, dict(second_linux=False, lived=True)), ("swap", True, dict(named=False)), ("twice", True, dict(first=None)),
    ("twice", True, dict(second_linux=True)), ("swap", True, dict(first=dict(login_s=9.0, answered_s=11.0)))])
def test_a_server_that_died_of_something_else_does_not_count(way, takeover, edit):
    said = dict(found(way, takeover), **edit)
    assert not died.as_promised(said) and died.words(said).endswith("\nNOT as expected")
    assert ("does not show the planted fault" in died.words(said)) == ("planted" in edit)


@pytest.mark.parametrize("way", PLANTED)
def test_a_build_that_looks_says_what_it_saw(way):
    """Only an error of the hardware is a reason, and only an NMI is not clear."""
    said = found(way, looks=died.of_the_end(way))
    assert died.as_promised(said) and died.words(said).endswith("\nas expected")
    assert said["second_linux"] == (died.WAYS[way] and way not in ("hardware", "firmware"))
    says = dict(hardware="let no machine go on: an error of the hardware ended the dead Linux (machine check), login",
                firmware="let no machine go on: an error of the hardware ended the dead Linux (GHES: Fatal hardware error)",
                nmi="is not known: it ended for an NMI, which can be a person's order or an error of the hardware")
    assert says.get(way, "saw no error of the hardware").removesuffix(", login") in died.words(said).splitlines()[0]


REASON, NMI = died.REFUSED["hardware"], died.NOT_KNOWN["nmi"]


@pytest.mark.parametrize("way,refused,unclear,told", [
    ("hardware", [], [], []), ("hardware", [REASON], [], []), ("hardware", ["the kept disk is left alone"], [], None),
    ("hardware", [REASON, "another"], [], None), ("hardware", [died.REFUSED["firmware"]], [], None), ("hardware", [], [NMI], None),
    ("nmi", [], [], []), ("nmi", [], [NMI], []), ("nmi", [REASON], [], None), ("nmi", [], [NMI, NMI], None),
    ("interrupt", [REASON], [], None), ("interrupt", [], [NMI], None),
    ("interrupt", [], ["what ended the dead Linux is not known: its log has no line of a panic"], None)])
def test_a_build_that_says_something_else_does_not_count(way, refused, unclear, told):
    looks = dict(refused=refused, unclear=unclear, told=refused + unclear if told is None else told)
    said = found(way, looks=looks)
    assert not died.as_promised(said) and died.words(said).endswith("\nNOT as expected")
    assert ("does NOT say all of that" in died.words(said)) == (told == [] and bool(refused + unclear))


def test_a_machine_that_goes_on_is_no_refusal():
    """What the build de53afe1b does, asked as a build that looks, and the other way round."""
    assert not died.as_promised(dict(found("hardware"), looks=dict(refused=[], unclear=[], told=[])))
    assert not died.as_promised(dict(found("hardware"), looks=died.of_the_end("hardware")))
    asked_without = found("hardware", looks=died.of_the_end("hardware"))
    del asked_without["looks"]
    assert not died.as_promised(asked_without)


@pytest.mark.parametrize("way,words", [("reset", ["--takeover"]), ("hardware", [])])
def test_only_our_build_looks_and_only_after_a_planted_fault(monkeypatch, tmp_path, capsys, way, words):
    monkeypatch.setattr("sys.argv", ["died.py", way, str(tmp_path / "new"), "--looks", *words])
    with pytest.raises(SystemExit) as end:
        died.main()
    assert end.value.code == 2 and "--looks is about" in capsys.readouterr().err and not (tmp_path / "new").exists()


def test_what_our_second_linux_saw_is_read_from_the_server():
    text = f"[    0.9] mce: x\nraise-first: NOT GOING ON: {REASON}\nraise-first: nothing goes on; the server starts again\n"
    assert died.looked(text, f"the last crash: {REASON}.") == died.of_the_end("hardware")
    assert died.looked(text, "no crash is written down") == dict(refused=[REASON], unclear=[], told=[])
    text = f"raise-first: {NMI}\nraise-first: all 2 processors stopped\n"
    assert died.looked(text, f"Look at the server's hardware: {NMI}") == died.of_the_end("nmi")
    assert died.looked("raise-first: all 2 processors stopped\n", "") == died.of_the_end("interrupt")


def test_an_nmi_is_sent_to_a_server_that_panics_on_it(monkeypatch):
    sent, orders = [], []
    monkeypatch.setattr(died, "qmp", lambda order: orders.append(order) or {})
    died.ready_to_die(lambda kind, command, timeout: sent.append(command) or "10 1 1 0", "nmi")
    assert "unknown_nmi_panic=1 > /etc/sysctl.d" in sent[0] and "die.ko" not in "".join(sent)
    assert died.die("nmi", lambda kind, command, timeout: sent.append(command)) is None
    assert orders == ["inject-nmi"] and "die: planted by a test: nmi" in sent[-1]


@pytest.mark.parametrize("way", PLANTED)
def test_a_machine_without_what_was_on_its_disk_is_not_as_expected(way):
    said = found(way)
    said["machines"][1]["marker"] = False
    assert not died.as_promised(said)


@pytest.mark.parametrize("way", died.ONLY_OURS)
def test_what_is_about_our_second_linux_needs_our_release(monkeypatch, tmp_path, capsys, way):
    monkeypatch.setattr("sys.argv", ["died.py", way, str(tmp_path / "new")])
    with pytest.raises(SystemExit) as end:
        died.main()
    assert end.value.code == 2 and "needs our release" in capsys.readouterr().err and not (tmp_path / "new").exists()


def test_the_panic_of_a_swap_counts_only_when_nothing_was_loaded():
    text = (Path(died.__file__).parent / "die.c").read_text()
    said, = re.findall(r'panic\("(.*)", kexec_crash_loaded\(\) \? "a" : "no"\);', text)
    line = "[  91.0] Kernel panic - not syncing: "
    assert [bool(died.SAYS["swap"].search((line + said.replace("%s", word)).encode())) for word in ("no", "a")] == [True, False]


OOPS = (STOPS / "oops-1/console.txt").read_bytes().decode(errors="replace")
OOPS = "die: planted by a test: interrupt\n" + OOPS[OOPS.index("BUG: kernel NULL pointer dereference"):]


@pytest.mark.parametrize("second,starts,text,ends_well", [
    (True, "aa", OOPS, True), (None, "aa", OOPS, False), (True, "ab", OOPS, False), (True, "a-", OOPS, False),
    (True, "aa", "die: planted by a test: interrupt\n", False)])
def test_the_second_crash_waits_for_every_machine(monkeypatch, tmp_path, second, starts, text, ends_well):
    """Machines 1 and 3 are on the server that dies. An answer from before the crash is none."""
    (tmp_path / "console.txt").write_text("login: ")
    monkeypatch.setattr(died, "folder_of_the_server", lambda: tmp_path)
    monkeypatch.setattr(died, "boot", lambda rig: "another")
    monkeypatch.setattr(died, "HIT", SimpleNamespace(second=lambda: second))

    def die(way, call):
        assert way == "interrupt"
        for i, start in zip((1, 3), starts):
            for later, one in ((0, "a"), (5 * SEC, None if start == "-" else start)):
                save(tmp_path / f"{i}.jsonl", dict(at_ns=died.clock() + later, took_ms=1, boot=one, disk="d"))
        with (tmp_path / "console.txt").open("a") as f:
            f.write(text)
    monkeypatch.setattr(died, "die", die)

    def wait(probe, end):
        said = probe()
        return (died.clock(), said) if said else (None, None)
    with nullcontext() if ends_well else pytest.raises(RuntimeError, match="the first of the two crashes"):
        assert set(died.first_of_two(tmp_path, "this", {1: "a", 3: "a"}, None, wait)) == {"login_s", "answered_s"}
    assert "die: planted by a test: interrupt" in (tmp_path / "first-words.txt").read_text()


def test_a_second_crash_is_not_made_where_another_linux_waits(monkeypatch):
    """The order goes out only when the server says that none is loaded."""
    monkeypatch.setattr(died.subprocess, "Popen", lambda *a, **k: pytest.fail("it was crashed"))

    def call(kind, command, timeout):
        assert "kexec_crash_loaded) = 0" in command
        raise RuntimeError("ssh failed (1)")
    with pytest.raises(RuntimeError, match="ssh failed"):
        died.die("twice", call)


@pytest.mark.parametrize("folder,of", [("oops-1", "interrupt"), ("oops-2", "interrupt"), ("program-1", "program"), ("program-2", "program")])
def test_linux_own_words_name_the_fault(folder, of):
    """The consoles of rounds in which the same faults were planted without a machine of virtax."""
    console = (STOPS / folder / "console.txt").read_bytes()
    assert [way for way in PLANTED if died.SAYS[way] and died.SAYS[way].search(console)] == [of]


def test_the_last_words_end_where_the_next_linux_begins(monkeypatch, tmp_path):
    monkeypatch.setattr(died, "folder_of_the_server", lambda: tmp_path)
    before, end = b"login: ", b"[   90.1] die: planted by a test: stack\r\n[   90.3] BUG: TASK stack guard page was hit\r\n\0"
    again = b"[    0.000000] Linux version 7.0.0\r\n[    9.0] die: planted by a test: triple\r\n"
    (tmp_path / "console.txt").write_bytes(before + end + again)
    text, after = died.both_words(len(before))
    assert text == "[   90.1] die: planted by a test: stack\n[   90.3] BUG: TASK stack guard page was hit\n"
    assert died.of_the_fault("stack", text) == (True, True) and died.of_the_fault("triple", text) == (False, False)
    assert after == again.decode().replace("\r", "")
    # A server that never showed another Linux has no such words.
    (tmp_path / "console.txt").write_bytes(before + end)
    assert died.both_words(len(before)) == (text, "")


@pytest.mark.parametrize("way", PLANTED)
def test_the_switches_are_set_and_read_back(way):
    sent = []
    said = died.ready_to_die(lambda kind, command, timeout: sent.append(command) or "10 1 0 1\n", way)
    assert said == {"kernel.panic": 10, "kernel.panic_on_oops": 1, "kernel.unknown_nmi_panic": 0, "vm.panic_on_oom": 1}
    assert ("obj-m := die.o" in sent[0]) == (way not in ("memory", "hardware", "nmi"))
    assert [("vm.panic_on_oom=1" in command) for command in sent].count(True) == (way == "memory")


@pytest.mark.parametrize("answer", ["", "MCE injection not supported"])
def test_an_error_that_qemu_cannot_make_ends_the_run(monkeypatch, answer):
    asked, said = [], []
    monkeypatch.setattr(died, "qmp", lambda command, arguments: asked.append((command, arguments)) or answer)
    with pytest.raises(RuntimeError, match="does not make such an error") if answer else nullcontext():
        died.die("hardware", lambda kind, command, timeout: said.append(command))
    assert asked == [("human-monitor-command", {"command-line": died.ERROR})] and "planted by a test: hardware" in said[0]


@pytest.mark.parametrize("way", [way for way in PLANTED if way not in ("hardware", "nmi")])
def test_nobody_waits_for_the_connection_that_dies_with_the_server(monkeypatch, tmp_path, way):
    script = tmp_path / "qemu/server.sh"
    script.parent.mkdir()
    script.write_text(f'#!/bin/sh\necho "$3" > {tmp_path}/order\nexec sleep 30\n')
    script.chmod(0o755)
    monkeypatch.setattr(died, "HERE", tmp_path / "rounds")
    began = died.clock()
    order = died.die(way, lambda *a, **k: "")
    try:
        assert died.clock() - began < 5 * SEC and order.poll() is None
        while not (tmp_path / "order").exists() or not (tmp_path / "order").read_text().endswith("\n"):
            assert died.clock() - began < 20 * SEC
        words = dict(memory="held.append", swap="die.ko way=swap && exec /usr/lib/raise/raise arm\n", twice="echo c > /proc/sysrq-trigger\n")
        assert words.get(way, f"die.ko way={way}\n") in (tmp_path / "order").read_text()
    finally:
        order.terminate()
        order.wait()


def test_the_module_knows_each_way_that_is_asked_of_it():
    text = (Path(died.__file__).parent / "die.c").read_text()
    assert {way for way in PLANTED if f'!strcmp(way, "{way}")' in text} == set(PLANTED) - {"memory", "hardware", "nmi", "twice"}


def test_the_module_says_what_the_test_looks_for():
    """Linux puts no name of a module in front of its words, so the name has to stand in them."""
    text = (Path(died.__file__).parent / "die.c").read_text()
    said, = re.findall(r'pr_\w+\("(.*)\\n", way\);', text)
    assert "pr_fmt" not in text
    for way in PLANTED:
        assert died.of_the_fault(way, "[   90.1] " + said.replace("%s", way))[0]


def test_nobody_waits_for_the_connection_that_hangs_with_the_server(monkeypatch, tmp_path):
    """Two rounds broke off here: the server did hang, and the test gave up on its own order after twenty seconds."""
    script = tmp_path / "qemu/server.sh"
    script.parent.mkdir()
    script.write_text("#!/bin/sh\nexec sleep 30\n")
    script.chmod(0o755)
    monkeypatch.setattr(died, "HERE", tmp_path / "rounds")
    began = died.clock()
    order = died.hang()
    try:
        assert died.clock() - began < 5 * SEC and order.poll() is None
    finally:
        order.terminate()
        order.wait()


@pytest.mark.parametrize("answers,resets", [([5], 0), ([None, 7], 1), ([None, None], 1)])
def test_a_server_that_stays_away_gets_a_reset_by_hand(monkeypatch, answers, resets):
    pressed, left = [], iter(answers)
    monkeypatch.setattr(died, "reset", lambda: pressed.append(1))
    there, by_hand = died.came_back("a", lambda probe, end: (next(left), None))
    assert (there, len(pressed), by_hand is not None) == (answers[-1], resets, bool(resets))


def test_the_alarm_is_the_one_of_this_hang(monkeypatch, tmp_path):
    """An earlier Linux on the same console can have had one too."""
    console, looks = tmp_path / "console.txt", []
    earlier = b"[  124.8] watchdog: CPU1: Watchdog detected hard LOCKUP on cpu 1\r\n"
    console.write_bytes(earlier + b"login: ")
    monkeypatch.setattr(died, "folder_of_the_server", lambda: tmp_path)

    def wait(probe, end):
        looks.append(probe())
        console.write_bytes(console.read_bytes() + earlier)
        return (7, True) if probe() else (None, None)
    assert died.alarm(len(earlier), wait) == 7 and looks == [False]
    assert "came up after Linux' alarm at 29.6 s, login" in died.words(found("hang", alarm_s=29.6))
    assert "alarm" not in died.words(found("off", alarm_s=None))


def test_the_reset_by_hand_comes_before_a_machine_ends_its_connections():
    """One round showed machines beside the crash as lost. They had only waited too long for the next question."""
    assert died.PATIENCE + 45 < work.IDLE


def test_after_a_reset_by_hand_our_build_did_not_do_what_it_promises():
    assert died.as_promised(found("hang", False, reset_by_hand_s=180.0))
    assert "after a reset by hand at 180.0 s" in died.words(found("hang", False, reset_by_hand_s=180.0))
    assert not died.as_promised(found("reset", True, reset_by_hand_s=180.0))


def test_our_build_counts_only_with_our_release(monkeypatch):
    ours = "0123456789abcdef0123456789abcdef01234567"
    monkeypatch.setattr("virtax.our_build", lambda: ours)
    for takeover in (False, True):
        rigs = died.made_for(takeover)
        assert len(rigs) == 8
        for rig in rigs:
            rig.version = f"vx {TODAY}+ayw.{ours[:12]}, built from {ours}."
            with nullcontext() if takeover else pytest.raises(ValueError, match="unexpected virtax build"):
                rig.right_release()


def test_the_callers_hear_the_end_when_the_crash_itself_goes_wrong(monkeypatch):
    """Else they ask without end, and the program that waits for them never ends either."""
    now = [100 * SEC]
    monkeypatch.setattr(died, "clock", lambda: now[0])
    event = died.Event(8)
    with pytest.raises(RuntimeError, match="no module"), died.dying(event):
        assert not event.past()
        raise RuntimeError("no module")
    now[0] += 200 * SEC
    assert event.past()


@pytest.mark.parametrize("watched", ["1", "0"])
def test_a_hang_is_not_begun_on_a_server_that_would_not_see_it(watched):
    sent = []
    make = lambda: died.ready_to_hang(lambda kind, command, timeout: sent.append(command) or watched + "\n")  # noqa: E731
    with nullcontext() if watched == "1" else pytest.raises(RuntimeError, match="no watchdog"):
        make()
    # Neither this Linux nor the one after it may end on an NMI that nobody knows: Ubuntu does not either.
    assert "hang.ko" not in sent[0] and "unknown_nmi_panic=0 > /etc/sysctl.d" in sent[1]
    assert "echo 1 > nmi_watchdog" in sent[2]
    # Unless the round is about such an NMI.
    sent.clear()
    died.ready_to_hang(lambda kind, command, timeout: sent.append(command) or "1", stray_nmi=True)
    assert "unknown_nmi_panic=1 > /etc/sysctl.d" in sent[1]


def machine(i, **new):
    return lambda f: f["machines"][i].update(new)


@pytest.mark.parametrize("way,edit", [
    ("hang", machine(1, went_on=False)), ("reset", machine(1, went_on=True)), ("off", machine(3, phase="unknown")),
    ("hang", machine(0, went_on=False)), ("reset", machine(0, starts=2)),
    ("hang", lambda f: f.update(second_linux=False)), ("off", lambda f: f.update(second_linux=True)),
    ("off", lambda f: f.update(leader=["ctl-1", None])),
    ("off", lambda f: f.update(guests=[{"worker-2": 4, "worker-3": 4}, {"worker-2": 8, "worker-3": 4}])),
    ("off", lambda f: f.update(guests=[{"worker-2": 4, "worker-3": 4}, {"worker-2": 7, "worker-3": 0}]))])
def test_what_is_not_as_the_limits_say(way, edit):
    said = found(way)
    edit(said)
    assert not died.as_promised(said) and "NOT as docs/LIMITS.md says" in died.words(said)


@pytest.mark.parametrize("boots,result,went_on,starts,silent", [
    ("aaaaa", "PASS", True, 1, 1.0), ("aa--a", "PASS", True, 1, 3.0), ("aa--b", "FAIL", False, 2, 3.0),
    ("aa-ba", "PASS", False, 3, 2.0), ("aaaaa", "FAIL", False, 1, 1.0), ("-----", "FAIL", False, 1, None)])
def test_one_machine(tmp_path, boots, result, went_on, starts, silent):
    """One look each second, and the event is at the end of the first one."""
    for n, boot in enumerate(boots):
        save(tmp_path / "1.jsonl", dict(at_ns=n * SEC, took_ms=100, boot=None if boot == "-" else boot, disk="d"))
    w = SimpleNamespace(identity=dict(boot="a"), before=dict(disk="d"))
    rig = SimpleNamespace(worker="worker-3", state=lambda after: dict(on="worker-2", phase="running"))
    row = died.seen(tmp_path, rig, 1, w, SEC // 10, dict(verdict=result, reason="any"))
    assert (row["went_on"], row["starts"], row["silent_s"], row["marker"]) == (went_on, starts, silent, True)
    assert (row["on"], row["then_on"]) == ("worker-3", "worker-2") and json.dumps(row)
