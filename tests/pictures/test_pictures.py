"""The pictures of docs/pictures/ are what the raw files say, and nothing in them belongs to a rented server."""
import hashlib
import importlib.util
import json
import re
import shutil
import struct
import sys
import zlib
from pathlib import Path

import pytest

from test_hundred_picture import luminance, measure

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
PICTURES = ROOT / "docs/pictures"
NAMES = ("contrast", "commit", "silences", "answers", "console", "how")
# Those that are drawn once more for a narrow screen.
TWICE = ("contrast", "commit", "how", "silences")
# Made by a program of its own beside draw.py, wide and narrow. Only kubernetes has a PNG, and its own test looks at that.
ELSEWHERE = ("moving", "two-seconds", "hundred", "hundred-strip", "hundred-real", "kubernetes")


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


draw, clean = load(HERE / "draw.py"), load(ROOT / "tests/metal/clean.py")


def made_from():
    """The series and the rounds that the pictures here were made from, as their page says."""
    page = (PICTURES / "README.md").read_text(encoding="utf-8")
    said = re.search(r"^Made by `python3 tests/pictures/draw\.py results/([\w.-]+)(?: --plain results/([\w.-]+))?(?: --round ([\w.-]+))?`", page, re.M)
    assert said, "docs/pictures/README.md does not say what made it"
    return ROOT / "results" / said[1], ROOT / "results" / (said[2] or said[1]), said[3]


SERIES, CONTROLS, ROUND = made_from()
RAW, ALONE = draw.Round(SERIES, ROUND), draw.Plain(CONTROLS)
CRASH, ENDED = (f"{crash.name}/judged/{crash.said['round']}-panic" for crash in (RAW, ALONE))
WORDS = [str(SERIES), "--plain", str(CONTROLS), *(["--round", ROUND] if ROUND else [])]


RECORDS = ("caller.jsonl", "guest.jsonl", "tcp.jsonl", "events.jsonl", "meta.json")


def read_files():
    """All that the program reads of the crashes of a real server."""
    files = {SERIES / RAW.name / "console.txt"}
    for crash, folder in ((RAW, CRASH), (ALONE, ENDED)):
        files |= {crash.series / name for name in ("order.txt", "again.txt")}
        files |= {crash.series / folder / name for name in RECORDS}
        # The picture of all silences has the other crashes of this kind too.
        for name in crash.crashes:
            files |= {crash.series / name / "judged/rounds.jsonl",
                      *(path / record for path in (crash.series / name / "judged").glob("*-panic") for record in RECORDS)}
    return sorted(files)


@pytest.fixture
def series(tmp_path):
    """Those files once more, to be spoiled: the folder of our series, with that of the controls beside it."""
    for path in read_files():
        to = tmp_path / path.relative_to(ROOT / "results")
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, to)
    return tmp_path / SERIES.name


def again(series):
    """The pictures from the copies."""
    return draw.make(series, ROUND, series.parent / CONTROLS.name, pngs=False)[0]


def refused(series):
    """Whether the program ends with 1, says why, and writes nothing."""
    to = series.parent / "none"
    ended = draw.main([str(series), "--plain", str(series.parent / CONTROLS.name), "--round", RAW.name, "--to", str(to), "--no-png"])
    return ended == 1 and not to.exists()


def change(path, old, new):
    text = path.read_text(encoding="utf-8")
    # rounds.jsonl has a line for each case of a round, and only that of the panic is drawn.
    begin = text.rfind("\n", 0, text.index('"case":"panic"')) + 1 if path.name == "rounds.jsonl" else 0
    assert text.count(old, begin) >= 1, f"{old} is not in {path.name}"
    path.write_text(text[:begin] + text[begin:].replace(old, new, 1), encoding="utf-8", newline="\n")


def differ(made, there):
    """The files that are not the same, byte for byte."""
    return [name for name, data in made.items() if not (there / name).is_file() or (there / name).read_bytes() != data]


def test_the_pictures_are_what_the_files_say(tmp_path):
    to = tmp_path / "again"
    assert draw.main([*WORDS, "--to", str(to), "--no-png"]) == 0
    made = {path.name: path.read_bytes() for path in to.iterdir()}
    assert sorted(made) == sorted(["README.md", *(f"{name}.svg" for name in NAMES), *(f"{name}-narrow.svg" for name in TWICE)])
    assert differ(made, PICTURES) == [], "make them again: tests/pictures/README.md"


