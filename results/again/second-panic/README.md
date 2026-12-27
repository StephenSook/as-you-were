# A second panic right after the first one, with a machine on the server

**What a second panic costs depends on the moment. Only when the server has said "protected: yes" again do the machine and its connections both go on.** We played the two moments before that, once each,
on 27 December 2026, on virtual servers with the build 592c7376d606. A crash was planted while the second Linux was still at work after the first one. One machine, two connections to it.

| When the second panic came | The machine | Both connections | Lines that came to the callers and are not on the machine's disk | What the server had said between both panics |
|---|---|---|---|---|
| [`none-waits`](none-waits), 4.9 s after the first: the machine ran again, and no next second Linux was loaded | started anew from its disk | lost | 0 of 1,640 | "protected: no", 18 of 18 times |
| [`one-waits`](one-waits), 9.1 s after the first: the next second Linux had just been loaded | **went on, from the same start** | **lost, with a reset** | 0 of 1,755 | "protected: no", 62 of 62 times |
| for comparison, [ten in a row](../README.md): after "protected: yes" | went on, 10 of 10 | held, 10 of 10 | 0 | "protected: yes" |

## The second moment is not what we had expected

We had written down before that all would be held there, because the next second Linux was loaded. It was not so. That Linux woke and brought the machine back. But the list of the network that it found was
the one of the start before: "the list is of start ... of this server, and start ... crashed". It refuses such a list, because machines and ports can have come and gone since. So "the machines go on without
their network until virtax makes it anew", and "the network did not come back with it". The callers got a reset.

The new list is written when virtax's network is open again. Until then the server says that it is not protected, and names this reason. So no promise was broken. But our design page did not know this window. It does now
([DESIGN](../../../docs/DESIGN.md)).

That the machine ran again before the second panic of `none-waits` follows from the order of our steps: `raise grow` begins only after the machines go on. No file shows it, because what that Linux had noted was lost with it.

In the ten in a row "protected: yes" came 4.9 to 7.8 s after each panic. So the time in which a second panic costs the connections, or the machine's memory as well, is that long after each crash.

## The first try of the second moment

[`first-try`](first-try) has one panic only. The program for the test was refused by the installed one ("raise itself is of another build"), so the second panic was never planted. That was a fault of the test. The machine and both
connections went on through the one crash. After it we changed the test and wrote the expectation down anew.

## What this does not show

- A real server, or how often it goes so. Each moment was played once.
- A second panic after which not even the first lines of the next Linux come. That is a server that stands still, and no build of ours helps there.
- A panic in the short moments in which the kernel writes its list for the next second Linux anew. [`tests/rounds/still/steps.txt`](../../../tests/rounds/still/steps.txt) has those, without a machine.

## The files

`tests/chain/second-panic.sh` plays it, and `tests/chain/second_panic.py` says what came. `planted.txt` is from the kept disk of the server, written before the second panic. `last-linux.txt` has what our first program said in the last
second Linux. The other files are those of [the ten in a row](../README.md). Left out of two plays are two logs of the server, one packed folder and what virtax says of the
machine: they hold more addresses of our test net than the rest, or print the test's own program back.
