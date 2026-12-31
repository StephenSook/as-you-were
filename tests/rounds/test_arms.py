"""The table of the two arms: it says what the raw files say, and nothing where there are none."""
import ast
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import arms as program
import pytest
from test_judge import uncrashed, unanswered

ROOT = Path(__file__).resolve().parent.parent.parent


def arms(root, *words):
    return subprocess.run([sys.executable, "-I", root / "tests/rounds/arms.py", *words], capture_output=True, text=True)


def copy(folder, release="0.1.18"):
    for name in ("rounds", "qemu"):
        (folder / "tests" / name).mkdir(parents=True)
    (folder / "tests/qemu/virtax.txt").write_text(f"version {release}\n")
    for name in ("arms.py", "plain.py", "deaf.py"):
        shutil.copy(ROOT / "tests/rounds" / name, folder / "tests/rounds")
    for name in ("plain-1", "plain-calm"):
        shutil.copytree(ROOT / "results" / name, folder / "results" / name)
    (folder / "docs").mkdir()
    for name in ("EARLIER-BUILDS.md", "NUMBERS.md"):
        shutil.copy(ROOT / "docs" / name, folder / "docs")
    return folder


def made(page):
    """What arms.py wrote into a page. That of the earlier builds has places of other programs too."""
    return page.read_text(encoding="utf-8").split(program.MARKS[0])[1].split(program.MARKS[1])[0]


def test_the_readme_says_what_the_rounds_show():
    run = arms(ROOT, "readme", "--check")
    assert run.returncode == 0, run.stderr


def test_another_set_of_rounds_makes_another_table(tmp_path):
    root = copy(tmp_path)
    assert "something else than the raw files" in arms(root, "readme", "--check").stderr
    assert arms(root, "readme").returncode == 0
    said = (root / "docs/EARLIER-BUILDS.md").read_text(encoding="utf-8")
    assert re.search(r"\| Rounds counted +\| 1 ", said), "the calm round is none, and there is one more"
    assert arms(root, "readme", "--check").returncode == 0
    (root / "docs/EARLIER-BUILDS.md").write_text(said.replace("| reset ", "| kept  "), encoding="utf-8")
    assert arms(root, "readme", "--check").returncode == 1


def test_rounds_with_an_earlier_release_of_virtax_are_not_in_the_table(tmp_path):
    root = copy(tmp_path, "0.1.19")
    assert arms(root, "readme").returncode == 0
    said = made(root / "docs/EARLIER-BUILDS.md")
    assert "with virtax v0.1.19 alone" in said and said.count("| not recorded yet ") == 6
    assert "v0.1.18" not in said, "a release that came before stands in the page of the numbers"
    said = made(root / "docs/NUMBERS.md")
    assert "With virtax v0.1.18, which came before and is not counted in that table: connection reset, " in said and "rounds counted: 1." in said
    assert arms(root, "readme", "--check").returncode == 0
    (root / "docs/NUMBERS.md").write_text((root / "docs/NUMBERS.md").read_text(encoding="utf-8").replace("rounds counted: 1.", "rounds counted: 2."), encoding="utf-8")
    assert "NUMBERS.md says something else" in arms(root, "readme", "--check").stderr


def test_one_table_is_for_one_release(tmp_path):
    root = copy(tmp_path)
    shutil.copytree(ROOT / "results/plain-2", root / "results/plain-2")
    meta = root / "results/plain-2/meta.json"
    meta.write_text(meta.read_text().replace("vx 0.1.18, ", "vx 0.1.19, "))
    sums = [f"{hashlib.sha256((meta.parent / line.split()[1].lstrip('*')).read_bytes()).hexdigest()}  {line.split()[1].lstrip('*')}\n"
            for line in (meta.parent / "SHA256SUMS").read_text().splitlines()]
    (meta.parent / "SHA256SUMS").write_text("".join(sums))
    run = arms(root, "show", root / "results/plain-1", root / "results/plain-2")
    assert run.returncode == 1 and "2 releases of virtax" in run.stderr and not run.stdout


def test_a_round_that_shows_nothing_makes_no_table(tmp_path):
    root = copy(tmp_path)
    with open(root / "results/plain-1/caller.jsonl", "a") as out:
        out.write("{}\n")
    run = arms(root, "show", root / "results/plain-1")
    assert run.returncode == 1 and "changed since the round" in run.stderr and not run.stdout


