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
        lines = [x for x in run.stdout.splitlines() if x.startswith("  sudo ")]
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

    def test_a_user_who_may_not_open_it(self):
        run = subprocess.run(["setpriv", "--reuid", "65534", "--regid", "65534", "--clear-groups", "python3", "-I", "-c",
                              f"import sys; sys.dont_write_bytecode = True; sys.path.insert(0, {str(self.copy())!r}); import doctor\n"
                              "r = doctor.Report(); doctor.virtual_processor(r); print(r.missing, r.repair())"],
                             capture_output=True, text=True)
        self.assertRegex(run.stdout, r"may not open /dev/kvm.*usermod -aG kvm ", run.stderr)

    def copy(self):
        """The two files where another user can read them."""
        self.folder.chmod(0o755)
        for name in ("doctor.py", "kvm.py"):
            shutil.copy(HERE / name, self.folder)
        return self.folder

    def test_kvm_inside_kvm_is_off(self):
        place = self.folder / "kvm_amd/parameters/nested"
        place.parent.mkdir(parents=True)
        for word, lost in (("0\n", 1), ("N\n", 1), ("1\n", 0), ("Y\n", 0)):
            place.write_text(word)
            report = doctor.Report()
            doctor.nested(report, [str(place)])
            self.assertEqual(len(report.missing), lost, word)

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
