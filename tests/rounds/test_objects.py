"""What `raise-net put` says about lost connections has to stop a round, although the network itself is there again."""

import json
import pathlib
import subprocess
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / "results" / "net"


def answer(path):
    done = subprocess.run(
        [sys.executable, "-I", HERE / "objects.py", "answer", path], capture_output=True, text=True, check=False
    )
    assert not done.stderr, done.stderr
    return done.returncode, done.stdout.strip()


NOTHING = "lost 0, broken 0, unfit 0, no_room 0, refused 0"


@pytest.mark.parametrize("name", ["late-port/second.txt", "late-gone/second.txt", "network-worker/second.txt"])
def test_a_round_in_which_nothing_was_lost(name, tmp_path):
    # These are of a raise-net that did not count such connections yet.
    assert answer(RESULTS / name) == (1, f"{NOTHING}; not said: opened: unfit")
    lines = (RESULTS / name).read_text().splitlines()
    said = [json.loads(line) if line.startswith("{") else {} for line in lines]
    for one in said:
        if "put" in one:
            one["opened"]["unfit"] = 0
    (tmp_path / "second.txt").write_text("\n".join(json.dumps(one) if one else line for one, line in zip(said, lines)))
    assert answer(tmp_path / "second.txt") == (0, NOTHING)


@pytest.mark.parametrize(
    ("name", "missing"),
    [
        # The controls in which connections did not come back, and raise-net did not call them lost.
        ("callers-nothing/second-1.txt", ["every map"]),
        ("callers-no-entered/second-1.txt", ["ingress: VIRTAX_ENTERED", "worker: VIRTAX_FLOWS: no_room"]),
        ("cluster-no-flows/second-61.txt", ["every map"]),
    ],
)
def test_a_map_or_a_count_that_is_not_there_is_no_zero(name, missing):
    code, text = answer(RESULTS / name)
    assert code == 1 and set(missing) <= set(text.split("; not said: ")[1:]), text


def test_an_answer_with_nothing_in_it_is_none(tmp_path):
    (tmp_path / "second.txt").write_text(json.dumps({"put": "x"}))
    assert answer(tmp_path / "second.txt")[0] == 1


def test_to_be_different_is_not_to_fail(tmp_path):
    """The control of network.sh is a list that differs. One that is empty or not there shows nothing."""
    files = {"one": "device a\ndevice b\n", "same": "device b\ndevice a\n", "other": "device a\n", "empty": ""}
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    for name, code in {"same": 0, "other": 3, "empty": 2, "none": 1}.items():
        command = [sys.executable, "-I", HERE / "objects.py", "compare", tmp_path / "one", tmp_path / name]
        assert subprocess.run(command, capture_output=True, check=False).returncode == code, name


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("late-port-from-the-list/second.txt", "lost 2, broken 0, unfit 0, no_room 0, refused 0"),
        ("callers-wrong-entries/second-1.txt", "lost 0, broken 0, unfit 4, no_room 0, refused 0"),
        ("read-by-second-damaged/second.txt", "lost 0, broken 4, unfit 0, no_room 0, refused 0"),
        ("network-nothing/second.txt", "no answer of raise-net put"),
    ],
)
def test_a_round_that_lost_connections(name, said):
    code, text = answer(RESULTS / name)
    assert (code, text.partition("; not said: ")[0]) == (1, said)


def test_the_memory_of_the_tables_is_added_up(tmp_path):
    """A table that two folders share has its memory once, and what is not virtax' own does not count."""
    one = {"id": 1, "name": "VIRTAX_FLOWS", "max_entries": 10, "bytes_memlock": 23069568}
    own = [one | {"pinned": ["/sys/fs/bpf/virtax-net/VIRTAX_FLOWS", "/sys/fs/bpf/virtax-ingress/VIRTAX_FLOWS"]}]
    own += [one | {"id": 2, "bytes_memlock": 7000000, "pinned": ["/sys/fs/bpf/virtax-ingress/VIRTAX_NETS"]}]
    other = [one | {"id": 3, "pinned": []}, one | {"id": 4, "pinned": ["/sys/fs/bpf/other/FLOWS"]}]
    (tmp_path / "maps.json").write_text(json.dumps(own + other))
    command = [sys.executable, "-I", HERE / "objects.py", "maps", tmp_path / "maps.json", "abc"]
    lines = subprocess.run(command, capture_output=True, text=True, check=True).stdout.splitlines()
    assert lines[:2] == ["23069568 bytes for 10 entries: VIRTAX_FLOWS", "7000000 bytes for 10 entries: VIRTAX_NETS"]
    fact = json.loads(lines[-1].removeprefix("FACT "))
    assert (fact["value"], fact["n"], fact["commit"]) == (30, 2, "abc")


def test_each_count_alone_is_enough(tmp_path):
    """Whatever the program counts as lost, for the machines' own connections or for those of a map."""
    whole = {"broken": 0, "lost": None, "no_room": 0, "unfit": 0}
    ingress = [whole | {"map": f"ingress: {name}"} for name in ("VIRTAX_ENTERED", "VIRTAX_FLOWS")]
    good = {"broken": 0, "refused": 0, "unfit": 0}
    (tmp_path / "second.txt").write_text(json.dumps({"put": "x", "opened": good, "led": ingress}))
    assert answer(tmp_path / "second.txt") == (0, NOTHING)
    for what, value in {"broken": 1, "lost": "encrypted", "no_room": 7, "unfit": 1}.items():
        said = {"put": "x", "opened": good, "led": [ingress[0], ingress[1] | {what: value}]}
        (tmp_path / "second.txt").write_text(f"some line\n{json.dumps(said)}\nexit 0\n")
        code, text = answer(tmp_path / "second.txt")
        assert code == 1 and f"{what} {7 if what == 'no_room' else 1}" in text and "not said" not in text, text
    for opened in ({"lost": "encrypted"}, good | {"refused": 2}, good | {"unfit": 1}, good | {"broken": 1}):
        (tmp_path / "second.txt").write_text(json.dumps({"put": "x", "opened": opened, "led": ingress}))
        code, text = answer(tmp_path / "second.txt")
        assert code == 1 and "not said" not in text, opened
    (tmp_path / "second.txt").write_text(json.dumps({"put": "x", "opened": good, "led": {"lost": "encrypted"}}))
    assert answer(tmp_path / "second.txt") == (1, NOTHING.replace("lost 0", "lost 1"))
