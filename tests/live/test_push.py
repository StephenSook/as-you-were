# SPDX-License-Identifier: Apache-2.0
"""push.sh against a repository in a folder of its own: what it sends, what it refuses, and that a dry run sends nothing."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import now  # noqa: E402
import plan  # noqa: E402
from test_now import AT, PLAN, Live  # noqa: E402
from test_slot import BASH  # noqa: E402


class Push(Live):
    def setUp(self):
        super().setUp()
        self.repo, self.file, self.key, self.hosts = self.room / "data.git", self.live / "now.json", self.room / "key", self.room / "hosts"
        self.key.write_text("this is no key\n", encoding="utf-8")
        self.hosts.write_text("github.com ssh-ed25519 (its key)\n", encoding="utf-8")
        # Nothing of the settings of whoever runs this test: a signature or a hook of theirs would be in the way.
        env = dict(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0", LIVE_REPO=self.repo.as_posix(), LIVE_CLONE=(self.room / "clone").as_posix(),
                   LIVE_KEY=self.key.as_posix(), LIVE_KNOWN_HOSTS=self.hosts.as_posix(), PRIVATE_HASHES=self.hashes.as_posix(), LIVE=self.live.as_posix(), PYTHON=Path(sys.executable).as_posix())
        its = mock.patch.dict(os.environ, env)
        its.start()
        self.addCleanup(its.stop)
        self.git("init", "-q", "--bare", "-b", "main", str(self.repo), at=self.room)
        first = self.room / "first"
        self.git("init", "-q", "-b", "main", str(first), at=self.room)
        (first / "README.md").write_text("only data\n", encoding="utf-8")
        self.git("add", "README.md", at=first)
        self.git("-c", "user.name=x", "-c", "user.email=x@example.invalid", "commit", "-q", "-m", "first", at=first)
        self.git("push", "-q", str(self.repo), "main", at=first)
        self.first = self.head()
        self.news(AT[0])

    def git(self, *words, at=None):
        return subprocess.run(["git", *words], cwd=at or self.repo, check=True, capture_output=True, text=True).stdout

    def head(self):
        return self.git("rev-parse", "main").strip()

    def news(self, at):
        self.sign(at)
        self.file.write_text(json.dumps(now.build(self.live, PLAN, at)), encoding="utf-8")

    def push(self, *words):
        done = subprocess.run([BASH, (HERE / "push.sh").as_posix(), *words], capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def refused(self, *words, says=""):
        code, said = self.push(*words)
        self.assertNotEqual(code, 0, said)
        self.assertIn(says, said)
        self.assertEqual(self.head(), self.first)
        return said

    def test_a_dry_run_says_what_it_would_send_and_sends_nothing(self):
        code, said = self.push("--dry-run", self.file.as_posix())
        self.assertEqual(code, 0, said)
        self.assertIn("nothing was sent", said)
        self.assertIn("now.json", said)
        self.assertEqual(self.head(), self.first)
        self.assertEqual(self.git("for-each-ref", "--format=%(refname)").split(), ["refs/heads/main"])

    def test_the_file_goes_out_alone_and_the_rest_stays(self):
        code, said = self.push(self.file.as_posix())
        self.assertEqual(code, 0, said)
        self.assertEqual(self.git("rev-parse", "main~1").strip(), self.first)
        self.assertEqual(self.git("diff", "--name-only", "main~1", "main").split(), ["now.json"])
        self.assertEqual(self.git("ls-tree", "--name-only", "main").split(), ["README.md", "now.json"])
        self.assertEqual(json.loads(self.git("cat-file", "blob", "main:now.json")), json.loads(self.file.read_text(encoding="utf-8")))
        self.assertEqual(self.git("log", "-1", "--format=%ae %ce", "main").split(), ["live@as-you-were.invalid"] * 2)

    def test_the_next_one_stands_on_it(self):
        self.push(self.file.as_posix())
        self.round(1)
        self.news(AT[0] + 900)
        code, said = self.push(self.file.as_posix())
        self.assertEqual(code, 0, said)
        self.assertEqual(self.git("rev-list", "--count", "main").strip(), "3")

    def test_the_same_file_once_more_is_no_new_commit(self):
        self.push(self.file.as_posix())
        head = self.head()
        self.assertEqual(self.push(self.file.as_posix())[0], 0)
        self.assertEqual(self.head(), head)

    def test_what_was_public_is_not_taken_back(self):
        self.round(1, "LOST")
        self.news(AT[1])
        self.assertEqual(self.push(self.file.as_posix())[0], 0)
        self.first = self.head()
        its = json.loads(self.file.read_text(encoding="utf-8")) | dict(at_utc=plan.utc(AT[2]), rounds=[], lost=0)
        self.file.write_text(json.dumps(its), encoding="utf-8")
        self.refused(self.file.as_posix(), says="taken back")

    def test_another_file_is_refused(self):
        for name in ("other.json", "now.json.new", "key"):
            path = self.live / name
            path.write_text(self.file.read_text(encoding="utf-8"), encoding="utf-8")
            self.refused(path.as_posix(), says="now.json")
            self.refused("--dry-run", path.as_posix(), says="now.json")
        self.refused(self.file.as_posix(), (self.live / "key").as_posix())
        self.refused()
        self.refused("--dry-run")
        self.refused((self.room / "none/now.json").as_posix())

    def test_a_file_that_may_not_go_out_is_refused(self):
        self.round(1)
        good = now.build(self.live, PLAN, AT[1])
        for line in ("[ 1.0] Kernel panic - not syncing: at 192.0.2.7", "[ 1.0] Kernel panic - not syncing: secret-host"):
            good["rounds"][0]["console"][1] = line
            self.file.write_text(json.dumps(good), encoding="utf-8")
            for words in ([], ["--dry-run"]):
                self.assertNotIn(line[-10:], self.refused(*words, self.file.as_posix(), says="REFUSED"))

    def test_a_private_word_is_not_sent_and_ends_all_later_crashes(self):
        self.round(1)
        good = now.build(self.live, PLAN, AT[1])
        for word in ("Secret-Host", "on blue Harbor", "at north pier nine", "mysecret-hostname", "ip=198.18.7.9::"):
            good["rounds"][0]["console"][1] = f"[ 1.0] Kernel panic - not syncing: {word}"
            self.file.write_text(json.dumps(good), encoding="utf-8")
            for words in ([], ["--dry-run"]):
                self.assertNotIn(word, self.refused(*words, self.file.as_posix(), says="REFUSED"))
                self.assertEqual((self.live / "safety.txt").read_text(encoding="utf-8"), "private\n")
                (self.live / "safety.txt").unlink()

    def test_without_the_hashes_of_the_private_words_nothing_is_sent(self):
        self.list("")
        self.refused(self.file.as_posix(), says="PRIVATE_HASHES")
        self.list(None)
        self.refused(self.file.as_posix(), says="PRIVATE_HASHES")
        self.assertFalse((self.live / "safety.txt").exists())

    def test_the_key_comes_from_outside(self):
        for name in ("LIVE", "LIVE_KEY", "LIVE_KNOWN_HOSTS", "LIVE_CLONE", "PRIVATE_HASHES"):
            with mock.patch.dict(os.environ):
                del os.environ[name]
                self.refused(self.file.as_posix(), says=name)
        with mock.patch.dict(os.environ, LIVE_KEY=(self.room / "none").as_posix()):
            self.refused(self.file.as_posix(), says="LIVE_KEY")
        with mock.patch.dict(os.environ, LIVE_KEY=(HERE / "push.sh").as_posix()):
            self.refused(self.file.as_posix(), says="this repository")

    def test_neither_the_key_nor_its_place_is_told(self):
        for words in ([self.file.as_posix()], ["--dry-run", self.file.as_posix()]):
            code, said = self.push(*words)
            self.assertEqual(code, 0, said)
            self.assertNotIn(self.key.as_posix(), said)
            self.assertNotIn("this is no key", said)

    def test_a_repository_that_does_not_answer_is_a_fault(self):
        with mock.patch.dict(os.environ, LIVE_REPO=(self.room / "none.git").as_posix()):
            self.refused(self.file.as_posix())
            self.refused("--dry-run", self.file.as_posix())

    def test_the_clone_has_no_file_that_somebody_could_send_by_mistake(self):
        self.push(self.file.as_posix())
        self.assertEqual(self.git("rev-parse", "--is-bare-repository", at=self.room / "clone").strip(), "true")


if __name__ == "__main__":
    unittest.main()
