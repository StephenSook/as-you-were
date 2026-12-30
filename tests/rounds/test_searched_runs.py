# SPDX-License-Identifier: Apache-2.0
"""Each program that keeps a run in a folder searches all its files for the keys of its servers, whatever ended it (key_search.py), and
whoever judges, counts or packs such a folder asks for that. The run itself is a made-up one here. The keys, the search and the end of
the program are the real ones."""
import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time

import pytest

import away
import away_crash
import away_crash_sum
import away_sum
import behind
import cluster
import cluster_judge
import cluster_sum
import died
import died_alone
import died_sum
import disks
import elsewhere
import elsewhere_sum
import key_search
import mixed
import move_crash
import page
import protected
import protected_cases
import resize
import stock
from witness import save

RESULTS = Path(__file__).resolve().parents[2] / "results"
SERVERS = (60, 61, 62, 63)
API = "/root/cluster/.virtax-state/api-key"
ONLY_THERE = (API, *(f"/root/cluster/.virtax-state/{name}" for name in ("kek", "node-key", "ca-key.pem")), "/root/.ssh/id_ed25519")
MOVES = {"elsewhere": elsewhere, "away": away, "away_crash": away_crash, "move_crash": move_crash}
NAMES = pytest.mark.parametrize("name", ["cluster", "died", "page", "died_alone", *MOVES, "protected", "behind", "mixed", "resize"])


@pytest.fixture
def keys(tmp_path, monkeypatch):
    """The state folder of four servers, as cluster.sh leaves it, and what each one says of its own keys. Server 63 has vx. resize.py
    has the one server 7, which has it too. Server 8 is one that a round can name."""
    state, made = tmp_path / "state", {name: secrets.token_hex(34) for name in (*ONLY_THERE, *(f"rsa of {n}" for n in (*SERVERS, 7, 8)))}
    for place in ("key", *(f"ayw160-{n}/ssh_host_ed25519_key" for n in (*SERVERS, 7, 8))):
        path = state / place
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "made here", "-f", path], check=True, stdin=subprocess.DEVNULL)
        made[place] = path.read_text().splitlines()[3]
    monkeypatch.setenv("AYW_STATE", str(state))
    monkeypatch.setenv("AYW_NET", "160")

    def call(rig, action, *words, timeout=0):
        if action == "show":
            return f"address=192.168.160.1\nfolder={state}/ayw160-{rig.number}\n"
        name = f"rsa of {rig.number}" if words == ("cat /etc/ssh/ssh_host_*_key",) else words[0].removeprefix("cat ")
        assert action == "ssh" and (name not in ONLY_THERE or rig.number in ("63", "7"))
        return made[name] + "\n"
    monkeypatch.setattr(died.Rig, "call", call)
    return made


