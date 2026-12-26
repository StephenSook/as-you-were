"""The installer is alone on a server, so it has the number of virtax's release itself. It has to be the one of virtax/.
And it tells before it changes anything that machines on this processor cannot be kept."""
from pathlib import Path
import hashlib
import os
import re
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
PREFLIGHT = ROOT / "raise/install/preflight.sh"
PROCESSOR = ROOT / "raise/install/processor.sh"


def release():
    return re.search(r"^version (\S+)$", (ROOT / "tests/qemu/virtax.txt").read_text(), re.M).group(1)


def test_the_list_of_a_folder_has_each_program_of_ours(tmp_path):
    install = (ROOT / "raise/install/install.sh").read_text()
    ours = re.search(r"^ours=\((.*)\)$", install, re.M)
    asks = re.search(r"^listed\(\) \{\n.*?^\}$", install, re.M | re.S)

    def listed(names):
        lines = (f"{hashlib.sha256(name.encode()).hexdigest()}  {name}\n" for name in names)
        (tmp_path / "release").write_text("".join(lines))
        text = f"set -euo pipefail\nprograms=$1\n{ours[0]}\n{asks[0]}\nlisted"
        return subprocess.run(["bash", "-c", text, "-", tmp_path], check=False).returncode == 0

    programs = ours[1].split()
    assert len(programs) == 5
    for name in programs:
        (tmp_path / name).write_text(name)
    # Not all of virtax's lie in that folder, and the list has them too.
    assert listed([*programs, "virtax-worker"])
    for name in programs:
        assert not listed([other for other in programs if other != name] + ["virtax-worker", f"{name}-more"]), name
    (tmp_path / "raise-net").write_text("another one")
    assert not listed(programs)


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


@pytest.mark.parametrize("words, right", [
    ("", True), ("mem_encrypt=off", True), ("mem_encrypt=on", False), ("mem_encrypt=on quiet mem_encrypt=on", False),
    ("mem_encrypt=off mem_encrypt=on", False), ("mem_encrypt=on mem_encrypt=off", True),
])
def test_encrypted_memory_is_seen_also_when_the_word_is_there_twice(tmp_path, words, right):
    lines = re.findall(r"^(?:encryption=|need encryption ).*$", PREFLIGHT.read_text(), re.M)
    assert len(lines) == 2
    (tmp_path / "cmdline").write_text(f"root=/dev/vda1 {words} ro\n")
    text = "\n".join(['need() { shift 2; "$@"; }', *lines]).replace("/proc/cmdline", '"$1"')
    ended = subprocess.run(["bash", "-uo", "pipefail", "-c", text, "-", tmp_path / "cmdline"], check=False)
    assert (ended.returncode == 0) == right


def answer(tmp_path, function, **words):
    """What one of the script's functions says of the server whose files are in tmp_path."""
    text = re.search(rf"^{function}\(\) \{{\n.*?^\}}", PREFLIGHT.read_text(), re.M | re.S).group()
    return subprocess.run(["bash", "-uo", "pipefail", "-c", f"{text}\n{function}"], check=True,
                          env=os.environ | {"SEEN": str(tmp_path)} | words, capture_output=True, text=True).stdout.strip()


@pytest.mark.parametrize("files, said", [
    ({"lockdown": "[none] integrity confidentiality\n", "lsm": "x"}, "[none]"),
    ({"lockdown": "none [integrity] confidentiality\n", "lsm": "x"}, "[integrity]"),
    ({"lsm": "x"}, "[none]"), ({"lockdown": "", "lsm": "x"}, "unknown"), ({}, "unknown"),
])
def test_a_lock_that_nothing_tells_of_is_not_taken_for_none(tmp_path, files, said):
    folder = tmp_path / "sys/kernel/security"
    folder.mkdir(parents=True)
    for name, text in files.items():
        (folder / name).write_text(text)
    assert answer(tmp_path, "lockdown").split(",")[0] == said


@pytest.mark.parametrize("value, said", [
    (None, "not there"), (b"\x06\0\0\0\0", "0"), (b"\x06\0\0\0\1", "1"), (b"", "unknown"),
])
def test_a_firmware_that_does_not_answer_is_not_taken_for_an_open_one(tmp_path, value, said):
    folder = tmp_path / "sys/firmware/efi/efivars"
    folder.mkdir(parents=True)
    if value is not None:
        (folder / "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c").write_bytes(value)
    assert answer(tmp_path, "secure_boot").split(",")[0] == said


@pytest.mark.parametrize("keeps, needed", [("machines", ["virtax-vmm", "virtax-worker"]), ("connections", ["virtax-ingress"])])
def test_the_programs_of_virtax_that_another_build_made_are_named_and_those_that_are_missing(tmp_path, keeps, needed):
    here, ours = tmp_path / "usr/local/bin", tmp_path / "ours"
    here.mkdir(parents=True)
    ours.mkdir()
    listed = {"raise": b"r", "virtax-ingress": b"i", "virtax-vmm": b"v", "virtax-worker": b"w", "virtax_host": b"h"}
    (ours / "release").write_text("".join(f"{hashlib.sha256(text).hexdigest()}  {name}\n" for name, text in listed.items()))
    # Not every server needs all of them, and what is not virtax's comes with the installation.
    def said():
        return answer(tmp_path, "strangers", programs=str(ours), keeps=keeps).splitlines()

    assert said() == [f"{name}: not there" for name in needed]
    for name in needed:
        (here / name).write_bytes(listed[name])
    (here / "raise").write_bytes(b"older")
    assert said() == []
    (here / needed[-1]).write_bytes(b"older")
    assert said() == [f"{needed[-1]}: of another build than these programs"]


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
