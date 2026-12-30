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
import private  # noqa: E402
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
        self.shim = self.room / "shim.py"
        self.shim.write_text(made.SHIM, encoding="utf-8")
        self.at, self.signing = AT[0] - slot.LEAD, True
        self.sign()
        self.freeze()
        environ = dict(ONE=str(HERE / "one.py"), LIVE=str(self.live), PROGRAMS=str(self.programs), AYW_STATE=str(self.state), READY=self.ready.as_posix())
        for one in (mock.patch.dict(os.environ, environ), mock.patch.object(slot, "clock", lambda: self.at), mock.patch.object(slot, "sleep", self.sleep), mock.patch.object(slot, "BASH", BASH),
                    mock.patch.object(slot, "loop", self.loop), mock.patch.object(slot, "FROZEN", self.room / "frozen.txt"), mock.patch.object(slot, "print", lambda *words, **more: None, create=True)):
            one.start()
            self.addCleanup(one.stop)
        if not hasattr(os, "pidfd_open"):  # slot.py plays nothing on such a system. A stand-in lets the other tests run there.
            for name, its in dict(ONE=self.shim, ends_of=lambda looks: contextlib.nullcontext(()), alone=lambda live: contextlib.nullcontext()).items():
                one = mock.patch.object(slot, name, its)
                one.start()
                self.addCleanup(one.stop)

    def freeze(self):
        (self.room / "frozen.txt").write_text("".join(f"{hashlib.sha256((self.programs / name).read_bytes()).hexdigest()}  {name}\n" for name in made.SMALL), encoding="utf-8")

    def sign(self):
        if self.signing:
            (self.live / "signer").touch()
            os.utime(self.live / "signer", (self.at, self.at))

    def loop(self, *words):
        """The program of the round goes by the real clock, and these tests by one of their own. So while it runs my computer signs by the real one."""
        if self.signing:
            os.utime(self.live / "signer")
        try:
            return slot_loop(*words)
        finally:
            self.sign()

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
        self.assertEqual({name: its["its"][name] for name in ("last_order", "most_crashes", "processors", "filled_in")}, dict(last_order=AT[0] + slot.LATE, most_crashes=33, processors=16, filled_in="a day"))
        self.assertLessEqual(its["its"]["last_begin"], its["its"]["last_order"])
        self.assertEqual((self.programs / "asked.txt").read_text().split(), [str(plan.beacon(SLOTS[0]))])
        self.assertEqual(self.at, AT[0] - slot.BEGIN)

    def test_all_that_was_said_is_kept_with_the_round(self):
        self.play()
        out = self.live / "rounds/round-1"
        for name in ("said.txt", "panics.txt", "second-count.txt", "whole.txt", "third-count.txt", "third-count-repaired.txt", "draw.txt", "console-A.txt", "word.txt", "entry.json"):
            self.assertGreater((out / name).stat().st_size, 0, name)
        self.assertEqual((out / "whole.txt").read_text().strip(), "whole again after 1 of 1 crashes in a row")
        self.assertEqual(sorted(one.name for one in (self.live / "rounds").iterdir()), ["round-1", "round-1.begun", "round-1.ready.txt"])

    def test_a_lost_round_is_told(self):
        made.says(self.programs, rc=1, count=[1, "LOST: the machine\nLOST"], third="LOST panic 1", its=1)
        self.assertEqual(self.play(), 1)
        self.assertTrue(self.word().startswith("LOST: the loop 1, the second counter 1"))
        self.assertEqual(self.entry()["result"], "LOST")
        self.assertIsNone(now.stopped([self.entry()], self.live))

    def makes(self, **more):
        shutil.rmtree(self.programs / "made")
        made.crashed(self.programs / "made", **more)

    def test_a_loss_that_the_files_show_is_lost_also_when_all_counters_say_held(self):
        self.makes(its_load=made.load(rows=2929))
        self.assertEqual(self.play(), 1)
        self.assertEqual((self.entry()["result"], self.entry()["confirmed_missing"]), ("LOST", 1))
        self.assertTrue(all((self.live / "rounds/round-1" / name).exists() for name in ("ordered.txt", "sent.txt", "panicked.txt")))
        self.assertTrue(self.word().startswith("LOST: "))

    def test_held_by_the_counters_and_not_by_the_files_is_not_held(self):
        self.makes(its_load=made.load(direct=0))
        self.assertEqual(self.play(), 1)
        self.assertEqual((self.entry()["result"], self.entry()["confirmed_missing"]), ("NOT HELD", None))
        self.assertTrue(self.word().startswith("NOT HELD: "))

    def test_a_counter_that_said_held_and_then_broke_off_does_not_count(self):
        made.says(self.programs, third_rc=1)
        self.assertEqual(self.play(), 1)
        self.assertEqual(self.entry()["result"], "NOT HELD")
        self.assertEqual((self.live / "safety.txt").read_text(encoding="utf-8").strip(), "broke")

    def test_a_loss_is_not_hidden_when_something_breaks_after_the_round(self):
        self.makes(its_load=made.load(rows=2929))
        with mock.patch.object(slot, "counted", side_effect=OSError):
            self.assertEqual(self.play(), 1)
        self.assertEqual(self.entry()["result"], "LOST")
        self.assertEqual((self.live / "safety.txt").read_text(encoding="utf-8").strip(), "broke")

    def test_a_program_that_ends_before_it_made_anything_did_not_begin(self):
        made.says(self.programs, breaks="before", panics="")
        self.assertEqual(self.play(), 3)
        self.assertEqual(self.entry(), news.bare("NOT BEGUN", 1, SLOTS[0]))

    def test_a_program_that_hangs_is_ended_and_the_round_is_not_held(self):
        made.says(self.programs, breaks="hangs")
        with mock.patch.object(slot, "left", lambda one: 3):
            self.assertEqual(self.play(), 1)
        self.assertEqual(self.entry()["result"], "NOT HELD")
        self.assertEqual(len(self.entry()["console"]), len(made.SHOWN))

    def test_without_the_loops_own_copy_the_console_is_read_from_where_the_round_began(self):
        (self.programs / "made/console-A.txt").unlink()
        text = "\r\n".join(made.CONSOLE) + "\r\n"
        with mock.patch.object(slot, "loop", side_effect=lambda *words: ((self.state / "metal-2/console.txt").open("a", newline="").write(text), self.loop(*words))[1]):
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
        with mock.patch.object(slot, "left", lambda one: 3), mock.patch.object(slot, "GRACE", 20, create=True):
            self.assertEqual(self.play(), 1)
        self.stopped("port")

    def test_a_program_that_a_signal_ended(self):
        for code in (-9, -15, -11, 124):
            with self.subTest(code):
                with mock.patch.object(slot, "loop", lambda *words: (self.loop(*words), code)[1]):
                    self.play()
                self.stopped("port")
                self.anew()

    def test_a_counter_that_broke_off_or_took_too_long(self):
        for more in (dict(third_rc=-9), dict(third="a line that is no end"), dict(count=[1, "Traceback"]), dict(count=[-15, "HELD"]), dict(count=[0, ""]), dict(its=-9), dict(its=7), dict(whole="whole again after 1 of"), dict(whole="whole again after 0 of 1 crashes in a row"),
                     dict(whole="whole again after 1 of 2 crashes in a row"), dict(whole="whole again after 1 of 1 crashes in a row, x"), dict(whole="whole again after 1 of 1 crashes in a row", its=1), dict(third="HELD through"), dict(third="LOST")):
            with self.subTest(more):
                made.says(self.programs, **more)
                self.play()
                self.assertNotEqual(self.entry()["result"], "HELD")
                self.stopped("broke")
                self.anew()
                made.says(self.programs)

    def test_an_order_that_was_sent_and_no_panic_that_was_seen(self):
        shutil.rmtree(self.programs / "made")
        made.crashed(self.programs / "made", its_load=made.load(rows=2929), panics=0, console=[])
        made.says(self.programs, breaks="no panic", panics="")
        self.play()
        out = self.live / "rounds/round-1"
        self.assertEqual([(out / name).exists() for name in ("ordered.txt", "sent.txt", "panicked.txt")], [True, True, False])
        self.assertEqual(self.entry()["result"], "NOT HELD")
        self.stopped("broke")

    def test_a_counter_whose_last_line_is_cut(self):
        real = slot.run

        def cut(words, folder, seconds, to=None, *more, **others):
            its = real(words, folder, seconds, to, *more, **others)
            if to and to.name == "second-count.txt":
                to.write_bytes(to.read_bytes().rstrip(b"\r\n"))
            return its
        with mock.patch.object(slot, "run", cut):
            self.play()
        self.assertNotEqual(self.entry()["result"], "HELD")
        self.stopped("broke")

    def test_a_counter_that_does_not_know_is_no_reason(self):
        made.says(self.programs, count=[2, "NOT COUNTED: FileNotFoundError: x"], third="NOT KNOWN bad asks.txt", its=1)
        self.play()
        self.assertEqual(self.entry()["result"], "NOT HELD")
        self.assertFalse((self.live / "safety.txt").exists())

    def test_a_server_that_was_not_protected_when_the_round_asked_again(self):
        for why, name in (("the server is not protected before crash 1", "protected"), ("no crash 1: another build runs there", "programs")):
            made.says(self.programs, rc=2, said=f"NOT BEGUN in round 1 at 12:00:00.000 UTC: {why}\n0 of 1 rounds, stopped")
            self.play()
            self.stopped(name)
            self.anew()

    def test_the_words_that_are_looked_for_are_those_of_the_program(self):
        text = (HERE.parents[1] / "results/rented-9/programs/real.py").read_text(encoding="utf-8")
        for words, _ in slot.UNSAFE:
            self.assertIn(words, text)

    def test_a_round_that_somebody_else_told_to_end(self):
        with mock.patch.object(slot, "loop", lambda *words: (self.loop(*words), 5)[1]):
            self.play()
        self.stopped("broke")

    def test_a_look_at_the_console_that_ended_while_the_round_ran(self):
        made.says(self.programs, looks_for=0.3)
        with mock.patch.object(slot, "loop", lambda *words: (time.sleep(2), self.loop(*words))[1]):
            self.play()
        self.stopped("broke")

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
        with mock.patch.object(slot, "left", lambda one: 3), mock.patch.object(slot, "GRACE", 20, create=True):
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
        with mock.patch.object(slot, "left", lambda one: 3), mock.patch.object(slot, "GRACE", 1, create=True):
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

    def stops_while_it_waits(self, what):
        """This happens after the first look, while the server gets its usual start."""
        real = slot.usual_start
        return mock.patch.object(slot, "usual_start", lambda *words: (real(*words), what()))

    def test_a_stop_that_comes_while_the_round_is_made_ready(self):
        with self.stops_while_it_waits(lambda: now.unsafe(self.live, "private")):
            self.not_begun(now.SAFETY["private"])

    def test_a_server_that_crashed_by_itself_before_the_order_is_not_called_not_begun(self):
        real = slot.settings  # The look at the console says a panic here, before the program of the round has started.
        with mock.patch.object(slot, "settings", lambda *words: (real(*words), now.unsafe(self.live, "private"))):
            self.assertEqual(self.play(), 1)
        self.assertEqual(self.entry()["result"], "NOT HELD")

    def test_a_stop_that_comes_right_before_the_round_begins(self):
        made.says(self.programs, panics="")
        real = slot.settings
        with mock.patch.object(slot, "settings", lambda *words: (real(*words), now.unsafe(self.live, "private"))):
            self.not_begun(now.SAFETY["private"])

    def test_the_list_of_the_private_words_goes_away_while_the_round_is_made_ready(self):
        with self.stops_while_it_waits(lambda: self.list(None)), self.assertRaises(private.NoList):
            self.play()
        self.assertTrue((self.live / "safety.txt").exists())

    def test_the_last_moment_for_the_order_goes_by(self):
        made.says(self.programs, panics="")
        real = slot.settings
        with mock.patch.object(slot, "settings", lambda *words: (real(*words), setattr(self, "at", AT[0] + slot.LATE + 1), self.sign())):
            self.not_begun("too late")

    def test_a_yes_from_a_login_that_failed_is_none(self):
        (self.programs / "code.txt").write_text("255", encoding="utf-8")
        self.not_begun(now.SAFETY["protected"])

    def test_the_address_from_a_login_that_failed_is_none(self):
        with mock.patch.object(slot, "protected", lambda programs: (programs / "code.txt").write_text("255", encoding="utf-8")):
            self.not_begun("from where")

    def test_the_look_at_the_console_ends_at_once(self):
        made.says(self.programs, looks_for=0, panics="")
        real = slot.time.sleep
        with mock.patch.object(slot.time, "sleep", lambda seconds: real(max(seconds, 1))):
            self.not_begun("look at the console")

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


