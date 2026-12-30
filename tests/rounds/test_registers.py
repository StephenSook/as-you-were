# SPDX-License-Identifier: Apache-2.0
"""The packed rounds with an odd value in every register (results/registers) and on other builds of the kernel
(results/kernels), counted again from their raw files. What the pages say has to be what comes out, no round may be missing
on them, and each plan has to be the one whose sum the page names."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
COUNT = ROOT / "tests/rounds/cpu/count.py"
LOOKED = ROOT / "tests/rounds/cpu/looked.py"
PAGES = {name: ROOT / "results" / name for name in ("registers", "kernels")}
# The looks had no crash, the trial with everything installed is one of run.py, which has its own judges, one pack has the
# files of the tests as they were played, and one has three plans.
PACKS = {(page, pack.name.removesuffix(".tar.xz")): pack
         for page, folder in PAGES.items() for pack in sorted(folder.glob("*.tar.xz"))
         if not pack.name.startswith(("looks-", "trial-installed", "tests.", "plans."))}
VERDICTS = ("RIGHT", "WRONG", "INVALID", "INCOMPLETE")

# What the plans fixed before the first crash: the seed of the first round, how often each kind, and the kinds in their order.
PLACES = ["CONTROL-odd", "1-odd", "1-odd-nmi",
          *(f"1-odd-at-{place}" for place in ("entry", "left", "told", "back", "interrupt"))]
PLANNED = {
    ("registers", "trial"): (1, 1, ["1-odd"]),
    # PLAN-AGAIN.md: the list of the control had one register too few, and the series was begun once more.
    ("registers", "places-stopped"): (101, 1, ["CONTROL-odd"]),
    ("registers", "trial-2"): (2, 1, ["1-odd"]),
    ("registers", "places"): (101, 2, [*PLACES, "1-odd-calls"]),
    ("registers", "chance"): (201, 2, ["1-odd", "1-odd-nmi", "1-odd-at-interrupt"]),
    ("registers", "trial-3"): (3, 1, ["1-odd-at-left"]),
    # The machine under the installed release has always the same seed: PLAN-INSTALLED.md.
    ("registers", "installed-trial"): (0, 1, ["1-odd-installed"]),
    ("registers", "installed-trial-2"): (0, 1, ["1-odd-installed"]),
    ("registers", "installed"): (0, 1, ["1-odd-installed"]),
    ("registers", "shadow-trial"): (500, 1, ["1-odd"]),
    ("registers", "shadow-stacks"): (501, 1, PLACES),
    # PLAN-SHADOW-STACKS-AGAIN.md, under a QEMU that has the fault repaired.
    ("registers", "shadow-trial-2"): (530, 1, ["1-odd"]),
    ("registers", "shadow-stacks-2"): (531, 1, PLACES),
    ("registers", "shadow-nmi"): (551, 2, ["1-odd-nmi"]),
    ("kernels", "trial-44"): (400, 1, ["1-odd"]),
    ("kernels", "places-44"): (401, 1, [*PLACES, "1-odd-calls", "1-busy-nmi", "2-busy"]),
    # PLAN-6.17.md. In the control our reader looks for one register where 7.0 has it, and in the next one the machine must not go on.
    ("kernels", "trial-617"): (600, 1, ["1-odd"]),
    ("kernels", "control-617"): (640, 1, ["1-odd-at-entry"]),
    ("kernels", "refused-617"): (641, 1, ["1-odd-unlisted"]),
    # PLAN-6.17-REST.md. The test broke off the third round, 1-odd-nmi, and the rest was played later with the seeds that it had.
    ("kernels", "places-617"): (601, 1, PLACES[:2]),
    ("kernels", "places-617-rest"): (604, 1, [*PLACES[3:], "1-odd-calls", "1-busy-nmi", "2-busy"]),
    # PLAN-6.17-INSTALLED.md: under a release whose program that brings the machine back has the old reader, and the repaired one.
    ("kernels", "installed-odd-617-control"): (0, 1, ["1-odd-installed"]),
    ("kernels", "installed-odd-617"): (0, 1, ["1-odd-installed"]),
    # PLAN-JOINED.md and PLAN-JOINED-6.17.md: the next release, as it is handed out.
    ("kernels", "installed-odd-44-joined"): (0, 1, ["1-odd-installed"]),
    ("kernels", "installed-odd-617-joined"): (0, 1, ["1-odd-installed"]),
    ("kernels", "installed-odd-56-joined"): (0, 1, ["1-odd-installed"]),
}
# Each round of a series that said nothing is played once more, in the same order: in which series, and from which seed on.
PLAYED_AGAIN = {
    ("registers", "places"): (["replays-one", "replays-two"], 301),
    ("registers", "chance"): ([], None),
    ("registers", "shadow-stacks"): ([], None),
    ("registers", "shadow-stacks-2"): (["shadow-replays-2"], 539),
    ("registers", "shadow-nmi"): ([], None),
    ("kernels", "places-44"): (["replays-44"], 412),
    ("kernels", "places-617-rest"): (["replays-617"], 612),
    ("kernels", "control-617"): (["control-617-again"], 642),
    ("kernels", "refused-617"): (["refused-617-again"], 643),
}
# What was broken off before in a series that went on under another name: it comes first among those that are played once more.
BROKEN_OFF = {("kernels", "places-617-rest"): "places-617"}
# In which kind of server each series was played. What a control says is true for its own kind alone.
SERVERS = {
    "QEMU 8.2.2, 7.0.0-56-generic": ("registers", ["trial", "places-stopped", "trial-2", "places", "chance", "trial-3",
                                                   "replays-one", "replays-two", "installed-trial", "installed-trial-2",
                                                   "installed"]),
    "QEMU 11.0.3, 7.0.0-56-generic": ("registers", ["shadow-trial", "shadow-stacks"]),
    "QEMU 11.1.4, 7.0.0-56-generic": ("registers", ["shadow-trial-2", "shadow-stacks-2", "shadow-replays-2", "shadow-nmi"]),
    "QEMU 8.2.2, 7.0.0-44-generic": ("kernels", ["trial-44", "places-44", "replays-44", "installed-odd-44-joined"]),
    "QEMU 8.2.2, 6.17.0-42-generic": ("kernels", ["trial-617", "places-617", "places-617-rest", "replays-617",
                                                   "installed-odd-617-control", "installed-odd-617",
                                                   "installed-odd-617-joined"]),
}


# The same machine while QEMU gets orders and nothing crashes: the seed of each, and the QEMU that it ran under.
LOOKS = {"looks-11.0.3": (520, "11.0.3"), "looks-11.1.4": (521, "11.1.4")}


def test_each_file_of_places_has_the_same_steps_of_another_kvm():
    """cpu.sh takes the file that fits the server, so a step has to be the same one in each."""
    steps, builds = {}, {}
    for file in sorted((ROOT / "tests/rounds/cpu").glob("places*")):
        lines = [line.split() for line in file.read_text().splitlines() if line and line[0] != "#"]
        builds[file.name] = {words[1]: words[2:] for words in lines if words[0] == "module"}
        steps[file.name] = [(name, function, offset.partition("/")[2], " ".join(said))
                            for name, function, offset, *said in lines if name != "module"]
    assert sorted(steps) == ["places", "places-6.17"]
    assert steps["places"] == steps["places-6.17"] and len(steps["places"]) == 18
    assert all(sorted(of) == ["kvm", "kvm_amd"] for of in builds.values())
    ids = [build for of in builds.values() for all_ids in of.values() for build in all_ids]
    assert len(ids) == len(set(ids)) == 6 and all(re.fullmatch("[0-9a-f]{40}", build) for build in ids)


def rounds(folder):
    """The folders of the rounds of a series, or the one round that was played with the installed release."""
    return [folder] if (folder / "round.json").exists() else sorted(path for path in folder.iterdir() if path.is_dir())


def recorded(page):
    """What count.txt of a page says of each series."""
    said, of = {}, None
    for line in (PAGES[page] / "count.txt").read_text().splitlines(keepends=True):
        if (page, line.strip()) in PACKS:
            of = said.setdefault(line.strip(), [])
        else:
            of.append(line)
    return {series: "".join(lines) for series, lines in said.items()}


@pytest.fixture(scope="module")
def unpacked(tmp_path_factory):
    to = tmp_path_factory.mktemp("registers")
    for (page, series), pack in PACKS.items():
        with tarfile.open(pack) as packed:
            packed.extractall(to / page, filter="data")
        assert (to / page / series).is_dir(), pack
    return to


@pytest.mark.parametrize("page,series", PACKS)
def test_the_packed_rounds_are_counted_again(page, series, unpacked):
    done = subprocess.run([sys.executable, "-I", COUNT, *rounds(unpacked / page / series)],
                          capture_output=True, text=True, timeout=300)
    assert not done.stderr
    assert "".join(line for line in done.stdout.splitlines(keepends=True) if line[0] != " ") == recorded(page)[series]


def played(folder):
    """What the rounds of a series say of themselves, in the order in which they were played. One that was broken off says nothing."""
    return sorted((json.loads((one / "round.json").read_text()) | {"folder": one} for one in rounds(folder)
                   if (one / "round.json").exists()),
                  key=lambda one: one["seed"])


@pytest.mark.parametrize("page,series", [one for one in PLANNED if one in PACKS])
def test_what_was_played_is_what_the_plan_says(page, series, unpacked):
    first, times, kinds = PLANNED[page, series]
    # A round with the installed release is a folder of its own.
    planned = [(first + at, kind, series if kind.endswith("-installed") else f"{kind}-{1 + at // len(kinds)}")
               for at, kind in enumerate(kinds * times)]
    those = [(one["seed"], one["kind"], one["folder"].name) for one in played(unpacked / page / series)]
    assert those == planned[:len(those)]
    if len(those) < len(planned):
        # Only a wrong register ends a series, the page says so, and the rounds after it are nobody's success.
        wrong = re.findall(r"^WRONG +((?!CONTROL-)\S+):", recorded(page)[series], re.M)
        assert wrong == [those[-1][2]]
        left = f"{len(planned) - len(those)} not played"
        assert re.search(rf"^\| (?:[^|]*)`{series}`[^\n]*{left}", (PAGES[page] / "README.md").read_text(), re.M)


@pytest.mark.parametrize("page,series", [one for one in PLAYED_AGAIN if one in PACKS])
def test_each_round_that_said_nothing_was_played_once_more(page, series, unpacked):
    names, seed = PLAYED_AGAIN[page, series]
    silent = set(re.findall(r"^(?:INCOMPLETE|INVALID) +(\S+):", recorded(page)[series], re.M))
    before = BROKEN_OFF.get((page, series))
    want = [one.name.rpartition("-")[0] for one in (rounds(unpacked / page / before) if before else [])
            if not (one / "round.json").exists()]
    want += [one["kind"] for one in played(unpacked / page / series) if one["folder"].name in silent]
    again = [one for name in names if (page, name) in PACKS for one in played(unpacked / page / name)]
    assert [(one["seed"], one["kind"]) for one in again] == [(seed + at, kind) for at, kind in enumerate(want)]


def test_a_place_was_waited_for_on_another_processor(unpacked):
    """In the first rounds the machine without a Linux was sometimes on the very processor that waited for it, and nobody
    came. One that came did so on another processor, and the replays name that one before."""
    looked = 0
    for page, series in PACKS:
        for one in played(unpacked / page / series):
            place = one["kind"].partition("-at-")[2]
            if "odd" not in one["kind"].split("-") or place in ("", "interrupt"):
                continue
            came = re.search(rf'planted: processor (\d+) has a machine\'s at "{place}"',
                             (one["folder"] / "console.txt").read_text(errors="replace"))
            assert not came or int(came[1]) != one["crash"], one["folder"]
            if one["seed"] == 3 or 301 <= one["seed"]:
                assert came and int(came[1]) == (one["crash"] + 1) % 4, one["folder"]
                looked += 1
    assert looked


def held(folder):
    before = "".join((folder / name).read_text() for name in ("start.txt", "before.txt") if (folder / name).exists())
    return list(dict.fromkeys(re.findall(r"^odd: (?:again: )?holds (\S+)", before, re.M)))


def column(page, name):
    """The rows of the table of the page that has a column with this name: the first cell of each, and the one below the name."""
    rows, at = {}, None
    for line in (PAGES[page] / "README.md").read_text().splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")] if line.startswith("|") else []
        if name in cells:
            at = cells.index(name)
        elif not cells:
            at = None
        elif at is not None:
            rows[cells[0].strip("`")] = cells[at]
    return rows


@pytest.mark.parametrize("server", SERVERS)
def test_the_page_says_what_was_not_tried(server, unpacked):
    """A control changes one bit of each register. One that the machine does not name in any of them is one whose loss nobody
    would see. And a place of KVM at which no round was RIGHT was not tried, whatever its rounds say."""
    page, names = SERVERS[server]
    those = [one for name in names if (page, name) in PACKS for one in played(unpacked / page / name) if "odd" in one["kind"]]
    assert those, f"nothing was played with {server}"
    named, says = set(), column(page, server)
    for one in those:
        if one["kind"] == "CONTROL-odd":
            console = (one["folder"] / "console.txt").read_text(errors="replace")
            named |= set(re.findall(r"^odd: WRONG turn=\d+ (\S+)", console, re.M))
    # The same registers in each round, or the control of one says nothing about the other.
    holds = held(those[0]["folder"])
    assert holds and all(set(held(one["folder"])) == set(holds) for one in those)
    assert says["Held, and named in no control"] == (", ".join(f"`{name}`" for name in holds if name not in named) or "none")

    # In a turn in which the processor goes on noting its last branches, the machine does not compare those registers.
    right, wrong, all_of, whole = Counter(), Counter(), Counter(), Counter()
    for name in names:
        # A trial does not count, and the page has the installed release in a row of its own.
        if (page, name) not in PACKS or name.startswith(("trial", "shadow-trial", "installed")):
            continue
        for verdict, folder, kind in re.findall(r"^([A-Z]+) +((\S+)-\d+): ", recorded(page)[name], re.M):
            if not kind.startswith("CONTROL-"):
                all_of[kind] += 1
                right[kind] += verdict == "RIGHT"
                wrong[kind] += verdict == "WRONG"
                if verdict == "RIGHT":
                    console = (unpacked / page / name / folder / "console.txt").read_text(errors="replace")
                    whole[kind] += re.search(rf"^odd: STOOD .* held={len(holds)}$", console, re.M) is not None
    for kind, count in all_of.items():
        assert says[kind] == f"{right[kind]} of {count}" + (
            f", {wrong[kind]} WRONG" if wrong[kind] else "" if right[kind] else ", so not tried"), kind
    assert {said for kind, said in says.items() if re.match(r"\d-", kind) and kind not in all_of} <= {"not played"}
    partly = [kind for kind in all_of if "odd" in kind.split("-") and right[kind] and not whole[kind]]
    assert says["RIGHT, but never with the last branches compared"] == (", ".join(f"`{kind}`" for kind in partly) or "none")


def last_of(series):
    """The round of this kind that said something: the first, or the one that was played once more."""
    names = [name for name in (series, f"{series}-again") if ("kernels", name) in PACKS]
    lines = [line for line in recorded("kernels")[names[-1]].splitlines() if line.startswith(VERDICTS)]
    assert len(lines) == 1
    return names[-1], lines[0]


def test_on_6_17_a_reader_without_the_repair_loses_one_register_and_the_round_names_it(unpacked):
    name, said = last_of("control-617")
    assert re.fullmatch(r"WRONG +1-odd-at-entry-1: registers: 1 changed in turn \d+: PKRU", said)
    # Our reader was another one there, which is in three programs of ours, and everything else was the same.
    sums = [dict(line.split("  ")[::-1] for line in (unpacked / "kernels" / one / "where.txt").read_text().splitlines()
                 if re.match(r"[0-9a-f]{64}  ", line)) for one in (name, "places-617-rest")]
    assert sums[0].keys() == sums[1].keys() and {of for of in sums[0] if sums[0][of] != sums[1][of]} == {"raise-state", "raise", "cpu-round"}


def test_on_6_17_an_installed_release_with_the_old_reader_loses_that_register_too(unpacked):
    of = {}
    for name in ("installed-odd-617-control", "installed-odd-617"):
        where = (unpacked / "kernels" / name / "where.txt").read_text()
        assert where.startswith("6.17.0-42-generic\n")
        of[name] = {program: digest for digest, program in re.findall(r"^([0-9a-f]{64})  (\S+)$", where, re.M)}
    old, new = of.values()
    assert old.keys() == new.keys() and {one for one in old if old[one] != new[one]} == {"raise-next", "raise"}
    said = recorded("kernels")
    assert re.match(r"WRONG +installed-odd-617-control: registers: 1 changed in turn \d+: PKRU\n", said["installed-odd-617-control"])
    assert re.match(r"RIGHT +installed-odd-617: all of it went on\n", said["installed-odd-617"])


def test_on_6_17_a_machine_with_a_value_that_would_be_lost_stays_away(unpacked):
    name, said = last_of("refused-617")
    assert re.fullmatch(r"RIGHT +1-odd-unlisted-1: refused, as it has to be", said)
    folder, = rounds(unpacked / "kernels" / name)
    five = {"DEBUGCTL", "BRANCH_FROM", "BRANCH_TO", "EXCEPTION_FROM", "EXCEPTION_TO"}
    others = {one for of in rounds(unpacked / "kernels/places-617-rest") if "odd" in of.name.split("-") for one in held(of)}
    assert set(held(folder)) - others == five and not others & five
    why = re.search(r"^round: FAILED refused: (.*)$", (folder / "console.txt").read_text(errors="replace"), re.M)
    assert re.fullmatch(r"processor 0: it has a value in the register 0x1d[9b-e], and this kernel's KVM does not take it back", why[1])


@pytest.mark.parametrize("name", LOOKS)
def test_what_qemu_did_without_a_crash_is_what_the_page_says(name, tmp_path):
    seed, version = LOOKS[name]
    with tarfile.open(PAGES["registers"] / f"{name}.tar.xz") as packed:
        packed.extractall(tmp_path, filter="data")
    folder = tmp_path / name / "1-odd-1"
    done = subprocess.run([sys.executable, "-I", LOOKED, folder], capture_output=True, text=True, timeout=60)
    assert not done.stderr and "INCOMPLETE" not in done.stdout
    assert f"odd: BEGIN seed={seed} " in (folder / "start.txt").read_text()
    assert f"version {version} " in (folder / "where.txt").read_text()
    text = (PAGES["registers"] / "README.md").read_text()
    for line in done.stdout.splitlines():
        kind, _, said = line.partition(": ")
        assert re.search(rf"^\| [^\n]*`{name}`[^\n]*\| {re.escape(kind)} \| {re.escape(said)} \|", text, re.M), line


def played_with(page):
    """The commits that played the rounds are not in this repository. So their files are, and each series says which it had."""
    folder = PAGES[page]
    lines = (folder / "tests.sha256").read_text().splitlines()
    of = {line.split()[1].rstrip(":"): line.split()[2:] for line in lines if line.startswith("# ")}
    want = {name: digest for digest, name in (line.split("  ") for line in lines if not line.startswith("# "))}
    with tarfile.open(folder / "tests.tar.xz") as packed:
        those = {one.name: sha256(packed.extractfile(one).read()).hexdigest() for one in packed}
    assert those == want
    for commit in of:
        assert {f"{commit}/tests/rounds/{name}" for name in ("cpu.sh", "cpu/count.py", "cpu/odd/odd.c")} <= set(those)
    assert {name.partition("/")[0] for name in those} == set(of)
    return sum(of.values(), [])


def test_the_tests_are_there_as_they_were_played():
    said = [series for page in PAGES for series in played_with(page)]
    assert sorted(said) == sorted([series for _, series in PACKS] + list(LOOKS))


# The plans that are kept in a pack, with the sums that they had before the first crash of each.
PACKED_PLANS = {
    "PLAN.md": "c43b38e40c5a081c079ec471493cf78d6a4e9960dc6893f7f077dd30cc7ef40c",
    "PLAN-INSTALLED.md": "2b2e2fe12168787d386f53a172418d684283ed083f30ded466ed9117b787aac1",
    "PLAN-REPLAYS.md": "da671f66b50f423c4d158c19771d8d048cdddd9621ac405895096dfef68e202c",
}


def test_the_packed_plans_are_those_that_were_fixed():
    folder = PAGES["registers"]
    with tarfile.open(folder / "plans.tar.xz") as packed:
        those = {one.name: sha256(packed.extractfile(one).read()).hexdigest() for one in packed}
    assert those == PACKED_PLANS
    listed = [line.split("  ") for line in (folder / "plans.sha256").read_text().splitlines()]
    assert {name: digest for digest, name in listed} == PACKED_PLANS
    text = (folder / "README.md").read_text()
    for name, digest in PACKED_PLANS.items():
        assert re.search(rf"\]\(plans\.tar\.xz\), `{name}`[^\n`]*`{digest}`", text.replace("in the pack, has the SHA-256 ", "")), name
        # Where other plans point to one of them, a page says where it is.
        page = folder / name
        assert not page.exists() or f"`{name}` in [`plans.tar.xz`](plans.tar.xz)" in page.read_text() and digest in page.read_text()


@pytest.mark.parametrize("page", PAGES)
def test_what_the_page_links_to_is_there(page):
    links = re.findall(r"\]\(([^)#:]+)(?:#[^)]*)?\)", (PAGES[page] / "README.md").read_text())
    assert len(links) > 5
    assert [link for link in links if not (PAGES[page] / link).exists()] == []


def sums(page):
    """The plans that stand beside a page as they were fixed."""
    where = PACKED_PLANS if page == "registers" else ()
    return {path.name: sha256(path.read_bytes()).hexdigest() for path in PAGES[page].glob("PLAN*.md") if path.name not in where}


@pytest.mark.parametrize("page", PAGES)
def test_the_page_names_each_plan_by_its_sum(page):
    text = (PAGES[page] / "README.md").read_text()
    assert sums(page)
    for name, digest in sums(page).items():
        assert re.search(rf"\]\({name}\)[^\n]*`{digest}`", text), name


@pytest.mark.parametrize("page", PAGES)
def test_the_page_says_what_was_counted_and_leaves_nothing_out(page):
    text = (PAGES[page] / "README.md").read_text()
    for series, said in recorded(page).items():
        these = Counter(line.split()[0] for line in said.splitlines() if line.startswith(VERDICTS))
        says = ", ".join(f"{these[verdict]} {verdict}" for verdict in VERDICTS if these[verdict])
        assert re.search(rf"^\| (?:[^|]*)`{series}`[^\n]*\| {says}", text, re.M), (series, says)
    assert set(recorded(page)) == {series for of, series in PACKS if of == page}
