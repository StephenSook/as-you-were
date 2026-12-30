# SPDX-License-Identifier: Apache-2.0
"""now.json out of the plan and the judged rounds: its states, the rules that stop the crashes, and that no round can go away again."""
import contextlib
import copy
import io
import json
import os
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import made  # noqa: E402
import news  # noqa: E402
import now  # noqa: E402
import plan  # noqa: E402
from test_news import Room  # noqa: E402

PLAN = plan.read()
SLOTS = PLAN["slots"]
AT = [plan.seconds(slot) for slot in SLOTS]
MINUTE, HOUR = 60, 3600
LOST_LOAD = dict(confirmed=356, end="TimeoutError('timed out')", gap=dict(start=1.0, end=1.1, before=1), processes=1)
EXAMPLE = Path(__file__).resolve().parents[2] / "site/tests/live-example.json"
STOPPED = EXAMPLE.with_name("live-stopped.json")


class Live(Room):
    def setUp(self):
        super().setUp()
        self.live = self.room / "live"
        self.live.mkdir()

    def sign(self, at):
        (self.live / "signer").touch()
        os.utime(self.live / "signer", (at, at))

    def round(self, n, word="HELD", **more):
        folder = self.live / f"rounds/round-{n}"
        made.not_begun(folder) if word == "NOT BEGUN" else made.crashed(folder, word=word, **more)
        (self.live / f"rounds/round-{n}.begun").touch()
        (folder / "entry.json").write_text(json.dumps(news.entry(folder, n, SLOTS[n - 1])), encoding="utf-8")

    def words(self, *words):
        for n, word in enumerate(words, 1):
            self.round(n, word)

    def build(self, at):
        its = now.build(self.live, PLAN, at)
        now.check(its)
        return its


