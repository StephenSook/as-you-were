"""Read both pictures back, and change one silence and one verdict in a copy of the rounds."""
import json
import re
import shutil
from pathlib import Path

import pytest

import squares
from test_hundred_picture import luminance, measure, svg

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
PICTURES = ROOT / "docs/pictures"
WAYS = {"oops": "Bad address", "irq": "Timer interrupt", "vcpu": "VM interrupt", "lockup": "Hang", "write": "Disk write"}


def counted():
    """Walk the folders independently of order.txt and the drawing code."""
    rounds = {}
    for series, count in (("rented-11", 2), ("rented-12", 1)):
        files = list((RESULTS / series).glob("*/rounds.jsonl"))
        assert len(files) == (10 if count == 2 else 25)
        for path in files:
            folder = path.parent
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            assert len(rows) == count
            word = (folder / "word.txt").read_text(encoding="utf-8").strip()
            third = (folder / "third-count.txt").read_text(encoding="utf-8").splitlines()[-1]
            held = word.startswith("HELD") and third == f"HELD through {count}"
            for i, row in enumerate(rows, 1):
                assert row["crash"] == i
                rounds[folder.name, i] = row["silent_ms"], row["listener_silent_ms"], held
    return rounds


@pytest.fixture(params=("squares.svg", "squares-narrow.svg"))
def drawn(request):
    return svg((PICTURES / request.param).read_bytes())


def test_every_crash_has_one_square_and_the_longer_wait(drawn):
    rounds = counted()
    groups = drawn.findall("g")
    assert len(rounds) == len(groups) == 45
    assert {name for (name, _), (_, _, held) in rounds.items() if not held} == {"lockup-2", "lockup-3"}
    marked = []
    places = {}
    for group in groups:
        key = group.get("data-round"), int(group.get("data-crash"))
        asks, listens, held = rounds.pop(key)
        ms = max(asks, listens)
        assert int(group.get("data-ms")) == ms
        assert f"Asking caller {asks:,} ms, listening caller {listens:,} ms" in group.findtext("title")
        assert f"{ms / 1000:.3f}" in [t.text for t in group.findall("text")]
        rect, = group.findall("rect")
        assert float(rect.get("height")) == float(rect.get("width")) > 0
        places[key] = float(rect.get("x")), float(rect.get("y"))
        assert group.get("data-held") == str(held).lower()
        assert (rect.get("fill"), rect.get("style")) == (squares.colour(ms, "light"), f"--dark:{squares.colour(ms, 'dark')}")
        if held:
            assert rect.get("stroke") is None
            assert "not held" not in "".join(group.itertext())
        else:
            assert rect.get("stroke") == "var(--alert)"
            assert "not held*" in [t.text for t in group.findall("text")]
            marked.append(key[0])
    assert not rounds and marked == ["lockup-2", "lockup-3"]
    assert len(set(places.values())) == 45
    for i in range(1, 11):
        x, y = places[f"round-{i}", 1]
        u, v = places[f"round-{i}", 2]
        assert x == u and y < v
    for way, label in WAYS.items():
        row = [places[f"{way}-{i}", 1] for i in range(1, 6)]
        assert row == sorted(row) and len({y for x, y in row}) == 1
        assert label in drawn.findtext("desc")


def test_fixed_scale_sources_and_alt(drawn):
    words = " ".join(t.text for t in drawn.findall("text"))
    assert "Fixed scale from 0 to 62 s" in words
    assert [t.text for t in drawn.findall('text[@class="axis"]')] == ["0 s", "2 s", "4 s", "40 s", "62 s"]
    assert squares.TOP == 62000
    for look in squares.SCALE:
        assert len({squares.colour(ms, look) for ms in (0, 2000, 4000, 40000, 62000)}) == 5
    alt = drawn.findtext("desc")
    for said in ("results/rented-11", "results/rented-12", "969a6ec05 (public as fb0fea232)",
                 "10 of 10 rounds held", "23 of 25 rounds held", "rented-11, a trial: ", 'See "What was not held"'):
        assert said in words and said in alt
    assert "45 squares" in alt and "changes faster up to 4 s" in alt and "The connection of the load is not drawn." in alt
    for (name, _), (a, b, held) in counted().items():
        if not held:
            assert f"{name} ({max(a, b):,} ms)" in alt


def off(colour, ground):
    """The contrast of two colours, from 1 to 21."""
    low, high = sorted(luminance("rgb(%d, %d, %d)" % tuple(bytes.fromhex(c[1:]))) for c in (colour, ground))
    return (high + 0.05) / (low + 0.05)