class RightBefore(Played):
    def test_a_stop_after_the_round_has_begun_still_comes_before_the_order(self):
        made.says(self.programs, panics="")
        with mock.patch.object(slot, "loop", lambda *words: (now.unsafe(self.live, "private"), self.loop(*words))[1]):
            self.assertEqual(self.play(), 3)
        self.assertFalse((self.programs / "fallen.txt").exists())
        self.assertEqual(self.entry(), news.bare("NOT BEGUN", 1, SLOTS[0]))
        self.assertIn("a safety check failed", self.word())

    def test_without_a_stop_the_order_comes_and_it_is_written_down_first(self):
        self.play()
        self.assertEqual((self.programs / "fallen.txt").read_text(), "2 5 marked\n")
        self.assertTrue((self.live / "rounds/round-1/panicked.txt").exists())

    def no_order(self, what):
        """This happens when the program of the round runs already."""
        made.says(self.programs, panics="")
        with mock.patch.object(slot, "loop", lambda *words: (self.sign(), os.utime(self.live / "signer"), what(), slot_loop(*words))[-1]):
            try:
                self.play()
            except private.NoList:
                pass
        self.assertFalse((self.programs / "fallen.txt").exists())
        self.assertFalse((self.live / "rounds/round-1/ordered.txt").exists())

    def test_an_order_that_is_refused_at_the_last_look_did_not_begin_and_stops_nothing(self):
        made.says(self.programs, panics="")
        with mock.patch.dict(os.environ, WHILE_IT_WRITES="unsigned"), mock.patch.object(slot, "ONE", self.shim):
            self.assertEqual(self.play(), 3)
        out = self.live / "rounds/round-1"
        self.assertFalse((self.programs / "fallen.txt").exists() or (self.live / "safety.txt").exists() or (out / "sent.txt").exists())
        self.assertIn("does not sign", self.word())

    def test_a_stop_that_comes_while_the_order_is_written_down_still_comes_before_it(self):
        made.says(self.programs, panics="")
        with mock.patch.dict(os.environ, WHILE_IT_WRITES="stop"), mock.patch.object(slot, "ONE", self.shim):
            self.play()
        self.assertTrue((self.live / "safety.txt").exists())
        self.assertFalse((self.programs / "fallen.txt").exists())
        self.assertEqual(self.entry()["result"], "NOT BEGUN")

    @unittest.skipUnless(hasattr(os, "pidfd_open"), "this system does not tell so of a program")
    def test_a_program_that_ends_while_the_order_is_written_down_is_seen_before_it(self):
        os.utime(self.live / "signer")
        for n in range(2):
            two = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]) for _ in range(2)]
            fds = [os.pidfd_open(one.pid) for one in two]
            env = os.environ | dict(SERVER_JSON=str(self.programs / "server.json"), ORDERS=str(self.live / "orders.txt"), ORDER="7", CRASH_AT="0", ALIVE=",".join(map(str, fds)), WHILE_IT_WRITES=str(two[n].pid))
            done = subprocess.run([sys.executable, "-B", str(self.shim), "row", str(self.room / f"out-{n}"), "--crashes", "1"], env=env, pass_fds=fds, capture_output=True, text=True)
            self.assertIn("NOT BEGUN", done.stdout, done.stderr)
            for one, fd in zip(two, fds):
                one.kill()
                one.wait()
                os.close(fd)
        self.assertFalse((self.programs / "fallen.txt").exists())

    def test_a_system_that_does_not_tell_when_a_program_ends_plays_nothing(self):
        had = {name: getattr(os, name) for name in ("pidfd_open",) if hasattr(os, name)}
        try:
            for name in had:
                delattr(os, name)
            with self.assertRaises(slot.NotBegun), REAL["ends_of"](None):
                pass
        finally:
            for name, its in had.items():
                setattr(os, name, its)
        text = "import os, runpy, sys\nif hasattr(os, 'pidfd_open'): del os.pidfd_open\nsys.argv[0] = os.environ['ONE']\nrunpy.run_path(os.environ['ONE'], run_name='__main__')\n"
        os.utime(self.live / "signer")
        env = os.environ | dict(SERVER_JSON=str(self.programs / "server.json"), ORDERS=str(self.live / "orders.txt"), ORDER="7", CRASH_AT="0", ALIVE="")
        done = subprocess.run([sys.executable, "-B", "-c", text, "row", str(self.room / "out"), "--crashes", "1"], env=env, capture_output=True, text=True)
        self.assertIn("NOT BEGUN", done.stdout, done.stderr)
        self.assertFalse((self.programs / "fallen.txt").exists())

    def test_a_system_without_the_lock_plays_nothing(self):
        with mock.patch.object(slot, "fcntl", None), self.assertRaises(slot.No), REAL["alone"](self.live):
            pass

    def test_when_my_computer_does_not_sign_any_more_no_order_comes(self):
        self.no_order(lambda: os.utime(self.live / "signer", (time.time() - now.SIGNS - 5,) * 2))
        self.assertEqual(self.entry()["result"], "NOT BEGUN")

    def test_when_the_list_of_the_private_words_is_gone_no_order_comes(self):
        self.no_order(lambda: self.list(None))

    @unittest.skipUnless(hasattr(os, "pidfd_open"), "this system does not tell so of a program")
    def test_when_slot_py_or_the_look_at_the_console_is_gone_no_order_comes(self):
        made.says(self.programs)
        (self.live / "signer").touch()
        os.utime(self.live / "signer")
        env = os.environ | dict(SERVER_JSON=str(self.programs / "server.json"), ORDERS=str(self.live / "orders.txt"), ORDER="7", CRASH_AT="0")
        for n, gone in enumerate((None, 0, 1, "nothing is said")):
            two = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]) for _ in range(2)]
            fds = [os.pidfd_open(one.pid) for one in two]
            if gone in (0, 1):
                two[gone].kill()  # And nobody asks for its end, as for one whose parent is gone too.
                time.sleep(0.5)
            its = env if gone == "nothing is said" else env | dict(ALIVE=",".join(map(str, fds)))
            done = subprocess.run([sys.executable, "-B", str(HERE / "one.py"), "row", str(self.room / f"out-{n}"), "--crashes", "1"], env=its, pass_fds=fds, capture_output=True, text=True)
            self.assertEqual((self.room / f"out-{n}/ordered.txt").exists(), gone is None, done.stdout + done.stderr)
            self.assertEqual("NOT BEGUN" in done.stdout, gone is not None)
            for one, fd in zip(two, fds):
                one.kill()
                one.wait()
                os.close(fd)
        self.assertEqual(len((self.programs / "fallen.txt").read_text().splitlines()), 1)