def test_the_pages_have_them():
    said = {name: (ROOT / name).read_text(encoding="utf-8") for name in ("README.md", "docs/EARLIER-BUILDS.md")}
    parts = draw.make(SERIES, ROUND, CONTROLS, pngs=False)[1]
    assert {name: draw.put(text, parts[name], name) for name, text in said.items()} == said
    for text in said.values():
        for spoiled in (text.replace(draw.MARKS[0], ""), text.replace(draw.MARKS[0], "", 1), text + "".join(draw.MARKS)):
            with pytest.raises(draw.Refused):
                draw.put(spoiled, parts["README.md"] if text == said["README.md"] else parts["docs/EARLIER-BUILDS.md"])
    readme, earlier = said.values()
    for name in NAMES:
        assert f"docs/pictures/{name}.svg" in readme or f'"pictures/{name}.svg' in earlier or f"]({name}.svg)" in (PICTURES / "README.md").read_text(encoding="utf-8"), f"no way to {name}"
    # The drawing of a comeback stands where the front page tells how it goes, and not behind a link alone.
    assert 'src="docs/pictures/how.svg"' in readme.split("\n## How it works\n")[1].split("\n## ")[0]
    assert "](docs/pictures/README.md)" in readme, "the front page has no way to the other pictures"
    for name in TWICE:
        text, at = (readme, "docs/pictures") if name == "how" else (earlier, "pictures")
        assert re.search(rf'<source media="\(max-width: \d+px\)" srcset="{at}/{name}-narrow\.svg">\n<img alt="[^"]+" src="{at}/{name}\.svg">', text)


def test_no_words_put_the_last_answer_before_the_panic_when_it_came_after_it():
    # The processor that writes the panic's lines stops the others only afterwards, and until then the machine answers.
    last = RAW.answers[RAW.at]
    before = [answer["count"] for answer in RAW.answers if answer["t_ms"] < RAW.panic][-1]
    assert before < last["count"] and RAW.panic < last["t_ms"], "in this round the last answer came before the panic: tell it so"
    page = (PICTURES / "README.md").read_text(encoding="utf-8")
    answers = page.split("\n## answers\n")[1].split("\n## ")[0]
    assert f"rises to {last['count']}, the server's Linux panics" not in answers
    assert f"The server's Linux panics, the count still rises to {last['count']}, no answer comes for {draw.n(RAW.gap)} ms" in answers
    silences = page.split("\n## silences\n")[1].split("\n## ")[0]
    assert "a line goes from the last answer before the silence to the next one on the same connection" in silences
    assert "last answer before the crash" not in page


def test_what_the_picture_of_all_silences_leaves_out_is_told(tmp_path):
    """The page has the public crashes and the lost one in the section of this picture, and the picture says it itself."""
    readme = (ROOT / "docs/EARLIER-BUILDS.md").read_text(encoding="utf-8")
    section = next(part for part in readme.split("\n## ") if "pictures/silences.svg" in part)
    assert "fact: ours-public-carried-on " in section and "fact: ours-public-lost, " in section
    assert "ours-public-asked-shorter" in (PICTURES / "README.md").read_text(encoding="utf-8")
    facts = json.loads((ROOT / "results/facts.json").read_text(encoding="utf-8"))
    carried, lost = (facts[name] for name in draw.ELSEWHERE[:2])
    for name in ("silences", "silences-narrow"):
        said = " ".join(re.findall(r">([^<>]+)</text>", (PICTURES / f"{name}.svg").read_text(encoding="utf-8")))
        assert f"Not drawn: {lost['n']} judged crashes of my build {lost['commit'][:12]} " in said and f"{carried['value']} carried on, {lost['value']} was lost." in said, name
    (tmp_path / "results").mkdir()
    for spoiled in ({name: said for name, said in facts.items() if name != "ours-public-lost"}, dict(facts, **{"ours-public-lost": dict(lost, value=0)})):
        (tmp_path / "results/facts.json").write_text(json.dumps(spoiled), encoding="utf-8")
        with pytest.raises(draw.Refused):
            draw.crashes_elsewhere(tmp_path)


PAIR = ROOT / draw.PAIR


@pytest.fixture
def pair(tmp_path):
    return Path(shutil.copytree(PAIR, tmp_path / "psql-pair"))


