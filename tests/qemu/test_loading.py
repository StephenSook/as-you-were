#!/usr/bin/env python3
"""Tests of how image.sh loads what a server is made from: python3 tests/qemu/test_loading.py

The addresses are here, on this computer's loopback, and each has a fault of its own. Only the times are other ones than in
real life: a second where image.sh waits for ten.
"""
import hashlib
import http.server
import os
import pathlib
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
FILES = {f"pool/main/{x}/{x}_1.0_all.deb": random.Random(x).randbytes(300_000) for x in ("one", "two", "three")}
ONE, TWO, THREE = FILES


class Faulty(http.server.BaseHTTPRequestHandler):
    """The first word of the address says what is wrong with it."""
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        fault, path = self.path[1:].split("/", 1)
        asked = re.fullmatch(r"bytes=(\d+)-", self.headers["Range"] or "")
        at = int(asked[1]) if asked else 0
        self.server.asked.append((fault, path, at))
        self.close_connection = True
        named = path.startswith("+files/")
        whole = next((x for name, x in FILES.items() if (name.rsplit("/")[-1] == path[7:] if named else name == path)), None)
        if fault == "mute":  # takes the call and never says a word
            return self.server.over.wait(60)
        if fault == "busy" or whole is None:
            return self.send_error(503 if fault == "busy" else 404)
        if at and fault == "whole":  # knows nothing of parts
            at, asked = 0, None
        body = whole[at:]
        if fault in ("wrong", "liar"):
            body = bytes(x ^ 1 for x in body)
        self.send_response(206 if asked else 200)
        self.send_header("Content-Length", str(len(body)))
        if asked:
            self.send_header("Content-Range", f"bytes {at}-{len(whole) - 1}/{len(whole)}")
        self.end_headers()
        if fault in ("hang", "liar", "drop"):
            body = body[:100_000]
        self.wfile.write(body)
        self.wfile.flush()
        if fault in ("hang", "liar"):
            self.server.over.wait(60)

    def log_message(self, *_):
        pass


