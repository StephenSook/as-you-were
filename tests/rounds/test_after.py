# SPDX-License-Identifier: Apache-2.0
"""What is asked after a round with four servers changes nothing on real ones, and says when ufw lets in something else."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

METAL = Path(__file__).parents[1] / "metal"
NODES = (60, 61, 62, 63)
# It has the lines of ufw of each server in a file, and writes down each order that would change something.
SERVER = r"""#!/usr/bin/env bash
n=$2 at=$AYW_STATE/ufw-$2
case $3 in
  'ip -o -4 '*) echo "2: priv0    inet 10.9.0.$n/24 scope global priv0" ;;
  'ufw show added'*) sort "$at"; printf -- '-P INPUT DROP\n-P FORWARD DROP\n' ;;
  *systemd-detect-virt*) echo "$VIRT" ;;
  *vmcore*) echo 'usual Linux' ;;
  'bash -e')
    while read -r line; do
      echo "$n $line" >> "$AYW_STATE/changed"
      left=$(grep -vxF "${line/delete /}" "$at")
      echo "$left" > "$at"
    done ;;
  *) echo "$n $3" >> "$AYW_STATE/changed"; exit 1 ;;
esac
"""


@pytest.fixture
def cluster(tmp_path):
    metal, rounds, state, programs = (tmp_path / name for name in ("tests/metal", "tests/rounds", "state", "bin"))
    for folder in (metal, rounds, state, programs):
        folder.mkdir(parents=True)
    for name in ("after.sh", "ufw.sh"):
        shutil.copy(METAL / name, metal)
    (metal / "server.sh").write_text(SERVER)
    (rounds / "across.py").write_text("")
    # So that a mistake here never reaches the ufw of the computer that tests this.
    (programs / "ufw").write_text('#!/bin/sh\necho "here $*" >> "$AYW_STATE/changed"\n')
    for path in (metal / "server.sh", programs / "ufw"):
        path.chmod(0o755)
    (state / "cluster.txt").write_text("".join(f"{n} 10.9.0.{n}\n" for n in NODES))
    for n in NODES:
        lines = subprocess.run(["bash", METAL / "ufw.sh", str(n - 59), "priv0"], check=True, capture_output=True, text=True)
        (state / f"ufw-{n}").write_text("ufw allow 22/tcp\n" + lines.stdout)

    def run(*words, virt="none", red=""):
        env = dict(os.environ, AYW_STATE=str(state), VIRT=virt, RED=red, PATH=f"{programs}:{os.environ['PATH']}")
        done = subprocess.run(["bash", metal / "after.sh", *words], env=env, capture_output=True, text=True, timeout=60)
        changed = state / "changed"
        return done.returncode, done.stdout, changed.read_text().splitlines() if changed.exists() else []

    run.state = state
    return run


def test_a_look_changes_nothing(cluster):
    code, said, changed = cluster("0")
    assert code == 0 and "all as it should be" in said and changed == []


@pytest.mark.parametrize("n", NODES)
@pytest.mark.parametrize("more", [True, False])
def test_a_line_too_many_or_too_few_is_seen(cluster, n, more):
    path = cluster.state / f"ufw-{n}"
    lines = path.read_text().splitlines()
    path.write_text("\n".join([*lines, "ufw allow 80/tcp"] if more else lines[:-1]) + "\n")
    code, said, _ = cluster("0")
    assert code == 1 and "NOT ALL AS IT SHOULD BE" in said
    assert [f"server {n - 59} " in line for line in said.splitlines() if "AND NOT" in line] == [True]


def test_a_real_server_is_not_broken_on_purpose(cluster):
    code, said, changed = cluster("0", red="yes")
    assert code == 1 and "RED=yes is not for real servers" in said and changed == []


def test_a_virtual_one_is(cluster):
    """So the test above is not green for another reason."""
    code, said, changed = cluster("0", virt="kvm", red="yes")
    assert code == 1 and "not for real servers" not in said
    assert len(changed) == 1 and changed[0].startswith("62 nft add table netdev parts")


def test_the_way_back(cluster):
    code, said, changed = cluster("back")
    assert code == 0 and said.count("usual Linux: ufw allow 22/tcp,-P INPUT DROP,-P FORWARD DROP") == 4
    assert len(changed) == 6 and all(" delete " in line for line in changed)
    assert {(cluster.state / f"ufw-{n}").read_text() for n in NODES} == {"ufw allow 22/tcp\n"}


def test_the_way_back_says_what_is_left(cluster):
    with (cluster.state / "ufw-61").open("a") as f:
        f.write("ufw allow 443/tcp\n")
    code, said, _ = cluster("back")
    assert code == 1 and "server 2 with the lines taken away" in said and "ufw allow 443/tcp" in said


@pytest.mark.parametrize("words", [(), ("0", "1")])
def test_it_wants_one_word(cluster, words):
    code, said, changed = cluster(*words)
    assert code == 2 and not said and changed == []