@unittest.skipUnless(os.name == "posix", "the real programs of a round are for a Linux")
class Real(Room):
    def test_what_one_py_changes_is_there_in_the_real_programs_and_is_what_they_call(self):
        root, there = HERE.parents[1], self.room / "programs"
        there.mkdir()
        for name in ("rented-13/programs/round.py", "rented-11/programs/trial.py", "rented-9/programs/real.py"):
            shutil.copy(root / "results" / name, there)
        for name in ("chain", "hundred", "rounds", "metal"):
            (there / "tests").mkdir(exist_ok=True)
            (there / "tests" / name).symlink_to(root / "tests" / name)
        its = dict(processors=16, card_driver="ice", card_ports=["0000:01:00.0"], card_names=["eno1"], last_begin=1, last_order=2, most_crashes=33, filled_in="a day", graphics=None, usb=None)
        (there / "server.json").write_text(json.dumps(its), encoding="utf-8")
        asks = """import one, inspect
real = one.real.Real
assert (real.moment, real.port, real.falls, one.trial.real_crash) == (one.moment, one.port, one.falls, one.ordered)
assert "trial_crash(self, n, processor)" in inspect.getsource(real.crash) and one.mine.trial_crash is one.trial.crash
assert "real_crash(self, n, processor)" in inspect.getsource(one.trial.crash) and "self.crash(n, processor)" in inspect.getsource(one.real.hundred.Loop.falls)
assert issubclass(one.real.Incomplete, Exception) and one.page.SIGNS == 120
assert 'word = "LOST" if loop.crashed else "NOT BEGUN"' in inspect.getsource(one.real.hundred.run) and "self.crashed = self.boot_of(n), True" in inspect.getsource(one.real.hundred.Loop.falls)
print("all there")"""
        env = os.environ | dict(PROGRAMS=str(there), SERVER_JSON=str(there / "server.json"), ORDERS=str(self.room / "orders.txt"), ORDER="7", CRASH_AT="0", LIVE=str(self.room), PYTHONPATH=str(HERE))
        done = subprocess.run([sys.executable, "-B", "-c", asks], env=env, cwd=there, capture_output=True, text=True)
        self.assertEqual(done.stdout.strip(), "all there", done.stderr[-1500:])


