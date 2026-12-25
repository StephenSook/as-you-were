"""When does a crash round pass? One case for each way in which it must not.

All rounds here are PLAYED: Linux loopback with the server from stand.py, made anew each time and
never saved. They show what the judges do. They do not show that a virtax machine survived."""
from mmap import MAP_SHARED, PROT_READ, mmap
import os
from pathlib import Path
import shutil
import subprocess
import time

import pytest

from conftest import change, play, recount
import judge
import record
import virtax
from witness import Witness
from work import BLOCK, advance, ledger, record as block, sha

SOURCE = Path(__file__).with_name("recheck.go")
MAP_LOCKED = 0x2000  # Of Linux on x86. This Python has no name for it.


def step(name, edit):
    def alter(rows):
        for row in rows:
            if row["step"] == name:
                edit(row["data"])
    return lambda path: change(path, "events.jsonl", alter)


def drop(name):
    def alter(rows):
        rows[:] = [r for r in rows if r["step"] != name]
        for n, row in enumerate(rows, 1):
            row["line"] = n
    return lambda path: change(path, "events.jsonl", alter)


def answer(edit, op="challenge"):
    """Edit the last answer to such a question. The bytes that came in are then those of the new answer."""
    def alter(path):
        rows = record.rows(path / "guest.jsonl")
        n = max(n for n, row in enumerate(rows) if row["op"] == op)
        before = judge.answered_with(rows[n])
        edit(rows[n])
        more = judge.answered_with(rows[n]) - before
        change(path, "guest.jsonl", lambda old: old.__setitem__(n, rows[n]))
        change(path, "tcp.jsonl", lambda counted: [row["from_caller"].update(
            {k: row["from_caller"][k] + more for k in ("read", "received")}) for row in counted[n+1:]])
    return alter


def devices(edit, op="challenge"):
    return answer(lambda row: edit(row["devices"]), op)


def meta(edit):
    return lambda path: change(path, "meta.json", lambda rows: edit(rows[0]))


def without(name):
    return lambda path: (path / name).unlink()


def console(edit):
    def alter(path):
        log = path / "console-7.log"
        log.write_text("\n".join(edit(log.read_text().splitlines())) + "\n")
    return alter


def quiet_crash(path):
    """The request that waited longest was sent only when the machine was back."""
    asked, answers = ([row["t_ms"] for row in record.rows(path / name)] for name in ("caller.jsonl", "guest.jsonl"))
    n = max(range(3, len(answers)), key=lambda n: answers[n] - asked[n])
    change(path, "caller.jsonl", lambda rows: rows[n].update(t_ms=answers[n] - 1))


def back(path, t_ms):
    def later(rows):
        for row in rows:
            if row["step"] in ("second_linux", "kernel_changed", "traffic_stopped"):
                row["t_ms"] = t_ms
    change(path, "events.jsonl", later)


def back_late(path):
    """All answers on the old connection were there before the next Linux was."""
    back(path, record.rows(path / "guest.jsonl")[-1]["t_ms"])


def buffered(path):
    """What the guest said by itself was made before the next Linux was there."""
    back(path, [m for m in record.rows(path / "caller.jsonl") if m["op"] == "pulse"][-1]["t_ms"])
    def early(rows):
        arm, pulse = [(a, b) for a, b in zip(rows, rows[1:]) if b["op"] == "pulse"][-1]
        arm["clock"] = pulse["clock"] - 1
    change(path, "guest.jsonl", early)


def other_pulse(path):
    """A line on the old connection that did not come from the guest's last order. Everything else
    is worked out again, so that only the line itself is wrong."""
    events = record.rows(path / "events.jsonl")
    data = {e["step"]: e["data"] for e in events}
    asked, said = record.rows(path / "caller.jsonl"), record.rows(path / "guest.jsonl")
    chain, chains = data["open"]["session"], []
    [m for m in asked if m["op"] == "pulse"][-1]["nonce"] = "7" * 64
    for m, a in zip(asked, said):
        a["found"] = [len(chains) * BLOCK, sha(b"".join(map(block, chains)))]
        chain = advance(chain, m["count"], m["nonce"])
        chains.append(chain)
        proof = sha((data["stream"]["verifier"] + chain).encode())
        m["expected_proof"] = proof
        a.update(chain=chain, reverse=chain, proof=proof)
        if "devices" in a:
            a["devices"].update(readback=sha(block(chain)), console="witness-" + chain,
                                kept=[len(chains) * BLOCK, sha(b"".join(map(block, chains)))])
    data["inspection"]["devices"]["kept"] = [len(chains) * BLOCK, sha(b"".join(map(block, chains)))]
    data["close"]["chain"] = chain
    for name, rows in (("events", events), ("caller", asked), ("guest", said), ("verdict", [data["close"]])):
        (path / f"{name}.jsonl" if name != "verdict" else path / "verdict.json").write_bytes(
            b"".join(map(record.line, rows)))
    (path / "guest-console.log").write_text("".join(
        a["devices"]["console"] + "\n" for a in said if "devices" in a))


def new_worker(edit):
    """virtax's worker was started again just before the crash, and something is wrong with that."""
    def alter(path):
        second = record.rows(path / "guest.jsonl")[1]["t_ms"]

        def more(rows):
            at = next(n for n, row in enumerate(rows) if row["step"] == "boundary")
            new = dict(rows[at], step="worker_restarted", text="worker_restarted",
                       data=dict(before="a" * 32, after="b" * 32))
            edit(new, second)
            rows.insert(at, new)
            for n, row in enumerate(rows, 1):
                row["line"] = n
        change(path, "events.jsonl", more)
    return alter


