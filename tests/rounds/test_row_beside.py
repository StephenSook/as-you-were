"""Does row.sh hold one old connection from before the row until after it, and put what it heard into the row's folder? The
machine beside the judged one is its real program on loopback. run.py and row.py are played: they have tests of their own."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
# In the place of the server's driver: its words run here.
SERVER = r"""#!/usr/bin/env bash
what=$1; shift 2
export PATH=$FAKE/bin:$PATH
case $what in
  show) echo address=127.0.0.1 ;;
  ssh) bash -c "${*//\/root\/python.disk/$FAKE/disk}" ;;
esac
"""
VX = r"""#!/usr/bin/env bash
echo "$*" | head -1 >> "$FAKE/asked"
case "$1 $2" in
  'network create') echo '{"id": "net_1"}' ;;
  'disk copy') echo '{"id": "dsk_2"}' ;;
  'machine create') [ -z "$NONE" ] || exit 1
    program=${!#}
    [ -n "$DEAF" ] || { "$PYTHON" -I -c "${program//8080/$PORT}" > /dev/null 2>&1 < /dev/null & echo $! > "$FAKE/machine"; }
    echo '{"id": "mch_3"}' ;;
  'port allocate') echo "{\"port\": $PORT}" ;;
  'machine stop') kill "$(cat "$FAKE/machine")" ;;
esac
"""
RUN = r"""import os, pathlib, sys, time
name = sys.argv[sys.argv.index("--run") + 1]
pathlib.Path("words").write_text(" ".join(sys.argv[1:]))
if not os.getenv("NOTHING"):
    pathlib.Path("results", name).mkdir(parents=True)
    pathlib.Path("results", name, "cases.json").write_text("[]")
time.sleep(0.5)
if os.getenv("ENDS"):
    os.kill(int(pathlib.Path(os.environ["FAKE"], "machine").read_text()), 9)
sys.exit(int(os.getenv("CODE", 0)))
"""
ROW = "import pathlib, sys\nprint(pathlib.Path(sys.argv[1], 'old-connection.jsonl').read_text())\nsys.exit(2)\n"


@pytest.fixture
def play(tmp_path):
    """Plays row.sh in a tree of its own. Says its exit code, what it printed and the folder of that tree."""
    if not shutil.which("jq"):
        pytest.skip("jq reads virtax's answers in the server, and is not here")
    rounds, fake = tmp_path / "tree/tests/rounds", tmp_path / "fake"
    (rounds / "next").mkdir(parents=True)
    (fake / "bin").mkdir(parents=True)
    for name in "row.sh", "next/often.py", "next/talk.py":
        shutil.copy(HERE / name, rounds / name)
    for path, text in (rounds / "run.py", RUN), (rounds / "row.py", ROW), (fake / "server.sh", SERVER), \
            (fake / "bin/vx", VX), (fake / "disk", "dsk_1\n"):
        path.write_text(text)
        path.chmod(0o755)
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]

    def go(**words):
        env = dict(os.environ, AYW_SERVER=str(fake / "server.sh"), FAKE=str(fake), PORT=str(port), PYTHON=sys.executable,
                   NONE="", DEAF="") | words
        done = subprocess.run(["bash", rounds / "row.sh", "7", "one", "3"], env=env, capture_output=True, text=True, timeout=90)
        return done.returncode, done.stdout + done.stderr, tmp_path / "tree"
    yield go
    if (fake / "machine").exists():
        subprocess.run(["kill", (fake / "machine").read_text().strip()], capture_output=True)


def heard(tree):
    return json.loads((tree / "results/one/old-connection.jsonl").read_text().splitlines()[-1])


def test_the_connection_goes_through_the_whole_row(play, tmp_path):
    code, said, tree = play()
    counts = heard(tree)
    assert code == 2 and '"asked"' in said, said  # The word of row.py is the last one.
    assert (tree / "words").read_text() == "--rig qemu --suite A --server 7 --row --rounds 3 --takeover --run one"
    assert counts["asked"] == counts["answered"] >= 80 and len(counts["boots"]) == 1, counts
    assert not counts["wrong"] and counts["broke"] is None
    asked = (tmp_path / "fake/asked").read_text().splitlines()
    assert asked[-3:] == ["machine stop mch_3 --force --wait", "machine remove mch_3 --disks all", "network remove net_1"]


def test_a_connection_that_ends_in_the_row_is_seen(play):
    code, said, tree = play(ENDS="1")
    counts = heard(tree)
    assert code == 2 and (counts["wrong"] or counts["broke"] or counts["answered"] < counts["asked"]), counts


def test_a_row_that_failed_is_judged_all_the_same(play):
    code, said, tree = play(CODE="1")
    assert code == 2 and heard(tree)["asked"] > 0


def test_a_computer_without_memory_is_no_verdict(play):
    code, said, tree = play(CODE="75")
    assert code == 75 and heard(tree)["asked"] > 0, said


@pytest.mark.parametrize("words, why", [
    (dict(NONE="1"), "there is no machine beside the judged one"),
    (dict(NOTHING="1", CODE="2"), "run.py ended with 2 before the first crash"),
])
def test_what_is_no_row(play, words, why):
    code, said, tree = play(**words)
    assert code == 2 and f"NOT A ROW: {why}" in said and not (tree / "results").exists(), said


def test_a_machine_that_does_not_answer(play, tmp_path):
    code, said, tree = play(DEAF="1")
    assert code == 2 and "does not answer" in said and not (tree / "words").exists(), said
    assert "machine remove mch_3" in (tmp_path / "fake/asked").read_text()


def test_the_files_of_another_row_stay_as_they_are(play, tmp_path):
    old = tmp_path / "tree/results/one"
    old.mkdir(parents=True)
    code, said, tree = play()
    assert code == 2 and "is there already" in said and not list(old.iterdir()) and not (tree / "words").exists()