def respoken(path, old, new):
    """The recording with other words in it. A word can be spread over many pieces, so the pieces are put together first, each with its own moment."""
    head, *events = map(json.loads, path.read_text(encoding="ascii").splitlines())
    signs = [[at, sign] for at, kind, words in events if kind == "o" for sign in words]
    whole = "".join(sign for _, sign in signs)
    at = whole.rindex(old)
    signs[at][1] = new
    for one in signs[at + 1:at + len(old)]:
        one[1] = ""
    path.write_text("\n".join(json.dumps(one) for one in [head, *([when, "o", words] for when, words in signs if words)]), encoding="ascii")


def test_a_session_says_the_same_in_other_pieces(pair):
    made = draw.commit_picture(PAIR)
    for path in pair.glob("*/*.cast"):
        respoken(path, "Kernel", "Kernel")
    assert draw.commit_picture(pair) == made


@pytest.mark.parametrize("file, old, new", [
    ("plain/console.cast", "Kernel panic - not syncing", "all is well"),
    ("ours/console.cast", "triggered crash", "Kernel panic - not syncing"),
    ("ours/psql.cast", "COMMIT\r\nTime", "ROLLBACK\r\nTime"),
    ("ours/psql.cast", "before the crash |", "after the crash  |"),
    ("plain/psql.cast", "server closed the connection", "server kept the connection"),
    ("plain/psql.cast", "You are currently not connected to a database.", "COMMIT"),
    ("ours/psql.cast", "SELECT", "\x08SELECT"),
])
def test_a_session_with_another_ending_gives_no_picture(pair, file, old, new):
    respoken(pair / file, old, new)
    with pytest.raises(draw.Refused):
        draw.commit_picture(pair)


def test_another_process_after_the_panic_gives_no_picture(pair):
    row = draw.Session(pair / "ours").rows[-1][1]
    for old in (f"{row[2]}\r\n", f"{row[1]} |"):
        shutil.copyfile(PAIR / "ours/psql.cast", pair / "ours/psql.cast")
        respoken(pair / "ours/psql.cast", old, old.replace(old[0], str((int(old[0]) + 1) % 10), 1))
        with pytest.raises(draw.Refused):
            draw.commit_picture(pair)


def test_two_clocks_give_no_picture(pair):
    change(pair / "ours/psql.cast", '"start_utc": "20', '"start_utc": "21')
    with pytest.raises(draw.Refused):
        draw.commit_picture(pair)


def test_a_moment_is_that_of_its_sign(tmp_path):
    """The panic counts from the last sign of its words, an answer from its first. A colour in the words and pieces of them change nothing."""
    def cast(name, *events):
        (tmp_path / name).write_text("\n".join(map(json.dumps, [{"version": 2, "start_utc": "2026-12-25T00:00:00.000+00:00"}, *events])), encoding="ascii")
    cast("console.cast", [1, "o", "[ 9.0] Kernel panic - "], [2, "o", "not \x1b[1msyncing"], [2.5, "o", ": sysrq\r\n"])
    cast("psql.cast", [0.5, "o", " a note | 7 | 8\r\n"], [2.6, "o", "The host: Kernel panic\r\n"], [2.7, "i", "C"], [2.8, "o", "=# COMMIT;\r\n"], [4.125, "o", "COM"], [4.5, "o", "MIT\r\n"])
    session = draw.Session(tmp_path)
    assert session.find("COMMIT") == (3, 2125) and session.rows == [(0, ("a note", "7", "8"))]
    assert [draw.seconds(ms) for ms in (4, 995, 1124, 1125, 1127, 7463, 68062)] == ["0.00", "1.00", "1.12", "1.13", "1.13", "7.46", "68.06"]


@pytest.mark.parametrize("name", TWICE)
def test_the_narrow_drawing_says_the_same(name):
    wide, narrow = ((PICTURES / f"{name}{end}.svg").read_text(encoding="utf-8") for end in ("", "-narrow"))
    large = [sorted(re.findall(r'class="(?:big|note|name|tick)[^"]*"[^>]*>([^<]+)</text>', picture)) for picture in (wide, narrow)]
    assert large[0] == large[1] != []
    assert re.findall(r"<desc[^>]*>([^<]+)<", wide) == re.findall(r"<desc[^>]*>([^<]+)<", narrow)


