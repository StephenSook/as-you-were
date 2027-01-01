# A second panic right after the first one, with a machine on the server

**What a second panic costs depends on the moment.** On 27 December 2026 I planted one while the second Linux was still at work after the first crash, on virtual servers with the build 592c7376d606 (a lab commit, not public under this id, [its id here](../../../docs/COMMITS.md)): once before the Linux that waits for
the next crash was loaded, and once right after it. In the first play the machine started anew from its disk. In the second one it went on from the same start. **In both plays both connections were lost.** No line that had come to a caller is missing on
the machine's disk. The server had not called itself protected at any time between the two panics.

| | [`none-waits`](none-waits) | [`one-waits`](one-waits) |
|---|---|---|
| The second panic came | 4.9 s after the first, before a Linux was loaded that waits for the next crash | 9.1 s after the first, right after that one was loaded |
| Between both panics | the machine and both connections had gone on: 18 and 10 lines came | the machine and both connections had gone on: 90 and 47 lines came |
| The machine after the second panic | started anew from its disk | **went on, from the same start** |
| The connection that asks | lost, with a reset | **lost, with a reset** 6.7 s after the second panic |
| The connection that listens | lost | **lost.** Nothing came any more, and after 10 s my test closed it. The machine wrote 85 more lines for it |
| Lines that came to the callers and are not in the machine's file | 0 of 1,640 | 0 of 1,755 |
| "Protected" on the console between both panics | "no", 18 of 18 times | "no", 62 of 62 times. In the last 2 of them the next Linux was loaded |
| Load of the computer under it, at the start | 8.1 | 29.0 |

When the server has called itself protected again, all goes on: that is what [ten crashes in a row](../README.md) show, 10 of 10.

## The second moment is not what I had expected

I had written down before that all would be held there, because the Linux that waits was loaded. It was not so. That Linux woke and brought the machine back. But it did not bring the network back.

It needs the list of the network for that: which machines, addresses and ports the server had. The list that it found was one start older. (A start is one run of the server's Linux, from its boot to its crash.) `last-linux.txt` says: "the
list is of start ... of this server, and start ... crashed". It refuses such a list, because machines and ports can have come and gone since. So "the machines go on without their network until virtax makes it anew", and at the end "the network did not
come back with it".

The new list is written when virtax's network is open again, some seconds after a comeback. By the source `raise loaded` names just this as a reason why the server is not protected (`raise/net/src/known.rs`). The files here do not show the reason, only the
"no". So no promise was broken, but [my design page](../../../docs/DESIGN.md) did not know this moment. It does now.

**I changed the judge after this play.** `tests/chain/second_panic.py` had called it wrong, because both connections were lost. The row itself ended with 1 (`row-ended-with.txt`). Now the judge asks that the machine goes on and that the server had not called itself
protected, and it says what became of the connections.

## How long that time is

From a crash until "protected: yes" it took 4.9 to 7.8 s in [the first ten in a row](../README.md), and 14.0 s in [`first-try`](first-try). It is longer when the computer is busy. In that time a second crash can cost what this page shows.

## The first try of the second moment

[`first-try`](first-try) has one panic only. The program for the test was refused by the installed one ("raise itself is of another build"), so the second panic was never planted. That was a fault of the test. The machine and both
connections went on through the one crash. After it I changed the test and wrote the expectation down anew.

## What this does not show

- A real server, or how often it goes so. Each moment was played once.
- The time after the new list is written and before the server says "yes". I did not plant a panic there.
- A panic in the short moments in which the kernel writes its own list for the Linux that waits. [`tests/rounds/still/steps.txt`](../../../tests/rounds/still/steps.txt) has those, without a machine.
- A second panic in the first moments of the second Linux, before the machine runs again. It was not tried with a machine here. [Later rounds](../../moments/README.md) have it, with another build.

## The files

`tests/chain/second-panic.sh` plays it, and `tests/chain/second_panic.py` says what came. `planted.txt` is from the kept disk of the server, written before the second panic. `last-linux.txt` has what my first program said in the last
second Linux. The other files are those of [the ten in a row](../README.md). Left out of two plays are two logs of the server, one packed folder and what virtax says of the
machine: they hold more addresses of my test net than the rest, or print the test's own program back.
