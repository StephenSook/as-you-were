"""results/README.md names what is in results/: each folder and each file beside them once, and nothing that is not there."""
from collections import Counter
from pathlib import Path
import re
import shutil

import pytest

RESULTS = Path(__file__).resolve().parents[2] / "results"
ROW = re.compile(r"^\| \[`([^`]+)`\]\(([^)]+)\) \|.*\|$", re.M)
WORDS = {"counted", "control", "measured", "not counted"}
FOLDERS = 130  # so many there were when the page was written: with fewer this reading of it is wrong


def faults(results):
    """What is wrong with the page, one line each."""
    text = (results / "README.md").read_text(encoding="utf-8")
    there = {path.name + "/" * path.is_dir() for path in results.iterdir()} - {"README.md"}
    rows = [(row[1], row[2], row[0].split("|")[-2].strip()) for row in ROW.finditer(text)]
    named = Counter(target for _, target, _ in rows)
    said = [f"{name} is not named" for name in sorted(there - set(named))]
    said += [f"{name} is named and not there" for name in sorted(set(named) - there)]
    said += [f"{name} is named {times} times" for name, times in sorted(named.items()) if times > 1]
    said += [f"`{shown}` leads to {target}" for shown, target, _ in rows if shown != target.rstrip("/")]
    said += [f"{target}: {word!r} is not a word of the page" for _, target, word in rows
             if target.endswith("/") and word not in WORDS]
    # A row that is written in another way would not be seen above.
    lines = sum(line.startswith("| [") for line in text.splitlines())
    if lines != len(rows):
        said.append(f"{lines} rows, of which {len(rows)} can be read")
    return said


def test_each_folder_is_named_once():
    assert sum(path.is_dir() for path in RESULTS.iterdir()) >= FOLDERS
    assert faults(RESULTS) == []


def test_the_page_says_its_words():
    text = (RESULTS / "README.md").read_text(encoding="utf-8")
    assert set(re.findall(r"^\| ([a-z ]+) \| [A-Z]", text, re.M)) == WORDS


@pytest.fixture
def small(tmp_path):
    """The page with three rows, and what they name."""
    page = [line for line in (RESULTS / "README.md").read_text(encoding="utf-8").splitlines()
            if line.startswith(("| [`rented-2`]", "| [`vx`]", "| [`facts.json`]"))]
    assert len(page) == 3
    (tmp_path / "README.md").write_text("\n".join(page) + "\n", encoding="utf-8")
    for name in ("rented-2", "vx"):
        (tmp_path / name).mkdir()
    (tmp_path / "facts.json").write_text("{}", encoding="utf-8")
    assert faults(tmp_path) == []
    return tmp_path


def test_a_folder_that_is_not_named(small):
    (small / "rented-3").mkdir()
    assert faults(small) == ["rented-3/ is not named"]


def test_a_name_that_has_no_folder(small):
    shutil.rmtree(small / "vx")
    assert faults(small) == ["vx/ is named and not there"]


@pytest.mark.parametrize("old, new, said", [
    ("| [`vx`](vx/)", "| [`vx`](rented-2/)", ["vx/ is not named", "rented-2/ is named 2 times", "`vx` leads to rented-2/"]),
    ("| [`vx`](vx/)", "| [vx](vx/)", ["vx/ is not named", "3 rows, of which 2 can be read"]),
    ("| 00354d0e3820 | counted |", "| 00354d0e3820 | passed |", ["vx/: 'passed' is not a word of the page"]),
])
def test_a_row_that_is_wrong(small, old, new, said):
    page = small / "README.md"
    text = page.read_text(encoding="utf-8")
    assert text.count(old) == 1
    page.write_text(text.replace(old, new), encoding="utf-8")
    assert faults(small) == said