def full_server(path):
    """The server went on from its second Linux to a whole one of its own."""
    boot = "0" * 8 + "-0000-0000-0000-" + "0" * 12
    step("kernel_changed", lambda d: d.update(after=boot))(path)
    meta(lambda m: m.update(server_boot_after=boot, stage="full_server"))(path)


def no_one_to_ask(path):
    full_server(path)
    meta(lambda m: m.update(after=dict(phase="unknown")))(path)


def later(path, longest=120_001):
    """The last answer but one came after the longest wait that counts, and all that happened after it is later too."""
    rows = record.rows(path / "caller.jsonl")
    n = max(n for n, m in enumerate(rows) if m["op"] == "challenge")

    def moved(rows, first):
        for i, row in enumerate(rows):
            if row["t_ms"] > asked or i >= first:
                row["t_ms"] += longest
    asked = rows[n]["t_ms"]
    # The times of tcp.jsonl begin with a line from before the first question.
    for file, first in (("events.jsonl", 10**6), ("caller.jsonl", n + 1), ("guest.jsonl", n), ("tcp.jsonl", n + 1)):
        change(path, file, lambda rows, first=first: moved(rows, first))


def before_it_was_asked(path):
    asked = record.rows(path / "caller.jsonl")
    n = max(n for n, m in enumerate(asked) if m["op"] == "challenge")
    change(path, "guest.jsonl", lambda rows: rows[n].update(t_ms=asked[n]["t_ms"] - 1))


def as_before(*fields):
    """The last look brings what the first answer of the round said of the processors."""
    def alter(path):
        first = record.rows(path / "guest.jsonl")[0]["devices"]
        step("inspection", lambda d: d["devices"].update({k: first[k] for k in fields}))(path)
    return alter


def one_more(digit):
    return ("0" if digit[0] != "0" else "1") + digit[1:]


def shorter(d):
    d["devices"]["kept"][0] -= BLOCK


def row_of(name, edit):
    """Edit the whole line of a step, not only what it says."""
    return lambda path: change(path, "events.jsonl", lambda rows: [edit(row) for row in rows if row["step"] == name])


def more_steps(*said, last=False):
    """Steps that this caller does not write, just before the end or after it."""
    def alter(path):
        def more(rows):
            for name, data in said:
                rows.insert(len(rows) - (not last), dict(rows[-1], step=name, text=name, data=data))
            for n, row in enumerate(rows, 1):
                row["line"] = n
        change(path, "events.jsonl", more)
    return alter


def line_of(name, n, edit):
    return lambda path: change(path, name, lambda rows: edit(rows[n]))


def count_of_starts(path):
    """Every place says the same count of starts, and it is no number."""
    def words(d):
        d.update(starts=str(d["starts"]))
    step("open", words)(path)
    step("inspection", lambda d: (words(d), words(d["devices"])))(path)
    change(path, "guest.jsonl", lambda rows: [words(a["devices"]) for a in rows if "devices" in a])
    recount(path)


def answered_before_the_next_linux(path):
    """After it was there the caller asked only for the last number, and that says nothing of the machine's devices."""
    asked = [m for m in record.rows(path / "caller.jsonl") if m["op"] == "challenge"][-1]
    back(path, asked["t_ms"] + 1)


def after_the_end(path):
    """The caller wrote the end of the connection down before the last answer."""
    end = record.rows(path / "guest.jsonl")[-1]["t_ms"] - 1
    change(path, "events.jsonl", lambda rows: [row.update(t_ms=min(row["t_ms"], end)) for row in rows])


def verdict(edit):
    """What the caller itself says at the end, in both places."""
    def alter(path):
        step("close", edit)(path)
        change(path, "verdict.json", lambda rows: edit(rows[0]))
    return alter


def with_second(edit):
    """The server went on to a whole one, so its second Linux is not the one that runs at the end."""
    def alter(path):
        full_server(path)
        step("second_linux", lambda d: edit(d, record.rows(path / "meta.json")[0]))(path)
    return alter


def still(path):
    """The guest's clock stood still between the last two answers."""
    clock = record.rows(path / "guest.jsonl")[-2]["clock"]
    answer(lambda a: a.update(clock=clock), "finish")(path)


def other_first(first):
    return "guest" if first == "caller" else "caller"


def other_console(path):
    shutil.copy(path / "console-7.log", path / "console-8.log")
    step("panic", lambda d: d.update(console="console-8.log"))(path)


def before_the_order(path):
    offset = next(e["data"]["offset"] for e in record.rows(path / "events.jsonl") if e["step"] == "dispatch")
    step("panic", lambda d: d.update(console_from=offset - 1))(path)


