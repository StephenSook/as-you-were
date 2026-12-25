"""The main control on plain virtax: a round that cannot go on ends by itself and says why."""
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import threading
import time

import pytest

HERE = Path(__file__).resolve().parent
SERVER = """#!/usr/bin/env bash
case $1 in
  console) if [ "$3" = --size ]; then echo 0; fi ;;
  show) echo address=127.0.0.1 ;;
  ssh) shift 2; exec bash -c "$*" ;;
  session) shift 2; AYW_SESSION=1 exec "$@" ;;
esac
"""
VX = """#!/usr/bin/env bash
case "$1 $2" in
  "network create") echo '{"id": "net"}' ;;
  "machine create") %s ;;
  "port allocate") case $* in *:8080*) port=%d ;; *:8081*) port=%d ;; esac; echo "{\\"address\\": \\"127.0.0.1\\", \\"port\\": $port}" ;;
esac
"""


HUSH = """import os
import time


def hush(mine):
    while mine and os.path.exists(%(quiet)r) and time.time() > float(open(%(quiet)r).read() or "inf"):
        time.sleep(1)


"""


def programs(port, every, quiet=None):
    """What runs in the machine, here. In a machine it listens on every address, and here others could reach it as long as the test runs.
    From the second that the file `quiet` names, the connection that brought the value gets no answer any more."""
    deaf, plain = ((HERE / f"{name}_guest.py").read_text() for name in ("deaf", "plain"))
    if quiet:
        for old, new in (("            count += 1\n", "            count += 1\n            mine = mine or 'keep' in asked\n            hush(mine)\n"),
                         ("    global value, count\n", "    global value, count\n    mine = False\n"),
                         ("def talk(", HUSH % {"quiet": str(quiet)} + "def talk(")):
            assert plain.count(old) == 1, old
            plain = plain.replace(old, new)
    program = f"{deaf}beside({every})\n{plain}".replace('("0.0.0.0", 8080)', f'("127.0.0.1", {port})').replace('("0.0.0.0", port)', '("127.0.0.1", port)')
    assert "0.0.0.0" not in program
    return subprocess.Popen(["python3", "-I", "-c", program])


def free_ports():
    with socket.create_server(("127.0.0.1", 0)) as one, socket.create_server(("127.0.0.1", 0)) as other:
        return one.getsockname()[1], other.getsockname()[1]


def play(folder, create, ports=(1, 1), up=1, crash="", ours=False, others=(), ask=0):
    """plain.sh with a server that is only this computer, and a vx that knows three commands."""
    for name, text in (("qemu/server.sh", SERVER.replace("case $1 in", f"case $1 in\n{crash}")), ("bin/vx", VX % (create, *ports))):
        path = folder / name
        path.parent.mkdir()
        path.write_text(text)
        path.chmod(0o755)
    (folder / "rounds").mkdir()
    shutil.copy(HERE.parent / "qemu/common.sh", folder / "qemu")
    for name in ("plain.sh", "plain.py", "plain_guest.py", "deaf.py", "deaf_guest.py", "which-tree.sh", "packed-tree.txt"):
        shutil.copy(HERE / name, folder / "rounds")
    for name, text in others:
        (folder / name).write_text(text)
        (folder / name).chmod(0o755)
    child = subprocess.Popen(
        ["bash", folder / "rounds/plain.sh", "run", "1", folder / "round", *(["--ours", folder] if ours else [])], stdout=subprocess.PIPE,
        text=True, start_new_session=True, stdin=subprocess.DEVNULL,
        env=dict(os.environ, PATH=f"{folder / 'bin'}:{os.environ['PATH']}", AYW_UP_SECONDS=str(up), AYW_LOOKS="0 5", AYW_ASK_SECONDS=str(ask)))
    try:
        said = child.communicate(timeout=60)[0]
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()
    return child.returncode, said, json.loads((folder / "round/meta.json").read_text())


