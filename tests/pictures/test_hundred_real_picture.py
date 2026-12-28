"""Read the finished pictures of the 100 crashes of the rented server back, and spoil copies of what they are made from."""
import json
import re
import shutil
from pathlib import Path

import pytest

import hundred_real
from test_hundred_picture import luminance, measure, numbers, svg

ROOT = Path(__file__).resolve().parents[2]
SERIES = ROOT / "results/rented-4"
PICTURES = ROOT / "docs/pictures"
WORDS = {"idle": "idle", "net": "network traffic", "disk": "disk writes", "eight": "six more machines"}
FACTS = json.loads((ROOT / "results/facts.json").read_text(encoding="utf-8"))
# What the count reads of a round. The large files of the judges are left out of the copies.
READ = re.compile(r"(?:hold|line-gaps|others|clocks|caller-errors|mine|deaf|old|load|begun)\.txt|rounds\.jsonl|meta\.json")


def counted():
    """The rounds as counted.txt has them, by none of the picture's own code."""
    lines = (SERIES / "counted.txt").read_text(encoding="utf-8").splitlines()
    found = [re.fullmatch(r"h-(\d{3}) (\w+): whole, silent for (\d+) ms", line) for line in lines]
    rounds = [(int(m[1]), m[2], int(m[3])) for m in found if m]
    assert [number for number, *_ in rounds] == list(range(1, FACTS["rented-4-went-on-after-100"]["value"] + 1))
    return rounds


@pytest.fixture(params=hundred_real.NAMES)
def drawn(request):
    return svg((PICTURES / request.param).read_bytes())


def test_the_published_pictures_are_of_these_files(capsys):
    assert hundred_real.main(["--check"]) == 0, capsys.readouterr().err


def test_each_crash_has_its_bar_from_zero_on_the_fixed_scale(drawn):
    bars = {int(g.get("data-round")): g for g in drawn.findall("g")}
    ticks = drawn.findall('text[@class="axis"]')
    charts = len(ticks) // 5
    assert [t.text for t in ticks] == ["0", "1,000", "2,000", "3,000", "4,000"] * charts and charts in (1, 2)
    heights = {round(float(ticks[i].get("y")) - float(ticks[i + 4].get("y")), 3) for i in range(0, len(ticks), 5)}
    assert len(heights) == 1
    height, = heights
    lift = 4 if drawn.get("width") == "375" else 5  # the words of a tick stand this much below its line
    zeros = [float(t.get("y")) - lift for t in ticks if t.text == "0"]
    rounds = counted()
    assert len(bars) == len(rounds) == len(drawn.findall("g"))
    places = {}
    for number, load, silent in rounds:
        group, bar = bars[number], bars[number].find("rect")
        assert group.get("data-load") == load and group.findtext("title") == f"Crash {number}, {WORDS[load]}, {silent:,} ms"
        assert float(bar.get("height")) == pytest.approx(height * silent / 4000, abs=0.01)
        assert min(abs(float(bar.get("y")) + float(bar.get("height")) - zero) for zero in zeros) < 0.01
        places.setdefault(load, []).append(float(bar.get("x")))
    # Each load has its own room, and in it the crashes stand in the order in which they were played.
    assert all(row == sorted(set(row)) for row in places.values())


def test_each_number_is_a_fact(drawn):
    rounds = counted()
    words = " ".join(t.text for t in drawn.findall("text") if t.get("class") != "axis")
    longest = [f"{max(s for _, load, s in rounds if load == one):,}" for one in WORDS]
    ends, half = FACTS["rented-4-silent-after-100"], FACTS["rented-4-silent-half-after-100"]["value"]
    for said in (f"{ends['worst']:,} to {ends['value']:,} ms, half of them {half:,g} ms or less", *longest,
                 f"In {FACTS['rented-4-over-three']['value']} of 100 crashes the wait was over 3 s", f"after {FACTS['rented-4-again']['value']} s at the latest",
                 f"Build {ends['commit'][:12]}, 26 and 27 December 2026 UTC", "One rented server with an AMD EPYC 4245P"):
        assert said in words, said
    for load, name in WORDS.items():
        fact = FACTS[f"rented-4-{load}-after-100"]
        assert f"{name} {fact['value']} of {fact['n']} went on" in words
        assert f"{name}, {fact['value']} of {fact['n']}, longest" in drawn.findtext("desc")
    known = {f"{ends['worst']:,}", f"{ends['value']:,}", f"{half:,g}", *longest, str(FACTS["rented-4-over-three"]["value"]), "3",
             str(FACTS["rented-4-again"]["value"]), "100", "25", "4245", "26", "27", "2026", *numbers(ends["commit"][:12])}
    assert set(numbers(words)) == known
    assert set(numbers(drawn.findtext("desc"))) == known | {"0", "4,000"}
    assert numbers(drawn.findtext("title")) == ["100"]
    assert "virtual" not in words + drawn.findtext("desc")