# The number of the rule in README.md, the check that holds it, what happened, the answer.
# With 0 it is about the files themselves.
CASES = {
    "the mark of a round with another seed": (0, "server", step("boundary", lambda d: d.update(seed=d["seed"] + 1)),
                                              "INCOMPLETE", "missing_trial"),
    "the mark of a round with another name": (0, "server", step("boundary", lambda d: d.update(event_id="0" * 32)),
                                              "INCOMPLETE", "missing_trial"),
    "only one connection": (0, "server", step("open", lambda d: d.update(streams=1)), "INCOMPLETE", "missing_stream"),
    "a crash that was not planted": (1, "crash", step("panic", lambda d: d.update(planted="hung")),
                                     "INCOMPLETE", "missing_crash"),
    "two crashes at once": (1, "crash", step("panic", lambda d: d.update(hits=2)), "INCOMPLETE", "missing_crash"),
    "another Linux before the crash than at the start": (1, "crash", step(
        "kernel_changed", lambda d: d.update(before=one_more(d["before"]))), "INCOMPLETE", "missing_crash"),
    "a second Linux that does not say what it is": (1, "taken_over", step("second_linux", lambda d: d.update(build="")),
                                                    "INCOMPLETE", "missing_second_linux"),
    "at the end another Linux than the second one": (1, "taken_over", step(
        "second_linux", lambda d: d.update(boot=one_more(d["boot"]))), "INCOMPLETE", "missing_second_linux"),
    "a last line from before the order": (2, "requests", step("panic", lambda d: d.update(seen_ms=d["asked_ms"] - 1)),
                                          "INCOMPLETE", "missing_crash_times"),
    "an answer from before its question": (3, "replies", before_it_was_asked, "FAIL", "times_disagree"),
    "an answer after the longest wait": (3, "replies", later, "FAIL", "guest_silent"),
    "more crashes than planted": (1, "crash", console(lambda s: s + ["[    9.0] Kernel panic - not syncing: hung"]),
                                  "FAIL", "server_crashed_again"),
    "a lockup of the second Linux": (1, "crash", console(lambda s: s + [
        "[    9.0] watchdog: BUG: soft lockup - CPU#0 stuck for 26s!"]), "FAIL", "server_crashed_again"),
    "no console of the server": (1, "crash", without("console-7.log"), "INCOMPLETE", "missing_crash"),
    "the same Linux after it": (1, "crash", lambda p: [
        step("kernel_changed", lambda d: d.update(after=d["before"]))(p),
        meta(lambda m: m.update(server_boot_after=m["server_boot_before"]))(p)], "FAIL", "same_kernel"),
    "the worker that ran all the time": (1, "worker", new_worker(lambda row, _: row["data"].update(after="a" * 32)),
                                         "INCOMPLETE", "missing_worker_restart"),
    "a new worker without a name": (1, "worker", new_worker(lambda row, _: row["data"].pop("after")),
                                    "INCOMPLETE", "missing_worker"),
    "a new worker before the old connections": (1, "worker", new_worker(lambda row, second: row.update(t_ms=second - 1)),
                                                "FAIL", "times_disagree"),
    "no record of the crash": (1, "taken_over", console(lambda s: [r.split(" elfcorehdr")[0] for r in s]),
                               "INCOMPLETE", "missing_crash_record"),
    "an unknown second Linux": (1, "taken_over", drop("second_linux"),
                                        "INCOMPLETE", "missing_second_linux"),
    "another second Linux": (1, "taken_over", step("second_linux", lambda d: d.update(release="7.1")),
                             "INCOMPLETE", "missing_second_linux"),
    "no request in the crash": (2, "requests", quiet_crash, "INCOMPLETE", "no_request_met_the_crash"),
    "times that do not fit": (2, "requests", step("panic", lambda d: d.update(asked_ms=d["asked_ms"] - 1)),
                              "INCOMPLETE", "missing_crash_times"),
    "a number twice": (3, "numbers", answer(lambda r: r.update(count=r["count"] - 1), "finish"),
                       "FAIL", "out_of_order"),
    "a wrong signature": (3, "proofs", answer(lambda r: r.update(proof=one_more(r["proof"])), "finish"),
                          "FAIL", "chain_or_challenge"),
    "no answer after the crash": (3, "carried", back_late, "INCOMPLETE", "no_reply_after_crash"),
    "a line that is not the guest's": (4, "spoke", other_pulse, "FAIL", "wrong_pulse"),
    "a line from before the crash": (4, "spoke", buffered, "INCOMPLETE", "unproven_pulse"),
    "one start more on the disk": (5, "starts", devices(lambda d: d.update(starts=d["starts"] + 1)),
                                   "FAIL", "machine_started_again"),
    "one start more by the word of a new connection": (5, "starts", step("inspection", lambda d: d.update(starts=d["starts"] + 1)),
                                                       "FAIL", "machine_started_again"),
    "a new connection without a count of starts": (5, "starts", step("inspection", lambda d: d.pop("starts")),
                                                   "INCOMPLETE", "missing_starts"),
    "no count of starts": (5, "starts", devices(lambda d: d.pop("starts")), "INCOMPLETE", "missing_starts"),
    "virtax started it again": (5, "starts", meta(lambda m: m["after"].update(made="later")),
                                "FAIL", "machine_changed"),
    "a whole server without virtax": (5, "starts", no_one_to_ask, "INCOMPLETE", "missing_machine"),
    "a second Linux without virtax": (5, "starts", meta(lambda m: m.update(after=dict(id="m-played", phase="unknown"))),
                                      "INCOMPLETE", "missing_machine"),
    "a new guest": (6, "new_connection", step("inspection", lambda d: d.update(boot=one_more(d["boot"]))),
                    "FAIL", "guest_restarted"),
    "a second guest with the same boot ID": (6, "new_connection", step(
        "inspection", lambda d: d.update(ram_hash=one_more(d["ram_hash"]))), "FAIL", "identity_changed"),
    "another disk under the same guest": (6, "new_connection", step(
        "inspection", lambda d: d.update(disk=one_more(d["disk"]))), "FAIL", "identity_changed"),
    "another guest on a new connection beside the old ones": (6, "new_connection", step(
        "new_connection", lambda d: d.update(boot=one_more(d["boot"]))), "FAIL", "guest_restarted"),
    "a new connection to one without the word": (6, "new_connection", step(
        "new_connection", lambda d: d.update(word_ok=False)), "FAIL", "wrong_word"),
    "no second look": (6, "new_connection", drop("inspection"), "INCOMPLETE", "missing_inspection"),
    "a processor that stands still": (7, "processors", lambda p: devices(lambda d: d["cpus"].update(
        {"1": record.rows(p / "guest.jsonl")[0]["devices"]["cpus"]["1"]}))(p), "FAIL", "processor_stalled"),
    "a last look with the processors of before": (7, "processors", as_before("cpus", "timers"), "FAIL", "processor_stalled"),
    "a last look with the timers of before": (7, "processors", as_before("timers"), "FAIL", "timer_stalled"),
    "a last look with the counts of the question before it": (7, "processors", lambda p: step("inspection", lambda d: d["devices"].update(
        cpus=record.rows(p / "guest.jsonl")[-2]["devices"]["cpus"]))(p), "FAIL", "processor_stalled"),
    "a timer that never fires": (7, "processors", devices(lambda d: d["timers"].update(
        {"1": [d["timers"]["1"][0]] * 2})), "FAIL", "timer_stalled"),
    "one processor less": (7, "processors", devices(lambda d: [d[k].pop("1") for k in ("cpus", "timers")]),
                           "FAIL", "processors_changed"),
    "made with more processors": (7, "processors", meta(lambda m: [m[k].update(cpus=3) for k in (
        "before", "after")]), "FAIL", "processors_changed"),
    "no timer of one processor": (7, "processors", devices(lambda d: d["timers"].pop("1")),
                                  "INCOMPLETE", "missing_timers"),
    "a guest that does not say its Linux": (7, "processors", devices(lambda d: d.pop("kernel")), "INCOMPLETE", "missing_kernel"),
    "a guest with another kind of Linux": (7, "processors", devices(lambda d: d.update(kernel="Linux")), "FAIL", "guest_kernel"),
    "a confirmed number is gone": (8, "disk", lambda p: answer(shorter)(p), "FAIL", "disk_lost_writes"),
    "numbers that were gone at the first look": (8, "disk", answer(lambda a: a.update(found=[0, sha(b"")]), "arm"),
                                                 "FAIL", "disk_lost_writes"),
    "something else at the first look": (8, "disk", answer(lambda a: a.update(found=[a["found"][0], "0" * 64]), "arm"),
                                         "FAIL", "disk_lost_writes"),
    "an answer without a look at the disk before it": (8, "disk", answer(lambda a: a.pop("found"), "arm"),
                                                       "INCOMPLETE", "missing_disk"),
    "an answer with a look that says nothing": (8, "disk", answer(lambda a: a.update(found=[0]), "arm"),
                                                "INCOMPLETE", "missing_disk"),
    "a new write reads as the old one": (8, "disk", lambda p: devices(lambda d: d.update(
        readback=record.rows(p / "guest.jsonl")[0]["devices"]["readback"]))(p), "FAIL", "disk_readback"),
    "no look at the disk": (8, "disk", devices(lambda d: d.pop("kept")), "INCOMPLETE", "missing_disk"),
    "the host saw no line": (9, "console", step("inspection", lambda d: d.update(printed=False)),
                             "FAIL", "console_stalled"),
    "the lines of the host are gone": (9, "console", without("guest-console.log"),
                                       "INCOMPLETE", "missing_console"),
    # Of the files themselves, and what no other check sees.
    "an error of the guest": (0, "events", more_steps(("guest_error", {})), "FAIL", "guest_error"),
    "a connection that was made again": (0, "events", more_steps(("reconnect", {})), "FAIL", "reconnect"),
    "a time that is no whole number": (0, "events", row_of("new_connection", lambda e: e.update(t_ms=e["t_ms"] + .5)),
                                       "INCOMPLETE", "missing_events"),
    "a step from before the one before it": (0, "events", row_of("new_connection", lambda e: e.update(t_ms=0)),
                                             "FAIL", "times_disagree"),
    "a line with the number of another": (0, "events", row_of("new_connection", lambda e: e.update(line=e["line"] + 1)),
                                          "INCOMPLETE", "missing_events"),
    "a line of another file": (0, "events", row_of("new_connection", lambda e: e.update(file="caller.jsonl")),
                               "INCOMPLETE", "missing_events"),
    "a line without a count": (0, "events", row_of("new_connection", lambda e: e.pop("count")), "INCOMPLETE", "missing_events"),
    "a step after the end": (0, "closing", more_steps(("later", {}), last=True), "INCOMPLETE", "missing_closing"),
    "another verdict than in the last step": (0, "closing", line_of("verdict.json", 0, lambda d: d.update(first_count=4)),
                                              "INCOMPLETE", "missing_closing"),
    "a caller with fewer numbers": (0, "closing", verdict(lambda d: d.update(last_count=d["last_count"] - 1)),
                                    "INCOMPLETE", "missing_closing"),
    "a caller with another end of the chain": (0, "closing", verdict(lambda d: d.update(chain=one_more(d["chain"]))),
                                               "FAIL", "chain_or_challenge"),
    "a caller that called it done": (0, "closing", verdict(lambda d: d.update(verdict="PASS", reason="continuous")),
                                     "INCOMPLETE", "missing_closing"),
    "a first question from before the connection": (0, "order", lambda p: row_of("open", lambda e: e.update(
        t_ms=record.rows(p / "caller.jsonl")[0]["t_ms"] + 1))(p), "FAIL", "times_disagree"),
    "an answer after the end of the connection": (0, "order", after_the_end, "FAIL", "times_disagree"),
    "a plan with the other side first": (0, "server", meta(lambda m: m.update(first=other_first(m["first"]))),
                                         "INCOMPLETE", "missing_trial"),
    "a caller that let the other side begin": (0, "server", step("open", lambda d: d.update(first=other_first(d["first"]))),
                                               "INCOMPLETE", "missing_trial"),
    "a server that had more to do in its panic": (0, "server", meta(lambda m: m.update(post_notifiers=True)),
                                                  "INCOMPLETE", "missing_server"),
    "a server without a number": (0, "server", meta(lambda m: m.update(server=0)), "INCOMPLETE", "missing_server"),
    "a server with a number that none has": (0, "server", meta(lambda m: m.update(server=100)), "INCOMPLETE", "missing_server"),
    "a server without a release of virtax": (0, "server", meta(lambda m: m.update(virtax=119)), "INCOMPLETE", "missing_server"),
    "a round without a name": (0, "server", meta(lambda m: m.update(event_id="1")), "INCOMPLETE", "missing_server"),
    "an order to crash of another round": (1, "crash", step("dispatch", lambda d: d.update(event_id="0" * 32)),
                                           "INCOMPLETE", "missing_crash"),
    "a crash of another server": (1, "crash", step("panic", lambda d: d.update(server=8)), "INCOMPLETE", "missing_crash"),
    "another console": (1, "crash", other_console, "INCOMPLETE", "missing_crash"),
    "a console from before the order": (1, "crash", before_the_order, "INCOMPLETE", "missing_crash"),
    "another line than the console has": (1, "crash", step("panic", lambda d: d.update(line=d["line"] + " again")),
                                          "INCOMPLETE", "missing_crash"),
    "a Linux that runs for less than no time": (1, "crash", step("kernel_changed", lambda d: d.update(up_ms=-1)),
                                                "INCOMPLETE", "missing_uptime"),
    "a second Linux without a name": (1, "taken_over", with_second(lambda d, m: d.update(boot="second")),
                                      "INCOMPLETE", "missing_second_linux"),
    "a second Linux that was there before the crash": (1, "taken_over", with_second(lambda d, m: d.update(
        boot=m["server_boot_before"])), "INCOMPLETE", "missing_second_linux"),
    "a second Linux in a round that has none": (1, "taken_over", lambda p: [full_server(p), meta(
        lambda m: m.update(stage="restarted"))(p)], "INCOMPLETE", "missing_second_linux"),
    "an answer without the guest's memory": (5, "same_guest", answer(lambda a: a.pop("ram_hash"), "arm"),
                                             "INCOMPLETE", "missing_same_guest"),
    "an answer to something else": (3, "replies", answer(lambda a: a.update(op="work"), "arm"), "FAIL", "chain_or_challenge"),
    "an answer with another chain": (3, "replies", answer(lambda a: a.update(
        chain=one_more(a["chain"]), reverse=one_more(a["chain"])), "arm"), "FAIL", "chain_or_challenge"),
    "a question of another round": (3, "replies", line_of("caller.jsonl", -1, lambda m: m.update(
        session=one_more(m["session"]))), "FAIL", "chain_or_challenge"),
    "the other connection counts otherwise": (3, "replies", answer(lambda a: a.update(reverse=one_more(a["reverse"])), "arm"),
                                              "FAIL", "reverse_sequence"),
    "a clock that stands still": (3, "replies", still, "FAIL", "clock_not_advancing"),
    "a signature that the caller refused": (3, "proofs", answer(lambda a: a.update(proof_ok=False), "arm"),
                                            "FAIL", "chain_or_challenge"),
    "a signature that the caller did not look at": (3, "proofs", answer(lambda a: a.update(proof_ok=None), "arm"),
                                                    "INCOMPLETE", "missing_proofs"),
    "a caller that waited for another signature": (3, "proofs", line_of("caller.jsonl", -1, lambda m: m.update(
        expected_proof=one_more(m["expected_proof"]))), "FAIL", "chain_or_challenge"),
    "counters from before the answer": (3, "one_connection", line_of("tcp.jsonl", 1, lambda c: c.update(t_ms=0)),
                                        "FAIL", "times_disagree"),
    "counters that do not begin at the start": (3, "one_connection", line_of("tcp.jsonl", 0, lambda c: c.update(count=1)),
                                                "INCOMPLETE", "missing_one_connection"),
    "only the last number after the crash": (3, "carried", answered_before_the_next_linux,
                                             "INCOMPLETE", "no_reply_after_crash"),
    "a count of starts that is no number": (5, "starts", count_of_starts, "INCOMPLETE", "missing_starts"),
    "a machine that did not run before": (5, "starts", meta(lambda m: [m[k].update(phase="stopped") for k in (
        "before", "after")]), "INCOMPLETE", "missing_machine"),
    "a host that did not look for the line": (9, "console", step("inspection", lambda d: d.update(printed=None)),
                                              "INCOMPLETE", "missing_console"),
    "a guest that says nothing of its console": (9, "console", devices(lambda d: d.pop("console")),
                                                 "INCOMPLETE", "missing_console"),
    "a server that died by itself": (10, "platform_faults", console(lambda s: s + [
        "app[1]: segfault at a12 ip ab error 44 in libc"]), "INVALID", "server_fault"),
    "no search for that": (10, "scan", without("console-scan.log"), "INCOMPLETE", "unchecked_server"),
}


