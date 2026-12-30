# SPDX-License-Identifier: Apache-2.0
"""The list of private words as hashes: what is found with it, how it is made, and that without it nothing passes. The words here are made up."""
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import private  # noqa: E402

PANIC = "[   93.229620] Kernel panic - not syncing: "
EXAMPLE = json.loads((HERE.parents[1] / "site/tests/live-example.json").read_text(encoding="utf-8"))


def hashed(*words):
    return "".join(f"{len(word)} {hashlib.sha256(word.encode()).hexdigest()}\n" for word in words)


class Room(unittest.TestCase):
    def setUp(self):
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.hashes = self.room / private.NAME
        self.list(hashed("secret-host", "blue harbor", "north pier nine", "198.18.7.9"))
        env = mock.patch.dict(os.environ, PRIVATE_HASHES=str(self.hashes), OWN_NAME=hashed("secret-host").strip())
        env.start()
        self.addCleanup(env.stop)

    def list(self, text, mode=0o600):
        self.hashes.unlink(missing_ok=True)
        if text is not None:
            self.hashes.write_text(text, encoding="utf-8")
            self.hashes.chmod(mode)


class Found(Room):
    def test_a_word_a_phrase_of_two_and_one_of_three_in_any_case(self):
        for text in ("secret-host", "SECRET-Host", "blue harbor", "Blue  Harbor", "north pier nine", "NORTH\tPier nine"):
            self.assertTrue(private.found(PANIC + text), text)
            self.assertTrue(private.found(f"{text} went on"), text)

    def test_a_word_inside_a_longer_one_and_one_between_signs(self):
        for text in ("mysecret-hostname", "thesecret-hosting", "root@secret-host:22", '"secret-host",', "secret-host01", "x_secret-host_y", "darkblue harbors", "north pier nine."):
            self.assertTrue(private.found(PANIC + text), text)

    def test_an_address_with_four_numbers(self):
        for text in ("198.18.7.9", "at 198.18.7.9:443", "ip=198.18.7.9::198.18.7.1", "198.18.7.91"):
            self.assertTrue(private.found(PANIC + text), text)
        self.assertFalse(private.found(PANIC + "198.18.7.8 198.18.70.9"))

    def test_a_word_that_a_colour_or_another_control_character_splits(self):
        for split in ("\x1b[31m", "\x1b[0;1;38;5;9m", "\x1b[K", "\x1b(B", "\x1b]0;a title\x07", "\x1b]8;;x\x1b\\", "\x1b=", "\x9b1m", "\x00", "\x08", "\r", "\n", "\t", "\x7f", "\u200b", "\u00ad", "\u202e"):
            self.assertTrue(private.found(f"{PANIC}sec{split}ret-host"), ascii(split))
            self.assertTrue(private.found(f"{PANIC}blue {split}harbor"), ascii(split))
        for room in ("\t", "\r\n", "\u00a0", "\x0b"):
            self.assertTrue(private.found(f"{PANIC}blue{room}harbor"), ascii(room))
        # A sequence that has the word in it, or its first letter.
        for text in ("\x1b]0;secret-host\x07", "\x1bsecret-host", "\x1b]0;secret-host"):
            self.assertTrue(private.found(PANIC + text), ascii(text))

    def test_other_words_are_not_found(self):
        for text in ("", "secret", "host", "secrethost", "secret host", "blue", "harbor blue", "blue green harbor", "north pier"):
            self.assertFalse(private.found(PANIC + text), text)

    def test_a_file_without_them_passes_and_a_phrase_over_two_lines_does_not(self):
        self.assertFalse(private.found(private.text_of(EXAMPLE)))
        EXAMPLE_2 = json.loads(json.dumps(EXAMPLE))
        EXAMPLE_2["rounds"][0]["console"][0:2] = [PANIC + "north", "pier nine"]
        self.assertTrue(private.found(private.text_of(EXAMPLE_2)))

    def test_the_servers_own_name_is_known_by_its_hash_and_no_other_word_is_it(self):
        self.assertTrue(private.own("Secret-Host"))
        for other in ("secret-hos", "secret-host2", "", "blue harbor"):
            self.assertFalse(private.own(other), other)
        for value in ("", "secret-host", "11 abc", None):
            with mock.patch.dict(os.environ, {} if value is None else dict(OWN_NAME=value)):
                if value is None:
                    del os.environ["OWN_NAME"]
                self.assertFalse(private.own("secret-host"), value)

    def test_a_word_as_the_name_of_a_field_or_as_a_number_is_found(self):
        self.list(hashed("4711"))
        for value in ({"4711": 1}, {"x": [4711]}, {"x": {"y": "4711"}}):
            self.assertTrue(private.found(private.text_of(value)), value)