def test_before_our_build_is_published_the_table_has_one_half_and_one_line_says_why(tmp_path):
    root = copy(tmp_path)
    (root / "tests/qemu/release.txt").unlink(missing_ok=True)
    said = arms(root, "show", root / "results/plain-1").stdout.splitlines()
    assert len(said) == 10 and all(line.count("|") == 3 for line in said[:8]) and "with virtax v0.1.18 alone |" in said[0], said
    assert said[8:] == ["", "As You Were is not in this table: our build is not published yet."], said


def test_the_build_that_is_published_is_the_one_that_the_front_page_hands_in():
    listed = dict(line.split(" ", 1) for line in (ROOT / "tests/qemu/release.txt").read_text(encoding="utf-8").splitlines() if not line.startswith(("#", "file ")))
    front, install = ((ROOT / name).read_text(encoding="utf-8") for name in ("README.md", "docs/INSTALL.md"))
    lab, twin = re.search(r"The result pages use lab ids: `([0-9a-f]{12})` = `([0-9a-f]{12})` and ", front).groups()
    assert listed["commit"].startswith(lab) and listed["from"] == f"https://github.com/StephenSook/as-you-were/releases/download/build-{lab}"
    there = subprocess.run(["git", "-C", ROOT, "rev-parse", f"{twin}:virtax"], capture_output=True, text=True, check=True).stdout.strip()
    assert listed["virtax"] == there
    page = f"https://github.com/StephenSook/as-you-were/releases/tag/build-{lab}"
    assert f"[the build that I hand in]({page})" in front and f"[The release]({page})" in install and f"`as-you-were-{lab}-x86_64.tar.xz`" in install


OURS = ROOT / "tests/rounds/recorded/ours-365fe78ab"


def test_both_arms_stand_side_by_side():
    said = arms(ROOT, "show", ROOT / "results/plain-0.1.19-1", OURS).stdout.splitlines()
    cells = [[cell.strip() for cell in line.split("|")[2:4]] for line in said[2:]]
    assert cells == [["reset", "kept"], ["starts anew", "goes on"], ["gone", "kept"], ["for good", "7.2"], ["13.5", "6.7"], ["1", "1"]], said


def test_our_arm_alone_stands_beside_the_recorded_rounds():
    said = arms(ROOT, "show", OURS).stdout
    rounds = len([x for x in (ROOT / "results").glob("plain-0.1.19-[0-9]*")])
    assert "| with virtax v0.1.19 alone, recorded |" in said and rounds > 1
    assert re.search(rf"(?m)^\| Rounds counted +\| {rounds} +\| 1 +\|$", said), said
    assert "Recorded: not a round of this computer." in said and "Recorded:" not in arms(ROOT, "show", ROOT / "results/plain-0.1.19-1", OURS).stdout


def test_what_was_not_run_is_not_said_to_be_missing_in_the_release(tmp_path):
    root = copy(tmp_path)
    (root / "tests/qemu/release.txt").touch()
    said = arms(root, "show", root / "results/plain-1").stdout
    assert "| with As You Were " in said and said.count("| not run here ") == 6 and "published" not in said


def test_a_round_of_ours_without_any_answer_is_in_the_table_too(tmp_path):
    lost = unanswered(tmp_path)
    said = arms(ROOT, "show", ROOT / "results/plain-0.1.19-1", OURS, lost).stdout.splitlines()
    cells = [line.split("|")[3].strip() for line in said[2:]]
    assert cells == ["kept, silent", "does not answer, goes on", "gone, kept", "7.2, for good", "6.7, never", "2"], said


def test_a_silence_without_a_crash_is_in_no_table_and_not_left_out(tmp_path):
    alone, silent = ROOT / "results/plain-0.1.19-1", uncrashed(tmp_path, OURS, 121)
    said = arms(ROOT, "show", alone, silent).stdout
    assert said.count("| no crash, see below ") == 6 and "\nNot in the table: SILENT WITHOUT A CRASH As You Were on virtax v0.1.19: 30 answers" in said, said
    run = arms(ROOT, "show", silent)
    assert run.returncode == 1 and run.stderr.startswith("No table: there was no crash.\nSILENT WITHOUT A CRASH "), run.stderr