class States(Live):
    def test_before_the_first_slot(self):
        self.sign(AT[0] - HOUR)
        self.assertEqual(self.build(AT[0] - HOUR), dict(schema=1, at_utc="2027-01-01T11:00:00Z", state="live", stopped=None, lost=0, playing=None, judging=None, rounds=[]))

    def test_two_rounds_and_one_that_is_lost_stay_in_their_order(self):
        self.words("HELD", "LOST", "HELD")
        self.sign(AT[2] + 10 * MINUTE)
        its = self.build(AT[2] + 10 * MINUTE)
        self.assertEqual([(one["slot_utc"], one["result"]) for one in its["rounds"]], list(zip(SLOTS, ("HELD", "LOST", "HELD"))))
        self.assertEqual((its["state"], its["stopped"], its["lost"]), ("live", None, 1))

    def test_paused_when_the_signer_does_not_answer(self):
        self.assertEqual(self.build(AT[0])["state"], "paused")
        for age, state in ((0, "live"), (now.SIGNS, "live"), (now.SIGNS + 1, "paused"), (8 * HOUR, "paused"), (-30, "live"), (-HOUR, "paused")):
            self.sign(AT[1] - age)
            self.assertEqual(self.build(AT[1])["state"], state, age)

    def test_ended_at_the_end_and_after_the_last_round(self):
        end = plan.seconds(PLAN["ends_utc"])
        self.sign(end - 1)
        self.assertEqual(self.build(end - 1)["state"], "live")
        self.assertEqual(self.build(end)["state"], "ended")
        self.round(33)
        self.assertEqual(self.build(AT[32] + 10 * MINUTE)["state"], "ended")

    def begin(self, n):
        (self.live / "rounds").mkdir(exist_ok=True)
        (self.live / f"rounds/round-{n}.begun").touch()

    def told(self, at):
        its = self.build(at)
        return its["playing"], [one["result"] for one in its["rounds"]]

    def test_a_round_is_played_from_its_moment_until_it_has_its_word(self):
        self.round(1)
        self.begin(2)
        self.assertEqual(self.told(AT[1] - 1), (None, ["HELD"]))  # It is made ready, and nothing has crashed yet.
        self.assertEqual(self.told(AT[1]), (SLOTS[1], ["HELD"]))
        self.assertEqual(self.told(AT[1] + now.OVER - 1), (SLOTS[1], ["HELD"]))
        self.assertEqual(self.told(AT[1] + now.OVER), (None, ["HELD", "NOT HELD"]))
        for path in (self.live / "safety.txt", self.live / "rounds/round-2.told.json"):
            path.unlink()
        self.round(2, "LOST")
        self.assertEqual(self.told(AT[1] + 10 * MINUTE), (None, ["HELD", "LOST"]))

    def test_a_slot_that_was_never_begun_is_not_played(self):
        self.round(1)
        self.assertEqual(self.told(AT[1] + 10 * MINUTE), (None, ["HELD"]))

    def test_once_it_has_ended_nothing_is_played_and_the_round_without_a_word_is_judged(self):
        self.round(1)
        self.begin(2)
        self.sign(AT[1] + 10 * MINUTE)
        before = self.build(AT[1] + 10 * MINUTE)
        self.assertEqual((before["state"], before["playing"], before["judging"]), ("live", SLOTS[1], None))
        now.unsafe(self.live, "hardware")
        its = self.build(AT[1] + 11 * MINUTE)
        self.assertEqual((its["state"], its["playing"], its["judging"]), ("ended", None, SLOTS[1]))
        now.check(its, before)  # The stop goes out at once, though a crash that was public has no word yet.
        self.round(2, "LOST")
        after = self.build(AT[1] + 16 * MINUTE)
        self.assertEqual((after["playing"], after["judging"], after["rounds"][-1]["result"]), (None, None, "LOST"))
        now.check(after, its)

    def test_the_stopped_example_that_the_tests_of_the_page_read_is_what_this_program_makes(self):
        self.words("HELD")
        for n in (2, 3):
            self.round(n, "LOST", its_load=LOST_LOAD)
        its = self.build(AT[3] + 10 * MINUTE)
        self.assertEqual((its["stopped"], [one["result"] for one in its["rounds"]]), (now.ROW, ["HELD", "LOST", "LOST"]))
        self.assertEqual(its, json.loads(STOPPED.read_text(encoding="utf-8")))

    def test_the_example_that_the_tests_of_the_page_read_is_what_this_program_makes(self):
        self.round(1)
        self.round(2, "LOST", its_load=LOST_LOAD)
        self.round(3, "NOT HELD", its_load=made.load(gap=dict(start=1000.0, end=1003.5, before=9)))
        self.round(4, "NOT BEGUN")
        self.begin(5)
        self.sign(AT[4] + 10 * MINUTE)
        self.assertEqual(self.build(AT[4] + 10 * MINUTE), json.loads(EXAMPLE.read_text(encoding="utf-8")))

    def test_a_round_that_was_begun_and_never_judged_is_not_held(self):
        (self.live / "rounds").mkdir()
        (self.live / "rounds/round-1.begun").touch()
        self.assertEqual(self.build(AT[0] + now.OVER)["rounds"], [news.bare("NOT HELD", 1, SLOTS[0])])

    def test_an_entry_that_cannot_be_read_hides_no_loss_and_is_never_held(self):
        for n, (word, result) in enumerate((("LOST", "LOST"), ("HELD", "NOT HELD"), ("NOT BEGUN", "NOT BEGUN")), 1):
            self.round(n, word)
            path = self.live / f"rounds/round-{n}/entry.json"
            path.write_text(path.read_text().replace("connections_total", "x"), encoding="utf-8")
            self.assertEqual(self.build(AT[3])["rounds"][-1], news.bare(result, n, SLOTS[n - 1]))

    def test_a_round_that_broke_off_before_its_moment_is_told_from_then_on_and_its_stop_at_once(self):
        self.round(1, "NOT BEGUN")
        now.unsafe(self.live, "protected")
        its = self.build(AT[0] - 5 * MINUTE)
        self.assertEqual((its["rounds"], its["state"], its["stopped"]), ([], "ended", f"{now.FAILED}: {now.SAFETY['protected']}"))
        self.assertEqual([one["result"] for one in self.build(AT[0])["rounds"]], ["NOT BEGUN"])

    def test_a_round_without_an_entry_that_can_be_read_ends_all(self):
        self.round(1)
        (self.live / "rounds/round-1/entry.json").write_text("{", encoding="utf-8")
        self.sign(AT[1])
        self.assertEqual(self.build(AT[1])["stopped"], f"{now.FAILED}: {now.SAFETY['broke']}")
        for path in (self.live / "rounds/round-1/entry.json", self.live / "rounds/round-1.told.json", self.live / "safety.txt"):
            path.unlink()
        self.assertIsNone(self.build(AT[0] + now.OVER - 1)["stopped"])
        self.assertEqual(self.build(AT[0] + now.OVER)["stopped"], f"{now.FAILED}: {now.SAFETY['broke']}")

    def test_an_entry_for_another_slot_is_not_taken_as_it_is(self):
        self.round(1)
        path = self.live / "rounds/round-1/entry.json"
        path.write_text(path.read_text().replace("T12:00", "T14:00"), encoding="utf-8")
        self.assertEqual(self.build(AT[3])["rounds"], [news.bare("NOT HELD", 1, SLOTS[0])])


    def test_a_round_that_nobody_finished_is_lost_when_its_files_show_it(self):
        for n, more in enumerate((dict(its_load=made.load(rows=2929)), {}), 1):
            made.crashed(self.live / f"rounds/round-{n}", **more)
            (self.live / f"rounds/round-{n}/word.txt").unlink()
            (self.live / f"rounds/round-{n}.begun").touch()
        its = self.build(AT[1] + now.OVER)
        self.assertEqual([one["result"] for one in its["rounds"]], ["LOST", "NOT HELD"])
        self.assertEqual(its["stopped"], f"{now.FAILED}: {now.SAFETY['broke']}")

    def test_a_round_that_ended_before_any_order_is_not_lost(self):
        folder = made.crashed(self.live / "rounds/round-1", asks="1 2 1 ConnectionResetError: [Errno 104] Connection reset by peer\n", panics=0, console=[])
        (folder / "word.txt").unlink()
        (self.live / "rounds/round-1.begun").touch()
        self.assertEqual(self.build(AT[0] + now.OVER)["rounds"][0]["result"], "NOT HELD")

    def test_what_was_told_of_such_a_round_stays_when_something_comes_later(self):
        made.crashed(self.live / "rounds/round-1", word="")
        (self.live / "rounds/round-1.begun").touch()
        first = self.build(AT[0] + now.OVER)
        (self.live / "rounds/round-1/entry.json").write_text(json.dumps(news.bare("LOST", 1, SLOTS[0])), encoding="utf-8")
        now.check(self.build(AT[0] + now.OVER + 300), first)


