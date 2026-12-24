# SPDX-License-Identifier: Apache-2.0
"""What three.sh says before it makes a server."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

HERE = Path(__file__).resolve().parent
NO_GIT, CHANGED = "take them with git clone", "changed_tree"


@pytest.fixture
def files(tmp_path):
    """The files as somebody has them who loaded an archive: without git, below a folder that is no part of a checkout."""
    to = tmp_path / "files/tests/rounds"
    for name in ("rounds", "qemu"):
        shutil.copytree(HERE.parent / name, to.parent / name, ignore=shutil.ignore_patterns("test_*", "__pycache__", "recorded"))
    return to


def git(files, *words):
    subprocess.run(["git", "-C", files.parents[1], "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c",
                    "commit.gpgsign=false", *words], check=True, capture_output=True)


@pytest.fixture
def cloned(files):
    (files.parents[1] / ".gitignore").write_text("__pycache__/\n")
    git(files, "init", "-q")
    git(files, "add", ".")
    git(files, "commit", "-q", "-m", "All")
    return files


def three(files, tmp_path, **more):
    """Not one server begins here: the state says that its servers were made with another virtax."""
    made = tmp_path / "state/cluster-160/prepared"
    made.parent.mkdir(parents=True, exist_ok=True)
    made.write_text("another\n")
    env = {k: v for k, v in os.environ.items() if k not in ("AYW_COMMIT", "AYW_RIG", "AYW_NET")}
    env |= dict(AYW_STATE=str(tmp_path / "state"), GIT_CEILING_DIRECTORIES=str(tmp_path), **more)
    done = subprocess.run(["bash", files / "three.sh", "plain", tmp_path / "new"], capture_output=True, text=True, env=env, timeout=60)
    assert done.returncode == 2
    return done.stderr


def went_on(said):
    """It came to the next question."""
    return "this needs root" in said or "made with another virtax" in said


@pytest.mark.parametrize("more", [{}, dict(AYW_COMMIT="1" * 40)])
def test_files_without_git_are_refused_before_a_server_is_made(files, tmp_path, more):
    """Also when somebody says which commit they are: nobody can see whether they were changed."""
    said = three(files, tmp_path, **more)
    assert NO_GIT in said and not went_on(said)


def test_a_clone_goes_on_without_a_word(cloned, tmp_path):
    said = three(cloned, tmp_path)
    assert went_on(said) and NO_GIT not in said and CHANGED not in said


def test_a_changed_file_is_said_and_no_reason_to_stop(cloned, tmp_path):
    with (cloned / "judge.py").open("a") as f:
        f.write("# another line\n")
    said = three(cloned, tmp_path)
    assert CHANGED in said and went_on(said)
