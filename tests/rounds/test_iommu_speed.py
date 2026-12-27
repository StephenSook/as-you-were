"""The rounds behind an IOMMU, under load (results/again/iommu): does the page say what the raw files say?"""

import re
from pathlib import Path

PAGE = Path(__file__).resolve().parents[2] / "results/again/iommu"
TEXT = (PAGE / "README.md").read_text(encoding="utf-8")
BUSY = re.compile(r"busy: (\d+) s, drive (\d+) MiB, network (\d+) MiB there and back, (\d+) pieces wrong$", re.M)
HELD = re.compile(r"^held: (.+): pages \d+, changed \d+, written over (\d+), given (\d+)$", re.M)


def speeds(file):
    """The drive's and the card's MiB/s of each load that this file tells of."""
    return [(int(drive) / int(took), int(card) / int(took)) for took, drive, card, _ in BUSY.findall(file.read_text(encoding="utf-8"))] if file.exists() else []


def cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def rounds():
    return sorted(PAGE.glob("*/again-*"))


def test_each_round_has_its_row_with_the_speeds_of_its_files():
    rows = {(re.search(r"\]\((.+?)\), (again-\d)", line)[1], re.search(r"(again-\d)", line)[1]): cells(line)[1:5] for line in TEXT.splitlines() if line.startswith("| [")}
    assert len(rounds()) == len(rows) >= 9
    for one in rounds():
        first = speeds(one.parent / one.name.replace("again", "twice") / "busy.txt")
        after = speeds(one / "busy.txt")
        assert len(after) == 1 and len(first) <= 1
        drive, card = ([f"{first[0][which]:.1f}" if first else "not measured", f"{after[0][which]:.1f}"] for which in (0, 1))
        assert rows[one.parent.name, one.name] == drive + card, one


def test_a_round_is_wrong_when_the_drive_or_the_card_got_less_than_half():
    for line in TEXT.splitlines():
        if line.startswith("| [`26-"):
            had, has, card_had, card_has = map(float, cells(line)[1:5])
            short = has < max(1, had / 2) or card_has < max(1, card_had / 2)
            assert cells(line)[5].startswith("WRONG" if short else "as it has to be"), line
            assert f"{100 * has / had:.0f} %" in cells(line)[5], line
    wrong = sum("| WRONG:" in line for line in TEXT.splitlines())
    assert wrong == 8 and f"**Eight of the {len(rounds())} rounds are WRONG" in TEXT


def test_no_round_got_a_wrong_byte_or_lost_a_kept_page():
    assert f"In all {len(rounds())} rounds no byte came back wrong" in TEXT
    for one in rounds():
        text = (one / "busy.txt").read_text(encoding="utf-8")
        held = HELD.findall(text)
        assert {"kept region", "kept keep", "page tables"} <= {what for what, *_ in held}
        assert all((over, given) == ("0", "0") for _, over, given in held), one
        assert re.search(r"^kernel: 0 lines about a refused access, a drive or a card$", text, re.M), one
        assert [wrong for *_, wrong in BUSY.findall(text)] == ["0"], one


def turns(file):
    """fewer.txt: for each turn how many processors, beside the other loads or alone, and the drive's MiB/s. The first form has no word for that."""
    found = re.findall(r"^with (\d) processors, (?:(\w+):\n  )?busy: (\d+) s, drive (\d+) MiB", file.read_text(encoding="utf-8"), re.M)
    return [(int(processors), how or "beside", int(drive) / int(took)) for processors, how, took, drive in found]


def test_the_comparisons_say_what_their_files_say():
    rows = {cells(line)[0]: cells(line)[1:] for line in TEXT.splitlines() if re.match(r"\| (before|after), ", line)}

    def says(name, numbers):
        one, two = numbers
        middle = "measures nothing: too far apart" if max(one, two) > 1.25 * min(one, two) else f"{(one + two) / 2:.1f}"
        assert rows.pop(name) == [f"{one:.1f}", f"{two:.1f}", middle], name

    first, after = PAGE / "26-1647/twice-1", PAGE / "26-1647/again-1"
    three, four = ([speed for processors, _, speed in turns(first / "fewer.txt") if processors == so_many] for so_many in (3, 4))
    says("before, 4 processors", [speeds(first / "busy.txt")[0][0], *four])
    says("before, 3 processors", three)
    says("after, 3 processors", [speeds(after / "busy.txt")[0][0], speeds(after / "fewer.txt")[0][0]])
    for when, which in ("before", "twice-1"), ("after", "again-1"):
        for how, name in ("beside", "beside the other loads"), ("alone", "alone"):
            says(f"{when}, {name}", [speed for processors, one, speed in turns(PAGE / "26-2110" / which / "fewer.txt") if (processors, one) == (3, how)])
    assert not rows


def test_the_images_of_the_second_linux_are_the_same_where_the_page_says_so():
    files = {name: PAGE / name / "build.txt" for name in ("26-1120", "26-1310", "26-1647", "26-2110")} | {"UEFI": PAGE.parent / "uefi/row/build.txt"}
    images = {name: re.search(r"^raise-first\.img: .* sha256 ([0-9a-f]{64})$", file.read_text(), re.M)[1] for name, file in files.items()}
    for name in ("still-twice", "still-once"):
        assert images["26-2110"] in (PAGE.parent / "restart" / name / "image.txt").read_text()
    assert images["26-1310"] == images["26-1647"] == images["26-2110"] == images["UEFI"] != images["26-1120"]


def test_the_trees_on_the_page_are_the_ones_of_the_rounds():
    for name, tree in {"26-1120": "ac45901c5", "26-1310": "1c9904d56", "26-1647": "ea34179ce", "26-2110": "0cfe5f605"}.items():
        assert re.search(r"^tree " + tree, (PAGE / name / "where.txt").read_text(), re.M) and f"| {tree} |" in TEXT
    assert "with changes" in (PAGE / "26-2110/where.txt").read_text()
    made, anew = re.findall(r"((?:^[0-9a-f]{64}  \S+\n){3})", (PAGE / "26-1647/programs.txt").read_text(), re.M)
    assert made == anew
