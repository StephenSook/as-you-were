# SPDX-License-Identifier: Apache-2.0
"""The trials before the three crashes on Ubuntu's 7.0.0-44 and before those on 6.17.0-42 (results/kernels), which lie in archives
and are in no number. Both judges are asked about them again, and what the page says of them is what their files say. The
crashes that count lie there unpacked, and test_record and again.py ask about them."""
import json
from pathlib import Path
import re
import tarfile

import pytest

import record

ROOT = Path(__file__).resolve().parents[2]
RECORDED = ROOT / "results/kernels"
PAGE = RECORDED / "README.md"
# Of each kernel: its archive, the trial in it.
TRIALS = {
    "7.0.0-44-generic": ("44", "trial-installed.tar.xz", "installed-44-trial-2"),
    "6.17.0-42-generic": ("617", "trial-installed-617.tar.xz", "installed-617-trial"),
}
NOT_PLAYED = "installed-44-trial"
SAID = {"1-live": "PASS", "1-panic": "PASS", "1-restart": "FAIL"}


@pytest.fixture(scope="module", params=TRIALS)
def trial(request, tmp_path_factory):
    """The kernel, how the names of its runs begin, and the folder of its trial."""
    short, archive, name = TRIALS[request.param]
    to = tmp_path_factory.mktemp("kernels")
    with tarfile.open(RECORDED / archive) as packed:
        packed.extractall(to, filter="data")
    assert sorted(path.name for path in to.iterdir()) == sorted({name} | ({NOT_PLAYED} if short == "44" else set()))
    return request.param, f"installed-{short}", to / name


def programs(folder):
    """The kernel of the server, its build, and the SHA-256 of each of our programs on it."""
    meta, = record.rows(folder / "meta.json")
    said = meta["provenance"]
    return said["kernel"], said["build"], said["commit"], json.dumps(said["release"], sort_keys=True)


@pytest.mark.parametrize("case", SAID)
def test_both_judges_say_the_same_of_the_trial_again(trial, tmp_path, checker, case):
    _, _, folder = trial
    # pack asks both, and one that says something else than the other is an error.
    assert record.pack(folder / case, tmp_path / f"run-{case}", checker) == SAID[case]
    row, = [row for row in record.rows(folder / "rounds.jsonl") if row["case"] == case.partition("-")[2]]
    assert row["verdict"] == SAID[case]


def test_the_trial_had_what_the_three_had(trial):
    kernel, runs, folder = trial
    those = {path.parent.parent.name: programs(path) for path in RECORDED.glob(f"{runs}-*/judged/*-panic")}
    assert sorted(those) == [f"{runs}-{one}" for one in (1, 2, 3)]
    assert {programs(folder / "1-panic")} == set(those.values())
    assert programs(folder / "1-panic")[0] == kernel


def test_the_page_says_of_the_trial_what_its_files_say(trial):
    kernel, _, folder = trial
    panic, = [row for row in record.rows(folder / "rounds.jsonl") if row["case"] == "panic"]
    text = PAGE.read_text(encoding="utf-8")
    of = text[text.index(f"\n## {kernel}\n"):].partition("\n## ")[2].partition("\n## ")[0]
    assert f"A trial came before them, as the plan says: also {panic['verdict']}, silent for {panic['silence_ms']:,} ms, " \
           "and in no number." in of
    assert not re.search(r"trial", (RECORDED / "again.txt").read_text(encoding="utf-8"))


OLD_NEXT = "2effa47e10679eea5b606e9a298578329343c2e435dbd8c2436b5e66928e7969"


def section(kernel):
    text = PAGE.read_text(encoding="utf-8")
    return text[text.index(f"\n## {kernel}\n"):].partition("\n## ")[2].partition("\n## ")[0]


@pytest.mark.parametrize("runs,kernel", [("installed-44", "7.0.0-44-generic"), ("installed-617", "6.17.0-42-generic"),
                                         ("repaired-617", "6.17.0-42-generic")])
def test_the_page_names_the_programs_that_ran(runs, kernel):
    """Our reader is compiled into the program that brings the machines back too. So the page has the sum of that one as well."""
    for path in RECORDED.glob(f"{runs}-*/judged/*/meta.json"):
        ran = record.rows(path)[0]["provenance"]["programs"]
        for name in ("raise-state", "raise-next"):
            assert ran[f"/usr/lib/raise/{name}"] == ran[f"/root/raise/programs/{name}"]
            assert re.search(rf"^\| `{name}`[^\n]*`{ran[f'/usr/lib/raise/{name}']}`", section(kernel), re.M), (path, name)