@pytest.fixture(params=["1-panic", "2-panic"], ids=["caller first", "guest first"])
def survived(request, recovered, tmp_path):
    return shutil.copytree(recovered / request.param, tmp_path / "round")


def test_everything_shown(survived, replay):
    assert replay(survived) == ("PASS", "crash_survived")
    full_server(survived)
    assert replay(survived) == ("PASS", "crash_survived")


def test_a_round_without_a_crash_says_so(played, replay):
    """Its PASS must not be taken for that of a crash round."""
    assert replay(played / "1-live") == ("PASS", "no_crash_continuous")


def test_a_round_without_a_crash_has_only_its_own_steps(played, tmp_path, replay):
    raw = shutil.copytree(played / "1-live", tmp_path / "raw")
    more_steps(("later", {}))(raw)
    assert replay(raw) == ("INCOMPLETE", "unexpected_step")


def test_a_caller_that_asks_something_else(tmp_path, replay):
    """Each answer is right. But the questions are not those of the plan, so it is not that round."""
    with pytest.MonkeyPatch.context() as patch:
        exchange = Witness.exchange

        def one_more(self, op, timeout=None):
            if op == "challenge":
                exchange(self, "work", timeout)
            return exchange(self, op, timeout)
        patch.setattr(Witness, "exchange", one_more)
        root = play(tmp_path, 1, "live")
    assert replay(root / "1-live") == ("INCOMPLETE", "missing_questions")


