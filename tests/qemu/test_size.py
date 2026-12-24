"""The size of the second Linux (raise/install/size.sh), held against what one used in rounds with real machines."""
import json
import pathlib
import re
import subprocess

import pytest

HERE = pathlib.Path(__file__).parent
SIZE = HERE.parents[1] / "raise" / "install" / "size.sh"
ROUNDS = [json.loads(line) for line in (HERE / "size.jsonl").read_text().splitlines()]


def size(*what):
    done = subprocess.run(["bash", str(SIZE), *map(str, what)], capture_output=True, text=True, check=True)
    said = re.fullmatch(r"(\d+) MiB: (.*)\n", done.stdout)
    parts = [int(part.split()[0]) for part in said[2].split(" + ")]
    return int(said[1]), parts


@pytest.mark.parametrize("measured", ROUNDS, ids=lambda measured: measured["round"])
def test_the_rule_is_enough_for_what_was_used_and_keeps_its_spare_part(measured):
    asked, parts = size(*(measured[word] for word in ("region", "keep", "machines", "processors")))
    assert asked - parts[-1] >= measured["used"]


def test_few_and_many_machines_were_measured():
    assert min(measured["machines"] for measured in ROUNDS) <= 2
    assert max(measured["machines"] for measured in ROUNDS) >= 10


def test_the_sum_in_words_is_the_number():
    asked, parts = size(3, 2, 7, 12)
    assert sum(parts) <= asked < sum(parts) + 16 and asked % 16 == 0


@pytest.mark.parametrize("more", [(2, 1, 4, 4), (1, 2, 4, 4), (1, 1, 5, 4), (1, 1, 4, 5)])
def test_more_of_anything_needs_more(more):
    assert sum(size(*more)[1]) > sum(size(1, 1, 4, 4)[1])


def test_without_a_number_of_machines_it_is_what_the_region_holds():
    assert size(4, 1) == size(4, 1, 16)
    assert size(0, 1) == size(0, 1, 0)


@pytest.mark.parametrize("wrong", [[], ["1"], ["1", "x"], ["1", "1", "-1"], ["1", "08"], ["1", "1", "1", "1", "1"]])
def test_a_wrong_number_is_refused(wrong):
    assert subprocess.run(["bash", str(SIZE), *wrong], capture_output=True).returncode == 2
