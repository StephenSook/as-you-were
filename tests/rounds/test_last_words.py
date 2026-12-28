"""The command of docs/INSTALL.md that shows what a dead Linux said last, and the one crash after which it was tried."""
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SHOWN = ROOT / "results/last-words"
KEPT = "/keep/raise/words.json"
# The dead Linux and the one after it both begin to count at 0, and only the first one had run for so long.
OF_THE_DEAD = re.compile(r"\[ +33\.\d{6}\] ")


def page():
    return (ROOT / "docs/INSTALL.md").read_text(encoding="utf-8")


def said():
    return (SHOWN / "said.txt").read_text(encoding="utf-8").splitlines()


def missing(words, console):
    """The lines of the dead Linux that only one of the two has. A console drops spaces at the end of a line."""
    words, console = ([line.rstrip() for line in lines if OF_THE_DEAD.match(line)] for lines in (words, console))
    return [line for line in words if line not in console] + [line for line in console if line not in words]


def test_the_command_prints_the_lines_of_the_file(tmp_path):
    command, = re.findall(r"`(python3 -c '[^`]*words\.json[^`]*)`", page())
    assert command.count(KEPT) == 1
    kept = tmp_path / "words.json"
    kept.write_text(json.dumps(dict(boot="a", reason="Kernel panic - not syncing: a \"planted\" one", lines=said())), encoding="utf-8")
    done = subprocess.run(["sh", "-c", command.replace(KEPT, str(kept))], capture_output=True, text=True)
    assert done.returncode == 0 and done.stdout.splitlines() == said(), done.stderr


def test_the_page_shows_the_beginning_of_what_was_printed():
    block, = re.findall(r"^  ```\n(  \[ +33\..*?)^  ```$", page(), re.M | re.S)
    lines = [line[2:] for line in block.splitlines()]
    assert lines == [line.rstrip() for line in said()[: len(lines)]] and any("Call Trace:" in line for line in lines)


def test_the_trace_is_whole():
    lines, console = said(), (SHOWN / "console.txt").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 33 and "sysrq: Trigger a crash" in lines[0] and lines[-1].endswith(" </TASK>")
    assert missing(lines, console) == []
    # With any one line left out it says so, on both sides.
    for at in range(len(lines)):
        assert missing(lines[:at] + lines[at + 1:], console) == [lines[at].rstrip()]
    assert missing(lines, console[1:]) == [lines[0]]