@pytest.fixture
def ends(tmp_path, monkeypatch):
    """Runs this program with a run that leaves `text` behind, in the last moment, and ends with `error`. Its exit code and folder."""
    folder = tmp_path / "run"

    def ended(name, text, error=None):
        def left(*_):
            (folder / "last.txt").write_text(f"a line\nsomebody said {text} there\n")
            if error:
                raise error

        def patch(module, **with_):
            for what, new in with_.items():
                monkeypatch.setattr(module, what, new)

        class Round:
            """Of a machine that is moved. Its files are not whole until it has ended."""
            source, target, desk = "61", "62", "63"

            def __init__(self, folder, args):
                self.folder = folder

            def run(self):
                raise elsewhere.Incomplete("something is missing")

            end = play = left

        args = argparse.Namespace(source="61", to="62", desk="63")
        if name in MOVES:
            patch(MOVES[name], Round=Round, check=lambda folder: 0)
            return MOVES[name].run(folder, args), folder
        if name == "protected":  # And protected_cases.py, which plays by it.
            return protected.play(Round(folder, args), lambda folder: 0), folder
        if name == "cluster":
            monkeypatch.setattr("sys.argv", ["cluster.py", "run", str(folder)])
            patch(cluster, crash_all=lambda root, args, stack: stack.callback(left))
            patch(cluster_judge, judge=lambda folder: {}, words=lambda found: "", expected=lambda found: True)
            return cluster.main(), folder
        if name in ("died", "page"):
            program, way = (died, "reset") if name == "died" else (page, "read")
            monkeypatch.setattr("sys.argv", [f"{name}.py", way, str(folder)])
            patch(program, run=lambda args, stack: stack.callback(left) and {}, words=lambda found: "",
                  **{"as_promised" if name == "died" else "as_it_should_be": lambda found: True})
            return program.main(), folder
        if name == "died_alone":
            monkeypatch.setenv("ALONE", str(folder))
            monkeypatch.setattr(died, "HIT", died.HIT)  # The program sets it for good.
            patch(died_alone, one=lambda root, way: left() or dict(login_s=1), as_expected=lambda found: True)
            return died_alone.main(), folder
        if name == "behind":
            monkeypatch.setattr("sys.argv", ["behind.py", str(folder), "--crash", "1", "--held", "0"])
            patch(behind, once=left, locked_server=nullcontext, session=nullcontext)
            monkeypatch.setattr(behind.Machine, "vx", lambda self, *words: "vx played")
            return behind.main() or 0, folder
        if name == "resize":
            folder.mkdir()
            patch(resize, Round=lambda n, where, kind: Round(Path(where), n), judge=lambda folder: "WENT ON")
            return resize.main("play", "7", str(folder), "before"), folder
        published = tmp_path / "published/releases/x"
        published.mkdir(parents=True)
        with tarfile.open(published / "virtax-server-linux-x86_64.tar.gz", "w:gz") as packed:
            for program in ("control", "worker", "vmm"):
                (tmp_path / "program").write_text(program)
                packed.add(tmp_path / "program", f"./bin/virtax-{program}")
        (published / "virtax-host-dkms_1_all.deb").touch()
        (tmp_path / "state/cluster-160").mkdir()
        patch(mixed, lay=lambda *_: None, until=lambda *_: None, prepare=lambda: None, controls=lambda kind: None, plain_server=lambda: None,
              ask=lambda kind: left() or dict(machines={}, wrong=[]))
        monkeypatch.setattr("sys.argv", ["mixed.py", str(folder), str(tmp_path), str(tmp_path / "published")])
        with pytest.raises(SystemExit) as end:
            mixed.main()
        if end.value.code:
            raise end.value
        return 0, folder
    return ended


def code_of(name):
    """Of the rounds in which a machine moves, 3 says something else."""
    return 4 if name in MOVES or name == "protected" else stock.KEY


def said(folder):
    return json.loads((folder / "key-scan.json").read_text())["key_scan"]


@NAMES
def test_a_run_without_a_key_ends_as_it_did(keys, ends, name, capsys):
    code, folder = ends(name, "nothing")
    assert (code, said(folder)) == (0, "checked") and "Keep this folder private" not in capsys.readouterr().out
    assert not [path for path in (folder.parent / "state").glob("ayw160-*/*") if path.is_dir()]  # The servers' own keys lay there meanwhile.
    if name in MOVES or name == "protected":
        sums = dict(reversed(line.split("  ")) for line in (folder / "SHA256SUMS").read_text().splitlines())
        assert set(sums) == {"last.txt", "broke_off.txt", "key-scan.json"}


@NAMES
@pytest.mark.parametrize("which", [*ONLY_THERE, "key", "host", "rsa", "host of another one", "rsa of another one"])
def test_a_key_of_each_server_is_found(keys, ends, name, which, tmp_path, capsys):
    n = 7 if name == "resize" else 60 if "another" in which else 62  # resize.py has one server.
    text = keys[f"ayw160-{n}/ssh_host_ed25519_key" if which.startswith("host") else f"rsa of {n}" if which.startswith("rsa") else which]
    with pytest.raises(SystemExit) as end:
        ends(name, text)
    assert (end.value.code, said(tmp_path / "run")) == (code_of(name), "FOUND")
    assert "the search for keys of these servers says FOUND. Keep this folder private." in capsys.readouterr().out
    assert not (tmp_path / "run/SHA256SUMS").exists()


