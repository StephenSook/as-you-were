"""The table of the two arms: it says what the raw files say, and nothing where there are none."""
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
    shutil.copy(ROOT / "README.md", folder)
    return folder


def test_the_readme_says_what_the_rounds_show():
    run = arms(ROOT, "readme", "--check")
    assert run.returncode == 0, run.stderr


def test_another_set_of_rounds_makes_another_table(tmp_path):
    root = copy(tmp_path)
    assert "something else than the raw files" in arms(root, "readme", "--check").stderr
    assert arms(root, "readme").returncode == 0
    said = (root / "README.md").read_text(encoding="utf-8")
    assert re.search(r"\| Rounds counted +\| 1 ", said), "the calm round is none, and there is one more"
    assert arms(root, "readme", "--check").returncode == 0
    (root / "README.md").write_text(said.replace("| reset ", "| kept  "), encoding="utf-8")
    assert arms(root, "readme", "--check").returncode == 1


def test_rounds_with_an_earlier_release_of_virtax_are_not_in_the_table(tmp_path):
    root = copy(tmp_path, "0.1.19")
    assert arms(root, "readme").returncode == 0
    said = (root / "README.md").read_text(encoding="utf-8").split("made by")[1].split("end of what")[0]
    assert "with virtax v0.1.19 alone" in said and said.count("| not recorded yet ") == 6
    assert "With virtax v0.1.18, which came before and is not counted above: connection reset, " in said and "rounds counted: 1." in said


def test_a_table_of_rounds_with_the_release_before_says_so(tmp_path):
    root = copy(tmp_path)
    page = root / "tests/qemu/virtax.txt"
    page.write_text("version 0.1.19\ncounted 0.1.18\n")
    assert arms(root, "readme").returncode == 0
    said = (root / "README.md").read_text(encoding="utf-8").split("made by")[1].split("end of what")[0]
    assert "with virtax v0.1.18 alone" in said and re.search(r"\| Rounds counted +\| 1 ", said)
    assert ("The rounds of this table were made with virtax v0.1.18. This tree is made from virtax v0.1.19, and the table has no round "
            "with that.") in said
    page.write_text("version 0.1.18\n")
    assert arms(root, "readme", "--check").returncode == 1, "the same table without that word is another page"
    assert arms(root, "readme").returncode == 0
    assert "This tree is made from" not in (root / "README.md").read_text(encoding="utf-8")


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


def test_our_arm_is_empty_until_there_is_a_round_of_it(tmp_path):
    root = copy(tmp_path)
    said = arms(root, "show", root / "results/plain-1").stdout.splitlines()
    assert len(said) == 8 and all(line.endswith("| not in this release yet |") for line in said[2:])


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
    assert said.count("| not run here ") == 6 and "release yet" not in said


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
    said = (root / "README.md").read_text(encoding="utf-8").split("made by")[1].split("end of what")[0]
    assert cells(said.splitlines(), 3) == ["with As You Were, build aaaaaaaaaaaa", "kept", "goes on", "kept", "1,040 of 1,040 <!-- fact: control-plain-confirmed-before-on-disk, vx-confirmed-before-on-disk-qemu-aaaaaaaa-aaaaaaaa -->", "2.2 to 2.5", "2.1 to 2.2", "2"]
    assert ("With our build 00354d0e3820, which came before and is not counted above: the machine went on after 3 of 3 crashes of a virtual "
            "server; longest silence on the open connection, in seconds: 1.9 to 2.6.\n") in said


def test_what_the_readme_says_about_the_right_column_is_so_in_its_rounds():
    """The list under the table is written by hand. These are its sentences that another series of rounds makes untrue."""
    said = (ROOT / "README.md").read_text(encoding="utf-8")
    newest = program.judged(ROOT / "results/vx", "0.1.19")["qemu"][0]
    assert ("Our test loaded the second Linux" in said) != newest["installed"]
    assert ("- The dash:" in said) != bool(newest["new"])


def test_the_column_with_our_build_has_what_both_judges_say(tmp_path):
    root = judged(copy(tmp_path, "0.1.19"))
    assert arms(root, "readme").returncode == 0
    said = (root / "README.md").read_text(encoding="utf-8").split("made by")[1].split("end of what")[0]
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
    row, = [line for line in (root / "README.md").read_text(encoding="utf-8").splitlines() if line.startswith("| Writes confirmed before the crash and")]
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
    text = (root / "README.md").read_text(encoding="utf-8").split("made by")[1].split("end of what")[0]
    row, = [line for line in text.splitlines() if "psql" in line]
    assert [" ".join(cell.split()) for cell in row.split("|")[2:4]] == [
        "0 of 3", "2 of 3 <!-- fact: stock-went-on-plain, stock-went-on-ours -->"]
    lines = [line for line in text.splitlines() if line.startswith("| ")]
    assert [line.count("|") for line in lines] == [4] * len(lines) and lines.index(row) == len(lines) - 4
    assert "Writes confirmed" in lines[4] and "confirmed-before-on-disk" in lines[4]