def cells(lines, column):
    """The words of one column. The names of the facts stand behind those of the last one."""
    return [" ".join(line.split("|")[column].split()) for line in lines if line.startswith("| ")]


def judged(folder, change=lambda name, meta: None, facts=lambda text: text):
    """A copy of what the column with As You Were is read from, with something changed in it."""
    for name in ("again.txt", *(path.relative_to(ROOT / "results/vx") for path in (ROOT / "results/vx").glob("*/judged/*-panic/meta.json"))):
        text, target = (ROOT / "results/vx" / name).read_text(encoding="utf-8"), folder / "results/vx" / name
        if target.name == "meta.json":
            meta = json.loads(text)
            change(Path(name).parts[0], meta)
            text = json.dumps(meta)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(facts(text) if target.name == "again.txt" else text, encoding="utf-8")
    shutil.copy(ROOT / "results/facts.json", folder / "results")
    return folder


INSTALLED = {"second": {"image": "/usr/lib/raise/second-7.0.0-22-generic.img"}}


def newer(*rounds, went_on=None):
    """These rounds as if a later build had crashed there, each with a new connection. This is a test of arms.py and no result."""
    def change(name, meta):
        if name in rounds:
            meta["virtax"] = "vx 0.1.19+ayw.aaaaaaaaaaaa, built from aaaaaaaa."
            meta["provenance"].update(INSTALLED, build="a" * 40, commit="a" * 40, date_utc="2026-12-30T00:00:00+00:00")

    def facts(text):
        rest = len([1 for n in range(1, 6) if f"h-{n}" not in rounds])
        counts = dict(value=len(rounds) if went_on is None else went_on, n=len(rounds)), dict(value=rest, n=rest)
        there = [line for line in text.splitlines() if "vx-went-on-qemu-00354d0e" not in line]
        there += ["FACT " + json.dumps(dict(id=f"vx-went-on-qemu-{name}", **count)) for name, count in zip(("aaaaaaaa-aaaaaaaa", "00354d0e-00354d0e"), counts)]
        there.append("FACT " + json.dumps(dict(id="vx-confirmed-before-on-disk-qemu-aaaaaaaa-aaaaaaaa", value=1040, n=1040, unit="writes")))
        return "\n".join(there + ["FACT " + json.dumps(dict(id=f"vx-new-{name}", value=2100 + 100 * i)) for i, name in enumerate(rounds)])

    return change, facts


def test_the_table_is_of_the_build_that_crashed_last_and_no_crash_before_is_left_out(tmp_path):
    root = judged(copy(tmp_path, "0.1.19"), *newer("h-2", "h-4"))
    run = arms(root, "readme")
    assert run.returncode == 0, run.stderr
    said = made(root / "docs/EARLIER-BUILDS.md")
    assert cells(said.splitlines(), 3) == ["with As You Were, build aaaaaaaaaaaa", "kept", "goes on", "kept", "1,040 of 1,040 <!-- fact: control-plain-confirmed-before-on-disk, vx-confirmed-before-on-disk-qemu-aaaaaaaa-aaaaaaaa -->", "2.2 to 2.5", "2.1 to 2.2", "2"]
    assert ("With my build 00354d0e3820, which came before and is not counted above: the machine went on after 3 of 3 crashes of a virtual "
            "server; longest silence on the open connection, in seconds: 1.9 to 2.6.\n") in said


def test_what_is_said_about_the_right_column_is_so_in_its_rounds():
    """The list of what the table leaves out is written by hand. These are its sentences that another series of rounds makes untrue."""
    said = (ROOT / "docs/NUMBERS.md").read_text(encoding="utf-8")
    newest = program.judged(ROOT / "results/vx", "0.1.19")["qemu"][0]
    assert ("My test loaded the second Linux" in said) != newest["installed"]
    assert ("- The dash means" in said) != bool(newest["new"])