@NAMES
@pytest.mark.parametrize("error", [RuntimeError("the servers are gone"), KeyboardInterrupt()], ids=["error", "Ctrl+C"])
@pytest.mark.parametrize("leak", [True, False])
def test_a_run_that_breaks_off_is_searched_too(keys, ends, name, error, leak, tmp_path, capsys):
    """What broke it off is told in any case, and a key says more than that."""
    with pytest.raises(SystemExit if leak else type(error)) as end:
        ends(name, keys[API] if leak else "nothing", error)
    told = capsys.readouterr()
    assert said(tmp_path / "run") == ("FOUND" if leak else "checked") and ("Keep this folder private" in told.out) == leak
    assert not leak or end.value.code == code_of(name) and type(error).__name__ in told.err


@NAMES
def test_without_a_search_it_is_no_good_end(keys, ends, name, tmp_path, capsys):
    (tmp_path / f"state/ayw160-{7 if name == 'resize' else 63}/ssh_host_ed25519_key").write_text("")
    with pytest.raises(SystemExit) as end:
        ends(name, "nothing")
    assert (end.value.code, said(tmp_path / "run")) == (code_of(name), "unchecked")
    assert "says unchecked. Keep this folder private." in capsys.readouterr().out


@pytest.fixture
def searched(monkeypatch):
    """Is set when all files have been looked at, and before anything else goes on: from then on nobody searches them any more."""
    over, real = threading.Event(), disks.key_scan

    def scan(keys, root):
        found = real(keys, root)
        over.set()
        for one in late:
            one.join(3)
        return found
    late = []
    monkeypatch.setattr(disks, "key_scan", scan)
    return over, late


def holds(folder, key):
    return [path.name for path in folder.iterdir() if key in path.read_text(errors="replace")]


@pytest.mark.parametrize("error", [None, KeyboardInterrupt()], ids=["it ended", "Ctrl+C"])
@pytest.mark.parametrize("by", ["a thread with a file of its own", "a thread that saves", "a thread that opens its file late"])
@pytest.mark.parametrize("name", [*MOVES, "protected"])
def test_nothing_is_written_behind_the_search(keys, searched, tmp_path, monkeypatch, name, by, error):
    """Said by a review of resize.py. A machine that was left as it is goes on calling, and the order to move can have its answer late."""
    over, late = searched

    class Round:
        source, target, desk = "61", "62", "63"
        save = elsewhere.Round.save

        def __init__(self, folder, args):
            self.folder = folder

        def run(self):
            out = elsewhere.Lines(self.folder / "far.jsonl")

            def goes_on():
                over.wait(10)
                if by == "a thread that saves":
                    self.save("moves.jsonl", dict(answer=keys[API]))
                elif by == "a thread that opens its file late":
                    with elsewhere.Lines(self.folder / "watch-a.jsonl") as late_one:
                        late_one.write(keys[API] + "\n")
                else:
                    out.write(keys[API] + "\n")
            late.append(threading.Thread(target=goes_on, daemon=True))
            late[0].start()
            if error:
                raise error

        def end(self):
            self.save("meta.json", {})
    args = argparse.Namespace(source="61", to="62", desk="63")
    with pytest.raises(KeyboardInterrupt) if error else nullcontext():
        if name == "protected":
            protected.play(Round(tmp_path / "run", args), lambda folder: 0)
        else:
            monkeypatch.setattr(MOVES[name], "Round", Round)
            monkeypatch.setattr(MOVES[name], "check", lambda folder: 0)
            MOVES[name].run(tmp_path / "run", args)
    assert not late[0].is_alive() and said(tmp_path / "run") == "checked" and holds(tmp_path / "run", keys[API]) == []


