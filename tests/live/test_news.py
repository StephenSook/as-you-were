# SPDX-License-Identifier: Apache-2.0
"""One judged round as the entry of now.json: what it says of each kind of round, and all that it refuses."""
import contextlib
import copy
import gzip
import io
import json
import os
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

    def test_of_a_recording_that_breaks_off_nobody_knows_whether_the_connection_was_open(self):
        # When the machine gives no answer until the end, the caller writes that down (NO_LINE). Without such a row it was the caller that ended.
        for number, more in enumerate((dict(asks=made.rows(0, before=40, after=0)), dict(listens=made.rows(2028)))):
            one = news.entry(made.crashed(self.room / str(number), word="NOT HELD: x", **more), 1, SLOT)
            self.assertEqual((one["connections_open"], one["longest_silence_ms"]), (None, None))
            self.assertIsNone(news.loss(self.room / str(number)))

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

    def test_a_private_word_anywhere_on_the_console_is_told_but_not_the_servers_own_name_in_its_prompt(self):
        usual = "[    0.000000] Command line: BOOT_IMAGE=/boot/vmlinuz root=/dev/md0"
        for number, (lines, its) in enumerate(((["[ 1.0] Kernel panic - not syncing: at Secret-Host"], True), (["raise-next:   3672 ms a card of secret-host"], True), (["[ 1.0] x: sec\x1b[1mret-host"], True),
                                               (["secret-host login: "], False), (["Ubuntu 24.04.5 LTS secret-host ttyS1"], False), (["[ 1.0] Kernel panic - not syncing: x"], False),
                                               ([usual, "[ 4.6] systemd[1]: Hostname set to <secret-host>."], True), ([usual, "secret-host login: "], False), (["secret-host login: root at secret-host"], True),
                                               (["Ubuntu 198.18.7.9 LTS secret-host ttyS1"], True), (["Ubuntu secret-host LTS x ttyS1"], True), (["198.18.7.9 login: "], True))):
            self.assertEqual(news.leaked(made.crashed(self.room / str(number), console=[*made.CONSOLE, *lines])), its, lines)
        del os.environ["OWN_NAME"]
        self.assertTrue(news.leaked(made.crashed(self.room / "x", console=["secret-host login: "])))

    def test_held_beside_files_that_say_something_else_is_refused(self):
        for number, more in enumerate((dict(asks=made.rows(0, RESET)), dict(its_load=made.load(rows=2929)), dict(its_load=made.load(direct=0)), dict(console=made.HIDDEN), dict(panics=2), dict(panics=0))):
            with self.subTest(str(more)[:60]), self.assertRaises(news.Refused):
                news.entry(made.crashed(self.room / str(number), **more), 1, SLOT)

    def test_a_word_that_is_none_is_refused(self):
        for number, word in enumerate(("", "HELD, THIS WAY", "held", "WON")):
            with self.subTest(word), self.assertRaises(news.Refused):
                news.entry(made.crashed(self.room / str(number), word=word), 1, SLOT)

    def test_a_loss_that_the_files_show_is_lost_whatever_the_counters_say(self):
        other = made.rows(2024).replace(made.RUN, "0" * 16)
        rows = made.rows(2024).splitlines(keepends=True)
        for number, (more, files) in enumerate((
                (dict(asks=made.rows(0, RESET)), {}), (dict(listens=made.rows(0, NO_LINE)), {}), (dict(its_load=made.load(rows=2929)), {}), (dict(its_load=made.load(wrong=1)), {}),
                (dict(its_load=dict(confirmed=356, end="TimeoutError('timed out')", processes=1)), {}), (dict(its_load=made.load(processes=2)), {}),
                (dict(asks=other), {}), (dict(asks="".join(rows[:50]) + "".join(other.splitlines(keepends=True)[50:])), {}), (dict(asks="".join(rows[:50] + rows[51:])), {}),
                (dict(asks=made.rows(2024).replace(" 3 0\n", " 3 1\n", 1)), {}),
                ({}, {"load/word.txt": "LOST 1 number\n"}), ({}, {"second-count.txt": "LOST: the machine\nLOST\n"}), ({}, {"third-count.txt": "a line\nLOST panic 1, asks TCP reset\n"}))):
            folder = made.crashed(self.room / str(number), **more)
            for name, text in files.items():
                (folder / name).write_text(text, encoding="utf-8")
            with self.subTest(number):
                for word in ("HELD", "NOT HELD: slot.py broke off"):
                    told = news.outcome(folder, word)
                    self.assertTrue(told.startswith("LOST: ") and told.endswith(word), told)
                self.assertTrue(news.outcome(folder, "NOT BEGUN: x").startswith("LOST: "))

    def test_without_a_crash_nothing_is_lost_by_one(self):
        for number, (more, crash) in enumerate((({}, False), ({"ordered.txt": "12:00\n"}, False), ({"ordered.txt": "12:00\n", "sent.txt": "12:00\n"}, False), ({"panicked.txt": "12:00\n"}, True), ({"panics.txt": "1 2 A\n"}, True), ({"console-A.txt": "[ 1.0] Kernel panic - not syncing: x\n"}, True),
                                                ({"console-A.txt": "[ 1.0] ---[ end Kernel panic - not syncing: x ]---\n"}, False), ({"../7.panics": "1 2 A\n"}, True))):
            folder = made.crashed(self.room / ("7" if "../7.panics" in more else str(number)), asks=made.rows(0, RESET), panics=0, console=[])
            for name, text in more.items():
                (folder / name).write_text(text, encoding="utf-8")
            self.assertEqual(news.outcome(folder, "NOT HELD: x").startswith("LOST: "), crash, more)

    def test_a_round_whose_order_was_sent_is_never_called_not_begun(self):
        for number, (files, want) in enumerate((((), "NOT BEGUN"), (("ordered.txt",), "NOT BEGUN"), (("ordered.txt", "sent.txt"), "NOT HELD"), (("ordered.txt", "sent.txt", "panicked.txt"), "LOST"))):
            folder = made.crashed(self.room / str(number), its_load=made.load(rows=2929), panics=0, console=[])
            for name in files:
                (folder / name).write_text("12:00\n", encoding="utf-8")
            self.assertEqual(news.outcome(folder, "NOT BEGUN: x").split(":")[0], want, files)
            self.assertEqual((news.crashed(folder), news.panicked(folder)), ("sent.txt" in files, "panicked.txt" in files))

    def test_only_an_error_of_the_connection_is_the_end_of_one(self):
        errors = ("ConnectionResetError: [Errno 104] Connection reset by peer", "ConnectionError: closed by the other side", "ConnectionError: no line came until the end", "BrokenPipeError: [Errno 32] Broken pipe",
                  "TimeoutError: timed out", "OSError: [Errno 113] No route to host")
        others = ("x", "stopped", "UnicodeDecodeError: 'utf-8' codec can't decode byte", "ValueError: x", "NotConnectionError: x", "ConnectionResetError", "12 13 no line")
        for number, text in enumerate((*errors, *others)):
            folder = made.crashed(self.room / str(number), asks=made.rows(0, (text, 10)))
            self.assertEqual(news.loss(folder) is not None, text in errors, text)
        for number, end in enumerate(("TimeoutError('timed out')", "EOFError('closed by the other side')", "ConnectionResetError(104, 'x')", "ValueError('another answer')", "x")):
            folder = made.crashed(self.room / f"load-{number}", its_load=dict(confirmed=356, end=end, processes=1))
            self.assertEqual(news.loss(folder) is not None, number < 3, end)

    def test_a_recording_with_a_row_that_was_cut_or_is_none_breaks_nothing(self):
        good = made.rows(2024)
        for number, (text, loss) in enumerate(((good[:-30], None), (good + "123 456", None), (good + "123 456\n", None), ("x\n" + good, None), (good + "\n", None), (made.rows(0, RESET) + "12", RESET))):
            folder = made.crashed(self.room / str(number), asks=text)
            self.assertEqual(bool(news.loss(folder)), bool(loss), repr(text[-40:]))
            if not loss:
                self.assertIsNone(news.measured(folder)["connections_open"])

    def test_without_a_loss_in_the_files_the_word_stays(self):
        folder = made.crashed(self.room / "round", its_load=made.load(direct=0))
        self.assertIsNone(news.loss(made.crashed(self.room / "whole")))
        self.assertEqual(news.outcome(folder, "NOT HELD: x"), "NOT HELD: x")
        (self.room / "empty").mkdir()
        self.assertEqual(news.outcome(self.room / "empty", "NOT HELD: x"), "NOT HELD: x")

    def test_an_entry_with_a_loss_in_its_numbers_has_to_say_lost(self):
        good = news.entry(made.crashed(self.room / "round"), 1, SLOT)
        for more in (dict(connections_open=2), dict(confirmed_missing=1)):
            news.check(good | more | dict(result="LOST"))
            with self.assertRaises(news.Refused):
                news.check(good | more | dict(result="NOT HELD"))
        news.check(good | dict(result="NOT HELD", connections_open=None, confirmed_missing=None))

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

    def test_what_looks_like_an_address_a_name_or_a_key_is_found_in_a_line_that_the_first_wall_would_let_through(self):
        for text in ("192.0.2.7", "addr:192.0.2.7", "192-0-2-7", "ip-192-0-2-7", "2001:db8::7", "addr:2001:db8::7", "host=2001:db8:0:0:0:0:0:7", "::1", "02:ff:00:00:01:02", "02ff.0000.0102", "db.example.org",
                     "db_1.example.org", "host:db-1.example.org", "_x.example.org", "c0000207", "3221225991", "ssh-ed25519 AAAA"):
            self.assertIsNotNone(news.forbidden(f"[ 1.0] Kernel panic - not syncing: no root at {text}"), text)
        for line in made.SHOWN:
            self.assertIsNone(news.forbidden(line), line)

    def test_the_reason_never_has_the_word_itself(self):
        try:
            news.check(self.good | dict(console=["[ 1.0] Kernel panic - not syncing: secret-host"]))
        except news.Refused as no:
            self.assertNotIn("secret-host", str(no))
        else:
            self.fail("it was taken")


if __name__ == "__main__":
    unittest.main()
