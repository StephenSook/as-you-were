"""The usual restart of a server after crashes, with UEFI (tests/rounds/uefi): does the counter see what is wrong, and does the page say what it counts?"""

import importlib.util
import lzma
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
PAGE = HERE.parents[1] / "results/again/restart"
# Under a name of its own: two more folders have a count.py.
spec = importlib.util.spec_from_file_location("uefi_count", HERE / "uefi/count.py")
count = importlib.util.module_from_spec(spec)
spec.loader.exec_module(count)

RESET = '10:00:{:02}.000 event RESET {{"guest": true, "reason": "guest-reset"}}, 0.000 s ago\n'
BY_HAND = '10:00:{:02}.000 event RESET {{"guest": false, "reason": "host-qmp-system-reset"}}, 0.160 s ago\n'
USUAL = "10:00:{:02}.000 a usual start: the console spoke 1 s after the reset, Linux began 2 s after it\n"
HANG = "10:00:{:02}.000 HANG: 25 s after the reset, the console said nothing\n== info status\nVM status: running\n10:00:{:02}.500 reset by hand\n"
STOP = "10:00:{:02}.000 event STOP {{}}, 0.000 s ago\n"
FIRST = "09:59:58.000 no monitor: FileNotFoundError(2, 'No such file or directory')\n" + RESET.format(1) + USUAL.format(3)
NMI = "7 100.{:09}: kvm:kvm_apic_accept_irq: apicid {} vec 0 (NMI|edge)\n"
PORT = "7 100.{:09}:             kvm:kvm_pio: pio_write at 0xcf9 size 1 count 1 val 0x{} \n"


def folder(at, look, trace=None):
    (at / "look.txt").write_text(look)
    if trace is not None:
        (at / "trace.txt").write_text("10:00:00.1 is 100.00 s since the start of the host, process 7\n" + trace)
    return at


def came(at, look, trace=None):
    return [(one["came"], one["to 0"]) for one in count.restarts(folder(at, look, trace))]


def test_one_reset_and_then_linux_is_usual(tmp_path):
    assert came(tmp_path, FIRST + RESET.format(20) + USUAL.format(22)) == [("as usual", None)]


def test_a_hang_is_one_also_when_the_reset_by_hand_brings_it_back(tmp_path):
    look = FIRST + RESET.format(20) + HANG.format(35, 35) + BY_HAND.format(36) + USUAL.format(38)
    assert came(tmp_path, look) == [("it hung", None)]


def test_a_server_that_never_came_back_is_a_hang(tmp_path):
    assert came(tmp_path, FIRST + RESET.format(20) + HANG.format(35, 35)) == [("it hung", None)]


def test_a_second_reset_before_linux_is_not_usual(tmp_path):
    assert came(tmp_path, FIRST + RESET.format(20) + RESET.format(20) + USUAL.format(22)) == [("2 resets", None)]


SLOW = "10:00:{:02}.000 a usual start: the console spoke 2 s after the reset, Linux began 40 s after it\n"
OFF = '10:00:{:02}.000 event SHUTDOWN {{"guest": true, "reason": "guest-reset"}}, 0.000 s ago\n'
QUIT = '10:00:{:02}.000 event SHUTDOWN {{"guest": false, "reason": "host-qmp-quit"}}, 0.000 s ago\n'


@pytest.mark.parametrize(
    ("what", "after"),
    [
        ("no Linux was seen after it", ""),
        ("no Linux was seen after it", QUIT.format(24)),
        ("the server went off", OFF.format(21)),
        ("QEMU stopped the server", USUAL.format(22) + STOP.format(22)),
        ("it was reset from outside", BY_HAND.format(25) + USUAL.format(27)),
        ("Linux began only 40 s after it", SLOW.format(50)),
        ("it was reset again after Linux had begun", USUAL.format(22) + RESET.format(27) + USUAL.format(29)),
    ],
)
def test_what_is_no_usual_restart(tmp_path, what, after):
    """Each of these was once called usual."""
    assert came(tmp_path, FIRST + RESET.format(20) + after) == [(what, None)]


def test_a_server_that_is_switched_off_after_its_restart_came_back_as_usual(tmp_path):
    assert came(tmp_path, FIRST + RESET.format(20) + USUAL.format(22) + QUIT.format(30)) == [("as usual", None)]


def test_a_firmware_that_always_resets_twice_does_so_as_usual_too(tmp_path):
    first = FIRST.replace(RESET.format(1), RESET.format(1) * 2)
    assert came(tmp_path, first + RESET.format(20) * 2 + USUAL.format(22)) == [("as usual", None)]
    assert came(tmp_path, first + RESET.format(20) + USUAL.format(22)) == [("1 resets", None)]