@pytest.mark.parametrize("create,why", [
    ("exec sleep 60", "the machine was not up after 1 seconds"),
    ("exit 1", "virtax did not make the network, the machine or the port"),
    ("echo '{\"id\": \"machine\"}'", "the machine runs, but its program gave no answer within 1 seconds")])
def test_a_machine_that_never_comes_up(tmp_path, create, why):
    code, said, meta = play(tmp_path, create)
    assert meta.pop("processor") in Path("/proc/cpuinfo").read_text()
    assert code == 2 and meta == {"broke_off": why}
    assert f"INCOMPLETE round: the round broke off: {why}\n" in said


def test_a_crash_that_fails_leaves_no_caller(tmp_path):
    """The caller has the lock of the server, and it is one of those that hold what play() reads: that ends only with the last."""
    ports = free_ports()
    guest = programs(*ports)
    try:
        code, said, meta = play(tmp_path, "echo '{\"id\": \"machine\"}'", ports, 10, "  crash) echo planted >&2; exit 1 ;;")
    finally:
        guest.kill()
        guest.wait()
    assert (code, meta["broke_off"], "no_crash" in meta) == (2, True, False), said
    assert json.loads((tmp_path / "round/caller.jsonl").read_text().splitlines()[-1])["end"] == "time is over"


@pytest.mark.parametrize("bound,code,first", [(2, 1, "SILENT WITHOUT A CRASH plain virtax v0.1.19: "), (120, 2, "INCOMPLETE round: ")])
def test_a_machine_that_falls_silent_before_the_crash(tmp_path, bound, code, first):
    """Its other port goes on answering here, and nothing was planted. What the server knows is kept before it is taken down."""
    ports, file = free_ports(), tmp_path / "round/caller.jsonl"
    guest = programs(*ports)

    def stop():
        for _ in range(600):
            if file.exists() and file.read_text().count('"answer"') > 5:
                return guest.send_signal(signal.SIGSTOP)
            time.sleep(0.01)

    threading.Thread(target=stop, daemon=True).start()
    judge = (HERE / "plain.py").read_text()
    assert judge.count("SILENCE = 120e9") == 1
    try:
        got, said, meta = play(tmp_path, "", ports, 3, others=[
            ("rounds/plain.py", judge.replace("SILENCE = 120e9", f"SILENCE = {bound}e9")), ("bin/vx", KNOWS.replace(f"+ayw.{COMMIT[:12]}", "") % ports),
            ("bin/journalctl", "#!/bin/sh\n")])
    finally:
        guest.kill()
        guest.wait()
    assert (got, meta["broke_off"], meta["no_crash"]) == (code, "the machine did not go on answering before the crash", True), said
    assert said.startswith(first) and "no crash was ordered" in said and "Kernel panic" not in said, said
    assert {"lost-1-server.txt", "lost-2-caller.jsonl", "lost-3-machine.txt"} <= {x.name for x in (tmp_path / "round").iterdir()}


COMMIT = "c" * 40
# This computer is the server, and it cannot crash. So a file has the boot ids that it gives, one after the other: before the
# crash, after it, and when it is asked once more. What came to lie on its console is a file too.
CRASHES = """
  console) if [ "$3" = --size ]; then echo 0; elif [ -f {here}/console ]; then cat {here}/console; fi ;;
  ssh) shift 2; said=$*
    if [[ $said = *boot_id* ]]; then
      head -n 1 {here}/linuxes > {here}/linux
      [ "$(wc -l < {here}/linuxes)" = 1 ] || sed -i 1d {here}/linuxes
    fi
    exec bash -c "${{said//\\/proc\\/sys\\/kernel\\/random\\/boot_id/{here}/linux}}" ;;
  crash) echo 'Kernel panic - not syncing: sysrq triggered crash' > {here}/console
    now=$(python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))')
    printf 'asked_ns=%s\\npanic_after_ns=%s\\nconsole_from=0\\n' "$now" "$now" ;;
"""
# What virtax knows of the machine. A question to the machine itself never gets an answer here, as when it stands still.
KNOWS = f"""#!/usr/bin/env bash
case "$1 $2" in
  "network create") echo '{{"id": "net"}}' ;;
  "machine create") echo '{{"id": "machine"}}' ;;
  "machine get") echo '{{"phase": "running"}}' ;;
  "machine exec") exec sleep 600 ;;
  "port allocate") case $* in *:8080*) port=%d ;; *:8081*) port=%d ;; esac; echo "{{\\"address\\": \\"127.0.0.1\\", \\"port\\": $port}}" ;;
  "version ") echo 'vx 0.1.19+ayw.{COMMIT[:12]}, built from {"d" * 40}.' ;;
esac
"""
SAID = "192.168.88.11 fe80::a00:27ff:fe4e:66a1 52:54:00:12:34:56 [   12.345678] virtax::net 00:16:45"


