#!/usr/bin/env python3
"""Tests of ./try and its doctor on a computer with KVM, as root: python3 tests/qemu/test_try.py

Everything that is said to be missing really is missing in them. The whole round is not in here: that is ./try itself.
Start them in the foreground and with the system's own python3 first in PATH. What a script starts with & ignores ctrl-c, and so
does what the tests start then: seven of them fail. Two look for python3 as another account, which cannot read a venv of root's.
"""
import ast
import calendar
import contextlib
import fcntl
import importlib
import io
import json
import os
import pathlib
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import doctor  # noqa: E402

try_py = importlib.import_module("try")  # its name is a word of Python
TRY = str(HERE.parent.parent / "try")
NET = "253"  # a number of its own, so that no server of anybody is touched
NAME = f"aywt{NET}-1"


class Doctor(unittest.TestCase):
    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)

    def path_without(self, *lost):
        """A PATH with all that try needs but these."""
        tools = {*doctor.TOOLS, "sh", "bash", "python3", "dirname", "uname", "cat", "apt-get", "sudo", "sg"}
        for tool in tools - set(lost):
            if shutil.which(tool):
                (self.folder / tool).symlink_to(shutil.which(tool))
        return {**os.environ, "PATH": str(self.folder), "AYW_NET": NET, "AYW_STATE": str(self.folder / "state")}

    def test_names_all_at_once_with_one_line(self):
        run = subprocess.run([TRY], env=self.path_without("qemu-system-x86_64", "jq"), stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("qemu-system-x86_64 is not installed", run.stdout)
        self.assertIn("jq is not installed", run.stdout)
        lines = [x for x in run.stdout.splitlines() if "apt-get install" in x]
        self.assertEqual(len(lines), 1)
        self.assertIn("apt-get install -y --no-install-recommends qemu-system-x86 jq", lines[0])

    def test_asks_before_it_repairs(self):
        environment = self.path_without("jq")
        for typed in (b"n\n", b"\x04"):  # the second is Ctrl+D
            pid, terminal = pty.fork()
            if pid == 0:
                os.execve(TRY, [TRY], environment)
            said = b""
            while b"[Y/n]" not in said:
                said += os.read(terminal, 4096)
            os.write(terminal, typed)
            try:
                while more := os.read(terminal, 4096):
                    said += more
            except OSError:
                pass  # Linux says so when the other side of a terminal is gone
            self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 2)
            self.assertNotIn(b"running that line", said)
            self.assertNotIn(b"Error", said)

    def test_a_device_that_opens_but_is_no_kvm(self):
        report = doctor.Report()
        doctor.virtual_processor(report, "/dev/null")
        self.assertIn("KVM runs no virtual processor", report.missing[0])
        self.assertIsNone(report.repair())

    def seen_by_a_stranger(self, group, mode, name="stranger", member=False):
        """What doctor says to a user without any right here about a device of this group and mode. As a member the user is
        in the group kvm, on paper and in this login, and an access list keeps that group out although the mode lets it in.
        As a member on paper the user is in the list of that group, and this login does not know it."""
        device = self.folder / "device"
        device.touch()
        shutil.chown(device, "root", group)
        device.chmod(mode)
        rights = ["--clear-groups"]
        if member is True:
            subprocess.run(["setfacl", "-m", "g::---,m::rw", device], check=True)
            self.assertEqual(device.stat().st_mode & 0o777, mode)
            rights = ["--groups", str(device.stat().st_gid)]
        self.folder.chmod(0o755)
        for file in ("doctor.py", "kvm.py", "elsewhere.txt"):
            shutil.copy(HERE / file, self.folder)
        program = ("import sys, types; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1]); import doctor\n"
                   "doctor.pwd.getpwuid = lambda uid: types.SimpleNamespace(pw_name=sys.argv[3])\n"
                   "group = doctor.grp.getgrnam('kvm')\n"
                   "if sys.argv[4]: doctor.grp.getgrall = lambda: [types.SimpleNamespace(gr_name='kvm', gr_gid=group.gr_gid, gr_mem=[sys.argv[3]])]\n"
                   "report = doctor.Report(); doctor.virtual_processor(report, sys.argv[2]); doctor.show(report)\n"
                   "if report.join: print('it would start itself again')")
        run = subprocess.run(["setpriv", "--reuid", "65534", "--regid", "65534", *rights, "python3", "-I", "-c", program,
                              str(self.folder), str(device), name, "yes" if member else ""], capture_output=True, text=True)
        self.assertEqual(run.stderr, "")
        return run.stdout

    def test_the_group_kvm_is_offered(self):
        said = self.seen_by_a_stranger("kvm", 0o660)
        self.assertRegex(said, r"(?m)^  sudo .*usermod -aG kvm ")
        self.assertRegex(said, r"(?m)^  not yet  whether KVM runs")
        # On a boxd machine the user is called boxd. Without the word it reads as if boxd forbade it.
        self.assertRegex(said, r"(?m)^  missing  the user \S+ may not open /\S+$")

    def test_a_member_on_paper_is_looked_at_as_a_member(self):
        # This one is none in truth, so the look through the group fails. It must not pass for fine.
        said = self.seen_by_a_stranger("kvm", 0o660, member="on paper")
        self.assertRegex(said, r"(?m)^  missing  KVM runs no virtual processor here, also for the group")

    def test_no_other_group_is_offered(self):
        for group, mode in (("root", 0o660), ("disk", 0o660), ("kvm", 0o600), ("kvm", 0o640)):
            said = self.seen_by_a_stranger(group, mode)
            self.assertNotIn("sudo", said, f"{group} {mode:o}")
            self.assertNotIn("usermod", said, f"{group} {mode:o}")

    def test_a_member_who_is_kept_out_all_the_same_is_told_so(self):
        said = self.seen_by_a_stranger("kvm", 0o660, member=True)
        self.assertNotIn("start itself again", said)
        self.assertRegex(said, r"(?m)^  missing  the user \S+ may not open \S+: its owner is ")

    def test_it_starts_itself_again_only_once(self):
        environment = {**os.environ, "AYW_JOINED": "1", "AYW_STATE": str(self.folder / "state"), "AYW_NET": NET}
        program = ("import sys; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1]); import doctor, runpy\n"
                   "report = doctor.Report(); report.join = True; doctor.look = lambda *_: report\n"
                   "sys.argv = ['try']; runpy.run_path(sys.path[0] + '/try.py', run_name='__main__')")
        run = subprocess.run(["python3", "-I", "-c", program, str(HERE)], env=environment, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stdout)
        self.assertIn("still does not open", run.stderr)

    def test_a_name_with_a_quote_stays_a_name(self):
        name = f"o'; touch {self.folder}/broken; '"
        line = next(x for x in self.seen_by_a_stranger("kvm", 0o660, name).splitlines() if x.startswith("  sudo "))
        (self.folder / "sudo").write_text(f"#!/bin/sh\nfor word; do printf '%s\\n' \"$word\" >> {self.folder}/words; done\n")
        (self.folder / "sudo").chmod(0o755)
        subprocess.run(["sh", "-c", line], env={**os.environ, "PATH": f"{self.folder}:{os.environ['PATH']}"}, check=False)
        self.assertFalse((self.folder / "broken").exists(), line)
        self.assertEqual((self.folder / "words").read_text().splitlines()[-1], name)

    def test_the_log_of_the_repair_is_in_our_own_folder(self):
        environment = self.path_without("jq", "apt-get", "sudo")
        for name in ("apt-get", "sudo"):  # these two only fail: nothing is installed by a test
            (self.folder / name).write_text("#!/bin/sh\necho it fails\nexit 7\n")
            (self.folder / name).chmod(0o755)
        run = subprocess.run([TRY, "--yes"], env=environment, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertRegex(run.stderr, rf"see {self.folder}/state/", run.stdout)
        self.assertEqual((self.folder / "state").stat().st_mode & 0o777, 0o700)

    def test_a_state_folder_that_is_not_ours(self):
        target = self.folder / "target"
        target.mkdir(mode=0o700)
        (self.folder / "link").symlink_to(target)
        strange = self.folder / "strange"
        strange.mkdir(mode=0o700)
        shutil.chown(strange, 65534)
        open_one = self.folder / "open"
        open_one.mkdir()
        open_one.chmod(0o777)
        for state, word in ((self.folder / "link", "is a link"), (strange, "belongs to"), (open_one, "open to others")):
            run = subprocess.run([TRY], env={**os.environ, "AYW_STATE": str(state), "AYW_NET": NET}, stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 2, run.stdout)
            self.assertIn(word, run.stderr)
            self.assertEqual(list(state.iterdir()), [], "something was written into it")

    def test_kvm_inside_kvm_is_off(self):
        place = self.folder / "nested"
        for word, lost in (("0\n", 1), ("N\n", 1), ("", 1), ("\n", 1), ("1\n", 0), ("Y\n", 0)):
            place.write_text(word)
            report = doctor.Report()
            doctor.nested(report, {"kvm_amd": str(place)})
            self.assertEqual(len(report.missing), lost, word)
            self.assertIsNone(report.repair())

    def test_what_an_older_version_left_saves_no_room(self):
        """How much is needed is another number when our build is published, so it is held against a computer that has nothing."""
        def needed(cache, state):
            run = subprocess.run([TRY, "doctor"], env={**os.environ, "AYW_CACHE": str(cache), "AYW_STATE": str(state), "AYW_NET": NET},
                                 stdin=subprocess.DEVNULL, capture_output=True, text=True)
            return float(re.search(r"([0-9.]+) GB of disk are needed", run.stdout)[1])

        cache, state = self.folder / "cache", self.folder / "state"
        (state / NAME).mkdir(parents=True)
        cache.mkdir()
        for folder in (cache, state, state / NAME):
            folder.chmod(0o700)
        (cache / "base-000000000000.qcow2").touch()
        (state / NAME / "installed-virtax-0.1.17.000000000000.qcow2").touch()
        nothing = needed(self.folder / "no-cache", self.folder / "no-state")
        self.assertGreaterEqual(nothing, 8.0)
        self.assertEqual(needed(cache, state), nothing)

    def test_what_is_here_cannot_be_looked_at(self):
        (self.folder / "sha256sum").write_text("#!/bin/sh\necho planted >&2\nexit 1\n")
        (self.folder / "sha256sum").chmod(0o755)
        run = subprocess.run([TRY, "doctor"], env={**os.environ, "PATH": f"{self.folder}:{os.environ['PATH']}", "AYW_STATE": str(self.folder / "state"),
                                                   "AYW_NET": NET}, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stdout)
        self.assertRegex(run.stdout, "could not be looked at: .*planted")

    def test_a_look_that_fails_without_a_word(self):
        (self.folder / "bash").write_text(f"#!/bin/sh\n[ \"$2\" != there ] || exit 9\nexec {shutil.which('bash')} \"$@\"\n")
        (self.folder / "bash").chmod(0o755)
        run = subprocess.run([TRY, "doctor"], env={**os.environ, "PATH": f"{self.folder}:{os.environ['PATH']}", "AYW_STATE": str(self.folder / "state"),
                                                   "AYW_NET": NET}, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stdout)
        self.assertIn("could not be looked at: the look ended with 9 and without a word", run.stdout)

    def test_an_old_python(self):
        (self.folder / "python3").write_text('#!/bin/sh\ncase $* in *version_info*) exit 1 ;; *-V*) echo Python 3.9.2 ;; *) echo went on ;; esac\n')
        (self.folder / "python3").chmod(0o755)
        run = subprocess.run([TRY], env={**os.environ, "PATH": f"{self.folder}:{os.environ['PATH']}"}, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout), (2, ""), run.stderr)
        self.assertIn("python3 here is Python 3.9.2", run.stderr)

    def test_an_error_that_nobody_expected_is_no_result(self):
        """Two of them: a person without a home, before the first line is said, and one that is planted here."""
        planted = "import doctor; doctor.show = lambda report: 1 / 0"
        for name, before, environment in (("RuntimeError", "import pathlib; pathlib.Path.home = lambda: (_ for _ in ()).throw(RuntimeError('no home'))", {}),
                                          ("ZeroDivisionError", planted, {"AYW_STATE": str(self.folder / "state"), "AYW_CACHE": str(self.folder)})):
            run = subprocess.run(["python3", "-I", "-c", f"import runpy, sys; sys.path.insert(0, {str(HERE)!r}); sys.argv = ['try', 'doctor']; {before}; "
                                  f"runpy.run_path({str(HERE / 'try.py')!r}, run_name='__main__')"],
                                 env={"PATH": os.environ["PATH"], **environment}, stdin=subprocess.DEVNULL, capture_output=True, text=True)
            self.assertIn(name, run.stderr)
            self.assertEqual(run.returncode, 2, run.stderr)
            self.assertIn("that says nothing about virtax", run.stderr)

    def test_the_memory_that_making_the_disk_needs(self):
        """The virtual computer that makes the disk has its own size, whatever size the server gets."""
        class Here:
            number = "1"

            def __init__(self, *there):
                self.there = lambda: (there, "")

        def needed(memory, *there):
            report = try_py.look(memory, [Here(*there)])
            return [x for x in report.fine + report.missing if "of memory are needed" in x][0].split(" of ")[0]
        self.assertEqual((needed(2048), needed(2048, "base"), needed(8192), needed(8192, "base")), ("4.8 GB", "2.7 GB", "9.1 GB", "9.1 GB"))
        self.assertIn(f" -m {try_py.MAKING} ", (HERE / "image.sh").read_text())

    def test_no_memory_is_no_size(self):
        run = subprocess.run([TRY, "--mem", "0"], env=self.path_without("jq"), stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual((run.returncode, (self.folder / "state").exists()), (2, False), run.stdout)

    def test_a_network_device_that_does_not_open(self):
        for device in (self.folder / "none", self.folder):
            report = doctor.Report()
            doctor.network(report, str(device))
            self.assertIn("does not open", " ".join(report.missing))
        report = doctor.Report()
        doctor.network(report)
        self.assertEqual(report.missing, [])

    def test_root_without_the_right_to_make_a_cable(self):
        for rights, missing in (("00000000a80425fb", 1), ("00000000a80435fb", 0)):  # docker's own, and with NET_ADMIN
            status = self.folder / "status"
            status.write_text(f"Name:\tx\nCapPrm:\t{rights}\nCapEff:\t{rights}\n")
            report = doctor.Report()
            doctor.cable(report, status)
            self.assertEqual(len(report.missing), missing, report.missing)
            self.assertIsNone(report.repair())

    def as_a_stranger(self, sudo, *words, typed=None):
        """./try as a user without any right, who has this sudo. jq is missing, so there is something to repair before the rest."""
        self.folder.chmod(0o755)
        checkout, tools, state = (self.folder / x for x in ("checkout", "tools", "state"))
        shutil.copytree(HERE, checkout / "tests/qemu", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(TRY, checkout)
        tools.mkdir()
        for tool in {*doctor.TOOLS, "sh", "bash", "python3", "dirname", "uname", "cat", "env", "sha256sum", "touch"} - {"jq"}:
            if shutil.which(tool):
                (tools / tool).symlink_to(shutil.which(tool))
        (tools / "sudo").write_text(f"#!/bin/sh\nhere={self.folder}/own\n{sudo}")
        (tools / "apt-get").write_text(f"#!/bin/sh\ntouch {self.folder}/own/loaded\nexit 1\n")
        for tool in ("sudo", "apt-get"):
            (tools / tool).chmod(0o755)
        for own in (self.folder / "own", state):
            own.mkdir(mode=0o700)
            shutil.chown(own, 65534, 65534)
        pid, terminal = pty.fork()
        if pid == 0:
            os.chdir("/")
            os.execvp("setpriv", ["setpriv", "--reuid", "65534", "--regid", "65534", "--clear-groups", "env", f"PATH={tools}", f"AYW_STATE={state}",
                                  f"AYW_CACHE={state}", f"AYW_NET={NET}", str(checkout / "try"), *words])
        said, answered = b"", not typed
        while True:
            try:
                more = os.read(terminal, 4096)
            except OSError:
                break
            if not more:
                break
            said += more
            if not answered and b"[Y/n]" in said:
                os.write(terminal, typed)
                answered = True
        return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), said.decode(), (self.folder / "own/loaded").exists()

    def test_what_root_may_do_is_seen_by_somebody_who_is_not_root(self):
        # This sudo lets the program run as who it is, and that is a user without the right to put up a cable.
        code, said, _ = self.as_a_stranger('[ "$1" != -n ] || shift\nexec "$@"\n', "doctor")
        self.assertEqual(code, 2, said)
        self.assertIn("root may not put up a network cable here", said)

    def test_and_before_anything_is_loaded_when_sudo_wants_a_password(self):
        sudo = 'case $1 in\n -v) touch $here/given ;;\n -n) [ -e $here/given ] || exit 1; shift; exec "$@" ;;\n *) exec "$@" ;;\nesac\n'
        code, said, loaded = self.as_a_stranger(sudo, typed=b"y\n")
        self.assertEqual((code, loaded), (2, False), said)
        self.assertIn("not yet  whether root may put up a network cable", said)
        self.assertIn("root may not put up a network cable here", said)

    def test_too_little_room(self):
        report = doctor.Report()
        doctor.room(report, [self.folder / "new/one", self.folder], [1e17, 1e17], 1e15)
        self.assertEqual(len(report.missing), 2)
        self.assertRegex(report.missing[1], r"^200000000\.0 GB of disk are needed")

    def test_another_kind_of_computer(self):
        environment = self.path_without("uname")
        (self.folder / "uname").write_text("#!/bin/sh\necho Darwin\n")
        (self.folder / "uname").chmod(0o755)
        run = subprocess.run([TRY], env=environment, capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        self.assertIn("boxd machine new", run.stderr)


class State(unittest.TestCase):
    """Which state of the repository a round ran with is written down, however it came here."""

    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.checkout = self.folder / "checkout"
        shutil.copytree(HERE.parent / "rounds", self.checkout / "tests/rounds", ignore=shutil.ignore_patterns("__pycache__"))
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "x")
        self.tree, self.commit = self.git("rev-parse", "HEAD^{tree}"), self.git("rev-parse", "HEAD")

    def git(self, *words):
        return subprocess.run(["git", "-C", self.checkout, "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "core.hooksPath=/dev/null", *words],
                              check=True, capture_output=True, text=True).stdout.strip()

    def said(self, root, *words):
        run = subprocess.run(["bash", root / "tests/rounds/which-tree.sh", *words], capture_output=True, text=True, env={**os.environ, "HOME": str(self.folder)})
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        return run.stdout.strip()

    def packed(self, to):
        to.mkdir(parents=True)
        pack = subprocess.run(["git", "-C", self.checkout, "archive", "HEAD"], check=True, capture_output=True).stdout
        subprocess.run(["tar", "-xf", "-", "-C", to], input=pack, check=True)
        return to

    def test_a_checkout(self):
        self.assertEqual((self.said(self.checkout), self.said(self.checkout, "--commit")), (self.tree, self.commit))
        (self.checkout / "tests/rounds/plain.py").write_text("")
        self.assertEqual(self.said(self.checkout), f"{self.tree} with changes")

    def test_a_checkout_of_somebody_else(self):
        for path in (self.checkout, *self.checkout.rglob("*")):
            shutil.chown(path, 65534, 65534)
        # Without the settings of this computer: those of GitHub's runners let git into every folder.
        refused = subprocess.run(["git", "-C", self.checkout, "rev-parse", "HEAD"], capture_output=True, text=True,
                                 env={**os.environ, "HOME": str(self.folder), "GIT_CONFIG_NOSYSTEM": "1"})
        self.assertIn("dubious ownership", refused.stderr)
        self.assertEqual((self.said(self.checkout), self.said(self.checkout, "--commit")), (self.tree, self.commit))

    def test_an_archive(self):
        self.assertRegex(self.said(self.packed(self.folder / "away")), f"^{self.tree} as packed, without git")
        self.assertEqual(self.said(self.folder / "away", "--commit"), "")

    def test_an_archive_that_lies_in_another_repository(self):
        inside = self.packed(self.checkout / "downloads/as-you-were")
        self.assertRegex(self.said(inside), f"^{self.tree} as packed, without git")
        self.assertEqual(self.said(inside, "--commit"), "")

    def test_neither(self):
        shutil.copytree(self.checkout, self.folder / "copy", ignore=shutil.ignore_patterns(".git"))
        self.assertEqual(self.said(self.folder / "copy"), "unknown: this is no git checkout")
        (self.folder / "copy/.git").write_text("gitdir: /nowhere\n")
        self.assertRegex(self.said(self.folder / "copy"), "^unknown: fatal: ")


class Elsewhere(unittest.TestCase):
    """A computer that cannot run a server: a laptop on which somebody reads the recorded rounds."""

    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        (self.folder / "uname").write_text("#!/bin/sh\necho Darwin\n")
        (self.folder / "uname").chmod(0o755)
        for tool in ("sh", "sed", "dirname", "cat", "python3"):
            (self.folder / tool).symlink_to(shutil.which(tool))

    def run_there(self, *words):
        return subprocess.run([TRY, *words], env={"PATH": str(self.folder)}, stdin=subprocess.DEVNULL, capture_output=True, text=True)

    def test_a_server_is_refused_and_the_rest_named(self):
        run = self.run_there()
        self.assertEqual(run.returncode, 2)
        self.assertIn("./try check", run.stderr)

    def test_help(self):
        run = self.run_there("help")
        self.assertEqual((run.returncode, run.stdout.strip()), (0, try_py.__doc__.strip()), run.stderr)

    def test_recorded_rounds_are_counted_again(self):
        run = self.run_there("check")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertRegex(run.stdout, r"(?m)^([6-9]|\d\d+) rounds with virtax v0\.1\.18: \d+ lost everything, 0 did not")
        self.assertRegex(run.stdout, r"(?m)^5 rounds with our build of commit 9f075e0ac7ff, .*: 5 carried on, 0 did not carry on$")
        self.assertNotIn("incomplete", run.stdout)
        self.assertRegex(run.stdout, r"(?m) 21 of 22 judged crashes carried on, 1 LOST, and 11 rounds have no verdict$")
        lost = "results/github-ours/lost-51678261218-30"
        self.assertEqual((run.stdout.count(lost), run.stdout.count("LOST As You Were")), (1, 0), "it is named, and not counted with the others")
        run = self.run_there("check", HERE.parent.parent / lost)
        self.assertEqual((run.returncode, run.stdout.splitlines()[0]),
                         (1, "LOST As You Were on virtax v0.1.19: connection broken off, boot id same, value kept"), run.stdout + run.stderr)
        spoiled = self.folder / "spoiled"
        shutil.copytree(HERE.parent.parent / "results/plain-1", spoiled)
        with open(spoiled / "caller.jsonl", "a") as out:
            out.write("{}\n")
        run = self.run_there("check", str(spoiled))
        self.assertEqual(run.returncode, 2, run.stdout)

    def test_a_python_that_does_not_start_is_passed_over(self):
        (self.folder / "python3").rename(self.folder / "python")
        (self.folder / "python3").write_text("#!/bin/sh\necho 'Python was not found; get it from the shop' >&2\nexit 49\n")
        (self.folder / "python3").chmod(0o755)
        self.assertEqual(self.run_there("check", str(HERE.parent.parent / "results/plain-1")).returncode, 0)


class Workflow(unittest.TestCase):
    """try.yml says to everybody how the last run ended. Green has to mean that a round was whole and went as it has to."""

    def step(self, name):
        """The shell lines of that step, as the runner gets them."""
        lines = (HERE.parent.parent / ".github/workflows/try.yml").read_text().splitlines()
        begin = lines.index(f"      - name: {name}") + 1
        self.assertNotIn("      - ", [line[:8] for line in lines[begin:lines.index("        run: |", begin)]])
        body = []
        begin = lines.index("        run: |", begin)
        for line in lines[begin + 1:]:
            if line and not line.startswith(" " * 10):
                break
            body.append(line[10:])
        return "\n".join(body) + "\n"

    def job(self, script, published=False, flags="svm constant_tsc nonstop_tsc xsave", processor="a planted one", ask="", event="push"):
        """All steps of the job one after the other, on a checkout in which ./try is this script and all else is what it is.
        $1 is a new round's folder, $2 a recorded round, $3 and $4 the same with our build. It may be published there or not,
        and the processor has these flags and this name. `ask` is what somebody asked for who started it by hand, `event` what
        started it."""
        folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        checkout, temp, given = folder / "checkout", folder / "temp", folder / "given"
        temp.mkdir()
        shutil.copytree(HERE.parent, checkout / "tests", ignore=shutil.ignore_patterns("__pycache__"))
        (checkout / ".gitignore").write_text("__pycache__\n")
        release, decides = checkout / "tests/qemu/release.txt", pathlib.Path("raise/install/processor.sh")
        release.unlink(missing_ok=True)
        if published:
            release.touch()
        (checkout / decides).parent.mkdir(parents=True)
        shutil.copy(HERE.parent.parent / decides, checkout / decides)
        (folder / "proc").mkdir()
        (folder / "proc/cpuinfo").write_text(f"model name\t: {processor}\nflags\t\t: fpu {flags}\n")
        recorded = HERE.parent.parent / "results/plain-1"
        ours = HERE.parent / "rounds/recorded/ours-365fe78ab"
        (checkout / "try").write_text(f"""#!/bin/bash
if [ "$1" = check ]; then exec python3 -I tests/rounds/plain.py "$@"; fi
as_of() {{ # as_of <folder> <tree>: the round is then one of that tree
  jq --arg tree "$2" '.tree = $tree' "$1/meta.json" > "$1/new" && mv "$1/new" "$1/meta.json"
  (cd "$1" && sha256sum -- *.jsonl *.txt meta.json > SHA256SUMS)
}}
tree=$(git rev-parse 'HEAD^{{tree}}')
[ -z "$(git status --porcelain)" ] || tree="$tree with changes"
mkdir "$AYW_STATE" || exit 99
echo "asked for: $*"
set -- "$AYW_STATE/try-20260102T000000Z" {recorded} "$AYW_STATE/ours-20260102T000000Z" {ours}
{script}
""")
        (checkout / "try").chmod(0o755)
        git = ["git", "-C", checkout, "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "core.hooksPath=/dev/null"]
        for words in (["init", "-q"], ["add", "."], ["commit", "-q", "-m", "x"]):
            subprocess.run([*git, *words], check=True)
        said = ""
        steps = ["This computer", "./try --yes", "./try check", *(["How long the first caller was answered"] if ask else []), "No key in what is given out"]
        for name in steps:
            more = dict(line.split("=", 1) for line in given.read_text().splitlines()) if given.exists() else {}
            run = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", self.step(name)], cwd=checkout, capture_output=True, text=True,
                                 env={**os.environ, "GITHUB_STEP_SUMMARY": str(folder / "summary"), "GITHUB_ENV": str(given), "RUNNER_TEMP": str(temp), "SEEN": str(folder), "ASK": ask, "GITHUB_EVENT_NAME": event, **more})
            said += run.stdout + run.stderr
            if run.returncode:
                break
        self.summary = (folder / "summary").read_text() if (folder / "summary").exists() else ""
        return name, run.returncode, said

    def test_only_a_whole_new_round_of_this_checkout_is_green(self):
        whole = 'cp -R "$2" "$1"; as_of "$1" "$tree"'
        self.assertEqual(self.job(whole)[:2], ("No key in what is given out", 0), self.job(whole)[2])
        for what, script, why in (
                ("nothing", "", "0 rounds of try are there"),
                ("half a round", f'{whole}; head -c 3000 "$2/caller.jsonl" > "$1/caller.jsonl"', "INCOMPLETE"),
                ("a round that broke off", f'{whole}; mv "$1/after.jsonl" "$1/x"; as_of "$1" "$tree"', "INCOMPLETE"),
                ("an old round", 'cp -R "$2" "$1"', "not one of this checkout"),
                ("a round of a changed checkout", 'cp -R "$2" "$1"; as_of "$1" "$tree with changes"', "not one of this checkout"),
                ("a round without a crash", 'cp -R "$2/../plain-calm" "$1"; as_of "$1" "$tree"', "not one with a crash"),
                ("two rounds", f'{whole}; cp -R "$1" "${{1/20260102/20260103}}"', "2 rounds of try are there")):
            with self.subTest(what):
                step, code, said = self.job(script)
                self.assertEqual((step, code != 0), ("./try check", True), said)
                self.assertIn(why, said)

    def test_the_half_with_our_build_has_to_be_there_where_it_can_be(self):
        first = 'cp -R "$2" "$1"; as_of "$1" "$tree"'
        both = f'{first}; cp -R "$4" "$3"; as_of "$3" "$tree"'
        for what, script, published, flags, end, word in (
                ("both", both, True, "svm constant_tsc nonstop_tsc xsave", 0, "title=0, both halves ran"),
                ("the first alone", first, True, "svm constant_tsc nonstop_tsc xsave", 1, "0 rounds of ours are there"),
                ("a round with virtax alone under the other name", f'{first}; cp -R "$2" "$3"; as_of "$3" "$tree"', True, "svm constant_tsc nonstop_tsc xsave",
                 1, "or not one of ours"),
                ("the first alone, on a processor that keeps none", first, True, "vmx constant_tsc nonstop_tsc xsave", 0, "title=0, the control ran"),
                ("the first alone, before our build is published", first, False, "svm constant_tsc nonstop_tsc xsave", 0, "title=0, the control ran")):
            with self.subTest(what):
                _, code, said = self.job(script, published, flags)
                self.assertEqual(code, end, said)
                self.assertIn(word, said)
                self.assertIn("asked for: --yes\n", said)

    def test_our_half_is_left_out_before_the_round_on_the_processor_that_is_too_slow_for_it(self):
        first = 'cp -R "$2" "$1"; as_of "$1" "$tree"'
        slow, other = "AMD EPYC 7763 64-Core Processor", "AMD EPYC 9V74 80-Core Processor"
        step, code, said = self.job(first, True, processor=slow)
        self.assertEqual((step, code), ("No key in what is given out", 0), said)
        self.assertIn("asked for: plain --yes\n", said)
        # The last line says it too, or the page looks as if our build was never meant to run.
        last = next(line for line in said.splitlines() if line.startswith("::notice title=0"))
        self.assertIn("the control ran", last)
        self.assertIn(f"With our build: no result, this processor ({slow})", last)
        # What went wrong in the half that runs there stays red, and the next processor has to bring both.
        for code in (1, 2, 3):
            step, got, said = self.job(f"{first}; exit {code}", True, processor=slow)
            self.assertEqual((step, got), ("./try --yes", code), said)
            self.assertNotIn("::notice", said)
        self.assertEqual(self.job("", True, processor=slow)[:2], ("./try check", 1))
        step, code, said = self.job(first, True, processor=other)
        self.assertEqual((step, code), ("./try check", 1), said)
        self.assertIn("0 rounds of ours are there", said)

    def test_the_run_of_each_day_plays_virtax_alone_and_says_so(self):
        """A lost round of our build belongs into a counted series, and not into a mark that is red one day by chance."""
        first = 'cp -R "$2" "$1"; as_of "$1" "$tree"'
        both = f'{first}; cp -R "$4" "$3"; as_of "$3" "$tree"'
        for flags in ("svm constant_tsc nonstop_tsc xsave", "vmx constant_tsc nonstop_tsc xsave"):
            with self.subTest(flags):
                step, code, said = self.job(first, True, flags, event="schedule")
                self.assertEqual((step, code), ("No key in what is given out", 0), said)
                self.assertIn("asked for: plain --yes\n", said)
                last = next(line for line in said.splitlines() if line.startswith("::notice title=0"))
                self.assertRegex(last, r"the control ran.* With our build: not played in the run of each day\. .*results/github-ours.*results/github-long")
        # Whoever starts it, by a push or by hand, gets both halves, and the first alone is red there.
        for event in ("push", "workflow_dispatch"):
            with self.subTest(event):
                step, code, said = self.job(both, True, event=event)
                self.assertEqual((step, code), ("No key in what is given out", 0), said)
                self.assertIn("asked for: --yes\n", said)
                self.assertIn("title=0, both halves ran", said)
                step, code, said = self.job(first, True, event=event)
                self.assertEqual((step, code), ("./try check", 1), said)
        # The half that is played each day is judged as before.
        for code in (1, 2, 3):
            step, got, said = self.job(f"{first}; exit {code}", True, event="schedule")
            self.assertEqual((step, got), ("./try --yes", code), said)
            self.assertNotIn("::notice", said)
        self.assertEqual(self.job("", True, event="schedule")[:2], ("./try check", 1))

    def test_a_red_mark_says_what_the_judge_said(self):
        """A sentence of ours once stood there for each round that ended with 1: that the machine of the control had not lost
        everything. In run 52303743223 it had lost everything, and only the machine that was started anew fell silent later."""
        later = HERE.parent.parent / "results/github-plain-0.1.24/job-5"
        ours = 'cp -R "$4" "$3"; as_of "$3" "$tree"'
        for what, script, published, ask, title, words in (
                ("virtax alone, silent later", f'cp -R "{later}" "$1"; as_of "$1" "$tree"; exit 1', False, "", "a half failed",
                 ["SILENT: none of 48 new connections to the machine was answered any more from 233 s to 265 s after the crash",
                  "  plain virtax v0.1.24: connection silent, boot id different, value gone",
                  "1 rounds with virtax v0.1.24: 0 lost everything, 0 did not, 1 silent later"]),
                ("our build, asked for longer", f"{ours}; exit 1", True, "5", "our half failed",
                 ["CARRIED ON As You Were on virtax v0.1.19: connection kept, boot id same, value kept",
                  "1 rounds with our build of commit 365fe78ab60e, armed by a unit of the test: 1 carried on, 0 did not carry on"]),
                ("no round", "exit 1", False, "", "a half failed", ["No round of this run is there."])):
            with self.subTest(what):
                step, code, said = self.job(script, published, ask=ask, event="schedule" if not ask else "workflow_dispatch")
                self.assertEqual((step, code), ("./try --yes", 1), said)
                for gone in ("One of the two was not so", "and it did not."):
                    self.assertNotIn(gone, said + self.summary)
                note = next(line for line in said.splitlines() if line.startswith("::error title=1"))
                self.assertTrue(note.startswith(f"::error title=1, {title}::What ./try check says of the round:%0A"), note)
                self.assertEqual([line for line in note.split("::", 2)[2].split("%0A") if line in words], words, note)
                self.assertIn(f"./try ended with 1, {title}::What ./try check says of the round:\n```\n", self.summary)
                for line in words:
                    self.assertIn(f"\n{line}\n", self.summary)
                self.assertTrue(self.summary.endswith("```\n"), self.summary)

    def test_a_long_look_plays_our_half_alone_also_on_the_slow_processor(self):
        ours, slow = 'cp -R "$4" "$3"; as_of "$3" "$tree"', "AMD EPYC 7763 64-Core Processor"
        step, code, said = self.job(ours, True, processor=slow, ask="5")
        self.assertEqual((step, code), ("No key in what is given out", 0), said)
        self.assertIn("asked for: ours --yes --ask 5\n", said)
        self.assertIn("title=0, our half ran", said)
        self.assertRegex(said, "\nall: rounds 1, judged crashes 1: went on 1, ")
        # That recorded round was asked for some seconds only, and for this it is not enough.
        step, code, said = self.job(ours, True, processor=slow, ask="600")
        self.assertEqual((step, code), ("How long the first caller was answered", 2), said)
        self.assertRegex(said, r"\| asked for [0-9.]+ s only: CARRIED ON (?s:.*)\nall: rounds 1, judged crashes 0: went on 0, lost 0, ")
        self.assertEqual(self.job("", True, ask="5")[:2], ("./try check", 1))
        self.assertEqual(self.job(f"{ours}; exit 1", True, ask="5")[:2], ("./try --yes", 1))

    def test_a_long_look_says_which_computer_did_not_play(self):
        """The steps after the first are for a round, and without one none of them runs."""
        text = (HERE.parent.parent / ".github/workflows/try.yml").read_text()
        for name, when in (("./try --yes", "env.HALVES != ''"), ("How long the first caller was answered", "always() && env.ASK != '' && env.HALVES != ''"),
                           ("No key in what is given out", "always() && env.HALVES != ''")):
            self.assertRegex(text, rf"- name: {re.escape(name)}\n(        id: \w+\n)?        if: {re.escape(when)}\n")
        said = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", self.step("This computer") + 'cat "$GITHUB_ENV"'], capture_output=True, text=True,
                              cwd=HERE.parent.parent, env={**os.environ, "GITHUB_STEP_SUMMARY": "/dev/null", "GITHUB_ENV": self.planted("env", ""), "RUNNER_TEMP": "/t", "ASK": "600",
                                                           "SEEN": self.planted("proc/cpuinfo", "model name\t: Intel(R) Xeon(R) 6975P-C\nflags\t\t: fpu vmx\n")[:-len("/proc/cpuinfo")]})
        self.assertEqual(said.returncode, 0, said.stderr)
        self.assertIn("::notice title=not played::", said.stdout)
        self.assertIn("\nHALVES=\n", said.stdout)

    def planted(self, name, text):
        folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_text(text)
        return str(folder / name)

    def test_every_class_but_the_real_round_runs_for_each_change(self):
        """A round takes minutes and has a workflow of its own."""
        line = re.search(r"tests/qemu/test_try\.py ([A-Z][A-Za-z ]+)", (HERE.parent.parent / ".github/workflows/ci.yml").read_text())
        here = re.findall(r"(?m)^class (\w+)\(unittest", pathlib.Path(__file__).read_text(encoding="utf-8"))
        self.assertEqual(sorted(line[1].split()), sorted(set(here) - {"Round"}))

    def test_no_key_of_a_server_is_given_out(self):
        whole = 'cp -R "$2" "$1"; as_of "$1" "$tree"; ssh-keygen -q -t ed25519 -N "" -f "$AYW_STATE/key"; mkdir "$AYW_STATE/aywt88-1"; ' \
                'ssh-keygen -q -t ed25519 -N "" -f "$AYW_STATE/aywt88-1/ssh_host_ed25519_key"; '
        step, code, said = self.job(whole)
        self.assertEqual((step, code, said.count("\nno line of these keys is in this folder")), ("No key in what is given out", 0, 2), said)
        for key in ("key", "aywt88-1/ssh_host_ed25519_key"):
            step, code, said = self.job(whole + f'cat "$AYW_STATE/{key}" > "$1.log"')
            self.assertEqual((step, code), ("No key in what is given out", 1), said)

    def test_no_other_end_than_0_is_green(self):
        for code in (1, 2, 3, 130):
            step, got, said = self.job(f'cp -R "$2" "$1"; as_of "$1" "$tree"; exit {code}')
            self.assertEqual((step, got), ("./try --yes", code), said)
            self.assertIn(f"title={code}", said)


class Network(unittest.TestCase):
    """This computer has the addresses that ./try would take, as with a router or a VPN that has them."""
    card = "ayw-other"

    def setUp(self):
        self.state = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state)
        subprocess.run(["ip", "link", "add", self.card, "type", "dummy"], check=True)
        self.addCleanup(subprocess.run, ["ip", "link", "delete", self.card], check=True)
        subprocess.run(["ip", "link", "set", self.card, "up"], check=True)

    def picked(self):
        program = ("import importlib, sys; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1])\n"
                   "print(importlib.import_module('try').Server.pick().network)")
        environment = {**os.environ, "AYW_STATE": str(self.state / "new")}
        environment.pop("AYW_NET", None)
        environment.pop("AYW_RANGE", None)
        run = subprocess.run(["python3", "-I", "-c", program, str(HERE)], env=environment, capture_output=True, text=True)
        return run.stdout.strip() + run.stderr.strip()[-200:]

    def test_the_next_number_that_no_other_server_has_is_taken(self):
        self.assertEqual(self.picked(), "88")
        # A server of somebody else who works with these scripts: its bridge has their mark.
        subprocess.run(["ip", "link", "set", self.card, "alias", "as-you-were"], check=True)
        subprocess.run(["ip", "address", "add", "198.18.88.1/24", "dev", self.card], check=True)
        self.assertEqual(self.picked(), "89")
        # One that was made here by hand, and one of an earlier ./try.
        for number in ("89", "91"):
            (self.state / "new" / f"aywt{number}-1").mkdir(parents=True)
        self.assertEqual(self.picked(), "90")
        (self.state / "new" / "aywt91-1" / "made-by-try").touch()
        self.assertEqual(self.picked(), "91")

    def test_a_program_that_uses_the_whole_range_stops_it(self):
        # The way to everything is no reason, also when a VPN has cut it into halves.
        subprocess.run(["ip", "route", "add", "128.0.0.0/1", "dev", self.card, "table", "77"], check=True)
        self.assertEqual(self.picked(), "88")
        for words in (["address", "add", "198.18.0.1/30"], ["route", "add", "198.18.0.0/16"], ["route", "add", "198.19.7.0/24", "table", "77"]):
            subprocess.run(["ip", *words[:3], "dev", self.card, *words[3:]], check=True)
            self.assertIn("somebody else uses 198.18.0.0/15" if words[2] != "198.18.0.0/16" else "198.18.0.0/16 is reached through", self.picked())
            subprocess.run(["ip", words[0], "delete", words[2], "dev", self.card, *words[3:]], check=True)
        self.assertEqual(self.picked(), "88")

    def test_names_with_made_up_addresses_are_noticed(self):
        def none():
            raise OSError("no internet")
        self.assertTrue(try_py.made_up(lambda: "198.18.3.7"))
        self.assertFalse(try_py.made_up(lambda: "140.82.121.3"))
        self.assertFalse(try_py.made_up(none))

    def test_server_sh_does_not_take_addresses_that_are_in_use(self):
        subprocess.run(["ip", "address", "add", f"192.168.{NET}.1/24", "dev", self.card], check=True)
        environment = {**os.environ, "AYW_STATE": str(self.state / "new"), "AYW_NET": NET}
        run = subprocess.run(["bash", HERE / "server.sh", "up", "1", "--virtax", "none"], env=environment, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True)
        made = os.path.exists(f"/sys/class/net/ayw{NET}")
        subprocess.run(["bash", HERE / "server.sh", "forget", "1"], env=environment)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(f"{self.card} has the address 192.168.{NET}.1/24", run.stderr)
        self.assertFalse(made, "a bridge with the same addresses was made")


