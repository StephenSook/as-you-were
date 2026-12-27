"""The recorded runs of docs/CLUSTER-TEST.md in which a server died of something else than a panic, and the same with one
thing in their files changed."""
import json
from pathlib import Path
import shutil

import pytest

import cluster_sum
import died_sum

RECORDED = Path(__file__).resolve().parents[2] / "results/ways-to-die"
SERIES = sorted(path.name for path in RECORDED.iterdir() if path.is_dir())


def facts(text):
    rows = [json.loads(line.removeprefix("FACT ")) for line in text.splitlines() if line.startswith("FACT ")]
    return {row["id"]: (row["value"], row["n"], row["worst"]) for row in rows}


@pytest.fixture
def place(tmp_path):
    """The two folders with their list, each run unpacked."""
    for series in ("ours", "plain"):
        (tmp_path / series).mkdir()
        for n, packed in enumerate(sorted((RECORDED / series).glob("*.tar.xz"))):
            run = cluster_sum.unpack(packed, tmp_path / f"{series}-{n}", died_sum.MARK)
            run.rename(tmp_path / series / run.name)
            run.parent.rmdir()
    shutil.copy(RECORDED / "orders.txt", tmp_path)
    return tmp_path


def change(path, old, new, count=-1):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, count))


@pytest.mark.parametrize("series", SERIES)
def test_the_recorded_runs_say_what_their_summary_says(series):
    """Every folder there, also one that has no summary yet."""
    assert {"ours", "ours-35828c8be", "plain"} <= set(SERIES)
    assert died_sum.summary(RECORDED / series) == (RECORDED / series / "summary.txt").read_text()


PLAYED_BEFORE = [folder for name in ("ways-to-die", "planted-faults") for folder in sorted((RECORDED.parent / name).iterdir()) if folder.is_dir()]


def test_only_the_recorded_runs_are_taken_without_a_search_for_keys():
    """They were played before died.py searched its runs. Each is known by what the control nodes said in it, and no other run is."""
    known = {}
    for folder in PLAYED_BEFORE:
        with cluster_sum.runs(folder, died_sum.MARK) as found:
            for run in found:
                assert not (run / died_sum.SCAN).exists()
                known[died_sum.known_as(run)] = f"{folder.parent.name}/{folder.name}/{run.name}"
    listed = dict(line.split("  ") for line in died_sum.BEFORE.read_text().splitlines() if not line.startswith("#"))
    assert listed == known and len(known) > 30


@pytest.fixture
def played_now(place):
    """A run as it is played today: its control nodes said something else than those of any recorded one."""
    def searched(word):
        run = place / "ours/reset-1"
        said = run / died_sum.MARK
        said.write_text(said.read_text().rstrip("\n") + " \n")
        if word:
            (run / died_sum.SCAN).write_text(word)
        return place / "ours"
    return searched


def test_a_run_that_was_searched_counts(played_now):
    assert "run reset-1, ordered as" in died_sum.summary(played_now('{"key_scan": "checked"}'))


@pytest.mark.parametrize("word", [None, "", "[]", '{"key_scan": "unchecked"}', '{"key_scan": "FOUND"}'])
def test_a_run_that_was_not_searched_or_holds_a_key_is_refused(played_now, tmp_path, word):
    """Also before it is packed: a packed run is what others get."""
    folder = played_now(word)
    with pytest.raises(ValueError, match="reset-1: the search for keys of its servers says "):
        died_sum.summary(folder)
    with pytest.raises(ValueError, match="reset-1: the search for keys of its servers says "):
        died_sum.pack(folder, tmp_path / "packed")
    assert not (tmp_path / "packed").exists()


def test_a_key_in_a_recorded_run_is_not_let_through(place):
    (place / "ours/reset-1" / died_sum.SCAN).write_text('{"key_scan": "FOUND"}')
    with pytest.raises(ValueError, match="says FOUND"):
        died_sum.summary(place / "ours")


