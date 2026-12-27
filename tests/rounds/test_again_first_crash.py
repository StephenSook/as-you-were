"""Three controls for the time that the second Linux takes (results/again/first-crash): does the page say what the raw files say?"""

import json
import lzma
import re
from pathlib import Path

PAGE = Path(__file__).resolve().parents[2] / "results/again/first-crash"
TEXT = (PAGE / "README.md").read_text(encoding="utf-8")
STEP = re.compile(r"^(?:/run/raise/steps\.txt:|raise-next:)? *(\d+) ms (?:the storage server is started|(the network is there))$", re.M)


def network(text):
    """How long each second Linux took from its storage server to its network, in ms."""
    found = STEP.findall(text.replace("\r", ""))
    assert [bool(name) for _, name in found] == [False, True] * (len(found) // 2)
    return [int(there) - int(started) for (started, _), (there, _) in zip(found[::2], found[1::2])]


def silence(file):
    came = [int(line.split()[1]) for line in lzma.open(file, "rt")]
    return round(max(later - sooner for sooner, later in zip(came, came[1:])) / 10**6)


def rows():
    lines = [[cell.strip() for cell in line.strip("|").split("|")] for line in TEXT.splitlines() if line.startswith("| [`")]
    return {re.match(r"\[`(.+?)`\]", cells[0])[1]: cells[1:] for cells in lines}


def test_each_round_has_its_row_with_the_times_of_its_files():
    assert set(rows()) == {one.name for one in PAGE.iterdir() if one.is_dir()} and len(rows()) == 3
    for name, cells in rows().items():
        folder = PAGE / name
        assert cells[3:6] == [f"{one:,}" for one in (*network((folder / "steps.txt").read_text()), silence(folder / "asks.txt.xz"), silence(folder / "listens.txt.xz"))], name
        judged = folder / "rounds.txt"
        if not judged.exists():
            assert cells[6].startswith("not at all") and "grow" not in (folder / "steps.txt").read_text()
            continue
        silent, quiet, again = re.search(r"silent (\S+) and (\S+) ms, protected again after (\S+) s", judged.read_text()).groups()
        assert cells[4:7] == [silent, quiet, again] and "on processor 3 of 4" in judged.read_text()


def test_the_machine_and_both_connections_held_in_all_three():
    for name in rows():
        said = (PAGE / name / "own-count.txt").read_text()
        assert re.findall(r"^(asks|listens): HELD: .* none missing, none twice, no wrong page$", said, re.M) == ["asks", "listens"]


def test_the_page_names_the_chains_that_speak_against_a_wider_sentence():
    steps = {name: network(lzma.open(PAGE.parent / name / "second-linux.txt.xz", "rt", errors="replace").read()) for name in ("ten", "shapes/32-gib", "shapes/66-gib-eight")}
    assert len(steps["ten"]) == 10 and steps["ten"][0] == 373 and (min(steps["ten"][1:]), max(steps["ten"][1:])) == (276, 373)
    assert "373 ms at the first crash and 276 to 373 ms at the later ones" in TEXT
    assert [one > 1000 for one in steps["shapes/32-gib"]] == [True, True, False]
    assert [one > 1000 for one in steps["shapes/66-gib-eight"]] == [True] * 3 + [False] * 5
    # The load alone does not tell them apart: a fast one came beside more work than a slow one.
    loads = [json.loads(line)["load"] for line in (PAGE.parent / "shapes/66-gib-eight/rounds.jsonl").read_text().splitlines()]
    assert max(loads[3:]) > min(loads[:3])


def test_the_server_of_each_round_is_the_one_on_the_page():
    programs = {}
    for name in rows():
        said = (PAGE / name / "server.txt").read_text()
        assert "a new server of 8448 MiB" in said and "At the next start 2 GiB at" in said and re.search(r"\] CPU: 3 ", said), name
        programs[name] = re.findall(r"^([0-9a-f]{64})  /usr/lib/raise/(\S+)$", said, re.M)
        assert len(programs[name]) == 5
    assert programs["joined"] == programs["joined-memory-given"] != programs["release"]
    loads = [float(re.search(r"load average: ([0-9.]+)", (PAGE / name / "server.txt").read_text())[1]) for name in rows()]
    assert (min(loads), max(loads)) == (4.64, 7.07) and "4.6 to 7.1 when these three began" in TEXT


def test_the_restart_rounds_that_may_speak_for_a_slower_build_are_named():
    """After a usual start, so without the first crash of a new server and without the crashes of a second Linux."""
    took = {one.name: network(lzma.open(one / "console.txt.xz", "rt", errors="replace").read()) for one in (PAGE.parent / "restart").iterdir() if one.is_dir()}
    new = {"release": sorted(steps[0] for name, steps in took.items() if name.startswith("release")),
           "joined": sorted(took[name][0] for name in ("two-crashes", "grow-off", "one-by-one", "processor-down", "bios"))}
    late = took["emergency-with-word"]
    assert "| " + " | ".join([", ".join(f"{ms:,}" for ms in new["release"]), ", ".join(f"{ms:,}" for ms in new["joined"]) + f", and later in the night {late[0]}"]) + " |" in TEXT
    release = [ms for name, all_of_it in took.items() if name.startswith("release") for ms in all_of_it[1:]]
    joined = took["grow-off"][1:] + [ms for name in ("two-crashes", "one-by-one", "bios") for ms in took[name][2::2]]
    assert (len(release), min(release), max(release)) == (5, 549, 645) and f"549 to 645 in 5 crashes, the middle one {sorted(release)[2]} |" in TEXT
    assert (len(joined), min(joined), max(joined)) == (13, 675, 761) and f"675 to 761 in 13 crashes, the middle one {sorted(joined)[6]}, and later in the night 456 |" in TEXT
    assert late[1:] == [456]


def test_the_real_servers_took_what_the_page_says():
    real = PAGE.parents[1]
    files = [*real.glob("rented-1/r-*/console.txt"), *real.glob("rented-controls-1/*/console.txt"), real / "metal/age/console.txt",
             *real.glob("metal/long-stay/*/console.txt"), *real.glob("metal/login-again/s-*/second-linux.txt")]
    took = [ms for file in files for ms in network(file.read_text(errors="replace"))]
    assert (len(took), min(took), max(took)) == (9, 565, 594) and "565 to 594 ms, in 9 crashes" in TEXT
