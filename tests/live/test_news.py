# SPDX-License-Identifier: Apache-2.0
"""One judged round as the entry of now.json: what it says of each kind of round, and all that it refuses."""
import contextlib
import copy
import gzip
import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import made  # noqa: E402
import news  # noqa: E402
from test_private import Room  # noqa: E402

SLOT = "2027-01-01T12:00:00Z"
RESET = ("ConnectionResetError: [Errno 104] Connection reset by peer", 124_439)
NO_LINE = ("ConnectionError: no line came until the end", 126_000)


class Entry(Room):
    def entry(self, **more):
        return news.entry(made.crashed(self.room / "round", **more), 1, SLOT)

    def test_a_held_round(self):
        self.assertEqual(self.entry(), dict(slot_utc=SLOT, result="HELD", longest_silence_ms=2028, connections_open=3, connections_total=3, confirmed_missing=0,
                                            console=made.SHOWN, files="results/live-1/round-1"))

    def test_the_longest_silence_can_be_that_of_the_load(self):
        self.assertEqual(self.entry(its_load=made.load(gap=dict(start=1000.0, end=1003.5, before=9)))["longest_silence_ms"], 3500)

    def test_a_round_whose_connections_broke_off(self):
        one = self.entry(word="LOST: the loop 1", asks=made.rows(0, RESET), listens=made.rows(0, NO_LINE), its_load=dict(confirmed=356, end="TimeoutError('timed out')", gap=dict(start=1.0, end=1.1, before=1), processes=1))
        self.assertEqual((one["result"], one["connections_open"], one["longest_silence_ms"], one["confirmed_missing"]), ("LOST", 0, 126_000, None))

    def test_a_connection_that_says_nothing_after_the_panic_is_not_open(self):
        self.assertEqual(self.entry(word="LOST: x", asks=made.rows(0, before=40, after=0))["connections_open"], 2)

    def test_a_listener_without_the_last_word_is_not_open(self):
        self.assertEqual(self.entry(word="LOST: x", listens=made.rows(2028))["connections_open"], 2)

    def test_numbers_that_are_not_on_the_disk_and_wrong_ones_are_missing(self):
        self.assertEqual(self.entry(word="LOST: x", its_load=made.load(rows=2927, wrong=2))["confirmed_missing"], 5)

    def test_when_only_the_load_ended_nothing_is_said_of_the_longest_silence(self):
        one = self.entry(word="LOST: x", its_load=dict(confirmed=356, end="TimeoutError('timed out')", gap=dict(start=1.0, end=1.1, before=1), processes=1))
        self.assertEqual((one["connections_open"], one["longest_silence_ms"], one["confirmed_missing"]), (2, None, None))

    def test_numbers_that_were_not_read_from_the_disk_are_not_called_there(self):
        self.assertIsNone(self.entry(word="NOT HELD: x", its_load=made.load(direct=0))["confirmed_missing"])

    def test_a_round_that_did_not_begin(self):
        one = news.entry(made.not_begun(self.room / "round"), 33, "2027-01-04T04:00:00Z")
        self.assertEqual(one, dict(slot_utc="2027-01-04T04:00:00Z", result="NOT BEGUN", longest_silence_ms=None, connections_open=None, connections_total=3, confirmed_missing=None,
                                   console=[], files="results/live-1/round-33"))

    def test_a_round_whose_program_left_nothing_but_the_word(self):
        (self.room / "round").mkdir()
        (self.room / "round/word.txt").write_text("NOT HELD: the program broke off\n", encoding="utf-8")
        self.assertEqual(news.entry(self.room / "round", 1, SLOT), news.bare("NOT HELD", 1, SLOT))

    def test_the_published_files_give_the_same_entry(self):
        folder = made.crashed(self.room / "round")
        plain = news.entry(folder, 1, SLOT)
        for name in ("asks.txt", "listens.txt"):
            (folder / f"{name}.gz").write_bytes(gzip.compress((folder / name).read_bytes()))
            (folder / name).unlink()
        self.assertEqual(news.entry(folder, 1, SLOT), plain)

    def test_a_console_line_with_what_may_not_leave_is_left_out(self):
        line = "[ 1.0] Kernel panic - not syncing: no root at "
        for number, more in enumerate(("192.0.2.7", "2001:db8::7", "db.example.org", "secret-host", "Blue Harbor", "mysecret-hostname", "a \x1b[31mcolour", "192.0.\x1b[0m2.7", "a\tb", "\u00e9", "c0000207", "3221225991", "AKIA" + "IOSFODNN7EXAMPLE", "ssh-ed25519 AAAA", "root=UUID=0123abcd-0000", "a" * 200)):
            with self.subTest(more):
                (self.room / str(number)).mkdir()
                folder = made.crashed(self.room / str(number) / "round", console=[*made.CONSOLE, line + more])
                self.assertEqual(news.entry(folder, 1, SLOT)["console"], made.SHOWN)

    def test_a_private_word_on_the_console_is_told_and_one_in_a_line_that_is_never_shown_is_not(self):
        for number, (line, its) in enumerate((("[ 1.0] Kernel panic - not syncing: at Secret-Host", True), ("secret-host login: ", False), ("[ 1.0] Kernel panic - not syncing: x", False))):
            self.assertEqual(news.leaked(made.crashed(self.room / str(number), console=[*made.CONSOLE, line])), its, line)

    def test_held_beside_files_that_say_something_else_is_refused(self):
        for number, more in enumerate((dict(asks=made.rows(0, RESET)), dict(its_load=made.load(rows=2929)), dict(its_load=made.load(direct=0)), dict(console=made.HIDDEN), dict(panics=2), dict(panics=0))):
            with self.subTest(str(more)[:60]), self.assertRaises(news.Refused):
                news.entry(made.crashed(self.room / str(number), **more), 1, SLOT)

    def test_a_word_that_is_none_is_refused(self):
        for number, word in enumerate(("", "HELD, THIS WAY", "held", "WON")):
            with self.subTest(word), self.assertRaises(news.Refused):
                news.entry(made.crashed(self.room / str(number), word=word), 1, SLOT)

    def test_the_program_prints_the_entry(self):
        made.crashed(self.room / "round")
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            news.main([str(self.room / "round"), "2"])
        self.assertEqual(json.loads(said.getvalue())["slot_utc"], "2027-01-01T14:00:00Z")


