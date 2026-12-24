"""The usual starts of a test server with kept memory in its console file: how the start before ended, how old the virtual
computer was (kvm-clock counts from when it was made), whether that memory can have held a file system, and whether the
kept disk was mounted. A new computer has empty memory. So has, for us, one whose start before was without kept memory.
It reads console.txt.xz beside it, and starts.tsv is what it prints."""
import collections
import lzma
from pathlib import Path
import re

text = lzma.open(Path(__file__).with_name("console.txt.xz")).read().decode(errors="replace")
starts = [re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", part).replace("\r", "")
          for part in re.split(r"(?=\[    0\.000000\] Linux version )", text)[1:]]
rows = []
kept = False  # did the usual start before have kept memory?
for number, start in enumerate(starts):
    line = re.search(r"Command line: (.*)", start)
    if not line or "elfcorehdr" in line[1]:
        continue
    before_kept, kept = kept, bool(re.search(r"memmap=\S+!", line[1]))
    if not kept:
        continue
    end = starts[number - 1][-4000:] if number else ""
    before = ("restart" if re.search(r"reboot: (Restarting system|machine restart)", end) else
              "off" if "reboot: Power down" in end else "crash" if "Kernel panic" in end else "unclear")
    clock = re.search(r"setting system clock to (\S+)", start)
    age = re.search(r"kvm-clock: using sched offset of (\d+) cycles", start)
    disk = ("MISSING" if "Timed out waiting for device" in start else
            "mounted" if len(re.findall(r"\(pmem0\): mounted", start)) >= 2 else "not seen")
    old = int(age[1]) / 1e9  # every start has to say it
    memory = "new computer" if old < 10 else "kept" if before_kept else "first with kept memory"
    rows.append((clock[1] if clock else "?", before, old, memory, disk))
print(len(starts), "starts in the file,", len(rows), "of them usual ones with kept memory")
print("time\tbefore\tage in 10^9 cycles\tmemory\tkept disk")
for clock, before, old, memory, disk in rows:
    print(clock, before, f"{old:.1f}", memory, disk, sep="\t")
for (memory, disk), count in sorted(collections.Counter(row[3:] for row in rows).items()):
    print(f"{count} starts: {memory}, {disk}")
