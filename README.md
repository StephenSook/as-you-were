# As You Were

When a virtax server crashes, the machines on it should carry on where they were: same memory, same open connections, same confirmed writes. This repository builds that on virtax v0.1.18.

**State: in work since 23 December 2026.** What runs so far is the other half of the proof: a real virtax server that crashes for real, and a caller outside who sees what is lost today. That a machine goes on after the crash does not run yet. Results appear on this page only when a file in `results/` shows them.

## Try it

On an x86-64 Linux computer with KVM:

```
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try
```

1. `./try` names everything that this computer lacks, all at once, and asks before it repairs it.
2. It makes a virtual server with Linux 7.0 and virtax v0.1.18, exactly as its makers publish it.
3. It starts a machine there, and a caller outside talks to it over one connection.
4. It makes the server's Linux panic, waits until it is up again, and shows what became of the machine.

It needs 5 GB of free memory and 8 GB of disk, and loads 1.1 GB. On a boxd machine with 8 processors and without QEMU and jq it took 4 min 40 s, and 8 min 53 s in another run, when Ubuntu's server for packages of a fixed day was slow: `screen.txt` in `results/try-boxd` and `results/try-boxd-2` shows each step. Most of that is making the server, which is done once; after that a round takes about a minute. `./try forget` takes the server away again. On a computer that cannot do it, `./try` prints how to rent one that can.

## What a crash does today

This is virtax v0.1.18 without any change of ours, the control that everything here is measured against:

| Round | Open connection | Value in the machine's memory | Raw files |
|---|---|---|---|
| Server crashes, 3 of 3 rounds | reset | gone, the machine starts from zero | `results/plain-1`, `plain-2`, `plain-3` |
| Nothing planted, 1 round | kept | kept | `results/plain-calm` |

`./try check results/plain-1 results/plain-2 results/plain-3` counts them again from the raw files.

## What is new

virtax is its makers' work. New here since 23 December 2026 is everything outside `virtax/`, and every change to `virtax/` after the import commit named in `docs/VIRTAX-IMPORT.md`.

## Limits

`./try` was run on Ubuntu 24.04 with processors by AMD, not on Intel and not on another Linux. Its servers are virtual computers: `docs/LIMITS.md` says what that leaves out, and gets a line with each part that comes in.