class Follow(unittest.TestCase):
    """What try does around the scripts, with small ones in their place."""

    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)

    def test_a_full_disk_ends_it_and_is_named(self):
        full = self.folder / "full"
        full.mkdir()
        subprocess.run(["mount", "-t", "tmpfs", "-o", "size=16k", "none", full], check=True)
        self.addCleanup(subprocess.run, ["umount", full], check=True)
        program = ("import importlib, sys; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1]); t = importlib.import_module('try')\n"
                   "s = t.Screen(); s.begin('a test', '')\n"
                   "print(t.follow(['bash', '-c', sys.argv[3]], sys.argv[2] + '/log', s, lambda line: None, lambda: '')[1])")
        script = (f"trap 'echo cleaned; touch {self.folder}/cleaned; exit 1' INT\n"
                  "for i in {1..2000}; do echo a line of the log, number $i; done; sleep 60 & wait")
        run = subprocess.run(["timeout", "20", "python3", "-I", "-c", program, str(HERE), str(full), script], capture_output=True, text=True)
        self.assertIn("The disk is full", run.stdout, f"code {run.returncode} {run.stderr}")
        self.assertTrue((self.folder / "cleaned").exists(), "the script could not clean up")

    def test_what_takes_too_long_is_ended_and_may_clean_up(self):
        log, screen, began = self.folder / "log", try_py.Screen(io.StringIO()), time.monotonic()
        script = "trap 'echo cleaned up; exit 5' INT; echo runs; sleep 60 & wait"
        screen.begin("a part", "0:01")
        late = lambda: "It gave up" if time.monotonic() - began > 1.5 else None  # noqa: E731
        code, stopped = try_py.follow(["bash", "-c", script], log, screen, lambda line: None, lambda: "", late)
        self.assertEqual((code, stopped, log.read_text()), (5, "It gave up", "runs\ncleaned up\n"))
        self.assertLess(time.monotonic() - began, 10)

    def test_a_step_that_never_ends_is_named_with_the_kind_of_computer(self):
        """The round is a script here that says it starts a machine, and then nothing any more."""
        script, state = self.folder / "round.sh", self.folder / "state"
        script.write_text("trap 'echo cleaned up; exit 2' INT\necho server 1: it is up\nsleep 60 & wait\n")
        state.mkdir()
        server, said = try_py.Server(NET), io.StringIO()
        for thing, name, value in ((try_py, "ROUND", script), (try_py, "STATE", state), (try_py, "LONGEST", 2), (server, "folder", state / "a"),
                                   (server, "there", lambda: (set(), "")), (server, "held", lambda *words: {"args": [*map(str, words)]})):
            self.addCleanup(setattr, thing, name, getattr(thing, name))
            setattr(thing, name, value)
        server.sign = server.folder / "made-by-try"
        with contextlib.redirect_stdout(said):
            screen = try_py.Screen(said)
            self.addCleanup(setattr, try_py, "Screen", try_py.Screen)
            try_py.Screen = lambda: screen
            self.assertEqual(try_py.half(1024, server), (2, None))
        self.assertIn("It gave up: 'starting a virtax machine on it' was not through after", said.getvalue())
        self.assertIn(f"This computer: {doctor.kind()[0]}", said.getvalue())

    def test_a_long_look_is_only_for_our_build_and_gets_its_time(self):
        """The step in which the first caller asks may take so much longer, and no other one."""
        script, screen = self.folder / "round.sh", try_py.Screen
        script.write_text("trap 'echo cleaned up; exit 2' INT\necho round: a new connection is answered\nsleep 60 & wait\n")
        for build, seconds, least, step in (("release", 3, 4.5, "the first caller goes on asking"), (None, 0, 1.5, "waiting for word on the old connection")):
            state = pathlib.Path(tempfile.mkdtemp(dir=self.folder))
            server, said = try_py.Server(NET), io.StringIO()
            shown = screen(said)
            for thing, name, value in ((try_py, "ROUND", script), (try_py, "STATE", state), (try_py, "LONGEST", 2), (server, "folder", state / "a"),
                                       (try_py, "Screen", lambda shown=shown: shown), (server, "there", lambda: (set(), "")), (server, "held", lambda *words: {"args": [*map(str, words)]})):
                self.addCleanup(setattr, thing, name, getattr(thing, name))
                setattr(thing, name, value)
            server.sign, began = server.folder / "made-by-try", time.monotonic()
            with self.subTest(build), contextlib.redirect_stdout(said):
                self.assertEqual(try_py.half(1024, server, build=build, ask=3), (2, None))
                self.assertGreater(time.monotonic() - began, least)
                self.assertEqual(server.environment["AYW_ASK_SECONDS"], str(seconds))
                self.assertIn(f"It gave up: '{step}' was not through after", said.getvalue())
                self.assertEqual("(for 3 s)" in said.getvalue(), bool(build), said.getvalue())

    def test_a_machine_that_did_not_come_up_in_time_is_told_with_what_the_other_half_needed(self):
        script, state, alone = self.folder / "round.sh", self.folder / "state", self.folder / "alone"
        for folder in (state, alone):
            folder.mkdir()
        (alone / "meta.json").write_text('{"up_seconds": 41.52}')
        (alone / "start.jsonl").write_text('{"ns": 1000000000, "asked": {"q": 1}}\n{"ns": 8100000000, "end": "answered"}\n')
        server = try_py.Server(NET)
        for thing, name, value in ((try_py, "ROUND", script), (try_py, "STATE", None), (server, "folder", state / "a"),
                                   (server, "there", lambda: (set(), "")), (server, "held", lambda *words: {"args": [*map(str, words)]})):
            self.addCleanup(setattr, thing, name, getattr(thing, name))
            setattr(thing, name, value)
        server.sign = server.folder / "made-by-try"
        needed = "On this computer the machine of virtax alone ran after 42 s, and its program answered 7 s later."
        for why, told in (("the machine was not up after 900 seconds", True), ("the machine runs, but its program gave no answer within 900 seconds", True),
                          ("virtax did not make the network, the machine or the port", False)):
            script.write_text(f"echo 'INCOMPLETE ours-1: the round broke off: {why}'\nexit 2\n")
            for of in (alone, None):
                # A round is named by the second in which it begins, so each of these has a folder of its own.
                try_py.STATE = pathlib.Path(tempfile.mkdtemp(dir=self.folder))
                with self.subTest(why, of=of), contextlib.redirect_stdout(io.StringIO()) as said:
                    self.assertEqual(try_py.half(1024, server, build="release", alone=of), (2, None))
                    self.assertIn(why, said.getvalue())
                    self.assertEqual(needed in said.getvalue(), told and bool(of), said.getvalue())

    def test_the_kind_of_a_computer(self):
        text = "processor\t: 0\nmodel name\t: AMD EPYC 7763 64-Core Processor\nflags\t\t: fpu {}svm\n"
        self.assertEqual(doctor.kind(text.format("hypervisor ")), ("AMD EPYC 7763 64-Core Processor", True))
        self.assertEqual(doctor.kind(text.format("")), ("AMD EPYC 7763 64-Core Processor", False))
        self.assertEqual(doctor.kind("nothing"), ("a processor without a name", False))

    def test_it_looks_before_it_says_that_the_server_is_down(self):
        server = try_py.Server(NET)
        self.assertEqual(server.left(), [])
        for name, kind in ((f"aywt{NET}", "bridge"), (server.name, "dummy")):
            subprocess.run(["ip", "link", "add", name, "type", kind], check=True)
            self.addCleanup(subprocess.run, ["ip", "link", "delete", name], check=True)
        # A program with the words by which a server of ours is known, and one with the same name from another folder.
        runs = [subprocess.Popen(["python3", "-I", "-c", "import time; time.sleep(30)", "-name", server.name, *more])
                for more in ([], ["-pidfile", str(server.folder / "qemu.pid")])]
        for run in runs:
            self.addCleanup(run.wait)
            self.addCleanup(run.kill)
        self.assertEqual(server.left(), [f"its process {runs[1].pid}"], "somebody else's was taken for ours")
        for name, mark in ((f"aywt{NET}", "as-you-were"), (server.name, f"as-you-were {server.folder}")):
            subprocess.run(["ip", "link", "set", name, "alias", mark], check=True)
        self.assertEqual(server.left(), [f"its cable {server.name}", f"its bridge aywt{NET}", f"its process {runs[1].pid}"])

    def test_cleaning_up_has_an_end(self):
        program = ("import importlib, sys, time; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1]); t = importlib.import_module('try')\n"
                   "t.CLEANING = 2; s = t.Screen(); s.begin('a test', ''); began = time.monotonic()\n"
                   "print(t.follow(['bash', '-c', sys.argv[3]], sys.argv[2], s, lambda line: None, lambda: ''))")
        # One that says something all the time, one that says nothing any more, and one that leaves something with its output open.
        for number, script in enumerate(("trap '' INT; while :; do echo still here; sleep 0.01; done", "trap '' INT; exec > /dev/null 2>&1; sleep 25",
                                         "trap 'exit 1' INT; setsid sleep 25 & echo $!; wait")):
            run = subprocess.Popen(["python3", "-I", "-c", program, str(HERE), str(self.folder / f"log{number}"), script], stdout=subprocess.PIPE, text=True)
            time.sleep(1.5)
            run.send_signal(signal.SIGINT)
            try:
                self.assertIn("'Ctrl+C')", run.communicate(timeout=12)[0])
            except subprocess.TimeoutExpired:
                run.kill()
                self.fail(f"it still waits after 12 s: {script}")
            finally:
                for left in (self.folder / f"log{number}").read_text().split():
                    if left.isdigit():
                        os.kill(int(left), signal.SIGKILL)

    def test_what_a_script_leaves_behind_ends_with_it_and_a_server_does_not(self):
        """The first two are in the background, and one of them does not want to end. The third has a session of its own."""
        script = ("sleep 60 > /dev/null 2>&1 & echo $!; (trap '' TERM INT; exec sleep 60) > /dev/null 2>&1 & echo $!; "
                  "setsid sleep 60 > /dev/null 2>&1 & echo $!; sleep 0.3; exit 7")
        log, screen = self.folder / "log", try_py.Screen(io.StringIO())
        screen.begin("a part", "0:01")
        code, stopped = try_py.follow(["bash", "-c", script], log, screen, lambda line: None, lambda: "")
        left = [pathlib.Path(f"/proc/{process}/cmdline") for process in log.read_text().split()]
        there = [x.exists() and x.read_text() == "sleep\x0060\x00" for x in left]
        for process, runs in zip(left, there):
            if runs:
                os.kill(int(process.parent.name), signal.SIGKILL)
        self.assertEqual((code, stopped, there), (7, None, [False, False, True]))

    def test_ctrl_c_while_the_screen_is_drawn(self):
        with tempfile.TemporaryDirectory() as folder:
            log, pressed = pathlib.Path(folder) / "log", []

            def detail():
                if log.read_text() and not pressed:
                    pressed.append(True)
                    raise KeyboardInterrupt
                return ""

            command = ["bash", "-c", "trap 'sleep 0.5; echo cleaned up; exit 5' INT; echo runs; sleep 20 & wait"]
            with open(os.devnull, "w") as nowhere:
                screen = try_py.Screen(nowhere)
                screen.begin("a part", "0:01")
                code, stopped = try_py.follow(command, log, screen, lambda line: None, detail)
            self.assertEqual((code, stopped, log.read_text()), (5, "Ctrl+C", "runs\ncleaned up\n"))


    def test_no_name_is_used_twice(self):
        """What stands below `if __name__` runs only when ./try is called. A name that it sets is gone for the functions, and the
        tests here, which load the file, would not see that."""
        parts = ast.parse(pathlib.Path(try_py.__file__).read_text(encoding="utf-8")).body
        made = {part.name for part in parts if isinstance(part, (ast.FunctionDef, ast.ClassDef))}
        rest = ast.Module([part for part in parts if not isinstance(part, (ast.FunctionDef, ast.ClassDef))], [])
        written = {name.id for name in ast.walk(rest) if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Store)}
        self.assertGreater(min(len(made), len(written)), 10)
        self.assertEqual(made & written, set())


