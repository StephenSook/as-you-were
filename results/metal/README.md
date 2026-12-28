# Rounds on two rented servers, before there was a product for them

These rounds were made with throwaway programs (`rig/`), not with As You Were itself. Only those of `shut-way`, `cloud-init`, `long-stay`, `storage-memory`, `age` and `login-again` were made with it. They answer questions about real machines that a virtual server cannot answer: what a network card and drives still do after the kernel that owned them has died, how long real drives take to come back, and whether a second Linux finds the machine's memory as the first one left it. What the product does is shown by the rounds of `tests/rounds`, in the other folders of `results/`.

**The servers.** Two of the same kind, 23 December 2026: AMD EPYC 4245P (6 cores, 12 threads), 32 GiB, two NVMe drives as one RAID1 with ext4 on it, an Intel E810 card with two ports (drivers `ice` and `irdma`), Ubuntu 24.04 with its kernel 7.0.0-56-generic. They are `server-a` and `server-b` here.

**A round.** A small virtual machine runs in memory that both kernels leave alone. It counts, answers over the network, writes to a disk in memory, and holds the time. Then the kernel of the server dies: by the crash key, or by a hang that a watchdog ends. A second Linux, loaded before, starts on the same server without a restart and goes on with the machine. A round is right only when the machine goes on, and the timer of each of its processors runs by itself in the lines that it makes after the crash (`rig/strict.py.txt`).

**Work it out again.** `bash results/metal/check.sh` reads the raw files again and prints what these pages say (`check.txt`). It needs only Python.

| Folder | Question | Rounds |
|---|---|---|
| `bus-master` | Can a card or a drive still write into memory after its kernel has died? | 9 |
| `orders-under-way` | What becomes of reads and writes that the drives had when the kernel died? | 6 |
| `drive-times` | When does the first write reach the drives again? | 2 |
| `missed-note` | Is a machine started again when its last state was not saved whole? | 3 |
| `hangs` | Does it also work when the kernel hangs and does not panic? | 5 |
| `avic` | What is needed when a machine's processors run their own interrupt controllers? | 11 |
| `shut-way` | Why does a caller sometimes wait 13 s and not 3, and does the repair end it? (with As You Were itself) | 10 |
| `cloud-init` | Who took the server's network away again after a comeback? (with As You Were itself) | 2 |
| `long-stay` | What is the server like after a comeback, and does anything fill up? (with As You Were itself) | 1 |
| `age` | What becomes of machines that have worked for hours before the crash, and does anything grow? (with As You Were itself) | 1 |
| `login-again` | When can a person log in again after a crash? (with As You Were itself) | 3 |
| `console-module` | Why did a rented server hang at an ordinary restart? (no crash) | 0 |
| `storage-memory` | Why does the storage server take more memory while machines write? (with As You Were itself, no crash) | 0 |

**What was taken out.** `tests/metal/clean.py` made these copies: addresses, hardware addresses, ids of disks and names of the servers are gone, with a word in their place. It takes the version number of the card's firmware package for an address, too. Files with tables of the memory and files that are no text are left out; `left-out.txt` in each round names them with their size. The programs in `rig/` are there to be read, with `.txt` behind their names; as they are they do not run.

**What none of these rounds shows.** One kind of server, one kind of card, one kernel. The machine was small, its monitor was a test program, and the second Linux held a few small programs and no whole system.
