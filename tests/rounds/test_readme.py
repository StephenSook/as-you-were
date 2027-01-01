"""What README.md and the pages behind it show of the real server is what the raw files say."""
import json
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import row_waits

ROOT = Path(__file__).resolve().parents[2]


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def rows(name):
    text = (ROOT / "results" / name / "again.txt").read_text(encoding="utf-8")
    return [line.split()[:4] for line in text.splitlines() if re.match(r"[bcdehr]-\S+ +(PASS|FAIL) ", line)]


def test_the_real_server_went_on_and_the_controls_did_not():
    assert rows("rented-1") == [[f"r-{n}", "PASS", "PASS", "yes"] for n in (1, 2, 3)]
    assert sorted(rows("rented-controls-1")) == [[name, "FAIL", "FAIL", "no"] for name in ("c-makers", "c-no-capture", "c-no-disk")]
    assert rows("rented-2") == [[f"b-{n}", "PASS", "PASS", "yes"] for n in (1, 2, 3)]
    controls = ("d-makers-1", "d-makers-2", "d-makers-3", "d-no-capture", "d-no-disk")
    assert sorted(rows("rented-controls-2")) == [[name, "FAIL", "FAIL", "no"] for name in controls]


def test_the_real_server_went_on_with_the_release():
    assert rows("rented-3") == [[f"e-{n}", "PASS", "PASS", "yes"] for n in (1, 2, 3)]


def test_the_hundred_crashes_of_the_real_server_are_counted_again():
    folder = ROOT / "results/rented-4"
    assert rows("rented-4") == [[f"h-{n:03}", "PASS", "PASS", "yes"] for n in range(1, 101)]
    again = subprocess.run([sys.executable, "-B", str(folder / "count.py"), str(folder)], capture_output=True, text=True, encoding="utf-8")
    kept = (folder / "counted.txt").read_text(encoding="utf-8")
    assert again.returncode == 0 and again.stdout == kept[:kept.index("FACT ")]


def writes_of_the_hundred(root=ROOT / "results/rented-4"):
    """How many writes the judged machine had confirmed when the line of the panic was seen, and over the whole rounds."""
    early = every = 0
    for number in range(1, 101):
        judged = root / f"h-{number:03}/judged"
        seen, = (e["data"]["seen_ms"] for e in lines(judged / f"{number}-panic/events.jsonl") if e["step"] == "panic")
        said, = (row for row in lines(judged / "rounds.jsonl") if row["case"] == "panic")
        with tarfile.open(root / f"h-{number:03}/raw.tar.xz", "r|xz") as archive:
            answers = next(m for m in archive if m.name == f"judged/{number}-panic/guest.jsonl")
            times = [json.loads(line)["t_ms"] for line in archive.extractfile(answers)]
        assert len(times) == said["confirmed"] == said["on_disk"], number
        early, every = early + sum(t <= seen for t in times), every + len(times)
    return early, every


def test_the_writes_of_the_hundred_crashes_are_counted_up_to_the_panic():
    early, every = writes_of_the_hundred()
    fact = json.loads((ROOT / "results/facts.json").read_text(encoding="utf-8"))["rented-4-confirmed-before-on-disk-metal-de53afe1-de53afe1"]
    assert early == fact["value"] == fact["n"] < every
    # Each text says until when it counts, and the page of the series has the other number too.
    until = "when the panic showed on the server's console"
    for page in ("README.md", "docs/EARLIER-BUILDS.md", "CLAIMS.md", "docs/TESTS.md", "results/rented-4/README.md"):
        text = (ROOT / page).read_text(encoding="utf-8")
        assert [until in line for line in text.splitlines() if f"{early:,}" in line] == [True], page
    assert f"Over the whole rounds it confirmed {every:,}" in text


def test_the_third_count_stands_beside_the_hundred_and_the_two_hundreds_apart():
    table = (ROOT / "results/rented-4/second-count.txt").read_text(encoding="utf-8")
    said = re.findall(r"^\| (\d+)-panic \|.*\| ([A-Z ]+) \|$", table, re.M)
    assert [int(n) for n, _ in said] == list(range(1, 101)) and {word for _, word in said} == {"WENT ON", "NOT KNOWN"}
    went = sum(word == "WENT ON" for _, word in said)
    page = (ROOT / "docs/EARLIER-BUILDS.md").read_text(encoding="utf-8").splitlines()
    rented, = (line for line in page if "[100 more times](../results/rented-4/README.md)" in line)
    virtual, = (line for line in page if "(../results/hundred/README.md)" in line)
    front, = (line for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines() if "(results/rented-4/README.md)" in line)
    assert f"of the same rounds says so of {went} and leaves {100 - went} undecided" in front
    assert rented.startswith("**100 of 100 on the rented server.**") and virtual.startswith("**Another test, on virtual servers: 100 crashes in a row.**")
    assert f"of the same rounds says so of {went} and leaves {100 - went} undecided" in rented