class Growing(unittest.TestCase):
    """What a step that loads or writes says while it runs. The files are real, only the times are shorter."""

    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        for thing, name, value in ((try_py, "CACHE", self.folder), (try_py.Growing, "LONG", 2), (try_py.Growing, "STILL", 2)):
            self.addCleanup(setattr, thing, name, getattr(thing, name))
            setattr(thing, name, value)
        self.said = []

    def watch(self, step, line, path, each):
        """For three seconds so many bytes are written every tenth of a second. Gives back what the moving line says last."""
        growing = try_py.Growing(step, line, self)
        file = self.folder / path
        file.parent.mkdir(exist_ok=True)
        with open(file, "wb", buffering=0) as out:
            out.write(bytes(5_000_000))
            for _ in range(30):
                out.write(bytes(each))
                moving = growing.said()
                time.sleep(0.1)
        return moving

    def say(self, line):
        self.said.append(line)

    def test_a_slow_line_is_said_while_it_is_slow_and_once(self):
        name = (HERE / "packages.txt").read_text().splitlines()[-1].split("/")[-1]
        moving = self.watch("packages", "image: downloading 47 packages of Ubuntu, 259 MB", f"packages/{name}.part", 4096)
        self.assertEqual(moving, "5 MB of 259 MB are here")
        self.assertEqual(len(self.said), 1, self.said)
        self.assertRegex(self.said[0], r"only [34]\d kB came in each second for 2 s, from all addresses together")
        self.assertIn("the next start goes on from there", self.said[0])

    def test_a_fast_one_is_not(self):
        moving = self.watch("ubuntu", "image: downloading ubuntu-24.04-server-cloudimg-amd64.img, 608 MB", "ubuntu-24.04-0.img.part", 1_000_000)
        self.assertEqual((moving, self.said), ("35 MB of 608 MB are here", []))

    def test_a_disk_on_which_nothing_is_written(self):
        moving = self.watch("disk", "image: making the disk", "making.x/disk.qcow2", 0)
        self.assertEqual((moving, len(self.said)), ("0.01 GB written so far", 1), self.said)
        self.assertRegex(self.said[0], "nothing was written to the disk for 2 s")

    def test_the_lines_that_begin_a_step_are_those_of_image_sh(self):
        text = (HERE / "image.sh").read_text(encoding="utf-8")
        said = [f"image: {x}" for x in re.findall(r"""say ["'](.*)["']""", text)]
        said = [x.replace('$(wc -l <<< "$list")', "47").replace("$what", "packages") for x in said]
        for step in try_py.STEPS:
            if step[2] and step[2].startswith("image: "):
                self.assertEqual(sum(bool(re.match(step[2], x)) for x in said), 1, f"{step[0]}: {step[2]}")


