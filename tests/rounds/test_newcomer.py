"""A new connection right after a crash, beside the two old ones. How soon it is answered is measured, and it moves nothing."""
import secrets
import shutil

import pytest

from conftest import change
from record import rows
from test_crash_round import crash
import witness

REST = witness.REST


def steps(raw):
    return {e["step"]: e["data"] for e in rows(raw / "events.jsonl")}


@pytest.mark.parametrize("name", ["1-panic", "2-panic"])
def test_the_same_guest_answers_a_new_connection(recovered, metal, replay, name):
    for root in (recovered, metal):
        found, said = steps(root / name), replay(root / name, all=True)
        new, panic = found["new_connection"], found["panic"]
        assert new["boot"] == found["open"]["boot"] and new["tries"] >= 1
        # The played guest stands still for a second after the last line of the old Linux.
        assert panic["seen_ms"] + REST <= new["began_ms"] <= new["answered_ms"]
        assert new["answered_ms"] - panic["seen_ms"] > 900
        assert said["verdict"] == "PASS" and said["new_connection_ms"] == new["answered_ms"] - panic["asked_ms"]


def test_a_new_start_of_the_guest_answers_it_too(stand, tmp_path):
    """With virtax alone: the number is there, and says whose answer it was. The question tells the new guest no word."""
    rig = stand(new=True)
    rig.word = "a word"
    result, found = crash(rig, tmp_path / "plain")
    assert (result["verdict"], result["reason"]) == ("FAIL", "guest_restarted")
    new = found["new_connection"]
    assert new["boot"] == found["inspection"]["boot"] != found["open"]["boot"]
    assert new["word_ok"] is found["inspection"]["word_ok"] is False


def test_nobody_answers(silence, replay):
    assert "new_connection" not in steps(silence)
    assert replay(silence, all=True)["new_connection_ms"] is None


def test_the_question_writes_nothing(stand):
    rig = stand()
    before = rig.inspection()

    def there():
        return {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in rig.folder.iterdir()}
    files = there()
    for _ in range(20):
        with witness.connect(rig.target, 5) as sock:
            row, _ = witness.handshake(sock, "look", secrets.token_hex(32), witness.now() + 5)
        assert row["boot"] == before["boot"] and row["starts"] == before["starts"] and "devices" not in row
    # The line of `inspection` is repeated on the played serial port for a while. Nothing else grows.
    files.pop("witness.console")
    assert {name: seen for name, seen in there().items() if name != "witness.console"} == files
    after = rig.inspection()
    assert after["devices"]["cpus"] == {k: n + 1 for k, n in before["devices"]["cpus"].items()}


@pytest.mark.parametrize("began,answered,there", [
    (REST, 40, True), (REST - 1, 40, False), (REST, -1, False), (None, None, False)])
def test_only_what_the_old_linux_could_not_answer(recovered, tmp_path, replay, began, answered, there):
    """`began` is counted from the last line of the old Linux, `answered` from there on. No verdict depends on it."""
    raw = shutil.copytree(recovered / "1-panic", tmp_path / "raw")
    panic = steps(raw)["panic"]

    def other(lines):
        if began is None:
            lines[:] = [row for row in lines if row["step"] != "new_connection"]
        for n, row in enumerate(lines, 1):
            row["line"] = n
            if row["step"] == "new_connection":
                row["data"].update(began_ms=panic["seen_ms"] + began, answered_ms=panic["seen_ms"] + began + answered)
    change(raw, "events.jsonl", other)
    said = replay(raw, all=True)
    assert said["verdict"] == "PASS"
    assert said["new_connection_ms"] == (panic["seen_ms"] + began + answered - panic["asked_ms"] if there else None)