def test_what_is_wrong_stands_side_by_side(played, tmp_path, replay):
    """The guest is another one, and the disk has lost numbers. Both are said, in each order."""
    raw = shutil.copytree(played / "1-panic", tmp_path / "raw")
    plain = replay(raw, all=True)
    assert plain["reasons"][0] == "guest_restarted" and "disk_lost_writes" not in plain["reasons"]
    assert plain["on_disk"] >= plain["confirmed"] > 5
    chains = judge.Round(raw).chains
    for left in (3, 0):
        data = b"".join(map(block, chains[:left]))
        step("inspection", lambda d: d["devices"].update(kept=[len(data), sha(data)]))(raw)
        found = replay(raw, all=True)
        assert found["reasons"][0] == "guest_restarted" and "disk_lost_writes" in found["reasons"]
        assert (found["confirmed"], found["on_disk"]) == (plain["confirmed"], left)
    # Something else in its place is no number of numbers.
    step("inspection", lambda d: d["devices"].update(kept=[BLOCK, "0" * 64]))(raw)
    found = replay(raw, all=True)
    assert "disk_lost_writes" in found["reasons"] and found["on_disk"] is None


def test_an_orderly_restart_keeps_the_disk(played, tmp_path, replay):
    from run import observed
    raw = shutil.copytree(played / "1-restart", tmp_path / "raw")
    trial = record.rows(raw / "meta.json")[0]["trial"]
    found = replay(raw, all=True)
    assert found["on_disk"] == found["confirmed"] > 0 and observed(raw, trial)
    step("inspection", lambda d: d["devices"].update(kept=[0, sha(b"")]))(raw)
    assert replay(raw)[1] == "guest_restarted" and not observed(raw, trial)


