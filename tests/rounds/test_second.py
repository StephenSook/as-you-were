"""second.sh hands raise's own scripts to the server, one by one. A script that got a new file beside it needs that file
there too, and a round that lacks one does not even start."""
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).parent
# Stands for the login on the server: it keeps what is handed over, and stops before the image is made.
SERVER = r"""
set -euo pipefail
cd "$1"
n=1 server=none SMALL=$1/raise-net
. "$2"
on() {
  case $1 in
    "cat > '/root/small/"*) name=${1##*/}; cat > "small/${name%\'}" ;;
    *kexec_crash_size*) cat > /dev/null; echo 1 ;;
    'bash -s') cat > steps; return 1 ;;
  esac
}
! second_ready <<< 'exit 0'
"""


def test_the_server_gets_every_file_that_the_scripts_need(tmp_path):
    (tmp_path / "raise-net").write_text("the program")
    (tmp_path / "small").mkdir()
    subprocess.run(["bash", "-c", SERVER, "-", tmp_path, HERE / "second.sh"], check=True)
    there = {file.name: file.read_text() for file in (tmp_path / "small").iterdir()}
    called = set(re.findall(r"[\w-]+\.sh\b", (tmp_path / "steps").read_text()))
    assert {"image.sh", "build.sh", "small.sh"} <= called
    beside = {name for text in there.values() for name in re.findall(r'\$here/(?:[\w.-]+/)*([\w.-]+)', text)}
    assert "devices" in beside
    assert called | beside <= set(there)