class NoList(Room):
    def test_without_a_list_nothing_is_said_to_be_clean(self):
        for text in (None, "", "\n\n", "secret-host\n", hashed("a") + "secret-host\n", hashed("a").upper(), hashed("a")[:-2] + "\n", hashed("a")[2:], "0" + hashed("a"), "0" + hashed("a")[1:]):
            self.list(text)
            with self.subTest(text), self.assertRaises(private.NoList) as no:
                private.found("a clean line")
            self.assertNotIn("secret-host", str(no.exception))
        del os.environ["PRIVATE_HASHES"]
        with self.assertRaises(private.NoList):
            private.found("a clean line")


    @unittest.skipIf(os.name == "nt", "Windows has no such rights")
    def test_a_list_that_others_can_read_is_not_taken(self):
        for mode in (0o644, 0o640, 0o604, 0o620):
            self.list(hashed("a"), mode)
            with self.subTest(oct(mode)), self.assertRaises(private.NoList):
                private.found("a clean line")
        self.list(hashed("a"), 0o400)
        self.assertFalse(private.found("x"))


class Tree(unittest.TestCase):
    """Short words and addresses can be found back from their hashes, so the file with them lies in no repository."""

    def git(self, *words):
        done = subprocess.run(["git", "-c", "core.quotePath=false", *words], cwd=private.ROOT, capture_output=True, text=True, encoding="utf-8")
        return done.returncode, done.stdout.splitlines()

    def test_no_file_of_that_name_is_in_this_repository(self):
        code, files = self.git("ls-files", "--cached", "--others", "--exclude-standard")
        self.assertEqual(code, 0)
        self.assertIn("tests/live/private.py", files)
        self.assertEqual([path for path in files if path.rsplit("/", 1)[-1].lower() == private.NAME], [])

    def test_git_leaves_out_a_file_of_that_name_wherever_it_lies(self):
        for path in (private.NAME, f"tests/live/{private.NAME}", f"results/live-1/{private.NAME}"):
            self.assertEqual(self.git("check-ignore", "--no-index", path), (0, [path]))
        self.assertEqual(self.git("check-ignore", "--no-index", "tests/live/private.py"), (1, []))


class Make(Room):
    def make(self, words, to=None, name="words"):
        path = self.room / name
        if words is not None:
            path.write_text(words, encoding="utf-8")
        said, to = io.StringIO(), to or self.room / "made" / private.NAME
        (self.room / "made").mkdir(exist_ok=True)
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            try:
                code = private.main(["make", str(path), str(to)])
            except SystemExit as end:
                code = end.code
        return code, said.getvalue() + str(code), to

    def test_it_writes_hashes_and_no_word(self):
        code, said, to = self.make("Secret-Host\tserver-a\n\n  Blue   HARBOR \nsecret-host\n")
        self.assertEqual(code, 0, said)
        self.assertEqual(to.read_text(encoding="utf-8").splitlines(), sorted(hashed("secret-host", "blue harbor").splitlines()))
        for word in ("secret", "blue", "server-a"):
            self.assertNotIn(word, said.lower())
        if os.name == "posix":
            self.assertEqual(to.stat().st_mode & 0o777, 0o600)
        with mock.patch.dict(os.environ, PRIVATE_HASHES=str(to)):
            self.assertTrue(private.found(PANIC + "at Blue harbor"))

    def test_it_gives_the_line_of_the_one_name(self):
        path, said = self.room / "name", io.StringIO()
        path.write_text(" Secret-Host \n", encoding="utf-8")
        with contextlib.redirect_stdout(said):
            self.assertEqual(private.main(["own", str(path)]), 0)
        self.assertEqual(said.getvalue(), hashed("secret-host"))
        path.write_text("one\ntwo\n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            private.main(["own", str(path)])

    def test_what_it_cannot_look_for_it_refuses_and_names_the_line_alone(self):
        # A short one, or one that a longer number to the base 16 can hold by chance, and what stands in every clean file.
        for bad in ("---", "x7z", "c0de1", "4711", "panic", "HELD", "connections_open", "nections", "Linux", "reported a fault"):
            code, said, to = self.make(f"secret-host\n{bad}\n")
            self.assertNotEqual(code, 0, bad)
            self.assertIn("line 2", said)
            self.assertNotIn(bad, said)
            self.assertFalse(to.exists())

    def test_an_empty_list_and_one_that_is_not_there_make_nothing(self):
        for words in ("", "\n \n", None):
            code, _, to = self.make(words, name=f"list-{words!r:.3}".replace("'", "").replace("\\", ""))
            self.assertNotEqual(code, 0)
            self.assertFalse(to.exists())

    def test_neither_the_list_nor_the_hashes_lie_in_this_repository(self):
        code, said, to = self.make("secret-host\n", to=HERE / private.NAME)
        self.assertNotEqual(code, 0)
        self.assertFalse(to.exists())
        with self.assertRaises(SystemExit):
            private.main(["make", str(HERE / "README.md"), str(self.room / private.NAME)])

    def test_under_another_name_git_would_not_know_it_so_it_is_not_written(self):
        code, said, to = self.make("secret-host\n", to=self.room / "hashes.txt")
        self.assertIn(private.NAME, said)
        self.assertNotEqual(code, 0)
        self.assertFalse(to.exists())

    def test_a_file_that_was_there_before_with_other_rights_gets_the_right_ones(self):
        to = self.room / "made" / private.NAME
        to.parent.mkdir()
        to.write_text("x", encoding="utf-8")
        to.chmod(0o644)
        self.assertEqual(self.make("secret-host\n")[0], 0)
        self.assertEqual(to.read_text(encoding="utf-8"), hashed("secret-host"))
        if os.name == "posix":
            self.assertEqual(to.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
