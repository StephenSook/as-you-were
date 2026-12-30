# SPDX-License-Identifier: Apache-2.0
"""repeats.py <file>: which questions reached a machine only when the caller said them again after it was back.

It reads each packets.pcap of a crash in results/, also those in archives, and writes one line for each connection on which
the caller had repeated its open question at least twice. What `waited` is comes later than the crash alone made it: the
machine was back already, and the caller's TCP was still in the pause before its next repeat."""
from pathlib import Path
import json
import subprocess
import sys
import tarfile
from types import SimpleNamespace

import packets

ROOT = Path(__file__).resolve().parents[2]
HEAD = "# capture | build | rig | connection | ms until the machine was back | ms more until it confirmed | how\n"


def waits(found):
    """Of each connection with such a question: its two ports, how long after the question the machine sent something again,
    how long after that it confirmed the question (None if never), whether a repeat was sent in between, and the caller's
    last pause before the machine confirmed it. In ns."""
    told = []
    for ports in sorted({ports for _, _, ports, *_ in found}):
        said = [(number, size, when) for when, sent, of, _, number, _, size in found if sent and size and of == ports]
        numbers = [number for number, _, _ in said]
        if not said or numbers.count(most := max(numbers, key=numbers.count)) < 3:
            continue
        tries = [(when, size) for number, size, when in said if number == most]
        (first, size), (second, _) = tries[:2]
        back = min((when for when, sent, *_ in found if not sent and when > second), default=None)
        heard = min((when for when, sent, of, _, _, confirms, _ in found
                     if not sent and of == ports and when > first and confirms >= most + size), default=None)
        if back is None or heard is None:
            told.append((ports, None, None, False, None))
            continue
        before = [when for when, _ in tries if when < heard]
        told.append((ports, back - first, heard - back, before[-1] > back, before[-1] - before[-2]))
    return told


def captures(names):
    """The name, the bytes and the meta.json of each capture of a crash among these files of the tree. The name of one in an
    archive is that of the archive, a colon, and its folder there."""
    for name in names:
        if name.endswith("-panic/packets.pcap"):
            folder = (ROOT / name).parent
            yield name.removesuffix("/packets.pcap"), (folder / "packets.pcap").read_bytes(), (folder / "meta.json").read_bytes()
        elif name.endswith(".tar.xz"):
            with tarfile.open(ROOT / name) as packed:
                for inside in packed.getnames():
                    if inside.endswith("-panic/packets.pcap"):
                        folder = inside.removesuffix("/packets.pcap")
                        both = [packed.extractfile(f"{folder}/{one}").read() for one in ("packets.pcap", "meta.json")]
                        yield f"{name}:{folder}", *both


def lines(names):
    for name, packed, meta in captures(names):
        meta = json.loads(meta)
        build = (meta.get("provenance") or {}).get("build") or meta.get("virtax", "").split(",")[0]
        told = waits(packets.read(SimpleNamespace(read_bytes=lambda packed=packed: packed)))
        if not told:
            yield f"{name} | {build} | {meta.get('rig')} | - | - | - | no question repeated twice\n"
        for ports, back, more, late, _ in told:
            ms = ("-", "-") if more is None else (round(back / 1e6), round(more / 1e6))
            how = "never confirmed" if more is None else "waited" if late else "at once"
            yield f"{name} | {build} | {meta.get('rig')} | {ports[0]}-{ports[1]} | {ms[0]} | {ms[1]} | {how}\n"


if __name__ == "__main__":
    tracked = subprocess.run(["git", "-C", ROOT, "ls-files", "results"], capture_output=True, text=True, check=True)
    Path(sys.argv[1]).write_text(HEAD + "".join(lines(tracked.stdout.splitlines())), encoding="utf-8")
