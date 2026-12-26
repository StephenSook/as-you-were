# SPDX-License-Identifier: Apache-2.0
"""The row of crashes in ../chain, without a server."""
from pathlib import Path
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "chain"))
import chain  # noqa: E402

SHELL = HERE.parent / "chain/chain.sh"


def test_the_seed_alone_says_when_the_crashes_come_and_on_which_processor():
    plan = chain.plan(2027, 10)
    assert plan == chain.plan(2027, 10) and plan[:4] == chain.plan(2027, 4) and plan != chain.plan(2028, 10)
    assert all(chain.PAUSES[0] <= pause <= chain.PAUSES[1] and 0 <= processor < chain.PROCESSORS for pause, processor in plan)


@pytest.mark.parametrize("crashed, way", [([], chain.Incomplete), ([1], chain.Loss)])
def test_a_server_that_is_not_protected_is_not_crashed(crashed, way):
    row = chain.Row.__new__(chain.Row)
    row.args, row.crashed = chain.argparse.Namespace(what="run", rounds=3), crashed
    row.loaded = lambda: (["NOT PROTECTED: nothing waits"], False, 20.0)
    row.falls = lambda *_: pytest.fail("it was crashed")
    with pytest.raises(way, match="not protected before crash 2"):
        row.round(2, 0, 1)


def played(folder, what, ended, second, whole, crashes=2):
    """chain.sh with stand-ins for all that it calls."""
    parts = {
        "qemu/server.sh": f"echo console={folder}/console",
        "hundred/panics.py": "import sys, time\nopen(sys.argv[1], 'x').write('0 1 A\\n' * %d)\ntime.sleep(60)\n" % crashes,
        "hundred/count.py": f"import sys\nprint({second!r})\nsys.exit({int('LOST' in second)})\n",
        "chain/chain.py": f"import os, sys\nos.mkdir(sys.argv[2])\nsys.exit({ended})\n",
        "rounds/next/whole.py": f"import sys\nassert sys.argv[1] == 'judge' and sys.argv[3] == '{crashes}'\nsys.exit({whole})\n",
        "chain/chain.sh": SHELL.read_text(),
        "console": "",
    }
    for name, text in parts.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, newline="\n")
    return subprocess.run(["bash", folder / "chain/chain.sh", what, "1", folder / "row"], capture_output=True, text=True, timeout=30)


THREE = "LOST: the machine\nLOST: asks\nLOST: listens"


@pytest.mark.parametrize("what, ended, second, whole, good", [
    ("run", 0, "held", 0, True),
    ("run", 1, "held", 0, False),
    ("run", 0, "LOST: asks", 0, False),
    ("run", 0, "held", 1, False),
    # chain.py ends with 0 when a control came as it had to.
    ("control", 0, THREE, 0, True),
    ("control", 0, "held", 0, False),
    ("control", 0, "LOST: the machine\nLOST: asks", 0, False),
    ("control", 1, THREE, 0, False),
])
def test_a_row_is_good_only_when_all_three_counts_are(tmp_path, what, ended, second, whole, good):
    done = played(tmp_path, what, ended, second, whole)
    assert (done.returncode == 0) == good, done.stdout + done.stderr
