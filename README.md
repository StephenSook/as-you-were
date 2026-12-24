# As You Were

When a virtax server crashes, the machines on it should carry on where they were: same memory, same open connections, same confirmed writes. This repository builds that on virtax v0.1.19.

**State: in work since 23 December 2026.** On one kind of virtual server it works: after 11 of 13 crashes a machine with two processors went on, with its memory, its open connections and every confirmed write, and two judges written in two languages say so. The other two crashes count for nothing, because the measurement had a gap. Three crashes before these, with earlier builds, did not bring the whole machine back (`results/vx/README.txt`). The caller waited 1,362 to 4,680 ms. The raw files are in `results/vx`, and `python3 tests/rounds/again.py results/vx` asks both judges again.

Not shown yet: a real server, and a crash with virtax v0.1.19, because in these rounds our changes were on v0.1.18. `./try` shows only what is lost today. Results appear on this page only when a file in `results/` shows them.

## What a crash does

<!-- made by tests/rounds/arms.py readme -->

| When the server's Linux crashes           | with virtax alone | with As You Were        |
|-------------------------------------------|-------------------|-------------------------|
| The open connection is                    | reset             | not in this release yet |
| The machine                               | starts anew       | not in this release yet |
| What was only in its memory is            | gone              | not in this release yet |
| Seconds until it answers a new connection | 19.6 to 25.0      | not in this release yet |
| Rounds counted                            | 5                 | not in this release yet |

<!-- end of what arms.py made -->

Every round has its raw files in `results/plain-*` and `results/try-*`, and `./try check` counts them again, also on a Mac or on Windows. The round `results/plain-calm`, without a crash, kept everything: so it is the crash that takes it.

## Try it

On an x86-64 Linux computer with KVM:

```
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try
```

1. `./try` names everything that this computer lacks, all at once, and asks before it repairs it.
2. It makes a virtual server with Linux 7.0 and virtax v0.1.18, exactly as its makers publish it.
3. It starts a machine there, and a caller outside talks to it over one connection.
4. It makes the server's Linux panic, waits until it is up again, and shows what became of the machine.

It needs 5 GB of free memory and 8 GB of disk, and loads 1.1 GB. On a boxd machine with 8 processors its steps took 274 seconds together, and 533 seconds in another run, in which making the server's disk took three times as long: `screen.txt` in `results/try-boxd` and `results/try-boxd-2` shows each step. Most of that is making the server, which is done once; after that a round takes about a minute. `./try forget` takes the server away again. On a computer that cannot do it, `./try` prints how to rent one that can.

## What is new

virtax is its makers' work. New here since 23 December 2026 is everything outside `virtax/`, and every change to `virtax/` after the import commit named in `docs/VIRTAX-IMPORT.md`. How it works is in `docs/DESIGN.md`, and who can read and change what in `docs/SECURITY.md`.

## Limits

`./try` was run on Ubuntu 24.04 with processors by AMD, not on Intel and not on another Linux. Its servers are virtual computers: `docs/LIMITS.md` says what that leaves out, and gets a line with each part that comes in.
