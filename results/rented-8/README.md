# Eight crashes of a second rented server in a row, with the build that I want to hand in

Added on 29 December 2026: the build that I hand in is [a later one](../rented-11/README.md) now. And the fault of the network card's driver, below, came once more, in a trial of a later build. [What is known of it now](../../docs/LIMITS.md#a-fault-in-the-driver-ice). Nothing below this line has changed.

A real server crashed eight times, one crash after the other, and was not restarted in between. **In 8 of 8 the machine went on**, with the same memory and on the same two connections. <!-- fact: rented-8-row-held --> **Each time the server was ready for the next crash by itself, 7.0 to 8.6 seconds after the panic.** <!-- fact: rented-8-row-protected -->

When the server's Linux crashes, a second Linux that waits in its memory takes over and runs the virtual machine on. I call that a comeback. Here each comeback also had to put the next second Linux in place, without a restart.

Then the same test with that last step switched off: **the machine and both connections were lost with the second crash,** as they have to be. <!-- fact: rented-8-control-lost -->

**This does not mean that it always works.** About 80 minutes before the first crash, in another test, one comeback of this same server with this same build failed, and its machines were lost ([below](#the-comeback-that-failed-before-this-series)).

It is another server than the one of [`results/rented-7`](../rented-7/README.md), of the same kind. The build is the one that I want to hand in, commit `16489dd1d84f`.

| Crash of the row | Order, UTC on 28 December 2026 | On processor | Ready again after | The caller that asks heard nothing for | The one that listens |
|---|---|---|---|---|---|
| 1 | 13:37:07 | 11 of 12 | 8.4 s | 1,753 ms | 1,724 ms |
| 2 | 13:44:21 | 0 of 11 | 7.6 s | 3,392 ms | 2,475 ms |
| 3 | 13:51:47 | 10 of 11 | 7.2 s | 1,893 ms | 1,951 ms |
| 4 | 13:59:04 | 2 of 11 | 7.0 s | 3,361 ms | 2,132 ms |
| 5 | 14:06:58 | 10 of 11 | 7.0 s | 1,758 ms | 1,735 ms |
| 6 | 14:14:12 | 6 of 11 | 7.1 s | 2,021 ms | 2,038 ms |
| 7 | 14:21:29 | 8 of 11 | 7.1 s | 1,773 ms | 1,837 ms |
| 8 | 14:29:16 | 9 of 11 | 8.6 s | 1,827 ms | 1,865 ms |

<!-- not a result: row/rounds.jsonl, one line for each crash -->

- The machine sent 103,817 lines over the two connections. None is missing and none came twice. <!-- fact: rented-8-row-lines -->
- "Ready again" is what `raise status` said. It was asked once a second. The next crash came more than 7 minutes later each time, and none came after the eighth. So that the server was ready so early is the word of `raise status`. The processors are counted from 0, and after the first crash the server has 11.
- **I did not pick the waits and the processors.** They come from a public random number that did not exist yet when the plan was public ([`before.md`](before.md), [`order.txt`](order.txt)). `python3 results/rented-8/order.py` makes the same list again. When each part began was my choice. Each order came about 4 seconds later than drawn, because the console and the watchdog are tried right before it.

No number went over what [`before.md`](before.md) expected: at most 4.3 seconds of silence, 13 seconds until ready again, 612 MiB of memory away, and 11 of 12 processors.

## Did anything write into the memory?

After each crash a program took 8 GiB of the second Linux's memory, filled it, and looked at all of it again and again for five minutes. In 368 looks no byte was wrong. <!-- fact: rented-8-row-looks --> The 80 MiB that the machine itself looks at had no wrong page either. Before the first crash both looks were tried with one byte changed on purpose, and both found it (`trial/`).

**It cannot see the first 23 seconds or so after each panic,** and it does not look at the rest of the memory. The program starts after about 10 seconds. It needs 13 more to fill the memory and to note what stands there, and what it notes then it takes for right. `before.md` says 10 seconds. That was too good, and this corrects it.

## The devices

- After the first crash `raise` took the graphics unit of the processor off the bus. It stayed off, without a driver, after 7 of the 7 crashes that followed, and its driver wrote no line about it. <!-- fact: rented-8-row-graphics-off -->
- The USB controller beside it was alive after 7 of 7. <!-- fact: rented-8-row-usb-alive -->
- The kernel's log said "tee enabled" after each of the eight. That line has to come: it says that the security processor works again. <!-- not a result: row/ccp.txt -->

### The network card

Its driver, `ice`, had broken one comeback of this same server about 80 minutes before (next part). So I looked for its lines in the kernel's log after each crash. <!-- not a result: counted in row/after-1-kernel.txt to after-8-kernel.txt -->

- Both ports of the card had their link after all eight crashes. In the comeback that failed there was an Oops, a fault inside the kernel, in the driver's functions `ice_flow_rem_entry` and `ice_fdir_release_flows` ([its console](https://github.com/StephenSook/as-you-were/blob/5f34867bd1b89223045cf92370d31498200f16eb/results/rented-cluster/real-1-server-3-console.txt)). In the eight logs here no line names `ice_flow` or `fdir`, and there is no Oops and no call trace.
- "Failed to add generic LLDP Rx filter ... error: -5, falling back to specialized AQ control" stands there 16 times, once for each port after each crash. LLDP is how the card finds its neighbours. rented-7 has the same line 12 times, also twice after each crash.
- "PTP failed -95" stands there twice, after crashes 2 and 4, each time for the second port. PTP is about exact time.

The machine went on each time. But the two crashes with the PTP line are also the two with the longest silence, 3.4 seconds. In rented-7 this line stood there after three of the six crashes, and one of those three had 3.4 seconds. I do not know whether one has to do with the other, or with the fault, and I name no cause. Eight good starts do not show that the fault cannot come again.

## The comeback that failed before this series

This server took part in the test of a cluster before ([`before.md`](before.md), "What is known before"). There one of its two comebacks with this build failed: the second Linux died about one second after its start, in the driver of the network card (Intel E800; [its console](https://github.com/StephenSook/as-you-were/blob/5f34867bd1b89223045cf92370d31498200f16eb/results/rented-cluster/real-1-server-3-console.txt)). The server started anew, and its machines were lost. I do not know the cause, and this series did not find it. So this server had eleven crashes with this build in which a second Linux was waiting: two in that test, eight in this row, and the first one of the control. Ten of the eleven came back.

## What I did by hand

- **The build's script for rented servers did not finish by itself.** I did two steps of the installation by hand: the machine's disk, and three lines in the server's firewall. [`addendum.md`](addendum.md) says why.
- **I corrected one check of my own after the addendum was public,** as follows.

`addendum.md` was public at 13:34:37 UTC. At 13:35:09 the script that begins a part refused to begin the row, before any crash. It asks whether an update runs on the server, and it took for an update a program that only waits for the server's shutdown: `unattended-upgrade-shutdown --wait-for-signal`. That program always runs, and the timers for updates were off. I corrected this one check:

```diff
-! pgrep -x "dpkg|apt|apt-get|unattended-upgr" > /dev/null
+! pgrep -xa "dpkg|apt|apt-get|unattended-upgr" | grep -qv "/unattended-upgrade-shutdown --wait-for-signal$"
```

- I tried it both ways on that server. With only the waiting program there, it said that no update runs. With a program there that was called `apt-get` and only slept, it said that an update runs. After that one had ended, it said no again.
- The script runs on my own computer and is not in this repository, because it names my servers. SHA-256 before `0913eba1487fb80b61212fc33c853c93e91b4cd7d4deff3ccf38826fe22724e6`, after `e45ab878cbc9cd49ad3ae171ddd94c0d0da99518de0d44be771e616838762dec`.
- No condition of the plan was changed, and no program of `what.txt`. The row began at 13:35:52.

## The control that has to fail

The server got one usual restart before it. With the word `off` in `/etc/raise/grow` the server does not make itself ready again. The first crash was held: the machine and both connections went on. The server itself got less back, as in the control of rented-7: 2,958 MiB of memory, no driver for the security processor, a graphics driver that failed with a call trace in the kernel's log, and a USB controller that died after 363 seconds. <!-- not a result: control/after-1-kernel.txt, control/after-1-devices.txt and control/whole.txt --> Then `raise status` said no for the whole 300 seconds. The second crash found nothing waiting. The server started anew, and the machine began a second time from its disk. The counter that reads only the raw files calls the machine and both connections lost.

## What it does not show

- One server, one kind of processor (AMD EPYC 4245P), one kernel, one small machine, crashes that were ordered. No hang, no lost power, no broken drive.
- `raise` in this build writes the list of the network at once after a comeback. The waits here are so long that this series does not test that ([`before.md`](before.md), "The build").
- Eight crashes in a row are not independent of each other. So no percentage stands here.
- After each crash 11 of 12 processors ran, until the next restart. <!-- fact: rented-8-row-processors -->
- After a crash the server's drives and cards take fewer requests at a time, also until the next restart. `raise status` says so. 548 MiB of the server's memory stayed away after the first crash and 612 MiB after the last. <!-- fact: rented-8-row-away -->

## The files

- [`before.md`](before.md), `what.txt` and [`order.py`](order.py) were public before the beacon gave its number. `order.txt` and [`addendum.md`](addendum.md) were public before the first crash. The addendum says how the build was installed, and what was done by hand. Its second part, on the end of the series, is newer than the crashes.
- `python3 tests/hundred/count.py results/rented-8/row` counts from the raw files alone, and so it does for `results/rented-8/control`. The third counter, on the branch `wip/hundred-third-count`, says the same of both parts: held through all eight, and lost with the second crash of the control. It needs the files unpacked first (`xz -d`). <!-- not a result: that program is on another branch -->
- `counted.txt` is what `counted.py` prints: the numbers of this page.
- `row/` and `control/` have the files of the two parts. The large ones are packed with xz. In all texts a word in brackets stands in the place of a public address or an id of the server, and in `control/at-the-loss-machine.txt` also in the place of the public key id of Python's makers, which a search for secrets takes for a key. `server-a` is the server that crashed. `control/left-out.txt` names two journals that are not here.
- `trial/` has the looks at the memory before the first crash: at the server's memory without and with a changed byte, and at the machine's with one.
- `programs/` has `real.py`, `real.sh`, `servermem.py` and the older `chain.py`, with the sums of `what.txt`. I read them for addresses, keys and private words before I made them public, and there were none.