class Stops(Live):
    def why(self, *words):
        return now.stopped([dict(result=word) for word in words], self.live)

    def test_two_losses_in_a_row(self):
        self.assertEqual(self.why("HELD", "LOST", "LOST"), now.ROW)
        self.assertIsNone(self.why("LOST", "HELD", "LOST"))

    def test_only_a_held_round_ends_a_row_of_losses(self):
        self.assertEqual(self.why("LOST", "NOT HELD", "LOST"), now.ROW)
        self.assertEqual(self.why("LOST", "NOT BEGUN", "LOST"), now.ROW)

    def test_three_losses_in_all(self):
        self.assertIsNone(self.why("LOST", "HELD", "LOST", "HELD"))
        self.assertEqual(self.why("LOST", "HELD", "LOST", "HELD", "HELD", "LOST"), now.ALL)

    def test_a_stop_stays_whatever_comes_after_it(self):
        self.assertEqual(self.why("LOST", "LOST", "HELD", "HELD"), now.ROW)

    def test_other_words_are_no_losses(self):
        self.assertIsNone(self.why(*["NOT HELD"] * 5, *["NOT BEGUN"] * 5))

    def test_a_failed_safety_check_stops_and_stays(self):
        for name, text in now.SAFETY.items():
            now.unsafe(self.live, name)
            self.assertEqual(self.why("HELD"), f"a safety check failed: {text}")
            (self.live / "safety.txt").unlink()
        (self.live / "safety.txt").write_text("something else at 192.0.2.7\n", encoding="utf-8")
        self.assertEqual(self.why("HELD"), "a safety check failed")

    def test_a_file_that_cannot_be_read_stops_too(self):
        (self.live / "safety.txt").mkdir()
        self.assertEqual(self.why("HELD"), now.FAILED)

    def test_a_link_that_leads_nowhere_stops_too(self):
        try:
            (self.live / "safety.txt").symlink_to(self.live / "nowhere")
        except OSError:
            self.skipTest("this computer makes no links")
        self.assertEqual(self.why("HELD"), now.FAILED)

    def test_the_first_safety_check_that_failed_is_the_reason(self):
        now.unsafe(self.live, "port")
        now.unsafe(self.live, "hardware")
        self.assertIn(now.SAFETY["port"], self.why())

    def test_a_stopped_page_is_ended_and_says_why(self):
        self.words("LOST", "LOST")
        self.sign(AT[2])
        its = self.build(AT[2])
        self.assertEqual((its["state"], its["stopped"], its["lost"], len(its["rounds"])), ("ended", now.ROW, 2, 2))


