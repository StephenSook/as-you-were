#!/usr/bin/env python3
"""Tests of ./try and its doctor on a computer with KVM, as root: python3 tests/qemu/test_try.py

Everything that is said to be missing really is missing in them. The whole round is not in here: that is ./try itself.
"""
import os
import pathlib
import pty
import re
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

TRY = str(HERE.parent.parent / "try")
NET = "253"  # a number of its own, so that no server of anybody is touched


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
        return {**os.environ, "PATH": str(self.folder), "AYW_NET": NET}

    def test_names_all_at_once_with_one_line(self):
        run = subprocess.run([TRY], env=self.path_without("qemu-system-x86_64", "jq"), stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("qemu-system-x86_64 is not installed", run.stdout)
        self.assertIn("jq is not installed", run.stdout)
        lines = [x for x in run.stdout.splitlines() if "apt-get install" in x]
        self.assertEqual(len(lines), 1)
        self.assertIn("apt-get install -y qemu-system-x86 jq", lines[0])

    def test_asks_before_it_repairs(self):
        environment = self.path_without("jq")
        pid, terminal = pty.fork()
        if pid == 0:
            os.execve(TRY, [TRY], environment)
        said = b""
        while b"[Y/n]" not in said:
            said += os.read(terminal, 4096)
        os.write(terminal, b"n\n")
        try:
            while more := os.read(terminal, 4096):
                said += more
        except OSError:
            pass  # Linux says so when the other side of a terminal is gone
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 2)
        self.assertNotIn(b"running that line", said)

    def test_a_device_that_opens_but_is_no_kvm(self):
        report = doctor.Report()
        doctor.virtual_processor(report, "/dev/null")
        self.assertIn("KVM runs no virtual processor", report.missing[0])
        self.assertIsNone(report.repair())

    def seen_by_a_stranger(self, group, mode, name="stranger", member=False):
        """What doctor says to a user without any right here about a device of this group and mode. As a member the user is
        in the group kvm, on paper and in this login, and an access list keeps that group out although the mode lets it in."""
        device = self.folder / "device"
        device.touch()
        shutil.chown(device, "root", group)
        device.chmod(mode)
        rights = ["--clear-groups"]
        if member:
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
        self.assertRegex(self.seen_by_a_stranger("kvm", 0o660), r"(?m)^  sudo .*usermod -aG kvm ")

    def test_no_other_group_is_offered(self):
        for group, mode in (("root", 0o660), ("disk", 0o660), ("kvm", 0o600), ("kvm", 0o640)):
            said = self.seen_by_a_stranger(group, mode)
            self.assertNotIn("sudo", said, f"{group} {mode:o}")
            self.assertNotIn("usermod", said, f"{group} {mode:o}")

    def test_a_member_who_is_kept_out_all_the_same_is_told_so(self):
        said = self.seen_by_a_stranger("kvm", 0o660, member=True)
        self.assertNotIn("start itself again", said)
        self.assertIn("may not open", said)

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
        environment = {**self.path_without("jq", "apt-get", "sudo"), "AYW_STATE": str(self.folder / "state")}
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
        for word, lost in (("0\n", 1), ("N\n", 1), ("1\n", 0), ("Y\n", 0)):
            place.write_text(word)
            report = doctor.Report()
            doctor.nested(report, {"kvm_amd": str(place)})
            self.assertEqual(len(report.missing), lost, word)
            self.assertIsNone(report.repair())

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


class Round(unittest.TestCase):
    """These start the real thing and break it off."""

    def setUp(self):
        self.state = pathlib.Path(tempfile.mkdtemp())
        self.environment = {**os.environ, "AYW_STATE": str(self.state), "AYW_NET": NET}
        self.addCleanup(shutil.rmtree, self.state)

    def test_a_round_that_breaks_off_says_why(self):
        subprocess.run(["ip", "tuntap", "add", "dev", f"ayw{NET}-1", "mode", "tap"], check=True)
        try:
            run = subprocess.run([TRY], env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, text=True)
            self.assertTrue(os.path.exists(f"/sys/class/net/ayw{NET}-1"), "somebody else's cable was taken away")
        finally:
            subprocess.run(["ip", "link", "delete", f"ayw{NET}-1"], check=True)
        self.assertEqual(run.returncode, 2, run.stdout)
        self.assertIn("belongs to somebody else", run.stdout)

    def test_ctrl_c_takes_the_server_down(self):
        log = self.state / "said.txt"
        with open(log, "w") as out:
            run = subprocess.Popen([TRY], env=self.environment, stdin=subprocess.DEVNULL, stdout=out, stderr=out)
        for _ in range(400):
            if re.search(r"now +installing virtax", log.read_text()):
                break
            self.assertIsNone(run.poll(), log.read_text())
            time.sleep(0.5)
        time.sleep(3)
        self.assertTrue(os.path.exists(f"/sys/class/net/ayw{NET}-1"), "there was no server yet: the test shows nothing")
        run.send_signal(signal.SIGINT)
        self.assertEqual(run.wait(60), 2, log.read_text())
        self.assertIn("The server is down", log.read_text())
        self.assertFalse(os.path.exists(f"/sys/class/net/ayw{NET}-1"), "its cable is left")
        left = subprocess.run(["pgrep", "-f", f"^qemu-system.* -name ayw{NET}-1 "], capture_output=True, text=True).stdout
        self.assertEqual(left, "", "its server runs on")


if __name__ == "__main__":
    unittest.main()