def test_the_column_with_our_build_has_what_both_judges_say(tmp_path):
    root = judged(copy(tmp_path, "0.1.19"))
    assert arms(root, "readme").returncode == 0
    said = made(root / "docs/EARLIER-BUILDS.md")
    assert cells(said.splitlines(), 3) == ["with As You Were, build 00354d0e3820", "kept", "goes on", "kept", "188 of 188 <!-- fact: control-plain-confirmed-before-on-disk, vx-confirmed-before-on-disk-qemu-00354d0e-00354d0e -->",
                     "1.9 to 2.6", "-", "5"]
    row, = [line for line in said.splitlines() if line.startswith("| Writes ")]
    assert row.split("|")[2].strip() == "0 of 117"
    assert row.endswith("<!-- fact: control-plain-confirmed-before-on-disk, vx-confirmed-before-on-disk-qemu-00354d0e-00354d0e --> |")


def test_the_writes_of_virtax_alone_are_of_the_release_in_the_table(tmp_path):
    root = judged(copy(tmp_path, "0.1.19"))
    facts = json.loads((root / "results/facts.json").read_text())
    facts["control-plain-confirmed-before-on-disk"]["virtax"] = "0.1.18"
    (root / "results/facts.json").write_text(json.dumps(facts))
    assert arms(root, "readme").returncode == 0
    row, = [line for line in (root / "docs/EARLIER-BUILDS.md").read_text(encoding="utf-8").splitlines() if line.startswith("| Writes confirmed before the crash and")]
    assert [*cells([row], 2), *cells([row], 3)] == ["not recorded yet", "188 of 188 <!-- fact: vx-confirmed-before-on-disk-qemu-00354d0e-00354d0e -->"]


def stock(root, build="00354d0e3820", release="0.1.19", ours=(3, 3)):
    """What stock_judge.py writes. This is a test of arms.py and no result."""
    (root / "results/stock").mkdir()
    unit = "crashes of a virtual server after which the open sessions of psql, redis-cli and curl went on (vx {})"
    lines = [dict(id="stock-went-on-ours", value=ours[0], n=ours[1], unit=unit.format(f"{release}+ayw.{build}")),
             dict(id="stock-went-on-plain", value=0, n=3, unit=unit.format(release))]
    (root / "results/stock/again.txt").write_text("a line\n" + "".join(f"FACT {json.dumps(line)}\n" for line in lines))
    return root


def test_the_sessions_of_psql_redis_cli_and_curl_have_a_row(tmp_path):
    root = stock(judged(copy(tmp_path, "0.1.19")), ours=(2, 3))
    assert arms(root, "readme").returncode == 0
    text = made(root / "docs/EARLIER-BUILDS.md")
    row, = [line for line in text.splitlines() if "psql" in line]
    assert [" ".join(cell.split()) for cell in row.split("|")[2:4]] == [
        "0 of 3", "2 of 3 <!-- fact: stock-went-on-plain, stock-went-on-ours -->"]
    lines = [line for line in text.splitlines() if line.startswith("| ")]
    assert [line.count("|") for line in lines] == [4] * len(lines) and lines.index(row) == len(lines) - 4
    assert "Writes confirmed" in lines[4] and "confirmed-before-on-disk" in lines[4]


def test_the_sessions_with_another_build_are_a_line_below(tmp_path):
    root = stock(judged(copy(tmp_path, "0.1.19")), build="aaaaaaaaaaaa")
    assert arms(root, "readme").returncode == 0
    text = made(root / "docs/EARLIER-BUILDS.md")
    line, = [line for line in text.splitlines() if "psql" in line]
    assert line.startswith("With my build aaaaaaaaaaaa the open sessions of psql, redis-cli and curl went on after 3 of 3 crashes")
    assert "after 0 of 3. <!-- fact: stock-went-on-plain, stock-went-on-ours -->" in line


def test_the_sessions_with_another_virtax_make_no_row(tmp_path):
    root = stock(judged(copy(tmp_path, "0.1.19")), release="0.1.18")
    run = arms(root, "readme")
    assert run.returncode == 1 and "does not have crashes of virtax v0.1.19 alone" in run.stderr


def test_a_disk_that_was_not_read_is_named_in_the_table(tmp_path):
    root = judged(copy(tmp_path, "0.1.19"), facts=lambda text: text.replace('"value": 188, "unit": "writes"', '"value": 139, "unit": "writes, the disk was read after 4 of 5 crashes"').replace(
        '"n": 188', '"n": 139'))
    assert arms(root, "readme").returncode == 0
    assert "| 139 of 139, the disk was read after 4 of 5 crashes <!--" in (root / "docs/EARLIER-BUILDS.md").read_text(encoding="utf-8")