@pytest.mark.parametrize("error", [None, KeyboardInterrupt()], ids=["it ended", "Ctrl+C"])
@pytest.mark.parametrize("begins", ["before the search", "after the search"])
def test_no_caller_of_resize_writes_behind_the_search(keys, searched, tmp_path, monkeypatch, begins, error):
    """The two callers ask every 20 ms until somebody stops them. From some moment on the machine answers with a key."""
    over, late = searched
    machine, tells = socket.create_server(("127.0.0.1", 0)), threading.Event()

    def answers():
        with machine.accept()[0] as s, s.makefile("rw") as f:
            while line := f.readline():
                f.write(json.dumps(dict(n=json.loads(line)["n"], said=keys[API] if tells.is_set() or over.is_set() else "")) + "\n")
                f.flush()
    threading.Thread(target=answers, daemon=True).start()

    def play(self):
        caller = resize.Caller(self, "machine-1", "mch", socket.create_connection(machine.getsockname(), 5))
        getattr(self, "callers", []).append(caller)
        caller.start()
        caller.ask("look")
        late.append(caller)
        if begins == "before the search":
            tells.set()
        if error:
            raise error
    monkeypatch.setattr(resize.Round, "play", play)
    monkeypatch.setattr(resize, "judge", lambda folder: "WENT ON")
    try:
        resize.main("play", "7", str(tmp_path / "run"), "before")
    except (KeyboardInterrupt, SystemExit) as end:
        assert end is error or end.code == key_search.KEY
    late[0].join(5)
    word = said(tmp_path / "run")
    # An answer from before the search is found, if the caller was not stopped before it came. One from after it is in no file.
    assert not late[0].is_alive() and word in (("FOUND", "checked") if begins == "before the search" else ("checked",))
    assert bool(holds(tmp_path / "run", keys[API])) == (word == "FOUND")
    with machine:
        pass