class Check(Live):
    def setUp(self):
        super().setUp()
        self.words("HELD", "LOST")
        self.sign(AT[2])
        self.good = self.build(AT[2])

    def refused(self, old=None, **more):
        with self.assertRaises(news.Refused, msg=str(more)):
            now.check(copy.deepcopy(self.good) | more, old)

    def test_the_fields_and_their_types(self):
        for more in (dict(note=1), dict(schema=2), dict(schema=True), dict(schema=1.0), dict(at_utc="now"), dict(at_utc=None), dict(state="Live"), dict(state=None), dict(stopped="because of 192.0.2.7"), dict(stopped=""),
                     dict(lost=0), dict(lost=2), dict(lost=True), dict(lost=1.0), dict(playing=0), dict(playing=""), dict(playing="2027-01-01T16:00:01Z"), dict(rounds=None), dict(rounds={}), dict(rounds=[{}])):
            self.refused(**more)
        for name in self.good:
            with self.assertRaises(news.Refused):
                now.check({key: value for key, value in self.good.items() if key != name})
        with self.assertRaises(news.Refused):
            now.check([self.good])

    def test_what_is_stopped_is_ended(self):
        self.refused(stopped=now.ROW)
        now.check(self.good | dict(stopped=now.ROW, state="ended"))

    def test_rounds_are_those_of_the_plan_each_once_and_in_order(self):
        one, two = self.good["rounds"]
        self.refused(rounds=[two, one])
        self.refused(rounds=[two, two], lost=2)
        self.refused(rounds=[one | dict(slot_utc="2027-01-01T13:00:00Z"), two])
        self.refused(rounds=[one | dict(files="results/live-1/round-3"), two])

    def test_a_round_of_a_time_that_is_not_there_yet_is_refused(self):
        self.refused(at_utc="2027-01-01T13:59:59Z")

    def test_the_round_that_is_played_is_the_one_after_all_that_have_a_word(self):
        now.check(self.good | dict(playing=SLOTS[2]))
        for slot in (SLOTS[0], SLOTS[1], SLOTS[3]):  # Two have a word, and the time of the last one is not there yet.
            self.refused(playing=slot)

    def test_nothing_is_played_in_a_file_that_has_ended_and_nothing_is_only_judged_in_another(self):
        ended = dict(state="ended", stopped=now.ROW)
        now.check(self.good | ended | dict(judging=SLOTS[2]))
        self.refused(**ended, playing=SLOTS[2])
        for state in ("live", "paused"):
            self.refused(state=state, judging=SLOTS[2])
        for slot in (0, "", "2027-01-01T16:00:01Z", SLOTS[0], SLOTS[1], SLOTS[3]):
            self.refused(**ended, judging=slot)

    def test_a_crash_that_was_public_does_not_go_away(self):
        old, later = self.good | dict(playing=SLOTS[2]), dict(at_utc="2027-01-01T17:00:00Z")
        now.check(old | later, old)
        now.check(old | later | dict(playing=None, rounds=[*old["rounds"], news.bare("NOT HELD", 3, SLOTS[2])]), old)
        self.refused(old, **later)
        ended = dict(state="ended", stopped=now.ROW)
        self.refused(old, **later, **ended)
        now.check(old | later | ended | dict(playing=None, judging=SLOTS[2]), old)
        self.refused(self.good | ended | dict(judging=SLOTS[2]), **later, **ended)

    def test_a_round_that_was_public_stays_as_it_was(self):
        old = self.good
        later = dict(at_utc="2027-01-01T17:00:00Z")
        now.check(old | later, old)
        self.refused(old, **later, rounds=old["rounds"][:1], lost=0)
        self.refused(old, **later, rounds=[old["rounds"][0], news.bare("NOT HELD", 2, SLOTS[1])], lost=0)
        self.refused(old, at_utc="2027-01-01T15:59:59Z")
        for other in ({}, [], old | dict(lost=0)):
            self.refused(other, **later)

    def test_a_stop_that_was_public_stays(self):
        old = self.good | dict(stopped=now.ROW, state="ended")
        self.refused(old, at_utc="2027-01-01T17:00:00Z")