def test_a_crash_after_which_the_machine_did_not_go_on_is_in_the_column(tmp_path):
    def lost(text):
        text = "\n".join(line for line in text.splitlines() if '"vx-silence-h-3"' not in line)
        return re.sub(r'("id": "vx-went-on-qemu-00354d0e-00354d0e", "value": )5', r"\g<1>4", text)

    root = judged(copy(tmp_path, "0.1.19"), facts=lost)
    assert arms(root, "readme").returncode == 0
    said = (root / "docs/EARLIER-BUILDS.md").read_text(encoding="utf-8")
    assert "| kept in 4 of 5 " in said and "| goes on in 4 of 5 " in said and "| 1.9 to 2.5, no end counted " in said


@pytest.mark.parametrize("change, facts, words", [
    (lambda name, meta: name == "h-2" and meta.update(virtax="vx 0.1.19+ayw.ea1f77ab61c0, built from ea1f77ab."), None, "again.txt does not have what these crashes show"),
    (lambda name, meta: name == "h-2" and meta["provenance"].update(commit="ea1f77ab"), None, "again.txt does not have what these crashes show"),
    (lambda name, meta: name == "h-2" and meta["provenance"].update(INSTALLED), None, "in some crashes with vx 0.1.19+ayw.00354d0e3820 the installer had loaded the second Linux and in some our test"),
    (None, lambda text: text + '\nFACT {"id": "vx-new-h-3", "value": 6000}\n', "again.txt does not have what these crashes show"),
    (lambda name, meta: meta.update(virtax=meta["virtax"].replace("0.1.19", "0.1.20")), None, "and the table is for v0.1.19"),
    (None, lambda text: "\n".join(line for line in text.splitlines() if '"vx-silence-h-3"' not in line), "again.txt does not have what these crashes show"),
    (None, lambda text: text.replace("vx-went-on-qemu-00354d0e", "vx-went-on-qemu-other"), "again.txt does not have what these crashes show"),
    (None, lambda text: text.replace("vx-confirmed-before-on-disk-qemu-00354d0e", "vx-other"), "again.txt does not have what these crashes show"),
])
def test_one_column_is_for_one_build_and_for_nothing_that_is_missing(tmp_path, change, facts, words):
    root = judged(copy(tmp_path, "0.1.19"), change or (lambda *_: None), facts or (lambda text: text))
    before = (root / "docs/EARLIER-BUILDS.md").read_bytes()
    run = arms(root, "readme")
    assert run.returncode == 1 and words in run.stderr and (root / "docs/EARLIER-BUILDS.md").read_bytes() == before, run.stderr


def test_a_real_server_has_a_column_of_its_own(tmp_path):
    def there(name, meta):
        if name == "h-4":
            meta["rig"] = "metal"

    def facts(text):
        kept = [line for line in text.splitlines() if "-went-on-" not in line and "-on-disk-" not in line]
        return "\n".join(kept + ["FACT " + json.dumps(dict(id=f"vx-{what}-{rig}-00354d0e-00354d0e", value=n, n=n, unit="writes")) for rig, n in (("qemu", 4), ("metal", 1))
                                 for what in ("went-on", "confirmed-before-on-disk")])

    root = stock(judged(copy(tmp_path, "0.1.19"), there, facts))
    run = arms(root, "readme")
    assert run.returncode == 0, run.stderr
    said = (root / "docs/EARLIER-BUILDS.md").read_text(encoding="utf-8")
    assert "| with As You Were, build 00354d0e3820, on a real server |" in said and re.search(r"(?m)^\| Rounds counted .*\| 4 +\| 1 +\|$", said), said
    assert re.search(r"(?m)^\| Crashes after which .*\| 0 of 3 +\| 3 of 3 +\| - +<!-- fact", said), "psql and the others were on virtual servers"


