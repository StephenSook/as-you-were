"""Three controls for the time that the second Linux takes (results/again/first-crash): does the page say what the raw files say?"""

import lzma
import re
from pathlib import Path

PAGE = Path(__file__).resolve().parents[2] / "results/again/first-crash"
TEXT = (PAGE / "README.md").read_text(encoding="utf-8")
STEP = re.compile(r"^(?:/run/raise/steps\.txt:)? *(\d+) ms (?:the storage server is started|(the network is there))$", re.M)


def network(text):
    """How long each second Linux took from its storage server to its network, in ms."""
    found = STEP.findall(text)
    assert [bool(name) for _, name in found] == [False, True] * (len(found) // 2)
    return [int(there) - int(started) for (started, _), (there, _) in zip(found[::2], found[1::2])]


def silence(file):
    came = [int(line.split()[1]) for line in lzma.open(file, "rt")]
    return round(max(later - sooner for sooner, later in zip(came, came[1:])) / 10**6)


def rows():
    lines = [[cell.strip() for cell in line.strip("|").split("|")] for line in TEXT.splitlines() if line.startswith("| [`")]
    return {re.match(r"\[`(.+?)`\]", cells[0])[1]: cells[1:] for cells in lines}


def test_each_round_has_its_row_with_the_times_of_its_files():
    assert set(rows()) == {one.name for one in PAGE.iterdir() if one.is_dir()} and len(rows()) == 3
    for name, cells in rows().items():
        folder = PAGE / name
        assert cells[3:6] == [f"{one:,}" for one in (*network((folder / "steps.txt").read_text()), silence(folder / "asks.txt.xz"), silence(folder / "listens.txt.xz"))], name
        judged = folder / "rounds.txt"
        if not judged.exists():
            assert cells[6].startswith("not at all") and "grow" not in (folder / "steps.txt").read_text()
            continue
        silent, quiet, again = re.search(r"silent (\S+) and (\S+) ms, protected again after (\S+) s", judged.read_text()).groups()
        assert cells[4:7] == [silent, quiet, again] and "on processor 3 of 4" in judged.read_text()


def test_the_machine_and_both_connections_held_in_all_three():
    for name in rows():
        said = (PAGE / name / "own-count.txt").read_text()
        assert re.findall(r"^(asks|listens): HELD: .* none missing, none twice, no wrong page$", said, re.M) == ["asks", "listens"]


def test_the_page_names_the_chains_that_speak_against_a_wider_sentence():
    steps = {name: network(lzma.open(PAGE.parent / name / "second-linux.txt.xz", "rt", errors="replace").read()) for name in ("ten", "shapes/32-gib", "shapes/66-gib-eight")}
    assert len(steps["ten"]) == 10 and max(steps["ten"]) == steps["ten"][0] == 373 and "373 ms for this step" in TEXT
    assert [one > 1000 for one in steps["shapes/32-gib"]] == [True, True, False]
    assert [one > 1000 for one in steps["shapes/66-gib-eight"]] == [True] * 3 + [False] * 5
