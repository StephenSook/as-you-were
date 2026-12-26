# SPDX-License-Identifier: Apache-2.0
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

JUDGE = Path(__file__).parent / "next" / "restarted.py"
MACHINES = ["mch_1", "mch_2", "mch_3"]


ROOM = dict(keeps=True, size=2 << 30, pages=1982 << 20, free=1500 << 20, machines=[256 << 20] * 3)


def judged(tmp_path, change=lambda time, before, after: None, times=2, room=ROOM):
    (tmp_path / "wanted").write_text(f"{times} 3\n")
    (tmp_path / "machines").write_text("\n".join(MACHINES) + "\n")
    for time in range(1, times + 1):
        starts = {machine: f"start-{time}-{machine}" for machine in MACHINES}
        before = dict(boot=f"first-{time}", died="", starts=starts, waits=[], loaded="0",
                      held={machine: [f"region-{number}"] for number, machine in enumerate(MACHINES, 1)})
        after = dict(copy.deepcopy(before), boot=f"second-{time}", died=f"first-{time}", loaded="1")
        change(time, before, after)
        for name, what in ("before", before), ("after", after), ("region", room):
            if what:
                (tmp_path / f"{name}-{time}.json").write_text(json.dumps(what))
    run = subprocess.run([sys.executable, "-I", JUDGE, tmp_path], capture_output=True, text=True)
    return run.returncode, run.stdout


def test_all_went_on(tmp_path):
    code, said = judged(tmp_path)
    assert (code, said.splitlines()[-1]) == (0, "2 of 2 as it has to be"), said


def in_second(change):
    """Only the second of the two is wrong."""
    return lambda time, before, after: change(before, after) if time == 2 else None


@pytest.mark.parametrize("change, why", [
    # As it was seen: the old piece of one machine has the name that another one got after the restart.
    (lambda before, after: before["held"].update(mch_2=["region-3", "region-2"]), "the record gives region-3 to 2 machines before"),
    (lambda before, after: after["held"].update(mch_2=["region-3", "region-2"]), "the record gives region-3 to 2 machines after"),
    (lambda before, after: after.update(waits=["mch_2.json", "mch_3.json"]), "the worker did not take mch_2 back; the worker did not take mch_3"),
    (lambda before, after: before["held"].pop("mch_1"), "the record has no memory for mch_1"),
    (lambda before, after: after["starts"].update(mch_3=""), "mch_3 does not answer after the crash"),
    (lambda before, after: after["starts"].update(mch_3="new"), "mch_3 is another start after the crash"),
    (lambda before, after: before["starts"].update(mch_1=""), "mch_1 did not start again after the restart"),
    (lambda before, after: before["starts"].pop("mch_1"), "not all machines were asked"),
    (lambda before, after: after.update(died=""), "names none"),
    (lambda before, after: after.update(died="first-1"), "the crash was that of first-2, and the Linux after it names first-1"),
    (lambda before, after: before.update(died="first-1"), "the restart was not a usual one"),
    (lambda before, after: before.update(loaded="1"), "no second Linux waited before the crash"),
    (lambda before, after: [one["starts"].update(mch_1="start-1-mch_1") for one in (before, after)], "1 machines were not started anew"),
    (lambda before, after: after.pop("waits"), "KeyError: 'waits'"),
    (lambda before, after: after.clear(), "after-2.json"),
])
def test_one_that_is_wrong_is_named(tmp_path, change, why):
    code, said = judged(tmp_path, in_second(change))
    assert code == 1 and said.splitlines()[-1] == "1 of 2 as it has to be", said
    assert said.startswith("1: 3 machines went on") and why in said, said


@pytest.mark.parametrize("room, why", [
    (dict(ROOM, pages=1535 << 20), "2 times the memory of the machines is 1536 MiB, and the kept region has 1535 MiB for it"),
    (dict(ROOM, machines=[256 << 20] * 4), "2 times the memory of the machines is 2048 MiB"),
    (dict(ROOM, keeps=False), "nothing says"),
    (dict(ROOM, machines=[]), "nothing says"),
    (dict(keeps=False, error="FileNotFoundError"), "nothing says"),
    ({}, "nothing says"),
])
def test_a_region_that_may_have_been_full_is_no_result_and_hides_no_failure(tmp_path, room, why):
    (tmp_path / "well").mkdir()
    (tmp_path / "lost").mkdir()
    code, said = judged(tmp_path / "well", room=room)
    assert code == 2 and said.startswith("1: INCOMPLETE, ") and why in said and said.splitlines()[-1] == "0 of 2 as it has to be", said
    code, said = judged(tmp_path / "lost", in_second(lambda before, after: after["starts"].update(mch_3="")), room=room)
    assert code == 1 and "2: WRONG, mch_3 does not answer after the crash" in said, said


def test_nothing_is_not_enough(tmp_path):
    assert judged(tmp_path, times=0)[0] == 1


