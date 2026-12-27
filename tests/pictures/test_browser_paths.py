"""The browser gets short paths, wherever this repository lies.

On Linux Chrome makes a socket in a new folder below $TMPDIR. Linux takes no path of a socket over 107 characters, and then
Chrome ends with "Socket path too long". On GitHub the path of this repository is long enough for that."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

import test_hundred_picture
import test_moving_picture
import test_two_seconds_picture

LONGEST, LINUX = 90, 107
LOOKS = {
    "hundred": lambda folder: test_hundred_picture.measure([], folder),
    "moving": lambda folder: test_moving_picture.measure(folder / "moving-narrow.svg", "moving-narrow.svg", [None]),
    "two seconds": lambda folder: test_two_seconds_picture.measure(folder),
}


class Started(Exception):
    pass


def start(words, **how):
    raise Started(words, how.get("env") or os.environ)


@pytest.mark.parametrize("name", LOOKS)
def test_the_browser_gets_short_paths(name):
    system = Path(tempfile.gettempdir()).resolve()
    with tempfile.TemporaryDirectory() as folder:
        deep = Path(folder, "d" * LONGEST)
        deep.mkdir()
        # No browser runs here: this Python takes its place, and nothing is started.
        with patch.dict(os.environ, BROWSER=sys.executable), patch.object(subprocess, "run", start), pytest.raises(Started) as seen:
            LOOKS[name](deep)
    words, env = seen.value.args
    profile, = [word.partition("=")[2] for word in words if word.startswith("--user-data-dir=")]
    for path, socket in ((profile, "/SingletonSocket"), (env.get("TMPDIR", system), "/.org.chromium.Chromium.XXXXXX/SingletonSocket")):
        # As on GitHub, where the system's folder is /tmp. A path outside of it is refused here.
        there = "/tmp/" + Path(path).resolve().relative_to(system).as_posix()
        assert len(there) <= LONGEST, there
        assert len(there + socket) <= LINUX, there


def test_nobody_else_starts_a_browser_with_a_profile():
    files = sorted(Path(__file__).resolve().parents[1].rglob("*.py"))
    assert len(files) > 100
    named = {file.name for file in files if "--user-data-dir" in file.read_text(encoding="utf-8")}
    assert named == {"draw.py", Path(__file__).name}