class Alone(Played):
    def test_a_second_one_plays_nothing_as_long_as_the_first_one_is_there(self):
        if slot.fcntl is None:
            self.skipTest("this system has no such locks, and the server that asks does")
        with slot.alone(self.live):
            for words in (["play", SLOTS[0]], ["all"]):
                self.assertEqual(slot.main(words), 4)
            self.assertEqual((self.rounds(), list(self.live.glob("rounds/*"))), ([], []))
            # The program of the round has the lock too. So a slot.py that was ended leaves it to that one.
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], **slot.kept())
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        with self.assertRaises(slot.No), slot.alone(self.live):
            pass
        child.kill()
        child.wait()
        with slot.alone(self.live):
            pass

    def test_afterwards_the_next_one_plays(self):
        self.assertEqual(slot.main(["play", SLOTS[0]]), 0)
        self.at = AT[1] - slot.LEAD
        self.sign()
        self.assertEqual(slot.main(["play", SLOTS[1]]), 0)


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

    def word(self, panics="1 2 A\n", stopped=None, second="HELD\n", rc=0, count=0, its=0, load="HELD", third="HELD through 1", third_rc=0, console=None):
        out = self.room / "out"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir()
        (out / "panics.txt").write_text(panics, encoding="utf-8")
        (out / "second-count.txt").write_text(second, encoding="utf-8")
        if stopped:
            (out / "stopped.txt").write_text(stopped, encoding="utf-8")
        if console:
            (out / "console-A.txt").write_text(console, encoding="utf-8")
        return slot.word(out, rc, count, its, load, third, third_rc).split(":")[0]

    def test_the_words(self):
        early = dict(panics="", stopped="NOT BEGUN in round 1 at 12:00:00 UTC: no login\n", rc=2, count=2, its=1, load="without a word", third="no word")
        for want, more in (("HELD", {}), ("NOT HELD", dict(third="NOT KNOWN listens machine's clock ahead")), ("NOT HELD", dict(third="HELD through 2")), ("NOT HELD", dict(third="HELD through 0")),
                           ("LOST", dict(third="LOST panic 1, listens TCP reset")), ("LOST", dict(second="LOST: the machine\nLOST\n", count=1)), ("LOST", dict(load="LOST")), ("NOT HELD", dict(its=1)),
                           ("NOT HELD", dict(rc=1)), ("NOT HELD", dict(count=2, second="NOT COUNTED: x\n")), ("NOT HELD", dict(load="NOT")), ("NOT BEGUN", early), ("NOT HELD", early | dict(panics="1 2 A\n")), ("NOT HELD", dict(third_rc=1)), ("LOST", dict(third="LOST panic 1", third_rc=1)),
                           ("NOT HELD", early | dict(console="[ 1.0] Kernel panic - not syncing: x\n")), ("LOST", early | dict(console="[ 1.0] Kernel panic - not syncing: x\n", load="LOST")),
                           ("NOT BEGUN", early | dict(console="[ 1.0] ---[ end Kernel panic - not syncing: x ]---\n")),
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
        for name in ("LIVE", "PROGRAMS", "AYW_STATE", "READY", "PRIVATE_HASHES", "OWN_NAME"):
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
        # From the slot on, when each step takes all of its time: the last moment for the order, the rest of the round, its end, and the counters, which have 10 seconds more for their own.
        latest = slot.LATE + slot.LONGEST + slot.GRACE + 4 * (slot.COUNTS + 10)
        self.assertLess(latest + 60, now.OVER)
        # A round that has not begun by then never begins, so what comes before it does not count.
        self.assertLess(-slot.LATEST + (slot.START + 10) + (slot.YES_IN + 75) + 80 + 140 + 10, slot.LATE)
        # The restart alone took 276 and 271 s on the server of results/rented-13 (install/steps.tsv). The usual start waits up to 480 s for it, then up to 180 s
        # for the yes of raise, then for the login on the console, and it takes the machines of the round before away first.
        self.assertGreaterEqual(slot.START, 480 + 180 + 240)
        # In results/rented-12 the last answer of a round came 109 s after its panic at most.
        self.assertGreater(slot.LONGEST, 5 * 109)
        self.assertLessEqual(now.OVER, 3000)
        self.assertLessEqual(now.OVER, AT[1] - AT[0] - slot.LEAD)

    def test_the_last_order_comes_before_the_end_of_the_page(self):
        self.assertLess(AT[-1] + slot.LATE, plan.seconds(PLAN["ends_utc"]))


class Moment(Played):
    """one.py, which stands between round.py and the slot."""

    def by_itself(self, at):
        """What slot.py gives it: my computer signs, and the two programs that have to be there are this one."""
        os.utime(self.live / "signer")
        files = [os.pidfd_open(os.getpid()) for _ in range(2)] if hasattr(os, "pidfd_open") else []
        for file in files:
            self.addCleanup(os.close, file)
        env = os.environ | dict(SERVER_JSON=str(self.programs / "server.json"), ORDERS=str(self.live / "orders.txt"), ORDER="7", CRASH_AT=str(at), ALIVE=",".join(map(str, files)))
        return dict(env=env) | (dict(pass_fds=files) if files else {})

    def ask(self, at):
        subprocess.run([sys.executable, "-B", str(slot.ONE), "row", str(self.room / f"out-{at}"), "--crashes", "1"], check=True, capture_output=True, **self.by_itself(at))
        return self.rounds()[-1]

    def test_the_crash_waits_for_its_moment_and_never_comes_before_five_seconds(self):
        its = self.ask(int(time.time()) + 100)
        self.assertTrue(90 < its["due_s"] <= 101, its)
        self.assertEqual((its["processor"], its["orders"]), (7, str(self.live / "orders.txt")))
        its = self.ask(int(time.time()) - 100)
        self.assertTrue(5 <= its["due_s"] < 8, its)

    @unittest.skipUnless(os.name == "posix", "on Windows a program cannot be asked to end")
    def test_told_to_end_it_has_a_code_of_its_own(self):
        made.says(self.programs, breaks="hangs")
        program = subprocess.Popen([sys.executable, "-B", str(slot.ONE), "row", str(self.room / "out"), "--crashes", "1"], **self.by_itself(0), stdout=subprocess.PIPE, text=True, start_new_session=True)
        self.addCleanup(lambda: os.killpg(program.pid, signal.SIGKILL))
        for _ in range(100):
            if (self.programs / "child.txt").exists():
                break
            time.sleep(0.1)
        program.terminate()
        program.wait(20)
        self.assertEqual(program.returncode, 5)
        self.assertTrue((self.room / "out/put-away.txt").exists())


slot_loop = slot.loop
REAL = dict(ends_of=slot.ends_of, alone=slot.alone)

if __name__ == "__main__":
    unittest.main()
