# A server with 32 machines crashes

Until now at most eight machines were on a server that I crashed. Here one has 32, each with one processor and 128 MiB of memory. Each machine has a disk and a caller of its own. Then Linux on the server panics, and my second Linux brings the machines back.

**All 32 machines came back after each of my two crashes.** In the second round all 32 went on and were there a minute later too. <!-- fact: dozens-2-went-on --> Each was silent for 5,648 to 7,412 ms. <!-- fact: dozens-2-shortest-pause-ms, dozens-2-pause-ms --> In the first round 13 of 32 stopped again half a minute after the crash, because the server's storage pool was full. So 19 of 32 went on there. <!-- fact: dozens-1-stopped-later, dozens-1-went-on --> With virtax alone 0 of 32 went on. <!-- fact: dozens-plain-2-went-on -->

This is the release `0c6fcfa0f832`, as it is handed out. It is a lab commit, not public under this id ([its id here](../../docs/COMMITS.md)). The server is a virtual one with 4 processors, Ubuntu's 7.0.0-56-generic, 15,616 MiB of memory and a kept region of 8 GiB. All times here are those of a virtual server that shares its processors with its 32 callers. They say nothing about a real one.

## The rounds

| Round | Pool | Went on | Longest pause of a machine: shortest, middle, longest | What happened |
|---|---:|---:|---|---|
| [`dozens-1`](dozens-1.tar.xz) | 8 GiB | 19 of 32 <!-- fact: dozens-1-went-on --> | 6,743, 7,905 and 9,429 ms <!-- fact: dozens-1-shortest-pause-ms, dozens-1-pause-ms --> | All 32 came back. 13 of them stopped again half a minute later, because the pool was full |
| [`dozens-2`](dozens-2.tar.xz) | 64 GiB | 32 of 32 <!-- fact: dozens-2-went-on --> | 5,648, 6,899 and 7,412 ms <!-- fact: dozens-2-shortest-pause-ms, dozens-2-pause-ms --> | All 32 came back, and all were there a minute later |
| [`dozens-plain-2`](dozens-plain-2.tar.xz), virtax v0.1.19 alone | 64 GiB | 0 of 32 <!-- fact: dozens-plain-2-went-on --> | - | No machine went on, as it has to be. A minute later each of the 32 had started again |

[`count.txt`](count.txt) has a line for each machine of each round, and the memory at four times. Each round is one crash, so there is no rate.

## Why 13 machines of `dozens-1` stopped

All 32 machines answered their callers again on the old connections. 27 to 29 s after the order to crash, 13 of them gave their last answer. <!-- not a result: read out of count.txt --> virtax said of them that they ran and that their disks waited for room.

A machine writes to a place in the storage pool. After the crash the disks asked for new places, 64 MiB each, and within 1.4 s the worker gave out 30. <!-- not a result: counted in count.txt out of pool-dozens-1.txt --> Then only those 64 places were left that it keeps for new disks, and it gave out no more. The 13 machines that stopped are exactly the 13 whose disk got no new place. Each of the other 19 had got one to three. <!-- not a result: counted in count.txt out of pool-dozens-1.txt --> [`pool-dozens-1.txt`](pool-dozens-1.txt) has what the worker wrote about it into the server's journal.

In `dozens-2` the pool had room. There each disk took 320 MiB of new places after the crash, five places of 64 MiB, and none was refused. <!-- fact: dozens-2-room-mib --> [`pool-dozens-2.txt`](pool-dozens-2.txt) has these lines.

The pool had 8 GiB, which is the size of my test servers, and half of it was kept back for new disks. That is too small for 32 machines. [My limits](../../docs/LIMITS.md) name this: a pool needs more room than its disks have taken. `raise status` does not look at it. It said "protected" before this crash, and a minute after it that the server keeps 32 machines.

My plan stopped me there: when a machine does not go on, nothing more is played. So this round has no control of its own.

## The memory in `dozens-2`

| When | Free for programs on the server | In use of the kept region | What the server's QEMU has |
|---|---:|---:|---:|
| No machine yet | 2,004 of 3,186 MiB | 0 of 8,018 MiB | 4,149 MiB |
| 32 machines, before the crash | 1,360 of 3,186 MiB | 3,722 of 8,018 MiB | 8,401 MiB |
| Right after the rounds | 991 of 2,949 MiB | 3,761 of 8,018 MiB | 11,040 MiB |
| A minute later | 1,008 of 2,949 MiB | 3,761 of 8,018 MiB | 11,040 MiB |

<!-- not a result: read out of count.txt, which test_dozens.py makes again -->
The 32 machines have 4 GiB of memory together, and it lies in the kept region.

## The plans

"The coordinator" in the first plan is the AI agent that coordinated the other agents under my direction ([how I built it](../../README.md#how-i-built-it)).

- [`PLAN-DOZENS.md`](PLAN-DOZENS.md), SHA-256 `1903186168b059f0f6db1156d17563eda7b3ceaa6547f21d3f35c0fca1ee6499`, was written before `dozens-1`. I expected 32 of 32.
- [`PLAN-DOZENS-2.md`](PLAN-DOZENS-2.md), SHA-256 `d705a101fdc83f837be3400a8f752a65d16dc154e71f32bea35412196fa9b4f1`, was written after it and before `dozens-2`. The pool has 64 GiB there. And each machine is asked once more a minute after its round, because a round can end before a machine stops. `dozens-1` did not ask that.

Before these crashes the program was tried without one: with 3 and with 16 machines on virtax alone, and with 32 on my release. <!-- not a result: trials without a crash -->

## What this does not show

- One virtual server, and one crash in each round. No real server is in this result.
- The machines are small, and each does one thing at a time. Nothing is said about 32 that are large or busy.
- How much room a pool needs was seen in one round alone, with machines that write little. Whether busier ones need more was not measured.

## How the runs ended

`dozens-1` was played with the programs of commit `2db173eb8`, the two others with those of `7cbf68130`, both lab commits too. After `dozens-1` and after the control the program ended with an error: the server had not taken all machines away within the 30 s that the program gives it. All files had been written before that, and the search for keys of the server had gone through them. The verdicts here are those of the judge in this repository, asked again about these files. <!-- not a result: how the program ended -->

## Count it again

```
python3 tests/rounds/dozens_judge.py --count results/dozens
```