@pytest.mark.parametrize("by", ["save", "write_text", "a relative path", "a file of its own", "a program of its own"])
@pytest.mark.parametrize("error", [None, KeyboardInterrupt()], ids=["it ended", "Ctrl+C"])
def test_whoever_was_not_waited_for_writes_nothing_behind_the_search(keys, searched, tmp_path, monkeypatch, capsys, by, error):
    """A thread that nobody joined, and a program that still has a file open. A second Ctrl+C can leave both of them."""
    over, late = searched
    folder, refused, writer = tmp_path / "run", [], None
    folder.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(key_search, "PATIENCE", .5)

    def goes_on():
        with (folder / "open.txt").open("w") if by == "a file of its own" else nullcontext() as file:
            begun.set()
            over.wait(10)
            try:
                if file:
                    file.write(keys[API])
                elif by == "save":
                    save(folder / "late.jsonl", dict(said=keys[API]))
                elif by == "write_text":
                    (folder / "late.txt").write_text(keys[API])
                else:
                    with open("run/first.txt", "a") as again:
                        again.write(keys[API])
            except PermissionError as why:
                refused.append(str(why))
    begun = threading.Event()
    with pytest.raises((KeyboardInterrupt, SystemExit)) if error or "of its own" in by else nullcontext() as end:
        with key_search.searched_after(folder):
            (folder / "first.txt").write_text("a line\n")
            if by == "a program of its own":
                writer = subprocess.Popen(["bash", "-c", 'exec >> "$1"; echo begun >&2; read -r word; echo "$word"', "-", folder / "open.txt"],
                                          stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                writer.stderr.readline()
            else:
                late.append(threading.Thread(target=goes_on))
                late[0].start()
                begun.wait(5)
            if error:
                raise error
    if writer:
        writer.communicate(keys[API] + "\n", timeout=5)
    else:
        late[0].join(5)
    if "of its own" in by:  # What it writes there nobody has seen. So nobody else may see the folder.
        assert (end.value.code, said(folder)) == (key_search.KEY, "unchecked")
        assert "has a file open" in capsys.readouterr().out
    else:
        assert said(folder) == "checked" and holds(folder, keys[API]) == [] and "is over" in refused[0]


def test_a_file_that_is_still_being_written_is_waited_for(keys, tmp_path):
    folder, begun = tmp_path / "run", threading.Event()
    folder.mkdir()

    def writes():
        with (folder / "slow.txt").open("w") as file:
            begun.set()
            threading.Event().wait(.6)
            file.write(keys[API])
    with pytest.raises(SystemExit), key_search.searched_after(folder):
        one = threading.Thread(target=writes)
        one.start()
        begun.wait(5)
    one.join(5)
    assert (said(folder), holds(folder, keys[API])) == ("FOUND", ["slow.txt"])


def test_whoever_only_reads_there_is_not_waited_for(keys, tmp_path):
    folder = tmp_path / "run"
    folder.mkdir()
    with key_search.searched_after(folder):
        (folder / "a.txt").write_text("a line\n")
        reader = (folder / "a.txt").open()
    with reader:
        assert said(folder) == "checked" and reader.read() == (folder / "a.txt").read_text() == "a line\n"


@pytest.fixture
def cluster_run(keys, tmp_path, monkeypatch):
    """crash_all() itself, with servers and machines that are not there. `then` is what the second round of each machine does."""
    def played(then):
        for name in ("up_for", "gateways", "ready", "control_plane"):
            monkeypatch.setattr(cluster, name, lambda *_: None)
        monkeypatch.setattr(cluster, "locked_server", lambda rig: nullcontext([tmp_path / "state/ayw160-63"]))
        monkeypatch.setattr(cluster, "session", nullcontext)
        monkeypatch.setattr(cluster, "startup", nullcontext)
        monkeypatch.setattr(cluster.Machine, "create", lambda self, owner: setattr(self, "machine", "m"))
        for name in ("arrive", "stop"):
            monkeypatch.setattr(cluster.Machine, name, lambda self: None)
        monkeypatch.setattr(cluster, "counted", lambda rig, bound, trial, *_: then(rig) if rig.crash else (dict(verdict="PASS"), None))
        monkeypatch.setattr("sys.argv", ["cluster.py", "run", str(tmp_path / "run"), "--wait", "0"])
        return cluster.main()
    return played


def test_the_threads_of_cluster_have_ended_before_the_search(keys, cluster_run, tmp_path, monkeypatch):
    """Ctrl+C in the middle of the crash. One thread notes when the servers came back, and one what a user sees meanwhile."""
    there, real = [], disks.key_scan

    def times(root, crash):
        there.append(threading.current_thread())
        crash.over.wait(10)
        (root / "times.json").write_text(keys[API])

    def scan(keys, root):
        there.append([one for one in there if one.is_alive()])
        return real(keys, root)

    def stopped(rig):
        raise KeyboardInterrupt
    monkeypatch.setattr(cluster, "times", times)
    monkeypatch.setattr(disks, "key_scan", scan)
    try:
        with pytest.raises((SystemExit, KeyboardInterrupt)) as end:
            cluster_run(stopped)
    finally:
        there[0].join(15)
    assert there[1:] == [[]] and (end.value.code, said(tmp_path / "run")) == (key_search.KEY, "FOUND")


def test_after_the_end_of_cluster_no_server_is_crashed(cluster_run, tmp_path, monkeypatch):
    """Seven callers wait for the crash that all of them see, and the eighth one does not come. Nobody waits on for it."""
    ordered, one = [], threading.Lock()
    monkeypatch.setattr(cluster.Crash, "strike", lambda self: ordered.append(self))

    def waits(rig):
        if one.acquire(blocking=False):
            raise KeyboardInterrupt
        rig.call("crash")
    began = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        cluster_run(waits)
    assert not ordered and time.monotonic() - began < 60 and said(tmp_path / "run") == "checked"


@pytest.mark.parametrize("source, to, desk, others", [
    ("61", "62", "63", ["60", "61", "62"]), ("7", "8", "63", ["60", "61", "62", "7", "8"]), ("7", "8", "9", ["7", "8"]),
    ("lab-a", "62", "63", ["60", "61", "62", "lab-a"])])
def test_which_servers_are_asked(source, to, desk, others):
    """Those that the round names, whatever they are called, and where cluster.py's desk is, all of that cluster too."""
    assert key_search.of(argparse.Namespace(source=source, to=to, desk=desk)) == dict(code=4, desk=desk, others=others)


@pytest.mark.parametrize("name", MOVES)
@pytest.mark.parametrize("which", ["ayw160-7/ssh_host_ed25519_key", "rsa of 7", "ayw160-8/ssh_host_ed25519_key", "rsa of 8"])
def test_the_keys_of_the_servers_that_a_round_names_are_searched_for(keys, tmp_path, monkeypatch, name, which):
    """Said by a review of this file: with cluster.py's desk only the servers of cluster.py were asked, and a round can name others."""
    class Round:
        def __init__(self, folder, args):
            self.folder, self.run = folder, lambda: None

        def end(self):
            (self.folder / "last.txt").write_text(f"somebody said {keys[which]} there\n")
    monkeypatch.setattr(MOVES[name], "Round", Round)
    monkeypatch.setattr(MOVES[name], "check", lambda folder: 0)
    with pytest.raises(SystemExit) as end:
        MOVES[name].run(tmp_path / "run", argparse.Namespace(source="7", to="8", desk="63"))
    assert (end.value.code, said(tmp_path / "run")) == (4, "FOUND")


def test_the_key_file_of_a_server_that_nobody_named_is_searched_for(keys, tmp_path):
    for which, word in ("ayw160-8/ssh_host_ed25519_key", "FOUND"), (None, "checked"):
        folder = tmp_path / word  # And not the one above it, which has the keys themselves.
        folder.mkdir()
        with pytest.raises(SystemExit) if which else nullcontext(), key_search.searched_after(folder, "7", ()):
            (folder / "a.txt").write_text(f"{keys.get(which)}\n")
        assert said(folder) == word


def test_of_a_server_that_is_no_one_of_ours_no_key_is_known(tmp_path):
    """elsewhere.py can be told the name of any server. Then nothing is searched for, and the round does not count."""
    with pytest.raises(SystemExit), key_search.searched_after(tmp_path, "lab-c", ["lab-a", "lab-b"]):
        (tmp_path / "a.txt").write_text("nothing\n")
    assert said(tmp_path) == "unchecked"


# ---- Whoever looks at such a folder.

LOOKS = {**MOVES, "protected": protected, "protected_cases": protected_cases}
UNSEARCHED = {None: "nothing", "": "nothing", "[]": "nothing", '{"key_scan": "unchecked"}': "unchecked", '{"key_scan": "FOUND"}': "FOUND"}


def sealed(folder):
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(folder.iterdir())
                   if p.is_file() and p.name != "SHA256SUMS")
    (folder / "SHA256SUMS").write_text(sums)