def test_each_silence_has_its_crash():
    """As many connections as the facts of the pages count machines, with the same ending."""
    facts = json.loads((ROOT / "results/facts.json").read_text(encoding="utf-8"))
    went = [("vx-went-on-qemu-00354d0e-00354d0e", None), ("cluster-ours-went-on", "three-59704e324-all-went-on", "cluster-plain-old-went-on"),
            ("one-of-three-ours-went-on", "three-59704e324-one-went-on", "one-of-three-plain-went-on")]
    for (_, ours, alone), ids in zip(draw.COUNTED, went, strict=True):
        for place, fact in zip([*ours, *alone], ids, strict=True):
            found = [one for path in sorted((ROOT / "results").glob(place)) for one in draw.silences(path)]
            if fact is None:
                assert len(found) == 3 and not any(one.lived for one in found)
            else:
                assert (len(found), sum(one.lived for one in found)) == (facts[fact]["n"], facts[fact]["value"]), place
    for place, name in (("vx/h-*", "vx-silence"), ):
        assert {path.name: draw.silences(path)[0].ms for path in (ROOT / "results").glob(place)} == {
            fact.removeprefix(f"{name}-"): said["value"] for fact, said in facts.items() if fact.startswith(f"{name}-")}


def test_the_crashes_of_the_real_server_are_all_there_and_once():
    """Those of the series and of the ones before it on the same server, as many as their orders name."""
    places = [(SERIES.name, CONTROLS.name), *draw.EARLIER]
    ours, alone = (sum(line.split()[2] == kind for place in side for line in (ROOT / "results" / place / "order.txt").read_text(encoding="utf-8").splitlines())
                   for side, kind in zip(zip(*places), ("ours", "plain")))
    said = [sum(len(draw.silences(path)) for _, *both in draw.COUNTED for place in both[side] for path in (ROOT / "results").glob(place)) for side in (0, 1)]
    picture = (PICTURES / "silences.svg").read_text(encoding="utf-8")
    assert f"went on: {ours + said[0]} of the {ours + said[0]} drawn here" in picture and f"lost: {alone + said[1]} of the {alone + said[1]} drawn here" in picture
    for place in draw.EARLIER:
        with pytest.raises(draw.Refused, match="twice"):
            draw.silence_groups(*(kind(ROOT / "results" / name) for kind, name in zip((draw.Round, draw.Plain), place)), ROOT)


def test_the_page_of_the_earlier_builds_says_which_lines_the_film_has():
    """39 and 32 again, from the counts of each series and not by draw.py: its own count comes from the raw files."""
    build = RAW.build
    listed = lambda name, kind: sum(line.split()[2] == kind for line in (ROOT / "results" / name / "order.txt").read_text(encoding="utf-8").splitlines())
    facts = json.loads((ROOT / "results/facts.json").read_text(encoding="utf-8"))
    mine = listed("rented-2", "ours") + sum(facts[f"three-{build[:9]}-{kind}-went-on"]["value"] for kind in ("all", "one"))
    beside = listed("rented-controls-2", "plain") + listed("rented-controls-1", "plain") + facts["cluster-plain-old-went-on"]["n"] + facts["one-of-three-plain-went-on"]["n"]
    readme = (ROOT / "docs/EARLIER-BUILDS.md").read_text(encoding="utf-8")
    drawn = re.search(r"With virtax alone (\d+) lines, .* With As You Were (\d+) lines of ", readme)
    said = f"The film shows those of one build, {build}: {mine} of these {drawn[2]}, and {beside} of the {drawn[1]} with virtax alone."
    assert readme.count(said) == 1 and readme.index('src="pictures/silences.svg"') < readme.index(said) < readme.index("[Which rounds the picture includes]")
    groups = draw.silence_groups(RAW, ALONE, ROOT)
    assert draw.film(RAW, groups).startswith(said)
    # A round of another build is no line of the film.
    groups[0][2][0].build = "0" * 12
    assert f": {mine - 1} of these " in draw.film(RAW, groups)


@pytest.mark.parametrize("file, old, new", [
    ("rounds.jsonl", '"silence_ms":1927', '"silence_ms":1928'),
    ("rounds.jsonl", '"verdict":"PASS","waited_ms":1927', '"verdict":"FAIL","waited_ms":1927'),
    ("rounds.jsonl", '"reasons":["crash_survived"]', '"reasons":["crash_survived","other"]'),
    ("*-panic/guest.jsonl", '"count":7,', '"count":8,'),
    ("*-panic/tcp.jsonl", '"socket":', '"socket":1'),
])
def test_a_silence_that_is_not_as_the_judges_say_gives_no_picture(tmp_path, file, old, new):
    crash = tmp_path / "vx/h-1"
    shutil.copytree(ROOT / "results/vx/h-1/judged", crash / "judged")
    assert [one.lived for one in draw.silences(crash)] == [True]
    (spoiled,) = (crash / "judged").glob(file)
    change(spoiled, old, new)
    with pytest.raises(draw.Refused):
        draw.silences(crash)


