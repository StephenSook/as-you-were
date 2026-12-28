# A processor whose two halves have unlike caches. UNCOUNTED

These crashes are not counted, and no number of a text may come from them. Each one was played once, to see whether what
we had read is so.

**What we read.** Before a machine goes on, the second Linux compares what the processor and KVM offer to machines with what
they offered when it was loaded. When something that it compares is not the same, it refuses every machine. KVM also names the caches of the
processor on which it is asked, and the two halves of some processors have unlike ones: a Ryzen 9 9950X3D has 96 MiB of the
third cache in one half and 32 MiB in the other. So the comparison failed when the crash was on the other half than the load.

**On real processors.** `real-processors.txt` has the lines from a public collection of such lists, for a Ryzen 9 9950X3D and
two processors of the generation before, with 32 and 24 threads. The collection does not name those two. Beside the numbers
that each processor has of its own, which we had left out before, two entries differ between the halves of each: the size of
the third cache, in 80000006 and in 8000001D. We had no such processor to crash.

**On a virtual server made so.** Its processors 0 and 1 show the cache that QEMU makes up, 2 and 3 the one of the computer
below. QEMU was given `-cpu host` with two processors, and two more with
`-device host-x86_64-cpu,socket-id=0,die-id=0,core-id=<2 or 3>,thread-id=0,host-cache-info=on`. These halves are less alike
than real ones: six entries differ, and the second Linux names 12 lines, those from before the crash and those from after it.
The second Linux was always loaded by a `raise` that ran on processor 0.

| Build | `raise loaded` on processors 0, 1, 2, 3 | Crash on processor 3, the other half | Crash on processor 1, the same half |
|---|---|---|---|
| 59704e324, the build before the release | yes on all | the machine did not go on, it was started again from its disk | not tried |
| 56b716047 | yes, yes, no, no | the machine did not go on, it was started again from its disk | 2 of 2 machines went on |
| 56b716047 with `raise` and `raise-first` of de53afe1b | yes on all | 1 of 1 machine went on | not tried |

The machine that the script asked after a crash that went well had the boot id from before it, and its uptime had grown. No machine went on with something
wrong: the refusal names the entries that differ.

de53afe1b leaves the leaves that only describe caches out of the comparison. A machine needs none of them from KVM: it gets
the list back that it had, with the caches that it was told of at its start. Tests hold the two halves of a 9950X3D against
each other, and that a lost ability is still refused (`raise/first/src/processor.rs`).

What this does not show: such a processor itself, more than one crash of each kind, and a machine with much to do.

| File | What it is |
|---|---|
| `expected.txt` | what we wrote down before the crashes. "two3a", "gate1a" and "t21x" are the folders of the three builds in the table: 56b716047, 59704e324 and the one with the repair |
| `install-*.txt` | the installation of each build and what `raise` says on each processor |
| `crashes.txt` | the three crashes without the repair, in the order of the clock |
| `crash-repaired.txt` | the crash with it |

`raise status` says the same as `raise loaded` in `install-*.txt`, three times on each processor. After the installation of
56b716047 the second Linux had been loaded on processor 2 or 3, so there the yes and the no lie the other way round.

"error: no such machine" in `crashes.txt` is a fault of the script. It kept the machine's id in a file that was not on the drive
yet when the server crashed. So the boot id after the first two crashes was not asked, and that those machines were started
again from their disks is what `vx machine list` says. For the same reason the third crash met two machines, one of them new.
`crashes.txt` does not name the builds: the first and the third crash are of 56b716047, the second is of 59704e324.

Played on 26 December 2026 from 00:44 to 00:54 UTC.