def test_the_sessions_with_another_build_are_a_line_below(tmp_path):
    root = stock(judged(copy(tmp_path, "0.1.19")), build="aaaaaaaaaaaa")
    assert arms(root, "readme").returncode == 0
    text = (root / "README.md").read_text(encoding="utf-8").split("made by")[1].split("end of what")[0]
    line, = [line for line in text.splitlines() if "psql" in line]
    assert line.startswith("With our build aaaaaaaaaaaa, which is not the one in the table, ") and "after 3 of 3 crashes" in line
    assert "after 0 of 3. <!-- fact: stock-went-on-plain, stock-went-on-ours -->" in line


def plain_round(root, release):
    """A round with virtax alone and with this release. This is a test of arms.py and no result."""
    (root / "results/plain-1").rename(root / "results/plain-new")
    meta, sums = (root / "results/plain-new" / name for name in ("meta.json", "SHA256SUMS"))
    was = hashlib.sha256(meta.read_bytes()).hexdigest()
    said = json.loads(meta.read_text(encoding="utf-8"))
    meta.write_text(json.dumps(dict(said, virtax=f"vx {release}, built from defc4b89c7bf02fb8206424f1e828d8444fabe9f.")), encoding="utf-8")
    listed = sums.read_text(encoding="utf-8")
    assert was in listed
    sums.write_text(listed.replace(was, hashlib.sha256(meta.read_bytes()).hexdigest()), encoding="utf-8")


@pytest.mark.parametrize("of", ["our build", "virtax alone", "the sessions"])
def test_a_round_with_the_release_of_this_tree_does_not_join_a_table_of_the_one_before(tmp_path, of):
    def crashed(name, meta):
        if of == "our build":
            meta["virtax"] = meta["virtax"].replace("0.1.19", "0.1.21")

    root = stock(judged(copy(tmp_path, "0.1.21"), crashed), release="0.1.21" if of == "the sessions" else "0.1.19")
    page = root / "tests/qemu/virtax.txt"
    page.write_text("version 0.1.21\ncounted 0.1.19\n")
    if of == "virtax alone":
        plain_round(root, "0.1.21")
    before = (root / "README.md").read_bytes()
    run = arms(root, "readme")
    words = {"our build": "has crashes with vx 0.1.21+ayw.", "virtax alone": "has rounds with virtax v0.1.21 alone",
             "the sessions": "does not have crashes of virtax v0.1.19 alone"}
    assert run.returncode == 1 and words[of] in run.stderr and "v0.1.19" in run.stderr, run.stderr
    assert (root / "README.md").read_bytes() == before


def test_a_page_that_names_the_release_of_the_table_takes_its_rounds(tmp_path):
    root = stock(judged(copy(tmp_path, "0.1.21")))
    (root / "tests/qemu/virtax.txt").write_text("version 0.1.21\ncounted 0.1.19\n")
    run = arms(root, "readme")
    assert run.returncode == 0, run.stderr


def test_the_sessions_with_another_virtax_make_no_row(tmp_path):
    root = stock(judged(copy(tmp_path, "0.1.19")), release="0.1.18")
    run = arms(root, "readme")
    assert run.returncode == 1 and "does not have crashes of virtax v0.1.19 alone" in run.stderr


def test_a_disk_that_was_not_read_is_named_in_the_table(tmp_path):
    root = judged(copy(tmp_path, "0.1.19"), facts=lambda text: text.replace('"value": 188, "unit": "writes"', '"value": 139, "unit": "writes, the disk was read after 4 of 5 crashes"').replace(
        '"n": 188', '"n": 139'))
    assert arms(root, "readme").returncode == 0
    assert "| 139 of 139, the disk was read after 4 of 5 crashes <!--" in (root / "README.md").read_text(encoding="utf-8")


def test_a_crash_after_which_the_machine_did_not_go_on_is_in_the_column(tmp_path):
    def lost(text):
        text = "\n".join(line for line in text.splitlines() if '"vx-silence-h-3"' not in line)
        return re.sub(r'("id": "vx-went-on-qemu-00354d0e-00354d0e", "value": )5', r"\g<1>4", text)

    root = judged(copy(tmp_path, "0.1.19"), facts=lost)
    assert arms(root, "readme").returncode == 0
    said = (root / "README.md").read_text(encoding="utf-8")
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
    before = (root / "README.md").read_bytes()
    run = arms(root, "readme")
    assert run.returncode == 1 and words in run.stderr and (root / "README.md").read_bytes() == before, run.stderr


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
    said = (root / "README.md").read_text(encoding="utf-8")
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