def test_the_bound_stands_nowhere_without_what_it_assumes():
    places = {}
    for page in ["README.md", "CLAIMS.md", *(f"docs/{path.name}" for path in (ROOT / "docs").glob("*.md")), "results/rented-4/README.md"]:
        for line in (ROOT / page).read_text(encoding="utf-8").splitlines():
            for sentence in re.split(r"(?<=[.|]) ", re.sub(r"<!--.*?-->", "", line)):
                if "96.3%" in sentence:
                    places.setdefault(page, []).append(sentence)
    assert set(places) == {"CLAIMS.md", "docs/TESTS.md", "results/rented-4/README.md"}
    for sentence in sum(places.values(), []):
        assert sentence.startswith("If the 100 rounds are independent and each has the same chance, "), sentence


def test_the_table_of_the_real_server_compares_the_same_two_times():
    """A new connection from the order to crash to its first answer, on both sides. The silence is that of the old one."""
    page = (ROOT / "docs/EARLIER-BUILDS.md").read_text(encoding="utf-8")
    table = re.sub(r"<!--.*?-->", "", page.split("## On a real server")[1].split("\n\n")[1])
    cells = {row[1].strip(): [cell.strip() for cell in row[2:4]] for row in (line.split("|") for line in table.splitlines())}
    old, new = cells["The open connection"], cells["A new connection: from the order to crash to its first answer"]
    for side, series in enumerate(("rented-controls-2/d-makers", "rented-2/b")):
        waits, silences = [], []
        for i in (1, 2, 3):
            judged = ROOT / f"results/{series}-{i}/judged"
            said, = (row for row in lines(judged / "rounds.jsonl") if row["case"] == "panic")
            steps = {e["step"]: e["data"] for e in lines(judged / f"{i}-panic/events.jsonl")}
            waits.append(steps["new_connection"]["answered_ms"] - steps["panic"]["asked_ms"])
            assert waits[-1] == said["new_connection_ms"] and ("connection_reset" in said["reasons"]) == (side == 0)
            silences.append(said["silence_ms"])
        assert new[side] == f"{min(waits):,} to {max(waits):,} ms"
    assert old[0] == "Reset" and re.match(r"Kept, and silent for \[{:,}, {:,} and {:,} ms\]\(".format(*silences), old[1])