def test_all_ten_points_have_both_answers():
    for point in range(1, 11):
        verdicts = {v for n, _, _, v, _ in CASES.values() if n == point}
        assert "INCOMPLETE" in verdicts
        # Without a request in the crash nothing is wrong, there is only nothing to see.
        assert len(verdicts) == 2 or point == 2


@pytest.fixture(scope="session")
def weaker(tmp_path_factory):
    """The second judge without one of its checks."""
    folder, built = tmp_path_factory.mktemp("weaker"), {}
    source = SOURCE.read_text()
    shutil.copy(SOURCE.with_name("bars.json"), folder)
    cut = {"platform_faults": ("fault.Match(b)", "len(b) < 0"),
           "scan": ('!ok || !bytes.HasPrefix(b, []byte("checked "))', "ok && b == nil")}

    def build(check):
        if check not in built:
            old, new = cut.get(check, (f'\t{{"{check}", ', None))
            assert source.count(old) == 1
            if new is None:
                old = next(s for s in source.splitlines(keepends=True) if s.startswith(old))
                new = ""
            (folder / f"{check}.go").write_text(source.replace(old, new))
            subprocess.run(["go", "build", "-o", folder / check, folder / f"{check}.go"], check=True, timeout=90)
            built[check] = folder / check
        return built[check]
    return build


@pytest.mark.parametrize("name", CASES)
def test_crash_round(survived, replay, weaker, tmp_path, monkeypatch, name):
    _, check, happens, verdict, reason = CASES[name]
    happens(survived)
    assert replay(survived) == (verdict, reason)
    # A judge that lacks this one check has nothing to say about it.
    assert reason not in record.go(weaker(check), tmp_path / "packed")["reasons"]
    if check == "platform_faults":
        monkeypatch.setattr(judge, check, lambda text: [])
    elif check == "scan":
        monkeypatch.setattr(judge, "text", lambda path, *reason: "checked ")
    checks = [c for c in judge.CHECKS if c.__name__ != check]
    assert reason not in judge.report(survived, checks)["reasons"]


@pytest.mark.parametrize("asked,there,answer", [
    (0, 0, "PASS"), (1, 0, "PASS"), (1, 1, "PASS"), (0, 1, "FAIL"), (1, 2, "FAIL"), (1, .5, "FAIL"), (1, -1, "FAIL")])