def test_one_changed_answer_is_seen(series):
    # The time of an answer in the middle of the time after the crash, by one millisecond.
    row = RAW.answers[(RAW.at + len(RAW.answers)) // 2]
    change(series / CRASH / "guest.jsonl", f'"count":{row["count"]},', f'"count":{row["count"]}, ')
    assert differ(again(series), PICTURES) == []
    lines = (series / CRASH / "guest.jsonl").read_text(encoding="utf-8").splitlines()
    lines[row["count"] - 1] = json.dumps(dict(row, t_ms=row["t_ms"] + 1))
    (series / CRASH / "guest.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert differ(again(series), PICTURES) == ["contrast.svg", "contrast-narrow.svg", "answers.svg"]


def test_one_changed_word_of_the_console_is_seen(series):
    console = series / RAW.name / "console.txt"
    change(console, " ms the network is there", "1 ms the network is there")
    assert differ(again(series), PICTURES) == ["console.svg"]


def test_one_changed_answer_of_virtax_alone_is_seen(series):
    guest = series.parent / CONTROLS.name / ENDED / "guest.jsonl"
    lines = guest.read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[99])
    lines[99] = json.dumps(dict(row, t_ms=row["t_ms"] + 1))
    guest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert differ(again(series), PICTURES) == ["contrast.svg", "contrast-narrow.svg"]


@pytest.mark.parametrize("file, old, new", [
    (f"{RAW.name}/judged/rounds.jsonl", f'"silence_ms":{RAW.gap}', f'"silence_ms":{RAW.gap - 1}'),
    (f"{RAW.name}/judged/rounds.jsonl", '"verdict":"PASS"', '"verdict":"FAIL"'),
    ("again.txt", f" {RAW.gap} ", f" {RAW.gap - 1} "),
    (f"{CRASH}/guest.jsonl", '"count":7,', '"count":8,'),
    (f"{CRASH}/tcp.jsonl", '"socket":', '"socket":1'),
    (f"{CRASH}/meta.json", '"rig":"metal"', '"rig":"qemu"'),
    (f"{CRASH}/meta.json", '"cpu":', '"no_cpu":'),
    (f"{RAW.name}/console.txt", "Kernel panic", "Kernel picnic"),
    (f"{RAW.name}/console.txt", f"{RAW.machine} goes on", f"{RAW.machine} stays out"),
])
def test_files_that_disagree_give_no_picture(series, capsys, file, old, new):
    change(series / file, old, new)
    assert refused(series) and "no picture: " in capsys.readouterr().out


@pytest.mark.parametrize("file, old, new", [
    (f"{ALONE.name}/judged/rounds.jsonl", f'"silence_ms":{ALONE.gap}', f'"silence_ms":{ALONE.gap + 1}'),
    (f"{ALONE.name}/judged/rounds.jsonl", '"connection_reset"', '"connection_closed"'),
    (f"{ALONE.name}/judged/rounds.jsonl", '"verdict":"FAIL"', '"verdict":"PASS"'),
    (f"{ENDED}/events.jsonl", '"reason":"new_start"', '"reason":"answered"'),
    (f"{ENDED}/guest.jsonl", '"count":7,', '"count":8,'),
    (f"{ENDED}/tcp.jsonl", '"socket":', '"socket":1'),
    (f"{ENDED}/meta.json", '"virtax":"vx ', '"virtax":"vx 9.'),
    (f"{ENDED}/meta.json", '"cpu":"', '"cpu":"Another '),
])
def test_no_contrast_with_another_ending_of_virtax_alone(series, capsys, file, old, new):
    change(series.parent / CONTROLS.name / file, old, new)
    assert refused(series) and "no picture: " in capsys.readouterr().out


def test_no_contrast_when_the_same_machine_answered_again(series):
    events = series.parent / CONTROLS.name / ENDED / "events.jsonl"
    rows = [json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()]
    for row in rows:
        if row["step"] == "new_connection":
            row["data"]["boot"] = ALONE.answers[0]["boot"]
    events.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    assert refused(series)


def test_a_series_without_virtax_alone_needs_its_name(series):
    order = series / "order.txt"
    order.write_text("".join(f"{name} 1 ours\n" for name in RAW.crashes), encoding="utf-8")
    with pytest.raises(draw.Refused, match="names no round of the kind plain"):
        draw.make(series, ROUND, pngs=False)


@pytest.mark.parametrize("path", read_files(), ids=lambda path: path.relative_to(ROOT / "results").as_posix())
def test_a_missing_file_gives_no_picture(series, path):
    (series.parent / path.relative_to(ROOT / "results")).unlink()
    assert refused(series)


def test_one_longer_series_of_both_kinds(series, monkeypatch):
    # The rounds that are made up here have no raw files, so there is no silence of theirs to draw.
    monkeypatch.setattr(draw, "silences_picture", lambda *_: ("", "", ""))
    monkeypatch.setattr(draw, "silence_groups", lambda *_: [])
    monkeypatch.setattr(draw, "film", lambda *_: "")
    # Both kinds in one series, in one order.txt: the topmost of each kind is drawn, the others are named below.
    for path in (series.parent / CONTROLS.name / ALONE.name).rglob("*.*"):
        if path.is_file():
            to = series / "x-alone" / path.relative_to(series.parent / CONTROLS.name / ALONE.name)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, to)
    for name, ms in (("x-alone-2", 70001), ("x-alone-3", 69002)):
        (series / name / "judged").mkdir(parents=True)
        (series / name / "judged/rounds.jsonl").write_text(json.dumps(dict(case="panic", silence_ms=ms)) + "\n", encoding="utf-8")
    ours = {f"x-{number}": 2000 + number for number in range(4, 11)}
    first = f"{RAW.name} PASS PASS yes 9 9 {RAW.gap} 1 crash_survived\n"
    text = (series / "again.txt").read_text(encoding="utf-8")
    facts = "".join(line + "\n" for line in text.splitlines() if line.startswith("FACT "))
    alone = "".join(f"x-alone{end} FAIL FAIL no 9 0 - - guest_restarted\n" for end in ("", "-2", "-3"))
    # again.txt sorts by name, so x-10 stands ahead of x-4 there.
    lines = "".join(f"{name} PASS PASS yes 9 9 {ms} 1 crash_survived\n" for name, ms in sorted(ours.items()))
    (series / "order.txt").write_text(f"x-alone 1 plain\n{RAW.name} 1 ours\nx-alone-2 1 plain\n" + "".join(f"{name} 1 ours\n" for name in ours)
                                      + "x-alone-3 1 plain\n", encoding="utf-8")
    (series / "again.txt").write_text(first + lines + alone + facts, encoding="utf-8")
    r, p = draw.Round(series), draw.Plain(series)
    assert (r.name, list(r.crashes), p.name, p.went) == (RAW.name, [RAW.name, *ours], "x-alone", 0)
    assert draw.brief(p) == "No answer in the other 2 for 70,001 and 69,002 ms."
    assert draw.brief(r) == "No answer in the other 7: 2,004 to 2,010 ms."
    assert draw.others(r) == "The silence in the other 7: 2,004 to 2,010 ms."
    out, _ = draw.make(series, pngs=False)
    assert "The machine went on in 0 of 3 rounds." in out["contrast.svg"].decode() and "The machine went on in 8 of 8 rounds." in out["contrast.svg"].decode()
    assert f"Made by `python3 tests/pictures/draw.py results/{SERIES.name}`," in out["README.md"].decode()

    lost = lines.replace("x-10 PASS PASS yes 9 9 2010", "x-10 FAIL FAIL no 9 9 -")
    (series / "again.txt").write_text(first + lost + alone + facts, encoding="utf-8")
    r = draw.Round(series)
    assert draw.brief(r) == "No answer in the other 7: 2,004 to 2,009 ms, 1 without a comeback."
    assert draw.others(r) == "After 1 of the other 7 the machine did not go on. The silence in the other 6: 2,004 to 2,009 ms."
    with pytest.raises(draw.Refused):
        draw.Round(series, "x-alone")


