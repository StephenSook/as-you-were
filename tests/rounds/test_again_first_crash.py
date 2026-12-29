"""Three controls for the time that the second Linux takes (results/again/first-crash): does the page say what the raw files say?"""

import json
import lzma
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import net_step  # noqa: E402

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
    lines = [[cell.strip() for cell in line.strip("|").split("|")] for line in TEXT.split("\n## ")[0].splitlines() if line.startswith("| [`")]
    return {re.match(r"\[`(.+?)`\]", cells[0])[1]: cells[1:] for cells in lines}


def test_each_round_has_its_row_with_the_times_of_its_files():
    assert {*rows(), "control"} == {one.name for one in PAGE.iterdir() if one.is_dir()} and len(rows()) == 3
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


CONTROL = PAGE / "control"
SERVERS = ["release-1", "joined-1", "release-2", "joined-2"]


def test_the_control_says_the_build_and_the_page_has_each_number():
    took = {}
    for server, crash, ms, own in net_step.crashes(CONTROL):
        assert (net_step.WAITED in own) == server.startswith("joined")
        took.setdefault(server, []).append((ms, own.get(net_step.WAITED)))
        assert crash == len(took[server])
    assert sorted(took) == sorted(SERVERS) and all(len(three) == 3 for three in took.values())
    table = [[cell.strip() for cell in line.strip("|").split("|")] for line in TEXT.splitlines() if "](control/" in line and line.startswith("| [`")]
    assert [re.match(r"\[`(.+?)`\]", cells[0])[1] for cells in table] == SERVERS
    for cells, server in zip(table, SERVERS):
        waited = [one for _, one in took[server]]
        assert cells[4:7] == [f"{ms:,}" for ms, _ in took[server]]
        assert cells[7] == ("no such part" if server.startswith("release") else " / ".join(f"{one:,.0f}" for one in waited))
    counted = [[ms for server in SERVERS if server.startswith(build) for ms, _ in took[server][1:]] for build in ("release", "joined")]
    middles = [statistics.median(four) for four in counted]
    assert net_step.judge(*counted) == "THE BUILD" and middles == [599, 737]
    assert "took 737 ms with the build 376e6b61b and 599 ms with the release de53afe1b" in TEXT and "so the difference is 138 ms" in TEXT and "by 138 ms" in TEXT.split("\n## ")[0]
    limits = (PAGE.parents[2] / "docs/LIMITS.md").read_text(encoding="utf-8")
    assert f"{min(counted[1])} to {max(counted[1])} ms with the build 376e6b61b and {min(counted[0])} to {max(counted[0])} ms with the older one" in limits
    first = [sorted(took[f"{build}-{n}"][0][0] / 1000 for n in (1, 2)) for build in ("joined", "release")]
    assert "{:.1f} and {:.1f} s against {:.1f} and {:.1f} s".format(*first[0], *first[1]) in limits


def test_the_rule_can_say_each_of_its_answers():
    assert net_step.judge([600, 610, 590, 620], [630, 640, 640, 650]) == "UNDECIDED"  # 50 ms are not reached
    assert net_step.judge([600, 610, 590, 720], [700, 710, 730, 740]) == "UNDECIDED"  # they overlap
    assert net_step.judge([680, 690, 700, 710], [690, 700, 710, 720]) == "THE SIZE"
    assert net_step.judge([680, 690, 700, 710], [760, 770, 780, 790]) == "THE BUILD and THE SIZE"


