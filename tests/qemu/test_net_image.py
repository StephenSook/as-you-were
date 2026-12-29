"""How raise/net/image.sh has the second Linux look for its network cards: one port after the other, whatever card it is."""
from pathlib import Path
import os
import subprocess

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "raise/net/image.sh"
# Stand-ins for the programs of a server. A driver needs a module of its own before it, as real ones do.
MODPROBE = """#!/bin/sh
case " $* " in *" --dry-run "*) exit 1 ;; esac
for name in "$@"; do case $name in --*) ;; *) echo "insmod ROOT/mods/needed-by-$name.ko"; echo "insmod ROOT/mods/$name.ko" ;; esac; done
"""


def server(root, cards):
    """A server with these cards, each by its name with its driver. One whose driver begins with "part:" leaves a part of it to that one."""
    script = SCRIPT.read_text(encoding="utf-8")
    for place in ("/proc/sys/", "/sys/", "/etc/systemd/", "/lib/firmware/"):
        assert place in script, place
    script = script.replace("/proc/sys/", "@/").replace("/sys/", f"{root}/sys/").replace("@/", f"{root}/proc/sys/")
    script = script.replace("/etc/systemd/", f"{root}/etc/systemd/").replace("/lib/firmware/", f"{root}/lib/firmware/")
    for folder in ("sys/fs/bpf/virtax-net", "sys/class/net/lo", "proc/sys/net/core", "bin", "lib", "mods"):
        (root / folder).mkdir(parents=True)
    (root / "proc/sys/net/core/default_qdisc").write_text("fq_codel\n")
    (root / "lib/libc.so.6").write_text("")
    programs = dict(modprobe=MODPROBE, modinfo="#!/bin/sh\n", ldd="#!/bin/sh\necho ' ROOT/lib/libc.so.6 (0x1)'\n")
    for name in ("ip", "nft", "sysctl", *programs):
        (root / "bin" / name).write_text(programs.get(name, "#!/bin/sh\n").replace("ROOT", str(root)))
        (root / "bin" / name).chmod(0o755)
    modules = {"geneve", "dummy", "veth", "tun", "nf_tables"}
    for name, driver in cards.items():
        device = root / "sys/class/net" / name / "device"
        for at, one in [(device, driver)] + ([(device.parent / "phydev", driver[5:])] if driver.startswith("part:") else []):
            one = one.removeprefix("part:")
            (root / "sys/module" / one).mkdir(parents=True, exist_ok=True)
            (at / "driver").mkdir(parents=True)
            (at / "driver/module").symlink_to(root / "sys/module" / one)
            modules.add(one)
    for one in modules:
        (root / f"mods/{one}.ko").write_text("")
        (root / f"mods/needed-by-{one}.ko").write_text("")
    (root / "image.sh").write_text(script, encoding="utf-8")
    (root / "raise-net").write_text("")
    return root


def loaded(root):
    """What the second Linux loads, in this order, each with its words."""
    done = subprocess.run(["bash", root / "image.sh", "--program", root / "raise-net", "--out", root / "out"], capture_output=True, text=True,
                          env={**os.environ, "PATH": f"{root}/bin:{os.environ['PATH']}"})
    assert done.returncode == 0, done.stderr
    lines = (root / "out/modules/raise-net").read_text().splitlines()
    assert len(lines) == len(set(lines)) and lines[1] == "geneve.ko"
    return lines


@pytest.mark.parametrize("cards", (
    dict(enp1s0f0np0="ice", enp1s0f1np1="ice"),
    dict(enp1s0="ice"),
    dict(enp1s0f0="ice", enp1s0f1="ice", enp2s0="ixgbe", enp3s0="part:tg3"),
), ids=("two-ports", "one-port", "several-cards"))
def test_no_card_is_looked_for_beside_another(tmp_path, cards):
    lines = loaded(server(tmp_path, cards))
    assert {f"{driver.removeprefix('part:')}.ko" for driver in cards.values()} <= set(lines), "each with no word behind it"
    assert not [line for line in lines if "async_probe" in line]


def test_a_server_without_a_card_of_its_own_has_only_what_virtax_needs(tmp_path):
    assert loaded(server(tmp_path, {}))[-1] == "nf_tables.ko"