def test_the_front_page_has_it_below_the_moving_picture():
    page = (ROOT / "README.md").read_text(encoding="utf-8")
    said, moving, place, strip = (page.index(words) for words in ("**100 of 100 on the rented server.**", *(f'src="docs/pictures/{name}.svg"' for name in ("moving", "hundred-real", "hundred-strip"))))
    assert said < moving < place < strip and page.count("hundred-real") == 2
    assert '<source media="(max-width: 640px)" srcset="docs/pictures/hundred-real-narrow.svg">\n<img alt="' in page
    assert "](hundred-real.svg)" in (PICTURES / "README.md").read_text(encoding="utf-8")


def test_letters_fit_and_can_be_read_in_both_themes(tmp_path):
    pictures = [(PICTURES / name).read_bytes() for name in hundred_real.NAMES]
    reports = measure(pictures, tmp_path)
    assert len(reports) == 2 * len(pictures)
    for (dark, paper, boxes), data in zip(reports, pictures * 2, strict=True):
        width, height = (int(svg(data).get(side)) for side in ("width", "height"))
        assert boxes and (luminance(paper) < 0.5) == dark
        for i, (words, left, top, right, bottom, color) in enumerate(boxes):
            assert 0 <= left < right <= width and 0 <= top < bottom <= height, (width, words)
            low, high = sorted((luminance(paper), luminance(color)))
            assert (high + 0.05) / (low + 0.05) >= 4.5, (dark, words)
            for other, x, y, x2, y2, _ in boxes[:i]:
                assert right <= x or x2 <= left or bottom <= y or y2 <= top, (width, words, other)


@pytest.fixture(scope="module")
def whole(tmp_path_factory):
    to = tmp_path_factory.mktemp("rented-4")
    for path in [SERIES / "count.py", SERIES / "order.txt", *(p for p in SERIES.glob("h-*/**/*") if READ.fullmatch(p.name))]:
        there = to / path.relative_to(SERIES)
        there.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, there)
    return to


def refused(series, facts, to, capsys):
    ended = hundred_real.main(["--series", str(series), "--facts", str(facts), "--to", str(to)])
    said = capsys.readouterr().err
    assert ended == 1 and said.startswith("no picture: ") and not to.exists(), said
    return said


@pytest.mark.parametrize("file, old, new, why", [
    ("h-016/judged/rounds.jsonl", '"silence_ms":3361', '"silence_ms":2361', "says something else"),
    ("h-016/judged/rounds.jsonl", '"case":"panic","verdict":"PASS"', '"case":"panic","verdict":"FAIL"', "h-016: not whole"),
    ("h-004/load.txt", "RIGHT ", "WRONG ", "h-004: not whole"),
    ("h-100/begun.txt", "2026-12-27", "2026-12-25", "out of order"),
    ("order.txt", "h-002 1789887905 eight", "h-002 1789887905 idle", "h-002: not whole"),
])
def test_a_spoiled_file_gives_no_picture(whole, tmp_path, capsys, file, old, new, why):
    path = whole / file
    before = path.read_bytes()
    text = before.decode()
    if "rounds.jsonl" in file:  # one line for each case, with its fields in any order
        rows = [json.loads(line) for line in text.splitlines()]
        row = next(row for row in rows if row["case"] == "panic")
        wanted, put = (json.loads("{" + part + "}") for part in (old, new))
        assert {key: row[key] for key in wanted} == wanted
        row.update(put)
        text = "\n".join(map(json.dumps, rows)) + "\n"
    else:
        assert old in text
        text = text.replace(old, new, 1)
    try:
        path.write_bytes(text.encode())
        assert why in refused(whole, ROOT / "results/facts.json", tmp_path / "none", capsys)
    finally:
        path.write_bytes(before)
    assert hundred_real.main(["--series", str(whole), "--check"]) == 0


@pytest.mark.parametrize("name, field, value", [
    ("rented-4-silence-h-050", "value", 1), ("rented-4-silent-after-100", "value", 3534), ("rented-4-silent-after-100", "worst", 1843),
    ("rented-4-silent-half-after-100", "value", 2121), ("rented-4-over-three", "value", 9), ("rented-4-went-on-after-100", "value", 99),
    ("rented-4-disk-after-100", "value", 24), ("rented-4-again", "n", 99), ("rented-4-again", "commit", "0" * 40), ("rented-4-again", None, None),
])
def test_a_changed_or_missing_fact_gives_no_picture(tmp_path, capsys, name, field, value):
    facts = {key: dict(fact) for key, fact in FACTS.items() if key.startswith("rented-4-")}
    if field:
        assert facts[name][field] != value
        facts[name][field] = value
    else:
        del facts[name]
    (tmp_path / "facts.json").write_text(json.dumps(facts), encoding="utf-8")
    refused(SERIES, tmp_path / "facts.json", tmp_path / "none", capsys)


def test_a_silence_beyond_the_fixed_scale_gives_no_picture(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(hundred_real, "TOP", 3500)
    assert "fixed height" in refused(SERIES, ROOT / "results/facts.json", tmp_path / "none", capsys)
