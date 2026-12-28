Added 28 December 2026: a second round under [PLAN-2.md](PLAN-2.md) is in [ROUND-2.md](ROUND-2.md). Nothing below this line has changed.

# A language model answers, and its server's Linux panics in the middle of the sentence

**By the plan's rule, the round with my release is NOT AS EXPECTED.** Its silence came in two parts: 4.882 s, then one lone piece, then 2.075 s, and the second part is over the plan's bound of 2 s. <!-- not a result: one round -->

What did hold, read from the caller's own files of that round:

- The answer went on to its end mark, on the same TCP connection that asked.
- It came from the same start of the machine: the same boot id before the crash and after it, and the same process id of the server program.
- Its text is byte for byte the text of the same question asked again after the round: 3,001 events each. <!-- not a result: one round -->

The control, virtax v0.1.19 alone, stopped as the plan wants: after 632 events nothing more came for 300 s, and the server started anew. <!-- not a result: one round of a control -->

[`PLAN.md`](PLAN.md) was written and published before both rounds, with the trial without a crash before it (`trial-1`, `trial-2`), and has not been changed since.

| Round | Virtax | What the judge says | The connection | The start of the machine | The text | The pauses at the crash |
|---|---|---|---|---|---|---|
| `ours-1` | my release, of commit 16489dd1d8 | NOT AS EXPECTED | one, to the end mark | the same | the same as asked again | 4.882 s, one piece, 2.075 s |
| `plain-1` | v0.1.19 alone | STOPPED | silent after 632 events | started anew | cut | |

## The lone piece

The last piece before the panic came 0.440 s after the order to crash. One piece came 5.322 s after the order, the next one 2.075 s after that, and from then on one every 15 ms or so, as before the crash, to the end. <!-- not a result: one round -->

Why the one piece came alone is not shown: no packets were recorded in this round. A guess, not tested: the machine's TCP sent that piece after the comeback, and what came after it waited for TCP's next repeat. [docs/LIMITS.md](../../docs/LIMITS.md) tells of such a wait ("After a long silence one connection of many can stand still"), and [docs/NUMBERS.md](../../docs/NUMBERS.md#how-long-callers-wait) of how TCP makes it.

## A fault of my program

The judge takes the moment of the order to crash for the moment of the crash. `tests/qemu/server.sh crash` sent the order on to the server and came back 0.436 s after it; the server's Linux then panicked at once, as its console shows ("sysrq: Trigger a crash", then the panic line). So what the judge reports as "the pause across the crash" is an ordinary pause of 15 ms. That has no effect on the verdict: with the panic's own moment, the second part of the silence, 2.075 s, is still over the bound. <!-- not a result: one round -->

## What comes next

A second round, under [a new plan](PLAN-2.md) that was written and published before it: it takes the moment of the crash from the panic line on the server's console, and counts a silence in parts as one, up to the first piece after which the pieces come at the trial's pace again. This page and PLAN.md stay as they are.

## The files

- `ours-1` and `plain-1` hold what `tests/rounds/sentence.py` wrote down: each piece of bytes with its time (`pieces.jsonl`), the bytes themselves (`answer.bin.gz`, and in `ours-1` also `again.bin.gz`, the question asked again), what the caller's Linux said of its connection (`wire.jsonl`), the machine's boot id and the program's process id before and after (`machine.jsonl`), the order to crash (`crash.json`), the server's console (`console.txt.gz`), and the judge's words (`verdict.txt`). `ours-1/status.txt` is what `raise status` said before the crash.
- The bytes and the consoles are packed with gzip and are otherwise as they came.
- Both rounds were played with the programs of a lab commit, 7050886a9. The ones in `tests/rounds` are those, with the additions of the new plan; on these two rounds they say what they said then.

Count it again:

```
python3 tests/rounds/sentence_judge.py results/sentence/ours-1    # NOT AS EXPECTED: it ends with 1
python3 tests/rounds/sentence_judge.py results/sentence/plain-1   # STOPPED, as the control has to: it ends with 0
python3 tests/rounds/sentence_judge.py --trial results/sentence/trial-2
```
