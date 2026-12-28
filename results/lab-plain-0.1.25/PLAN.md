# virtax v0.1.25 alone, with a crash: what is fixed before the round

State: written on 28 December 2026, 10:29 UTC, before any round of it. Nothing below has a result yet.

## Why

My build is made from virtax v0.1.19, and the comparison in README.md is with v0.1.19 as its makers publish it. The same crash was played with v0.1.21 on 25 December ([the page](../github-plain-0.1.21/README.md)). On 28 December 2026, at 08:26 UTC, they published v0.1.25. So: when the Linux of a server panics, does a machine of v0.1.25 go on, or is it still lost?

## What is played

- `./try plain --yes`, the same half with virtax alone that the comparison comes from: the same virtual server, machine, caller, crash and judge. The server gets 4 GiB of memory and nothing of mine.
- One file is another one: `tests/qemu/virtax.txt` names v0.1.25, 97 MB, and the SHA-256 of its `SHA256SUMS`, 3e7012a0842616bf7a01da086acefa65a3a694e05810172032d8398e082758f9. That sum is the same at the place from which `./try` loads and on the release page on GitHub, and the list in it names every other file that is loaded. This change is one commit, and only on the branch that plays the round, since my build stays on v0.1.19.
- It is played on a test computer, as a virtual server in QEMU there, and not on GitHub. The computer has an AMD EPYC 4345P.
- One round. If the judge gives it no verdict, one more round is played, and no more. Both are then listed.

## What counts

The judge is the one of every round, `./try check`, and nothing in it is changed for this. It says what became of the open connection, of the machine (by its boot id) and of a value that was only in its memory.

- **Lost everything:** the connection was reset or fell silent, the machine started anew from its disk, and the value is gone. A round in which the new machine answered and fell silent later is one of these too, and the page says it beside the round, in the judge's own word.
- **Not everything was lost:** any other judged round with a crash. If there is one, it says so here and wherever the result is told.
- **No verdict:** INCOMPLETE or INVALID.

The raw files of each round and what `./try` printed are kept here. A copy of the round with one answer taken out goes to the judge too, as on GitHub, and what it says is kept.

## What I expect

The round loses everything, as with v0.1.19 and v0.1.21. The notes of v0.1.25 name nothing that keeps a machine over a panic of its server's Linux: they do not have the word "panic", and "crash" only once, in a line about the records of ACME challenges in the control program.

## What this cannot say

It is about one kind of crash, a panic of the server's Linux, with one machine whose memory is all it has. It is one round, so it says what can happen and not how often. It says nothing about my build on v0.1.25, which was not made. The server is a virtual computer, so no time from here is a measurement of virtax.
