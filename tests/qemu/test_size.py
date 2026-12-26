"""The size of the second Linux (raise/install/size.sh), held against what one used in rounds with real machines."""
import json
import os
import pathlib
import re
import shutil
import subprocess
import threading

import pytest

HERE = pathlib.Path(__file__).parent
SIZE = HERE.parents[1] / "raise" / "install" / "size.sh"
ROUNDS = [json.loads(line) for line in (HERE / "size.jsonl").read_text().splitlines()]


def size(*what):
    done = subprocess.run(["bash", str(SIZE), *map(str, what)], capture_output=True, text=True, check=True)
    said = re.fullmatch(r"(\d+) MiB: (.*)\n", done.stdout)
    parts = [int(part.split()[0]) for part in said[2].split(" + ")]
    return int(said[1]), parts


@pytest.mark.parametrize("measured", ROUNDS, ids=lambda measured: measured["round"])
def test_the_rule_is_enough_for_what_was_used_and_keeps_its_spare_part(measured):
    asked, parts = size(*(measured[word] for word in ("region", "keep", "machines", "processors")))
    assert asked - parts[-1] >= measured["used"]


def test_few_and_many_machines_were_measured():
    assert min(measured["machines"] for measured in ROUNDS) <= 2
    assert max(measured["machines"] for measured in ROUNDS) >= 10


def test_the_sum_in_words_is_the_number():
    asked, parts = size(3, 2, 7, 12)
    assert sum(parts) <= asked < sum(parts) + 16 and asked % 16 == 0


@pytest.mark.parametrize("more", [(2, 1, 4, 4), (1, 2, 4, 4), (1, 1, 5, 4), (1, 1, 4, 5)])
def test_more_of_anything_needs_more(more):
    assert sum(size(*more)[1]) > sum(size(1, 1, 4, 4)[1])


def test_without_a_number_of_machines_it_is_what_the_region_holds():
    assert size(4, 1) == size(4, 1, 16)
    assert size(0, 1) == size(0, 1, 0)


def test_the_sizes_that_the_installation_names_add_up():
    rows = re.findall(r"^\| (\d+) GiB, (\d+) processors \| (\d+) \| (\d+) \| ([\d,]+) MiB \| ([\d.]+) GiB \| (\d+) <",
                      (HERE.parents[1] / "docs" / "INSTALL.md").read_text(encoding="utf-8"), re.MULTILINE)
    assert len(rows) >= 5
    for row in rows:
        server, processors, region, keep, second, left, machines = (float(word.replace(",", "")) for word in row)
        assert machines == region * 4, "what size.sh takes without a number of machines"
        assert size(int(region), int(keep), int(machines), int(processors))[0] == second
        # Our real server of 64 GiB shows 60.4 of them.
        assert left == pytest.approx(server * 60.42 / 64 - region - keep - second / 1024, abs=0.06)
        # What preflight.sh reckons with: 800 MiB without a machine, 256 to spare, 8 for each GiB and 64 for each machine.
        assert (left * 1024 - 800 - 256 - region * 8) / 64 >= machines


@pytest.mark.parametrize("wrong", [[], ["1"], ["1", "x"], ["1", "1", "-1"], ["1", "08"], ["1", "1", "1", "1", "1"]])
def test_a_wrong_number_is_refused(wrong):
    assert subprocess.run(["bash", str(SIZE), *wrong], capture_output=True).returncode == 2


@pytest.fixture
def silent(tmp_path, monkeypatch):
    """A server on which nproc fails."""
    (tmp_path / "programs").mkdir()
    (tmp_path / "programs/nproc").write_text("#!/bin/sh\nexit 1\n")
    (tmp_path / "programs/nproc").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}/programs:{os.environ['PATH']}")
    return tmp_path


def test_a_number_of_processors_that_is_not_known_is_not_none(silent):
    asked = subprocess.run(["bash", str(SIZE), "1", "1", "4"], capture_output=True, text=True)
    assert asked.returncode != 0 and asked.stdout == ""
    asked = check(silent, 999999)
    assert asked.returncode == 1 and asked.stdout.startswith("NOT PROTECTED: ") and "nproc" in asked.stdout


def check(server, mib):
    """What `size.sh check` says on a server with this folder of machines, whose second Linux has so many MiB."""
    areas = server / "areas"
    areas.write_text(f"REGION_SIZE=0x40000000 KEEP_SIZE=0x40000000 SECOND_MIB={mib}\n")
    text = SIZE.read_text()
    for path, here in (("/keep/machines", server / "machines"), ("/var/lib/raise/areas", areas)):
        assert path in text
        text = text.replace(path, str(here))
    return subprocess.run(["bash", "-c", text, "size.sh", "check"], capture_output=True, text=True)


def machine(server, name, order=True):
    folder = server / "machines" / name
    folder.mkdir(parents=True)
    if order:
        (folder / "order").touch()


def test_only_machines_that_are_kept_now_are_counted(tmp_path):
    assert "with 0 machines" in check(tmp_path, 1).stdout, "a server without that folder"
    for name in ("a", "b"):
        machine(tmp_path, name)
    machine(tmp_path, "ended", order=False)
    machine(tmp_path, ".assets")
    asked = check(tmp_path, 1)
    assert asked.returncode == 1 and asked.stdout.startswith("NOT PROTECTED: ") and "with 2 machines" in asked.stdout


def test_a_machine_that_goes_away_meanwhile_is_no_error(tmp_path):
    # So many that some of those that come and go do so between the look at the list and that at each one.
    for number in range(2000):
        machine(tmp_path, f"m{number}")
    over = threading.Event()

    def come_and_go():
        while not over.is_set():
            for number in range(50):
                machine(tmp_path, f"x{number}")
            for number in range(50):
                shutil.rmtree(tmp_path / "machines" / f"x{number}")

    beside = threading.Thread(target=come_and_go)
    beside.start()
    try:
        ends = [check(tmp_path, 999999) for _ in range(30)]
    finally:
        over.set()
        beside.join()
    assert [(end.returncode, end.stdout, end.stderr) for end in ends] == [(0, "", "")] * 30
