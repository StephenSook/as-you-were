"""raise/install/kept.sh looks for every unit that raise/install/install.sh writes."""
from pathlib import Path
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
