# Plan of a measurement: what a machine costs while its server is protected, written down before it is made

This page is a plan. It says nothing about what comes out. Nothing crashes in it, no judge has a word in it, and it is no part of the eight crashes of `results/rented-2` and `results/rented-controls-2`. It is made beside them because the same server has both builds of virtax on it at that time. What comes out is shown as it is, also when we are slower.

**Three measurements, on the same server (`server-a` of `results/rented-2`), in this order:**

| name | when | virtax |
|---|---|---|
| `c-ours-1` | after the third crash of `results/rented-2` and the restart behind it, before `d-makers-1` | ours, with the release of `what.txt` |
| `c-makers` | after the judges' word on `d-makers-3`, when the server is up again and its two drives are equal | 0.1.19 as its makers publish it |
| `c-ours-2` | after ours is back on the server, before `d-no-disk` | ours again |

A change of virtax needs a restart, so the two builds cannot take turns within one start of the server. Ours stands on both sides of theirs instead, so that it shows how much two starts of the server differ with the same build.

**The machines.** Six at a time, made alike: 2 processors, 512 MiB, a disk of their own, the same image. `server-b` asks each of them over one connection that is opened once.

**The work.** Forty turns. In each turn all six machines do the same seven things, one machine after the other; the order changes with the turns:

1. nothing for half a second;
2. five starts of `python -I -c pass`;
3. seven hundred and fifty questions, each asked when the answer to the one before is there;
4. seventy-five writes of 4096 bytes, each synced;
5. counting on one processor for half a second;
6. the five starts once more;
7. a hundred thousand times the instruction `cpuid`, in five pieces of 20,000. A machine cannot carry it out itself: its processor leaves the machine, the server's Linux answers, and the processor goes in again.

Many short turns, because trials showed that the time of an answer stands on a few steps, about 77, 95 and 126 microseconds, and that one step lasts through hundreds of answers. For a caller on the same server it was looked at where the steps come from: in 94 of 100 slow pieces a processor of the machine shared a core with the caller, in 4 of 100 of the fast ones. Linux chooses these places, and nothing is pinned here. For a caller from outside the same is likely, and it was not shown.

`server-b` times the questions. The machine times the rest with its own clock. Before and after each thing all numbers are read that the server's KVM has for that machine, so also how often a processor left the machine, and why.

**The seventh thing** is there because our module is called each time a processor goes into a machine and each time it comes out. The other six hold much work beside that, so they can hide what it costs. This one holds almost nothing else. It measures the hooks at entry and exit, and one exit in all. It does not measure all our hooks: others stand at functions of KVM that a `cpuid` mostly does not pass. "Without hooks" is the makers' build here. A machine of ours that is not protected is not put beside it.

**What we expect of it, written down before the first measurement:** that we are slower. Our two calls should add some tens of nanoseconds to an exit that takes some hundreds without them, so between 3 and 25 of 100. That is a guess from reading the code, and nothing was measured for it. If it comes out dearer, it is called "slower", with its number, on the front page of this repository too.

**How the number is made.** The same for each of the six things that have a time, and fixed here, before the first of them is measured:

1. A turn of a machine counts with the middle one of its times. A machine counts with the geometric mean of its turns, a measurement with the geometric mean of its machines. The middle one of the turns or of the machines is not taken, because it jumps between the steps: with a few more turns on the slow step than on the fast one it is the slow one, with a few less the fast one, so the same build can come out a whole step apart, 95 against 77. The geometric mean moves only as far as the share of the turns on each step does.
2. The number is ours divided by the makers', where ours is `c-ours-1` and `c-ours-2` with the same weight. Above 1 we are slower.
3. The control beside it is `c-ours-1` divided by `c-ours-2`: the same build, two starts of the server.
4. The bounds: 2,000 times, machines are drawn by lot within each measurement, with replacement, and turns within each machine that was drawn. The bounds are what 99 of 100 of these stay in. The start of the lot is fixed (20261225).
5. The seventh thing has a number only when KVM counted at least 100,000 exits in each of its turns.
6. A thing is called "slower" or "faster" only when the bounds leave out 1, the control and 1 divided by the control, and when the number is 3 of 100 or more away from 1. Everything else is called "not seen", and its bounds stand beside it, because they say how large a difference could still be there.

On made-up times without any difference, this called 3 of 200 things "slower" or "faster". A difference of 5 of 100 was seen in 143 of 200, one of 10 of 100 in 196 of 200.

The programs that measure and that make this number stand beside this page as they were before the first measurement: `inside.py` runs in the machine, `measure.py` on `server-b`, `number.py` makes the number.

**What else is said.** For each thing the middle one of all times, the one that 99 of 100 do not pass, and the worst; and how often a second a processor left the machine. No turn is left out. A measurement that breaks off stays in the table with its reason, and is not made again.

**What it does not say.** The makers' build is measured in one start of the server only. It says nothing about other processors, about many machines at once, about many writes at once, or about a server that is a virtual computer itself. It says what the whole of our build costs, not which part of it: with ours, a machine's memory comes from the kept memory, its writes are on the server's drives before they are answered, the processors do not run the machines' interrupt controllers themselves, and 10 GiB are set aside.