def test_a_folder_of_judged_crashes_is_counted_again_too(tmp_path):
    shutil.copytree(ROOT / "results/vx", tmp_path / "results/vx")
    for folder in (ROOT / "results/superseded").glob("vx-*"):
        shutil.copytree(folder, tmp_path / "results/superseded" / folder.name)
    run = arms(ROOT, "check", tmp_path / "results/vx/h-1", ROOT / "results/plain-0.1.19-1")
    assert run.returncode == 0 and "1 rounds with virtax v0.1.19: 1 lost everything" in run.stdout, run.stderr
    assert "the machine went on after 5, silent for 1.9 to 2.6 s\n  vx: both judges were asked again and say so" in run.stdout, run.stdout
    raw = tmp_path / "results/vx/h-1/judged/2001-panic/guest.jsonl"
    raw.write_text("".join(raw.read_text().splitlines(True)[:-3]))
    run = arms(ROOT, "check", tmp_path / "results/vx")
    assert run.returncode == 1 and "again.txt differs from what the raw files say" in run.stdout and "went on after" not in run.stdout, run.stdout


def test_what_was_not_counted_again_is_not_said_to_be(tmp_path):
    run = subprocess.run([sys.executable, "-I", ROOT / "tests/rounds/arms.py", "check", ROOT / "results/vx"], capture_output=True, text=True, env={"PATH": str(tmp_path)})
    assert run.returncode == 0 and "vx: not counted again here, one of their judges is written in Go, and go is not here." in run.stdout, run.stdout
    assert "asked again" not in run.stdout


@pytest.fixture
def rented(tmp_path, monkeypatch):
    """Small counters for a test of check, with the older counts out of the way."""
    monkeypatch.setattr(program, "on_public_computers", lambda path: "public rounds")
    monkeypatch.setattr(program, "on_the_real_server", lambda: 0)
    for name, counts in (("rented-11", [("rounds", 2, 3), ("crashes", 4, 6)]),
                         ("rented-12", [("oops", 1, 2), ("irq", 3, 3)]),
                         ("rented-13", [("rounds", 4, 4), ("crashes", 8, 8)]),
                         ("rented-15", [("rounds", 5, 6), ("crashes", 10, 12)])):
        folder = tmp_path / name
        folder.mkdir()
        said = "round A\n" + "".join("FACT " + json.dumps(dict(id=f"{name}-{what}-held", value=value, n=n)) + "\n"
                                     for what, value, n in counts)
        (folder / "counted.txt").write_bytes(said.encode())
        (folder / "counted.py").write_text(
            "import sys\nfrom pathlib import Path\n"
            "assert sys.flags.isolated and sys.dont_write_bytecode\n"
            "assert Path(sys.argv[1]) == Path(__file__).parent\n"
            f"sys.stdout.buffer.write({said.encode()!r}.replace(b'\\n', b'\\r\\n'))\n")
    return tmp_path


def test_rented_series_are_counted_again_without_a_folder(rented, capsys):
    assert program.check([], rented) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[-4:] == [f"{count} held, one counter asked again of the raw files and two read from their words, same as counted.txt" for count in
                          ("rented-11: 2 of 3 rounds", "rented-12: 4 of 5 crashes", "rented-13: 4 of 4 rounds", "rented-15: 5 of 6 rounds")]


def test_rented_series_names_a_difference_of_one_character(rented, capsys):
    path = rented / "rented-12/counted.txt"
    path.write_bytes(path.read_bytes().replace(b"round A", b"round B", 1))
    assert program.check([], rented) == 1
    said = capsys.readouterr().out
    assert "rented-12: " in said and "differs from counted.txt" in said and "rented-13: 4 of 4 rounds held" in said


def test_rented_series_fails_even_if_a_failed_run_prints_the_right_count(rented, capsys):
    with (rented / "rented-11/counted.py").open("a") as out:
        out.write("raise SystemExit('a file is missing')\n")
    assert program.check([], rented) == 1
    assert "rented-11: " in (said := capsys.readouterr().out) and "a file is missing" in said