class Loading(unittest.TestCase):
    def setUp(self):
        self.folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Faulty)
        self.server.daemon_threads = True
        self.server.asked, self.server.over = [], threading.Event()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.over.set)
        for name in ("image.sh", "common.sh", "virtax.txt"):
            shutil.copy(HERE / name, self.folder)
        self.list = self.folder / "packages.txt"
        self.list.write_text("# three\n" + "".join(f"{hashlib.sha256(x).hexdigest()} {len(x)} {name}\n" for name, x in FILES.items()))

    def load(self, *faults):
        """Loads the three from addresses with these faults, in this order. Gives back its exit code, what it said, how long it took."""
        self.server.asked.clear()
        text = (HERE / "image.sh").read_text(encoding="utf-8")
        at = " ".join(f"http://127.0.0.1:{self.server.server_port}/{x}/" for x in faults)
        text, archives = re.subn(r"(?m)^archives=\(.*\)$", f"archives=({at})", text)
        text, times = re.subn(r"10 200000\\n20 50000\\n60 5000", r"1 2000\\n1 2000\\n2 2000", text)
        self.assertEqual((archives, times), (1, 1), "image.sh has other lines than this test changes")
        (self.folder / "image.sh").write_text(text, encoding="utf-8")
        began = time.monotonic()
        run = subprocess.run(["bash", str(self.folder / "image.sh"), "packages"], capture_output=True, text=True, timeout=100,
                             env={**os.environ, "AYW_CACHE": str(self.folder / "cache"), "no_proxy": "127.0.0.1"})
        return run.returncode, run.stderr, time.monotonic() - began

    def here(self):
        """What is there under its final name. It is right, or this fails."""
        there = {x.name: x.read_bytes() for x in (self.folder / "cache/packages").glob("*.deb")}
        right = {name.rsplit("/")[-1]: x for name, x in FILES.items()}
        for name, x in there.items():
            self.assertTrue(right[name] == x, f"{name} has other bytes")
        return len(there)

    def asked(self, fault):
        return [(path, at) for x, path, at in self.server.asked if x == fault]

    def test_nothing_wrong(self):
        code, said, _ = self.load("good", "busy")
        self.assertEqual((code, self.here(), self.asked("busy")), (0, 3, []), said)
        self.assertIn("downloading 3 packages of Ubuntu, 1 MB", said)
        code, said, _ = self.load("good")
        self.assertEqual((code, said, self.server.asked), (0, "", []), "what is there is loaded again")

    def test_an_address_that_hangs_costs_seconds_and_that_once(self):
        for fault in ("hang", "mute"):
            with self.subTest(fault):
                shutil.rmtree(self.folder / "cache", ignore_errors=True)
                code, said, took = self.load(fault, "good")
                self.assertEqual((code, self.here()), (0, 3), said)
                self.assertEqual(len(self.asked(fault)), 1, "the next package waited for it once more")
                self.assertIn(f"one_1.0_all.deb did not come from http://127.0.0.1:{self.server.server_port}: ", said)
                self.assertLess(took, 15)

    def test_what_came_in_before_it_hung_is_kept(self):
        code, said, _ = self.load("hang", "good")
        self.assertEqual((code, self.here()), (0, 3), said)
        self.assertEqual(self.asked("good")[0], (ONE, 100_000))

    def test_wrong_bytes_are_not_taken(self):
        code, said, _ = self.load("wrong", "good")
        self.assertEqual((code, self.here()), (0, 3), said)
        self.assertIn("another hash", said)
        shutil.rmtree(self.folder / "cache")
        code, said, _ = self.load("wrong")
        self.assertEqual((code, self.here()), (1, 0), said)

    def test_a_wrong_beginning_does_not_spoil_the_rest(self):
        code, said, _ = self.load("liar", "good")
        self.assertEqual((code, self.here()), (0, 3), said)
        self.assertEqual(self.asked("good")[:2], [(ONE, 100_000), (ONE, 0)])

    def test_an_address_that_answers_503(self):
        code, said, took = self.load("busy", "good")
        self.assertEqual((code, self.here(), len(self.asked("busy"))), (0, 3, 1), said)
        self.assertIn("error: 503", said)
        self.assertLess(took, 10)

    def test_one_that_breaks_off_each_time_gets_there(self):
        code, said, _ = self.load("drop")
        self.assertEqual((code, self.here()), (0, 3), said)
        self.assertEqual(self.asked("drop")[:3], [(ONE, 0), (ONE, 100_000), (ONE, 200_000)])

    def test_one_that_knows_no_parts(self):
        code, said, _ = self.load("hang", "whole")
        self.assertEqual((code, self.here()), (0, 3), said)

    def test_no_address_works_and_the_next_start_goes_on(self):
        self.load("good")
        (self.folder / "cache/packages/two_1.0_all.deb").unlink()
        code, said, took = self.load("busy", "mute", "wrong")
        self.assertEqual((code, self.here()), (1, 2), said)
        self.assertRegex(said, r"two_1.0_all.deb did not come in \d+ s from any address that has it")
        last = said[said.index("The last answers:"):]
        for why in ("error: 503", "Operation too slow. Less than 2000 bytes/sec transferred the last 2 seconds", "another hash"):
            self.assertIn(f"  http://127.0.0.1:{self.server.server_port}: ", last)
            self.assertIn(why, last)
        self.assertIn("Here are 1 of the 3 packages, and 0 kB of this file. All of that stays: start again", last)
        self.assertLess(took, 25)
        code, said, _ = self.load("good")
        self.assertEqual((code, self.here(), self.asked("good")), (0, 3, [(TWO, 0)]), said)

    def test_a_damaged_one_is_named(self):
        self.load("good")
        (self.folder / "cache/packages/three_1.0_all.deb").write_bytes(b"something else")
        code, said, _ = self.load("good")
        self.assertEqual((code, self.server.asked), (1, []), said)
        self.assertIn("three_1.0_all.deb has another hash", said)

    def test_only_the_files_that_are_listed_with_their_sums_may_differ_from_the_build_without_a_word(self):
        root = self.folder / "tree"
        at = root / "tests/qemu"
        at.mkdir(parents=True)
        for name in ("image.sh", "common.sh", "virtax.txt"):
            shutil.copy(HERE / name, at)
        listed, other, program = "control/bin/tests/asked.rs", "control/bin/tests/other.rs", "worker/src/lib.rs"
        (at / "differs.txt").write_text(f"# a remark\n{hashlib.sha256(b'b').hexdigest()} virtax/{listed}\n")
        git = ["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "core.hooksPath=/dev/null"]

        def commit(files):
            shutil.rmtree(root / "virtax", ignore_errors=True)
            for name, text in files.items():
                path = root / "virtax" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            for words in (["add", "-A", "virtax"], ["commit", "-q", "--allow-empty", "-m", "x"]):
                subprocess.run([*git, *words], check=True)
            return subprocess.run([*git, "rev-parse", "HEAD:virtax"], check=True, capture_output=True, text=True).stdout.strip()

        made = self.folder / "made"
        made.mkdir()
        (made / "vx").write_text("no program")
        (made / "manifest.json").write_text('{"files": {"vx": {"sha256": "%s"}}}' % hashlib.sha256(b"no program").hexdigest())
        archive = self.folder / "as-you-were-0123456789ab-x86_64.tar.xz"
        subprocess.run(["tar", "-C", made, "-cJf", archive, "."], check=True)

        def told(tree):
            (at / "release.txt").write_text(f"virtax {tree}\nfrom file://{self.folder}\nfile {hashlib.sha256(archive.read_bytes()).hexdigest()} {archive.stat().st_size} {archive.name}\n")
            run = subprocess.run(["bash", at / "image.sh", "ours"], capture_output=True, text=True, env={**os.environ, "AYW_CACHE": str(self.folder / "cache")})
            self.assertEqual(run.returncode, 0, run.stderr)
            return "is not what our build was made from" in run.stderr
        subprocess.run([*git, "init", "-q"], check=True)
        build = {listed: "a", other: "a", program: "a"}
        released = commit(build)
        self.assertFalse(told(released))
        for what, files, says in (
                ("the listed file, with its sum", {**build, listed: "b"}, False),
                ("the listed file with another sum", {**build, listed: "c"}, True),
                ("the listed file is gone", {other: "a", program: "a"}, True),
                ("a test that is not listed", {**build, other: "b"}, True),
                ("the listed file, and a test that is not", {**build, listed: "b", other: "b"}, True),
                ("a new test beside the listed file", {**build, listed: "b", "control/bin/tests/new.rs": "b"}, True),
                ("a program", {**build, listed: "b", program: "b"}, True)):
            with self.subTest(what):
                commit(files)
                self.assertEqual(told(released), says)
        commit({**build, listed: "b"})
        # A tree that is not here, as in a clone without its history: then nobody knows what differs.
        self.assertTrue(told("0" * 40))
        (at / "differs.txt").unlink()
        self.assertTrue(told(released), "without the list nothing is excused")

    def test_the_address_that_knows_only_names(self):
        """Launchpad has all files in one place. The addresses in image.sh are used as they are, up to the first word."""
        text = (HERE / "image.sh").read_text(encoding="utf-8")
        self.assertIn("https://launchpad.net/ubuntu/+archive/primary/+files/", text)
        code, said, _ = self.load("busy", "good/+files")
        self.assertEqual((code, self.here()), (0, 3), said)


if __name__ == "__main__":
    unittest.main()
