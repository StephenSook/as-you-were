# Two crashes of a rented server in a row, and why there were no more

A real server crashed, went on, and crashed again seven minutes later with no restart in between. **In 2 of 2 the machine went on**, on the same two connections. <!-- fact: rented-6-first-look-held --> **Then I stopped the series, because the second crash showed a fault in my code.** The plan was for ten crashes. The control and the row of six were not played.

| | Crash 1 | Crash 2 |
|---|---|---|
| Order, UTC on 27 December 2026 | 21:07:55 | 21:15:12 |
| `raise status` said yes again after the panic | 8.5 s | 7.4 s <!-- fact: rented-6-first-look-protected --> |
| The two callers heard nothing for | 2,017 and 2,066 ms | 1,789 and 1,802 ms <!-- fact: rented-6-first-look-silent --> |
| The server's memory that stayed away | 420 MiB | 484 MiB <!-- fact: rented-6-first-look-away --> |

<!-- not a result: the times of the orders, first-look/rounds.jsonl -->

**The yes after crash 1 stands. The yes after crash 2 rests on the fault.**

## The fault

After the first crash the second Linux could not reset the graphics unit of the processor. It could not be certain that this device was silent, so it kept it off the bus and gave it no driver. That is what it is meant to do.

Then it made ready for the next crash. For that it writes down which devices the next Linux has to be careful with. The graphics unit was not on that list, because it had no bus any more. So the Linux after the second crash took it for a device that had never been active, and its driver was let onto it. The driver failed at its start (`first-look/ccp.txt` has one line of the kernel's warning), and one USB controller of the same chip died. The machine and its connections did not notice.

So after the second crash the server called itself protected, and it was not shown that this device was silent. The build of this folder has the fault. The remaining crashes are played with a repaired build, under a plan of their own.

## Did anything write into the memory?

A program took 8 GiB of the second Linux's memory after each crash, filled it, and looked at all of it again and again for five minutes. In 93 looks no byte was wrong. <!-- fact: rented-6-first-look-looks --> The 80 MiB that the machine itself looks at had no wrong page either. At least 5,234 MiB of the 8 GiB had been the dead Linux's memory. <!-- not a result: calculated in before.md -->

This look began after the failed start of the driver, so it did not see that moment. It found nothing in these 8 GiB in these minutes, and that is all it says.

## What was done

As [`before.md`](before.md) says, and that was public before the first crash. [`addendum.md`](addendum.md) has the sums of the build, and under it the note that was written on the day of the stop. The security processor, which was the open question of this plan, said "tee enabled" in both second Linuxes. <!-- not a result: first-look/ccp.txt -->

After both crashes 11 of 12 processors ran, as the plan had said. <!-- not a result: first-look/whole.txt -->

## The files

- `python3 tests/hundred/count.py results/rented-6/first-look` counts from the raw files alone. It was public before the crashes.
- `counted.txt` is what `counted.py` prints: the numbers of this page.
- `first-look/` has all files of the part. The large ones are packed with xz. `servermem-1.txt` and `servermem-2.txt` are the looks at the server's memory, `status.txt` has each change of `raise status` with its time.
