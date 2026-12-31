"""A server that goes over to another Linux because it is told to. The rounds here are played, and no result."""
import json
import subprocess
import sys

import pytest

from conftest import apart, change, play
import faults
from record import rows
import run
from stand import GOES, LINE, SECOND, Stand


@pytest.mark.parametrize("number", [1, 2])
def test_both_judges_find_the_machine_after_a_change(ordered, replay, number):
    path = ordered / f"{number}-change"
    assert replay(path) == ("PASS", "change_survived")
    row = rows(ordered / "rounds.jsonl")[number - 1]
    assert (row["verdict"], row["observed"], row["hits"]) == ("PASS", "change_survived", 1)
    end, = [e["data"] for e in rows(path / "events.jsonl") if e["step"] == "panic"]
    assert (end["planted"], end["to"], end["line"]) == ("change", SECOND, GOES)
    order = rows(ordered.parent / "orders.jsonl")[number - 1]
    assert (order["case"], order["to"]) == ("change", SECOND)


def console(path, *lines):
    """The console of this round, with these lines in place of the one with which the server goes."""
    log, = path.glob("console-7.log")
    text = log.read_text()
    assert text.count(GOES) == 1
    log.write_text(text.replace(GOES, "\n".join(lines)))


@pytest.mark.parametrize("wrong,answer", [
    # It crashed, whatever was ordered.
    (lambda path: console(path, LINE), ("INCOMPLETE", "missing_crash")),
    (lambda path: console(path, GOES, LINE), ("INCOMPLETE", "missing_crash")),
    (lambda path: console(path, "[   12.000000] BUG: kernel NULL pointer", GOES), ("INCOMPLETE", "missing_crash")),
    # Nothing says that it went.
    (lambda path: console(path, "[   12.000000] virtax_host: it does not go over"), ("INCOMPLETE", "missing_crash")),
    # The Linux that runs is another one than the one that was ordered.
    (lambda path: change(path, "events.jsonl", lambda lines: [
        e["data"].update(to="7.0.0-other") for e in lines if e["step"] == "panic"]), ("FAIL", "other_linux")),
    # The next Linux crashed too.
    (lambda path: (path / "console-7.log").write_text((path / "console-7.log").read_text() + LINE + "\n"),
     ("FAIL", "server_crashed_again")),
])
def test_a_change_that_was_none(ordered, tmp_path, replay, wrong, answer):
    path = apart(ordered / "1-change", tmp_path)
    wrong(path)
    assert replay(path) == answer


def test_a_crash_is_no_change_and_a_change_no_crash(ordered, recovered, tmp_path, replay):
    """The case of a round says which of the two its console has to have."""
    path = apart(recovered / "1-panic", tmp_path)
    log, = path.glob("console-7.log")
    log.write_text(log.read_text().replace(LINE, GOES))
    change(path, "events.jsonl", lambda lines: [e["data"].update(line=GOES) for e in lines if e["step"] == "panic"])
    assert replay(path) == ("INCOMPLETE", "missing_crash")


OTHER = "f" * 64


def test_a_change_may_bring_another_module_with_it(ordered, tmp_path, replay):
    """The one that ran before is another build then. The one that runs after it has to be that of the release."""
    path = apart(ordered / "1-change", tmp_path)
    change(path, "meta.json", lambda lines: lines[0]["provenance"]["running"].update(virtax_host=[OTHER]))
    assert replay(path) == ("PASS", "change_survived")
    for module, answer in (([OTHER], "other_programs"), ([], "missing_provenance"), (None, "missing_provenance")):
        change(path, "events.jsonl", lambda lines: [
            e["data"].update(module=module) for e in lines if e["step"] == "kernel_changed"])
        assert replay(path) == ("INCOMPLETE", answer)


def test_a_crash_never_ran_another_module(recovered, tmp_path, replay):
    path = apart(recovered / "1-panic", tmp_path)
    change(path, "meta.json", lambda lines: lines[0]["provenance"]["running"].update(virtax_host=[OTHER]))
    assert replay(path) == ("INCOMPLETE", "other_programs")