def test_the_four_servers_of_the_control_are_alike_but_for_the_build():
    programs = {}
    for server in SERVERS:
        said, log = ((CONTROL / server / name).read_text() for name in ("server.txt", "log.txt"))
        assert "a new server of 9472 MiB" in said and "100000000-17fffffff : Reserved" in said and "firmware: UEFI" in log
        programs[server] = re.findall(r"^([0-9a-f]{64})  /usr/lib/raise/(\S+)$", said, re.M)
        assert re.findall(r"round (\d), crash 1 on processor (\d) of 4: goes on, .*memory 2050 MiB", log) == [("1", "1"), ("2", "2"), ("3", "3")]
        assert log.count("the machine is the same start") == log.count(": restarted, back after") == 3
        off = ["NOT PROTECTED: raise grow is switched off here" in (CONTROL / server / f"net-{n}.txt").read_text() for n in (1, 2, 3)]
        assert off == [server.startswith("joined")] * 3
    assert programs["release-1"] == programs["release-2"] == re.findall(r"^([0-9a-f]{64})  /usr/lib/raise/(\S+)$", (PAGE / "release/server.txt").read_text(), re.M)
    assert programs["joined-1"] == programs["joined-2"] == re.findall(r"^([0-9a-f]{64})  /usr/lib/raise/(\S+)$", (PAGE / "joined/server.txt").read_text(), re.M)


def test_the_order_explains_the_counted_crashes_and_not_all_of_the_first_ones():
    real, older, rest = {"release": [], "joined": []}, [], []
    for server, crash, _, own in net_step.crashes(CONTROL):
        build, four = server.split("-")[0], net_step.parts(own)
        mine = net_step.side_by_side if build == "release" else net_step.one_after_the_other
        assert abs(net_step.measured(own) - mine(*four)) < 13  # the sum is right in the order that was played
        if crash > 1:
            real[build].append(net_step.measured(own))
        if build == "joined":
            (older if crash > 1 else rest).append(net_step.side_by_side(*four))
    said = " ".join(TEXT.split())
    assert f"would have taken {min(older):.0f} to {max(older):.0f} ms in this part of `raise-net`" in said
    assert f"The release's took {min(real['release']):.0f} to {max(real['release']):.0f}, and the newer build's really took {min(real['joined']):.0f} to {max(real['joined']):.0f}." in said
    first = [net_step.measured(own) for server, crash, _, own in net_step.crashes(CONTROL) if crash == 1 and server.startswith("release")]
    left = [more - less for more in rest for less in first]
    assert len(left) == 4 and 190 < min(left) and max(left) < 310 and "still be 200 to 300 ms longer" in said


def test_the_crashes_right_after_another_one_are_named_and_not_explained():
    """Two crashes in a row, then a restart: so every second one came right after another. The first two of a console are a new server's."""
    pairs = {one: network(lzma.open(PAGE.parent / "restart" / one / "console.txt.xz", "rt", errors="replace").read()) for one in ("two-crashes", "one-by-one", "processor-down", "bios")}
    new = sorted(took[1] for took in pairs.values())
    later = sorted(ms for took in pairs.values() for ms in took[3::2])
    guilty = sorted(ms for one in (PAGE.parent / "guilty").glob("*/console.txt.xz") for ms in network(lzma.open(one, "rt", errors="replace").read())[1:])
    said = " ".join(TEXT.split())
    assert (len(later), len(new), len(guilty)) == (8, 4, 6)
    assert f"took {later[0]} to {later[-1]} ms in 8 such crashes" in said and f"it took {new[0]} to {new[-1]} ms, and in the 6 of" in said
    assert f"with three machines, {guilty[0]} to {guilty[-1]}. I do not know how much of that is the order." in said


def test_the_loads_and_the_cards_of_the_real_server():
    for server in SERVERS:
        load = re.search(r"load average: ([0-9.]+)", (CONTROL / server / "server.txt").read_text())[1]
        assert re.search(rf"^\| \[`{server}`\].*?\| \d\d:\d\d \| {re.escape(load)} \|", TEXT, re.M), server
    took = []
    for file in (PAGE.parents[1] / "rented-1").glob("r-*/kept.txt"):
        own = dict(json.loads(re.search(r'"steps_us":\s*(\[\[.*?\]\])', file.read_text(errors="replace").replace('\\"', '"'))[1]))
        assert net_step.WAITED not in own
        took.append(round(own["modules"] / 1000))
    assert len(took) == 3 and f"the step with the cards' drivers took {min(took)} to {max(took)} ms" in " ".join(TEXT.split())
    assert "**On a real server this is not measured, and I cannot calculate it from these files.**" in TEXT