def test_a_server_that_qemu_stopped_is_not_usual(tmp_path):
    look = FIRST + RESET.format(20) + STOP.format(20) + HANG.format(35, 35) + BY_HAND.format(36) + USUAL.format(38)
    assert came(tmp_path, look) == [("QEMU stopped the server", None)]


def test_a_reset_from_outside_is_no_restart_of_the_server(tmp_path):
    assert came(tmp_path, FIRST + BY_HAND.format(6) + RESET.format(20) + USUAL.format(22)) == [("as usual", None)]


def test_the_interrupts_are_those_since_the_restart_before(tmp_path):
    look = FIRST + RESET.format(20) + USUAL.format(22) + RESET.format(40) + USUAL.format(42)
    trace = PORT.format(1, "f") + NMI.format(2, 0) + NMI.format(3, 2) + NMI.format(4, 0) + PORT.format(5, "f") + NMI.format(6, 1) + PORT.format(7, "f")
    assert came(tmp_path, look, trace) == [("as usual", 2), ("as usual", 0)]


def test_what_the_firmware_writes_to_the_port_is_no_restart_by_linux(tmp_path):
    trace = PORT.format(1, "f") + PORT.format(2, "2") + PORT.format(3, "6") + NMI.format(4, 0) + PORT.format(5, "f") + PORT.format(6, "2") + PORT.format(7, "6")
    assert came(tmp_path, FIRST + RESET.format(20) + USUAL.format(22), trace) == [("as usual", 1)]


@pytest.mark.parametrize(
    ("look", "trace", "why"),
    [
        (FIRST, None, "no restart after"),
        ("", None, "no restart after"),
        (FIRST + RESET.format(20) + USUAL.format(22), PORT.format(1, "f"), "2 restarts seen, 1 in the trace"),
        (FIRST.replace(USUAL.format(3), HANG.format(3, 3)) + USUAL.format(4) + RESET.format(20) + USUAL.format(22), None, "was not usual"),
        (USUAL.format(5) + FIRST, None, "without a restart"),
        (FIRST + RESET.format(20) + USUAL.format(22), PORT.format(1, "f") + "7 100.5: PERF_RECORD_LOST lost 12\n" + PORT.format(3, "f"), "lost events"),
        (FIRST + RESET.format(20) + USUAL.format(22), NMI.format(1, 0) + PORT.format(2, "f") + PORT.format(3, "f"), "was not usual"),
    ],
)
def test_a_round_that_is_not_whole_is_refused(tmp_path, look, trace, why):
    with pytest.raises(ValueError, match=why):
        came(tmp_path, look, trace)


@pytest.mark.skipif(os.name == "nt", reason="the rounds are played on a Linux")
def test_a_round_ends_when_it_is_over_and_waits_for_the_two_beside_it(tmp_path):
    """Once it did not end: it waited for whatever it had started, and with that for the program that writes its log until it ends."""
    (tmp_path / "uefi").mkdir()
    (tmp_path / "state").mkdir()
    (tmp_path / "state/console.txt").write_text("the console\n")
    shutil.copy(HERE / "uefi/rounds.sh", tmp_path / "uefi")
    # In their places: a server that does not get ready, and two that need half a second after the mark.
    (tmp_path / "server.sh").write_text('[ "$1" != show ] || echo "folder=$(dirname "$0")/state"\n')
    (tmp_path / "next.sh").write_text("sleep 0.5; exit 1\n")
    (tmp_path / "uefi/look.py").write_text(
        "import pathlib, sys, time\n_, out, mark = map(pathlib.Path, sys.argv[1:])\n"
        "while not mark.exists(): time.sleep(0.05)\ntime.sleep(0.5)\nout.write_text('whole')\n")
    (tmp_path / "uefi/nmis.sh").write_text('until [ -e "$3" ]; do sleep 0.05; done; sleep 0.5; printf whole > "$2"\n')
    ended = subprocess.run(["bash", tmp_path / "uefi/rounds.sh", "5", tmp_path / "out", "build", "1", "0"],
                           env={**os.environ, "SERVER": str(tmp_path / "server.sh")}, stdout=subprocess.DEVNULL, timeout=20)
    assert ended.returncode == 2
    assert [(tmp_path / "out" / name).read_text() for name in ("look.txt", "trace.txt", "console.txt")] == ["whole", "whole", ""]