def contrast(one, other):
    """How far two colours are apart, as WCAG 2 counts it."""
    def light(colour):
        parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        return sum(weight * (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) for weight, c in zip((0.2126, 0.7152, 0.0722), parts))
    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("name, lines", [("contrast", 2), ("answers", 1)])
def test_the_line_of_the_panic_is_seen(name, lines):
    picture = (PICTURES / f"{name}.svg").read_text(encoding="utf-8")
    assert picture.count('stroke="var(--panic)" stroke-width="5" stroke-dasharray') == lines
    for look in colours(picture):
        assert all(contrast(look["panic"], look[ground]) >= 3 for ground in ("paper", "silence"))
    assert contrast(draw.CORAL, draw.FROST) < 3


CHARTS = ("contrast", "contrast-narrow", "silences", "silences-narrow", "answers", "moving", "moving-narrow")


def colours(picture):
    """The named colours of a chart as the file has them, in light and in dark."""
    light, dark = re.search(r"\n:root\{([^}]+)\}\n@media \(prefers-color-scheme:dark\)\{:root\{([^}]+)\}\}\n", picture).groups()
    return [dict(re.findall(r"--(\w+):(#\w{6});", look)) for look in (light, dark)]


@pytest.mark.parametrize("name", CHARTS)
def test_a_chart_has_a_light_and_a_dark_look(name):
    picture = (PICTURES / f"{name}.svg").read_text(encoding="utf-8")
    light, dark = colours(picture)
    assert list(light) == list(dark) == list(draw.LOOKS)
    assert (light["paper"], light["ink"]) == (dark["ink"], dark["paper"]) == (draw.FROST, draw.INK)
    assert set(re.findall(r"var\(--(\w+)\)", picture)) <= set(light)
    # One colour is the same in both, that of a connection that goes on. Any other one would be lost on one of the two grounds.
    drawing = re.sub(r"<style>.*?</style>", "", picture, flags=re.S)
    assert set(re.findall(r"#[0-9A-Fa-f]{6}\b", drawing)) == {draw.TEAL}
    # All words have the colour of the ink, but for the two large ones of the moving picture that say that a connection is lost.
    assert re.findall(r'class="(\w+)" style="fill:([^"]+)"[^>]*>([^<]+)<', drawing) == [("say", "var(--panic)", words) for words in ("Connection", "lost") if name.startswith("moving")]
    for look in (light, dark):
        # What the silence covers has to be read there too.
        assert min(contrast(look["ink"], look[ground]) for ground in ("paper", "silence")) >= 7
        assert min(contrast(look[line], look["paper"]) for line in ("axis", "panic")) >= 3
        assert contrast(look["silence"], look["paper"]) > 1.15 and contrast(look["grid"], look["paper"]) > 1.15


