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


@pytest.mark.parametrize("name", ["late-port/second.txt", "late-gone/second.txt", "network-worker/second.txt"])
def test_a_round_in_which_nothing_was_lost(name):
    assert answer(RESULTS / name) == (0, "lost 0, broken 0, unfit 0, no_room 0, refused 0")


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
    assert answer(RESULTS / name) == (1, said)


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
    for what, value in {"broken": 1, "lost": "encrypted", "no_room": 7, "unfit": 1}.items():
        said = {"put": "x", "opened": {"broken": 0, "refused": 0, "unfit": 0}, "led": [whole, whole | {what: value}]}
        (tmp_path / "second.txt").write_text(f"some line\n{json.dumps(said)}\nexit 0\n")
        code, text = answer(tmp_path / "second.txt")
        assert code == 1 and f"{what} {7 if what == 'no_room' else 1}" in text
    for opened in ({"lost": "encrypted"}, {"refused": 2}, {"unfit": 1}, {"broken": 1}):
        (tmp_path / "second.txt").write_text(json.dumps({"put": "x", "opened": opened, "led": [whole]}))
        assert answer(tmp_path / "second.txt")[0] == 1, opened
    (tmp_path / "second.txt").write_text(json.dumps({"put": "x", "opened": {}, "led": {"lost": "encrypted"}}))
    assert answer(tmp_path / "second.txt")[0] == 1
