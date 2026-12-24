# SPDX-License-Identifier: Apache-2.0
"""What three.sh does before it makes a server."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile

import pytest

HERE = Path(__file__).resolve().parent
NOT_SAID = "do not say which commit they are"


@pytest.fixture
def unpacked(tmp_path):
    """The files as somebody has them who loaded an archive: without git, below a folder that is no part of a checkout."""
    to = tmp_path / "unpacked/tests/rounds"
    to.mkdir(parents=True)
    for name in ("three.sh", "which-tree.sh", "packed-tree.txt", "packed-commit.txt"):
        shutil.copy(HERE / name, to)
    return to


def three(unpacked, tmp_path, **more):
    """Not one server begins here: the state says that its servers were made with another virtax."""
    made = tmp_path / "state/cluster-160/prepared"
    made.parent.mkdir(parents=True, exist_ok=True)
    made.write_text("another\n")
    env = dict({k: v for k, v in os.environ.items() if k not in ("AYW_COMMIT", "AYW_RIG", "AYW_NET")}, AYW_STATE=str(tmp_path / "state"),
               GIT_CEILING_DIRECTORIES=str(tmp_path), **more)
    done = subprocess.run(["bash", unpacked / "three.sh", "plain", tmp_path / "new"], capture_output=True, text=True, env=env, timeout=60)
    assert done.returncode == 2
    return done.stderr


def test_files_that_do_not_say_their_commit_are_refused_before_a_server_is_made(unpacked, tmp_path):
    assert NOT_SAID in three(unpacked, tmp_path)


def test_an_archive_says_its_commit(unpacked, tmp_path):
    (unpacked / "packed-commit.txt").write_text("1" * 40 + "\n")
    said = three(unpacked, tmp_path)
    assert NOT_SAID not in said and ("this needs root" in said or "made with another virtax" in said)


def test_the_commit_can_be_named(unpacked, tmp_path):
    said = three(unpacked, tmp_path, AYW_COMMIT="2" * 40)
    assert NOT_SAID not in said and ("this needs root" in said or "made with another virtax" in said)


def test_git_writes_the_commit_into_an_archive(unpacked, tmp_path):
    """Packed by git itself, out of a repository that has only these files."""
    (unpacked / "packed-commit.txt").write_text("$Format:%H$\n")
    shutil.copy(HERE / ".gitattributes", unpacked)
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

    def git(*words):
        return subprocess.run(["git", "-C", unpacked, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *words],
                              check=True, capture_output=True, text=True, env=env).stdout.strip()
    git("init", "-q")
    git("add", ".")
    git("commit", "-q", "-m", "Pack this")
    git("archive", "-o", tmp_path / "packed.tar", "HEAD")
    with tarfile.open(tmp_path / "packed.tar") as f:
        assert f.extractfile("packed-commit.txt").read().decode().strip() == git("rev-parse", "HEAD")


def test_the_commit_is_not_written_down_by_hand():
    """git fills in this line alone. In an archive it is filled in already."""
    assert re.fullmatch(r"\$Format:%H\$\n|[0-9a-f]{40}\n", (HERE / "packed-commit.txt").read_text())
