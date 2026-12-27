# A second Linux behind an IOMMU, under load

Rounds of `tests/rounds/still.sh`, kinds `twice` and `again`, with the IOMMU of AMD that QEMU plays. A virtual server with 4 processors
crashes, its second Linux takes the memory of the dead one (`raise grow`), and then its drive and its second network card work at full
load for 60 s. Each byte is made anew and compared. After that the server crashes again. These are trials and no counted series, no
real server is among them, and no machine ran in them: a stand-in filled the kept memory.

**What was asked.** The cards go on through the tables of the dead Linux. Do they write into memory that something else has now? And
does the server still work at a useful speed?

## The memory

In all 9 rounds no byte came back wrong, no page that is kept was written over or given away, and the kernel had no line about a
refused access.

In two of them, the second round of 24 December 09:24 and the second one of 26 December 11:20, pages of the kept region had changed
before the load, 68 and 4, and the test could not say who had written them. Both are rounds in which the test makes a new stand-in for a
machine: that is 64 pages, and 4 more for what our module writes down about it. Since fefb3e9bc the test gives each stand-in bytes of
its own and names it. The raw files of these two rounds do not show who it was.

## The speed

The rule since 26 December, written before the rounds of that day: after the crash at least half of the speed before it, and never under
1 MiB/s. **Eight of the 9 rounds are WRONG, and they stay WRONG.**

| Round, UTC | Drive before, MiB/s | Drive after, MiB/s | Card before, MiB/s | Card after, MiB/s | Judged |
|---|---|---|---|---|---|
| [`24-0924`](24-0924), again-1 | not measured | 85.0 | not measured | 3.7 | WRONG: the card was under 5 MiB/s, the rule of that day |
| [`24-0924`](24-0924), again-2 | not measured | 116.9 | not measured | 4.2 | WRONG: the same, and 68 pages of the kept region (above) |
| [`24-0934`](24-0934), again-1 | not measured | 31.6 | not measured | 2.1 | WRONG: the card was under 5 MiB/s |
| [`24-0934`](24-0934), again-2 | not measured | 34.4 | not measured | 2.4 | WRONG: the card was under 5 MiB/s |
| [`26-1120`](26-1120), again-1 | 209.7 | 89.8 | 7.3 | 7.3 | WRONG: the drive below half, 43 % |
| [`26-1120`](26-1120), again-2 | 176.6 | 84.8 | 6.0 | 6.2 | WRONG: the drive below half, 48 %, and 4 pages of the kept region (above). There was no place for a next second Linux after it, a fault that 7a78a00db repaired |
| [`26-1310`](26-1310), again-1 | 208.2 | 99.9 | 7.0 | 6.3 | WRONG: the drive below half, 48 % |
| [`26-1647`](26-1647), again-1 | 197.6 | 81.6 | 6.8 | 5.5 | WRONG: the drive below half, 41 % |
| [`26-2110`](26-2110), again-1 | 184.4 | 114.5 | 6.3 | 5.6 | as it has to be, 62 % |

The rule of 24 December asked for 5 MiB/s on the card, a number that was never measured on it. Before the first crash the load ran for
15 s in `26-1120` and for 60 s since then. Today's judge calls the rounds of 24 December not complete, because the speed before the
crash is missing there.

## Why is the drive slower?

After a crash on another processor than the one that the server started with, one is missing until the restart, and a load that needs all of
them gets less by that. So the same load was measured with
three processors on both sides. Both rules were written before their rounds: more than 25 % between the two numbers of a kind means that
they measure nothing and are played once more, with both kept.

**First comparison, `26-1647`, beside the other loads of the test** (four readers of the same drive, one writer of another drive, a
login that takes in zeros). The rule was written at 13:59:33 UTC.

| Drive, MiB/s | One | Two | Middle |
|---|---|---|---|
| before, 4 processors | 197.6 | 172.5 | 185.0 |
| before, 3 processors | 146.1 | 123.5 | 134.8 |
| after, 3 processors | 81.6 | 92.1 | 86.8 |

After the crash 64 % of what three processors got before it. So the missing processor does not explain it alone.

**Second comparison, `26-2110`, beside the other loads and alone.** The rule was written at 17:06:37 UTC.

| Drive, MiB/s, 3 processors | One | Two | Middle |
|---|---|---|---|
| before, beside the other loads | 112.9 | 126.6 | 119.8 |
| after, beside the other loads | 115.0 | 73.8 | measures nothing: too far apart |
| before, alone | 405.8 | 411.7 | 408.7 |
| after, alone | 442.4 | 413.9 | 428.2 |

- **Alone, the drive lost nothing:** 409 MiB/s before the crash and 428 after it, with three processors on both sides.
- Beside the other loads the two numbers after the crash are too far apart. They are played once more, and these stay here.
- Why the load gets less beside the others after a crash is not shown.

## Which programs were played

The hashes of the three programs `raise`, `raise-first` and `raise-state` were not kept by these rounds, and that is a gap. On 27 December a
round of the same test, which is not here, turned out to have played a mix of two of our source trees, because both had been compiled into
one folder. So we looked again at the four rounds of 26 December here and at [the one with UEFI](../uefi), which the same test played.

- What the files show: `build.txt` has the hash of the image of the second Linux, and `raise-first` is in that image. It is the same image
  in `26-1310`, `26-1647`, `26-2110` and the round with UEFI, and another one in `26-1120`. No file of a round shows which `raise` it had, and
  `raise` is the program that does `raise grow`.
- `26-1647`: three programs still lay in the folder in which they had been compiled for it. That they are the ones it played is our word. Made
  anew in a folder of its own from the tree in its `where.txt`, they are the same byte for byte ([`programs.txt`](26-1647/programs.txt), written on 27
  December and so not in `SHA256SUMS`).
- `26-1120`, `26-1310`, `26-2110` and the round with UEFI: that all their programs were made from one tree is our word. We looked at the times
  of the files and builds on the computer that compiled them, and these times are not here.
- `26-2110` says "with changes" behind its tree. The change was in `tests/rounds/still.sh` alone, for the two restart rounds that were
  played with it just before, and not in a program. That too is our word.
- The two of 24 December were not looked at again.

| Rounds | Tree in `where.txt` | A public commit with the same folder `raise/` |
|---|---|---|
| `26-1120` | ac45901c5 | 24c403a05 |
| `26-1310`, with UEFI | 1c9904d56 | 7a78a00db |
| `26-1647` | ea34179ce | 7a78a00db |
| `26-2110` | 0cfe5f605 | c59509e1b |

Since 27 December the test writes the hashes of its programs down (`programs.txt`), and we compile each source tree into a folder of its own.

## What this does not show

- What a real IOMMU, a real drive or a real network card does. QEMU plays all three here.
- An IOMMU of Intel. `raise grow` takes nothing on such a server ([limits](../../../docs/LIMITS.md)).

## Count it again

    python3 tests/rounds/still/count.py results/again/iommu/26-2110/*-1

`busy.txt` of `twice-1` is the load before the first crash, and that of `again-1` the one after it. The comparisons are in `fewer.txt`,
which also has the settings of both Linuxes. `tests/rounds/test_iommu_speed.py` holds the tables against these files.

Taken out of the consoles: one word, the name of an application in Ubuntu's own list of AppArmor profiles, because our check of what
goes into this repository refuses it. `(name)` stands there. `SHA256SUMS` in a folder is from before that.
