# SPDX-License-Identifier: Apache-2.0
"""How next.sh starts a server for the first time with kept memory, on a stand-in for the server."""
import os
from pathlib import Path
import subprocess

import pytest

SCRIPT = Path(__file__).parent / "next.sh"
# It answers as a server does on which the installer has just run. With "state" start GRUB cannot write there: a usual
# restart is then with the words from before and has no room for a second Linux, until a start by start.sh was good.
SERVER = r"""#!/usr/bin/env bash
set -euo pipefail
at=${FAKE:?} what=$1; shift 2
put() { echo "$2" > "$at/$1"; }
is() { cat "$at/$1"; }
[ "$what" = ssh ] || { echo "$what" >> "$at/asked"; exit 0; }
linux() { put boot "$(($(is boot) + 1))"; put size "$1"; }
case $* in
  *'tar -x'* | *'- restart 900'*) cat > /dev/null; echo "$*" | cut -c1-24 >> "$at/asked" ;;
  *role.sh*) echo connections ;;
  *install.sh*) echo install >> "$at/asked" ;;
  *raise-came-up*) echo looks >> "$at/asked"; [ "$(is state)" = ok ] || { echo 'did not come up'; exit 1; } ;;
  *grub-editenv*) echo "raise_state=$(is state)" ;;
  *boot_id*) is boot ;;
  *'/proc/cmdline'*) echo 'root=/dev/vda1 crashkernel=2M,high crashkernel=1M,low quiet' ;;
  *kexec_crash_size*) is size ;;
  *'systemctl reboot'*) echo reboot >> "$at/asked"
    case $(is state) in
      try) if [ "$(is way)" = little ]; then linux $((2 << 20)); else linux $((3 << 20)); fi; put state ok ;;
      ok) linux $((3 << 20)) ;;
      *) linux 0 ;;
    esac; exit 255 ;;
  */usr/lib/raise/start.sh*) echo start.sh >> "$at/asked"
    case $(is way) in
      refuses) echo 'The next Linux is not loaded.'; exit 1 ;;
      bad) linux 0; put state started ;;
      *) linux $((3 << 20)); put state ok ;;
    esac; exit 255 ;;
esac
"""


def played(at, state, way="good", rig="qemu"):
    build, fake = at / "build", at / "fake"
    for folder in build / "raise/bin", build / "raise/install", fake:
        folder.mkdir(parents=True)
    for name in "raise/bin/release", "raise/bin/raise", "raise/install/arm.sh":
        (build / name).write_text("")
    for name, text in ("server.sh", SERVER), ("state", state), ("way", way), ("boot", "1"), ("size", "0"), ("asked", ""):
        (fake / name).write_text(text and text + "\n")
    env = dict(os.environ, SERVER=str(fake / "server.sh"), FAKE=str(fake), AYW_RIG=rig)
    run = subprocess.run(["bash", SCRIPT, "more", "61", build], env=env, capture_output=True, text=True, timeout=60)
    return run.returncode, run.stdout + run.stderr, (fake / "asked").read_text().splitlines()[2:]


def test_grub_makes_the_first_start_where_it_can_write(tmp_path):
    code, said, asked = played(tmp_path, "try")
    assert (code, asked) == (0, ["reboot", "wait"]), said
    assert "starts without room for the second Linux: 0" in said


def test_a_start_with_less_room_than_was_asked_for_counts_as_one_without(tmp_path):
    code, said, asked = played(tmp_path, "try", way="little")
    assert (code, asked) == (0, ["reboot", "wait", "reboot", "wait"]), said
    assert "starts without room for the second Linux: 1" in said


def test_start_sh_makes_it_where_grub_cannot_write(tmp_path):
    code, said, asked = played(tmp_path, "start")
    assert (code, asked) == (0, ["start.sh", "wait", "looks"]), said
    assert "starts without room for the second Linux: 0" in said


def test_the_watchdog_of_a_rented_server_runs_before_that(tmp_path):
    code, said, asked = played(tmp_path, "start", rig="metal")
    assert (code, asked) == (0, ["python3 -I - restart 900", "start.sh", "wait", "looks"]), said


@pytest.mark.parametrize("way, asked, why", [
    # The wait is also what stops the watchdog of a rented server.
    ("refuses", ["start.sh", "wait"], "start.sh ended with 1, and server 61 was not started again"),
    ("bad", ["start.sh", "wait", "looks"], "the first start of server 61 with kept memory is not a good one"),
])
def test_no_further_start_is_tried_when_that_one_was_not_good(tmp_path, way, asked, why):
    code, said, done = played(tmp_path, "start", way)
    assert (code, done) == (2, asked) and said.splitlines()[-1] == why, said
