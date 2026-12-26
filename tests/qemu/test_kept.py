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
    first = "in /run /etc /usr/local/lib;"
    assert first in text
    text = text.replace("/usr/lib/", f"{root}/usr/lib/").replace(first, first.replace(" /", f" {root}/"))
    (root / "kept.sh").write_text(text)
    path = f"{root}/bin:{os.environ['PATH']}"
    done = subprocess.run(["bash", root / "kept.sh", "check"], capture_output=True, text=True, env={**os.environ, "PATH": path})
    return done.returncode, done.stdout.splitlines()


def whole(tmp_path):
    """A server of which kept.sh has nothing to say. Returns the program that hangs our units in."""
    units, generator = tmp_path / "usr/lib/raise/units", tmp_path / "usr/lib/systemd/system-generators/raise"
    for folder in (units, generator.parent, tmp_path / "bin"):
        folder.mkdir(parents=True)
    for unit in written():
        (units / unit).write_text("[Unit]\n")
    # No service runs there, and /keep is as it has to be.
    for name, says in (("systemctl", "0"), ("stat", "root 700")):
        (tmp_path / "bin" / name).write_text(f"#!/bin/sh\necho '{says}'\n")
        (tmp_path / "bin" / name).chmod(0o755)
    # The installer writes it twice, and this is held against the other one.
    for file in (generator, tmp_path / "usr/lib/raise/generator.sh"):
        file.write_text("#!/bin/sh\n")
        file.chmod(0o755)
    assert asked(tmp_path) == (0, [])
    return generator


def test_a_server_without_what_hangs_the_units_in_is_not_protected(tmp_path):
    generator = whole(tmp_path)
    wanted = (1, [f"NOT PROTECTED: {generator} is not there, or is no program: call install.sh once more"])
    generator.chmod(0o644)
    assert asked(tmp_path) == wanted
    generator.chmod(0o755)
    generator.write_text("")
    assert asked(tmp_path) == wanted
    generator.unlink()
    assert asked(tmp_path) == wanted
    generator.mkdir()
    assert asked(tmp_path) == (1, [f"NOT PROTECTED: {generator} is a folder: remove it and call install.sh once more"])


def test_another_program_in_its_place_is_seen(tmp_path):
    generator = whole(tmp_path)
    generator.write_text("#!/bin/sh\nexit 0\n")
    wanted = (1, [f"NOT PROTECTED: {generator} is not the one that install.sh wrote: call it once more"])
    assert asked(tmp_path) == wanted
    (tmp_path / "usr/lib/raise/generator.sh").unlink()
    assert asked(tmp_path) == wanted


def test_the_installer_writes_both():
    text = (INSTALL / "install.sh").read_text()
    assert re.search(r"^for script in .* generator .*; do write \"\$lib/\$script\.sh\" 755 ", text, re.M)
    assert 'write "$generator" 755 < "$here/generator.sh"' in text


def test_a_server_whose_systemd_takes_another_generator_is_not_protected(tmp_path):
    generator = whole(tmp_path)
    for folder in ("run", "etc", "usr/local/lib"):
        other = tmp_path / folder / "systemd/system-generators/raise"
        other.parent.mkdir(parents=True)
        # So a mask is made, and one that points nowhere is there as well.
        for target in ("/dev/null", tmp_path / "nothing"):
            other.symlink_to(target)
            assert asked(tmp_path) == (1, [f"NOT PROTECTED: systemd takes {other} in the place of {generator}: remove it"])
            other.unlink()
    assert asked(tmp_path) == (0, [])
