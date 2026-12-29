"""What raise/image/build.sh packs: a kernel without the module msr still gets an image, because most servers need none."""
from pathlib import Path
import shutil
import subprocess

import pytest

BUILD = Path(__file__).resolve().parents[2] / "raise/image/build.sh"
MODPROBE = """#!/bin/bash
name=${!#}
case $name:%s in
  msr:missing) echo "modprobe: FATAL: Module msr not found" >&2; exit 1 ;;
  msr:built-in) echo "builtin msr" ;;
  *) echo planted > "%s/$name.ko"; echo "insmod %s/$name.ko " ;;
esac
"""


@pytest.mark.parametrize("msr", ["module", "built-in", "missing"])
def test_msr_is_packed_only_where_it_is_a_module(tmp_path, msr):
    programs, modules = tmp_path / "programs", tmp_path / "modules"
    programs.mkdir()
    modules.mkdir()
    shutil.copy(BUILD, programs)
    # Installed, the script finds this one beside it. This server keeps no machines, so the image has nothing of KVM.
    (programs / "role.sh").write_text("echo connections\n")
    (programs / "modprobe").write_text(MODPROBE % (msr, modules, modules))
    (programs / "modprobe").chmod(0o755)
    shutil.copy("/bin/true", tmp_path / "first")
    (programs / "readelf").write_text("#!/bin/sh\n")
    (programs / "readelf").chmod(0o755)
    image = tmp_path / "image"
    done = subprocess.run(["bash", str(programs / "build.sh"), "--first", str(tmp_path / "first"), "--out", str(image), "--kernel", "7"],
                          env={"PATH": f"{programs}:/usr/bin:/bin:/usr/sbin:/sbin"}, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    names = subprocess.run(["cpio", "-t", "--quiet"], stdin=image.open("rb"), capture_output=True, text=True).stdout.split()
    assert {"init", "modules/nd_pmem.ko", "modules/sp5100_tco.ko"} <= set(names)
    assert ("modules/msr.ko" in names, "modules/msr" in names) == (msr == "module",) * 2