@pytest.mark.parametrize("version, counted", [((3, 7, 17), 0), ((3, 8, 20), 2), ((3, 9, 6), 2), ((3, 10, 0), 4)])
def test_rented_series_that_an_older_python_cannot_run_are_not_called_failed(rented, monkeypatch, capsys, version, counted):
    """3.9 is the Python that a Mac brings along. There counted.py of rented-13 ended with a TypeError, and check said that it failed."""
    monkeypatch.setattr(sys, "version_info", version)
    assert program.check([], rented) == 0
    said = capsys.readouterr().out
    assert said.count(" held, one counter asked again of the raw files") == counted and "failed" not in said
    assert ("rented-13: not counted again here, Python 3.10 is needed\nrented-15: not counted again here, Python 3.10 is needed\n" in said) == (version < (3, 10))
    assert ("rented-11: not counted again here, Python 3.8 is needed\nrented-12: not counted again here, Python 3.8 is needed\n" in said) == (version < (3, 8))


@pytest.mark.parametrize("name", ["rented-11", "rented-12", "rented-13", "rented-15"])
def test_the_oldest_python_for_a_rented_series_is_the_one_of_what_its_programs_use(name):
    """What each version brought, looked for in counted.py and in all that it runs. A new use of a later one has to change the number."""
    since = {(3, 8): lambda node: isinstance(node, ast.NamedExpr),
             (3, 9): lambda node: isinstance(node, ast.Attribute) and node.attr in ("removeprefix", "removesuffix"),
             (3, 10): lambda node: isinstance(node, ast.Match) or isinstance(node, ast.Call) and getattr(node.func, "id", "") == "zip" and any(word.arg == "strict" for word in node.keywords)}
    folder = ROOT / "results" / name
    files = [folder / "counted.py", ROOT / "tests/hundred/rounds.py", ROOT / "tests/hundred/count.py", *folder.glob("table.py"), *folder.glob("programs/as_way.py")]
    if name == "rented-15":  # It calls the program of rented-13.
        files += [ROOT / "results/rented-13/counted.py", ROOT / "results/rented-13/table.py"]
    nodes = [node for path in files for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))]
    assert max(version for version, uses in since.items() if any(map(uses, nodes))) == program.NEEDS[name]


def test_rented_series_report_a_missing_tool_without_failing(rented, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "lzma", None)
    assert program.check([], rented) == 0
    said = capsys.readouterr().out
    for name in ("rented-11", "rented-12", "rented-13", "rented-15"):
        assert f"{name}: not counted again here, " in said
    assert "lzma" in said and "same as counted.txt" not in said


def test_the_crashes_of_the_real_server_are_counted_again_without_a_folder(capsys):
    assert program.on_the_real_server() == 0
    said = capsys.readouterr().out
    assert "b-1  with As You Were: the machine went on, both old connections stayed, the longest wait for an answer was 1,931 ms, 1,494 of 1,494 blocks of its file" in said, said
    assert "d-makers-1  virtax v0.1.19 alone: the machine started anew, both old connections were reset, 0 of 672 blocks of its file" in said, said
    assert said.rstrip().endswith("went on after 3 of 3 with As You Were, 0 of 3 with virtax v0.1.19 alone, 0 of 2 with a part of ours left out"), said


@pytest.mark.parametrize("was, planted", [("WENT ON", "BEGAN ANEW"), ("| b-2 |", "| b-9 |"), ("BEGAN ANEW", "WENT ON")])
def test_a_count_of_the_real_server_that_says_something_else_is_red(tmp_path, capsys, was, planted):
    said = subprocess.run([sys.executable, "-I", ROOT / "tests/second-count/count.py", "--table"], capture_output=True, text=True, check=True).stdout
    (tmp_path / "tests/second-count").mkdir(parents=True)
    (tmp_path / "tests/second-count/count.py").write_text(f"print({said.replace(was, planted, 1)!r})\n")
    assert program.on_the_real_server(tmp_path) == 1, capsys.readouterr().out


def test_a_count_of_the_real_server_that_cannot_run_is_not_said_to_be_one(tmp_path, capsys):
    (tmp_path / "tests/second-count").mkdir(parents=True)
    (tmp_path / "tests/second-count/count.py").write_text("raise SystemExit('a file is missing')\n")
    assert program.on_the_real_server(tmp_path) == 1
    said = capsys.readouterr().out
    assert "a file is missing" in said and "went on" not in said, said


