"""Check the folder census and the evidence in results/WHERE.md."""

from collections import Counter
from pathlib import Path
import re

import pytest


RESULTS = Path(__file__).resolve().parents[2] / "results"
PAGE = RESULTS / "WHERE.md"
GROUPS = {
    "A real server",
    "Virtual servers on GitHub's computers",
    "Virtual servers on test computers",
    "No server at all",
    "The files do not say",
}
SUMMARY = re.compile(r"\| \[([^\]]+)\]\(#[a-z-]+\) \| (\d+) \|")
FOLDER = re.compile(r"\[`([^`/]+)`\]\(\1/\)")
FILE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
WORD = re.compile(r"`([^`]+)`")
HEADERS = {
    "| Where | Folders |",
    "| --- | ---: |",
    "| Folder | Evidence | File | Find |",
    "| --- | --- | --- | --- |",
}


def tables():
    """Read every table row, including rows in the last group."""
    totals = {}
    groups = {}
    group = None
    for line in PAGE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("## "):
            group = line[3:]
            assert group in GROUPS and group not in groups, line
            groups[group] = []
        elif "|" not in line or line in HEADERS:
            continue
        elif group is None:
            match = SUMMARY.fullmatch(line)
            assert match and match[1] not in totals, line
            totals[match[1]] = int(match[2])
        else:
            cells = line.split("|")
            assert len(cells) == 6 and cells[0] == cells[-1] == "", line
            folder, evidence, files, words = (cell.strip() for cell in cells[1:-1])
            match = FOLDER.fullmatch(folder)
            assert match and evidence, line
            groups[group].append((match[1], files, words))
    assert groups.keys() == totals.keys() == GROUPS
    return totals, groups


def test_each_folder_once():
    _, groups = tables()
    actual = Counter(p.name for p in RESULTS.iterdir() if p.is_dir())
    listed = Counter(name for rows in groups.values() for name, _, _ in rows)
    assert actual
    assert listed == actual, {"missing": actual - listed, "extra": listed - actual}


def test_group_counts():
    totals, groups = tables()
    assert totals == {group: len(rows) for group, rows in groups.items()}


def test_the_front_page_has_the_same_numbers():
    totals, _ = tables()
    front = (RESULTS.parent / "README.md").read_text(encoding="utf-8")
    line, = (line for line in front.splitlines() if line.startswith("[Where each series ran](results/WHERE.md): "))
    real, github, lab = (totals[group] for group in ("A real server", "Virtual servers on GitHub's computers", "Virtual servers on test computers"))
    assert f": {real} folders of results are from a real server, {github} from virtual ones on GitHub's computers, and {lab} from virtual ones on test computers." in line


def test_evidence():
    _, groups = tables()
    for rows in groups.values():
        for name, files, words in rows:
            links, terms = files.split("<br>"), words.split("<br>")
            assert len(links) == len(terms), name
            for link, term in zip(links, terms):
                source, word = FILE.fullmatch(link), WORD.fullmatch(term)
                assert source and word and word[1].strip(), (name, link, term)
                path = (RESULTS / source[2]).resolve()
                if source[2] not in ("README.md", "../docs/NUMBERS.md"):
                    assert path.is_relative_to(RESULTS / name), (name, link)
                assert source[1].split("/")[-1] == path.name, link
                assert path.is_file(), (name, path)
                assert word[1].encode("utf-8") in path.read_bytes(), (name, path, term)


ROW = "| [`rented-3`](rented-3/) |"


@pytest.mark.parametrize("test, change", [
    (test_each_folder_once, lambda page: "\n".join(line for line in page.splitlines() if not line.startswith(ROW))),
    (test_each_folder_once, lambda page: re.sub(r"(?m)^(%s.*)$" % re.escape(ROW), r"\1\n\1", page)),
    (test_each_folder_once, lambda page: page.replace("[`rented-3`](rented-3/)", "[`rented-9`](rented-9/)")),
    (test_group_counts, lambda page: re.sub(r"(\(#a-real-server\) \| )\d+", r"\g<1>1", page)),
    (test_the_front_page_has_the_same_numbers, lambda page: re.sub(r"(\(#a-real-server\) \| )\d+", r"\g<1>1", page)),
    (test_evidence, lambda page: page.replace("`crash of the rented server`", "`crash of the lent server`")),
    (test_evidence, lambda page: page.replace("(rented-traps-2/README.md)", "(rented-traps-2/READ.md)")),
], ids=["a row is missing", "a row stands twice", "a folder that is not there", "a wrong number", "another number than the front page", "a wrong word", "no such file"])
def test_a_wrong_page_is_seen(tmp_path, monkeypatch, test, change):
    page = PAGE.read_text(encoding="utf-8")
    wrong = change(page)
    assert wrong != page
    (tmp_path / "WHERE.md").write_text(wrong, encoding="utf-8")
    monkeypatch.setitem(globals(), "PAGE", tmp_path / "WHERE.md")
    with pytest.raises(AssertionError):
        test()