class Shown(unittest.TestCase):
    """./try --step, the report of a round, and the recording of a run."""

    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)

    def test_a_part_begins_only_with_enter(self):
        program = """
import importlib, sys
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
t = importlib.import_module("try")
screen = t.Screen()
screen.begin("a part", "0:01")
steps = t.Steps(True, screen)
part = "echo 'round: next: part {0}'; read -r _ <&$AYW_STEP; echo 'part {0} runs'; sleep 0.3; "
held = steps.give({"env": {"PATH": "/usr/bin:/bin"}, "pass_fds": []})
code, stopped = t.follow(["bash", "-ec", part.format(1) + part.format(2)], sys.argv[2], screen,
                         lambda line: steps.says(line) or screen.say(line), lambda: steps.go_on() or "", **held)
print("ended with", code, stopped)
"""
        pid, terminal = pty.fork()
        if pid == 0:
            os.execvp("python3", ["python3", "-I", "-c", program, str(HERE), str(self.folder / "log")])
        said = b""

        def until(word, seconds):
            nonlocal said
            end = time.monotonic() + seconds
            while word not in said and time.monotonic() < end:
                if select.select([terminal], [], [], 0.1)[0]:
                    try:
                        said += os.read(terminal, 4096)
                    except OSError:
                        break
            return word in said

        self.assertTrue(until(b"next         part 1.", 10), said)
        self.assertFalse(until(b"part 1 runs", 1), "it did not wait")
        os.write(terminal, b"\n\n")  # pressed twice: the second one must not count for the next part
        self.assertTrue(until(b"next         part 2.", 5), said)
        self.assertFalse(until(b"part 2 runs", 1), "it did not wait for the second part")
        os.write(terminal, b"\n")
        self.assertTrue(until(b"ended with 0 None", 5), said)
        os.waitpid(pid, 0)

    def test_step_without_a_terminal_is_refused(self):
        run = subprocess.run([TRY, "--step"], env={**os.environ, "AYW_STATE": str(self.folder / "state")}, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 2)
        self.assertIn("start it in a terminal", run.stderr)
        self.assertFalse((self.folder / "state").exists(), "it began all the same")

    def test_the_report_names_what_ran_and_how_to_count_it_again(self):
        shutil.copytree(HERE.parent.parent / "results/plain-1", self.folder / "round")
        try_py.report(self.folder / "round", ["CONTROL as it was said"], self.folder / "no-disk")
        text = (self.folder / "round/report.txt").read_text()
        for part in ("tree ", "virtax         vx 0.1.18", "Linux 7.0", "CONTROL as it was said", "  caller.jsonl", f"./try check {self.folder / 'round'}"):
            self.assertIn(part, text)
        self.assertEqual(subprocess.run([TRY, "check", self.folder / "round"], capture_output=True).returncode, 0)

    def test_a_recording_has_all_that_was_said(self):
        cast = self.folder / "try.cast"
        run = subprocess.run(["bash", "-c", "set -o pipefail; (echo one; sleep 1; echo two; exit 3) | python3 \"$0\" \"$1\"", str(HERE / "record.py"), str(cast)],
                             capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout), (3, "one\ntwo\n"), run.stderr)
        head, first, second = map(json.loads, cast.read_text().splitlines())
        self.assertEqual((head["version"], first[1:], second[1:]), (2, ["o", "one\r\n"], ["o", "two\r\n"]))
        self.assertGreater(second[0] - first[0], 0.5)


