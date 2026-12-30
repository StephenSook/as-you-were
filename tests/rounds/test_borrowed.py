# SPDX-License-Identifier: Apache-2.0
"""The processor rounds (cpu.sh) borrow steps of still/server.sh. Do they bring every file that such a step asks for?

A step of the other test got two programs more once, and the next processor round ended before its crash."""
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROUNDS = (HERE / "cpu.sh").read_text()
STEPS = (HERE / "still/server.sh").read_text()


def missing(rounds, steps):
    """The files that the borrowed steps ask for and a server of these rounds does not get, each with its step."""
    borrowed = set(re.findall(r"bash /root/cpu/server\.sh (\w+)", rounds))
    packs = re.findall(r'tar -C "\$work" -c (install .*?)\|', rounds, re.S)
    folder = re.search(r'mkdir "\$to/plant"\n\s*cp (.*) "\$to/plant/"', rounds)
    folder = folder[1] if folder else ""
    assert borrowed and packs
    for step in sorted(borrowed):
        text = re.search(rf"^  {step}\).*?^    ;;$", steps, re.M | re.S)[0]
        for file in sorted(set(re.findall(r"(?:\./|plant/)[\w.-]+", text))):
            name = file.removeprefix("./")
            if name.startswith("plant/"):
                there = f'"$here/still/{name[6:]}"' in folder and all("plant" in pack.split() for pack in packs)
            else:
                there = all(name in pack.split() for pack in packs)
            if not there:
                yield step, file


def test_the_borrowed_steps_find_their_files():
    assert not list(missing(ROUNDS, STEPS))


def test_a_file_that_is_not_brought_is_named():
    for file, less in {
        "plant/grown.py": ROUNDS.replace(' "$here/still/grown.py"', ""),
        "plant/door.py": ROUNDS.replace(' "$here/still/door.py"', ""),
        "./raise-state": ROUNDS.replace(" raise-state", "", 1),
    }.items():
        assert less != ROUNDS, file
        assert ("module", file) in missing(less, STEPS)
    assert ("module", "plant/new.py") in missing(ROUNDS, STEPS.replace("plant/door.py absent", "plant/new.py"))