class Program(Live):
    def run_it(self, *words, **more):
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said), unittest.mock.patch.dict(os.environ, LIVE=str(self.live), **more):
            try:
                code = now.main(list(words))
            except SystemExit as end:
                code = end.code
        return code, said.getvalue()

    def test_build_writes_a_file_that_check_takes(self):
        self.words("HELD")
        with unittest.mock.patch("now.time.time", lambda: AT[1]):
            self.assertEqual(self.run_it("build")[0], 0)
        its = json.loads((self.live / "now.json").read_text(encoding="utf-8"))
        self.assertEqual(its["rounds"][0]["result"], "HELD")

    def test_two_at_once_do_not_write_into_one_file(self):
        real, seen = os.replace, []

        def other(new, to):  # Another one is at the same place right now, and it ends first.
            seen.append(Path(new).name)
            if len(seen) == 1:
                self.assertEqual(self.run_it("build")[0], 0)
            real(new, to)
        with unittest.mock.patch("now.time.time", lambda: AT[1]), unittest.mock.patch("now.os.replace", other):
            self.assertEqual(self.run_it("build")[0], 0)
        self.assertEqual(len(set(seen)), 2)
        self.assertEqual([path.name for path in self.live.glob("now.json*")], ["now.json"])

    def test_check_says_no_with_2_and_never_the_word_itself(self):
        self.words("HELD")
        good = now.build(self.live, PLAN, AT[1])
        (self.live / "now.json").write_text(json.dumps(good), encoding="utf-8")
        self.assertEqual(self.run_it("check", str(self.live / "now.json"))[0], 0)
        good["rounds"][0]["console"][1] = "[ 1.0] Kernel panic - not syncing: secret-host"
        (self.live / "now.json").write_text(json.dumps(good), encoding="utf-8")
        code, said = self.run_it("check", str(self.live / "now.json"))
        self.assertEqual(code, 2)
        self.assertNotIn("secret-host", said)
        twice = json.dumps(now.build(self.live, PLAN, AT[1])).replace('"lost": 0', '"lost": 7, "lost": 0')
        self.assertIn("7", twice)
        for text in ("", "[", "null", '{"schema": 1, "schema": 1}', twice):
            (self.live / "now.json").write_text(text, encoding="utf-8")
            self.assertEqual(self.run_it("check", str(self.live / "now.json"))[0], 2, text)

    def test_a_private_word_is_refused_and_ends_all_later_crashes(self):
        self.words("HELD")
        good = now.build(self.live, PLAN, AT[1])
        line = "[ 1.0] Kernel panic - not syncing: "
        clean = json.dumps(good)
        planted = [clean.replace(json.dumps(made.SHOWN[1]), json.dumps(line + words)) for words in ("secret-host", "SECRET-host", "the blue harbor", "at North pier nine", "mysecret-hostname", "ip=198.18.7.9::", "sec\x1b[31mret-host")]
        for text in (*planted, clean[:-1] + ', "secret-host": 1}', "secret-host", '{"schema": "secret-host", ' + clean[1:]):
            (self.live / "now.json").write_text(text, encoding="utf-8")
            code, said = self.run_it("check", str(self.live / "now.json"))
            self.assertEqual(code, 2, said)
            self.assertNotRegex(said.lower(), "secret|harbor|pier|198")
            self.assertEqual((self.live / "safety.txt").read_text(encoding="utf-8"), "private\n", text[:60])
            self.assertIn(now.SAFETY["private"], now.stopped([], self.live))
            (self.live / "safety.txt").unlink()
        (self.live / "now.json").write_text(clean, encoding="utf-8")
        self.assertEqual(self.run_it("check", str(self.live / "now.json"))[0], 0)
        self.assertFalse((self.live / "safety.txt").exists())

    def test_an_entry_with_a_private_word_goes_out_as_its_word_alone_and_ends_all_later_crashes(self):
        self.words("LOST")
        path = self.live / "rounds/round-1/entry.json"
        path.write_text(path.read_text(encoding="utf-8").replace("sysrq: Trigger a crash", "sysrq: Trigger a crash on Blue Harbor"), encoding="utf-8")
        with unittest.mock.patch("now.time.time", lambda: AT[1]):
            self.assertEqual(self.run_it("build")[0], 0)
        its = json.loads((self.live / "now.json").read_text(encoding="utf-8"))
        self.assertEqual((its["rounds"], its["stopped"]), ([news.bare("LOST", 1, SLOTS[0])], f"{now.FAILED}: {now.SAFETY['private']}"))

    def test_without_the_list_of_private_words_nothing_is_built_or_checked(self):
        self.words("HELD")
        (self.live / "now.json.good").write_text(json.dumps(now.build(self.live, PLAN, AT[1])), encoding="utf-8")
        for how in ("empty", "missing", "words", "unset"):
            if how == "empty":
                self.list("")
            elif how == "missing":
                self.list(None)
            elif how == "words":
                self.list("secret-host\n")
            else:
                del os.environ["PRIVATE_HASHES"]
            for words in (["build"], ["check", str(self.live / "now.json.good")]):
                code, said = self.run_it(*words)
                self.assertIn("PRIVATE_HASHES", str(code) + said)
                self.assertNotIn(code, (0, None))
        # Nothing was wrong with the news, so no crash is given up for that.
        self.assertFalse((self.live / "now.json").exists() or (self.live / "safety.txt").exists())


if __name__ == "__main__":
    unittest.main()