class Halves(unittest.TestCase):
    """Which halves ./try makes, and what it says when it cannot make the one with our build."""

    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        (self.folder / "manifest.json").touch()
        self.asked, self.played = [], []
        # What would be made is only written down here: whether it can be made is for ./try itself to show.
        for thing, name, value in ((try_py, "prepare", lambda yes, memory, numbers: print("(prepared)") or self.asked.append(numbers) or []),
                                   (try_py, "rounds", lambda *words: self.played.append(words[-1]) or 0), (try_py.os, "getuid", lambda: 0), (try_py, "BUILD", self.folder / "none")):
            self.addCleanup(setattr, thing, name, getattr(thing, name))
            setattr(thing, name, value)

    def start(self, *words, intel=False, virtual=False, processor="a planted one"):
        """Its exit code, which servers it wanted, and what it said before and after these were prepared."""
        place, said = self.folder / "proc/cpuinfo", io.StringIO()
        place.parent.mkdir(exist_ok=True)
        place.write_text(f"processor\t: 0\nmodel name\t: {processor}\nflags\t\t: fpu {'vmx' if intel else 'svm'} constant_tsc nonstop_tsc xsave{' hypervisor' if virtual else ''}\n")
        os.environ["SEEN"] = str(self.folder)  # processor.sh looks in there
        self.asked.clear()
        try:
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
                code = try_py.main(list(words))
        except SystemExit as end:
            code = end.code
        finally:
            del os.environ["SEEN"]
        before, mark, after = said.getvalue().partition("(prepared)\n")
        return code, *self.asked, before, *([after] if mark else [])

    def test_both_when_there_is_a_build(self):
        build = "--build", str(self.folder)
        self.assertEqual(self.start(*build), (0, (1, 2), "", ""))
        self.assertEqual(self.start("plain", *build), (0, (1,), "", ""))
        self.assertEqual(self.start("ours", *build), (0, (2,), "", ""))

    def test_how_long_the_first_caller_asks(self):
        build = "--build", str(self.folder)
        self.assertEqual(self.start("ours", "--ask", "600", *build), (0, (2,), "", ""))
        self.assertEqual(self.start(*build, "--ask", "3600"), (0, (1, 2), "", ""))
        self.assertEqual(self.start(*build), (0, (1, 2), "", ""))
        self.assertEqual(self.played, [600, 3600, 0])
        for words in (("ours", "--ask"), ("ours", "--ask", "0"), ("ours", "--ask", "3601"), ("ours", "--ask", "10m"), ("plain", "--ask", "600")):
            self.assertEqual((self.start(*words, *build)[0], len(self.played)), (2, 3), words)

    def test_a_virtual_computer_is_named_after_what_is_looked_at_and_before_a_server_is_made(self):
        """So it stands there once, also when ./try starts itself anew after the repair, and is not what a reader sees before all else."""
        build = "--build", str(self.folder)
        for words, numbers in ((build, (1, 2)), (("ours", *build), (2,))):
            code, made, before, after = self.start(*words, virtual=True)
            self.assertEqual((code, made, before), (0, numbers, ""))
            self.assertRegex(after, r"^This computer is a virtual one itself \(a planted one\)\. ")
            # Where it was seen, and where it was looked for and not seen. How often is in docs/LIMITS.md, which changes with the next run.
            self.assertRegex(after, r"GitHub's public computers, .* two to three times as long .* AMD EPYC 7763 it was mostly not in time.* On boxd machines it was in time in each of our practice starts")
            self.assertRegex(after, r"docs/LIMITS\.md.* \./try plain runs the half with virtax alone\.$")
        self.assertEqual(self.start("plain", *build, virtual=True), (0, (1,), "", ""))

    def test_the_processor_on_which_our_build_is_mostly_too_slow_is_named_first(self):
        """And what was asked for is made all the same."""
        build, slow = ("--build", str(self.folder)), {"processor": "AMD EPYC 7763 64-Core Processor"}
        for words, numbers in ((build, (1, 2)), (("ours", *build), (2,))):
            code, made, before, after = self.start(*words, virtual=True, **slow)
            self.assertEqual((code, made, after), (0, numbers, ""))
            self.assertRegex(before, r"^\./try plain is the one for this computer\. It is a virtual one with an AMD EPYC 7763, .* mostly not in time")
            # Started anew by itself after the repair, it has said so already.
            os.environ["AYW_JOINED"] = "1"
            try:
                self.assertEqual(self.start(*words, virtual=True, **slow), (0, numbers, "", ""))
            finally:
                del os.environ["AYW_JOINED"]
            # A real server with this processor is not slow.
            self.assertEqual(self.start(*words, **slow), (0, numbers, "", ""))
        self.assertEqual(self.start("plain", *build, virtual=True, **slow), (0, (1,), "", ""))

    def test_none_is_published_yet(self):
        code, numbers, before, after = self.start()
        self.assertEqual((code, numbers), (0, (1,)))
        # At the beginning too, for whoever waits minutes for a half that does not come.
        self.assertRegex(before, r"^Only the half with virtax alone runs now\. .* not published yet.*tests/qemu/release\.sh.*\./try --build <folder>")
        self.assertRegex(after, r"^This was the control alone: our build, on which a machine goes on, is not published yet\.$")
        # Started anew by itself after the repair, it has said so already.
        os.environ["AYW_JOINED"] = "1"
        try:
            self.assertEqual(self.start()[2:], ("", after))
        finally:
            del os.environ["AYW_JOINED"]
        self.assertEqual(self.start("plain"), (0, (1,), "", ""))
        code, said = self.start("ours")
        self.assertEqual(code, 2)
        self.assertIn("our build is not published yet", said)

    def test_both_reasons_when_there_is_no_build_and_none_could_run_here(self):
        """The way to make one would be no help on such a computer."""
        code, numbers, before, after = self.start(intel=True)
        self.assertEqual((code, numbers), (0, (1,)))
        code, ours = self.start("ours", intel=True)
        self.assertEqual(code, 2)
        for said in (before, after, ours):
            self.assertRegex(said, r"only machines on AMD processors are kept.*a planted one\. .*not published yet")
            self.assertNotIn("--build", said)
        self.assertEqual(self.start("plain", intel=True), (0, (1,), "", ""))

    def test_a_processor_on_which_our_build_keeps_no_machine(self):
        build = "--build", str(self.folder)
        code, numbers, *said = self.start(*build, intel=True)
        self.assertEqual((code, numbers, [x.count("only machines on AMD processors are kept") for x in said]), (0, (1,), [1, 1]), said)
        self.assertEqual(self.start("plain", *build, intel=True), (0, (1,), "", ""))
        code, said = self.start("ours", *build, intel=True)
        self.assertEqual(code, 2)
        self.assertRegex(said, r"^\./try ours does not run here: only machines on AMD processors are kept.*a planted one\. \./try plain does")

    def test_the_processor_of_this_computer(self):
        """./try says of it what the installer would say on a server that has it."""
        run = subprocess.run(["bash", str(HERE.parent.parent / "raise/install/processor.sh"), "check"], capture_output=True, text=True)
        self.assertIn(run.returncode, (0, 1), run.stderr)
        self.assertEqual(bool(doctor.not_kept()), run.returncode == 1, run.stdout)

    def test_a_published_build_is_taken_without_a_word(self):
        try_py.BUILD.touch()
        self.assertEqual(self.start(), (0, (1, 2), "", ""))

    def test_a_folder_without_a_build(self):
        self.assertEqual(self.start("--build", str(self.folder / "other"))[0], 2)

    def test_the_lines_that_begin_a_step_are_those_that_are_said(self):
        """Each step of the second half begins with a line of the script that does it. A line that nothing says any more would
        leave the step before it on the screen until the end."""
        said = {"build": ("image.sh", "image: downloading as-you-were-0-x86_64.tar.xz"), "install": ("server.sh", "server 2: installing"),
                "start": ("server.sh", "server 2: starting"), "keep": ("server.sh", "server 2: it is up"),
                "again": ("../../raise/install/install.sh", "Restart this server now"), "second": ("../rounds/next.sh", "03:00:00 the server gets its second Linux ready by itself"),
                "machine": ("../rounds/next.sh", "03:00:00 server 2 is ready and keeps machines"), "talk": ("../rounds/plain.sh", "round: the caller is connected"),
                "crash": ("../rounds/plain.sh", "round: planted crash"), "old": ("../rounds/plain.sh", "round: a new connection"),
                "end": ("../rounds/plain.sh", "round: the old connection")}
        steps = {step[0]: step[2] for step in try_py.OURS if step[0] not in ("look", "ubuntu", "packages", "disk", "virtax")}
        self.assertEqual(steps.keys(), said.keys())
        for key, (file, line) in said.items():
            self.assertRegex(line, f"^(?:{steps[key]})")
            word = re.sub(r"^(image: |server 2: |round: |03:00:00 )", "", line)
            text = (HERE / file).read_text(encoding="utf-8")
            for name, value in (("$name", "as-you-were-0-x86_64.tar.xz"), ("server $n is", "server 2 is"), ("$keeps", "machines"),
                                *((f"${set_to[1]}", set_to[2]) for set_to in re.finditer(r"\b(again)='([^']*)'", text))):
                text = text.replace(name, value)
            self.assertRegex(text, rf"(?m)^[^#\n]*\b(?:say|echo) .*{re.escape(word)}", key)


