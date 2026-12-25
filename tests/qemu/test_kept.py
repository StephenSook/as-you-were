"""raise/install/kept.sh looks for every unit that raise/install/install.sh writes, and for what hangs them in."""
from pathlib import Path
import os
import re
import subprocess

INSTALL = Path(__file__).resolve().parents[2] / "raise/install"
LIST = r"^for unit in ([^;\n]+); do\n"


def words(text):
    # The lists are written with the shell's braces.
    return subprocess.run(["bash", "-c", f"printf '%s\\n' {text}"], check=True, capture_output=True, text=True).stdout.split()


def written():
    text = (INSTALL / "install.sh").read_text()
    names = re.findall(r'^ *write "\$lib/units/([^"]+)"', text, re.M)
    listed = re.search(LIST + r'.*\n  write "\$lib/units/\$unit"', text, re.M)
    return [name for name in names if name != "$unit"] + words(listed[1])


def test_each_unit_that_is_written_is_looked_for():
    units = written()
    assert "keep.mount" in units and "raise-net.service" in units
    looked = re.search(LIST + r'  if \[ ! -s "/usr/lib/raise/units/\$unit" \]', (INSTALL / "kept.sh").read_text(), re.M)
    assert sorted(words(looked[1])) == sorted(units)


def asked(root):
    """What kept.sh says of a server whose files are below this folder."""
    text = (INSTALL / "kept.sh").read_text()
    assert "/usr/lib/raise/units/" in text
    (root / "kept.sh").write_text(text.replace("/usr/lib/", f"{root}/usr/lib/"))
    path = f"{root}/bin:{os.environ['PATH']}"
    done = subprocess.run(["bash", root / "kept.sh", "check"], capture_output=True, text=True, env={**os.environ, "PATH": path})
    return done.returncode, done.stdout.splitlines()


def test_a_server_without_what_hangs_the_units_in_is_not_protected(tmp_path):
    units, generator = tmp_path / "usr/lib/raise/units", tmp_path / "usr/lib/systemd/system-generators/raise"
    for folder in (units, generator.parent, tmp_path / "bin"):
        folder.mkdir(parents=True)
    for unit in written():
        (units / unit).write_text("[Unit]\n")
    # No service runs there, and /keep is as it has to be.
    for name, says in (("systemctl", "0"), ("stat", "root 700")):
        (tmp_path / "bin" / name).write_text(f"#!/bin/sh\necho '{says}'\n")
        (tmp_path / "bin" / name).chmod(0o755)
    generator.write_text("#!/bin/sh\n")
    generator.chmod(0o755)
    assert asked(tmp_path) == (0, [])
    wanted = (1, [f"NOT PROTECTED: {generator} is not there, or is no program: call install.sh once more"])
    generator.chmod(0o644)
    assert asked(tmp_path) == wanted
    generator.chmod(0o755)
    generator.write_text("")
    assert asked(tmp_path) == wanted
    generator.unlink()
    assert asked(tmp_path) == wanted
