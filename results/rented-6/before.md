# Plan of up to ten crashes of a rented server, some of them with no restart in between, written down before the first one

This page is a plan. It says nothing about how the crashes end. `order.txt` has each crash with its wait and its processor. `what.txt` has the SHA-256 of the build and of each program. Both files and this page are committed before the first crash.

**What is asked.** After a crash the second Linux runs the machines on. Is the server then ready for the next crash by itself, without a restart, and does nothing write into its memory afterwards? On our virtual servers it was so. On this rented server the build before this one did not do it: after each of ten crashes on 27 December 2026 `raise status` said no, and named two devices of the processor as the reason. (Their plan is `results/rented-5` on the branch `wip/ten-plan`. Neither of the two results pages is public yet.) This build has a repair for both devices.

**Why this needs the real server.** One of the two is AMD's security processor. Linux gives it a ring in memory, and it reaches that ring past the bus and past the IOMMU (`tee_alloc_ring` in `drivers/crypto/ccp/tee-dev.c` of Linux 7.0). The build believes that this processor has let go of the dead Linux's ring when its driver says "tee enabled". Memory that then changes by itself would show that this is false. Our virtual servers have no such processor.

## The three parts

Each part begins with a usual start of the server, and has one machine and two connections from another server.

1. **First look:** two crashes, no restart between them.
2. **The control that has to fail:** two crashes, with the word `off` in `/etc/raise/grow`. That switches off what is tested here. The first crash has to be held as always. Then `raise status` has to stay at no for 300 seconds. With the second crash the machine and both connections have to be lost. If they are not, this test cannot tell one from the other, and the result says so.
3. **The row:** six crashes, no restart between them.

That is ten. A crash that was ordered counts, whatever came of it. None is made again and none is added. There is a trial of all the programs before, without a crash.

## What happens at each crash

- The server's Linux panics by `echo c > /proc/sysrq-trigger` on the processor that was drawn. The hardware's own watchdog runs before that, so that a server that hangs starts again.
- The machine is asked every 50 ms over one connection, and it speaks every 100 ms by itself over the other one. It writes each line to its disk before it sends it. It looks at 80 MiB of its own memory every 5 seconds.
- From one crash to the next 430 to 470 seconds pass, or more when the readings take longer.

## What is read after each crash

1. **The security processor.** What the kernel's log says of its driver `ccp`, with the time. The words that count are "tee enabled".
2. **`raise status`,** once a second from the comeback on, with the time of each change.
3. **Memory, in two places.**
   - In the machine: the 80 MiB above.
   - In the server itself: a program takes 8 GiB of the second Linux's memory, fills it, and looks at all of it again and again for 300 seconds. The second Linux wakes with 2,958 MiB. So at least 5,234 MiB of the 8 GiB were the dead Linux's memory. <!-- not a result: calculated from the size of the second Linux's memory --> A card that still writes where the dead Linux told it to would write there, and not into the region with the machines. This is not done after a crash of the control.

Both looks were made to fail once without a crash: one byte was changed on purpose in each place, and each look found it.

## What counts as held

A crash is held when all of this is so:

- one start of the machine and one start of its program;
- the same two connections as before the first crash of the part;
- no line missing, none twice, and each line on the machine's disk;
- no wrong page in the machine and none in the 8 GiB;
- `raise status` says yes within 240 seconds after the panic, without help.

Two programs count. One is the loop that orders the crashes. The other one, `tests/hundred/count.py`, reads only the files that were written. When they do not agree, the part is not held.

`tests/rounds/next/whole.py` says beside that what the server itself got back: memory, processors, drives and cards. That is told for each crash and ends nothing.

**When it ends.** At the first part that does not come as written here. Then nothing more is ordered, and the parts that were not played are named as not played. The last order is given before 29 December 2026, 21:00 UTC, because the server is rented until a fixed hour.

## What is known before

- **11 of 12 processors.** When a second Linux wakes on another processor than the one the server started with, that one stays out until the next restart. The processor that panics is drawn, so most of these Linuxes will have 11 of 12.
- **What this cannot show.** Six crashes in a row are not independent of each other, so no percentage is given. The look at 8 GiB finds a write into those 8 GiB, in those 300 seconds. It does not see the first seconds after the comeback, nor the rest of the memory.

## The programs

The commit has a test for crashes in a row, `tests/chain/chain.py`. As it stands it refuses a real server, because it opens the machine's port to everybody. So there is a program `real.py`. It takes that test, `tests/hundred`, `tests/rounds` and `tests/metal` of the commit without a change, and does these things in another way:

1. The server is that of `tests/metal/server.sh`, not a virtual one.
2. The machine's port is open for the one address of the server that asks. The run ends before a crash when virtax answers with another one.
3. The hardware's watchdog runs before each crash and is stopped after it.
4. The waits are 430 to 470 seconds, and 60 before the first crash of a part. The processor is one of 12.
5. `ccp` and each change of `raise status` are written down with their times. The 240 seconds are asked of `raise status`.
6. `servermem.py` looks at the server's memory, also after the last crash.
7. The control uses the word `off`, and takes it away at its end.
8. No crash is ordered after the last hour, none after the tenth, and none when the program `raise` on the server is not the one in `what.txt`.
9. After a loss, the packed folders of virtax' worker are not fetched.
10. Before each crash a new mark has to be heard on the server's console. Until it is, nothing is crashed, for at most 15 minutes.

`real.sh` starts it, with `tests/hundred/panics.py` beside it, and then the second count.

Of the files in `what.txt` these are not public when this plan is published: `real.py`, `real.sh`, `servermem.py`, `tests/chain/chain.py` and `tests/rounds/next/whole.py`. `tests/hundred/loop.py` and `tests/rounds/elsewhere.py` are newer than the public ones. The other six files of the tests are the public ones, byte for byte.