class Check(Room):
    def setUp(self):
        super().setUp()
        self.good = news.entry(made.crashed(self.room / "round"), 1, SLOT)

    def refused(self, **more):
        one = copy.deepcopy(self.good) | more
        with self.assertRaises(news.Refused, msg=str(more)):
            news.check(one)

    def test_a_good_one_is_taken(self):
        news.check(self.good)

    def test_another_field_or_one_too_few_is_refused(self):
        self.refused(note="x")
        for name in self.good:
            with self.assertRaises(news.Refused):
                news.check({key: value for key, value in self.good.items() if key != name})
        for other in ([], None, "HELD", 3):
            with self.assertRaises(news.Refused):
                news.check(other)

    def test_each_field_has_its_type(self):
        for name, wrong in dict(slot_utc=("2027-01-01 12:00", "2027-01-01T12:00:00+00:00", "2027-13-01T12:00:00Z", 5, None), result=("WON", None, ["HELD"]),
                                longest_silence_ms=("2028", 2028.0, True, -1, 10**8), connections_open=(4, -1, True, "3"), connections_total=(2, None, True, 3.0),
                                confirmed_missing=(-1, 0.0, False, "0"), console=("x", None, [1], [["x"]], made.SHOWN * 20),
                                files=("results/live-1/round-0", "results/live-1/round-34", "results/live-1/../x", "/etc/passwd", "https://example.org/", None)).items():
            for value in wrong:
                self.refused(**{name: value})

    def test_held_says_all_that_belongs_to_it(self):
        for more in (dict(longest_silence_ms=None), dict(connections_open=2), dict(connections_open=None), dict(confirmed_missing=1), dict(confirmed_missing=None), dict(console=[])):
            self.refused(**more)

    def test_not_begun_says_nothing_else(self):
        bare = news.bare("NOT BEGUN", 1, SLOT)
        news.check(bare)
        for more in (dict(longest_silence_ms=1), dict(connections_open=3), dict(confirmed_missing=0), dict(console=made.SHOWN)):
            with self.assertRaises(news.Refused):
                news.check(bare | more)

    def test_a_console_line_that_is_none_of_the_shown_ones_is_refused(self):
        for line in (*made.HIDDEN, "", "<b>x</b>", made.SHOWN[0] + "\n", "[ 1.0] Kernel panic - not syncing: at 192.0.2.7", "[ 1.0] Kernel panic - not syncing: at 2001:db8::7",
                     "[ 1.0] Kernel panic - not syncing: at db.example.org", "[ 1.0] Kernel panic - not syncing: secret-host", "[ 1.0] Kernel panic - not syncing: c0000207",
                     "[ 1.0] Kernel panic - not syncing: \x1b[31mred", "[ 1.0] Kernel panic - not syncing: \u200bx"):
            self.refused(console=[*made.SHOWN, line])

    def test_a_private_word_anywhere_in_it_is_a_reason_of_its_own(self):
        for more in (dict(console=[*made.SHOWN, "[ 1.0] Kernel panic - not syncing: north Pier  nine"]), dict(files="results/live-1/secret-host"), {"blue harbor": 1}):
            with self.assertRaises(news.Private):
                news.check(self.good | more)

    def test_the_reason_never_has_the_word_itself(self):
        try:
            news.check(self.good | dict(console=["[ 1.0] Kernel panic - not syncing: secret-host"]))
        except news.Refused as no:
            self.assertNotIn("secret-host", str(no))
        else:
            self.fail("it was taken")


if __name__ == "__main__":
    unittest.main()
