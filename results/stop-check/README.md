# Does a machine ever go on beside a processor that did not stop?

24 December 2026, AMD EPYC 4345P, QEMU 8.2.2, Linux 7.0.0-56-generic of Ubuntu 24.04. The servers are virtual ones, with 8 GiB, 1 GiB of them for the region and 1 GiB for the kept disk: folders 1 to 6 with 4 processors, 7 and 8 with 12, folder 9 with 4. `tests/rounds/still.sh` crashes such a server for real, and the second Linux checks whether anybody else can still write. The fault of each kind is planted, and the head of that script says how and what has to come out.

No machine of virtax runs in these rounds. A small program (`tests/rounds/still/look.c`) stands where the machines would go on. It counts the pages of kept memory that change while it looks.

What was tried is `raise` and our kernel module of commit 35828c8be in folders 1 to 6, of deb27b29e in 7 and 8, and of ac8be1ee6 in 9, which finds the functions of the crash path in another way.

## What came out

`bash tests/rounds/still.sh check results/stop-check/<folder>` counts all of this again from the raw files. One word was taken out of the consoles, the name of an application in Ubuntu's own list of AppArmor profiles, because our check of what goes into this repository refuses it. `SHA256SUMS` is of the files as they are here.

| Kind | What was planted | Rounds | Something went on | As it has to be | Folder |
|---|---|---|---|---|---|
| `whole` | a panic under full load | 7 | 7 | 7 | 1, 8, 9 |
| `oops` | a wrong write in an interrupt | 2 | 2 | 2 | 2 |
| `program` | a wrong write in a program's call | 2 | 2 | 2 | 2 |
| `less` | a processor was switched off before | 2 | 2 | 2 | 2 |
| `late` | one processor hears the stop after 1.5 s | 4 | 2 | 4 | 2, 8 |
| `deaf` | one processor never hears the stop | 25 | 0 | 25 | 1, 7, 9 |
| `stranger` | a card that is not on the list may write | 2 | 0 | 2 | 2 |
| `stuck` | a card does not leave the bus | 2 | 0 | 2 | 2 |
| `switches` | other switches for KVM on the kernel line | 2 | 2 | 2 | 2 |
| `other` | KVM is set in another way | 2 | 0 | 2 | 2 |
| `layout` | another room for the crash path | 2 | 0 | 2 | 2 |
| `unused` | nothing is in the kept memory | 2 | 0 | 2 | 2 |
| `device` | a device that machines need is missing | 2 | 0 | 2 | 3 |
| `disks` | the kept disks are of another boot | 2 | 0 | 2 | 3 |
| `words` | what goes on ends badly, with far too many words | 2 | 2 | 2 | 3 |
| `counters` | performance counters run on | 4 | 4 | 4 | 1, 8 |
| `twice` | the second Linux crashes in turn, before | 2 | 2 | 2 | 3 |
| `again` | and after | 2 | 2 | 2 | 3 |
| `monitors` | two programs run beside the server's own system | 2 | 2 | 2 | 3 |
| `watchdog` | two watchdogs of the hardware run | 4 | 4 | 3 | 4, 5, 6 |
| `system` | the server's own system, ten minutes | 1 | 1 | 1 | 4 |
| `restart` | a restart of the second Linux hangs | 1 | 1 | 1 | 4 |
| `CONTROL-deaf` | as deaf, with the check taken out | 6 | 6 | 6 | 1, 8, 9 |
| `CONTROL-cards` | the cards are left on the bus | 2 | 2 | 2 | 3 |
| `CONTROL-clock` | the rate of the time counter is not handed on | 2 | 2 | 2 | 3 |
| `CONTROL-monitors` | the change to the server's own system goes round the programs that run | 2 | 2 | 2 | 3 |
| `CONTROL-watchdog` | no driver takes the watchdogs over | 1 | 1 | 1 | 4 |
| `CONTROL-system` | a dump tool is switched on again | 3 | 3 | 2 | 4, 5, 6 |
| `CONTROL-restart` | the watchdog is stopped, or not started again | 1 | 1 | 1 | 6 |

## The most important one

In `deaf` one processor never hears the stop signal, and goes on writing into the kept memory. Nothing went on in any of those rounds, and each time the reason that stays in `/keep` names that processor, for example "processor 3 (APIC 3) did not answer the stop". In `CONTROL-deaf` the check is taken out of the first program. The program then ran on beside that processor, which had counted to more than 180 million in the kept memory by then.

<!-- not a result: raw counts of one round, each in its last.json and console.txt -->

`late` may end in two ways, and both are right. The processor hears the stop after 1.5 s: either the second Linux sees it stand still and goes on, or it does not wait that long and nothing goes on. With 4 processors it went on both times, with 12 it did not.

## What went wrong on the way

- `watchdog-1` in folder 4 is counted as wrong. The second Linux did what it has to, and wrote its reason to the server's drive, which the judge did not allow. `CONTROL-system-1` there ran on for ten minutes though it should not have: the dump tool that it switches on again had not been told to load anything. Both were faults of the test. They are repaired, and folders 5 and 6 are the same kinds with the repaired test.
- One more round of folder 4, `CONTROL-restart-1`, broke off half way and is left out. Folder 6 has it.
- Four series with 12 processors broke off, after 9, 4, 4 and 10 rounds of which none was wrong, because the server came up without `/boot`. A fifth, folder 8, ended after 7 rounds when the server stopped in emergency mode. Those starts are in `results/boot/`, with a control that has nothing of ours. The rounds of the four series are not in the table.

## What this does not show

- The servers are virtual ones, with virtual cards and drives.
- Real machines are in the rounds of `results/` that name them, not here.
- No server with more than 12 processors was tried here.
