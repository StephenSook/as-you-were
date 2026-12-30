#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""On the new server, before anything on it is changed: what kind of server it is. It only reads.

  look.py server    the block for server.txt, without addresses, serial numbers and ids
  look.py json      server.json, filled in from the same look. A person reads it before it is public

The network card is the one of the default route, with all ports of the same driver. The graphics unit is a display controller of AMD that
sits in the processor, and its USB controller is the last one on the same slot; both are null when there is none."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

PCI = Path("/sys/bus/pci/devices")


def said(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=30).stdout
    except OSError:
        return ""


# The words of a boot line whose values say nothing of whose server it is. Of every other word only the name is shown.
SAID = re.compile(r"(BOOT_IMAGE|memmap|crashkernel|panic|kho|console|consoleblank|quiet|splash|ro|rw|nomodeset|nousershstk|mitigations|iommu|amd_iommu|intel_iommu|"
                  r"iommu\.\w+|net\.ifnames|biosdevname|transparent_hugepage|hugepages|hugepagesz|isolcpus|nohz_full|processor\.max_cstate|idle|pci|pcie_aspm|raid|"
                  r"nvme_core\.\w+|mpt3sas\.\w+|init_on_alloc|init_on_free|numa_balancing|nmi_watchdog|audit|apparmor|security|vga|raise\.\w+)$")


def clean(line):
    """The boot line without what belongs to this one server: ids of disks and arrays, addresses, names, and words of the provider."""
    return " ".join(word if SAID.match(word.partition("=")[0]) and not re.search(r"(?i)uuid|[0-9a-f]{8}[:-]|\d+\.\d+\.\d+\.\d+", word)
                    else word.partition("=")[0] + "=(left out)" if "=" in word and re.fullmatch(r"[\w.-]+", word.partition("=")[0]) else "(left out)" for word in line.split())


def devices(kind):
    """The devices of the bus whose class begins so."""
    return sorted(d.name for d in PCI.iterdir() if (d / "class").read_text().startswith(kind))


def threads():
    """How many processors there are, and how many of them are the first thread of their core."""
    all_ = [p for p in Path("/sys/devices/system/cpu").iterdir() if re.fullmatch(r"cpu\d+", p.name)]
    first = {re.split(r"[,-]", (p / "topology/thread_siblings_list").read_text().strip())[0] for p in all_}
    return len(all_), len(first)


def card():
    way = re.search(r"\bdev (\S+)", said("ip", "-o", "route", "show", "default"))
    if not way:
        return None, None, None
    driver = Path(f"/sys/class/net/{way[1]}/device/driver").resolve().name
    names = sorted(n.name for n in Path("/sys/class/net").iterdir() if (n / "device/driver").exists() and (n / "device/driver").resolve().name == driver)
    return driver, sorted({Path(f"/sys/class/net/{n}/device").resolve().name for n in names}), names


def settings():
    processors, first = threads()
    driver, ports, names = card()
    graphics = [d for d in devices("0x03") if (PCI / d / "vendor").read_text().strip() == "0x1002"]
    usb = [d for d in devices("0x0c03") if graphics and d.rsplit(".", 1)[0] == graphics[0].rsplit(".", 1)[0]]
    return dict(processors=processors, first_threads=first, card_driver=driver, card_ports=ports, card_names=names, graphics=graphics[0] if usb else None, usb=usb[-1] if usb else None,
                last_begin=1798739100, last_order=1798740000, most_crashes=100, filled_in=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))


def server():
    wanted = r"^(Model name|Vendor ID|CPU\(s\)|Thread\(s\) per core|Core\(s\) per socket|Socket\(s\)|CPU family|Model|Stepping|Virtualization|NUMA node\(s\)):"
    print(f"== {datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}, as it was delivered, before anything was changed")
    print("\n".join(line for line in said("lscpu").splitlines() if re.search(wanted, line)))
    print(re.search(r"MemTotal:.*", Path("/proc/meminfo").read_text())[0])
    print("board:", " ".join((Path("/sys/class/dmi/id") / n).read_text().strip() for n in ("sys_vendor", "product_name", "bios_version") if os.access(Path("/sys/class/dmi/id") / n, os.R_OK)))
    print("drives:\n" + said("lsblk", "-d", "-o", "NAME,SIZE,ROTA,MODEL", "-e", "7").rstrip())
    shown = [part for part in re.split(r"\n(?=\S)", said("lspci", "-nnk")) if re.search(r"^\S+ [^\[]*\[(02|01|03|0c03)", part)]
    print("devices:\n" + "\n".join(line for part in shown for line in part.splitlines() if not line.startswith("\t") or "driver in use" in line))
    print("system:", re.search(r'PRETTY_NAME="(.*)"', Path("/etc/os-release").read_text())[1], "| kernel", os.uname().release, os.uname().version)
    print("boot line:", clean(Path("/proc/cmdline").read_text().strip()))
    print("firmware:", "UEFI" if Path("/sys/firmware/efi").is_dir() else "BIOS", "|", " ".join(said("mokutil", "--sb-state").split()) or "no word on Secure Boot")
    print("queues of the card:", {n: len(list(Path(f"/sys/class/net/{n}/queues").glob("rx-*"))) for n in card()[2] or []})


if __name__ == "__main__":
    server() if sys.argv[1:] == ["server"] else print(json.dumps(settings(), indent=2)) if sys.argv[1:] == ["json"] else sys.exit(__doc__)
