# Six crashes of a rented server in a row, with no restart in between

A real server crashed six times, one crash after the other, and was not restarted in between. **In 6 of 6 the machine went on**, with the same memory and on the same two connections. <!-- fact: rented-7-row-held --> **Each time the server was ready for the next crash by itself, 7.5 to 8.6 seconds after the panic.** <!-- fact: rented-7-row-protected -->

Then the same test with this switched off: **the machine and both connections were lost with the second crash,** as they have to be. <!-- fact: rented-7-control-lost -->

| Crash of the row | Order, UTC on 27 December 2026 | Ready again after | The caller that asks heard nothing for | The one that listens |
|---|---|---|---|---|
| 1 | 22:51:23 | 8.4 s | 3,401 ms | 1,876 ms |
| 2 | 22:58:49 | 8.6 s | 1,891 ms | 1,908 ms |
| 3 | 23:06:12 | 8.5 s | 1,925 ms | 1,973 ms |
| 4 | 23:13:54 | 7.5 s | 1,859 ms | 1,892 ms |
| 5 | 23:21:34 | 7.7 s | 1,941 ms | 1,921 ms |
| 6 | 23:28:57 | 8.6 s | 1,997 ms | 2,043 ms |

<!-- not a result: row/rounds.jsonl, one line for each crash -->

- The machine sent 77,983 lines over the two connections. None is missing and none came twice. <!-- fact: rented-7-row-lines -->
- "Ready again" is what `raise status` said. It was asked once a second.
- After crash 1 the caller that asks waited longer than the one that listens. The page of the 100 crashes says what makes such a difference: a client's own TCP asks again only after pauses that double ([`results/rented-4`](../rented-4/README.md)). I did not look at it again here.

## Did anything write into the memory?

After each crash a program took 8 GiB of the second Linux's memory, filled it, and looked at all of it again and again for five minutes. In 276 looks no byte was wrong. <!-- fact: rented-7-row-looks --> The 80 MiB that the machine itself looks at had no wrong page either. At least 5,234 MiB of the 8 GiB had been the dead Linux's memory. <!-- not a result: calculated in before.md -->

**It cannot see the first 23 seconds or so after each panic,** and it does not look at the rest of the memory. The program started 9 to 10 seconds after the panic. It needed 13 more to fill the memory and to note what stands there, and what it notes then it takes for right. <!-- not a result: `whole` in row/rounds.jsonl, and the second line of each row/servermem-N.txt --> `before.md` says 10 seconds, and so did this page until 28 December. That left out the filling.

## The devices, which stopped the series before

[`results/rented-6`](../rented-6/README.md) ended after two crashes, because the graphics unit of the processor got its driver back after the second one. With this build it stayed off the bus, without a driver, after 5 of the 5 later crashes, and its driver wrote no line about it. <!-- fact: rented-7-row-graphics-off --> The USB controller that had died there was alive after 5 of 5. <!-- fact: rented-7-row-usb-alive --> The security processor said "tee enabled" after each of the six. <!-- not a result: row/ccp.txt -->

## The control that has to fail

With the word `off` in `/etc/raise/grow` the server does not make itself ready again. The first crash was held as always. Then `raise status` said no for the whole 300 seconds. The second crash found nothing waiting. The server started anew, and the machine began a second time from its disk. The counter that reads only the raw files calls the machine and both connections lost.

So the test that says "held" for six crashes in a row can also say "lost".

## What came out otherwise than I expected

- **Memory that stays away.** `before.md` expects 483.6 MiB after the second crash and each later one. It was 548 MiB after the first and 612 MiB after each of the five others. <!-- fact: rented-7-row-away --> So it stopped growing, as expected, and it is 128 MiB more than expected. The reason is a table of the firmware, 56 bytes long, that lies somewhere else after a start of the server. The kernel reserves the place where it lies. On this server memory comes back after a crash only in whole blocks of 128 MiB, so the block with the table stays away. After the first crash of the row the kernel wrote this line, and after the five others the same two addresses:

  `[    0.004681] esrt: Reserving ESRT space from 0x0000000080300018 to 0x0000000080300050.`

  That is in the block at 0x80000000. In `results/rented-6` this block came back. There the server's start had put the table elsewhere, into a block that stays away for another reason too. (The log of that start is not in this repository. The start after the control put it into that other block again, at 0x6d1ca798: `control/console-A.txt`.) <!-- not a result: the kernel's logs, row/after-1-kernel.txt to after-6-kernel.txt and control/console-A.txt -->
- **One change of my program, before the first crash.** While I tried the readings on the running server I saw that the program would have ended the control by itself, because it waited for two files that `raise grow` does not write when it is off. [`addendum.md`](addendum.md) has the change with the old and the new sums. No condition of the plan was changed.

## What it does not show

- One server, one kind of processor (AMD EPYC 4245P), one kernel, one small machine, crashes that were ordered. No hang, no lost power, no broken drive.
- Six crashes in a row are not independent of each other. So no percentage stands here.
- After each crash 11 of 12 processors ran, until the next restart. <!-- fact: rented-7-row-processors --> `before.md` says why.
- After a crash the server's drives and cards take fewer requests at a time, also until the next restart. `raise status` says so.

## The files

- [`before.md`](before.md) was public before the first crash, with `order.txt` and `what.txt`.
- `python3 tests/hundred/count.py results/rented-7/row` counts from the raw files alone, and so it does for `results/rented-7/control`. It was public before the crashes.
- `counted.txt` is what `counted.py` prints: the numbers of this page.
- `row/` and `control/` have the files of the two parts. The large ones are packed with xz. In `row/`, `after-1-kernel.txt` to `after-6-kernel.txt` are the kernel's log after each crash, `servermem-1.txt` to `servermem-6.txt` the looks at the server's memory, and `status.txt` each change of `raise status` with its time. `control/left-out.txt` names two journals that are not here. In all texts a word in brackets stands in the place of an address or an id, and in `control/at-the-loss-machine.txt` also in the place of the public key id of Python's makers, which a search for secrets takes for a key.
