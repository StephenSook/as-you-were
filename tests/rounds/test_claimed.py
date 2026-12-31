# SPDX-License-Identifier: Apache-2.0
"""What rows of CLAIMS.md say and no other test counts again: each is read here from the raw files."""
import gzip
import hashlib
import json
import lzma
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
TRAPS = RESULTS / "rented-traps-1"
CRASHES = ("across-1", "across-2", "across-3", "across-planted")
OURS, LEFT_OUT = ("b-1", "b-2", "b-3"), ("d-no-disk", "d-no-capture")


def said(*command, code=0):
    done = subprocess.run([sys.executable, "-B", *map(str, command)], capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert done.returncode == code and not done.stderr, done.stderr
    return done.stdout


def lines(path):
    return path.read_text(encoding="utf-8").splitlines()


def judged(series, name):
    """What the two judges and the count of the writes say of the crash of a round, in again.txt of its series."""
    return next(line.split() for line in lines(RESULTS / series / "again.txt") if line.startswith(f"{name} "))


@pytest.mark.parametrize("crash", CRASHES)
def test_eight_machines_counted_on_after_each_crash_of_the_real_server(crash):
    machines = TRAPS / crash / "machines"
    crashed = json.loads(lines(machines / "wake.jsonl")[-1])["utc"]
    folders = sorted(path for path in machines.iterdir() if path.is_dir())
    assert [folder.name for folder in folders] == list("12345678")
    for folder in folders:
        # Only in the last machine of the last crash four writes were left out on purpose, and that has to be seen.
        planted = crash == "across-planted" and folder.name == "8"
        # traps.py takes a file only when its machine stood still at this crash and came to its last turn.
        text = said("-I", ROOT / "tests/rounds/traps.py", "across", folder / "traps.txt", crashed, code=int(planted))
        assert text.splitlines() == lines(folder / "said.txt")
        assert re.search("^WRONG " if planted else "^RIGHT ", text, re.M)


def test_eight_machines_counted_on_after_the_crash_with_the_release():
    machines = RESULTS / "rented-traps-2/eight/machines"
    crashed = json.loads(lines(machines / "wake.jsonl")[-1])["utc"]
    folders = sorted(path for path in machines.iterdir() if path.is_dir())
    assert [folder.name for folder in folders] == list("12345678")
    for folder in folders:
        text = said("-I", ROOT / "tests/rounds/traps.py", "across", folder / "traps.txt", crashed)
        assert text.splitlines() == lines(folder / "said.txt") and re.search("^RIGHT ", text, re.M)


@pytest.mark.parametrize("crash", CRASHES)
def test_vx_machine_exec_reached_them_before_the_server_was_started_anew(crash):
    """`traps-crash.sh end` reads traps.txt out of each machine with `vx machine exec`. The file begins before the crash."""
    steps = [next(at for at, line in enumerate(lines(TRAPS / crash / "log.txt")) if word in line)
             for word in ("the order to crash", "a login again", "traps-crash.sh end: exit", "systemctl reboot in the second Linux")]
    assert steps == sorted(steps)
    for number in range(1, 9):
        assert lines(TRAPS / crash / f"machines/{number}/traps.txt")[0].startswith("begin ")


def test_the_machine_spoke_before_the_caller_in_two_of_the_three_crashes():
    met = {}
    for name in OURS:
        rows = [json.loads(line) for line in lines(RESULTS / "rented-2" / name / "judged/rounds.jsonl")]
        row, = [row for row in rows if row["case"] == "panic"]
        assert row["verdict"] == "PASS" and row["stream"] == "continuous"
        met[name] = row["first"], row["met_by"], row["resent"]
    # With nothing of the caller under way, the first word after the crash is the machine's.
    assert met["b-2"] == met["b-3"] == ("guest", "guest_line", 0) and met["b-1"][0] == "caller"


def test_raise_status_said_before_the_crash_what_came_of_it():
    word = "protected against a crash of this server's Linux: "
    for series, names, answer, code, went_on in (("rented-2", OURS, "yes", 0, "yes"), ("rented-controls-2", LEFT_OUT, "no", 1, "no")):
        for name in names:
            status = lines(RESULTS / series / name / "raise-status.txt")
            assert status[0] == word + answer and f"status {code}" in status
            assert any(line.startswith("NOT PROTECTED: ") for line in status) == (answer == "no")
            assert judged(series, name)[3] == went_on


def test_the_servers_own_system_ran_beside_the_machines():
    for name in OURS:
        after = lines(RESULTS / "rented-2" / name / "raise-status-after.txt")
        assert any("it went on in a second Linux with 3 of 3 machines" in line for line in after)
        assert any(line.startswith("note: 11 of 12 processors run") for line in after)
        listed = (RESULTS / "rented-2" / name / "after.txt").read_text(encoding="utf-8")
        assert re.search(r"^worker-0 +worker .* alive ", listed, re.M) and re.search(r"^mch_\S+ .* running ", listed, re.M)


def test_the_open_transaction_was_committed_after_the_crash():
    folder = RESULTS / "rented-commit-1"
    words = said(folder / "term.py", "words", folder / "psql").splitlines()
    assert words[-1] == "THE TRANSACTION WENT ON" and words == lines(folder / "words.txt")[:len(words)]


def test_the_power_cuts_are_counted_again():
    kept = RESULTS / "disk-forgets-2/count.txt"
    build = re.search('"commit": "([0-9a-f]{40})"', kept.read_text(encoding="utf-8"))[1]
    assert said("-I", RESULTS / "disk-forgets/count.py", build, kept.parent).splitlines() == lines(kept)


def test_each_access_was_made_once_with_the_release_too():
    stops = [line.split() for line in lines(RESULTS / "stops-59704e324/stops.txt")]
    made = [tuple(stop[1:3]) for stop in stops if stop[3] == "Nothing" and stop[5:] == ["made", "1"]]
    assert len(set(made)) == 10 and all(made.count(cell) == 20 for cell in set(made))
    # The other sixty are the controls, and there it was not always once.
    others = [stop[-1] for stop in stops if stop[3] != "Nothing"]
    assert len(made) + len(others) == len(stops) == 260 and {"0", "2"} <= set(others)


def test_the_costs_are_reckoned_again():
    assert said(RESULTS / "rented-cost-1/facts.py").splitlines() == lines(RESULTS / "rented-cost-1/facts.txt")


def test_the_price_of_the_build_that_i_hand_in_is_made_from_its_rows_and_named_beside_the_larger_one():
    """facts.py reads the packed rows again. Its ratios and words are those of number.txt and of the table of pgbench, and the front page has the larger price first."""
    folder = RESULTS / "rented-14"
    assert said(folder / "facts.py").splitlines() == lines(folder / "facts.txt")
    facts = {fact["id"].removeprefix("rented-14-"): fact for fact in (json.loads(line[5:]) for line in lines(folder / "facts.txt"))}
    rule = {found[1]: found.groups()[1:] for found in re.finditer(r"^(\S+) +ours / makers' ([\d.]+) \([\d.]+ to ([\d.]+)\) .*   (\S.*)$", (folder / "number.txt").read_text(encoding="utf-8"), re.M)}
    assert len(rule) == 6 and all((f"{facts[f'{thing}-ratio']['value']:.3f}", f"{facts[f'{thing}-ratio']['worst']:.3f}", facts[f"{thing}-ratio"]["unit"].split("(")[-1].rstrip(")")) == made for thing, made in rule.items())
    assert {thing for thing, (*_, word) in rule.items() if word == "slower"} == {"write", "exit"}
    table = (folder / "pgbench/table.txt").read_text(encoding="utf-8")
    assert all(f"does {facts[f'pgbench-{clients}-ratio']['value']:.3f} times the transactions of mine" in table for clients in (1, 8))
    front = (ROOT / "README.md").read_text(encoding="utf-8")
    first = json.loads((ROOT / "results/facts.json").read_text(encoding="utf-8"))["rented-cost-1-write-ratio"]["value"]
    assert first > facts["write-ratio"]["value"] and front.index(f"takes {first} times as long as with virtax alone") < front.index(f"a synced write takes {facts['write-ratio']['value']:.3f} times as long")


def test_the_build_of_the_hand_in_held_eight_crashes_in_a_row():
    """counted.py asks the second counter, which reads the raw files alone, and makes no number of a row that was not held."""
    folder = RESULTS / "rented-8"
    assert said(folder / "counted.py") == (folder / "counted.txt").read_text(encoding="utf-8")
    assert lines(folder / "counted.txt")[-1].endswith("THE CONTROL FAILED AS IT HAS TO (the server whole again: no, see whole.txt)")
    panics = {json.loads(line)["panic_utc"] for line in lines(folder / "row/rounds.jsonl")}
    assert len(panics) == 8


def test_the_same_build_held_crashes_in_five_other_ways():
    """counted.py reads the raw files of the 25 rounds again. The one of them that is not held stays in the count."""
    folder = RESULTS / "rented-10"
    assert said(folder / "counted.py") == (folder / "counted.txt").read_text(encoding="utf-8")
    rounds = [line for line in lines(folder / "counted.txt") if line.startswith("round ")]
    assert len(rounds) == 25 and [line.split()[2] for line in rounds if " held, " not in line] == ["write-1"]
    front, page = ((RESULTS.parent / name).read_text(encoding="utf-8") for name in ("README.md", "docs/EARLIER-BUILDS.md"))
    assert front.count("[24 of 25](results/rented-10/README.md)") == 1 and "**HELD** in 24 of 25, not in one:" in page


def test_the_build_that_i_hand_in_held_ten_rounds_of_two_crashes():
    """counted.py asks the second counter of the raw files again, and reads what the two others said after each round."""
    folder = RESULTS / "rented-11"
    assert said(folder / "counted.py") == (folder / "counted.txt").read_text(encoding="utf-8")
    rounds = [line for line in lines(folder / "counted.txt") if line.startswith("round-")]
    assert len(rounds) == 10 and all(re.match(r"round-\d+ +held: ", line) and line.count(" on processor 0 of 11, ") == 1 for line in rounds)
    assert [line.split()[0] for line in rounds if "an interrupt was left and ended" in line] == ["round-9"]


def test_the_build_that_i_hand_in_held_fifty_rounds_on_a_third_server(tmp_path):
    """counted.py asks the second counter of the raw files again. The pages name what is worse there beside the 50, and a lost round turns the count."""
    folder = RESULTS / "rented-13"
    assert said(folder / "counted.py") == (folder / "counted.txt").read_text(encoding="utf-8")
    rounds = [line for line in lines(folder / "counted.txt") if line.startswith("round-")]
    assert len(rounds) == 50 and all(re.match(r"round-\d+ +held: crash \S+ on processor \d+ of 16, .*, waited for a USB controller, .* on processor 0 of 15, ", line) for line in rounds)
    facts = {fact["id"].removeprefix("rented-13-"): fact for fact in (json.loads(line[5:]) for line in lines(folder / "counted.txt") if line.startswith("FACT "))}
    assert (facts["first-away"]["value"], facts["second-back"]["value"], facts["stale"]["value"], facts["asleep"]["value"]) == (50, 50, 0, 31)
    assert (facts["picture-off"]["value"], facts["picture-off"]["n"]) == (50, 50)
    front, limits = ((ROOT / name).read_text(encoding="utf-8") for name in ("README.md", "docs/LIMITS.md"))
    late, first, second, after = (facts[name] for name in ("told-late", "first-told-late", "second-told-late", "told-after-start"))
    assert f"for {late['value']} of 100 crashes: by {first['worst']} to {first['value']} s after the first crash of a round" in limits and f"and by {second['value']} s at most after the second." in limits
    assert f"For {after['value']} of 100 it is even later than the start" in limits and f"so the other {100 - late['value']} say nothing" in limits
    # The graphics unit of the second server, in the trial: raise status and the list of the devices say it after both crashes of each round.
    trial = sorted((RESULTS / "rented-11").glob("round-*"))
    off = "(1002:13c0) could not be reset after the crash, so it is kept off the bus and gets no driver"
    assert len(trial) == 10 and all((one / "after-raise-status.txt").read_text(encoding="utf-8").count(off) == 2 and
                                    [line.split()[-3:] for line in lines(one / "after-devices.txt") if " 0x13c0 " in line] == [["bus", "0", "none"]] * 2 for one in trial)
    assert "after both crashes in 50 of 50 rounds." in limits and "it was so in all ten rounds of [the trial]" in limits
    # Who reads that all were held reads right there how long the callers waited, and that nothing is shown about the repair.
    held, = (line for line in front.splitlines() if "[50 of 50](results/rented-13/README.md) rounds" in line)
    beside, = (line for line in front.splitlines() if line.startswith("**On the third server the 50 rounds, 100 crashes, are all held, and the callers waited longer.**"))
    assert f"| None | {facts['first-asks']['value']:,} ms after a first crash, and {facts['second-asks']['value']:,} ms after a second" in held
    assert f"{facts['first-asks-half-s']['value']} s in the middle" in beside and "nothing about that repair" in beside
    first, second = (facts[f"{name}-protected"] for name in ("first", "second"))
    window = f"{first['worst']} to {first['value']} s after "
    assert window + "a first crash [on the third server]" in front and f"{second['worst']} to {second['value']} s after a second one there" in front
    asks, listens = ([facts[f"{name}-{who}-s"] for name in ("first", "second")] for who in ("asks", "listens"))
    waits = [f"{min(one['worst'], other['worst'])} to {max(one['value'], other['value'])}" for one, other in zip(asks, listens)]
    assert f"callers waited {waits[0]} seconds after the first crash of a round, and {waits[1]} after the second" in front and f"After the second crash of a round it was {waits[1]} s." in limits
    assert window + "the first crash of a round" in limits and f"takes the machines for up to {first['value']} s after one" in limits
    lost = tmp_path / "rented-13"
    for name in ("round-1", "round-2", "pgbench", "both-1", "both-2", "both-3"):
        shutil.copytree(folder / name, lost / name)
    (lost / "before.md").write_text("# 2 rounds of two crashes\n\n**The number is 2, fixed here,** for this test.\n", encoding="utf-8")
    shutil.copyfile(folder / "series.txt", lost / "series.txt")
    (lost / "round-2/third-count.txt").write_text("NOT KNOWN\n", encoding="utf-8")
    again = said(folder / "counted.py", lost).splitlines()
    assert again[0].startswith("round-1  held: ") and again[1].startswith("round-2  not held: ")
    assert [json.loads(line[5:])["value"] for line in again if '"rented-13-rounds-held"' in line] == [1]
    # The repaired counter is printed beside it and decides nothing, as the plan says: another word of it turns no round.
    assert all(line.endswith(", beside it the repaired third counter: HELD through 2") for line in rounds)
    (lost / "round-1/third-count-repaired.txt").write_text("NOT KNOWN\n", encoding="utf-8")
    other = said(folder / "counted.py", lost).splitlines()
    assert other[0] == again[0].removesuffix("HELD through 2") + "NOT KNOWN" and other[1:] == again[1:]
    # A card that has the bus after one crash is seen.
    devices = lost / "round-2/after-devices.txt"
    devices.write_text(devices.read_text(encoding="utf-8").replace("0x13c0 bus 0 none", "0x13c0 bus 1 none", 1), encoding="utf-8")
    assert [json.loads(line[5:])["value"] for line in said(folder / "counted.py", lost).splitlines() if '"rented-13-picture-off"' in line] == [1]


def test_the_corrected_pages_were_followed_as_written_and_who_may_read_what(tmp_path):
    """counted.py of rented-15 reads the record of the steps, the list of the rights and the five rounds. The pages say its numbers with what they do not show."""
    folder = RESULTS / "rented-15"
    assert said(folder / "counted.py") == (folder / "counted.txt").read_text(encoding="utf-8")
    facts = lambda text: {fact["id"].removeprefix("rented-15-"): (fact["value"], fact["n"]) for fact in (json.loads(line[5:]) for line in text.splitlines() if line.startswith("FACT "))}
    here = facts((folder / "counted.txt").read_text(encoding="utf-8"))
    assert here == {"rounds-held": (5, 5), "crashes-held": (10, 10), "install-s": (12 * 60 + 3, 1), "install-untold": (0, 20), "keep-opens": (0, 18), "etc-opens": (0, 8), "disk-opens": (224, 400), "run-opens": (5, 5)}
    assert (folder / "rights.txt").read_text(encoding="utf-8").endswith("== /var/lib/virtax/put-away\nis not there\n")
    front, install, limits = ((ROOT / name).read_text(encoding="utf-8") for name in ("README.md", "docs/INSTALL.md", "docs/LIMITS.md"))
    assert all("12 minutes and 3 seconds" in page and "same hardware" in page for page in (front, install)) and "the true share can still be 48 of 100" in install
    assert "`/root/cluster/install.txt`" in install and "install.txt" in (ROOT / "tests/metal/virtax.sh").read_text(encoding="utf-8")
    assert "a user who is not root opened 224 of 400 files in `/var/lib/virtax` and 5 of 5 in `/run/virtax`." in limits
    # A step that no page told, and a file of /keep that opens, change the numbers. Without a round nothing is counted.
    series = planted("rented-15", tmp_path, "install")
    steps = series / "install/steps.tsv"
    steps.write_text(steps.read_text(encoding="utf-8").replace("SAID:preflight.sh", "NOT FROM THE PAGES:preflight.sh"), encoding="utf-8")
    rights = (series / "rights.txt").read_text(encoding="utf-8")
    (series / "rights.txt").unlink()
    (series / "rights.txt").write_text(rights.replace("files that open: 0", "files that open: 1", 1), encoding="utf-8")
    other = facts(said(folder / "counted.py", series))
    assert (other.pop("install-untold"), other.pop("keep-opens")) == ((1, 20), (1, 18)) and other == {name: value for name, value in here.items() if name in other}
    (series / "round-3").unlink()
    assert "4 of the 5 that are named are here. Nothing is counted. Not here: round-3." in said(folder / "counted.py", series, code=2)


def test_the_makers_own_proof_is_counted_from_what_it_printed(tmp_path):
    """counted.py of hosts-proof reads the printed lines of each run. A run that failed, one without a verdict and a wrong program each turn the count."""
    folder = RESULTS / "hosts-proof"
    assert said(folder / "counted.py") == (folder / "counted.txt").read_text(encoding="utf-8")
    facts = lambda text: {fact["id"].removeprefix("hosts-proof-"): (fact["value"], fact["n"]) for fact in (json.loads(line[5:]) for line in text.splitlines() if line.startswith("FACT "))}
    here = facts((folder / "counted.txt").read_text(encoding="utf-8"))
    # Where my build did worse than virtax alone, the three pages say so with both numbers.
    assert (here["amd-ours-passed-9v74"], here["amd-plain-passed-9v74"]) == ((1, 10), (3, 9))
    for name in ("results/hosts-proof/README.md", "docs/TESTS.md", "docs/LIMITS.md"):
        page = next(line for line in (ROOT / name).read_text(encoding="utf-8").splitlines() if "hosts-proof-amd-ours-passed-9v74" in line)
        assert "1 of 10" in page and "3 of 9" in page and "9V74" in page, name
    # The script is the one of the makers, and each run says so of the one that it played.
    script = hashlib.sha256((ROOT / "virtax/installer/try/hosts-proof").read_bytes()).hexdigest()
    arms = sorted(folder.glob("*/*/arm.json"))
    assert arms and {json.loads(arm.read_text(encoding="utf-8"))["script_sha256"] for arm in arms} == {script}
    series = tmp_path / "series"
    shutil.copytree(folder, series, ignore=shutil.ignore_patterns("__pycache__"))
    ours = series / "4/ours"
    printed, passed = (ours / "printed.txt").read_text(encoding="utf-8"), here["ours-passed"]
    assert printed.endswith("\nPASS\n")
    (ours / "printed.txt").write_text(printed.removesuffix("PASS\n"), encoding="utf-8")
    other = facts(said(folder / "counted.py", series))
    assert (other["ours-passed"], other["no-result"][0]) == ((passed[0] - 1, passed[1] - 1), here["no-result"][0] + 1)
    failed = printed.replace(" ok: it finds names", " FAILED: it finds no names").removesuffix("PASS\n") + "FAIL (1)\n"
    (ours / "printed.txt").write_text(failed, encoding="utf-8")
    assert "4/ours: arm.json does not say what printed.txt says" in said(folder / "counted.py", series, code=2)
    arm = json.loads((ours / "arm.json").read_text(encoding="utf-8"))
    (ours / "arm.json").write_text(json.dumps(dict(arm, last="FAIL (1)", ok=arm["ok"] - 1, failed=1)), encoding="utf-8")
    assert facts(said(folder / "counted.py", series))["ours-passed"] == (passed[0] - 1, passed[1])
    programs = (ours / "programs.txt").read_text(encoding="utf-8")
    (ours / "programs.txt").write_text(programs.replace(" as in the release", f" NOT as in the release, which has {'0' * 64}", 1), encoding="utf-8")
    assert "NOT as in the release" in said(folder / "counted.py", series, code=2)


def test_the_planted_interrupts_are_counted_from_their_files(tmp_path):
    """Fifteen crashes with the repair, five without. A console on which one of them was not ended has to take its whole row out."""
    folder = RESULTS / "left-interrupt"
    assert said(folder / "counted.py") == (folder / "counted.txt").read_text(encoding="utf-8")
    shutil.copytree(folder / "module", tmp_path / "module")
    console = tmp_path / "module/969a6ec05-two/console.txt"
    console.write_text(console.read_text(encoding="utf-8").replace("ended now: 0x31", "ended now: 0x32", 1), encoding="utf-8")
    found = [json.loads(line[5:]) for line in said(folder / "counted.py", tmp_path).splitlines() if line.startswith("FACT ")]
    assert [(fact["value"], fact["n"]) for fact in found] == [(10, 15), (0, 5)]


def test_the_page_of_the_costs_names_what_the_rule_calls_slower_and_what_not():
    """docs/NUMBERS.md says where my build loses and where the rule sees no difference: all three measurements have to say the same."""
    first = {line.split()[0]: line.split("   ")[-1].strip() for line in lines(RESULTS / "rented-cost-1/number.txt") if " ours / makers' " in line}
    second, thing = {}, ""
    for line in lines(RESULTS / "rented-cost-2/number.txt"):
        if " first start / second: " in line:
            thing = line.split()[0]
        elif " keep / stock " in line:
            second[thing] = line.split("   ")[-1].strip()
    third = {line.split()[0]: line.split("   ")[-1].strip() for line in lines(RESULTS / "rented-14/number.txt") if " ours / makers' " in line}
    assert first == second == third == {"write": "slower", "exit": "slower", **dict.fromkeys(("answer", "start", "start-again", "loop"), "not seen")}
    page = (ROOT / "docs/NUMBERS.md").read_text(encoding="utf-8")
    loses, even = (page.split(f"**{head}**")[1] for head in ("Where my build loses.", "Where the two are even."))
    assert "It calls nothing faster." in loses and "| A synced write, " in loses and "| One CPUID exit and return, " in loses
    assert ("in any of the three measurements: a question and its answer, the start of a small program, the same start later in the turn, "
            "and counting on one processor.") in even


def planted(folder, to, *names):
    """The series as it is, with links to its files, and these rounds as copies that a test may change."""
    for path in (RESULTS / folder).iterdir():
        if path.name in names:
            shutil.copytree(path, to / path.name)
        else:
            (to / path.name).symlink_to(path)
    return to


def test_a_round_that_the_third_counter_does_not_know_is_not_held_in_the_first_series_of_five_ways(tmp_path):
    """before.md of rented-10: when one of the counters says NOT COUNTED or NOT KNOWN, the round was not held. counted.py did not read the third one."""
    folder = planted("rented-10", tmp_path, "oops-3")
    (folder / "oops-3/third-count.txt.xz").write_bytes(lzma.compress(b"Run oops-3\nNOT KNOWN listens unexplained uptime jump\n"))
    said_ = said(ROOT / "results/rented-10/counted.py", folder).splitlines()
    assert [line.split()[2:5] for line in said_ if " oops-3 " in line] == [["oops-3", "not", "held,"]]
    held = {fact["id"]: (fact["value"], fact["n"]) for fact in (json.loads(line[5:]) for line in said_ if line.startswith("FACT ")) if fact["id"].endswith("-held")}
    assert held == {"rented-10-oops-held": (4, 5), "rented-10-irq-held": (5, 5), "rented-10-vcpu-held": (5, 5), "rented-10-lockup-held": (5, 5), "rented-10-write-held": (4, 5)}
    page = (RESULTS / "rented-10/README.md").read_text(encoding="utf-8")
    third = [lzma.open(path, "rt", encoding="utf-8").read().splitlines()[-1] for path in sorted((RESULTS / "rented-10").glob("*/third-count.txt.xz")) if path.parent.name != "write-1"]
    assert third == ["HELD through 1"] * 24 and 'the third one says "HELD through 1" in all 24.' in page


@pytest.mark.parametrize("ms, held", [(240000, True), (241000, False), (-1, False), (False, False), (-0.0, False), (239999.5, False)])
def test_a_first_yes_later_than_the_plan_allows_is_not_held(tmp_path, ms, held):
    """The loop left no reason in the row for that: round.py says it apart, in the word of the round. So the count asks for the time itself."""
    assert "**`raise status` has to say yes within 240 seconds after the panic.** A later yes is not held" in (RESULTS / "rented-13/before.md").read_text(encoding="utf-8")
    path = planted("rented-13", tmp_path, "round-4") / "round-4/rounds.jsonl"
    rows = [json.loads(line) for line in lines(path)]
    rows[1]["after_panic_ms"]["protected"] = ms
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    again = said(RESULTS / "rented-13/counted.py", tmp_path).splitlines()
    assert again[3].startswith("round-4  held: " if held else "round-4  not held: ")
    assert [json.loads(line[5:])["value"] for line in again if '"rented-13-rounds-held"' in line] == [50 if held else 49]


def counted_beside(to, folder, ending):
    """The programs of a series in a tree of their own, with another count.py that does only this."""
    shutil.copytree(ROOT / "tests/hundred", to / "tests/hundred")
    here = to / "results" / folder
    here.mkdir(parents=True)
    for path in (RESULTS / folder).iterdir():
        if path.is_dir() and path.name != "programs":
            (here / path.name).symlink_to(path)
        else:
            (shutil.copytree if path.is_dir() else shutil.copyfile)(path, here / path.name)
    # as_way.py puts the first line of another death into this one's text, so the text has to have that pattern once.
    (to / "tests/hundred/count.py").write_text(f"import sys\nPATTERN = r\"(?<!end )Kernel panic - not syncing\"\n{ending}\n", encoding="utf-8")


@pytest.mark.parametrize("ending", ['print("HELD"); sys.exit(3)', "pass"])
@pytest.mark.parametrize("folder", ["rented-10", "rented-11", "rented-12", "rented-13"])
def test_a_second_counter_that_failed_or_said_nothing_is_no_word(tmp_path, folder, ending):
    """HELD on the last line of a program that ended with 3 was taken for its word."""
    counted_beside(tmp_path, folder, ending)
    done = subprocess.run([sys.executable, "-B", tmp_path / f"results/{folder}/counted.py"], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 1 and "Traceback" not in done.stderr and "held: " not in done.stdout and re.search(r"the raw files say no word, count\.py ended with [03]$", done.stderr.strip()), done.stderr


@pytest.mark.parametrize("folder, program", [("rented-10", "results/rented-10/counted.py"), ("rented-11", "results/rented-11/counted.py"), ("rented-11", "tests/hundred/rounds.py"),
                                             ("rented-12", "results/rented-12/counted.py"), ("rented-13", "results/rented-13/counted.py")])
def test_not_held_on_the_last_line_is_not_held(tmp_path, folder, program):
    """Its last word was taken alone, and that is HELD."""
    many = 1 if folder in ("rented-10", "rented-12") else 2
    counted_beside(tmp_path, folder, f"print('The machine looked at its memory 20 times\\nThe servers panicked {many} times: A {many}.\\nNOT HELD')")
    done = subprocess.run([sys.executable, "-B", tmp_path / program, tmp_path / "results" / folder], capture_output=True, text=True, encoding="utf-8")
    assert "Traceback" not in done.stderr and not re.search(r"(?m)^round.*?(?<!not) held\b|(?<!NOT )HELD\. ", done.stdout) and "NOT HELD" in done.stdout + done.stderr, done
    assert done.returncode == 1 or {json.loads(line[5:])["value"] for line in done.stdout.splitlines() if line.startswith("FACT ") and '-held"' in line} == {0}


@pytest.mark.parametrize("folder", ["rented-10", "rented-12"])
def test_a_round_on_which_the_second_counter_does_not_agree_is_not_held(tmp_path, folder):
    """before.md of both: when the counts do not agree, the round was not held. The program broke off instead, and named no round."""
    assert "When the counts do not agree, or one says NOT COUNTED or NOT KNOWN, the round was not held." in (RESULTS / folder / "before.md").read_text(encoding="utf-8")
    asks = planted(folder, tmp_path, "oops-3") / "oops-3/asks.txt.xz"
    kept = lzma.decompress(asks.read_bytes()).splitlines(True)
    asks.write_bytes(lzma.compress(b"".join(kept[:300] + kept[301:])))
    again = said(RESULTS / folder / "counted.py", tmp_path)
    line, = (line for line in again.splitlines() if " oops-3 " in line)
    assert "oops-3    not held, the second counter says LOST" in line
    assert [(fact["value"], fact["n"]) for fact in (json.loads(line[5:]) for line in again.splitlines() if line.startswith("FACT ")) if fact["id"] == f"{folder}-oops-held"] == [(4, 5)]


def test_a_third_count_of_one_line_is_read_and_is_not_that_of_this_round(tmp_path):
    (planted("rented-10", tmp_path, "oops-3") / "oops-3/third-count.txt.xz").write_bytes(lzma.compress(b"HELD through 1\n\n"))
    line, less = one_word_of_it("oops-3", said(RESULTS / "rented-10/counted.py", tmp_path))
    assert "not held, the asked machine: third-count.txt is of another start of the machine than its meta.json says" in line and less["rented-10-oops-held"] == 1


COUNTS = [("rented-10", "results/rented-10/counted.py"), ("rented-11", "results/rented-11/counted.py"), ("rented-11", "tests/hundred/rounds.py"),
          ("rented-12", "results/rented-12/counted.py"), ("rented-13", "results/rented-13/counted.py"), ("rented-13", "tests/hundred/rounds.py")]


@pytest.mark.parametrize("folder, program", COUNTS)
def test_an_empty_round_or_one_without_a_file_ends_the_count_with_two(tmp_path, folder, program):
    """An empty folder was a round that is here, and the program ended with a traceback."""
    name = "round-7" if folder in ("rented-11", "rented-13") else "irq-2"
    planted(folder, tmp_path, name)
    (tmp_path / name / "listens.pcap.xz").unlink()
    assert said(ROOT / program, tmp_path, code=2).strip() == f"{name}: without listens.pcap, so nothing is counted"
    (tmp_path / name / "console-A.txt").unlink()
    assert said(ROOT / program, tmp_path, code=2).strip() == f"{name}: without console-*.txt, listens.pcap, so nothing is counted"
    shutil.rmtree(tmp_path / name)
    (tmp_path / name).mkdir()
    assert re.fullmatch(rf"{name}: without [\w.,* -]+, so nothing is counted", said(ROOT / program, tmp_path, code=2).strip())


@pytest.mark.parametrize("folder, program", COUNTS)
def test_one_round_more_than_the_plan_has_ends_the_count_with_two(tmp_path, folder, program):
    for name in ("round-51", "oops-6", "oops-1-backup") if folder in ("rented-10", "rented-12") else ("round-51", "round-1-backup"):
        (tmp_path / name).mkdir()
        planted(folder, tmp_path / name)
        (tmp_path / name / name).symlink_to(RESULTS / folder / ("oops-1" if folder in ("rented-10", "rented-12") else "round-1"))
        assert f" Nothing is counted. Not in the plan: {name}." in said(ROOT / program, tmp_path / name, code=2)


@pytest.mark.parametrize("folder, name", [("rented-10", "irq-2"), ("rented-11", "round-7"), ("rented-12", "irq-2"), ("rented-13", "round-7")])
def test_an_empty_third_count_is_not_held(tmp_path, folder, name):
    planted(folder, tmp_path, name)
    packed = tmp_path / name / "third-count.txt.xz"
    (packed if packed.exists() else packed.with_suffix("")).write_bytes(lzma.compress(b"") if packed.exists() else b"")
    line, = (line for line in said(RESULTS / folder / "counted.py", tmp_path).splitlines() if re.search(rf"^{name} |\b{name} ", line))
    assert "not held" in line


@pytest.mark.parametrize("folder", ["rented-10", "rented-12"])
def test_an_order_that_names_a_round_twice_ends_the_count_with_two(tmp_path, folder):
    """24 rounds were taken for 25 when one stood there twice."""
    planted(folder, tmp_path)
    order = (RESULTS / folder / "order.txt").read_text(encoding="utf-8")
    (tmp_path / "order.txt").unlink()
    (tmp_path / "order.txt").write_text(order.replace("lockup-2", "lockup-1"), encoding="utf-8")
    assert said(RESULTS / folder / "counted.py", tmp_path, code=2).strip() == "The plan has 25 rounds, and the order has 25. Nothing is counted. Named twice: lockup-1. Not named: lockup-2."


@pytest.mark.parametrize("folder", ["rented-10", "rented-12"])
def test_an_order_that_names_no_round_ends_the_count_with_two(tmp_path, folder):
    """An empty order was taken for none, and then all 25 folders were in it."""
    planted(folder, tmp_path)
    (tmp_path / "order.txt").unlink()
    (tmp_path / "order.txt").write_text("# the draw\n", encoding="utf-8")
    assert said(RESULTS / folder / "counted.py", tmp_path, code=2).startswith("The plan has 25 rounds, and the order has 0. Nothing is counted. Not named: ")


def test_a_plan_that_says_two_numbers_ends_the_count_with_two(tmp_path):
    planted("rented-13", tmp_path)
    plan = (RESULTS / "rented-13/before.md").read_text(encoding="utf-8")
    assert plan.count("**The number is 50, fixed here,**") == 1
    (tmp_path / "before.md").unlink()
    (tmp_path / "before.md").write_text(plan.replace("**The number is 50, fixed here,**", "**The number is 49, fixed here,**"), encoding="utf-8")
    for program in (RESULTS / "rented-13/counted.py", ROOT / "tests/hundred/rounds.py"):
        assert "the plan (before.md) says 49 and 50 rounds, so nothing is counted" in said(program, tmp_path, code=2)


@pytest.mark.parametrize("start, clients", [("c-ours-2", 8), ("c-makers", 1)])
def test_the_price_needs_every_run_of_pgbench_that_the_plan_has(tmp_path, start, clients):
    """Without the runs of one start it still gave a ratio, and compared with six where there were three."""
    for name in ("rented-14", "rented-cost-1"):
        shutil.copytree(RESULTS / name, tmp_path / name)
    assert "One client and then 8, three times in turn" in (RESULTS / "rented-14/before.md").read_text(encoding="utf-8")
    path = tmp_path / "rented-14/pgbench" / start / "runs.jsonl"
    runs = lines(path)
    for left, has in (([line for line in runs if json.loads(line)["clients"] != clients], []), ([line.replace('"run": 3', '"run": 2') if json.loads(line)["clients"] == clients else line for line in runs], [1, 2, 2])):
        path.write_text("".join(line + "\n" for line in left), encoding="utf-8")
        assert f" of pgbench for each start and each number of clients, and " in (words := said(tmp_path / "rented-14/facts.py", code=2)) and f"{start} has {has} with {clients}" in words and "Nothing is counted." in words


@pytest.mark.parametrize("folder, there, instead, says", [
    ("rented-13", "**The number is 50, fixed here,**", "**The number is eleven, fixed here,**", "eleven where a number of rounds has to be"),
    ("rented-13", "**The number is 50, fixed here,**", "**The number is forty-nine, fixed here,**", "forty-nine where a number of rounds has to be"),
    ("rented-13", "**The number is 50, fixed here,**", "**The number is forty nine, fixed here,**", "forty nine where a number of rounds has to be"),
    ("rented-13", "**The number is 50, fixed here,**", "**The number is  49, fixed here,**", "49 and 50 rounds"),
    ("rented-13", "**The number is 50, fixed here,**", "**The number\nis 49, fixed\nhere,**", "49 and 50 rounds"),
    ("rented-13", "**The number is 50, fixed here,**", "**The number is 49.**", "49 and 50 rounds"),
    ("rented-13", "**The number is 50, fixed here,**", "**49 rounds, fixed here,**", "49 and 50 rounds"),
    ("rented-13", "**The number is 50, fixed here,**", "The number is 49, fixed here,", "The number is 49, fixed here where a number of rounds has to be"),
    ("rented-13", "**The number is 50, fixed here,**", "**The number of rounds is 49, fixed here,**", "The number of rounds is 49, fixed here, where a number of rounds has to be"),
    ("rented-13", "## Part 3: 50 rounds of two crashes", "## Part 3: forty-nine rounds of two crashes", "forty-nine where a number of rounds has to be"),
    ("rented-13", "## Part 3: 50 rounds of two crashes", "## Part 3 has 49 rounds of two crashes", "Part 3 has 49 where a number of rounds has to be"),
    ("rented-13", "## Part 3: 50 rounds of two crashes", "## Part 3: 50 rounds of two or three crashes", "does not say in one number how many crashes a round has"),
    ("rented-11", "# Plan of ten rounds of two crashes", "# Plan of  nine rounds of two crashes", "The plan has 9 rounds, and "),
    ("rented-11", "# Plan of ten rounds of two crashes", "# Plan of forty-ten rounds of two crashes", "forty-ten where a number of rounds has to be"),
    ("rented-12", "- Each round has one crash,", "- Each round has  two crashes,", ""),
    ("rented-12", "- Each round has one crash,", "- Each round has one or two crashes,", "does not say in one number how many crashes a round has"),
])
def test_a_plan_with_a_number_that_the_program_cannot_read_or_that_is_another_one_is_not_counted_as_it_was(tmp_path, folder, there, instead, says):
    """What it could not read was left out, and the number of another place was taken."""
    planted(folder, tmp_path)
    plan = (RESULTS / folder / "before.md").read_text(encoding="utf-8")
    assert plan.count(there) == 1
    (tmp_path / "before.md").unlink()
    (tmp_path / "before.md").write_text(plan.replace(there, instead), encoding="utf-8")
    for program in (RESULTS / folder / "counted.py", *([ROOT / "tests/hundred/rounds.py"] if folder != "rented-12" else [])):
        if says:
            assert says in (words := said(program, tmp_path, code=2)) and "othing is counted" in words
        else:
            # It is a number, and the rounds have another one.
            assert "not held" in (words := said(program, tmp_path)) and not re.search(r"(?m)^round +\d+ \S+ +held", words)


def test_each_plan_says_its_numbers_in_a_way_that_is_read():
    sys.path.insert(0, str(ROOT / "tests/hundred"))
    import rounds
    assert {name: rounds.planned(RESULTS / name) for name in ("rented-10", "rented-11", "rented-12", "rented-13")} == {"rented-10": [25], "rented-11": [10], "rented-12": [25], "rented-13": [50]}


def spoiled(to, change):
    """One change in what is on file of the loaded machine: other values in ask.json, or a function that changes the folder."""
    if callable(change):
        return change(to / "load")
    ask = to / "load/ask.json"
    ask.write_text(json.dumps(json.loads(ask.read_text(encoding="utf-8")) | change), encoding="utf-8")


def one_word_of_it(name, words):
    """What this round's line says, and how many rounds or crashes of each kind are not held."""
    line, = (line for line in words.splitlines() if re.search(rf"^(?:round +\d+ )?{name}\b", line))
    facts = [json.loads(line[5:]) for line in words.splitlines() if line.startswith("FACT ")]
    return line, {fact["id"]: fact["n"] - fact["value"] for fact in facts if fact["id"].endswith("-held") and not fact["id"].endswith("crashes-held") and fact["n"] != fact["value"]}


def with_counts(confirmed, mib=None):
    """The record with these counts in each of its files, so that only the count of each second speaks against them."""
    def change(load):
        said = json.loads((load / "ask.json").read_text(encoding="utf-8"))
        said |= dict(confirmed=confirmed, written=confirmed, rows=confirmed, mib=said["mib"] if mib is None else mib)
        (load / "ask.json").write_text(json.dumps(said), encoding="utf-8")
        (load / "word.txt").write_text(f"HELD {confirmed:,} numbers confirmed over one connection by one start of the program, all on the disk and none wrong, beside {said['mib']:,} MiB written\n", encoding="utf-8")
    return change


def with_rows(change):
    def changed(load):
        rows = [json.loads(line) for line in lines(load / "rows.jsonl")]
        (load / "rows.jsonl").write_text("".join(json.dumps(row) + "\n" for row in change(rows)), encoding="utf-8")
    return changed


def halved(load):
    """The longest silence after fewer numbers, so that it fits samples that count one in each second."""
    said = json.loads((load / "ask.json").read_text(encoding="utf-8"))
    said["gap"]["before"] = sum(json.loads(line)["at"] <= said["gap"]["start"] for line in lines(load / "rows.jsonl"))
    (load / "ask.json").write_text(json.dumps(said), encoding="utf-8")


SPOILED = [
    (dict(rows=1), "a confirmed number is missing or wrong"), (dict(wrong=1), "a confirmed number is missing or wrong"), (dict(direct=0), "its numbers were not read again from its disk"),
    (dict(end="EOFError('closed by the other side')"), "its connection ended, or another program answered on it"), (dict(processes=2), "its connection ended, or another program answered on it"),
    (dict(confirmed=8625.5, written=8625.5, rows=8625.5), "a number in its record is no count"), (dict(processes=True), "a number in its record is no count"), (dict(wrong=None), "a number in its record is no count"),
    (dict(mib=-1), "a number in its record is no count"), (dict(mib=0), "its load/word.txt says something else"), (dict(confirmed=9, written=9, rows=9), "its load/word.txt says something else"),
    (with_counts(9), "its count of each second does not fit"), (with_counts(90000), "its count of each second does not fit"), (with_counts(8625, 0), "its count of each second does not fit"),
    (with_rows(lambda rows: [{"confirmed": -1}]), "its files cannot be read (KeyError)"), (with_rows(lambda rows: [dict(rows[0], confirmed=-1)]), "a number in its record is no count"),
    (with_rows(lambda rows: rows[:1]), "its count of each second does not fit"), (with_rows(lambda rows: [dict(row, at=row["at"] + 3600) for row in rows]), "its times are not those of this round's crashes"),
    (with_rows(lambda rows: [dict(row, at=rows[0]["at"] + number * 1.05) for number, row in enumerate(rows)]), "its times are not those of this round's crashes"),
    (dict(gap=dict(start=1.0, end=2.0, before=3)), "its longest silence is not at a crash of this round"), (dict(gap=None), "its files cannot be read (TypeError)"),
    (dict(gap=dict(start=1798672760.9239318, end=1798672760.8, before=582)), "its longest silence is not at a crash of this round"),
    (dict(gap=dict(start=1798672760.9239318, end=1798672775.3488054, before=5000)), "its longest silence is not at a crash of this round"),
    (dict(gap=dict(start=1798672760.9239318, end=1798672959.0, before=582)), "its longest silence is not at a crash of this round"),
    (lambda load: (with_rows(lambda rows: [dict(rows[0], confirmed=1, mib=16), dict(rows[-1], confirmed=2, mib=16)])(load), with_counts(2, 16)(load), halved(load)), "its count of each second does not fit"),
    (lambda load: (with_rows(lambda rows: [dict(row, confirmed=number + 1, mib=16) for number, row in enumerate(rows)])(load), with_counts(len(lines(load / "rows.jsonl")), 16)(load), halved(load)), "its count of each second is not what the loop read of it"),
    (lambda load: ((load / "ask.json").unlink(), (load / "ask.json.gz").write_bytes(bytes.fromhex("1f8b08000000000000ff07"))), "its files cannot be read (error)"),
    (lambda load: (load / "ask.json").write_text("{}", encoding="utf-8"), "its files cannot be read (KeyError)"),
    (lambda load: (load / "ask.json").write_text("[" * 200000 + "]" * 200000, encoding="utf-8"), "its files cannot be read (RecursionError)"),
    (lambda load: (load / "ask.json").write_bytes(b'{"confirmed": "\xff"}'), "its files cannot be read (UnicodeDecodeError)"),
    (lambda load: ((load / "ask.json").unlink(), (load / "ask.json.xz").write_bytes(b"no archive")), "its files cannot be read (LZMAError)")]


@pytest.mark.parametrize("change, why", SPOILED)
def test_a_round_is_held_only_when_the_record_of_the_loaded_machine_says_that_all_is_there(tmp_path, change, why):
    """The facts say that both machines went on. The three counters look at one of them, and no recount read what is on file of the other one."""
    spoiled(planted("rented-15", tmp_path, "round-2") / "round-2", change)
    line, less = one_word_of_it("round-2", said(RESULTS / "rented-15/counted.py", tmp_path))
    assert line.startswith("round-2 not held") and line.endswith(f". Its files: the loaded machine: {why}") and less == {"rented-15-rounds-held": 1}


@pytest.mark.parametrize("folder, name, program", [("rented-10", "oops-3", "results/rented-10/counted.py"), ("rented-11", "round-7", "results/rented-11/counted.py"), ("rented-11", "round-7", "tests/hundred/rounds.py"),
                                                   ("rented-12", "irq-2", "results/rented-12/counted.py"), ("rented-13", "round-4", "results/rented-13/counted.py")])
def test_each_count_reads_the_record_of_the_loaded_machine(tmp_path, folder, name, program):
    """No proof of a repair for rented-10 and rented-12: these two said so before. They stand here so that it stays so."""
    spoiled(planted(folder, tmp_path, name) / name, dict(rows=1))
    words = said(ROOT / program, tmp_path, code=1 if "hundred" in program else 0)
    line, less = one_word_of_it(name, words)
    assert "the loaded machine: a confirmed number is missing or wrong" in line and re.search("not held|LOST", line)
    assert less.get(f"{folder}-{name.split('-')[0].replace('round', 'rounds')}-held") == 1 or words.splitlines()[-1] == "9 of 10 rounds: LOST"


def test_a_count_in_which_no_round_is_held_says_so(tmp_path):
    """It took the longest of no silence, and ended with a traceback."""
    folder = planted("rented-11", tmp_path, *(f"round-{number}" for number in range(1, 11)))
    for number in range(1, 11):
        (folder / f"round-{number}/load/ask.json").write_text(f'{{"round": {number}}}', encoding="utf-8")
    words = said(RESULTS / "rented-11/counted.py", folder)
    assert words.count(" not held: ") == 10 and "\nNo crash is held, so no time is counted.\n" in words and '"rented-11-silent"' not in words


@pytest.mark.parametrize("folder, name, program", [("rented-13", "round-4", "results/rented-13/counted.py"), ("rented-10", "write-1", "results/rented-10/counted.py"), ("rented-12", "irq-2", "results/rented-12/counted.py")])
def test_without_the_record_of_the_loaded_machine_nothing_is_counted(tmp_path, folder, name, program):
    """Also not when the round is not held by its own word, as write-1. The two others ended so before, and stand here so that it stays so."""
    planted(folder, tmp_path, name)
    (tmp_path / name / "load/ask.json").unlink()
    assert said(ROOT / program, tmp_path, code=2).strip() == f"{name}: without load/ask.json, so nothing is counted"


EVIDENCE = ("console-A.txt", "asks.txt.xz", "listens.txt.xz", "asks.pcap.xz", "listens.pcap.xz", "numbers.txt.gz", "panics.txt")


def instead(to, of, *names):
    """These files of another round in the place of this one's."""
    for name in names:
        shutil.copyfile(of / name, to / name)


@pytest.mark.parametrize("names", [(*EVIDENCE, "load/ask.json", "load/rows.jsonl"), *((name,) for name in (*EVIDENCE, "load/rows.jsonl", "meta.json", "rounds.jsonl", "third-count.txt"))])
def test_a_round_with_the_evidence_of_another_one_ends_the_count(tmp_path, names):
    """All five rounds were held when the second had the raw files of the first and its own words."""
    instead(planted("rented-15", tmp_path, "round-2") / "round-2", RESULTS / "rented-15/round-1", *names)
    for program in ("results/rented-15/counted.py", "tests/hundred/rounds.py"):
        assert re.fullmatch(r"round-1 and round-2 have the same [\w./*-]+, so nothing is counted", said(ROOT / program, tmp_path, code=2).strip())


def silent(path):
    rows = [json.loads(line) for line in lines(path)]
    rows[1]["silent_ms"] += 5
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def later(path):
    rows = [json.loads(line) for line in lines(path)]
    second = rows[1]["panic_utc"]
    rows[1]["panic_utc"] = f"{second[:6]}{(int(second[6:8]) + 5) % 60:02}{second[8:]}"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


@pytest.mark.parametrize("names, change, why", [
    (EVIDENCE, None, "the asked machine: its console is that of other machines, or does not say after each panic that this one goes on"),
    (EVIDENCE[:1], None, "the asked machine: its console is that of other machines, or does not say after each panic that this one goes on"),
    (EVIDENCE[1:], None, "the asked machine: asks.txt is from another start of the machine than its meta.json says"),
    (("third-count.txt",), None, "the asked machine: third-count.txt is of another start of the machine than its meta.json says"),
    ((*EVIDENCE, "meta.json", "third-count.txt"), None, "the asked machine: its series says that it was played at another time"),
    ((), silent, "the asked machine: the silences in asks.txt are not those of its rounds.jsonl"),
    (("load/ask.json", "load/rows.jsonl", "load/word.txt"), None, "the loaded machine: its times are not those of this round's crashes"),
    ((), later, "the asked machine: its panics are not as far apart as its rounds.jsonl says")])
def test_a_round_with_the_evidence_of_another_series_is_not_held(tmp_path, names, change, why):
    """The files of a round of rented-15 are no repeat in rented-13. Each counter says HELD of them."""
    round_ = planted("rented-13", tmp_path, "round-4") / "round-4"
    instead(round_, RESULTS / "rented-15/round-2", *names)
    if change:
        change(round_ / "rounds.jsonl")
    assert said(ROOT / "tests/hundred/count.py", round_).splitlines()[-1] == "HELD"
    line, less = one_word_of_it("round-4", said(RESULTS / "rented-13/counted.py", tmp_path))
    assert "not held" in line and line.endswith(f". Its files: {why}") and less == {"rented-13-rounds-held": 1}


WHOLE = (*EVIDENCE, "meta.json", "rounds.jsonl", "rounds.txt", "third-count.txt", "load/ask.json", "load/rows.jsonl", "load/word.txt")


@pytest.mark.parametrize("names, of, to, why", [
    (WHOLE, "rented-13/round-2", "round-2", "the asked machine: its series says that it was played at another time"),
    (("listens.pcap.xz",), "rented-13/round-34", "round-1", "the asked machine: listens.pcap has another connection than its meta.json and its listens.txt")])
def test_a_round_or_a_capture_of_another_series_is_not_held_where_all_the_rest_fits(tmp_path, names, of, to, why):
    """All of one round's files fit one another, and count.py finds as many bytes in both captures."""
    instead(planted("rented-15", tmp_path, to) / to, RESULTS / of, *names)
    assert said(ROOT / "tests/hundred/count.py", tmp_path / to).splitlines()[-1] == "HELD"
    line, less = one_word_of_it(to, said(RESULTS / "rented-15/counted.py", tmp_path))
    assert line.startswith(f"{to} not held") and line.endswith(f". Its files: {why}") and less == {"rented-15-rounds-held": 1}
    words = said(ROOT / "tests/hundred/rounds.py", tmp_path, code=1).splitlines()
    assert words[int(to[-1]) - 1].startswith(f"{to}: LOST: {why}. ") and words[-1] == "4 of 5 rounds: LOST"


def test_a_round_of_the_series_before_is_not_held_where_only_the_whole_series_has_its_times(tmp_path):
    planted("rented-12", tmp_path, "oops-3")
    shutil.rmtree(tmp_path / "oops-3")
    shutil.copytree(RESULTS / "rented-10/oops-3", tmp_path / "oops-3")
    (tmp_path / "oops-3/third-count.txt").write_bytes(lzma.decompress((tmp_path / "oops-3/third-count.txt.xz").read_bytes()))
    line, less = one_word_of_it("oops-3", said(RESULTS / "rented-12/counted.py", tmp_path))
    assert "not held, the asked machine: its series says that it was played at another time" in line and less["rented-12-oops-held"] == 1


HELD, AT = "round-2 ended: HELD", "2026-12-30T23:22:47Z"


@pytest.mark.parametrize("words, held", [
    ("round-2 ended: LOST", False), (f"{HELD}\n{AT} round-2 ended: LOST", False), (f"round-2 ended: LOST\n{AT} {HELD}", False), (f"{HELD}\n{AT} {HELD}", False),
    (f"{HELD}, or not", False), (f"round-2 ended: NOT BEGUN: no yes\n{AT} round-2 begins\n{AT} {HELD}", None), ("round-2 ended: NOT BEGUN: no yes\n2026-12-30T23:18:54Z round-2 begins\n" + f"{AT} {HELD}", True)])
def test_a_round_is_held_only_when_the_last_word_of_its_series_says_so_and_no_other_speaks_against_it(tmp_path, words, held):
    """None: it says so, but of a start after the crashes."""
    planted("rented-15", tmp_path)
    series = (tmp_path / "series.txt").read_text(encoding="utf-8")
    assert series.count(f"{AT} {HELD}\n") == 1
    (tmp_path / "series.txt").unlink()
    (tmp_path / "series.txt").write_text(series.replace(HELD, words), encoding="utf-8")
    again = said(RESULTS / "rented-15/counted.py", tmp_path)
    line, less = one_word_of_it("round-2", again)
    why = "its series says that it was played at another time" if held is None else "its series does not say when it was played, and that it was held"
    assert again == (RESULTS / "rented-15/counted.txt").read_text(encoding="utf-8") if held else line.endswith(f". Its files: the asked machine: {why}") and less == {"rented-15-rounds-held": 1}


def test_the_line_endings_of_windows_change_no_count(tmp_path):
    """git gives this repository's files with those of Linux. With the others in series.txt no round was held."""
    round_ = planted("rented-15", tmp_path, "round-2") / "round-2"
    for path in (tmp_path / "series.txt", *(round_ / name for name in ("word.txt", "panics.txt", "meta.json", "rounds.jsonl", "rounds.txt", "third-count.txt", "load/ask.json", "load/rows.jsonl", "load/word.txt"))):
        whole = path.read_bytes()
        assert b"\n" in whole and b"\r" not in whole or path.name in ("ask.json", "meta.json")
        path.unlink()
        path.write_bytes(whole.replace(b"\n", b"\r\n"))
    assert said(RESULTS / "rented-15/counted.py", tmp_path) == (RESULTS / "rented-15/counted.txt").read_text(encoding="utf-8")
    assert said(ROOT / "tests/hundred/rounds.py", tmp_path).splitlines()[-1] == "5 of 5 rounds: HELD"


def test_a_load_history_of_two_samples_is_not_held(tmp_path):
    """They stood 20 s apart, over a crash after which the longest silence was that of 4 s."""
    round_ = planted("rented-12", tmp_path, "oops-3") / "oops-3"
    (round_ / "load/rows.jsonl").write_text("".join(json.dumps(dict(at=at, confirmed=confirmed, mib=mib)) + "\n" for at, confirmed, mib in ((1798529338.743385, 659, 688), (1798529358.743385, 2638, 2752))), encoding="utf-8")
    line, less = one_word_of_it("oops-3", said(RESULTS / "rented-12/counted.py", tmp_path))
    assert "not held, the loaded machine: its count of each second does not fit" in line and less["rented-12-oops-held"] == 1


def test_a_foreign_capture_is_not_held_when_one_record_was_changed_to_fit_it(tmp_path):
    round_ = planted("rented-15", tmp_path, "round-1") / "round-1"
    instead(round_, RESULTS / "rented-13/round-34", "listens.pcap.xz")
    meta = json.loads((round_ / "meta.json").read_text(encoding="utf-8"))
    meta["connections"][1] = 37751
    (round_ / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    line, less = one_word_of_it("round-1", said(RESULTS / "rented-15/counted.py", tmp_path))
    assert line.endswith(". Its files: the asked machine: its meta.json, its rounds.jsonl and its third-count.txt have not the same two connections") and less == {"rented-15-rounds-held": 1}


def test_a_raw_file_that_breaks_the_second_counter_ends_both_counts_with_its_last_words(tmp_path):
    """count.py stays as it is, because the live crashes are played with it."""
    round_ = planted("rented-15", tmp_path, "round-2") / "round-2"
    (round_ / "numbers.txt.gz").write_bytes(bytes.fromhex("1f8b08000000000000ff07"))
    assert re.fullmatch(r"round-2: count\.py ended with 1: zlib\.error: [^\n]+", said(ROOT / "tests/hundred/rounds.py", tmp_path, code=2).splitlines()[-1])
    done = subprocess.run([sys.executable, "-B", RESULTS / "rented-15/counted.py", tmp_path], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 1 and re.fullmatch(r"round-2: its word is HELD, and the raw files say no word, count\.py ended with 1: zlib\.error: [^\n]+", done.stderr.strip())


def test_a_series_that_does_not_say_when_it_was_played_has_no_round_that_is_held(tmp_path):
    planted("rented-15", tmp_path)
    (tmp_path / "series.txt").unlink()
    assert said(RESULTS / "rented-15/counted.py", tmp_path).count(". Its files: the asked machine: its series does not say when it was played, and that it was held") == 5


@pytest.mark.parametrize("start", [[[]], [["a"], "b"], "ab", ["a"], None, 5, [1, 2]])
def test_a_round_that_names_no_start_of_its_machine_is_not_held(tmp_path, start):
    """A list in the list ended both programs with a traceback."""
    path = planted("rented-15", tmp_path, "round-2") / "round-2/meta.json"
    path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | dict(start=start)), encoding="utf-8")
    line, _ = one_word_of_it("round-2", said(RESULTS / "rented-15/counted.py", tmp_path))
    assert line.endswith(". Its files: the asked machine: its meta.json names no start of the machine")


@pytest.mark.parametrize("folder, name, what", [*((folder, "rounds.jsonl", what) for folder in ("rented-11", "rented-13", "rented-15") for what in (b"{", b"\xff")),
                                                ("rented-11", "checks.txt", b"[{\n"), ("rented-13", "after-raise-status.txt", b"no word"), ("rented-15", "after-raise-status.txt", b"no word")])
def test_a_file_that_cannot_be_read_ends_the_count_with_two_and_no_traceback(tmp_path, folder, name, what):
    (planted(folder, tmp_path, "round-2") / "round-2" / name).write_bytes(what)
    assert re.fullmatch(r"round-2: its files cannot be read \(\w+\), so nothing is counted", said(RESULTS / folder / "counted.py", tmp_path, code=2).strip())


@pytest.mark.parametrize("folder, name, gone, words", [
    ("rented-10", "write-1", "third-count.txt.xz", None), ("rented-12", "lockup-1", "third-count.txt", "lockup-1: without third-count.txt, so nothing is counted"),
    ("rented-10", "lockup-1", "way.txt", "lockup-1: without way.txt, so nothing is counted")])
def test_a_file_that_is_not_here_is_no_traceback_where_the_word_is_not_held_either(tmp_path, folder, name, gone, words):
    round_ = planted(folder, tmp_path, name) / name
    (round_ / "word.txt").write_text("NOT HELD, planted\n", encoding="utf-8")
    (round_ / gone).unlink()
    if words:
        assert said(RESULTS / folder / "counted.py", tmp_path, code=2).strip() == words
    else:
        # The word of write-1 is NOT HELD, and then nothing asks the third counter.
        assert f"{name}   not held" in said(RESULTS / folder / "counted.py", tmp_path)


@pytest.mark.parametrize("panics, word", [(2, "HELD"), (1, "LOST: 1 panic in its files, and the plan has 2"), (3, "LOST: 3 panics in its files, and the plan has 2")])
def test_a_round_with_another_number_of_panics_than_its_plan_is_not_held(tmp_path, panics, word):
    """count.py holds each panic against a silence of its own, so a round with one crash was held where the plan has two."""
    shutil.copyfile(ROOT / "tests/hundred/rounds.py", tmp_path / "rounds.py")
    (tmp_path / "count.py").write_text(f"print('The machine looked at its memory 20 times.')\nprint('The servers panicked {panics} times: A {panics}.')\nprint('HELD')\n", encoding="utf-8")
    series = tmp_path / "series"
    series.mkdir()
    two_rounds(series)
    last = said(tmp_path / "rounds.py", series, code=0 if panics == 2 else 1).splitlines()
    assert last[0] == f"round-1: {word}. The servers panicked {panics} times: A {panics}." and last[-1] == f"{2 if panics == 2 else 0} of 2 rounds: {'HELD' if panics == 2 else 'LOST'}"
    (series / "before.md").write_text("# Plan of two rounds with crashes\n", encoding="utf-8")
    assert "does not say in one number how many crashes a round has, so nothing is counted" in said(tmp_path / "rounds.py", series, code=2)


def two_rounds(folder):
    """Two rounds of the trial as if its plan had two: the first, and the ninth as the second."""
    for name, of in (("round-1", "round-1"), ("round-2", "round-9")):
        shutil.copytree(RESULTS / "rented-11" / of, folder / name)
    (folder / "before.md").write_text("# Plan of two rounds of two crashes\n", encoding="utf-8")
    shutil.copyfile(RESULTS / "rented-11/starts.txt", folder / "starts.txt")


@pytest.mark.parametrize("folder, program, gone", [("rented-11", "tests/hundred/rounds.py", "round-5"), ("rented-11", "results/rented-11/counted.py", "round-10"), ("rented-10", "results/rented-10/counted.py", "write-1"),
                                                   ("rented-12", "results/rented-12/counted.py", "oops-1"), ("rented-13", "results/rented-13/counted.py", "round-7"), ("rented-13", "tests/hundred/rounds.py", "round-50")])
def test_a_round_of_the_plan_that_is_not_here_ends_the_count(tmp_path, folder, program, gone):
    """Without it nine of nine were held, and nothing said that there had been ten. The number comes from the plan that was public before the first one."""
    for path in (RESULTS / folder).iterdir():
        if path.name != gone:
            (tmp_path / path.name).symlink_to(path)
    many = 25 if folder in ("rented-10", "rented-12") else 10 if folder == "rented-11" else 50
    assert said(ROOT / program, tmp_path, code=2).strip() == f"The plan has {many} rounds, and {many - 1} of the {many} that are named are here. Nothing is counted. Not here: {gone}."
    # With all of them it says how many the plan has. Without a plan, or with a round that is not in it, nothing is counted either.
    (tmp_path / gone).symlink_to(RESULTS / folder / gone)
    assert f"\nThe plan has {many} rounds, and all {many} are here.\n" in said(ROOT / program, tmp_path)
    if gone.startswith("round-"):
        (tmp_path / "round-99").symlink_to(RESULTS / folder / gone)
        assert "Nothing is counted. Not in the plan: round-99." in said(ROOT / program, tmp_path, code=2)
    (tmp_path / "before.md").unlink()
    assert "no plan (before.md) says here how many rounds there have to be, so nothing is counted" in said(ROOT / program, tmp_path, code=2)


def test_a_round_of_the_trial_that_is_not_whole_is_not_counted_as_held(tmp_path):
    """rounds.py asks count.py of each round. One round with a line taken out has to turn its last word."""
    two_rounds(tmp_path)
    program = ROOT / "tests/hundred/rounds.py"
    assert said(program, tmp_path).splitlines()[-1] == "2 of 2 rounds: HELD"
    asks = tmp_path / "round-2/asks.txt.xz"
    kept = lzma.decompress(asks.read_bytes()).splitlines(True)
    asks.write_bytes(lzma.compress(b"".join(kept[:900] + kept[901:])))
    words = said(program, tmp_path, code=1).splitlines()
    assert words[-1] == "1 of 2 rounds: LOST" and words[0].startswith("round-1: HELD. ") and words[1].startswith("round-2: LOST. ")
    assert "no folder round-<n>" in said(program, RESULTS / "rented-8", code=2)
    alone = said(ROOT / "tests/hundred/count.py", RESULTS / "rented-8/row")
    panics, looks = re.search(r"^The servers panicked (\d+) times", alone, re.M)[1], re.search(r"looked at its memory (\d+) times", alone)[1]
    assert f"`The servers panicked {panics} times`, and how often the machine looked at its memory, here {looks} times." in (ROOT / "docs/NUMBERS.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("plant", ("no panic", "one panic of two", "no look"))
def test_a_round_whose_files_show_no_crash_or_no_look_at_the_memory_is_not_held(tmp_path, plant):
    """count.py also counts trials without a crash, so it calls each of these copies held. rounds.py is for rounds with crashes and must not."""
    two_rounds(tmp_path)
    spoiled = tmp_path / "round-2"
    if plant == "no look":
        for name, pack, unpack in (("asks.txt.xz", lzma.compress, lzma.decompress), ("listens.txt.xz", lzma.compress, lzma.decompress), ("numbers.txt.gz", gzip.compress, gzip.decompress)):
            whole = unpack((spoiled / name).read_bytes()).decode()
            none, times = re.subn(r"( \d+\.\d{3} )(\d+)(?= \d+$)", lambda found: found[1] + "0" * len(found[2]), whole, flags=re.M)
            assert times > 2000
            (spoiled / name).write_bytes(pack(none.encode()))
    else:
        console, seen = spoiled / "console-A.txt", spoiled / "panics.txt"
        before, first, second = console.read_text(encoding="utf-8").split("Kernel panic - not syncing")
        keep = "Kernel panic - not syncing" if plant == "one panic of two" else ""
        console.write_text(before + keep + first + second, encoding="utf-8")
        seen.write_text("".join(lines(seen)[index] + "\n" for index in range(1 if keep else 0)), encoding="utf-8")
    assert said(ROOT / "tests/hundred/count.py", spoiled).splitlines()[-1] == "HELD"
    words = said(ROOT / "tests/hundred/rounds.py", tmp_path, code=1).splitlines()
    assert words[-1] == "1 of 2 rounds: LOST" and words[0].startswith("round-1: HELD. ")
    assert words[1].startswith("round-2: LOST: " + {"no panic": "no panic in its files", "one panic of two": "a long silence without a panic", "no look": "no look at the memory"}[plant])


def test_the_build_that_i_hand_in_held_23_of_25_crashes_in_five_other_ways():
    """The two that are not held are hangs. Two counters call them held and the third does not know, and every page has to say 23."""
    folder = RESULTS / "rented-12"
    assert said(folder / "counted.py") == (folder / "counted.txt").read_text(encoding="utf-8")
    rounds = [line for line in lines(folder / "counted.txt") if line.startswith("round ")]
    lost = {line.split()[2]: line for line in rounds if not re.match(r"round +\d+ +\S+ +held ", line)}
    assert len(rounds) == 25 and sorted(lost) == ["lockup-2", "lockup-3"]
    assert all("HELD, THIS WAY; the third counter: NOT KNOWN" in line for line in lost.values())
    front, limits, tests = ((ROOT / name).read_text(encoding="utf-8") for name in ("README.md", "docs/LIMITS.md", "docs/TESTS.md"))
    assert front.count("[23 of 25](results/rented-12/README.md)") == 1
    # The longest first yes counts from when the panic was heard. held-back.txt has how long that was after it, and how long the hang had lasted.
    ready = {line.split()[2]: float(re.search(r"ready after (\d+\.\d) s", line)[1]) for line in rounds}
    last = max(ready, key=ready.get)
    hung, heard = map(float, re.search(rf"^{last}: processor \d+ hung for (\d+\.\d) s.*\n  the panic line was heard (\d+\.\d) s after the panic", (folder / "held-back.txt").read_text(encoding="utf-8"), re.M).groups())
    after = ready[last] + heard
    assert f"after a hang up to {ready[last]} s from when I heard of the panic. That one was [about {after:.0f} s after the panic, and about {after + hung:.0f} s after the hang began]" in front
    assert "[23 of 25](../results/rented-12/README.md)" in limits and "23 of 25 crashes in five other ways" in tests


def test_the_card_was_started_both_ports_at_once_82_times():
    """Each second Linux of these builds started both ports of the card at once (async_probe in raise/net/image.sh). Its first program names
    itself on the console. Three starts have no such line there: one came up without a network and shows the two ports, and the practice of
    the cluster is known by its summary. A second Linux that stopped before any driver is in no number."""
    first = re.compile(r"^.*raise-first: all \d+ processors of the dead Linux stopped", re.M)
    faults, starts = [], {}
    for folder in ("rented-5", "rented-6", "rented-7", "rented-8", "rented-9", "rented-9-trials", "rented-10", "rented-cluster"):
        consoles = [path for path in (RESULTS / folder).rglob("*console*.txt") if path.name != "console-crash-2.txt"]
        texts = {path: path.read_text(encoding="utf-8", errors="replace") for path in consoles}
        starts[folder] = sum(len(first.findall(text)) for text in texts.values())
        faults += [path.relative_to(RESULTS).as_posix() for path, text in texts.items() if "ice_flow_rem_entry" in text]
    dead = (RESULTS / "rented-9-trials/word-only/console-A.txt").read_text(encoding="utf-8", errors="replace").split("Kernel panic - not syncing")[2]
    assert not first.search(dead) and all(f"ice 0000:01:00.{port}" in dead.split("Restarting system")[0] for port in (0, 1))
    starts["rented-9-trials"] += 1
    practice = (RESULTS / "rented-cluster-practices/summary.txt").read_text(encoding="utf-8").split("run practice-2,")[1]
    starts["rented-cluster-practices"] = len(re.findall(r"^server \d: crashed after .* came back by second_linux$", practice, re.M))
    assert starts == {"rented-5": 10, "rented-6": 2, "rented-7": 7, "rented-8": 9, "rented-9": 10, "rented-9-trials": 15, "rented-10": 25,
                      "rented-cluster": 2, "rented-cluster-practices": 2} and sum(starts.values()) == 82
    assert faults == ["rented-9-trials/round-6/console-A.txt", "rented-cluster/real-1-server-3-console.txt"]
    limits, front = ((ROOT / name).read_text(encoding="utf-8") for name in ("docs/LIMITS.md", "README.md"))
    assert "in 2 of 82 comebacks of earlier builds" in front and "2 of 82 such comebacks" in limits
    # The build that is handed in starts the ports in turn: 20 crashes of its trial, 25 in five other ways and 100 on the third server.
    in_turn = {}
    for folder, rounds in (("rented-11", "round-*"), ("rented-12", "*"), ("rented-13", "round-*")):
        texts = [path.read_text(encoding="utf-8", errors="replace") for path in (RESULTS / folder).glob(f"{rounds}/console-A.txt")]
        in_turn[folder] = sum(len(first.findall(text)) for text in texts)
        assert not any("ice_flow_rem_entry" in text for text in texts), folder
    assert in_turn == {"rented-11": 20, "rented-12": 25, "rented-13": 100}
    # The ten of rented-15 are named apart, and not in the 145.
    texts = [path.read_text(encoding="utf-8", errors="replace") for path in (RESULTS / "rented-15").glob("round-*/console-A.txt")]
    assert len(texts) == 5 and sum(len(first.findall(text)) for text in texts) == 10 and not any("ice_flow_rem_entry" in text for text in texts)
    assert "are not among these, and none of them ended so." in limits and "It is on none of the five consoles of [ten more crashes](../results/rented-15/README.md)" in limits
    assert f"In its {sum(in_turn.values())} crashes at the top that did not happen" in front and f"0 of {sum(in_turn.values())} with the build that I hand in, 20 in " in limits
    told = limits.split("The 82 are ")[1].split(". The builds")[0]
    assert [int(number) for number in re.findall(r"(\d+) in ", told)] == list(starts.values())


def test_the_loaded_machine_wrote_as_much_as_the_front_page_says():
    """25 MiB a second is a setting of loads.py. What was written is the machine's own count, once a second, without the waits at a crash."""
    rates = []
    for path in [RESULTS / "rented-9/row/load/rows.jsonl", *(path for name in ("rented-10", "rented-11", "rented-12") for path in (RESULTS / name).glob("*/load/rows.jsonl")),
                 *(RESULTS / "rented-13").glob("round-*/load/rows.jsonl")]:
        rows = [json.loads(line) for line in lines(path)]
        steps = [(after["mib"] - before["mib"], after["at"] - before["at"]) for before, after in zip(rows, rows[1:]) if after["at"] - before["at"] < 1.5]
        rates.append(sum(mib for mib, _ in steps) / sum(seconds for _, seconds in steps))
    assert len(rates) == 111
    front = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"wrote about 25 MiB a second to its disk: [a setting](results/rented-9/programs/loads.py#L36), and {min(rates):.1f} to {max(rates):.1f} by its own count between the silences." in front
    assert (RESULTS / "rented-9/programs/loads.py").read_text(encoding="utf-8").splitlines()[35].startswith("RATE, RING = 25, ")


@pytest.mark.parametrize("part", ("row", "cause/1"))
def test_the_same_build_lost_two_second_crashes_of_that_server(part):
    """The page of the lost row tells of both. The second counter has to call each lost, and the console has the panic of the next Linux."""
    folder = RESULTS / "rented-9" / part
    text = said("-I", ROOT / "tests/hundred/count.py", folder, code=1)
    assert text == (folder / "second-count.txt").read_text(encoding="utf-8") and text.splitlines()[-1] == "LOST"
    assert (folder / "console-A.txt").read_text(encoding="utf-8").count("timer doesn't work through Interrupt-remapped IO-APIC") >= 1