def test_the_words_of_a_chart_can_be_read_in_both_looks(tmp_path):
    """Measured by a browser: the colour that each text has there, on the ground that it stands on."""
    # The moving picture has windows inside it, which this page does not know. Its one other colour of words is in the test above.
    names = [name for name in CHARTS if not name.startswith("moving")]
    reports = measure([(PICTURES / f"{name}.svg").read_bytes() for name in names], tmp_path)
    assert len(reports) == 2 * len(names)
    for name, (dark, paper, boxes) in zip(names * 2, reports):
        assert boxes and (luminance(paper) < 0.5) == dark, name
        for words, *_, colour in boxes:
            low, high = sorted((luminance(paper), luminance(colour)))
            assert (high + 0.05) / (low + 0.05) >= 4.5, (name, dark, words)


@pytest.mark.parametrize("name", ["contrast", "silences", "answers"])
def test_the_picture_for_posts_is_the_light_one(name):
    """Whatever the setting of the computer that made it."""
    data = (PICTURES / f"{name}.png").read_bytes()
    packed, at = b"", 8
    while at < len(data):
        size, kind = struct.unpack_from(">I4s", data, at)
        packed += data[at + 8:at + 8 + size] if kind == b"IDAT" else b""
        at += 12 + size
    # The corner is in no filter's way: nothing stands before it.
    assert zlib.decompress(packed)[1:4].hex().upper() == draw.FROST[1:]


def test_the_drawing_of_a_comeback_ends_with_its_code(tmp_path):
    for places in draw.STEPS.values():
        for file, _ in places:
            (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / file, tmp_path / file)
    assert draw.how_picture(tmp_path) == draw.how_picture(ROOT)
    file, name = draw.STEPS["after"][0]
    change(tmp_path / file, name, "pub fn loud(")
    with pytest.raises(draw.Refused):
        draw.how_picture(tmp_path)


def test_the_letters_stay_in_the_picture(tmp_path):
    """Measured by a browser with the letters of the picture: a longer headline once ran over the right edge, and no other test saw it."""
    files = [PICTURES / f"{name}{end}.svg" for name in NAMES for end in ("", "-narrow") if not end or name in TWICE]
    reports = measure([path.read_bytes() for path in files], tmp_path)
    assert len(reports) == 2 * len(files)
    for path, (_, _, boxes) in zip(files, reports):
        size = re.search(r'viewBox="0 0 (\d+) (\d+)"', path.read_text(encoding="utf-8"))
        assert boxes and [box for box in boxes if not (0 <= box[1] <= box[3] <= int(size[1]) and 0 <= box[2] <= box[4] <= int(size[2]))] == [], path.name