def test_the_commands_that_count_say_which_crashes_they_count():
    commands = lambda text: dict((command, words) for words, command in re.findall(r"([^`]*(?:`[^`]+`[^`]*)*)\n```sh\n(python3 [^\n]+)\n```", text))
    front = commands((ROOT / "README.md").read_text(encoding="utf-8").split("## Try it")[1].split("\n## ")[0])
    section = (ROOT / "docs/NUMBERS.md").read_text(encoding="utf-8").split("## Count the crashes again")[1].split("\n## ")[0]
    told = commands(section)
    trial, ways = "python3 tests/hundred/rounds.py results/rented-11", "python3 results/rented-12/counted.py"
    third = "python3 tests/hundred/rounds.py results/rented-13"
    before = "python3 tests/hundred/count.py results/rented-8/row"
    hundred, eight = "python3 results/rented-4/count.py", "python3 tests/second-count/count.py --table"
    assert list(told) == [trial, ways, third, before, hundred, eight]
    ran = {command: subprocess.run([sys.executable, "-B", *command.split()[1:]], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
           for command in told}
    assert [run.returncode for run in ran.values()] == [0] * 6
    # The front page counts the build that is handed in, and each command ends or answers as the words before it say.
    assert list(front) == [trial, ways, third] and "the build that I hand in" in front[trial] and "ends with `HELD`" in front[trial]
    assert "50 rounds" in front[third] and "50 rounds" in told[third] and ran[third].stdout.splitlines()[-1] == "50 of 50 rounds: HELD"
    assert "the ten rounds of its trial" in told[trial] and ran[trial].stdout.splitlines()[-1] == "10 of 10 rounds: HELD"
    rounds = [line for line in ran[ways].stdout.splitlines() if line.startswith("round ")]
    lost = [line.split()[2] for line in rounds if " not held (" in line]
    assert (len(rounds), len(lost)) == (25, 2) and "23 say `held`, and two say `not held`" in front[ways] and "23 lines say `held`" in told[ways]
    assert "its eight crashes in a row" in told[before] and "ends with `HELD`" in told[before]
    assert ran[before].stdout.split()[-1].strip(".") == "HELD"
    assert "\nafter 100: 100 of 100 went on, " in ran[hundred].stdout and "the 100 crashes of the rented server" in told[hundred]
    shown = re.findall(r"^\| `(.+?)` \| ", section, re.M)  # the table under the first one tells three lines that it prints
    assert len(shown) == 3 and set(shown) <= set(ran[hundred].stdout.splitlines())
    rounds = re.findall(r"^\| ([bd]-[\w-]+) \|", ran[eight].stdout, re.M)
    builds = {}
    for name in rounds:
        meta, = (ROOT / "results" / ("rented-2" if name[0] == "b" else "rented-controls-2") / name / "judged").glob("*-panic/meta.json")
        builds.setdefault(json.loads(meta.read_text(encoding="utf-8"))["virtax"].split(",")[0], []).append(name)
    assert {build: len(names) for build, names in builds.items()} == {"vx 0.1.19": 3, "vx 0.1.19+ayw.59704e324c85": 5}
    assert "eight earlier rounds" in told[eight] and "`59704e324c85`" in told[eight]


def test_the_line_of_the_builds_names_the_build_of_each_first_number():
    facts = json.loads((ROOT / "results/facts.json").read_text(encoding="utf-8"))
    kubernetes = re.search(r"ayw\.(\w{12})\)$", facts["k3s-went-on-ours"]["unit"])[1]
    of = {name: facts[name]["commit"][:12] for name in ("rented-4-went-on-after-100", "rented-2-went-on-metal-59704e32-59704e32", "hundred-held", "rented-commit-1-went-on")}
    release, before, row, commit = of.values()
    line, = (line for line in (ROOT / "docs/EARLIER-BUILDS.md").read_text(encoding="utf-8").splitlines() if line.startswith("**Which build.** "))
    assert (f"The 100 crashes of the rented server and the Kubernetes test: the 100-round build, `{release}`. The moving picture, the comparison with virtax alone "
            f"and the Postgres test on that server: `{before}`, a build from before it. The 100 crashes in a row: `{row}`, also from before it.") in line
    assert (kubernetes, commit) == (release, before)


def test_the_steps_of_one_crash_on_the_front_page_are_those_of_its_files():
    round_ = ROOT / "results/rented-11/round-1"
    first = (round_ / "second-linux.txt").read_text(encoding="utf-8").split("---- round 1,")[1].split("---- round 2,")[0]
    at = lambda words: int(re.search(rf"steps\.txt: +(\d+) ms {words}$", first, re.M)[1])
    told, drives, card, goes = (at(words) for words in (r"the worker is told of \d+ machines", "the server's own drives are there", "the network is there", r"machine \S+ goes on"))
    crash = lines(round_ / "rounds.jsonl")[0]
    assert crash["crash"] == 1 and crash["goes_on_ms"] == goes
    said, = (line for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines() if line.startswith("**The first crash of that trial,**"))
    assert f"{told:,} the second kernel is up and the machine is written down for virtax's worker, {drives:,} the drives are there, {card:,} the network card, {goes:,} the machine runs in its new monitor." in said
    assert f"The caller had its next answer {crash['silent_ms']:,} ms after the last one." in said


def test_the_waits_of_the_trial_are_those_of_its_twenty_crashes():
    crashes = [crash for number in range(1, 11) for crash in lines(ROOT / f"results/rented-11/round-{number}/rounds.jsonl")]
    assert len(crashes) == 20 and not any(crash["reasons"] for crash in crashes)
    asks, listens = (max(crash[name] for crash in crashes) for name in ("silent_ms", "listener_silent_ms"))
    least = min(crash[name] for crash in crashes for name in ("silent_ms", "listener_silent_ms"))
    front = (ROOT / "README.md").read_text(encoding="utf-8")
    first, other = (min(crash[name] for crash in crashes) for name in ("silent_ms", "listener_silent_ms"))
    assert (f"callers waited {least / 1000:.1f} to {asks / 1000:.1f} seconds: the one who asks {first:,} to {asks:,} ms, "
            f"the one who only listens {other:,} to {listens:,} ms.") in front
    assert f"the one who asks waited {min(crash['silent_ms'] for crash in crashes):,} to {asks:,} ms in [the trial]" in front
    row, = (line for line in front.splitlines() if line.startswith("| **The one that I hand in**"))
    assert f"| {asks:,} ms <!--" in row
    limits = (ROOT / "docs/LIMITS.md").read_text(encoding="utf-8")
    assert f"waited for up to {asks:,} ms in the 20 crashes of [its trial]" in limits and f"only listens for up to {listens:,} ms" in limits
    texts = [(ROOT / f"results/rented-11/round-{number}/second-linux.txt").read_text(encoding="utf-8") for number in range(1, 11)]
    steps = [row_waits.steps(text) for whole in texts for text in row_waits.ROUND.split(whole)[2::2]]
    numbers = (ROOT / "docs/NUMBERS.md").read_text(encoding="utf-8")
    for name in ("network", "goes", "own", "modules"):
        each = [found[name] for found in steps]
        assert len(each) == 20 and f"| {min(each):,} to {max(each):,} ms <!-- not a result:" in numbers, name


def test_the_raw_lines_that_the_front_page_opens_are_the_right_ones():
    line, = (line for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines() if line.startswith("**Raw lines of its trial,**"))
    opened = [(ROOT / path).read_text(encoding="utf-8").splitlines()[int(number) - 1] for path, number in re.findall(r"\((results/rented-11/round-9/[^)#]+)#L(\d+)\)", line)]
    panic, left, on, count = opened
    whole = (ROOT / "results/rented-11/round-9/console-A.txt").read_text(encoding="utf-8")
    assert panic.endswith("Kernel panic - not syncing: sysrq triggered crash") and whole.count("Kernel panic - not syncing") == 2 and panic in whole.split("Kernel panic - not syncing", 1)[1]
    assert left.endswith("interrupts of the dead Linux were left in it and are ended now: 0x31 on processor 0")
    assert on == "raise-first: it went on in a second Linux with 2 of 2 machines" and whole.splitlines().index(left) < 189
    assert count.startswith("asks: HELD: ")


def test_the_planted_mistake_of_the_front_page_is_found_and_the_round_itself_is_held(tmp_path):
    page = (ROOT / "README.md").read_text(encoding="utf-8").split("**Plant a mistake.**")[1]
    assert "The count of the round ends with `HELD`, that of the copy with `LOST`:" in page
    copy, spoil, whole, planted = page.split("```sh\n")[1].split("\n```")[0].splitlines()
    ran = [subprocess.run(["bash", "-c", line.replace("/tmp/planted", f"{tmp_path}/planted").replace("python3 ", f"{sys.executable} -B ")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8") for line in (copy, spoil, whole, planted)]
    assert [done.returncode for done in ran] == [0, 0, 0, 1], [done.stderr for done in ran]
    assert ran[2].stdout.splitlines()[-1] == "HELD" and "LOST" not in ran[2].stdout
    assert ran[3].stdout.splitlines()[-1] == "LOST" and "\nLOST: the connection that asks\n" in ran[3].stdout and "line 1000 has the count 1001 and not 1000" in ran[3].stdout


def test_a_round_without_a_panic_is_held_by_the_count_alone_and_the_front_page_says_so(tmp_path):
    whole, bare = ROOT / "results/rented-11/round-9", tmp_path / "round-9"
    shutil.copytree(whole, bare)
    console = (bare / "console-A.txt").read_bytes()
    (bare / "console-A.txt").write_bytes(console.replace(b"Kernel panic - not syncing", b"no word of it"))
    (bare / "panics.txt").write_bytes(b"")
    of_it, without = (subprocess.run([sys.executable, "-B", str(ROOT / "tests/hundred/count.py"), str(folder)], capture_output=True, text=True, encoding="utf-8") for folder in (whole, bare))
    for ran, panics in ((of_it, 2), (without, 0)):
        assert ran.returncode == 0 and ran.stdout.splitlines()[-1] == "HELD" and f"\nThe servers panicked {panics} times: A {panics}.\n" in ran.stdout
    planted = (ROOT / "README.md").read_text(encoding="utf-8").split("**Plant a mistake.**")[1].split("\n## ")[0]
    assert "`count.py` alone says `HELD` of a round without a crash too. So read its line `The servers panicked 2 times` as well. `rounds.py` asks for the crashes itself." in planted
    # That rounds.py holds no such round is in test_claimed.py.


def test_the_45_crashes_of_the_build_that_is_handed_in_are_counted():
    all_three, two, loaded = 0, 0, 0
    for folder in [ROOT / f"results/rented-11/round-{number}" for number in range(1, 11)] + sorted(path.parent for path in (ROOT / "results/rented-12").glob("*/word.txt")):
        crashes = 2 if folder.parent.name == "rented-11" else 1
        assert (folder / "word.txt").read_text(encoding="utf-8").strip() in ("HELD", "HELD, THIS WAY"), folder  # the loop's word and that of tests/hundred/count.py
        third = (folder / "third-count.txt").read_text(encoding="utf-8").splitlines()[-1]
        assert third == f"HELD through {crashes}" or third.startswith("NOT KNOWN"), folder
        all_three, two = all_three + crashes * third.startswith("HELD"), two + crashes * third.startswith("NOT KNOWN")
        loaded += crashes * (folder / "load/word.txt").read_text(encoding="utf-8").startswith("HELD ")
    assert f"met {all_three + two} crashes, and both machines went on in each.** For the machine that is asked, all three of my counting programs say so in {all_three}, and two of them in the other {two}." in (ROOT / "README.md").read_text(encoding="utf-8")
    assert loaded == all_three + two and f"For the loaded machine [one check](results/rented-9/programs/loads.py) says so in all {loaded}, and the three do not look at it. The program that counts each series reads its record again." in (ROOT / "README.md").read_text(encoding="utf-8")


def test_the_hooks_that_the_front_page_counts_are_those_of_the_module():
    code = {name: (ROOT / "virtax/worker/kernel/c" / name).read_text(encoding="utf-8") for name in ("still.c", "crash.c")}
    still = re.findall(r'"([^"]+)"', re.search(r"names\[\] = \{([^}]*)\}", code["still.c"])[1])
    crash = re.findall(r'\{ &\w+, "([^"]+)" \}', code["crash.c"])
    points = re.findall(r'\{ "(\w+)", virtax_crash_\w+ \}', code["crash.c"])
    in_kvm = [name for name in still + crash if name.startswith(("kvm:", "kvm_amd:"))]
    assert sum(text.count("static struct ftrace_ops ") for text in code.values()) == len(still + crash)
    assert (len(still + crash), len(still + crash) - len(in_kvm), len(in_kvm), points) == (10, 3, 7, ["kvm_entry", "kvm_exit"])
    said = "It sets ten `ftrace` hooks, three in the crash path and seven in KVM"
    assert said in (ROOT / "README.md").read_text(encoding="utf-8")


def test_the_faults_in_the_table_of_questions_are_those_of_their_page():
    front, page = ((ROOT / name).read_text(encoding="utf-8") for name in ("README.md", "docs/FAULTS.md"))
    faults = re.findall(r"^\| \[\d+\]\(https://github\.com/boxd-sh/virtax/issues/\d+\) \| .* \| (.*) \|$", page, re.M)
    parts = [repair for repair in faults if repair.startswith("First step in ")]
    assert (len(faults), len(parts)) == (10, 1) and all(re.match(r"\[?v0\.1\.2\d", repair) for repair in faults if repair not in parts)
    # The eleventh was found by reading. It has a part of its own there and no row, so no row can say that it was repaired.
    read, = re.findall(r"^\[(\d+)\]\(https://github\.com/boxd-sh/virtax/issues/\1\): ", page.split("\n## An eleventh, found by reading\n")[1], re.M)
    assert read == "3274" and f"| [{read}](" not in page
    row, = re.findall(r"^\| Did I find faults in virtax\? \| (.*) \|$", front.split("\n## Limits")[0], re.M)
    state = "Nine are repaired in virtax's releases, 2172 in part, and the eleventh was not yet on 1 January 2027"
    assert row == f"[Eleven](#faults-i-found-in-virtax), ten in tests and one by reading. virtax's engineers confirmed all eleven. {state}"
    said = front.split("\n## Faults I found in virtax\n")[1].split("\n## ")[0]
    assert "virtax's engineers confirmed all eleven." in said and f"{state}." in said and f"[{read}](https://github.com/boxd-sh/virtax/issues/{read})" in said
    assert "virtax's engineers confirmed all eleven: the ten of this table," in page and state.replace("virtax's releases", "their releases").split(", ")[0] in page