@pytest.mark.parametrize("became", ["lost", "half deaf", "whole"])
def test_a_round_that_is_lost_with_our_build_asks_its_server_once_more(tmp_path, became):
    """Before the server is taken down: afterwards nothing is left that could say why. Here it starts once more by itself, or one
    of the programs that count on the machine's processors stands still from the crash on."""
    ports, lost = free_ports(), became == "lost"
    (tmp_path / "manifest.json").write_text(json.dumps({"commit": COMMIT}))
    (tmp_path / "linuxes").write_text("".join(f"{x * 8}-{x * 4}-4{x * 3}-8{x * 3}-{x * 12}\n" for x in "123"[:3 if lost else 2]))
    guest = programs(*ports)
    stop = f"kill -STOP $(pgrep -P $(pgrep -P {guest.pid}) | head -n 1)\n    now=" if became == "half deaf" else "now="
    try:
        code, said, _ = play(tmp_path, "", ports, 10, CRASHES.format(here=tmp_path).replace("now=", stop, 1), True, [
            ("rounds/next.sh", "#!/bin/sh\n"), ("bin/vx", KNOWS % ports), ("bin/journalctl", f"#!/bin/sh\necho \"$* {SAID}\"\n"),
            ("bin/systemctl", "#!/bin/sh\necho /run/systemd/generator/raise-arm.service\n")])
    finally:
        guest.kill()
        guest.wait()
    folder = tmp_path / "round"
    more = sorted(x.name for x in folder.glob("lost-*"))
    summed = {line.split("  ", 1)[1] for line in (folder / "SHA256SUMS").read_text().splitlines()}
    assert {x.name for x in folder.iterdir()} == summed | {"SHA256SUMS"}
    if became == "whole":
        assert (code, more) == (0, []), said
        return
    assert (code, more) == (1, ["lost-1-server.txt", "lost-2-caller.jsonl", "lost-3-machine.txt"]), said
    first = "LOST As You Were" if lost else "HALF DEAF: processor"
    assert said.count(first) == 1 and "CARRIED ON" not in said, said
    if not lost:
        assert "of the machine gets no timer any more" in said and "1 half deaf" in said, said
        return
    server, caller, machine = ((folder / name).read_text() for name in more)
    for unit in ("ingress", "worker", "storage", "control"):
        assert f"-b -u virtax-{unit} " in server
    assert server.count("(address) (address) (address) [   12.345678] virtax::net 00:16:45") == 4
    assert not [x for x in SAID.split()[:3] if x in server]
    assert json.loads(caller.splitlines()[-1])["end"] == "answered"
    # The question that hangs has an end, and it is the last one.
    assert '"phase": "running"' in machine and "33333333-3333-4333-8333-333333333333" in machine and "ended with 124" in machine


@pytest.mark.parametrize("asked,last,enough,code,first", [
    (20, None, 40, 0, "CARRIED ON As You Were on virtax v0.1.19"),
    (20, 14, 40, 1, "LOST As You Were on virtax v0.1.19: connection broken off"),
    (0, 14, 40, 0, "CARRIED ON As You Were on virtax v0.1.19"),
    (20, None, 4000, 0, "CARRIED ON As You Were on virtax v0.1.19")])  # so many answers do not come in 3 s, as 40 may not in 30 s on a slow one