def test_a_write_that_was_never_confirmed(recovered, tmp_path, replay, asked, there, answer):
    """It may be on the disk or not. What is there has to be whole, in order, and the end."""
    raw = shutil.copytree(recovered / "1-panic", tmp_path / "raw")
    rows = record.rows(raw / "caller.jsonl")
    session = next(e["data"]["session"] for e in record.rows(raw / "events.jsonl") if e["step"] == "open")
    chains = [session]
    for row in rows + [dict(rows[-1], count=len(rows) + n, nonce=f"{n:064}") for n in (1, 2)]:
        chains.append(advance(chains[-1], row["count"], row["nonce"]))
    data = b"".join(map(block, chains[1:]))[:int((len(rows) + there) * BLOCK)]
    step("inspection", lambda d: d["devices"].update(kept=[len(data), sha(data)]))(raw)
    r = judge.Round(raw)
    r.asked += [dict(rows[-1], count=len(rows) + 1, nonce=f"{1:064}")] * asked
    r.chains = chains[1:len(r.asked) + 1]
    try:
        judge.disk(r)
        assert answer == "PASS"
    except judge.Violation as exc:
        assert (answer, str(exc)) == ("FAIL", "disk_lost_writes")
    if not asked:
        assert replay(raw)[0] == answer


def test_the_memory_does_not_vouch_for_the_disk(tmp_path, replay, monkeypatch):
    """The disk lost a confirmed number. The guest lives on with its memory, where the file is whole."""
    root = play(tmp_path, 1, "panic", away=1, takeover=True, forgets=True)
    assert replay(root / "1-panic") == ("FAIL", "disk_lost_writes")
    server, = tmp_path.glob("server-*")
    ledger, = [p.read_bytes() for p in server.glob("witness.numbers-*")]
    lost = int((server / "lost-block").read_text())
    chains = judge.Round(root / "1-panic").chains
    assert ledger[lost*BLOCK:][:BLOCK] == block(chains[lost])


def test_a_lost_number_that_was_written_again(tmp_path, replay):
    """The disk lost a confirmed number, and the guest put it back before anybody asked. All later looks find it. It can
    be on its way with one write when the server stops, so that the look before it is from before the crash."""
    root = play(tmp_path, 2, "panic", away=1, takeover=True, forgets=2)
    for name in ("1-panic", "2-panic"):
        assert replay(root / name) == ("FAIL", "disk_lost_writes")
        assert not judge.report(root / name)["on_disk"]


def test_a_number_counts_only_if_every_look_found_it(recovered, tmp_path, replay):
    raw = shutil.copytree(recovered / "1-panic", tmp_path / "raw")
    before = replay(raw, all=True)
    asked = [m["op"] for m in record.rows(raw / "caller.jsonl")].index("challenge") + 1
    assert before["on_disk"] == before["confirmed"] == asked + 1
    # Nothing is there after the crash. In the end all of it is.
    devices(lambda d: d.update(kept=[0, sha(b"")]))(raw)
    said = replay(raw, all=True)
    assert (said["verdict"], said["on_disk"]) == ("FAIL", 1) and "disk_lost_writes" in said["reasons"]
    devices(lambda d: d.update(kept=[BLOCK, "0" * 64]))(raw)
    assert replay(raw, all=True)["on_disk"] is None


@pytest.fixture
def filesystem(tmp_path):
    """A small ext4 of its own, in a file. This needs root, or sudo without a password."""
    def root(*args):
        subprocess.run(["sudo", "-n"] * bool(os.geteuid()) + list(args), check=True, timeout=30,
                       stdout=subprocess.DEVNULL)

    image, folder = tmp_path / "image", tmp_path / "mounted"
    folder.mkdir()
    with image.open("xb") as f:
        f.truncate(16 * 2**20)
    subprocess.run(["mkfs.ext4", "-q", "-b", str(BLOCK), image], check=True, timeout=30)
    root("mount", "-o", "loop", str(image), str(folder))
    try:
        root("chown", str(os.geteuid()), str(folder))
        yield image, folder
    finally:
        for left in reversed(range(20)):
            try:  # The guest's shell ends a little after its program.
                root("umount", str(folder))
                break
            except subprocess.CalledProcessError:
                if not left:
                    raise
                time.sleep(0.2)


