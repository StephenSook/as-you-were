# A server dies in other ways than a panic

Our second Linux starts when the first one ends itself. So with our build the machines go on after a panic (`results/one-of-three`), and after a processor hangs, once Linux' own watchdog has found that and ends it with a panic. For that our installer sets `kernel.hardlockup_panic` to 1. Ubuntu 24.04 had it at 0 on the real server where we looked: such a server logs the hang and stands still. After a hard reset and after a power cut of a virtual server they do not go on. They start again from their disks, as with virtax alone, and our build is no better there.

Three virtual servers run one virtax cluster. Four machines are on server 3 and four on server 2. Server 3 dies in one of three ways, and the others stay up.

- `reset`: the computer under it presses reset
- `off`: the computer under it switches it off in an instant, like a pulled plug, and on again after 45 seconds. virtax calls a server dead after 30 seconds
- `hang`: one of its processors stands still with its interrupts off

`ours` has the runs with our build, `plain` those with virtax v0.1.19 alone. `orders.txt` says how each run was ordered before it began, when it ran, and with which tests. In each folder `<n>.tar.xz` holds the files of a run, and `summary.txt` is counted from them. `python3 tests/rounds/died_sum.py --check results/ways-to-die/ours results/ways-to-die/plain` counts again.

## Two runs that count for less than they seem to, and one that failed

- `ours/hang-2` is not what `docs/LIMITS.md` promises. The second Linux ran, the four machines answered, and about 13 seconds after its start it ended as well. Our test servers were set to panic on an NMI that Linux does not know (`kernel.unknown_nmi_panic=1`), and the counter that the dead Linux had set up for its watchdog still ran and sent one. Ubuntu leaves that setting at 0. The runs after it have 0, and there the second Linux only logs the NMI.
- `plain/hang-3` says that the machines on server 2 lost their old connections. That is the test's doing and not virtax's: it waited 180 seconds before it pressed reset, and the program in the machines ends a connection after 150 seconds without a question. Those four machines answered every question that was asked on new connections. The runs after it wait 90 seconds for a sign of life. The last look can take half a minute more, so reset came after 92 to 122 seconds.
- `ours/hang-3` and `plain/hang-2` broke off by a fault of the test. They are here with their files, and in no number.

## A crash while no second Linux waits

Our build protects a server only while a second Linux waits in its memory. In two moments none does. We had written that a crash in them ends the machines, and had not tried it. On 26 December 2026 we played both twice, on three virtual servers, with the release, commit de53afe1b208 (`no-second-linux`). They are not counted. <!-- not a result: how the four runs were set up -->

- `swap`: `raise arm` puts one second Linux in the place of another. Linux lets the old one go before it reads the new one. The test ends Linux between the two, and Linux writes into its last words that no second one is loaded.
- `twice`: server 3 crashes and its four machines go on in the second Linux. Then that one crashes too, before the next one waits. The test looks for this right before it orders the second crash. <!-- not a result: how the test does it, tests/rounds/died.py -->

| | Machines of server 3 that went on | Their marker on the disk is there | No answer from them |
| --- | ---: | ---: | ---: |
| `swap`, 2 runs | 0 of 8 | 8 of 8 | 26.1 s at the longest <!-- fact: ways-to-die-no-second-linux-swap-went-on, ways-to-die-no-second-linux-swap-marker-kept, ways-to-die-no-second-linux-swap-silent-s --> |
| `twice`, 2 runs | 0 of 8 | 8 of 8 | 27.8 s at the longest <!-- fact: ways-to-die-no-second-linux-twice-went-on, ways-to-die-no-second-linux-twice-marker-kept, ways-to-die-no-second-linux-twice-silent-s --> |

All four ended as we had written down before. The server started again as any computer does, and virtax started its four machines again from their disks. Their memory and their open connections were lost. The four machines on server 2 went on. <!-- fact: ways-to-die-no-second-linux-swap-beside-went-on, ways-to-die-no-second-linux-twice-beside-went-on -->

The servers started by themselves 10 seconds after their Linux had ended, because the test sets `kernel.panic` to 10. Ubuntu leaves it at 0, and then a server stands still until somebody presses reset. Two builds ran on the same computer beside the four runs, so their times are no measurement. <!-- not a result: a setting of the test, and what ran beside it -->

## How to read the times of a hang

- With our build nearly all of the time is Linux' own watchdog, which looks for a hung processor only every so often. The part after the panic is a few seconds, as in `results/one-of-three`.
- With virtax alone nothing ends the hang. Linux logs it and the server stands still. The time until its machines answered again is mostly ours: the test pressed reset after one and a half to two minutes, as a person would do it at some time. So the two times are not to be set against each other. What the runs show is that nothing starts that server again by itself.
- `alarm-s` is when the text of that alarm reached the server's console: 29.6 and 30.0 seconds after the hang in `ours/hang-5` and `ours/hang-6`, and 60.4 seconds after it in both `plain/hang-5` and `plain/hang-6`. That does not mean that Linux noticed it later there. It is the same watchdog, and it raises its alarm in an NMI, where Linux only puts the text into its log (`is_printk_legacy_deferred` in `kernel/printk/printk_safe.c`). With our build a panic follows, which writes everything out. With virtax alone the text waits until another processor writes something.
- The console of `plain/hang-3` shows it. Linux dated the alarm 127.860 seconds after its start, and its report that a task has been stuck for 60 seconds 157.142 seconds after its start. So there the alarm came about 31 seconds after the hang. The consoles of `plain/hang-5` and `plain/hang-6` were not kept. That their 60.4 seconds are this report's fits, and is not proven.
- `hang-4` of both went the same way as the two after it. The numbers are counted from the runs with the newest tests, so it is in none of them.
- That watchdog was switched on by the test in both (`kernel.nmi_watchdog=1`). Linux leaves it off in a virtual server, because it needs a counter of the processor. On the real server where we looked (Ubuntu 24.04, Linux 7.0.0-56, before our installer ran) it was on. Our installer leaves that switch alone and sets `kernel.hardlockup_panic` (`raise/install/panic.conf`).

## What this does not show

- After a comeback the server loads the next second Linux first and then takes back the rest of its memory (`raise grow`). No crash of these runs came in that second part.
- No real server is in these runs. Whether a real one gives the second Linux its memory whole after a hang is not known from them.
- A hang here is one processor in an endless loop of a module made for it. A server can hang in other ways, for instance with all of its processors, or in its firmware. None was tried.
- After a reset nothing was tried to keep the memory, although some computers leave it as it was.
- There are few runs of each way. `summary.txt` says how many.