@pytest.mark.parametrize("word", UNSEARCHED)
@pytest.mark.parametrize("name", LOOKS)
def test_no_judge_takes_a_round_that_was_not_searched_or_holds_a_key(tmp_path, name, word):
    (tmp_path / "faults.txt").write_text("a server died of the computer under it\n")
    if word is not None:
        (tmp_path / "key-scan.json").write_text(word)
    sealed(tmp_path)
    code, _, words, *_ = LOOKS[name].look(tmp_path)
    assert code == 2 and words.endswith(f"the search for keys of its servers says {UNSEARCHED[word]}. Keep this folder private")
    (tmp_path / "key-scan.json").write_text('{"key_scan": "checked"}')
    sealed(tmp_path)
    assert LOOKS[name].look(tmp_path)[0] == 3


@pytest.mark.parametrize("word", UNSEARCHED)
def test_neither_does_the_judge_of_resize(tmp_path, word):
    shutil.copy(RESULTS / "resized/console.txt", tmp_path)
    with (tmp_path / "console.txt").open("a") as f:
        f.write("one line more\n")  # So it is none of the recorded ones.
    if word is not None:
        (tmp_path / "key-scan.json").write_text(word)
    assert resize.judge(tmp_path) == f"INCOMPLETE the search for keys of its servers says {UNSEARCHED[word]}. Keep this folder private"