def test_the_first_caller_is_asked_for_as_long_as_somebody_wants(tmp_path, asked, last, enough, code, first):
    """A connection that is lost some seconds after the machine came back is found so, although every new one is answered, and
    without that it is not: the caller is gone by then."""
    ports = free_ports()
    (tmp_path / "manifest.json").write_text(json.dumps({"commit": COMMIT}))
    (tmp_path / "linuxes").write_text("".join(f"{x * 8}-{x * 4}-4{x * 3}-8{x * 3}-{x * 12}\n" for x in "12"))
    judge, script = ((HERE / name).read_text() for name in ("plain.py", "plain.sh"))
    assert judge.count("SILENCE = 120e9") == 1 and script.count("seq 125") == 1 and script.count(' 30 40 "$seen"') == 1
    others = [("rounds/next.sh", "#!/bin/sh\n"), ("bin/vx", KNOWS % ports), ("bin/journalctl", "#!/bin/sh\n"),
              ("bin/systemctl", "#!/bin/sh\necho /run/systemd/generator/raise-arm.service\n"),
              ("rounds/plain.py", judge.replace("SILENCE = 120e9", "SILENCE = 3e9")), ("rounds/plain.sh", script.replace("seq 125", "seq 5").replace(' 30 40 "$seen"', f' 3 {enough} "$seen"'))]
    crash = CRASHES.format(here=tmp_path)
    if last:  # so many seconds after the crash the machine keeps the first connection open and says nothing on it any more
        crash = crash.replace("now=", f"echo $(($(date +%s) + {last})) > {tmp_path}/quiet\n    now=", 1)
    guest = programs(*ports, quiet=tmp_path / "quiet")
    try:
        got, said, meta = play(tmp_path, "", ports, 10, crash, True, others, asked)
    finally:
        guest.kill()
        guest.wait()
    assert (got, meta.get("ask_seconds", 0)) == (code, asked), said
    assert said.startswith(first), said
    rows = [json.loads(line) for line in (tmp_path / "round/caller.jsonl").read_text().splitlines()]
    answered = ([x["ns"] for x in rows if "answer" in x][-1] - meta["crash_ns"]) / 1e9
    assert 10 < answered < asked if code else answered < last if last else answered >= asked


def test_a_time_that_is_no_number_starts_nothing(tmp_path):
    (tmp_path / "manifest.json").write_text("{}")
    run = subprocess.run(["bash", HERE / "plain.sh", "run", "1", tmp_path / "round", "--ours", tmp_path], capture_output=True, text=True,
                         env=dict(os.environ, AYW_SESSION="1", AYW_ASK_SECONDS="10 minutes"))
    assert (run.returncode, (tmp_path / "round").exists()) == (2, False) and "no number of seconds" in run.stderr


def test_an_answer_that_takes_longer_than_a_second_comes_through(tmp_path):
    """On a computer that is slow every answer is slow, and then no number of tries with one second each helps."""
    door = socket.create_server(("127.0.0.1", 0))

    def slowly():
        while True:
            try:
                other = door.accept()[0]
                with other, other.makefile("rw") as f:
                    asked = json.loads(f.readline())
                    time.sleep(1.3)
                    f.write(json.dumps({"q": asked["q"], "count": 1, "boot": "b", "proof": None}) + "\n")
                    f.flush()
            except OSError:
                if door.fileno() < 0:
                    return

    threading.Thread(target=slowly, daemon=True).start()
    file = tmp_path / "start.jsonl"
    run = subprocess.run(["python3", "-I", HERE / "plain.py", "ask", "127.0.0.1", str(door.getsockname()[1]), "30", file, "value", "--again"], timeout=60)
    door.close()
    assert run.returncode == 0, file.read_text()
    assert json.loads(file.read_text().splitlines()[-1])["end"] == "answered"


def full_door():
    """A listener whose queue is full: Linux takes no further connection until somebody is let in, and it says nothing."""
    door = socket.socket()
    door.bind(("127.0.0.1", 0))
    door.listen(0)
    before = socket.create_connection(door.getsockname())
    with pytest.raises(TimeoutError):
        socket.create_connection(door.getsockname(), 0.5)
    return door, before


