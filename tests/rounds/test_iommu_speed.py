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
    assert len(rounds()) == len(rows) >= 10
    for one in rounds():
        first = speeds(one.parent / one.name.replace("again", "twice") / "busy.txt")
        after = speeds(one / "busy.txt")
        assert len(after) == 1 and len(first) <= 1
        drive, card = ([f"{first[0][which]:.1f}" if first else "not measured", f"{after[0][which]:.1f}"] for which in (0, 1))
        assert rows[one.parent.name, one.name] == drive + card, one


def test_a_round_is_wrong_when_the_drive_or_the_card_got_less_than_half():
    for line in TEXT.splitlines():
        if re.match(r"\| \[`2[67]-", line):
            had, has, card_had, card_has = map(float, cells(line)[1:5])
            short = has < max(1, had / 2) or card_has < max(1, card_had / 2)
            assert cells(line)[5].startswith("WRONG" if short else "as it has to be"), line
            assert f"{100 * has / had:.0f} %" in cells(line)[5], line
    wrong = sum("| WRONG:" in line for line in TEXT.splitlines())
    assert wrong == 9 and f"**Nine of the {len(rounds())} rounds are WRONG" in TEXT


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
    for play, called in ("26-2110", ""), ("27-0453", ", once more"):
        for when, which in ("before", "twice-1"), ("after", "again-1"):
            for how, name in ("beside", "beside the other loads"), ("alone", "alone"):
                says(f"{when}, {name}{called}", three_processors(play, which, how))
    assert not rows


def three_processors(play, which, how):
    return [speed for processors, one, speed in turns(PAGE / play / which / "fewer.txt") if (processors, one) == (3, how)]


def test_the_rule_says_that_the_load_alone_is_not_slower():
    share = {(play, how): sum(three_processors(play, "again-1", how)) / sum(three_processors(play, "twice-1", how)) for play in ("26-2110", "27-0453") for how in ("alone", "beside")}
    assert share["27-0453", "alone"] >= 0.85 and share["26-2110", "alone"] >= 0.85
    said = " ".join(TEXT.split())
    assert f"it got {100 * share['27-0453', 'alone']:.0f} %, and {100 * share['26-2110', 'alone']:.0f} % the first time" in said
    middle = {(which, how): sum(three_processors("27-0453", which, how)) / 2 for which in ("twice-1", "again-1") for how in ("alone", "beside")}
    assert f"{middle['again-1', 'beside']:.0f} MiB/s and not {middle['twice-1', 'beside']:.0f}, which is {100 * share['27-0453', 'beside']:.0f} %" in said
    limits = (PAGE.parents[2] / "docs/LIMITS.md").read_text(encoding="utf-8")
    assert "moved 135 MiB each second before and 87 after with `raise` of 7a78a00db, and {:.0f} and {:.0f} with `raise` of c59509e1b. All loads together moved {:.0f} before and {:.0f} after there. Alone that load was not slower, {:.0f} before and {:.0f} after".format(
        middle["twice-1", "beside"], middle["again-1", "beside"], *(sum(rate for rate, _ in all_loads("27-0453", which)) / 2 for which in ("twice-1", "again-1")),
        middle["twice-1", "alone"], middle["again-1", "alone"]) in limits


def all_loads(play, which):
    """In each turn beside the other loads: what all of them moved on the drive, MiB/s, and what the login took in, MiB."""
    text = (PAGE / play / which / "fewer.txt").read_text(encoding="utf-8")
    found = re.findall(r"^with 3 processors, beside:\n.*\n  beside: 60 s, all loads: enp0s1 rx (\d+),.* nvme0n1 read (\d+), nvme0n1 written (\d+),", text, re.M)
    assert len(found) == 2
    return [((int(read) + int(written)) / 60, int(login)) for login, read, written in found]


def test_the_turns_with_all_four_processors_and_the_settings_that_differ_are_named():
    said, all_four, share = " ".join(TEXT.split()), {}, {}
    for play in "26-2110", "27-0453":
        [all_four[play]] = [speed for processors, how, speed in turns(PAGE / play / "twice-1/fewer.txt") if (processors, how) == (4, "alone")]
        share[play] = 50 * sum(three_processors(play, "again-1", "alone")) / all_four[play]
        for which, requests, ways in ("twice-1", 1023, 5), ("again-1", 64, 4):
            text = (PAGE / play / which / "fewer.txt").read_text(encoding="utf-8")
            assert f"nvme0n1/queue/nr_requests = {requests}\n" in text and set(re.findall(r"ways to the drive (\d)", text)) == {str(ways)}
    assert f"got {all_four['27-0453']:.0f} MiB/s before the crash, and {all_four['26-2110']:.0f} the first time" in said
    assert f"gets {share['27-0453']:.0f} and {share['26-2110']:.0f} % of that" in said
    assert "64 requests at a time in each queue and not 1,023, and it has 4 ways to the processors and not 5" in said


def test_what_all_loads_moved_is_what_the_page_says():
    said = " ".join(TEXT.split())
    before, after = (all_loads("27-0453", which) for which in ("twice-1", "again-1"))
    assert "moved {:,.0f} and {:,.0f} MiB/s on that drive before the crash, and {:,.0f} and {:,.0f} after it".format(*(rate for rate, _ in before + after)) in said
    was, has = ([login for play in ("26-2110", "27-0453") for _, login in all_loads(play, which)] for which in ("twice-1", "again-1"))
    assert max(was) < min(has)
    assert f"moved {min(has):,} to {max(has):,} MiB a minute in the turns after the crash, and {min(was):,} to {max(was):,} in the turns before it" in said


def test_the_images_of_the_second_linux_are_the_same_where_the_page_says_so():
    files = {name: PAGE / name / "build.txt" for name in ("26-1120", "26-1310", "26-1647", "26-2110", "27-0453")} | {"UEFI": PAGE.parent / "uefi/row/build.txt"}
    images = {name: re.search(r"^raise-first\.img: .* sha256 ([0-9a-f]{64})$", file.read_text(), re.M)[1] for name, file in files.items()}
    for name in ("still-twice", "still-once"):
        assert images["26-2110"] in (PAGE.parent / "restart" / name / "image.txt").read_text()
    assert images["26-1310"] == images["26-1647"] == images["26-2110"] == images["27-0453"] == images["UEFI"] != images["26-1120"]


def test_the_trees_on_the_page_are_the_ones_of_the_rounds():
    for name, tree in {"26-1120": "ac45901c5", "26-1310": "1c9904d56", "26-1647": "ea34179ce", "26-2110": "0cfe5f605", "27-0453": "0cfe5f605"}.items():
        assert re.search(r"^tree " + tree, (PAGE / name / "where.txt").read_text(), re.M) and f"| {tree} |" in TEXT
    assert all("with changes" in (PAGE / name / "where.txt").read_text() for name in ("26-2110", "27-0453"))
    assert re.fullmatch(r"(?:[0-9a-f]{64}  raise(?:-first|-state)?\n){3}", (PAGE / "27-0453/programs.txt").read_text())
    made, anew = re.findall(r"((?:^[0-9a-f]{64}  \S+\n){3})", (PAGE / "26-1647/programs.txt").read_text(), re.M)
    assert made == anew
