# Plan of eight more crashes of the rented server, six of them in a row, written down before the first one

This page is a plan. It says nothing about how the crashes end. `order.txt` has each crash with its wait and its processor. `what.txt` has the SHA-256 of the build and of each program. Both files and this page are committed before the first crash.

**What is asked.** The question of [`results/rented-6`](../rented-6/README.md) once more: after a crash, is the server ready for the next one by itself, without a restart, and does nothing write into its memory afterwards? That series was stopped after two of its ten crashes, because the second one showed a fault in my code. A device that the second Linux had kept off the bus was not on the list for the next Linux, and got its driver there. This is a build with a repair for that. Its first two crashes stay in `results/rented-6` and are not counted here.

**Why this needs the real server.** My virtual servers have neither AMD's security processor nor the graphics unit of this processor. The first one is given a ring in memory by its physical address. The kernel's source says why: "We need actual physical address instead of DMA address, since Trusted OS running on AMD Secure Processor will map this region" (`drivers/crypto/ccp/tee-dev.c` of Linux 7.0, lines 33 and 34). The second one cannot be reset after a crash.

## The two parts

Each part begins with a usual start of the server, and has one machine and two connections from another server.

1. **The row:** six crashes, no restart between them.
2. **The control that has to fail:** two crashes, with the word `off` in `/etc/raise/grow`. That switches off what is tested here. The first crash has to be held as always. Then `raise status` has to stay at no for 300 seconds. With the second crash the machine and both connections have to be lost. If they are not, this test cannot tell one from the other, and the result says so.

That is eight, and with the two of `results/rented-6` ten. A crash that was ordered counts, whatever came of it. None is made again and none is added. There is a trial of all the programs before, without a crash.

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
4. **Each device on the bus:** its driver, and whether it may write into memory by itself. In a Linux after a crash, "kept off the bus" in `raise status` names the devices that could not be reset.
5. **What stays away of the server's memory,** and why (`/run/raise/left.json`), and the line of `raise status` about pieces that are in use. I expect the same 483.6 MiB after the second crash and after each later one, and a little more in use. This is told and ends nothing. <!-- not a result: what I expect, from the two crashes of rented-6 and from calculation -->

Both looks were made to fail once without a crash: one byte was changed on purpose in each place, and each look found it.

## What counts as held

A crash is held when all of this is so:

- one start of the machine and one start of its program;
- the same two connections as before the first crash of the part;
- no line missing, none twice, and each line on the machine's disk;
- no wrong page in the machine and none in the 8 GiB;
- a device that one Linux of the part kept off the bus has no driver and no bus in any later one;
- in the row, from the second crash on, these three are so in the second Linux:
  - `/sys/bus/pci/devices/0000:07:00.0/driver_override` (the graphics unit) says `off-until-the-restart`;
  - its driver `amdgpu` wrote no line about it into the kernel's log;
  - the USB controller 0000:07:00.4 is alive: the log has no "HC died" of it;
- `raise status` says yes within 240 seconds after the panic, without help.

Two programs count. One is the loop that orders the crashes. The other one, `tests/hundred/count.py`, reads only the files that were written. When they do not agree, the part is not held.

`tests/rounds/next/whole.py` says beside that what the server itself got back: memory, processors, drives and cards. That is told for each crash and ends nothing.

**When it ends.** At the first part that does not come as written here. Then nothing more is ordered, and the parts that were not played are named as not played. The last order is given before 29 December 2026, 21:00 UTC, because the server is rented until a fixed hour.

## What is known before

- **11 of 12 processors.** When a second Linux wakes on another processor than the one the server started with, that one stays out until the next restart. The processor that panics is drawn, so most of these Linuxes will have 11 of 12.
- **What this cannot show.** Six crashes in a row are not independent of each other, so no percentage is given. The look at 8 GiB finds a write into those 8 GiB, in those 300 seconds. **It cannot see the first 10 seconds or so after each panic.** The second Linux has to be there first, and then the memory has to be filled. In `results/rented-6` the driver of the graphics unit started and failed in just these seconds. That is why the conditions on the devices are asked of the kernel's log, which begins with that Linux. The rest of the memory is not looked at either.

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
11. After each crash all of `raise status`, `left.json`, `grow.json`, the state of each device on the bus and the kernel's log are kept. They are read after the look at the memory, so a driver that comes late is seen too.
12. The conditions on the devices above are asked there, and end the row when one is not so.

`real.sh` starts it, with `tests/hundred/panics.py` beside it, and then the second count.

Of the files in `what.txt` these are not public when this plan is published: `real.py`, `real.sh`, `servermem.py`, `tests/chain/chain.py` and `tests/rounds/next/whole.py`. `tests/hundred/loop.py` and `tests/rounds/elsewhere.py` are newer than the public ones. The other six files of the tests are the public ones, byte for byte.