@pytest.mark.parametrize("name", NAMES)
def test_the_picture_for_posts_is_of_this_drawing(name):
    data = (PICTURES / f"{name}.png").read_bytes()
    size = re.search(r'viewBox="0 0 (\d+) (\d+)"', (PICTURES / f"{name}.svg").read_text(encoding="utf-8"))
    assert struct.unpack(">II", data[16:24]) == (int(size[1]), int(size[2])) and size[1] == "1600" and (name == "commit" or size[2] == "1000")
    digest = hashlib.sha256((PICTURES / f"{name}.svg").read_bytes()).hexdigest()
    assert f"sha256 of the SVG: {digest}".encode() in data, "the PNG is older than its SVG: make them again"


# What a server or its owner would be known by, beside what tests/metal/clean.py looks for: a long number in hex (a key, the
# id of a start, the order to the second Linux), and words from a line of Linux' arguments.
KEYS = re.compile(r"(?<!mch_)(?<![0-9a-f])[0-9a-f]{16,}|[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}|raise\.\w+=|elfcorehdr|BEGIN [A-Z ]*KEY|ssh-\w+ ")


def private(text):
    """The places of a picture that tell of a server. The letters of its fonts are no text, but a private word may not stand in them either."""
    plain = re.sub(r"base64,[A-Za-z0-9+/=]+", "", text)
    return [what for *_, what in clean.places(text, clean.words())] + [hit[0] for hit in KEYS.finditer(plain)]


def test_no_picture_tells_of_a_server():
    texts = [path for path in PICTURES.iterdir() if path.suffix in (".svg", ".md")]
    assert len(texts) == len(NAMES) + len(TWICE) + 2 * len(ELSEWHERE) + 1
    for path in texts:
        assert private(path.read_text(encoding="utf-8")) == [], path.name
    for name in NAMES:
        # A PNG holds its size, its pixels and our one note, and no word of the computer that made it.
        data, at, kinds = (PICTURES / f"{name}.png").read_bytes(), 8, []
        while at < len(data):
            size = struct.unpack(">I", data[at:at + 4])[0]
            kinds.append(data[at + 4:at + 8])
            at += size + 12
        assert set(kinds) <= {b"IHDR", b"tEXt", b"IDAT", b"IEND", b"sRGB", b"sBIT", b"pHYs"} and kinds.count(b"tEXt") == 1, kinds


def test_what_the_pictures_are_made_from_tells_of_no_server(capsys):
    for path in PAIR.glob("*/*.cast"):
        # As it was recorded, sign by sign, and as it is read.
        assert private(path.read_text(encoding="ascii")) == [] == private(draw.told(path)[1]), path.name
    read = [*read_files(), *PAIR.glob("*/*.cast"), PAIR / "about.json", HERE / "draw.py", HERE / "README.md"]
    assert clean.check(read) == 0, capsys.readouterr().out
    assert f"{len(read)} files read, 0 places" in capsys.readouterr().out


@pytest.mark.parametrize("planted", ["8.8." + "8.8", "2606:4700" + "::1111", "90:5a:08:" + "01:02:03", "raise.still" + "=c48f", "0123456789abcdef" * 2,
                                     "0123abcd-" + "0000-1111-2222-333344445555"])
def test_a_planted_address_is_found(planted):
    picture = (PICTURES / "console.svg").read_text(encoding="utf-8")
    assert private(picture.replace("</svg>", f"<text>{planted}</text></svg>")) != []


def test_a_private_word_in_the_letters_is_found(tmp_path, monkeypatch):
    picture = (PICTURES / "console.svg").read_text(encoding="utf-8")
    word = re.search(r"base64,.{1000}(\w{12})", picture)[1]
    (tmp_path / "words").write_text(word + "\n", encoding="utf-8")
    monkeypatch.setenv("PRIVATE", str(tmp_path / "words"))
    assert private(picture) != []


def test_the_letters_have_each_sign():
    """Instrument Sans is cut to the signs that a keyboard has."""
    for path in PICTURES.glob("*.svg"):
        assert path.read_text(encoding="utf-8").isascii(), path.name


if __name__ == "__main__":
    sys.exit(pytest.main([__file__]))
