# The language model, a second round: what is fixed before it

State: written on 28 December 2026, after the two rounds of [`PLAN.md`](PLAN.md) and before any round of this plan. Nothing below has a result yet.

## Why there is a second plan

The first plan's round with my release went on to its end mark on the same connection, from the same start of the machine, and with every byte. But its silence came in two parts: 4.882 s, then one lone piece, then 2.075 s. The first plan allowed one pause across the crash and no other one of 2 s or more, so that round is NOT AS EXPECTED, and it stays so ([`README.md`](README.md)). The first plan's judge also took the moment of the order to crash for the moment of the crash, which came 0.436 s later. <!-- not a result: one round -->

This plan changes those two things, and nothing else. It is written after I saw that round, and it says so here.

## What is the same as in the first plan

The model and its file, the image of llama.cpp's server, the machine of 1 GiB, the question with its words and all its settings (temperature 0, `top_k` 1, seed 20261228, one thread, `n_predict` 3000), the caller, the order to crash once the first fifth of the answer has come, and points 1, 2 and 4 of what counts. One round with my release, the release of commit 16489dd1d8 with its second Linux ready, and one control with virtax v0.1.19 alone, which starts again by itself after the panic.

## What is new

- **The moment of the crash** is the moment at which the caller sees the panic line ("Kernel panic - not syncing") in the server's console, in the caller's own clock. The program that writes the pieces down reads the console for it, from the order on.
- **The silence** lasts from the last piece before that moment to the first piece from which on ten pauses in a row are each shorter than 0.25 s. In the trial the longest pause was 116 ms, so 0.25 s is the trial's pace with room to spare.
- **Point 3:** every pause outside the silence is shorter than 2 s, as in the first plan.
- Each round of this plan has `"plan": 2` in its `meta.json`, and the judge holds it by these rules. The rounds of the first plan keep the first plan's rules and verdicts.

## What counts

The round with my release **goes on** only if all four hold: one connection to the end mark, the same start of the machine and of its program, point 3 as above, and the text byte for byte the text of the same question asked again after the round. If the console shows no panic line, the round has no result, and it is told as such. The control **stops** if the connection is reset or falls silent before the end mark.

A round that breaks off before the order to crash is no result: it is named, and played once more under a new name. From the order on it counts. Nothing is played again for its verdict.

## What I expect

My release: the answer goes on after one silence of a few seconds, perhaps in parts. The control: the connection is lost and the answer is cut.

## What this cannot say

One round of each, on virtual servers: what can happen, and not how often. A small model on one thread is no load, and the times are those of a virtual server inside a test computer. The model's answer is not judged for its sense, only for its bytes.
