"""The installer is alone on a server, so it has the number of virtax's release itself. It has to be the one of virtax/."""
from pathlib import Path
import re
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
PREFLIGHT = ROOT / "raise/install/preflight.sh"


def release():
    return re.search(r"^version (\S+)$", (ROOT / "tests/qemu/virtax.txt").read_text(), re.M).group(1)


@pytest.mark.parametrize("version, fits", [
    ("{}", True), ("{}+ayw.0123456789ab", True), ("", False), ("0.0.1", False), ("{}1", False), ("1{}", False),
    ("{}+ayw.0123456789abc", False), ("{}+other", False), ("{}\n0.0.1", False),
])
def test_only_this_release_and_our_builds_of_it(version, fits):
    # The two lines of the script that decide, with the version that a server would have.
    lines = re.findall(r"^(?:wanted=|fits\(\)).*$", PREFLIGHT.read_text(), re.M)
    assert len(lines) == 2
    ended = subprocess.run(
        ["bash", "-c", "\n".join(["version=$1", *lines, "fits"]), "-", version.format(release())], check=False)
    assert (ended.returncode == 0) == fits
