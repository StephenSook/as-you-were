# One condition in my test program was changed after round 8

This page was public before round 9 was ordered. [The plan](before.md) says: "The programs in `what.txt` are not changed between the rounds. If one has to be, the page says so, and the rounds before and after are told apart." One had to be.

## What happened in round 7

Round 7 (`write-1`) is **not held**, and it stays so. My loop said after 1.7 seconds: "a crash that the callers did not notice: they waited 85 and 101 ms". That was wrong, and the fault is in my program:

- The loop counts from the first line of the death on the console. One second later it takes the longest silence that it has seen so far.
- But after that line the dying Linux still answered for 446 ms, while it wrote the rest of its text. So the real silence had only begun.
- The recordings show it: the two connections were silent for 2,029 and 1,818 ms and then went on, with no line missing. 562 numbers of the load were confirmed, and all are on its disk.
- **Whether the server was whole and ready for the next crash is not known.** The loop had stopped before it asked.

I replayed that rule over rounds 1 to 8. In round 7 it judged both connections too early. In rounds 1 and 2 it did so with one of the two, and that changed nothing. So it can come again.

## What is changed

`five.py` waits before it judges, until each of the two connections has had a silence of 600 ms or more, or has ended. After 20 seconds without one it judges as before. 600 ms is the limit that the loop had all along.

- **The change can only make a verdict come later.** A crash without a silence of 600 ms is still a loss.
- Nothing else is changed: not what counts as held, not the other two counters, not the module, and not the way of the orders.

| | SHA-256 of `five.py` |
|---|---|
| Rounds 1 to 8 | 7120549a7dfc8acdf4cbf091b3aaba9bde483ee542edef01cdfc8c27176c2d31 (`what.txt`) |
| Rounds 9 to 25 | 6490c766d8780374ae4944d60aa8e4a1525b99e7c464aaf324a7cc4bd0293663 ([`what-from-round-9.txt`](what-from-round-9.txt)) |

`programs/five.py` is the new one. The old one is `programs/five-rounds-1-to-8.py`.

## How it was tried before round 9

1. **The replay** (`programs/replay.py`): the loop's own code looks at the recorded moments of rounds 1 to 8, once under each rule.

```
round        the round itself   as it judged until round 8                   with the wait for a silence
irq-1        2012 and 1663 ms   2012 and 1663 ms                             2012 and 1663 ms
oops-1       2024 and 2028 ms   2024 and 2028 ms                             2024 and 2028 ms
vcpu-1       2055 and 1741 ms   2055 and 1741 ms                             2055 and 1741 ms
lockup-1   39719 and 39770 ms   39719 and 39770 ms                           39719 and 39770 ms
irq-2        2171 and 2138 ms   2171 and 2138 ms                             2171 and 2138 ms
oops-2       2202 and 2201 ms   2202 and 2201 ms                             2202 and 2201 ms
write-1                  LOST   LOST, not noticed: 85 and 101 ms             noticed: 2029 and 1818 ms, and there the recording ends   <- ANOTHER WORD
lockup-2   40528 and 40506 ms   40528 and 40506 ms                           40528 and 40506 ms
8 rounds, 1 with another word
```

2. **The tests** (`programs/test_five.py`): 87 of 87 right. One of them has the recorded moments of round 7: the old rule says "they waited 85 and 101 ms", and the new one finds 2,029 and 1,818 ms.
3. **On a virtual server,** on 29 December from 02:17 to 02:22 UTC: one `write` and one `oops`, both held, and the server died in their way. The connections were silent for 3,458 and 3,442 ms, and for 3,357 and 3,425 ms.
4. **A planted case on a virtual server** (`programs/planted_five.py`): the console shows the first line of a death, and nothing dies. The loop said "a crash that the callers did not notice: they waited 83 and 134 ms", 20.2 seconds after the order. So a crash without a silence is still a loss.