class Timed(unittest.TestCase):
    """How long ./try says that something takes, before it was done on this computer."""

    def setUp(self):
        self.times = try_py.Times(pathlib.Path("/no/such/file"))

    def test_each_step_has_a_time_and_the_run_that_it_is_from(self):
        run = json.loads(try_py.ELSEWHERE.read_text())
        self.assertEqual([*run], ["computer", "day", "virtax", "our build", "tree", "seconds"])
        steps = {try_py.timed(part[0], build) for build, plan in ((None, try_py.STEPS), ("release", try_py.OURS)) for part in plan}
        # That run had our build in a folder, so nothing says how long it takes to load it.
        self.assertEqual((steps - run["seconds"].keys(), run["seconds"].keys() - steps), ({"ours-build"}, {"repair"}))
        self.assertEqual(self.times.said("end"), f"{try_py.minutes(run['seconds']['end'])} on a boxd machine")
        self.assertEqual(self.times.said("ours-build"), "not timed yet")

    def test_the_help_for_another_computer_names_the_run_that_the_times_are_from(self):
        run = json.loads(try_py.ELSEWHERE.read_text())
        text = (HERE / "elsewhere.txt").read_text()
        year, month, day = map(int, run["day"].split("-"))
        self.assertIn("a boxd machine", run["computer"])
        self.assertTrue({"end", "ours-end"} <= run["seconds"].keys())
        self.assertIn(f"Both halves ran on a boxd machine on {day} {calendar.month_name[month]} {year}, the second one with our build "
                      f"{run['our build'].removeprefix('commit ')[:12]}.", text)

    def test_each_half_is_told_how_long_it_takes_by_itself(self):
        def said(there, build=None, after=None, second=False, ask=0):
            return try_py.heading(there, build, self.times, after, second, ask)

        nothing, virtax = set(), {"base", "virtax"}
        alone, ours = f"A server with virtax v{try_py.VIRTAX} as its makers publish it is going to crash. ", f"A server with our build of virtax v{try_py.VIRTAX} is going to crash. "
        once = "It loads 1 GB, and only this once: the next time it takes about"
        # The run that the times are from took 4:47 and 3:28.
        self.assertEqual(said(nothing, after="folder"), f"{alone}This half takes about 5 min. {once} 2 min. The other half, with our build, comes after it and takes about 3.5 min.")
        self.assertEqual(said(virtax, "folder", second=True), f"{ours}This half takes about 3.5 min.")
        self.assertEqual(said(nothing), f"{alone}This takes about 5 min. {once} 2 min.")
        self.assertEqual(said(nothing, "folder"), f"{ours}This takes about 5.5 min. {once} 3.5 min.")
        self.assertEqual(said({*virtax, "installed"}), f"{alone}This takes about 2 min.")
        # The published build is loaded once too.
        self.assertEqual(said(nothing, "release"), f"{ours}This takes about 5.5 min and the time to load our build. {once} 3.5 min.")
        # Ten minutes for the first caller of our build are nine more of that half alone: its processors are asked for a minute in any case.
        self.assertEqual(said(nothing, after="folder", ask=600), f"{alone}This half takes about 5 min. {once} 2 min. The other half, with our build, comes after it and takes about 12.5 min.")
        self.assertEqual(said(virtax, "folder", second=True, ask=600), f"{ours}This half takes about 12.5 min.")
        self.assertEqual(said(virtax, "folder", second=True, ask=30), said(virtax, "folder", second=True))
        # Nobody knows yet how long the published build takes to load, and that is said. After one start it is known.
        self.assertEqual(said(virtax, "release", second=True), f"{ours}This half takes about 3.5 min and the time to load our build.")
        self.times.here["ours-build"] = 40
        self.assertEqual(said(virtax, "release", second=True), f"{ours}This half takes about 4 min.")
        del self.times.there["ours-again"]
        self.assertEqual(said(virtax, "release", second=True), f"{ours}This half takes some minutes.")

    def test_only_the_half_that_is_followed_speaks_of_the_other(self):
        asked = []

        def half(memory, server, step, build, alone, after, ask):
            asked.append((server.number, build, alone, after))
            return 0, pathlib.Path("/no/such") / server.number

        self.addCleanup(setattr, try_py, "half", try_py.half)
        try_py.half = half
        one, two = try_py.Server(NET), try_py.Server(NET, 2)
        for servers, build in (([one, two], "folder"), ([one], None), ([one], "folder"), ([two], "folder")):
            with contextlib.redirect_stdout(io.StringIO()):
                try_py.rounds(1024, servers, False, build)
        self.assertEqual(asked, [("1", None, None, "folder"), ("2", "folder", pathlib.Path("/no/such/1"), None), ("1", None, None, None), ("1", None, None, None), ("2", "folder", None, None)])


