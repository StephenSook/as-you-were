# A language model answers, and its server's Linux panics in the middle of the sentence: the second round

**By the rules of [`PLAN-2.md`](PLAN-2.md), the round with my release WENT ON.** The answer went on to its end mark on the same TCP connection that asked, from the same start of the machine and of its program, and its text is byte for byte the text of the same question asked again: 3,001 events each. Its silence lasted 6.849 s, from the last piece before the panic to the first piece after which the pieces came at the trial's pace again, and no other pause was 2 s or longer. <!-- not a result: one round -->

The silence came in parts again: one piece came 0.002 s after the caller saw the panic line, one more alone 3.261 s after it, and from 6.834 s on one every 15 ms or so, as before the crash. <!-- not a result: one round -->

These 6.849 s are longer than the silences of 1.86 to 3.45 s that [the front page](../../README.md) shows for callers of a small counting program on the rented server, and this round does not show why. A guess, not tested: as in the first round, the machine's TCP sent the lone piece after the comeback, and what came behind it waited for TCP's next repeat. [docs/LIMITS.md](../../docs/LIMITS.md) tells of such a wait ("After a long silence one connection of many can stand still"). <!-- not a result: one round, and the numbers of the page that is named -->

The control, virtax v0.1.19 alone, STOPPED, as the plan wants: after 630 events nothing more came for 300 s, the caller's connection was still open and silent, and the server started anew. <!-- not a result: one round of a control -->

PLAN-2.md was written and published before both rounds and has not been changed since. The first round and its page stay as they are ([`README.md`](README.md)).

| Round | Virtax | What the judge says | The connection | The start of the machine | The text | The silence at the crash |
|---|---|---|---|---|---|---|
| `ours-2` | my release, of commit 16489dd1d8 | WENT ON | one, to the end mark | the same | the same as asked again | 6.849 s, in parts |
| `plain-2` | v0.1.19 alone | STOPPED | silent after 630 events | the server started anew | cut | |

## The files

- `ours-2` and `plain-2` hold what `tests/rounds/sentence.py` wrote down, in the same files as the first round ([README.md](README.md#the-files)), with `"plan": 2` in each `meta.json`. `ours-2/status.txt` is what `raise status` said before the crash.
- In `plain-2`, `wire.jsonl` says that the caller's connection was still established when the caller gave up, 300 s after the order to crash. The `OSError` at the end of `pieces.jsonl` is the caller closing its own end then. <!-- not a result: one round of a control -->
- The bytes and the consoles are packed with gzip and are otherwise as they came.
- Both rounds were played with the programs of a lab commit, d679fbd57. Its `tests/rounds/sentence.py` and `tests/rounds/sentence_judge.py` are byte for byte the ones here.

Count it again:

```
python3 tests/rounds/sentence_judge.py results/sentence/ours-2    # WENT ON: it ends with 0
python3 tests/rounds/sentence_judge.py results/sentence/plain-2   # STOPPED, as the control has to: it ends with 0
```
