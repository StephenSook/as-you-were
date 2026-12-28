"""The pattern by which tests/ci/suite.sh finds a listed test that passed.

Another program can write into the same log line right behind "ok" (seen in run
52394156369: a log line of virtax-vmm, which begins with an escape sequence).
Such a test passed, and the check has to see it. A failed or ignored test must
still not be taken for one that passed.
"""
from pathlib import Path
import re
import shutil
import subprocess
import unittest

SUITE = Path(__file__).resolve().parent / "suite.sh"


def pattern(name):
    lines = [line for line in SUITE.read_text(encoding="utf-8").splitlines() if "grep -qE" in line and "did not run" in line]
    if len(lines) != 1:
        raise AssertionError(f"suite.sh needs one grep line in seen_ok, found {len(lines)}")
    found = re.search(r'grep -qE "(.+?)" "\$log"', lines[0])
    if not found:
        raise AssertionError("the grep pattern of seen_ok was not found")
    return found[1].replace("$name", name).replace("\\\\", "\\")


def matches(name, line):
    grep = shutil.which("grep")
    if grep is None:
        raise AssertionError("this test needs grep")
    return subprocess.run([grep, "-qE", pattern(name)], input=line + "\n", text=True).returncode == 0


class SeenOk(unittest.TestCase):
    name = "a_write_is_made_wherever_the_vmm_ends"

    def test_a_plain_pass(self):
        self.assertTrue(matches(self.name, f"test {self.name} ... ok"))
        self.assertTrue(matches(self.name, f"test some::path::{self.name} ... ok"))

    def test_a_pass_with_another_program_written_behind_it(self):
        glued = f"test {self.name} ... ok\x1b[2m2026-12-28T22:04:48.754095Z\x1b[0m \x1b[32m INFO\x1b[0m the machine is taken"
        self.assertTrue(matches(self.name, glued))
        self.assertTrue(matches(self.name, f"test {self.name} ... ok INFO something"))

    def test_no_pass_is_seen_where_there_is_none(self):
        self.assertFalse(matches(self.name, f"test {self.name} ... FAILED"))
        self.assertFalse(matches(self.name, f"test {self.name} ... ignored, needs /dev/kvm"))
        self.assertFalse(matches(self.name, f"test {self.name} ... okay"))
        self.assertFalse(matches(self.name, f"test {self.name}_too ... ok"))
        self.assertFalse(matches(self.name, f"  test {self.name} ... ok"))


if __name__ == "__main__":
    unittest.main()
