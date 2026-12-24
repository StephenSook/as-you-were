"""The installer is alone on a server, so it has the number of virtax's release itself. It has to be the one of virtax/.
And it tells before it changes anything that machines on this processor cannot be kept."""
from pathlib import Path
import os
import re
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
PREFLIGHT = ROOT / "raise/install/preflight.sh"
PROCESSOR = ROOT / "raise/install/processor.sh"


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


@pytest.mark.parametrize("flags, reason", [
    ("fpu svm constant_tsc nonstop_tsc xsave", ""),
    ("fpu vmx constant_tsc nonstop_tsc xsave", "only machines on AMD processors are kept, and this one has no svm: A B-1"),
    ("fpu svm_lock constant_tsc nonstop_tsc xsave", "only machines on AMD processors are kept, and this one has no svm: A B-1"),
    ("fpu svm constant_tsc xsaves", "the processor has no nonstop_tsc xsave: A B-1"),
])
def test_only_processors_whose_machines_can_be_kept(tmp_path, flags, reason):
    (tmp_path / "proc").mkdir()
    # With two processors, as Linux writes them.
    one = f"processor\t: 0\nmodel name\t: A B-1\nflags\t\t: {flags}\nvmx flags\t: vnmi\nbugs\t\t:\n\n"
    (tmp_path / "proc/cpuinfo").write_text(one * 2)
    ended = subprocess.run(["bash", PROCESSOR, "check"], check=False, env=os.environ | {"SEEN": str(tmp_path)},
                           capture_output=True, text=True)
    assert (ended.returncode, ended.stdout) == ((1, f"NOT PROTECTED: {reason}\n") if reason else (0, ""))
