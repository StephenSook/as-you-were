# SPDX-License-Identifier: Apache-2.0
"""The lines for ufw that a rented server is given are those that the page names, and none is for another card."""
from pathlib import Path
import re
import subprocess

import pytest

ROOT = Path(__file__).parents[2]
SCRIPT, PAGE = ROOT / "tests/metal/ufw.sh", ROOT / "docs/METAL-CLUSTER.md"


def said(*words):
    return subprocess.run(["bash", SCRIPT, *words], capture_output=True, text=True, timeout=10)


def test_each_server_gets_what_the_page_says():
    rows = re.findall(r"^\| ([1-4](?: and [1-4])?) \| `(ufw [^`]+)` \|", PAGE.read_text(encoding="utf-8"), re.M)
    page = sorted((int(server), line.replace("<card>", "priv0")) for servers, line in rows for server in servers.split(" and "))
    assert page == sorted((n, line) for n in range(1, 5) for line in said(str(n), "priv0").stdout.splitlines())
    assert len(page) == 6


def test_each_line_can_be_taken_back():
    for n in range(1, 5):
        given, back = (said(str(n), "priv0", *words).stdout for words in ((), ("back",)))
        assert back.count(" delete ") == len(back.splitlines()) and back.replace(" delete ", " ") == given


@pytest.mark.parametrize("words", [(), ("5", "priv0"), ("0", "priv0"), ("1",), ("1", "priv0; reboot"), ("1", ""), ("1", "priv0", "bak")])
def test_other_words_give_no_line(words):
    run = said(*words)
    assert run.returncode == 2 and not run.stdout
