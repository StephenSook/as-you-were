# The server's Linux panics while virtax takes a point of a machine

`vx machine capture <machine>` takes a point: the machine's memory and disks at one instant. For that virtax holds the machine still for a moment, and then the point is written out. What if the server's Linux panics in the middle?

**In 15 of 15 crashes the machine went on with its memory and both connections.** But two things are worse than after another crash:

- **When the panic comes while the machine stands still, it stands still for longer.** It comes back as it was, and only virtax's worker lets it go on. The callers then heard nothing for 10.6 to 12.1 s, and else for 3.1 to 3.6 s.
- **The point of that moment can stay unready.** That was so in 6 of the 13 crashes after which I looked. virtax says neither "ready" nor "failed" of it, and in the longest look it was not ready after 10 minutes. It can be removed, and a new point works at once.

<!-- not a result: uncounted rounds, their files are here -->

29 December 2026, virtual servers, 969a6ec05115 (a lab commit, public as fb0fea232ff3, the same tree). One machine of 512 MiB with two callers is judged in each round.

## The rounds

The command itself answers after 4 to 11 ms, and a calm point is ready after 0.26 to 0.52 s. The panic is ordered so many ms after the command:

| Ordered after | Rounds | The machine stood still at the panic | The callers heard nothing for | The point of that moment |
|---:|---:|---:|---|---|
| 20 ms | 3 | 3 | 11.0 to 11.8 s | ready in 2, not looked at in 1 |
| 60 ms | 3 | 1 | 3.2 to 3.6 s, and 11.0 s in the one that stood still | not ready in 2, not looked at in 1 |
| 100 ms | 3 | 1 | 3.4 to 3.5 s, and 12.1 s in the one that stood still | ready in 1, not ready in 2 |
| 140 ms | 3 | 0 | 3.1 to 3.5 s | ready in 2, not ready in 1 |
| 175 ms | 2 | 0 | 3.2 to 3.4 s | ready in 1, not ready in 1 |
| 215 ms | 1 | 0 | 3.2 s | ready |

<!-- not a result: read in said.txt of each round -->

- The order is an order: the panic itself comes a little later, and not always equally much.
- **A ready point was whole.** In 5 of the 7 crashes with a ready point I started a machine from it. In the other 2 my order for that was wrong, or there was no room. Its program was the same start as that of the judged machine, went on counting from that instant, and found no wrong page in its memory, 5 of 5.
- A point from before and one from after were whole in the same way each time: 33 of 33 with those of the control below. `python3 count.py .` counts them out of the files, and the longest wait of each caller. <!-- not a result: what count.py prints -->

## Is that virtax's own way?

No Linux crashed in the control. virtax's worker alone was killed at that moment and started again, 5 times: after 20, 60, 100, 140 and 220 ms.

- The point was ready in the end in 5 of 5, and whole in the 4 from which a machine was started. So the unready ones come from the way back through my second Linux, and not from virtax. I think that the worker there takes the machine over and not the rest of its point. I did not look for that in the code.
- The machine stood still longer there too, when the worker was killed at such a moment: 2.8 to 3.1 s in three of the five. <!-- not a result: read in said.txt of each round -->

## What to do after a crash

`vx point list` shows which points are not ready. A point that was being taken in the crash and is still not ready after a minute will not get ready by itself, as far as I saw. Remove it (`vx point remove <point>`) and take a new one.

## The files

`plan.md` was written before the first round and was not public. It has every change with its time: in the first pass my judge did not know the word for a machine that stands still and gave up in two rounds, and my program stopped at each point that was not ready. So the second pass was played with a program that goes on, and more rounds came after it. `capture.py` is that last program. Each folder is named by its pass, by what was ended (the server's Linux or the worker), and by the time after the command. It has what the round said (`said.txt`), the machine's own file and every line of the callers. The last line of a control in `said.txt` is "NOT HELD (2)": my judge says that of each round without a crash.