@pytest.mark.parametrize("word", UNSEARCHED)
@pytest.mark.parametrize("name", ["elsewhere/ours-00354d0e3", "away/ours-59704e324", "away-crash/ours-59704e324"])
def test_none_is_counted_or_packed(tmp_path, name, word):
    """Also not when it broke off and is in no number: a packed round is what others get."""
    kind, series = name.split("/")
    series = Path(shutil.copytree(RESULTS / kind, tmp_path / kind)) / series
    packed = sorted(series.glob("*.tar.xz"))[0]
    run = cluster_sum.unpack(packed, tmp_path / "unpacked", elsewhere_sum.MARK)
    packed.unlink()
    run = Path(shutil.move(run, series / run.name))
    with (run / "faults.txt").open("a") as f:
        f.write("\n")
    if word is not None:
        (run / "key-scan.json").write_text(word)
    sealed(run)
    summary = {"elsewhere": elsewhere_sum, "away": away_sum, "away-crash": away_crash_sum}[kind].summary
    for refused in summary, lambda folder: elsewhere_sum.pack(folder, tmp_path / "to"):
        with pytest.raises(ValueError, match=f"{run.name}: the search for keys of its servers says {UNSEARCHED[word]}"):
            refused(series)
    assert not (tmp_path / "to").exists()
    (run / "SHA256SUMS").unlink()  # As a round leaves it that ended with KEY.
    with pytest.raises(ValueError, match="the search for keys"):
        elsewhere_sum.pack(series, tmp_path / "to")


@pytest.mark.parametrize("word", UNSEARCHED)
def test_neither_is_a_crash_of_three_servers(tmp_path, capsys, word):
    series = tmp_path / "series"
    run = cluster_sum.unpack(RESULTS / "cluster-ours/1.tar.xz", series)
    assert cluster_judge.main([run]) == 0  # A recorded one.
    capsys.readouterr()
    with (run / "cases.json").open("a") as f:
        f.write("\n")
    if word is not None:
        (run / "key-scan.json").write_text(word)
    why = f"{run}: the search for keys of its servers says {UNSEARCHED[word]}. Keep this folder private"
    assert cluster_judge.main([run]) == 1 and capsys.readouterr().out == why + "\n"
    for refused in cluster_sum.summary, lambda folder: cluster_sum.pack(folder, tmp_path / "to"):
        with pytest.raises(ValueError) as refusal:
            refused(series)
        assert str(refusal.value) == why
    assert not list(tmp_path.glob("to/*"))
    (run / "key-scan.json").write_text('{"key_scan": "checked"}')
    assert cluster_judge.main([run]) == 0
    cluster_sum.pack(series, tmp_path / "good")
    assert (tmp_path / "good/1.tar.xz").is_file()


@pytest.mark.parametrize("change, words", [
    (lambda run: (run / "caller.jsonl").open("a").write("one line more\n"), "searched for keys: caller.jsonl"),
    (lambda run: (run / "late.txt").write_text("somebody was late\n"), "searched for keys: late.txt"),
    (lambda run: (run / "end.json").unlink(), "searched for keys: end.json"),
    (lambda run: (run / "SHA256SUMS").unlink(), "it did not come to its end")])
