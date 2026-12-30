"""raise/install/install.sh writes a file only when it differs, and its mode is a part of it."""
from pathlib import Path
import re
import subprocess

INSTALL = Path(__file__).resolve().parents[2] / "raise/install"


def written(state, file, mode, text):
    """The function `write` of the installer on one file: its exit code, and whether it calls that a change."""
    function = re.search(r"^write\(\) \{.*?^\}\n", (INSTALL / "install.sh").read_text(), re.M | re.S)[0]
    script = f'set -euo pipefail\nstate=$1 changed=0\n{function}\nwrite "$2" "$3"\necho "$changed"\n'
    done = subprocess.run(["bash", "-c", script, "write", state, file, mode], input=text, capture_output=True, text=True)
    return done.returncode, done.stdout.strip()


def test_a_file_that_is_right_is_left_alone(tmp_path):
    file = tmp_path / "file"
    assert written(tmp_path, file, "755", "a program\n") == (0, "1")
    before = file.stat()
    assert (oct(before.st_mode & 0o777), file.read_text()) == ("0o755", "a program\n")
    assert written(tmp_path, file, "755", "a program\n") == (0, "0")
    assert file.stat().st_ino == before.st_ino
    assert written(tmp_path, file, "755", "another\n") == (0, "1")
    assert file.read_text() == "another\n"


def test_a_program_that_lost_its_mode_gets_it_back(tmp_path):
    file = tmp_path / "generator"
    written(tmp_path, file, "755", "a program\n")
    file.chmod(0o644)
    # systemd starts no generator that is no program, so this has to count as a change: it reads its units again then.
    assert written(tmp_path, file, "755", "a program\n") == (0, "1")
    assert oct(file.stat().st_mode & 0o777) == "0o755"


def test_a_folder_in_the_place_of_a_file_stops_the_installer(tmp_path):
    file = tmp_path / "generator"
    file.mkdir()
    code, _ = written(tmp_path, file, "755", "a program\n")
    assert code != 0 and not list(file.iterdir())