class Cards(unittest.TestCase):
    """What a start makes in the network, tried in a network of its own that ends with the test. In the place of the disks is
    an empty one, and virtax is not there: so the start breaks off after the network, and takes down again what it put up."""

    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        for file in ("server.sh", "common.sh", "free.py", "alive.py"):
            if (HERE / file).exists():
                shutil.copy(HERE / file, self.folder)
        (self.folder / "disk").write_text("empty")
        (self.folder / "disk.sha256").write_text("none")
        (self.folder / "image.sh").write_text(f"[ $1 = base ] && echo {self.folder}/disk\n")
        self.server = f"AYW_STATE={self.folder}/state AYW_NET=251 bash {self.folder}/server.sh"

    def alone(self, script):
        """The lines run in a network that has nothing but a loopback. What they say, and their code."""
        inside = f"mount -t sysfs none /sys\nip link set lo up\ncards() {{ ls /sys/class/net | grep -v '^lo$' | tr '\\n' ' '; }}\n{script}"
        run = subprocess.run(["unshare", "--net", "--mount", "bash", "-c", inside], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        return run.stdout.strip(), run.stderr

    def test_a_start_makes_both_and_takes_both_away(self):
        said, errors = self.alone(f"""
            (while :; do cards; echo; done > {self.folder}/seen) & seen=$!
            {self.server} up 1 || echo it broke off
            kill $seen; cards""")
        self.assertEqual(said, "it broke off", errors)
        self.assertIn("ayw251 ayw251-1", (self.folder / "seen").read_text(), errors)

    def test_a_card_of_somebody_else_stays_whatever_its_name_is(self):
        said, errors = self.alone(f"""
            ip link add ayw-making type dummy; ip link set ayw-making alias theirs
            {self.server} up 1 || true
            {self.server} forget 1 || true
            cards""")
        self.assertEqual(said, "ayw-making", errors)

    def test_a_start_that_was_killed_while_it_made_a_card(self):
        # Before the mark is on it, and after that. The shim kills the script that called it.
        for number, words in enumerate(("*alias*", "*name\\ ayw251", "*alias*ayw251-1", "*name\\ ayw251-1")):
            shim = self.folder / f"shim{number}"
            shim.mkdir()
            (shim / "ip").write_text(f"#!/bin/bash\n[[ $* != {words} ]] || {{ kill -9 $PPID; exit; }}\nexec {shutil.which('ip')} \"$@\"\n")
            (shim / "ip").chmod(0o755)
            look = ("import importlib, sys; sys.path.insert(0, sys.argv[1])\n"
                    "print('left:', '; '.join(importlib.import_module('try').Server(251).left()))")
            said, errors = self.alone(f"""
                PATH={shim}:$PATH {self.server} up 1
                echo "code $?"
                AYW_STATE={self.folder}/state AYW_RANGE=192.168 python3 -I -B -c "{look}" {HERE}
                {self.server} forget 1; echo "forget $?"
                cards""")
            lines = said.splitlines()
            self.assertEqual(lines[0], "code 137", said + errors)
            self.assertRegex(lines[1], "left: .*its network card ayw-[0-9a-f]{10}, half made", words)
            self.assertEqual(lines[2:], ["forget 0"], f"{words}: something is left\n{errors}")

    def test_what_cannot_be_read_is_not_taken_for_gone(self):
        # There is a card of that name, and in the place of its mark is something that does not open as a file.
        look = "import importlib, sys; sys.path.insert(0, sys.argv[1]); print(importlib.import_module('try').Server(251).left())"
        said, errors = self.alone(f"""
            mkdir -m 700 {self.folder}/state {self.folder}/state/ayw251-1
            mount -t tmpfs none /sys; mkdir -p /sys/class/net/ayw251-1/ifalias
            {self.server} forget 1; echo "forget $?"
            ls -d {self.folder}/state/ayw251-1
            AYW_STATE={self.folder}/state AYW_RANGE=192.168 python3 -I -B -c "{look}" {HERE}""")
        self.assertEqual(said.splitlines()[:2], ["forget 1", f"{self.folder}/state/ayw251-1"], errors)
        self.assertIn("whose the network card ayw251-1 is cannot be read", errors)
        self.assertIn("perhaps all of it, because /sys/class/net/ayw251-1/ifalias cannot be read", said, errors)

    def test_a_half_made_card_with_a_strange_mark_stays(self):
        said, errors = self.alone(f"""
            mkdir -m 700 {self.folder}/state {self.folder}/state/ayw251-1
            echo ayw-0123456789 > {self.folder}/state/ayw251-1/half-made
            ip link add ayw-0123456789 type dummy; ip link set ayw-0123456789 alias theirs
            {self.server} forget 1; echo "forget $?"
            cards; ls -d {self.folder}/state/ayw251-1""")
        self.assertEqual(said.splitlines(), ["forget 1", f"ayw-0123456789 {self.folder}/state/ayw251-1"], errors)
        self.assertIn("has a mark that is not ours", errors)


class Alive(unittest.TestCase):
    """Whether a server runs has three answers. These are with a real QEMU, which has no computer in it and needs no KVM."""

    def setUp(self):
        self.state = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state)
        self.folder = self.state / "ayw252-1"
        self.folder.mkdir(mode=0o700)
        (self.folder / "disk.qcow2").touch()
        self.file = self.folder / "qemu.pid"
        subprocess.run(["qemu-system-x86_64", "-name", "ayw252-1", "-machine", "none", "-nodefaults", "-display", "none", "-daemonize",
                        "-pidfile", self.file, "-qmp", f"unix:{self.folder}/qmp,server=on,wait=off"], check=True)
        self.process = int(self.file.read_text())
        self.addCleanup(lambda: self.lives() and os.kill(self.process, signal.SIGKILL))

    def lives(self):
        return os.path.exists(f"/proc/{self.process}")

    def server(self, *words, **more):
        return subprocess.run(["bash", HERE / "server.sh", *words], env={**os.environ, "AYW_STATE": str(self.state), "AYW_NET": "252", **more},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True)

    def test_a_server_that_runs_is_stopped_before_its_disk_goes(self):
        # Whatever an earlier start wrote down or did not get to write down: the file is empty, and there is one of an older version.
        self.file.write_text("")
        (self.folder / "qemu.began").touch()
        run = self.server("forget", "1")
        self.assertEqual((run.returncode, self.lives(), self.folder.exists()), (0, False, False), run.stderr)

    def test_when_it_cannot_be_said_nothing_is_deleted(self):
        shim = self.state / "bin"
        shim.mkdir()
        for name in ("python3", "grep"):
            (shim / name).write_text("#!/bin/sh\nexit 2\n")
            (shim / name).chmod(0o755)
        run = self.server("forget", "1", PATH=f"{shim}:{os.environ['PATH']}")
        self.assertEqual((run.returncode, self.lives(), (self.folder / "disk.qcow2").exists()), (1, True, True), run.stderr)
        self.assertIn("whether it runs cannot be said", run.stderr)

    def test_a_program_with_its_words_and_without_its_file(self):
        os.kill(self.process, signal.SIGKILL)
        other = subprocess.Popen(["python3", "-I", "-c", "import time; time.sleep(30)", "-pidfile", str(self.file)])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        self.file.write_text(str(other.pid))
        run = self.server("forget", "1")
        self.assertEqual((run.returncode, other.poll(), self.folder.exists()), (1, None, True), run.stderr)
        self.assertRegex(run.stderr, f"process {other.pid} was started with .*, and does not have it open")
        # With the number of a program that has nothing to do with it, it is known that the server is gone.
        other.kill()
        other.wait()
        self.file.write_text(str(os.getpid()))
        run = self.server("forget", "1")
        self.assertEqual((run.returncode, self.folder.exists()), (0, False), run.stderr)


