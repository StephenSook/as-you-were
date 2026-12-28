#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""real.py against a virtual server of tests/qemu, for practice before the real one. What a virtual server does not have is left out: the
watchdog of the chipset, the graphics unit and the USB controller. The looks at its memory are smaller, because it has less."""
from pathlib import Path
import subprocess
import sys

import real


def memory(self, number, seconds, *plant):
    """As in real.py, and the look leaves the server 128 MiB and not 2 GiB, or it would not begin on so small a server."""
    path, program = self.folder / f"servermem-{number}.txt", (Path(real.HERE) / "servermem.py").read_text()
    assert program.count("mib + 2048") == 1
    small = self.folder / "servermem-small.py"
    small.write_text(program.replace("mib + 2048", "mib + 128"))
    self.look_at = path, subprocess.Popen(real.reach(self.n, f"nice -n 5 python3 -I - {real.MEMORY} {seconds} {' '.join(plant)}"), stdin=small.open("rb"), stdout=path.open("xb"), stderr=subprocess.STDOUT)


real.Real.memory = memory
real.GRAPHICS, real.USB = None, "no such controller"
real.MEMORY, real.LOOKS_FOR, real.LONGER, real.LOADED = 256, 10, 20, "256M"
real.Real.watchdog = lambda self, *words: real.on(self.n, "echo 'none, this is a virtual server'", 60).strip()

if __name__ == "__main__":
    sys.exit(real.main())
