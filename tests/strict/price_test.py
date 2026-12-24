#!/usr/bin/env python3
"""What a machine answers goes into a command of the server only as a number. Run: python3 -m pytest -q tests/strict"""
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("price", HERE / "price.py")
price = importlib.util.module_from_spec(spec)
spec.loader.exec_module(price)


def test_two_numbers_are_given_on_as_numbers():
    assert price.said_setting("2 64\n") == {"stood": 2, "stands": 64}


def test_a_word_that_is_more_than_digits_is_never_given_on():
    for line in ("1; id 64\n", "1;id 64\n", "$(id) 64\n", "2 64; id\n", "`id` 64\n", "2 64 3\n", "2\n", "\n",
                 "- Permission denied\n", "-1 64\n", "2.0 64\n", "\u0662 64\n"):
        said = price.said_setting(line)
        assert "stood" not in said and "stands" not in said, line
        assert "broken" in said, line


def test_what_is_given_on_holds_nothing_but_digits_when_it_is_written_into_a_command():
    said = price.said_setting("12 64\n")
    assert f"{int(said['stood'])}".isdigit()
