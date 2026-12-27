# SPDX-License-Identifier: Apache-2.0
"""Where the files of a run that failed are kept: in the folder that AYW_KEPT_DIR names, and in /var/tmp without it."""
from pathlib import Path

import conftest


def failed_run(tmp_path, monkeypatch):
    """A played folder of a run that failed, and the folders that put_away asks for. None is made in the place asked."""
    played = tmp_path / "played"
    played.mkdir()
    (played / "round.txt").write_text("FAIL\n")
    asked = []

    def made(prefix, dir):
        asked.append(dir)
        here = tmp_path / "made"
        here.mkdir()
        return str(here)

    monkeypatch.setattr(conftest.tempfile, "mkdtemp", made)
    return played, asked


def test_the_variable_names_the_place(tmp_path, monkeypatch):
    played, asked = failed_run(tmp_path, monkeypatch)
    monkeypatch.setenv("AYW_KEPT_DIR", str(tmp_path / "kept"))
    kept = conftest.put_away(str(played), True)
    assert asked == [str(tmp_path / "kept")]
    assert (Path(kept) / "round.txt").read_text() == "FAIL\n"
    assert not played.exists()


def test_without_it_the_place_is_var_tmp(tmp_path, monkeypatch):
    played, asked = failed_run(tmp_path, monkeypatch)
    monkeypatch.delenv("AYW_KEPT_DIR", raising=False)
    conftest.put_away(str(played), True)
    assert asked == ["/var/tmp"]


def test_a_run_that_passed_is_kept_nowhere(tmp_path, monkeypatch):
    played, asked = failed_run(tmp_path, monkeypatch)
    monkeypatch.setenv("AYW_KEPT_DIR", str(tmp_path / "kept"))
    assert conftest.put_away(str(played), False) is None
    assert asked == [] and not played.exists()