def test_the_machines_beside_the_judged_one_went_on_as_the_readme_says():
    folders = sorted((ROOT / "results/vx").glob("h-[0-9]*"))
    assert len(folders) == 5
    for folder in folders:
        heard = [[json.loads(line) for line in path.read_text().splitlines()] for path in folder.glob("heard-*.jsonl")]
        assert len(heard) == 11
        for said in heard:
            ends = [x for x in said if "boots" in x]
            assert sorted(x["kind"] for x in ends) == ["ask", "tell"] and len({boot for x in ends for boot in x["boots"]}) == 1
            for end in ends:
                gaps = [x for x in said if "silent_from" in x and x["kind"] == end["kind"]]
                back = max(x["silent_from"] + x["seconds"] for x in gaps if x["seconds"] > 1)
                assert end["ended"] is None and end["out_of_order"] == 0 and end["last"] > back + 3, folder


def test_the_facts_of_the_rounds_on_public_computers_are_counted_from_their_list():
    lines = (ROOT / "results/github-ours/all-rounds.txt").read_text().splitlines()
    rounds = [x.split(" | ") for x in lines if re.match(r"\d+ \| ", x)]
    said = {x["id"].removeprefix("ours-public-"): (x["value"], x["n"]) for x in (json.loads(x[5:]) for x in lines if x.startswith("FACT "))}
    of = {word: [x for x in rounds if x[3].startswith(word)] for word in ("CARRIED ON: ", "LOST: ", "INCOMPLETE: ")}
    on, lost, none = of.values()
    slow = [x for x in rounds if x[2] == "AMD EPYC 7763"]
    ends = sorted(float(x[4]) for x in on)
    short = [x for x in ends if x < float(lost[0][4])]
    assert len({(x[0], x[1]) for x in rounds}) == len(rounds) == len(on) + len(lost) + len(none) > 0
    assert said == {"carried-on": (len(on), len(on + lost)), "lost": (len(lost), len(on + lost)), "not-judged": (len(none), len(rounds)),
                    "7763-no-machine": (sum("no answer within 900 seconds" in x[3] for x in slow), len(slow)),
                    "7763-silent-before": (sum("did not go on answering before the crash" in x[3] for x in slow), len(slow)),
                    "last-answer-shortest": (ends[0], len(on)), "last-answer-longest": (ends[-1], len(on)),
                    "lost-silent-after": (float(lost[0][4]), 1),
                    "asked-shorter": (len(short), len(on)), "asked-shorter-longest": (short[-1], len(short))}
    ours = {tuple(x.split(" | ")[:3]) for x in (ROOT / "results/silent-before/rounds.txt").read_text().splitlines() if " | our build | " in x}
    assert ours == {tuple(x[:3]) for x in rounds}, "the two lists name the same rounds"


def test_the_tries_given_up_are_told_for_every_round_and_counted_as_it_says():
    folder = ROOT / "results/github-ours"
    text = (folder / "tries.txt").read_text()
    told = [(x[0].split(" | "), x[1]) for x in re.findall(r"^(\d+ \| .*)\n((?:    .*\n)*)", text, re.M)]
    listed = [x.split(" | ")[:4] for x in (folder / "all-rounds.txt").read_text().splitlines() if re.match(r"\d+ \| ", x)]
    assert [row[:4] for row, _ in told] == listed
    for row, lines in told:
        assert row[4:] == (["yes"] if "init did not answer within 20s" in lines else ["no line"]) and (row[4] == "yes" or not lines), row
    bad = ("LOST: ", "INCOMPLETE: the round broke off: ")
    given = [row for row, _ in told if row[4] == "yes"]
    ended = [row for row, _ in told if row[3].startswith(bad)]
    on = [row for row, _ in told if row[3].startswith("CARRIED ON: ")]
    assert f"In {len(given)} of the {len(told)} rounds the log says" in text and len(ended) == 7 and all(row in given for row in ended)
    assert len([x for x in given if x in on]) == 2 and f"{len(told) - len(given)} rounds without such a line {len(on) - 2} carried on and 5 have" in text
    assert sum(row[2] == "AMD EPYC 7763" for row in given) == 8 and sum(row[2] == "AMD EPYC 7763" for row, _ in told) == 10
    # The logs that are kept here have to say the same.
    for row, lines in told:
        log = folder / f"job-{row[1]}.log"
        if row[0] == "51659962909":
            assert ("tries in" in log.read_text(errors="replace")) == bool(lines), row