def test_the_page_has_the_row_of_each_round_as_it_is_counted():
    page = (PAGE / "README.md").read_text(encoding="utf-8")
    folders = sorted(one for one in PAGE.iterdir() if one.is_dir())
    assert len(folders) >= 12
    for one in folders:
        name, usual, others, sent = count.row(one).split(" | ")
        rows = [line for line in page.splitlines() if name in line and line.startswith("| ")]
        assert len(rows) == 1, f"{one.name}: {len(rows)} rows"
        cells = [cell.strip() for cell in rows[0].strip("| ").split(" | ")]
        assert (usual, sent) == (cells[-3], cells[-1]) and others == cells[-2], f"{one.name}: the page says {cells[-3:]}, counted is {(usual, others, sent)}"


def test_the_page_says_how_often_each_number_of_interrupts_came_with_uefi():
    traced = [one for folder in PAGE.iterdir() if folder.is_dir() and folder.name != "bios" for one in count.restarts(folder) if one["to 0"] is not None]
    few, two = [one["usual"] for one in traced if one["to 0"] < 2], [one["usual"] for one in traced if one["to 0"] == 2]
    assert len(few) + len(two) == len(traced)
    rows = [line.strip("| ").split(" | ") for line in (PAGE / "README.md").read_text(encoding="utf-8").splitlines() if re.match(r"\| (0 or 1|2, )", line)]
    assert rows[0] == ["0 or 1", str(len(few)), str(sum(few))]
    assert (sum(int(row[1]) for row in rows[1:]), sum(int(row[2]) for row in rows[1:])) == (len(two), sum(two))


def test_each_console_begins_with_the_first_start_of_its_own_server():
    files = sorted(PAGE.glob("*/console.txt.xz"))
    assert len(files) >= 12
    for file in files:
        with lzma.open(file, "rt", encoding="utf-8", errors="replace") as console:
            assert console.readline().startswith("[    0.000000] Linux version"), file


def test_the_word_stands_only_on_the_line_of_a_linux_after_a_crash():
    """In the rounds that have it: on the line of the Linux that restarts, and no more on the one that the server starts with after that."""
    for name, rounds in ("one-by-one", 6), ("processor-down", 1), ("bios", 2), ("emergency-with-word", 2):
        log = (PAGE / name / "log.txt").read_text(encoding="utf-8")
        assert len(re.findall(r"the word on this Linux's own line: no_ipi_broadcast=1$", log, re.M)) == rounds
        assert len(re.findall(r"restarted, back after \d+ s, second Linux: no, the word there: none$", log, re.M)) == rounds


def test_the_processor_that_was_taken_down_did_not_run_until_the_next_linux_started_it():
    """trace.txt holds of its runs only the last one before a pause of more than 0.3 s and the first one after it."""
    trace = (PAGE / "processor-down/trace.txt").read_text(encoding="utf-8")
    nmis = [(float(at), int(to)) for at, to in count.NMI.findall(trace)]
    assert [to for _, to in nmis] == [0, 2, 3, 2]
    crash = nmis[-1][0]
    runs = [(float(at), rip) for at, rip in re.findall(r" (\d+\.\d+):\s+kvm:kvm_entry:\s+vcpu 3 rip (0x[0-9a-f]+)", trace)]
    before, after = max(one for one in runs if one[0] < crash), min(one for one in runs if one[0] > crash)
    assert crash - before[0] > 2 and after[0] - before[0] > 3.8
    # The next Linux calls it (SIPI), and only then it runs again, from the start of the page that it is told.
    calls = [float(at) for at in re.findall(r" (\d+\.\d+): kvm:kvm_apic_accept_irq: apicid 3 vec \d+ \(SIPI", trace) if float(at) > crash]
    assert before[0] < calls[0] < after[0] and after[1] == "0x0"


def test_the_rounds_of_one_build_had_the_same_programs():
    builds = {"release": ("release", "release-interrupt", "release-second-crash", "release-emergency"), "joined": ("two-crashes", "grow-off"), "with the word": ("one-by-one", "processor-down", "bios")}
    had = {}
    for build, names in builds.items():
        lists = {tuple(re.findall(r"^([0-9a-f]{64})  /usr/lib/raise/(\S+)$", (PAGE / name / "programs.txt").read_text(), re.M)) for name in names}
        assert len(lists) == 1 and len(next(iter(lists))) == 5, build
        had[build] = {name: one for one, name in next(iter(lists))}
    # Only the program with the word was exchanged.
    assert {name for name, one in had["joined"].items() if had["with the word"][name] != one} == {"raise"}
    assert had["with the word"]["raise"] in (PAGE / "one-by-one/made.txt").read_text()
    without = {"emergency-with-word", "still-twice", "still-once"}
    assert {one.name for one in PAGE.iterdir() if one.is_dir() and not (one / "programs.txt").exists()} == without