def stands_off(root):
    """How far each square and each step of the scale is off the ground, and each outline, by the look: [(what, contrast)]."""
    style = root.findtext("style")
    looks = [dict(re.findall(r"--(\w+):(#\w{6})", look)) for look in re.findall(r":root\{([^}]+)\}", style)]
    assert len(looks) == 2 and "@media (prefers-color-scheme:dark){.scale{fill:var(--dark)}}" in style
    said = {}
    for look, named in zip(("light", "dark"), looks, strict=True):
        said[look] = []
        for at in [*root.findall('path[@class="scale"]'), *root.findall("g")]:
            mark = at if at.tag == "path" else at.find("rect")
            assert mark.get("class") == "scale"
            fill = mark.get("fill") if look == "light" else re.fullmatch(r"--dark:(#\w{6})", mark.get("style"))[1]
            said[look].append((at.get("data-round", "scale"), int(at.get("data-ms", -1)), off(fill, named["paper"])))
            if mark.get("stroke"):
                assert mark.get("stroke") == "var(--alert)" and off(named["alert"], named["paper"]) >= 3
    return said


def test_every_square_stands_off_the_ground_in_both_looks(drawn):
    for look, said in stands_off(drawn).items():
        assert len(said) == 5 + 45
        assert [one for one in said if one[2] < 3] == [], look
        # The longer the silence, the further off: the two that are not held are the furthest.
        crashes = sorted((ms, far, name) for name, ms, far in said if ms >= 0)
        # Two silences a few ms apart can lie one step of a colour's 256 the other way round, which is less than 0.02.
        assert all(far > before - 0.02 for (_, before, _), (_, far, _) in zip(crashes, crashes[1:])), look
        assert [name for *_, name in crashes[-2:]] == ["lockup-2", "lockup-3"]


def test_one_scale_for_both_looks_would_be_seen(monkeypatch):
    """So it was at first: the longest silences had the colour of the dark ground, and the short ones nearly that of the light one."""
    draw = squares.draw
    monkeypatch.setattr(squares, "SCALE", dict.fromkeys(("light", "dark"), (draw.FROST, draw.TEAL, draw.INK)))
    for name in squares.NAMES:
        said = stands_off(svg(squares.picture(squares.read_series(), "narrow" in name)))
        faint = {look: {name for name, ms, far in one if far < 3 and ms >= 0} for look, one in said.items()}
        assert faint["dark"] == {f"lockup-{i}" for i in range(1, 6)}
        assert faint["light"] == {name for name, _ in counted()} - faint["dark"]


def test_the_page_says_the_numbers_of_the_files():
    page = (PICTURES / "README.md").read_text(encoding="utf-8").split("\n## squares\n")[1].split("\n## ")[0]
    rounds = counted()
    held = sum(held for *_, held in rounds.values())
    lost = sorted(max(a, b) for a, b, held in rounds.values() if not held)
    assert "](squares.svg)" in page and "(squares-narrow.svg)" in page
    assert f"{held} of the {len(rounds)} crashes are held." in page
    assert f"Their silences are the longest, {lost[0]:,} and {lost[1]:,} ms." in page
    assert max(max(a, b) for a, b, held in rounds.values() if held) < lost[0]
    # The load's connection is on the page of the series, and no square has it.
    told = (RESULTS / "rented-12/README.md").read_text(encoding="utf-8")
    assert "silent for at most 3,982 ms here, and for at most 39,425 ms in `lockup`" in told
    assert "silent for up to 3,982 ms, and in the hangs for up to 39,425 ms" in page


def test_same_bytes_twice_and_as_published(tmp_path, capsys):
    assert squares.main(["--check"]) == 0, capsys.readouterr().err
    for _ in range(2):
        assert squares.main(["--to", str(tmp_path)]) == 0
        for name in squares.NAMES:
            assert (tmp_path / name).read_bytes() == (PICTURES / name).read_bytes()


@pytest.fixture
def copy(tmp_path):
    to = tmp_path / "results"
    for series in ("rented-11", "rented-12"):
        folder = RESULTS / series
        (to / series).mkdir(parents=True)
        shutil.copyfile(folder / "what.txt", to / series / "what.txt")
        for path in folder.glob("*/rounds.jsonl"):
            there = to / series / path.parent.name
            there.mkdir()
            for name in ("rounds.jsonl", "word.txt", "third-count.txt", "way-word.txt"):
                if (path.parent / name).exists():
                    shutil.copyfile(path.parent / name, there / name)
    shutil.copyfile(RESULTS / "rented-12/order.txt", to / "rented-12/order.txt")
    return to