def test_a_round_is_packed_only_as_it_was_searched(tmp_path, change, words):
    run = cluster_sum.unpack(RESULTS / "elsewhere/ours-35828c8be/cut-1.tar.xz", tmp_path / "from", elsewhere_sum.MARK)
    (run / "key-scan.json").write_text('{"key_scan": "checked"}')
    sealed(run)
    (run / "programs.txt").write_text("three.sh puts it there at the end\n")
    elsewhere_sum.pack(run.parent, tmp_path / "to")
    assert [path.name for path in (tmp_path / "to").iterdir()] == ["cut-1.tar.xz"]
    change(run)
    with pytest.raises(ValueError, match=words):
        elsewhere_sum.pack(run.parent, tmp_path / "again")
    assert not (tmp_path / "again").exists()


@pytest.mark.parametrize("test, two", [("test_searched_runs.py::test_a_run_without_a_key_ends_as_it_did", ("cluster", "died")),
                                       ("test_move_crash.py::test_no_line_comes_into_a_round_after_its_sums", ("elsewhere", "away"))],
                         ids=["key_search.py", "elsewhere.py"])
def test_the_next_test_can_write_into_a_folder_with_the_same_name(test, two):
    """tests/ci/witness.sh has pytest take the folder of each test that passed away at once. Then the next one gets a folder of that name,
    and these two programs had shut it."""
    words = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "tmp_path_retention_policy=failed"]
    said = subprocess.run([*words, *(f"{Path(__file__).parent / test}[{name}]" for name in two)], capture_output=True, text=True, timeout=120).stdout
    assert "\n2 passed in " in said, said


def recorded():
    """Every run of results/ from before the search, by the hash of the file that is its own."""
    crashes = "cluster-*", "one-of-three/*", "three-59704e324/*", "two-builds", "superseded/cluster-files-full/*", "superseded/cluster-plain-0.1.18/*"
    deaths, moves = ("ways-to-die/*", "planted-faults/*"), ("elsewhere/*", "away/*", "away-crash/*", "node-line", "points/*")
    for mark, folders in (cluster_judge.MARK, crashes), (died_sum.MARK, deaths), ("SHA256SUMS", moves):
        for folder in (path for some in folders for path in sorted(RESULTS.glob(some)) if path.is_dir()):
            with cluster_sum.runs(folder, mark) as found:
                for run in found:
                    yield f"{folder.relative_to(RESULTS).as_posix()}/{run.name}", hashlib.sha256((run / mark).read_bytes()).hexdigest()
    # In hardware-refusal there are runs of died_alone.py too.
    for name, mark in ("move-crash/rounds", "SHA256SUMS"), ("move-held/rounds", "SHA256SUMS"), ("hardware-refusal/*", died_sum.MARK):
        for path in sorted(RESULTS.glob(f"{name}.tar.xz")):
            with tarfile.open(path) as packed:
                for member in packed:
                    if member.name.endswith(f"/{mark}"):
                        yield (f"{path.parent.name}/{member.name.rpartition('/')[0]}", hashlib.sha256(packed.extractfile(member).read()).hexdigest())
    for place, mark in (*((place, "console.txt") for place in ("resized", "resized/after", "resized/during")),
                        *((f"behind-0.1.{name}", "behind.jsonl") for name in ("18", "19-crash", "19-held"))):
        yield place, hashlib.sha256((RESULTS / place / mark).read_bytes()).hexdigest()


def test_only_the_recorded_runs_are_taken_without_a_search():
    known = dict(recorded())
    listed = [line.split("  ") for line in key_search.BEFORE.read_text().splitlines() if not line.startswith("#")]
    assert {name: seen for seen, name in listed} == known and len(listed) == len(known) == len(set(known.values())) > 100
