# Does the first crash of a virtual server take longer?

Four crashes of virtual servers on 26 December 2026, between 07:13 and 07:20 UTC, with the build de53afe1b208. They are not counted. We played them because some rounds had taken about 3 s, and in some of these it was the first crash since that server's QEMU had been started.

| Crash in the life of its QEMU | Free memory of the computer | The caller heard nothing for | The worker was told of the machines after | From the storage server to the network | QEMU's memory grew by |
| --- | ---: | ---: | ---: | ---: | ---: |
| first | 24 GiB | 1.981 s | 557 ms | 1,320 ms | 2,156 MiB |
| second | 23 GiB | 1.678 s | 741 ms | 824 ms | 509 MiB |
| third | 23 GiB | 1.780 and 1.276 s | 557 ms | 565 ms | 229 MiB |
| first of another one | 16 GiB | 2.120 s | 1,142 ms | 656 ms | 2,432 MiB |

The third is the round of [a machine that was made larger](../resized/README.md). It has a caller for each of two machines, and another processor crashed in it.

**What they show.** In the round of its first crash a QEMU took 2.1 and 2.4 GiB more from the computer under it, and 0.2 and 0.5 GiB in the rounds after that. A virtual server gets most of its memory only when it touches it, and the second Linux touches memory that was not used before. <!-- not a result: four uncounted crashes, tests/rounds/test_first_crash.py -->

**What they do not show.** Why some rounds took about 3 s, as the second of [the hundred](../hundred/README.md) did with 2.9 s. We don't know why. No crash here took that long, and in the two first ones it was not the same step that was slow. <!-- not a result: four uncounted crashes, tests/rounds/test_first_crash.py -->

A real server has all of its memory from the start, so there should be nothing of this on one. That is reasoning, we did not measure it.

For the last one large files were read before, so that less memory would be free. We wanted less than 6 GiB, and it was 16. So a computer that is short of memory was not tried. <!-- not a result: what was wanted for one uncounted round -->

| File in each folder | What it is |
| --- | --- |
| `memory.txt` | The computer's memory and that of QEMU before and after the round, and how many planted crashes this QEMU had had |
| `mem-100ms.txt` | The same ten times a second, with Linux's counters for memory that was hard to find |
| `told.json`, `machine.txt`, `verdict-in.txt` | What the caller and the machine said, and what `ways.py` made of it |
| `steps.txt`, `processors.txt` | The times of the comeback, and which processor crashed |
