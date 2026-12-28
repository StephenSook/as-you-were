"""Two limits we can observe without a server. Exercise the same checks on repaired copies."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class Limits(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def check_limit(self, words, path, observe, old, new):
        lines = (ROOT / "docs/LIMITS.md").read_text(encoding="utf-8").splitlines()
        matches = [i for i, line in enumerate(lines, 1) if words in line]
        self.assertEqual(len(matches), 1, f"Expected one line about {words} in docs/LIMITS.md")
        message = f"the limit on docs/LIMITS.md line {matches[0]} seems repaired: change that line"

        def check(program):
            if not observe(program):
                self.fail(message)

        original = ROOT / path
        check(original)
        text = original.read_text(encoding="utf-8")
        self.assertEqual(text.count(old), 1, f"Cannot plant the repair in {path}")
        copy = self.root / original.name
        copy.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
        with self.assertRaises(AssertionError) as red:
            check(copy)
        self.assertEqual(str(red.exception), message)
        print(f"Planted repair in {path}: {red.exception}")

    def test_only_amd(self):
        cpu = self.root / "proc/cpuinfo"
        cpu.parent.mkdir()
        # Resolve Git Bash on PATH before Windows can pick its WSL launcher.
        bash = shutil.which("bash")
        self.assertIsNotNone(bash, "The processor check needs bash")

        def probe(program, model, flag):
            cpu.write_text(f"model name : {model}\nflags : {flag} constant_tsc nonstop_tsc xsave\n",
                           encoding="utf-8", newline="\n")
            return subprocess.run([bash, program.as_posix(), "check"], cwd=self.root,
                                  env={"PATH": os.environ["PATH"], "SEEN": "."},
                                  capture_output=True, text=True, timeout=10)

        def only_amd(program):
            amd = probe(program, "AMD", "svm")
            self.assertEqual(amd.returncode, 0, amd.stdout + amd.stderr)
            intel = probe(program, "Intel", "vmx")
            if intel.returncode == 0:
                return False
            self.assertEqual(intel.returncode, 1, intel.stderr)
            self.assertIn("no svm: Intel", intel.stdout)
            return True

        self.check_limit("Only AMD processors", "raise/install/processor.sh", only_amd,
                         "$flags != *' svm '*", "$flags != *' svm '* && $flags != *' vmx '*")

    def test_route_wider_than_8(self):
        def missed(program):
            free = runpy.run_path(str(program))

            def taken(route):
                # Supply the two replies of ip: no local addresses, then one route.
                routes = json.dumps([{"dst": route, "dev": "vpn"}])
                with patch("subprocess.run", side_effect=[subprocess.CompletedProcess([], 0, text)
                                                          for text in ("[]", routes)]):
                    return free["taken"]("198.18.88.0/24", free["ways"]())

            self.assertIn("vpn", taken("198.0.0.0/8"))
            self.assertIsNone(taken("192.0.0.0/8"))
            return taken("198.0.0.0/7") is None

        self.check_limit("wider than a /8", "tests/qemu/free.py", missed,
                         "network.prefixlen >= 8", "network.prefixlen >= 7")


if __name__ == "__main__":
    unittest.main()