def test_a_connection_that_takes_longer_than_a_second_to_open_comes_through(tmp_path):
    """So it was on a public computer: the caller gave up after a second, and the round had nobody who listened."""
    door, before = full_door()

    def talk():
        time.sleep(1.5)
        door.accept()[0].close()
        with door.accept()[0] as other, other.makefile("rw") as f:
            for line in f:
                f.write(json.dumps({"q": json.loads(line)["q"], "count": 1, "boot": "b", "proof": None}) + "\n")
                f.flush()

    threading.Thread(target=talk, daemon=True).start()
    file = tmp_path / "caller.jsonl"
    with before, door:
        run = subprocess.run(["python3", "-I", HERE / "plain.py", "ask", "127.0.0.1", str(door.getsockname()[1]), "6", file, "value"], timeout=60)
    said = [json.loads(line) for line in file.read_text().splitlines()]
    assert run.returncode == 0 and "asked" in said[0] and "answer" in said[1] and said[-1]["end"] == "time is over", said


def test_a_caller_who_is_told_to_stop_while_the_connection_opens_does_so(tmp_path):
    door, before = full_door()
    file = tmp_path / "caller.jsonl"
    with before, door:
        child = subprocess.Popen(["python3", "-I", HERE / "plain.py", "ask", "127.0.0.1", str(door.getsockname()[1]), "60", file, "value"])
        try:
            time.sleep(2)
            child.terminate()
            assert child.wait(5) == 1
        finally:
            child.kill()
    assert [json.loads(line)["end"] for line in file.read_text().splitlines()] == ["TimeoutError: no answer"]


@pytest.mark.parametrize("answers,end", [(3, "TimeoutError: no answer"), (10 ** 9, "time is over")])
def test_a_caller_who_is_told_to_stop_says_how_it_stood(tmp_path, answers, end):
    door = socket.create_server(("127.0.0.1", 0))

    def talk():
        with door.accept()[0] as other, other.makefile("rw") as f:
            for number, line in enumerate(f, 1):
                if number <= answers:
                    f.write(json.dumps({"q": json.loads(line)["q"], "count": number, "boot": "b", "proof": None}) + "\n")
                    f.flush()

    threading.Thread(target=talk, daemon=True).start()
    file = tmp_path / "caller.jsonl"
    child = subprocess.Popen(["python3", "-I", HERE / "plain.py", "ask", "127.0.0.1", str(door.getsockname()[1]), "60", file, "value"])
    try:
        time.sleep(3)
        child.terminate()
        assert child.wait(10) == 0
    finally:
        child.kill()
        door.close()
    said = [json.loads(line) for line in file.read_text().splitlines()]
    assert said[-1]["end"] == end and ("asked" in said[-2]) == (answers == 3)
    # The question did arrive, only the answer did not come. So Linux will not send it again.
    assert said[-1].get("unconfirmed") == (0 if answers == 3 else None)


def test_a_caller_who_is_told_to_stop_right_after_a_question_does_not_wait_for_the_answer(tmp_path):
    """So it was when a round broke off: the server was gone before it could answer, and the caller stayed and kept it in use."""
    door, asked = socket.create_server(("127.0.0.1", 0)), threading.Event()

    def talk():
        with door.accept()[0] as other, other.makefile("rw") as f:
            f.readline()
            asked.set()
            f.readline()

    threading.Thread(target=talk, daemon=True).start()
    file = tmp_path / "caller.jsonl"
    child = subprocess.Popen(["python3", "-I", HERE / "plain.py", "ask", "127.0.0.1", str(door.getsockname()[1]), "60", file, "value"])
    try:
        assert asked.wait(20)
        child.terminate()
        child.wait(10)
    finally:
        child.kill()
        door.close()
    said = [json.loads(line) for line in file.read_text().splitlines()]
    assert ["asked" in said[0], said[-1]["end"], len(said)] == [True, "TimeoutError: no answer", 2]