def test_what_goes_on_and_what_does_not(place):
    ours, plain = (facts(died_sum.summary(place / series)) for series in ("ours", "plain"))
    for way in ("reset", "off"):
        assert ours[f"ours-{way}-went-on"][:2] == plain[f"plain-{way}-went-on"][:2] == (0, 4)
    assert ours["ours-hang-went-on"][0] == ours["ours-hang-went-on"][1] > 0 == plain["plain-hang-went-on"][0]
    assert "ours-hang-reset-by-hand-s" not in ours and plain["plain-hang-reset-by-hand-s"][0] > 90


@pytest.fixture
def looks(place):
    return place / "ours/reset-1/2.jsonl"


def boots(path):
    return [json.loads(line)["boot"] for line in path.read_text().splitlines() if json.loads(line)["boot"]]


def test_a_third_start_of_a_machine_is_seen(place, looks):
    change(looks, boots(looks)[-1], "0" * 36)
    rows = looks.read_text().splitlines()
    rows[-1] = rows[-1].replace("0" * 36, "1" * 36)
    looks.write_text("\n".join(rows) + "\n")
    with pytest.raises(ValueError, match="way.json says something else"):
        died_sum.summary(place / "ours")


def test_an_answer_from_an_earlier_start_is_no_end(place, looks):
    first = boots(looks)[0]
    rows = looks.read_text().splitlines()
    rows[-1] = rows[-1].replace(boots(looks)[-1], first)
    looks.write_text("\n".join(rows) + "\n")
    with pytest.raises(ValueError, match="earlier start again"):
        died_sum.summary(place / "ours")


def test_two_machines_with_one_start_are_refused(place):
    run = place / "ours/off-1"
    change(run / "3.jsonl", boots(run / "3.jsonl")[0], boots(run / "2.jsonl")[0])
    with pytest.raises(ValueError, match="one start"):
        died_sum.summary(place / "ours")


@pytest.mark.parametrize("old,new", [
    ('"went_on":false', '"went_on":true'), ('"then_on":"worker-3"', '"then_on":"worker-2"'), ('"marker":true', '"marker":false'),
    ('"silent_s":13.', '"silent_s":3.')])
def test_what_the_test_wrote_of_a_machine_has_to_be_what_its_files_say(place, old, new):
    change(place / "ours/reset-1/way.json", old, new, 1)
    with pytest.raises(ValueError, match="way.json"):
        died_sum.summary(place / "ours")


def test_a_run_shown_under_another_way_is_refused(place):
    """Both were played by the same program, and the list says which is which."""
    ours = place / "ours"
    (ours / "reset-1").rename(ours / "x")
    shutil.copytree(ours / "off-1", ours / "reset-1")
    shutil.rmtree(ours / "x")
    with pytest.raises(ValueError, match="is no run that"):
        died_sum.summary(ours)


def test_a_run_that_is_left_out_is_missed(place):
    shutil.rmtree(place / "ours/hang-2")
    with pytest.raises(ValueError, match="does not say where ours-00354-died/hang-2 is"):
        died_sum.summary(place / "plain")


def test_a_bad_end_cannot_be_written_as_a_good_one(place):
    change(place / "orders.txt", "ours-00354-died/hang-2 ended with 1", "ours-00354-died/hang-2 ended with 0")
    with pytest.raises(ValueError, match="hang-2 ended with 0, and its files say something else"):
        died_sum.summary(place / "ours")


def test_a_run_with_an_end_did_not_break_off(place):
    with (place / "orders.txt").open("a") as f:
        f.write("  ours-00354-died/hang-2 broke off: we did not like it\n")
    with pytest.raises(ValueError, match="whether these broke off: hang-2"):
        died_sum.summary(place / "ours")


def test_without_a_list_nothing_is_counted(place):
    (place / "orders.txt").unlink()
    with pytest.raises(ValueError, match="no list"):
        died_sum.summary(place / "ours")


def test_the_numbers_are_those_of_the_newest_tests(place):
    """An earlier run is not left out because of how it ended: it stays in the text, and no number has it."""
    text = died_sum.summary(place / "ours")
    assert "run hang-2, ordered as" in text and "NOT as docs/LIMITS.md says" in text and "run hang-3, ordered as" in text
    before = facts(text)["ours-hang-went-on"]
    newest = text.split("The numbers of hang are those of ")[1].split(", with")[0].split(", ")
    assert before[1] == 4 * len(newest) and "hang-2" not in newest