def test_no_crash_with_the_old_reader_is_said_to_show_the_repaired_one():
    """On 6.17 the reader of 6db2bdf1b takes one register from the wrong place, and a usual Linux does not show it."""
    ran = {path.parents[2].name: record.rows(path)[0]["provenance"] for path in RECORDED.glob("*/judged/*-panic/meta.json")}
    ran = {name: said["programs"]["/usr/lib/raise/raise-next"] for name, said in ran.items() if said["kernel"].startswith("6.17.")}
    old, new = ({name for name, one in ran.items() if (one == OLD_NEXT) is so} for so in (True, False))
    assert old == {"installed-617-1", "installed-617-2", "installed-617-3"}
    assert new == {"repaired-617-1", "repaired-617-2", "repaired-617-3", "joined-617-1"}
    new.remove("joined-617-1")
    of = section("6.17.0-42-generic")
    began = of.index("### With everything installed, the repaired reader brought the machine back")
    part = of[began:of.index("\n### ", began + 4)]
    assert all(f"[`{name}`]" in part and f"[`{name}`]" not in of.replace(part, "") for name in new)
    began = of.index("### With everything installed, the old reader brought the machine back")
    part = of[began:of.index("\n### ", began + 4)]
    assert "**They do not show the repaired reader.**" in part
    assert all(f"[`{name}`]" in part and f"[`{name}`]" not in of.replace(part, "") for name in old)


JOINED = "0c6fcfa0f832384c4eae844b706a80969fa05be1"


@pytest.mark.parametrize("short,kernel", [("44", "7.0.0-44-generic"), ("617", "6.17.0-42-generic"), ("56", "7.0.0-56-generic")])
def test_the_joined_release_ran_as_it_is_handed_out(short, kernel):
    """Points 1 to 3 of PLAN-JOINED.md: the installer's word, raise status, and each program by the list of the release."""
    said = "".join((RECORDED / name).read_text(encoding="utf-8") for name in ("joined.txt", "joined-56.txt")).split("== joined-")
    said, = [part for part in said if part.startswith(f"{short}-1\n")]
    assert f"release {JOINED}\n" in said and f"tests {JOINED}\n" in said
    assert re.search(rf"^ok +kernel +{re.escape(kernel)} \(machines are kept on: 7\.0\.0-56-generic, 7\.0\.0-44-generic, "
                     r"6\.17\.0-42-generic\)$", said, re.M)
    assert "protected against a crash of this server's Linux: yes\n" in said and f"\nLinux {kernel} started " in said
    name = f"installed-odd-{short}-joined"
    with tarfile.open(RECORDED / f"{name}.tar.xz") as packed:
        where = packed.extractfile(f"{name}/where.txt").read().decode()
    assert where.startswith(f"{kernel}\n")
    release = {program: digest for digest, program in re.findall(r"^([0-9a-f]{64})  (\S+)$", where, re.M)}
    ours = ("raise", "raise-first", "raise-next", "raise-state", "virtax-vmm", "virtax-worker")
    rounds = sorted(RECORDED.glob(f"joined-{short}-1/judged/*/meta.json"))
    assert len(rounds) == 3
    for path in rounds:
        ran = record.rows(path)[0]["provenance"]
        assert (ran["kernel"], ran["build"], ran["commit"], ran["clean"]) == (kernel, JOINED, JOINED, True)
        assert {one: ran["programs"][f"/root/raise/programs/{one}"] for one in ours} == {one: release[one] for one in ours}


def test_the_try_before_it_never_came_to_a_crash(trial):
    kernel, _, folder = trial
    if kernel != "7.0.0-44-generic":
        return
    tried = folder.parent / NOT_PLAYED
    assert sorted(path.name for path in tried.iterdir()) == ["cases.json", "interrupted.json", "totals.json"]
    assert json.loads((tried / "interrupted.json").read_text())["status"] == "INCOMPLETE"
    assert "An earlier try of the trial never came to its crash" in PAGE.read_text(encoding="utf-8")