class Forget(unittest.TestCase):
    """Which servers it takes away, with folders in the place of servers."""

    def setUp(self):
        self.state = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.state)
        self.folders = [self.state / f"aywt{number}-1" for number in (251, 252)]
        for folder in self.folders:
            folder.mkdir(mode=0o700)
            (folder / "made-by-try").touch()

    def forget(self, *words, **more):
        environment = {**os.environ, "AYW_STATE": str(self.state), **more}
        return subprocess.run([sys.executable, "-I", HERE / "try.py", *(words or ["forget"])], env=environment, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True)

    def test_all_or_none(self):
        with open(self.state / "aywt252-1.session", "w") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            run = self.forget()
        self.assertEqual(run.returncode, 2, run.stdout)
        self.assertIn("aywt252-1 is in use", run.stderr)
        self.assertEqual([x.exists() for x in self.folders], [True, True], "one was taken away before the other was looked at")
        run = self.forget()
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(list(self.state.glob("aywt*-1")), [])

    def test_what_was_installed_is_named_with_the_way_back(self):
        """Only what ./try can have done itself, whatever the note says, and only what is still there."""
        self.assertNotIn("To take that back", self.forget().stdout)
        add = "import importlib, sys; sys.path.insert(0, sys.argv[1]); t = importlib.import_module('try'); r = t.doctor.Report(); r.packages = sys.argv[2:]; t.repaired(r)"
        for packages in (["jq"], ["git"]):  # two starts, and the second one knows of the first
            subprocess.run([sys.executable, "-I", "-B", "-c", add, HERE, *packages], env={**os.environ, "AYW_STATE": str(self.state)}, check=True)
        # A third one cannot write it down: not a byte may be written to a file. What the others wrote is still there.
        full = f"import resource; resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0)); {add}"
        run = subprocess.run([sys.executable, "-I", "-B", "-c", full, HERE, "curl"], env={**os.environ, "AYW_STATE": str(self.state)},
                             capture_output=True, text=True)
        self.assertIn("File too large", run.stderr)
        run = self.forget()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("apt-get remove --auto-remove git jq\n", run.stdout)
        self.assertNotIn("gpasswd", run.stdout)
        (self.state / "repaired.json").write_text(json.dumps([["jq", "linux-base", "x; true"], "somebody-else"]))
        run = self.forget()
        self.assertIn("apt-get remove --auto-remove jq\n", run.stdout)
        self.assertNotIn("somebody-else", run.stdout)

    def test_one_made_by_hand_stays_also_when_it_is_named(self):
        (self.folders[0] / "made-by-try").unlink()
        run = self.forget(AYW_NET="251")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue(self.folders[0].exists(), run.stdout)
        run = self.forget("--yes", AYW_NET="251")
        self.assertEqual(run.returncode, 2, run.stdout)
        self.assertIn("was made with server.sh and not by ./try", run.stderr)

    def test_what_was_not_taken_away_is_not_said_to_be_gone(self):
        shim = self.state / "bin"
        shim.mkdir()
        (shim / "bash").write_text("#!/bin/sh\nkill -9 $$\n")
        (shim / "bash").chmod(0o755)
        run = self.forget(AYW_NET="251", PATH=f"{shim}:{os.environ['PATH']}")
        self.assertEqual(run.returncode, 2, run.stdout)
        self.assertIn(f"Still there: its folder {self.folders[0]}", run.stdout)
        self.assertNotIn("are gone", run.stdout)
        self.assertTrue((self.folders[0] / "made-by-try").exists(), "the next forget would not find it")

    def test_a_folder_that_is_named_in_a_roundabout_way(self):
        run = self.forget(AYW_NET="251", AYW_STATE=f"{self.state.parent}/./{self.state.name}//")
        self.assertEqual((run.returncode, self.folders[0].exists()), (0, False), run.stdout + run.stderr)

    def test_a_round_that_did_not_begin_has_no_result(self):
        # Its folder is there already. 1 would say: plain virtax did not lose what it has to lose.
        program = ("import datetime, importlib, sys; sys.path.insert(0, sys.argv[1]); t = importlib.import_module('try'); s = t.Server(253); s.take()\n"
                   "class Now(datetime.datetime):\n  now = classmethod(lambda c, z: c(2026, 1, 2))\n"
                   "t.datetime = type('d', (), dict(datetime=Now, timezone=datetime.timezone))\n"
                   "(t.STATE / 'try-20260102T000000Z').mkdir(); sys.exit(t.half(512, s)[0])")
        run = subprocess.run([sys.executable, "-I", "-B", "-c", program, HERE], env={**os.environ, "AYW_STATE": str(self.state)},
                             stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("File exists", run.stdout)

    def test_a_start_that_was_refused_makes_no_later_server_ours(self):
        shim = self.state / "bin"
        shim.mkdir()
        for tool in {*doctor.TOOLS, "sh", "bash", "python3", "dirname", "uname", "cat", "sudo"} - {"jq"}:
            if shutil.which(tool):
                (shim / tool).symlink_to(shutil.which(tool))
        run = self.forget("--mem", "512", AYW_NET="253", PATH=str(shim))
        self.assertEqual(run.returncode, 2, run.stdout)
        self.assertIn("jq is not installed", run.stdout)
        # Now somebody makes a server by hand that has the same number.
        by_hand = self.state / "aywt253-1"
        by_hand.mkdir(mode=0o700)
        (by_hand / "disk.qcow2").write_text("theirs")
        self.forget(AYW_NET="253")
        self.assertTrue((by_hand / "disk.qcow2").exists(), "the disk of a server that ./try did not make is gone")

    def test_a_server_that_was_only_half_taken_away_is_still_known(self):
        shim = self.state / "bin"
        shim.mkdir()
        # It breaks off after the first thing that it takes away, and of a whole folder that is the word on who made it.
        (shim / "rm").write_text("#!/bin/sh\nfor last; do :; done\n[ ! -d \"$last\" ] || last=$last/made-by-try\nunlink \"$last\"\nexit 1\n")
        (shim / "rm").chmod(0o755)
        (self.folders[0] / "disk.qcow2").touch()
        (self.folders[0] / "key").touch()
        run = self.forget(AYW_NET="251", PATH=f"{shim}:{os.environ['PATH']}")
        self.assertEqual(run.returncode, 2, run.stdout)
        run = self.forget(AYW_NET="251")
        self.assertEqual((run.returncode, self.folders[0].exists()), (0, False), run.stdout + run.stderr)


class Round(unittest.TestCase):
    """These start the real thing and break it off."""

    def setUp(self):
        self.state = pathlib.Path(tempfile.mkdtemp())
        self.environment = {**os.environ, "AYW_STATE": str(self.state), "AYW_NET": NET}
        self.addCleanup(shutil.rmtree, self.state)

    def test_a_round_that_breaks_off_says_why(self):
        subprocess.run(["ip", "tuntap", "add", "dev", NAME, "mode", "tap"], check=True)
        try:
            run = subprocess.run([TRY], env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True)
            self.assertTrue(os.path.exists(f"/sys/class/net/{NAME}"), "somebody else's cable was taken away")
        finally:
            subprocess.run(["ip", "link", "delete", NAME], check=True)
        self.assertEqual(run.returncode, 2, run.stdout)
        self.assertIn("belongs to somebody else", run.stdout)
        self.assertIn("the round broke off: the server was not made, or virtax did not start on it", run.stdout)
        self.assertNotIn("it never ran", run.stdout)

    def processes(self):
        run = subprocess.run(["pgrep", "-f", f"^qemu-system.* -name {NAME} "], capture_output=True, text=True)
        self.assertIn(run.returncode, (0, 1), run.stderr)
        return run.stdout.split()

    def nothing_runs_on(self, run):
        """However the test ended. All that ./try started has the folder of this test in its command line."""
        if run.poll() is None:
            run.send_signal(signal.SIGINT)
            try:
                run.wait(60)
            except subprocess.TimeoutExpired:
                run.kill()
                run.wait()
        for sign in (signal.SIGTERM, signal.SIGKILL):
            for number in range(100):
                left = [int(x) for x in subprocess.run(["pgrep", "-f", str(self.state)], capture_output=True, text=True).stdout.split()]
                if not left:
                    break
                for pid in left if number == 0 else ():
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(pid, sign)
                time.sleep(0.2)
        forget = subprocess.run([TRY, "forget"], env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual((forget.returncode, self.processes(), os.path.exists(f"/sys/class/net/{NAME}")), (0, [], False), forget.stdout + forget.stderr)

    def started(self):
        """./try, at the moment when it installs virtax on its server, and that server."""
        log = self.state / "said.txt"
        with open(log, "w") as out:
            run = subprocess.Popen([TRY], env=self.environment, stdin=subprocess.DEVNULL, stdout=out, stderr=out)
        self.addCleanup(self.nothing_runs_on, run)
        for _ in range(400):
            if re.search(r"now +installing virtax", log.read_text()):
                break
            self.assertIsNone(run.poll(), log.read_text())
            time.sleep(0.5)
        time.sleep(3)
        self.assertTrue(os.path.exists(f"/sys/class/net/{NAME}"), "there was no server yet: the test shows nothing")
        running = self.processes()
        self.assertEqual(running, [(self.state / NAME / "qemu.pid").read_text().strip()], "the test does not find its server")
        return run, log, running

    def test_a_killed_try_leaves_the_server_to_its_round(self):
        run, log, running = self.started()
        round_of_it = int(subprocess.run(["pgrep", "-P", str(run.pid), "-f", "plain.sh"], capture_output=True, text=True, check=True).stdout)

        def break_off():
            for number in range(300):
                if not os.path.exists(f"/proc/{round_of_it}"):
                    return
                if number == 0:
                    os.killpg(round_of_it, signal.SIGINT)
                time.sleep(0.2)

        self.addCleanup(break_off)
        run.kill()
        run.wait()
        second = subprocess.run([TRY, "forget"], env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(self.processes(), running, "it touched the server of a round that still runs")
        self.assertEqual(second.returncode, 2, second.stdout)
        self.assertRegex(second.stderr, rf"process {run.pid}, since .* That process is gone, what it started is not")
        # Nobody reads any more what the round says. It cleans up all the same.
        break_off()
        self.assertEqual(self.processes(), [], "its server runs on")
        self.assertFalse(os.path.exists(f"/sys/class/net/{NAME}"), "its cable is left")
        last = subprocess.run([TRY, "forget"], env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(last.returncode, 0, last.stdout + last.stderr)

    def test_ctrl_c_in_the_middle_of_each_step_leaves_nothing_that_runs(self):
        """From nothing: each start goes on from what the one before had finished, gets one step further and is stopped there.
        AYW_BUILD is a folder with our build unpacked, and then the other half is gone through, too.
        About 6 minutes, with it 14."""
        build = os.environ.get("AYW_BUILD")
        halves = [([TRY, "plain"], try_py.STEPS)] + ([([TRY, "ours", "--build", build], try_py.OURS)] if build else [])
        self.environment["AYW_CACHE"] = str(self.state / "cache")
        stopped = []
        for words, steps in halves:
            for key, says, *_ in steps[1:]:
                if key == "build" or (key in try_py.LOADED and ("ours" in words)):
                    continue  # given as a folder, and loaded by the other half
                log = self.state / f"{words[1]}-{key}.txt"
                with open(log, "w") as out:
                    run = subprocess.Popen(words, env=self.environment, stdin=subprocess.DEVNULL, stdout=out, stderr=out)
                self.addCleanup(self.nothing_runs_on, run)
                until = time.monotonic() + 600
                while f"  now          {says}" not in log.read_text():
                    self.assertIsNone(run.poll(), f"it ended before the step: {says}\n{log.read_text()}")
                    self.assertLess(time.monotonic(), until, log.read_text())
                    time.sleep(0.02)
                time.sleep(0.3)
                run.send_signal(signal.SIGINT)
                code = run.wait(120)
                said = log.read_text()
                left = subprocess.run(["pgrep", "-af", str(self.state)], capture_output=True, text=True).stdout
                cables = [x.name for x in pathlib.Path("/sys/class/net").glob(f"*t{NET}*")]
                self.assertEqual((code, left, cables), (2, "", []), f"stopped at: {says}\n{said}")
                self.assertRegex(said, r"stopping, and taking down what was put up", says)
                stopped.append(key)
                print(f"stopped while it was {says}: nothing runs on", flush=True)
        self.assertEqual(len(stopped), 21 if build else 11)

    def test_ctrl_c_takes_the_server_down_and_a_second_try_does_not(self):
        run, log, running = self.started()
        for words in ([], ["forget"]):
            second = subprocess.run([TRY, *words], env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True)
            self.assertEqual(self.processes(), running, "it touched the server of the other one")
            self.assertEqual(second.returncode, 2, second.stdout)
            self.assertRegex(second.stderr, rf"{NAME} is in use \(\./try, process {run.pid}, since ")

        run.send_signal(signal.SIGINT)
        self.assertEqual(run.wait(60), 2, log.read_text())
        self.assertIn("The server is down", log.read_text())
        self.assertFalse(os.path.exists(f"/sys/class/net/{NAME}"), "its cable is left")
        self.assertEqual(self.processes(), [], "its server runs on")
        self.assertFalse(os.path.exists(f"/proc/{running[0]}"))


if __name__ == "__main__":
    unittest.main()