def test_the_module_says_what_the_judges_look_for():
    source = (run.SEARCH.parents[2] / "virtax/worker/kernel/c/crash.c").read_text()
    said = GOES.split("] ", 1)[1]
    assert f'pr_emerg("{said}\\n");' in source
    assert faults.CHANGE.fullmatch(GOES) and not faults.CHANGE.fullmatch(LINE)
    driver = (run.SEARCH.parents[1] / "qemu/server.sh").read_text()
    assert f"goes='{said}'" in driver


def test_only_a_server_with_a_second_linux_can_be_told(tmp_path):
    """Plain virtax has no such order, so there is no round of it."""
    assert list(faults.schedule(faults.catalog(), [3], False, "O")) == []
    assert list(faults.schedule(faults.catalog(), [3], False, "N")) == []
    trial, = faults.schedule(faults.catalog(), [3], True, "O")
    assert (trial["case"], trial["expected"], trial["reason"]) == ("change", "PASS", "change_survived")


@pytest.mark.parametrize("words", [
    ["--suite", "O", "--takeover"], ["--suite", "O", "--to", "7.0.0-44-generic"],
    ["--suite", "N", "--to", "7.0.0-44-generic"], ["--suite", "A", "--takeover", "--to", "7.0.0-44-generic"]])
def test_the_version_belongs_to_a_change(words, tmp_path):
    done = subprocess.run([sys.executable, run.__file__, "--run", "none", "--rig", "qemu", "--rounds", "1", *words],
                          cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 2 and "need --takeover and --to" in done.stderr
    assert not (tmp_path / "results").exists()


def told(said, protected="yes", goes=False):
    """A server that is told to go over to another Linux, says this and stays, or goes all the same."""
    def prepare(rig):
        call, rig.change_to = rig.call, "7.0.0-44-generic"

        def answer(action, *words, timeout=120):
            if action == "crash":
                assert words == ("--by", "change:7.0.0-44-generic")
                (rig.folder / "change.txt").write_text(said)
                if not goes:
                    raise RuntimeError("crash failed (1)")
                return ""
            if action == "ssh" and "raise loaded" in words[0]:
                return protected + "\n"
            return call(action, *words, timeout=timeout)
        rig.call = answer
    return prepare


def test_a_change_that_is_refused_changes_nothing(tmp_path, replay):
    said = "a line before\nNOT CHANGED: virtax's module for it takes over kept memory of format 005 064\n"
    root = play(tmp_path, 1, "live", suite="N", takeover=True, prepare=told(said))
    row, = rows(root / "rounds.jsonl")
    assert (row["verdict"], row["observed"], row["hits"]) == ("PASS", "no_crash_continuous", 1)
    refused, = rows(root / "1-live/refused.json")
    assert refused["said"] == ["NOT CHANGED: virtax's module for it takes over kept memory of format 005 064"]
    assert (refused["to"], refused["protected"]) == ("7.0.0-44-generic", True)
    assert replay(root / "1-live") == ("PASS", "no_crash_continuous")


@pytest.mark.parametrize("wrong", [told("NOT CHANGED: no", goes=True), told("the connection ended"),
                                   told("NOT CHANGED: no", protected="no")])
def test_a_refusal_that_is_none(tmp_path, wrong):
    with pytest.raises(ValueError):
        play(tmp_path, 1, "live", suite="N", takeover=True, prepare=wrong)
    row, = rows(tmp_path / "rounds/rounds.jsonl")
    assert (row["verdict"], row["hits"]) == ("INCOMPLETE", 0)


def test_a_server_that_does_not_go_is_no_round(tmp_path):
    """The driver says why, and nothing was changed."""
    rig = Stand(tmp_path, takeover=True)
    try:
        rig.change_to, call = SECOND, rig.call

        def refuses(action, *words, timeout=120):
            if action == "crash":
                raise RuntimeError("it did not go over: NOT CHANGED: no")
            return call(action, *words, timeout=timeout)
        rig.call = refuses
        w = rig.witness(tmp_path / "round", "caller")
        try:
            with pytest.raises(RuntimeError, match="NOT CHANGED"):
                faults.ordered_change(rig, w, rig.boot, "0" * 32, {})
        finally:
            w.close()
        assert "panic" not in [json.loads(line)["step"] for line in (tmp_path / "round/events.jsonl").read_text().splitlines()]
    finally:
        rig.stop()