@pytest.mark.parametrize("folder, field", [("rented-11/round-1", "listener_silent_ms"), ("rented-12/irq-1", "silent_ms")])
def test_one_longer_silence_changes_only_its_square(copy, tmp_path, capsys, folder, field):
    args = ["--results", str(copy)]
    assert squares.main([*args, "--check"]) == 0
    path = copy / folder / "rounds.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def plant(ms):
        rows[0][field] = ms
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def fills(file):
        return {(g.get("data-round"), int(g.get("data-crash"))): g.find("rect").get("fill")
                for g in svg(file.read_bytes()).findall("g")}

    plant(62000)
    assert squares.main([*args, "--check"]) == 1
    assert "squares.svg is missing or different" in capsys.readouterr().err
    assert squares.main([*args, "--to", str(tmp_path)]) == 0
    for name in squares.NAMES:
        before, after = fills(PICTURES / name), fills(tmp_path / name)
        assert {k for k in before if before[k] != after[k]} == {(path.parent.name, 1)}
        assert after[path.parent.name, 1] == squares.draw.INK
    plant(62001)
    target = tmp_path / "none"
    assert squares.main([*args, "--to", str(target)]) == 1
    assert "fixed scale" in capsys.readouterr().err and not target.exists()


UNKNOWN = "NOT KNOWN listens unexplained uptime jump"


def test_one_more_hang_that_is_not_held_gets_its_outline(copy, tmp_path):
    (copy / "rented-12/lockup-1/third-count.txt").write_text(UNKNOWN + "\n", encoding="utf-8")
    args = ["--results", str(copy)]
    assert squares.main([*args, "--check"]) == 1
    assert squares.main([*args, "--to", str(tmp_path)]) == 0
    for name in squares.NAMES:
        made = svg((tmp_path / name).read_bytes())
        assert [g.get("data-round") for g in made.findall("g") if g.find("rect").get("stroke")] == ["lockup-1", "lockup-2", "lockup-3"]
        assert "22 of 25 rounds held" in made.findtext("desc")


@pytest.mark.parametrize("file, text", [("rented-12/oops-1/third-count.txt", UNKNOWN), ("rented-11/round-1/third-count.txt", UNKNOWN), ("rented-11/round-1/third-count.txt", "HELD through 1"),
                                        ("rented-12/lockup-2/third-count.txt", "LOST"), ("rented-11/round-10/word.txt", "LOST"), ("rented-12/irq-5/way-word.txt", "THIS WAY: oops")])
def test_a_word_that_the_picture_cannot_tell_gives_no_picture(copy, tmp_path, capsys, file, text):
    (copy / file).write_text(text + "\n", encoding="utf-8")
    assert squares.main(["--results", str(copy), "--to", str(tmp_path / "none")]) == 1
    assert "no picture: Refused" in capsys.readouterr().err and not (tmp_path / "none").exists()


def test_letters_fit_in_both_themes(tmp_path):
    pictures = [(PICTURES / name).read_bytes() for name in squares.NAMES]
    reports = measure(pictures, tmp_path)
    assert len(reports) == 2 * len(pictures)
    for (dark, paper, boxes), data in zip(reports, pictures * 2, strict=True):
        root = svg(data)
        width, height = (int(root.get(side)) for side in ("width", "height"))
        assert boxes and (luminance(paper) < 0.5) == dark
        cells = {}
        for g in root.findall("g"):
            rect = g.find("rect")
            x, y, size = (float(rect.get(k)) for k in ("x", "y", "width"))
            fill = rect.get("style").removeprefix("--dark:") if dark else rect.get("fill")
            ground = "rgb(%d, %d, %d)" % tuple(bytes.fromhex(fill[1:]))
            for t in g.findall("text"):
                cells[t] = x, y, x + size, y + size, ground
        for i, (t, box) in enumerate(zip(root.iter("text"), boxes, strict=True)):
            words, l, top, r, bottom, color = box
            x, y, end, base, ground = cells.get(t, (0, 0, width, height, paper))
            assert x <= l < r <= end and y <= top < bottom <= base, (width, box, x, y, end, base)
            if t not in cells:
                for a, b, c, d, _ in cells.values():
                    assert r <= a or c <= l or bottom <= b or d <= top, (width, words, "square")
            low, high = sorted((luminance(ground), luminance(color)))
            assert (high + 0.05) / (low + 0.05) >= 4.5, (width, words)
            for other, a, b, c, d, _ in boxes[:i]:
                assert r <= a or c <= l or bottom <= b or d <= top, (width, words, other)
