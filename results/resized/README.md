# A machine that was made larger while it ran, and then its server crashed

**One round, 26 December 2026, 07:15 UTC, with the build de53afe1b208. The machine went on with its new size, and nothing in it was lost.** <!-- not a result: one uncounted round -->

This round is not counted: it is one crash of one virtual server, and its plan was not public before it.

## What was done

1. A machine began with 1 processor and 256 MiB. It was made with `--most-cpus 4 --most-memory 768M`. A machine without that room cannot grow, crash or not.
2. While it ran, `vx machine resize` gave it 3 processors and 640 MiB. It had them after 2.1 s. <!-- not a result: one uncounted round, told.txt -->
3. A program in it filled 320 MiB with a pattern in which each page names itself. All 81,920 of these pages lay in the memory that had been added. On each of the 3 processors a process counted and wrote each number to memory. <!-- not a result: one uncounted round, told.txt -->
4. `raise status` said yes. Then the server's Linux was made to panic with `sysrq`.
5. A second machine beside it was never changed. Each machine had one caller, with one connection that was never opened again.

## What was there afterwards

`python3 tests/rounds/resize.py judge results/resized` reads the files here and says:

```text
machine-1: 4423 answers, silent for 1780 ms, 81920 pages looked at, 3 processors, 592 MiB for its programs
  before the crash: processors [0] at first, [0, 1, 2] then, 3 blocks of 128 MiB more
  81920 of its 81920 pages lie in the memory that was added
  at the end: processors [0, 1, 2], 3 blocks more
machine-2: 4720 answers, silent for 1276 ms, 8192 pages looked at, 1 processors, 145 MiB for its programs
  at the end: processors [0], 0 blocks more
the bit that was changed on purpose was found, in page 7 of machine-2
WENT ON both machines, each with the size that it had
```

For both machines it was the same start of the machine and of its program, and the same connection with each answer once and in order. Each page was right and in the same block of memory as before. Each count went on, on its own processor. `vx machine get` shows 3 processors and 640 MiB after the crash too.

## A machine cannot grow past the second Linux

After the crash the machine was told to grow to 4 processors. virtax refused at once: `no worker has room for the machine`. The server has 4 processors, and its second Linux ran 3 of them. It leaves the one out that the server had started with, when another one crashed. The machine ran on with 3, and its pages were right. <!-- not a result: one uncounted round, told.txt -->

Within 3 processors virtax took an order that we gave by hand afterwards: 512 MiB, and the machine itself then showed 3 processors and two added blocks. No file of that is kept.

## What this does not show

- How often it goes well. It is one crash.
- A real server.
- A crash in the middle of such a change. Here it was over for 13 s. <!-- not a result: one uncounted round, told.txt -->
- A machine that was made smaller before the crash.

## The files

| File | What it is |
| --- | --- |
| `told.txt` | The round as its program told it, with all checks |
| `machine-1.txt.xz`, `machine-2.txt.xz` | Each answer of the two machines: when it was asked, when it came (one clock, ns), and what the machine said |
| `machine-*.json` | What virtax said of them. The program in the machines stands there word for word |
| `status-*.txt` | What `raise status` said before the change, before the crash and after it |
| `console.txt`, `steps.txt` | The server's console from the crash on, and the times of the comeback |
| `memory.txt` | The memory of the computer under the server, for [another question](../first-crash/README.md) |

The round was played by an earlier form of [`resize.py`](../../tests/rounds/resize.py) and [`resize_guest.py`](../../tests/rounds/resize_guest.py). Its steps were the same up to the first look after the crash. The judge was written afterwards, and reads the answers of the machines and the console alone.

One word was taken out of `console.txt`, the name of an application in Ubuntu's own list of AppArmor profiles, because our check of what goes into this repository refuses it.
