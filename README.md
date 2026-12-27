# As You Were

When a virtax server crashes, the machines on it should carry on where they were: same memory, same open connections, same confirmed writes. This branch still holds an older build, on virtax v0.1.18. The newer one is on the page linked below.

**State on 27 December 2026: it works, and this page is behind.** When the server's Linux panics, a second Linux takes over, and the machine goes on with its memory and its open connections. The whole page comes to this branch with the release. Until then, look on side branches:

- [The whole page as it stands now](https://github.com/StephenSook/as-you-were/tree/suite/front#readme), with the code of our build, its raw files and its tests. Its commands run in a clone of that branch: `git clone -b suite/front https://github.com/StephenSook/as-you-were.git` <!-- not a result: a link and a command -->

- [100 crashes of a rented server's Linux, under four kinds of load](https://github.com/StephenSook/as-you-were/blob/suite/front/results/rented-4/README.md). The machine went on in 100 of 100, with its connections and every write that it had confirmed. [The plan](https://github.com/StephenSook/as-you-were/blob/suite/front/results/rented-4/before.md) was public before the first crash. <!-- not a result: the page behind the link has the files -->
- [A Postgres COMMIT whose answer crashed the server's Linux](https://github.com/StephenSook/as-you-were/blob/suite/front/results/commit/README.md), on virtual servers. The same connection still had the row in 20 of 20 rounds, and so did the drive. With virtax alone it was 0 of 5. <!-- not a result: the page behind the link has the files -->
- [Ten crashes of one virtual server with no restart in between](https://github.com/StephenSook/as-you-were/blob/suite/again-1/results/again/README.md). The machine ran on each time, on the same two connections. <!-- not a result: the page behind the link has the files -->

**No custom kernel.** The server keeps its Ubuntu kernel, and the second Linux starts from that same kernel file in `/boot`. Our kernel code is in virtax's own kernel module. The installer sets memory aside for the machines and for the second Linux, which takes a restart, and Secure Boot has to be off. So far machines are protected on one kernel build only, `7.0.0-56-generic` of Ubuntu 24.04. More are being tried. [How it is installed](https://github.com/StephenSook/as-you-were/blob/suite/again-1/docs/INSTALL.md) <!-- not a result: what the installer does, and a limit -->

The table below belongs to the older build on this branch, so its right column stays empty here. The newer build's results are on the pages linked above.

## What a crash does

<!-- made by tests/rounds/arms.py readme -->

| When the server's Linux crashes           | with virtax alone | with As You Were        |
|-------------------------------------------|-------------------|-------------------------|
| The open connection is                    | reset, silent     | not in this release yet |
| The machine                               | starts anew       | not in this release yet |
| A value that was only in its memory is    | gone              | not in this release yet |
| Seconds until it answers a new connection | 19.6 to 185.3     | not in this release yet |
| Rounds counted                            | 16                | not in this release yet |

<!-- end of what arms.py made -->

Silent: after the server's new Linux had answered a new connection, the old one got neither an answer nor a reset for two minutes or longer.

Every round has its raw files in `results/plain-*` and `results/try-*`, and `./try check` counts them again, also on a Mac or on Windows. The round `results/plain-calm`, without a crash, kept all three: so it is the crash that takes them.

## Try it

On an x86-64 Linux computer with KVM:

```
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try
```

1. `./try` names everything that this computer lacks, all at once, and asks before it repairs it.
2. It makes a virtual server with Linux 7.0 and virtax v0.1.18, exactly as its makers publish it.
3. It starts a machine there, and a caller outside talks to it over one connection.
4. It makes the server's Linux panic, waits until it is up again, and shows what became of the machine.

It asks for 5 GB of free memory and 8 GB of disk. <!-- not a result: estimates, rounded up, see docs/LIMITS.md -->
On a boxd machine its steps took 393 seconds together, from nothing. <!-- fact: try-from-nothing-3 -->
Most of that is making the server, which is done once; after that a round takes about a minute. `time.txt` in `results/try-boxd-3` says of which commit that is, `screen.txt` shows each step.

`./try forget` takes the server away again. It leaves the packages that it installed, your membership in the group `kvm` and the files that it loaded: it says where those are, and which two commands take the others back. On a computer that cannot do it, `./try` prints how to rent one that can.

### Without a computer of your own

1. Fork this repository on GitHub, and allow its workflows under **Actions**.
2. Choose **try** on the left, then **Run workflow**.
3. The page of the run ends with one line that says what came out: "./try ended with 0, the control ran", or why there is no result.

Ten such jobs took between 4.2 and 13.3 minutes. <!-- fact: try-public-shortest, try-public-longest -->
All ten ended with a round that counts: `results/ten-github-2.txt`. They ran in this repository. The workflow needs no secret and no right but to read, so it should run in a fork as well, which was not tried.

## What is new

virtax is its makers' work. New here since 23 December 2026 is everything outside `virtax/`, and every change to `virtax/` after the import commit named in `docs/VIRTAX-IMPORT.md`.

## Limits

`./try` was run on Ubuntu 24.04 with processors by AMD and Intel, not on another Linux. Ten of its rounds ran on ten fresh public computers of GitHub: `results/ten-github.txt`. Its servers are virtual computers: `docs/LIMITS.md` says what that leaves out, and gets a line with each part that comes in.
