# When an interrupt of the dead Linux is never ended

Added on 29 December 2026, after this page was written: on the real server the case came up once more, in the trial of 969a6ec05115 (public as fb0fea232ff3, the same tree), the build that I hand in. It ended the interrupt, and the machines went on ([`rented-11`](../rented-11/README.md)). The first sentence below on what it cost me is corrected: it said "in 4 of 4 tries", and that was more than I know. [`counted.py`](counted.py) and [`counted.txt`](counted.txt) came later too: they count the planted crashes below from the files in `module/`, for the pages that name them. Nothing else below this line has changed. <!-- not a result: one crash, on the page named here -->

A network card or a drive interrupts a processor when it has something for it. When that comes while a Linux dies, it is not taken, and it waits in the processor's local APIC. The next Linux starts on the same processor and gets it. Linux 7.0 can be left with one such interrupt that it never ends. Until it is ended, that processor gets no other interrupt with a number up to 0x3f: none from the network cards, the serial port, or some of the drives.

On 28 December 2026 the second Linux of a real server stopped in its own start four times, each time at a second crash, on processor 0 and under load, and its machines were lost. One of the four shows such an interrupt. The other three left no log, so whether it stopped them is not known ([the count](../rented-11/README.md#the-crash-with-the-stuck-interrupt)). **The build 969a6ec05115 ends what is left, as the first act of its first program. With the fault planted, a build without that, b7be05f6d0e3, lost its machine at the first crash in 5 of 5 tries, and 969a6ec05115 held it through 15 of 15 crashes.** <!-- not a result: uncounted runs, their files are here -->

**On the real server the repair is not shown yet.** Five rounds there with b52297dfcc85, an earlier form of it, held 10 of 10 crashes, but the case did not come up in any of them. <!-- not a result: uncounted rounds, their files are not here --> All builds here are lab commits, not public under these ids.

## What happens, step by step

This is what the real server's log says with a build that only looks and writes down ([the lines](lab-3/lost-with-the-build-that-says-more.txt), e713605ff5), beside the source of Linux 7.0.14.

| Time in the new Linux | Line in its log | What it means |
|---|---|---|
| 0.029814 s | `spurious 8259A interrupt: IRQ3.` | Linux lets interrupts in. Number 0x33 was waiting. Linux still takes 0x30 to 0x3f for those of an old chip, the 8259 (`init_IRQ`). It tells that chip that 0x33 is over, not the local APIC |
| 0.081773 s | `spurious 8259A interrupt: IRQ1.` | Linux sets up the local APIC and ends what is left there, once (`apic_clear_isr`). In that moment 0x31, which waited behind 0x33, comes in and goes the same way |
| 0.081777 s | `APIC: Stale ISR: ...00020000,00000000` | Linux looks again, finds 0x31, says so and goes on |

The comment at that place says that nothing new can come, because interrupts are off. On the first processor they are on by then.

With one interrupt waiting nothing is lost: it is ended once, and that is enough. On that server two comebacks from a crash on processor 0 had one, and both were whole.

**What it looked like from outside.** The serial port was silent, both network ports sent nothing, and requests to a drive from that processor were answered after 30 s, when the driver gave up waiting. The other processors were fine. After 181 s the build that looks gave up. Then it ended 0x31, once: in the second after that the timer, the serial port, both network ports and both drives were heard again. <!-- not a result: one try, read in the file above -->

**The same cause, another picture.** Without the word `no_timer_check` on the second Linux's line, Linux ends itself at that point: the old timer's number, 0x30, is held back too, and Linux wants to see it tick. That is how the real server's row was lost. With two waiting interrupts planted, 16489dd1d84f ended in a virtual server with the same panic at the same place ([its console](built-in/join-113-two-without-kvm/console.txt)). <!-- not a result: one run -->

## What the repair does

- The first program looks at the local APIC before anything else, and ends one interrupt after the other until none is left (`raise/first/src/apic.rs`). It says what it found after each crash, on the console and in `/keep/raise/wakes.jsonl`.
- It cannot end one that the new Linux is serving. A program runs only when no interrupt is being served.
- **It goes to each processor that runs.** A program can see only the local APIC of its own processor on most servers. The second Linux is told to start one processor (`maxcpus=1`), and I had taken that for granted. But when the dead Linux ended on the second thread of a core, Linux 7.0 miscounts and starts several (`cpuhp_bringup_cpus_parallel`). On the real server that were 7, in 6 of 6 such starts. <!-- not a result: counted in 17 comebacks of uncounted rounds -->
- It gives up after 256 ends on a processor and names the interrupt that stays. The 256 count ends for all numbers together.
- `no_timer_check` stays, because Linux looks at the timer before any program runs ([`dead-timer`](../dead-timer/)).

## The fault, planted

`two.c` is a small kernel module. When a Linux of the test server crashes, it leaves the numbers that I name waiting in the local APIC of that processor. Then `tests/chain/chain.sh` crashes the server, with one machine and two connections. The test server's own log then shows the same three lines as the real one's, first for 0x35 and then for 0x31 ([after.txt](module/969a6ec05-two/after.txt)).

**Drives behind a module driver** (SATA in the virtual test, NVMe on the real server). Folder [`module`](module/):

| Commit | Waiting | Local APIC | Crashes held | Left for the first program | Longest silence |
|---|---|---|---|---|---|
| b7be05f6d0e3 | 0x31 and 0x35 | x2APIC | 0 of 5 tries, one crash each | | |
| b7be05f6d0e3 | 0x31 | x2APIC | 5 of 5 | it does not look | 4,326 ms |
| b7be05f6d0e3 | none | x2APIC | 5 of 5 | it does not look | 3,856 ms |
| b52297dfcc85 | 0x31 and 0x35 | x2APIC | 5 of 5 | 0x31, each time | 4,612 ms |
| b52297dfcc85 | 0x31 and 0x35 | xAPIC, as on the real server | 5 of 5 | 0x31, each time | 4,084 ms |
| b52297dfcc85 | 0x31 | x2APIC | 5 of 5 | nothing, each time | 3,821 ms |
| b52297dfcc85 | none | x2APIC | 5 of 5 | nothing, each time | 3,838 ms |
| 969a6ec05115 | 0x31 and 0x35 | x2APIC | 5 of 5 | 0x31, each time | 3,917 ms |
| 969a6ec05115 | 0x31 and 0x35 | xAPIC, as on the real server | 5 of 5 | 0x31, each time | 4,002 ms |
| 969a6ec05115 | 0x31 and 0x35 | xAPIC, two cores with two threads each | 5 of 5, four of them with three processors when the first program began | 0x31 on processor 0, each time | 3,405 ms |
| 969a6ec05115 | 0x31 | x2APIC | 5 of 5 | nothing, each time | 2,122 ms |
| 969a6ec05115 | none | x2APIC | 5 of 5 | nothing, each time | 2,300 ms |

<!-- not a result: uncounted rows, their files are in module/ -->

A single try counts as lost when the machine did not answer within 60 s. One more start of the xAPIC row of b52297dfcc85 is not in the table: before its first crash I switched its server off myself, with another test. <!-- not a result: read in the files of module/ -->

**The first program on another processor.** Two cores with two threads each, crashes on second threads, xAPIC, 0x31 and 0x35 waiting. Where the first program begins is Linux's choice. So I made two test-only builds in which it begins on processor 1 ([the change](first-program-elsewhere.patch), never a release). Folder [`elsewhere`](elsewhere/):

| Commit, with that change | Crashes held | What the first program said |
|---|---|---|
| b52297dfcc85 | **0 of 1** | `no interrupt of the dead Linux was left in it`. It had looked at the wrong processor |
| 969a6ec05115 | 5 of 5 | 0x31 was left on processor 0 and ended, each time. In four of the five it had looked at three processors |

The last look at that server, `elsewhere/969a6ec05/checks.txt`, says that a line is not in the kernel's log. That was a mistake in my check, which the later rows have repaired. <!-- not a result: uncounted rows, their files are in elsewhere/ -->

**A drive driver that is a part of the kernel** (`virtio_blk`). Folder [`built-in`](built-in/):

| Commit | Waiting | Crashes held |
|---|---|---|
| 16489dd1d84f | 0x31 and 0x35 | 0 of 1, and 0 of 1 on a server that does not see KVM |
| b7be05f6d0e3 | 0x31 and 0x35 | 0 of 6 tries, one crash each, one of them with xAPIC |
| b7be05f6d0e3 | 0x31 | 3 of 3 |
| b7be05f6d0e3 | 0x41 and 0x45 | 3 of 3: these are not numbers of the old chip, and Linux ends them |
| b424c7bf20a6, the first form of the repair | 0x31 and 0x35 | **0 of 1**: the first program came too late |

<!-- not a result: uncounted rows, their files are in built-in/ -->

## What this does not show

- **A server whose drive's driver is built into the kernel.** There the first program comes too late. In a virtual server with `virtio_blk`, which Ubuntu builds in, the repair lost the planted case too. A build that says more shows how far that second Linux came: to `Stale ISR`, and then nothing more ([its console](built-in/looking-two/console.txt)). No program ran. What it waited for I have not seen; I think it is the first read of the drive. Without planting I have not seen the fault on a virtual server.
- **The repair on a real server, in the case that it is for.** See above. The drives there are NVMe, and no row here has those.
- Which card had 0x31 and 0x33, and why the real server lost only the second crash after a usual start. Later crashes on processor 0 were whole there.
- A kernel that keeps the local APIC's registers from programs (`CONFIG_IO_STRICT_DEVMEM`). There the first program says that it does not know, and goes on.

On a server that reaches its local APIC by numbers (x2APIC), the first program uses Linux' module `msr`, and Linux then marks itself as tainted when an interrupt is ended.

## The files

| File | What is in it |
|---|---|
| `lab-3/` | The console of the real server's lost comeback, the lines about this |
| `two.c`, `two.sh`, `qemu-sata` | The module that plants the fault, the round around it, and QEMU with SATA drives and with threads |
| `module/`, `elsewhere/`, `built-in/` | A folder for each row, with the commit in its name: the count of each crash, both counters' words, what the server said after it, and the lines of its console about this |
| `first-program-elsewhere.patch` | The change of the test-only builds |

Addresses of servers are taken out. The programs are as they ran, but for the names of folders and the licence line of `two.c`.