# In the place of the server: the script's own words run here, with the server's paths moved into a folder. A restart gives
# each machine a new start, a crash does not. With WRONG a restart leaves the name of another one's memory in the record.
SERVER = r"""#!/usr/bin/env bash
set -euo pipefail
at=${FAKE:?} what=$1; shift 2
linux() { mv "$at/boot" "$at/before"; cat /proc/sys/kernel/random/uuid > "$at/boot"; }
export PATH=$at/bin:$PATH
case $what in
  ssh) command="$*"
    command=${command//\/proc\/sys\/kernel\/random\/boot_id/$at/boot}; command=${command//\/proc\/cmdline/$at/line}
    command=${command//\/var\/lib\/virtax\/worker\//$at/}; command=${command//\/keep\/worker/$at/keep}
    command=${command//\/root\/python.disk/$at/disk}; command=${command//\/usr\/lib\/raise\/raise/$at/bin/raise}
    command=${command//\/root\/raise\/programs\/raise/$at/bin/raise}; command=${command//\/sys\/kernel\/kexec_crash_size/$at/size}
    command=${command//python3 -I -/cat "$at/region"}
    bash -c "$command" ;;
  crash) linux; echo "quiet crashkernel=1M raise.boot=$(cat "$at/before") ro" > "$at/line" ;;
esac
"""
VX = r"""#!/usr/bin/env bash
at=${FAKE:?}
case "$1 $2" in
  'disk copy') echo '{"id": "dsk_1"}' ;;
  'machine create') id=mch_$(ls "$at/starts" | wc -l); cat /proc/sys/kernel/random/uuid > "$at/starts/$id"; echo "{\"id\": \"$id\"}" ;;
  'machine exec') cat "$at/starts/$3" ;;
esac
"""
# Right after a restart the second Linux is being loaded, and the kernel does not say how much room there is for it.
CAT = r"""#!/usr/bin/env bash
at=${FAKE:?}
if [ "${1:-}" = "$at/size" ] && [ -e "$at/busy" ]; then
  rm "$at/busy"; echo "cat: $1: Device or resource busy" >&2; exit 1
fi
exec /bin/cat "$@"
"""
SYSTEMCTL = r"""#!/usr/bin/env bash
at=${FAKE:?}
touch "$at/busy"
mv "$at/boot" "$at/before"; cat /proc/sys/kernel/random/uuid > "$at/boot"; echo quiet crashkernel=1M ro > "$at/line"
for one in "$at"/starts/*; do cat /proc/sys/kernel/random/uuid > "$one"; done
jq -n --arg wrong "${WRONG:-}" '{mch_0: ["r-1"], mch_1: ["r-2"]} | if $wrong != "" then .mch_1 += ["r-1"] else . end
  | map_values({regions: map({name: .}), taps: []})' > "$at/held.json"
"""


def played(at, out, wrong=False, room=ROOM):
    for folder in "bin", "starts", "keep":
        (at / folder).mkdir(parents=True)
    for name, text in ("server.sh", SERVER), ("bin/vx", VX), ("bin/systemctl", SYSTEMCTL), ("bin/cat", CAT), ("bin/raise", "#!/bin/sh\n"), \
            ("bin/journalctl", "#!/bin/sh\n"), ("region", json.dumps(room)), ("disk", "dsk_0"), ("boot", "one"), ("line", "quiet crashkernel=1M"), ("size", str(1 << 20)):
        (at / name).write_text(text)
        (at / name).chmod(0o755)
    env = dict(os.environ, SERVER=str(at / "server.sh"), FAKE=str(at), **({"WRONG": "1"} if wrong else {}))
    return subprocess.run(["bash", JUDGE.parent.parent / "restarted.sh", "1", out, "2", "2"], env=env, capture_output=True,
                         text=True, timeout=60)


@pytest.mark.skipif(not shutil.which("jq"), reason="jq reads virtax's answers in the server, and is not here")
@pytest.mark.parametrize("wrong", [False, True])
def test_the_script_restarts_and_crashes_and_asks(tmp_path, wrong):
    at, out = tmp_path / "server", tmp_path / "out"
    run = played(at, out, wrong)
    said = run.stdout.splitlines()
    assert run.returncode == wrong, run.stdout + run.stderr
    assert said[-1] == ("0 of 2 as it has to be" if wrong else "2 of 2 as it has to be"), run.stdout + run.stderr
    assert not wrong or all("the record gives r-1 to 2 machines" in line for line in said[:-1])


@pytest.mark.skipif(not shutil.which("jq"), reason="jq reads virtax's answers in the server, and is not here")
def test_the_script_orders_no_crash_when_the_machines_do_not_fit(tmp_path):
    at, out = tmp_path / "server", tmp_path / "out"
    run = played(at, out, room=dict(ROOM, pages=100 << 20))
    assert run.returncode == 2 and "NOT A RESULT: no crash was ordered" in run.stderr, run.stdout + run.stderr
    assert not (out / "crash-1.txt").exists() and "crash 1" not in run.stderr
