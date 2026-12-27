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

**What they do not show.** Why a first crash takes longer, and why some took about 3 s. We don't know why. No crash here took that long, and in the two first ones it was not the same step that was slow. <!-- not a result: four uncounted crashes, tests/rounds/test_first_crash.py -->

For the last one large files were read before, so that less memory would be free. We wanted less than 6 GiB, and it was 16. So a computer that is short of memory was not tried. <!-- not a result: what was wanted for one uncounted round -->

## The first crash against the later ones of the same series

"First" means: since the QEMU of that server was started. Three series have files that say which crash that was, and have later ones too. Two of them are counted. The third is the first three crashes above, and it is not. The table says how long a caller heard nothing. Where two callers asked, both stand there. <!-- not a result: how the table below is made -->

| Series | Build | Counted | The first crash of a QEMU | Later crashes | The longest of them |
| --- | --- | --- | ---: | ---: | ---: |
| [`hundred`](../hundred/README.md) | 56b716047fa7 | yes | 2.937 and 3.057 s | 99 | 2.046 s |
| [`three-disks`](../three-disks/README.md) | de53afe1b208 | yes | 2.938 and 2.974 s | 2 | 1.848 s |
| the first three crashes above | de53afe1b208 | no | 1.981 s | 2 | 1.780 s |

**In 3 of 3 series the first crash took longer than each later one.** <!-- fact: first-crash-longest --> We don't know why. That is no rate: it is three first crashes. We saw it afterwards, when we read the files. The hundred and the three disks were played for other questions. <!-- not a result: how the comparison came about -->

**The second round of the hundred** was one of these. Two servers crashed there in turn. Server A had crashed twice before the first round, in the two controls. Server B had not, so round 2 was the first crash of its QEMU. It was the longest of all 100, with 2.937 s and 3.057 s. The longest of the 99 others was 2.046 s. <!-- fact: hundred-held, first-crash-hundred-s, first-crash-hundred-later-s --> The server itself was slower, and not only the callers' TCP: by the second Linux's own count the machine went on after 2,256 ms, and after 1,497 ms at the latest in the others. <!-- fact: first-crash-hundred-goes-ms, first-crash-hundred-later-goes-ms -->

**First crashes with no later one beside them** say nothing for or against it. They are the last one of the first table, the three of [a small Kubernetes](../k3s/README.md), and those of [the three servers](../three-59704e324/README.md), which each run started anew. The five on the front page ([`vx`](../vx/README.txt)) were each the first crash after a new installation on a new disk. <!-- not a result: which series have no later crash -->

**What speaks against it.** In older trials on one server a later crash took longer than the one before it: 2,486 ms in e-2 after 2,006 ms in e-1, and 1,811 ms in g-2 after 1,362 ms in g-1 ([`vx`](../vx/README.txt)). They are not counted, and their files do not say whether e-1 and g-1 were the first of their QEMU. We found no other series that says which crash of a QEMU was its first and has the times of later ones. <!-- not a result: superseded trials, tests/rounds/test_first_crash.py -->

**The real server took nearly the same time each time.** It had been restarted before each of the 6 crashes of [`rented-2`](../rented-2/README.md) and [`rented-3`](../rented-3/README.md), which are counted. From the stop of its processors until the machine went on it took 1,837 to 1,861 ms. <!-- fact: first-crash-real-ms --> None of the 6 was the first crash in the life of that server: trials came before them. <!-- not a result: rented-2/trials.txt -->

## The files

| File in each folder | What it is |
| --- | --- |
| `memory.txt` | The computer's memory and that of QEMU before and after the round, and how many planted crashes this QEMU had had |
| `mem-100ms.txt` | The same ten times a second, with Linux's counters for memory that was hard to find |
| `told.json`, `machine.txt`, `verdict-in.txt` | What the caller and the machine said, and what `ways.py` made of it |
| `steps.txt`, `processors.txt` | The times of the comeback, and which processor crashed |

[`facts.txt`](facts.txt) holds the numbers of the second table and those below it. To make both again: `python3 tests/rounds/first_crash.py` and `python3 tests/rounds/first_crash.py facts`.
