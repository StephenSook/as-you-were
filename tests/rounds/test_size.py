"""How large a server tests/rounds/next.sh starts. What starts it is a stand-in that writes down what it was asked for."""

import pathlib
import subprocess

import pytest

NEXT = pathlib.Path(__file__).with_name("next.sh")
OWN = pathlib.Path("/proc/self/cgroup").read_text().split("::")[-1].strip().split("/")[1:2]


@pytest.fixture
def ready(tmp_path):
    asked = tmp_path / "asked"
    server = tmp_path / "server.sh"
    server.write_text(f'echo "$*" >> {asked}; exit 7\n')

    def run(largest, **sizes):
        file = tmp_path / "largest"
        if largest:
            file.write_text(largest + "\n")
        done = subprocess.run(
            ["bash", NEXT, "ready", "1", tmp_path],
            env={"PATH": "/usr/bin:/bin", "SERVER": str(server), "AYW_LARGEST": str(file), **sizes},
            capture_output=True,
            text=True,
        )
        return done, asked.read_text() if asked.exists() else ""

    return run


def test_it_says_the_size_and_starts_it_where_nothing_is_said(ready):
    done, asked = ready("")
    assert "a new server of 8448 MiB" in done.stderr
    assert "--mem 8448 " in asked


def test_one_that_is_too_large_is_not_started(ready):
    done, asked = ready("6144 alone.slice")
    assert (done.returncode, asked) == (2, "")
    assert "a server of 8448 MiB is not started: outside alone.slice it is at most 6144 MiB" in done.stderr


def test_the_largest_one_is_started(ready):
    done, asked = ready("6144 alone.slice", MEM="6144")
    assert "--mem 6144 " in asked, done.stderr


def test_the_slice_of_one_test_alone_has_no_such_limit(ready):
    assert OWN and OWN[0], "this test needs a slice of systemd around it"
    done, asked = ready(f"6144 {OWN[0]}")
    assert "--mem 8448 " in asked, done.stderr
