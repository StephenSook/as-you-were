# SPDX-License-Identifier: Apache-2.0
"""One crash at its moment, played without a server: what it asks before it, what it refuses, and which word comes out. The programs of the
round are the small ones of made.py, and the clock is one that only goes when somebody waits."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import made  # noqa: E402
import news  # noqa: E402
import now  # noqa: E402
import plan  # noqa: E402
import slot  # noqa: E402
from test_news import Room  # noqa: E402

PLAN = plan.read()
SLOTS = PLAN["slots"]
AT = [plan.seconds(one) for one in SLOTS]
# On Windows `bash` alone is that of another system, which does not know these folders.
BASH = "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else "bash"


class Played(Room):
    def setUp(self):
        super().setUp()
        self.live, self.state = self.room / "live", self.room / "state"
        self.live.mkdir()
        (self.state / "metal-2").mkdir(parents=True)
        (self.state / "metal-2/console.txt").write_text("what was said before\n", encoding="utf-8")
        self.programs = made.programs(self.room / "programs")
        self.ready = self.room / "ready.sh"
        self.ready.write_text('echo "a usual start" >> "$LIVE/ready.txt"\n', encoding="utf-8", newline="\n")
        self.at, self.signing = AT[0] - slot.LEAD, True
        self.sign()
        self.freeze()
        environ = dict(LIVE=str(self.live), PROGRAMS=str(self.programs), AYW_STATE=str(self.state), READY=self.ready.as_posix())
        for one in (mock.patch.dict(os.environ, environ), mock.patch.object(slot, "clock", lambda: self.at), mock.patch.object(slot, "sleep", self.sleep), mock.patch.object(slot, "BASH", BASH),
                    mock.patch.object(slot, "FROZEN", self.room / "frozen.txt"), mock.patch.object(slot, "print", lambda *words, **more: None, create=True)):
            one.start()
            self.addCleanup(one.stop)

    def freeze(self):
        (self.room / "frozen.txt").write_text("".join(f"{hashlib.sha256((self.programs / name).read_bytes()).hexdigest()}  {name}\n" for name in made.SMALL), encoding="utf-8")

    def sign(self):
        if self.signing:
            (self.live / "signer").touch()
            os.utime(self.live / "signer", (self.at, self.at))

    def sleep(self, seconds):
        self.assertGreater(seconds, 0)
        self.at += seconds
        self.sign()

    def play(self, n=1):
        return slot.play(SLOTS[n - 1], self.live, self.programs, PLAN)

    def entry(self, n=1):
        one = json.loads((self.live / f"rounds/round-{n}/entry.json").read_text(encoding="utf-8"))
        news.check(one)
        return one

    def word(self, n=1):
        return (self.live / f"rounds/round-{n}/word.txt").read_text(encoding="utf-8").strip()

    def rounds(self):
        path = self.programs / "played.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def judged(self, *words):
        """Rounds that were played before."""
        for n, word in enumerate(words, 1):
            folder = made.crashed(self.live / f"rounds/round-{n}", word=word)
            folder.with_name(folder.name + ".begun").touch()
            (folder / "entry.json").write_text(json.dumps(news.entry(folder, n, SLOTS[n - 1])), encoding="utf-8")


class One(Played):
    def test_a_held_round_has_one_crash_at_its_moment(self):
        self.assertEqual(self.play(), 0)
        self.assertEqual((self.word(), self.entry()["result"]), ("HELD", "HELD"))
        its, = self.rounds()
        out = self.live / "rounds/round-1"
        self.assertEqual(its["words"], ["row", str(out), "--server", "2", "--caller", "192.0.2.1", "--last", str(AT[0] + slot.LATE), "--beacon", f"{out}.beacon", "--crashes", "1"])
        self.assertEqual((its["processor"], its["most"], its["orders"]), (5, 33, str(self.live / "orders.txt")))
        self.assertEqual({name: its["its"][name] for name in ("last_order", "most_crashes", "processors", "filled_in")}, dict(last_order=AT[32] + slot.LATE, most_crashes=33, processors=16, filled_in="a day"))
        self.assertLessEqual(its["its"]["last_begin"], its["its"]["last_order"])
        self.assertEqual((self.programs / "asked.txt").read_text().split(), [str(plan.beacon(SLOTS[0]))])
        self.assertEqual(self.at, AT[0] - slot.BEGIN)

    def test_all_that_was_said_is_kept_with_the_round(self):
        self.play()
        out = self.live / "rounds/round-1"
        for name in ("said.txt", "panics.txt", "second-count.txt", "whole.txt", "third-count.txt", "third-count-repaired.txt", "draw.txt", "console-A.txt", "word.txt", "entry.json"):
            self.assertGreater((out / name).stat().st_size, 0, name)
        self.assertEqual((out / "whole.txt").read_text().strip(), "after 1 crashes")
        self.assertEqual(sorted(one.name for one in (self.live / "rounds").iterdir()), ["round-1", "round-1.begun", "round-1.ready.txt"])

    def test_a_lost_round_is_told(self):
        made.says(self.programs, rc=1, count=[1, "LOST: the machine\nLOST"], third="LOST panic 1", its=1)
        self.assertEqual(self.play(), 1)
        self.assertTrue(self.word().startswith("LOST: the loop 1, the second counter 1"))
        self.assertEqual(self.entry()["result"], "LOST")
        self.assertIsNone(now.stopped([self.entry()], self.live))

    def test_held_by_the_counters_and_not_by_the_files_is_not_held(self):
        shutil.rmtree(self.programs / "made")
        made.crashed(self.programs / "made", its_load=made.load(rows=2929))
        self.assertEqual(self.play(), 1)
        self.assertEqual((self.entry()["result"], self.entry()["confirmed_missing"]), ("NOT HELD", 1))
        self.assertTrue(self.word().startswith("NOT HELD: "))

    def test_a_program_that_ends_before_it_made_anything_did_not_begin(self):
        made.says(self.programs, breaks="before", panics="")
        self.assertEqual(self.play(), 3)
        self.assertEqual(self.entry(), news.bare("NOT BEGUN", 1, SLOTS[0]))

    def test_a_program_that_hangs_is_ended_and_the_round_is_not_held(self):
        made.says(self.programs, breaks="hangs")
        with mock.patch.object(slot, "LONGEST", 3):
            self.assertEqual(self.play(), 1)
        self.assertEqual(self.entry()["result"], "NOT HELD")
        self.assertEqual(len(self.entry()["console"]), len(made.SHOWN))

    def test_without_the_loops_own_copy_the_console_is_read_from_where_the_round_began(self):
        (self.programs / "made/console-A.txt").unlink()
        text = "\r\n".join(made.CONSOLE) + "\r\n"
        with mock.patch.object(slot, "loop", side_effect=lambda *words: ((self.state / "metal-2/console.txt").open("a", newline="").write(text), slot_loop(*words))[1]):
            self.assertEqual(self.play(), 0)
        self.assertNotIn("before", (self.live / "rounds/round-1/console-A.txt").read_text())
        self.assertEqual(self.entry()["console"], made.SHOWN)


OPEN = "NOT BEGUN in round 1: THE PORT prt_1 IS STILL OPEN TO OTHERS, release it by hand\n0 of 1 rounds, stopped"


class After(Played):
    """Whether another crash may ever come. It is asked as soon as the round's program has ended, and every doubt says no."""

    def stopped(self, name):
        """The reason is written down, now.json says it, and the next slot is not played."""
        self.assertEqual((self.live / "safety.txt").read_text(encoding="utf-8").strip(), name)
        its = now.build(self.live, PLAN, self.at)
        now.check(its)
        self.assertEqual((its["state"], its["stopped"]), ("ended", f"{now.FAILED}: {now.SAFETY[name]}"))
        before = len(self.rounds())
        self.at = AT[1] - slot.LEAD
        self.sign()
        with self.assertRaises(slot.Stopped):
            self.play(2)
        self.assertEqual(len(self.rounds()), before)

    def anew(self):
        shutil.rmtree(self.live / "rounds")
        (self.live / "safety.txt").unlink()
        self.at = AT[0] - slot.LEAD
        self.sign()

    def test_a_held_round_and_a_lost_one_stop_nothing_by_themselves(self):
        self.play()
        made.says(self.programs, rc=1, said="LOST in round 1: x\n0 of 1 rounds, stopped", third="LOST panic 1")
        self.at = AT[1] - slot.LEAD
        self.sign()
        self.play(2)
        self.assertFalse((self.live / "safety.txt").exists())

    def test_a_fault_of_the_hardware(self):
        made.says(self.programs, rc=3, said="INVALID: a server died of the computer under it")
        self.play()
        self.stopped("hardware")

    def test_an_open_port(self):
        made.says(self.programs, rc=2, said=OPEN)
        self.play()
        self.stopped("port")

    def test_a_fault_of_the_hardware_is_seen_when_the_counting_breaks(self):
        made.says(self.programs, rc=3, said="INVALID: a server died of the computer under it")
        with mock.patch.object(slot, "counted", side_effect=OSError):
            self.play()
        self.stopped("hardware")

    def test_an_open_port_is_seen_when_the_counting_breaks(self):
        made.says(self.programs, rc=2, said=OPEN)
        with mock.patch.object(slot, "counted", side_effect=OSError):
            self.play()
        self.stopped("port")

    def test_an_open_port_is_seen_when_the_entry_cannot_be_written(self):
        made.says(self.programs, rc=2, said=OPEN)
        with mock.patch.object(slot, "finish", side_effect=OSError), self.assertRaises(OSError):
            self.play()
        self.stopped("port")

    def test_anything_unexpected_after_the_round_began(self):
        for name in ("counted", "loop"):
            with self.subTest(name):
                with mock.patch.object(slot, name, side_effect=OSError):
                    self.play()
                self.assertEqual(self.entry()["result"], "NOT HELD")
                self.stopped("broke")
                self.anew()

    def test_an_entry_that_cannot_be_written(self):
        with mock.patch.object(slot, "finish", side_effect=OSError), self.assertRaises(OSError):
            self.play()
        self.stopped("broke")

    def test_a_round_that_was_broken_off_from_outside(self):
        with mock.patch.object(slot, "counted", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.play()
        self.stopped("broke")

    def test_a_program_that_takes_too_long(self):
        made.says(self.programs, breaks="hangs")
        with mock.patch.object(slot, "LONGEST", 3), mock.patch.object(slot, "GRACE", 20, create=True):
            self.assertEqual(self.play(), 1)
        self.stopped("port")

    def test_a_program_that_a_signal_ended(self):
        for code in (-9, -15, -11, 124):
            with self.subTest(code):
                with mock.patch.object(slot, "loop", lambda *words: (slot_loop(*words), code)[1]):
                    self.play()
                self.stopped("port")
                self.anew()

    def test_a_port_of_which_nothing_is_known(self):
        made.says(self.programs, breaks="port")
        self.play()
        self.stopped("port")

    def test_a_program_that_ends_without_its_last_line(self):
        for breaks in ("before", "after"):
            with self.subTest(breaks):
                made.says(self.programs, breaks=breaks)
                self.play()
                self.stopped("broke")
                self.anew()

    def test_a_code_that_the_program_does_not_have(self):
        made.says(self.programs, rc=7)
        self.play()
        self.stopped("broke")

    def test_a_round_that_was_begun_and_has_no_entry(self):
        (self.live / "rounds").mkdir()
        (self.live / "rounds/round-1.begun").touch()
        self.at = AT[1] - slot.LEAD
        self.sign()
        with self.assertRaises(slot.Stopped):
            self.play(2)
        self.stopped("broke")


@unittest.skipUnless(os.name == "posix", "on Windows a program cannot be asked to end")
class ToldToEnd(Played):
    """A program that takes too long is asked first, and has time to put away what it made. This runs on Linux, as the server that asks does."""

    def gone(self):
        """Whether the program that it had started has ended too."""
        child = int((self.programs / "child.txt").read_text())
        for _ in range(50):
            try:
                if Path(f"/proc/{child}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z":
                    return True
            except OSError:
                return True
            time.sleep(0.1)
        return False

    def test_it_puts_away_what_it_made(self):
        made.says(self.programs, breaks="hangs")
        with mock.patch.object(slot, "LONGEST", 3), mock.patch.object(slot, "GRACE", 20, create=True):
            self.play()
        self.assertTrue((self.live / "rounds/round-1/put-away.txt").exists())
        self.assertIn("told to end", (self.live / "rounds/round-1/said.txt").read_text())
        self.assertTrue(self.gone())

    def test_when_slot_py_itself_is_told_to_end_the_round_ends_and_no_other_one_comes(self):
        self.addCleanup(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))
        made.says(self.programs, breaks="hangs")

        def later():
            while not (self.programs / "child.txt").exists():
                time.sleep(0.1)
            os.kill(os.getpid(), signal.SIGTERM)
        threading.Thread(target=later, daemon=True).start()
        with self.assertRaises(SystemExit):
            slot.main(["play", SLOTS[0]])
        self.assertTrue((self.live / "rounds/round-1/put-away.txt").exists())
        self.assertTrue(self.gone())
        self.assertTrue((self.live / "safety.txt").exists())
        self.at = AT[1] - slot.LEAD
        self.sign()
        self.assertEqual(slot.main(["play", SLOTS[1]]), 6)

    def test_one_that_does_not_listen_is_ended_after_that_time(self):
        made.says(self.programs, breaks="deaf")
        with mock.patch.object(slot, "LONGEST", 3), mock.patch.object(slot, "GRACE", 1, create=True):
            self.play()
        self.assertFalse((self.live / "rounds/round-1/put-away.txt").exists())
        self.assertEqual((self.live / "safety.txt").read_text().strip(), "port")
        self.assertTrue(self.gone())


class Before(Played):
    """What is asked before a crash. In each of these no round is played."""

    def tearDown(self):
        self.assertEqual(self.rounds(), [])

    def refused(self, kind, one=SLOTS[0]):
        with self.assertRaises(kind):
            slot.play(one, self.live, self.programs, PLAN)
        self.assertFalse((self.live / "ready.txt").exists())
        self.assertFalse(list(self.live.glob("rounds/*.begun")) if kind is not slot.Stopped else False)

    def test_a_moment_that_is_not_in_the_plan(self):
        for one in ("2027-01-01T12:30:00Z", "2027-01-04T06:00:00Z", "2026-12-31T12:00:00Z", "", "2027-01-01T12:00:00+00:00"):
            self.refused(slot.No, one)

    def test_too_early_and_too_late(self):
        for at in (AT[0] - slot.LEAD - 1, AT[0] - slot.LATEST + 1, AT[0], AT[1]):
            self.at = at
            self.sign()
            self.refused(slot.No)

    def test_after_the_end_of_the_page(self):
        self.at = plan.seconds(PLAN["ends_utc"])
        self.sign()
        self.refused(slot.No, SLOTS[-1])

    def test_my_computer_does_not_answer(self):
        self.signing, self.at = False, self.at + now.SIGNS + 1
        self.refused(slot.Paused)
        (self.live / "signer").unlink()
        self.refused(slot.Paused)
        self.assertEqual(now.build(self.live, PLAN, self.at)["state"], "paused")

    def test_a_stop_rule_holds(self):
        self.judged("LOST", "LOST")
        self.at = AT[2] - slot.LEAD
        self.sign()
        self.refused(slot.Stopped, SLOTS[2])
        self.refused(slot.Stopped, SLOTS[2])

    def test_a_safety_check_failed_before(self):
        now.unsafe(self.live, "hardware")
        self.refused(slot.Stopped)

    def not_begun(self, why):
        self.assertEqual(self.play(), 3)
        self.assertEqual(self.entry(), news.bare("NOT BEGUN", 1, SLOTS[0]))
        self.assertIn(why, self.word())

    def test_my_computer_stops_answering_right_before(self):
        self.ready.write_text('touch "$LIVE/ready.txt"\n', encoding="utf-8", newline="\n")
        real = slot.usual_start
        with mock.patch.object(slot, "usual_start", lambda *words: (real(*words), setattr(self, "signing", False))):
            self.not_begun("sign")
        self.assertEqual(now.build(self.live, PLAN, self.at)["state"], "paused")

    def test_a_program_that_was_changed_stops_all(self):
        (self.programs / "trial.py").write_text(made.TRIAL + "# x\n", encoding="utf-8")
        self.not_begun(now.SAFETY["programs"])
        self.assertFalse((self.live / "ready.txt").exists())
        self.assertIn(now.SAFETY["programs"], now.build(self.live, PLAN, self.at)["stopped"])

    def test_a_program_that_is_missing_or_an_empty_list_stops_all(self):
        (self.room / "frozen.txt").write_text("", encoding="utf-8")
        self.not_begun(now.SAFETY["programs"])

    def test_a_server_that_is_not_protected_stops_all(self):
        for text in (made.YES.replace(": yes", ": no"), made.YES.replace("status 0", "status 1"), ""):
            (self.programs / "status.txt").write_text(text, encoding="utf-8", newline="\n")
            shutil.rmtree(self.live / "rounds", ignore_errors=True)
            (self.live / "safety.txt").unlink(missing_ok=True)
            self.at = AT[0] - slot.LEAD
            self.sign()
            self.not_begun(now.SAFETY["protected"])
            self.assertIn(now.SAFETY["protected"], now.build(self.live, PLAN, self.at)["stopped"])

    def test_a_server_that_does_not_come_back_from_its_usual_start(self):
        self.ready.write_text("exit 1\n", encoding="utf-8", newline="\n")
        self.not_begun("usual start")
        self.assertIsNone(now.build(self.live, PLAN, self.at)["stopped"])

    def test_a_beacon_that_does_not_answer(self):
        made.says(self.programs, beacon=False)
        self.not_begun("beacon")
        self.assertGreater(len((self.programs / "asked.txt").read_text().split()), 3)

    def test_the_programs_say_that_no_round_begins_any_more(self):
        made.says(self.programs, may=4)
        self.not_begun("no round begins")

    def test_there_is_no_console(self):
        (self.state / "metal-2/console.txt").unlink()
        self.not_begun("console")


class Again(Played):
    def test_a_slot_is_played_once(self):
        self.assertEqual(self.play(), 0)
        self.at = AT[0] - slot.LEAD
        self.sign()
        with self.assertRaises(slot.No):
            self.play()
        self.assertEqual(len(self.rounds()), 1)

    def test_not_even_when_the_first_time_was_broken_off(self):
        with mock.patch.object(slot, "usual_start", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.play()
        with self.assertRaises(slot.No):
            self.play()
        self.assertEqual(self.rounds(), [])


class All(Played):
    def test_every_slot_in_its_turn_until_the_last(self):
        its = PLAN | dict(slots=SLOTS[:3])
        self.at = AT[0] - 5 * 3600
        self.sign()
        self.assertEqual(slot.every(self.live, self.programs, its), 0)
        self.assertEqual([self.entry(n)["result"] for n in (1, 2, 3)], ["HELD"] * 3)

    def test_what_is_past_is_not_made_up_for(self):
        self.at = AT[1]
        self.sign()
        slot.every(self.live, self.programs, PLAN | dict(slots=SLOTS[:3]))
        self.assertEqual([one.name for one in sorted(self.live.glob("rounds/*.begun"))], ["round-3.begun"])

    def test_two_losses_in_a_row_are_the_end(self):
        made.says(self.programs, rc=1, third="LOST panic 1")
        self.assertEqual(slot.every(self.live, self.programs, PLAN | dict(slots=SLOTS[:5])), 6)
        self.assertEqual(len(self.rounds()), 2)

    def test_a_pause_is_waited_for_and_then_the_slot_goes_by(self):
        self.signing = False
        (self.live / "signer").unlink()
        self.assertEqual(slot.every(self.live, self.programs, PLAN | dict(slots=SLOTS[:1])), 0)
        self.assertEqual(self.rounds(), [])
        self.assertFalse(list(self.live.glob("rounds/*.begun")))
        self.assertIn("sign", (self.live / "refused.jsonl").read_text())

    def test_when_my_computer_comes_back_in_time_the_slot_is_played(self):
        self.signing = False
        (self.live / "signer").unlink()
        sleep = self.sleep

        def wakes(seconds):
            self.signing = self.at > AT[0] - slot.LATEST - 120
            sleep(seconds)
        with mock.patch.object(slot, "sleep", wakes):
            slot.every(self.live, self.programs, PLAN | dict(slots=SLOTS[:1]))
        self.assertEqual(self.entry()["result"], "HELD")


class Word(Room):
    """The rules of word.sh of results/rented-13, for one crash."""

    def word(self, panics="1 2 A\n", stopped=None, second="HELD\n", rc=0, count=0, its=0, load="HELD", third="HELD through 1"):
        out = self.room / "out"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir()
        (out / "panics.txt").write_text(panics, encoding="utf-8")
        (out / "second-count.txt").write_text(second, encoding="utf-8")
        if stopped:
            (out / "stopped.txt").write_text(stopped, encoding="utf-8")
        return slot.word(out, rc, count, its, load, third).split(":")[0]

    def test_the_words(self):
        early = dict(panics="", stopped="NOT BEGUN in round 1 at 12:00:00 UTC: no login\n", rc=2, count=2, its=1, load="without a word", third="no word")
        for want, more in (("HELD", {}), ("NOT HELD", dict(third="NOT KNOWN listens machine's clock ahead")), ("NOT HELD", dict(third="HELD through 2")), ("NOT HELD", dict(third="HELD through 0")),
                           ("LOST", dict(third="LOST panic 1, listens TCP reset")), ("LOST", dict(second="LOST: the machine\nLOST\n", count=1)), ("LOST", dict(load="LOST")), ("NOT HELD", dict(its=1)),
                           ("NOT HELD", dict(rc=1)), ("NOT HELD", dict(count=2, second="NOT COUNTED: x\n")), ("NOT HELD", dict(load="NOT")), ("NOT BEGUN", early), ("NOT HELD", early | dict(panics="1 2 A\n")),
                           ("NOT HELD", early | dict(stopped="LOST in round 1 at 12:00:00 UTC: the console is silent\n"))):
            with self.subTest(want=want, more=more):
                self.assertEqual(self.word(**more), want)


class Program(Played):
    def run_it(self, *words):
        said = io.StringIO()
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(said):
            try:
                return slot.main(list(words))
            except SystemExit as end:
                return end.code

    def test_the_codes(self):
        self.assertEqual(self.run_it("play", "2027-01-01T12:30:00Z"), 4)
        self.assertEqual(self.run_it("play", SLOTS[0]), 0)
        self.signing, self.at = False, AT[1] - slot.LEAD
        self.assertEqual(self.run_it("play", SLOTS[1]), 5)
        now.unsafe(self.live, "port")
        self.assertEqual(self.run_it("play", SLOTS[1]), 6)
        self.assertEqual([json.loads(line)["slot"] for line in (self.live / "refused.jsonl").read_text().splitlines()], ["2027-01-01T12:30:00Z", SLOTS[1], SLOTS[1]])

    def test_a_private_word_on_the_console_is_left_out_and_ends_all_later_crashes(self):
        console = self.programs / "made/console-A.txt"
        console.write_text(console.read_text(encoding="utf-8") + "sysrq: Trigger a crash\nraise-first: it went on in a second Linux with the Blue Harbor\n", encoding="utf-8")
        self.assertEqual(self.run_it("play", SLOTS[0]), 0)  # The round itself was held, and stays so.
        self.assertNotIn("Harbor", json.dumps(self.entry()))
        self.assertEqual((self.live / "safety.txt").read_text(encoding="utf-8"), "private\n")
        self.at = AT[1] - slot.LEAD
        self.assertEqual(self.run_it("play", SLOTS[1]), 6)

    def test_without_the_hashes_of_the_private_words_nothing_is_crashed(self):
        for text in ("", None, "secret-host\n"):
            self.list(text)
            self.assertEqual(self.run_it("play", SLOTS[0]), 4)
        self.assertEqual((self.rounds(), (self.live / "safety.txt").exists(), (self.live / "rounds/round-1.begun").exists()), ([], False, False))

    def test_without_one_of_its_places_nothing_is_done(self):
        for name in ("LIVE", "PROGRAMS", "AYW_STATE", "READY", "PRIVATE_HASHES"):
            with mock.patch.dict(os.environ):
                del os.environ[name]
                self.assertIn(name, str(self.run_it("play", SLOTS[0])))
        self.assertEqual(self.rounds(), [])


class Frozen(unittest.TestCase):
    def test_the_list_names_all_that_is_started_and_the_judges_of_this_tree(self):
        rows = dict(reversed(line.split("  ")) for line in slot.FROZEN.read_text(encoding="utf-8").splitlines())
        self.assertLessEqual({name for name in made.SMALL}, set(rows))
        for name in ("tests/hundred/count.py", "tests/hundred/panics.py"):
            self.assertEqual(rows[name], hashlib.sha256((HERE.parents[1] / name).read_bytes()).hexdigest(), name)


class Bounds(unittest.TestCase):
    def test_a_round_is_over_before_it_is_given_up_and_before_the_next_one_is_made_ready(self):
        # From the slot on, when each step takes all of its time: the usual start, the server's yes, the beacon, two questions, the look at the console, the round, its end, and the counters.
        # Each program but the round has 10 seconds for its end.
        latest = -slot.LATEST + (slot.START + 10) + (slot.YES_IN + 75) + 80 + 140 + 10 + slot.LONGEST + slot.GRACE + 4 * (slot.COUNTS + 10)
        self.assertLess(latest, now.OVER)
        self.assertLessEqual(now.OVER, AT[1] - AT[0] - slot.LEAD)

    def test_the_last_order_comes_before_the_end_of_the_page(self):
        self.assertLess(AT[-1] + slot.LATE, plan.seconds(PLAN["ends_utc"]))


class Moment(Played):
    """one.py, which stands between round.py and the slot."""

    def ask(self, at):
        env = os.environ | dict(SERVER_JSON=str(self.programs / "server.json"), ORDERS=str(self.live / "orders.txt"), ORDER="7", CRASH_AT=str(at))
        subprocess.run([sys.executable, "-B", str(HERE / "one.py"), "row", str(self.room / f"out-{at}"), "--crashes", "1"], env=env, check=True, capture_output=True)
        return self.rounds()[-1]

    def test_the_crash_waits_for_its_moment_and_never_comes_before_five_seconds(self):
        its = self.ask(int(time.time()) + 100)
        self.assertTrue(90 < its["due_s"] <= 101, its)
        self.assertEqual((its["processor"], its["orders"]), (7, str(self.live / "orders.txt")))
        its = self.ask(int(time.time()) - 100)
        self.assertTrue(5 <= its["due_s"] < 8, its)


slot_loop = slot.loop

if __name__ == "__main__":
    unittest.main()