def test_a_real_disk_that_lost_a_confirmed_number(filesystem, service, tmp_path):
    """Linux and ext4 are the real ones here. One block is wiped below them, on the device itself."""
    image, folder = filesystem
    target = service(folder)
    w = Witness.open(target, tmp_path / "well")
    w.mark("boundary", {"case": "live"})
    assert w.check()["reason"] == "continuous"
    w = Witness.open(target, tmp_path / "wiped")
    w.mark("boundary", {"case": "live"})
    lost, numbers = block(w.written[1]), folder / ledger(w.session)
    # Locked, or a Linux that is short of memory drops what it knows of the file and reads it from the disk again.
    with image.open("r+b") as f, numbers.open("rb") as kept, mmap(
            kept.fileno(), 0, prot=PROT_READ, flags=MAP_SHARED | MAP_LOCKED):
        disk = f.read()
        assert disk.count(lost) == 1 and disk.index(lost) % BLOCK == 0
        f.seek(disk.index(lost))
        f.write(bytes(BLOCK))
        f.flush()
        os.fsync(f.fileno())
        os.posix_fadvise(kept.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        assert numbers.read_bytes() == b"".join(map(block, w.written))
    assert w.check()["reason"] == "disk_lost_writes"


def test_what_helped_by_hand_does_not_count(survived, replay):
    from run import observed
    trial = record.rows(survived / "meta.json")[0]["trial"]
    assert observed(survived, trial)
    meta(lambda m: m.update(by_hand=["the network card was unbound"]))(survived)
    assert replay(survived) == ("PASS", "crash_survived")
    assert not observed(survived, trial)


# virtax' own releases, each with the commit that its `vx` names, and a commit of ours.
OLD, NEW = "0f4ed9dccf6d9d2bd8edb43688d1fee419f07a7d", "bf8e61e60e770c839b10fc7e5bd153cf838e2e04"
V20 = "29f53836edd998a25ee6ca6dd8ad66c9b3f6311c"
V21 = "defc4b89c7bf02fb8206424f1e828d8444fabe9f"
OURS = "0123456789abcdef0123456789abcdef01234567"


@pytest.mark.parametrize("version,plain,ours", [
    (f"vx 0.1.18, built from {OLD}.", True, True),
    (f"vx 0.1.19, built from {NEW}.", True, True),
    (f"vx 0.1.20, built from {V20}.", True, True),
    (f"vx 0.1.21, built from {V21}.", True, True),
    # A build of ours says the release that it was made from, and our commit twice: in short and whole.
    (f"vx 0.1.18+ayw.0123456789ab, built from {OURS}.", False, True),
    (f"vx 0.1.19+ayw.0123456789ab, built from {OURS}.", False, True),
    (f"vx 0.1.20+ayw.0123456789ab, built from {OURS}.", False, True),
    (f"vx 0.1.21+ayw.0123456789ab, built from {OURS}.", False, True),
    # Another commit than the one in the list of our builds, or not the same one twice.
    (f"vx 0.1.19+ayw.1123456789ab, built from 1{OURS[1:]}.", False, False),
    (f"vx 0.1.19+ayw.1123456789ab, built from {OURS}.", False, False),
    (f"vx 0.1.19+ayw.0123456789ab, built from {NEW}.", False, False),
    (f"vx 0.1.19+ayw.{NEW[:12]}, built from {NEW}.", False, False),
    (f"vx 0.1.17+ayw.0123456789ab, built from {OURS}.", False, False),
    (f"vx 0.1.19, built from {OURS}.", False, False),
    (f"vx 0.1.19, built from {OLD}.", False, False),
    (f"vx 0.1.21, built from {V20}.", False, False),
    (f"vx 0.1.20, built from {V21}.", False, False),
    (f"vx 0.1.20, built from {NEW}.", False, False),
    (f"vx 0.1.19, built from {V20}.", False, False),
    (f"vx 0.1.18, built from {NEW}.", False, False),
    (f"vx 0.1.18+other.0123456789ab, built from {OURS}.", False, False),
    (f"vx 0x1.18, built from {OLD}.", False, False),
    ("vx 0.0.0, built from unknown.", False, False)])
def test_which_virtax_counts(survived, played, tmp_path, replay, version, plain, ours):
    """Ours may take over. The control is a virtax as its makers publish it."""
    control = shutil.copytree(played / "1-live", tmp_path / "control")
    for path, right, name in ((survived, ours, "crash_survived"), (control, plain, "no_crash_continuous")):
        meta(lambda m: (m.update(virtax=version), m["provenance"].update(build=OURS)))(path)
        assert replay(path) == (("PASS", name) if right else ("INCOMPLETE", "other_virtax"))


@pytest.mark.parametrize("build", [None, "0123456789ab", 7, ["0123456789ab"]])
def test_a_build_of_ours_that_is_in_no_list(survived, replay, build):
    meta(lambda m: (m.update(virtax=f"vx 0.1.19+ayw.0123456789ab, built from {OURS}."),
                    m["provenance"].update(build=build)))(survived)
    assert replay(survived) == ("INCOMPLETE", "other_virtax")
    meta(lambda m: m.pop("provenance"))(survived)
    assert replay(survived) == ("INCOMPLETE", "other_virtax")


def test_the_list_of_our_build(tmp_path, monkeypatch):
    """release.sh writes it. What the server says of itself is compared with that."""
    made = tmp_path / "release.txt"
    made.write_text(f"# Made by a script.\ncommit {OURS}\nvirtax {NEW}\nfrom https://server.example\n")
    monkeypatch.setenv("AYW_BUILD", str(made))
    assert virtax.Rig(7).build == OURS
    made.write_text(f"commit {OURS[:12]}\n")
    with pytest.raises(ValueError, match="commit"):
        virtax.Rig(7)
    monkeypatch.setenv("AYW_BUILD", str(tmp_path / "none"))
    with pytest.raises(OSError):
        virtax.Rig(7)


def test_both_judges_know_the_release_of_today():
    """tests/qemu/virtax.txt names the release that is loaded for new rounds, docs/VIRTAX-IMPORT.md its commit."""
    root = Path(__file__).resolve().parents[2]
    commit = judge.VIRTAX[virtax.TODAY]
    assert f"version v{virtax.TODAY}, commit `{commit}`" in (root / "docs/VIRTAX-IMPORT.md").read_text()


@pytest.mark.parametrize("line,right", [
    (f"vx {virtax.TODAY}, built from {judge.VIRTAX[virtax.TODAY]}.", True),
    (f"vx 0.1.18, built from {OLD}.", False), (f"vx 0.1.19+ayw.0123456789ab, built from {OURS}.", False)])
def test_new_rounds_are_made_with_the_release_of_today(line, right):
    rig = virtax.Rig(7)
    rig.version = line
    if right:
        return rig.right_release()
    with pytest.raises(ValueError, match="unexpected virtax build"):
        rig.right_release()


def test_a_plain_restart_is_no_takeover(survived, replay):
    """It cannot be given that name: the plan of the round has to say so, and the second Linux to fit."""
    meta(lambda m: m["trial"].update(takeover=False, expected="FAIL", reason="guest_restarted"))(survived)
    assert replay(survived) == ("INCOMPLETE", "missing_second_linux")
