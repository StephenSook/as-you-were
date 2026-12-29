# virtax v0.1.26 alone, with a crash: what is fixed before the round

State: written on 29 December 2026, 06:10 UTC, before any round of it. Nothing below has a result yet.

## Why

On 29 December 2026, at 05:04 UTC, virtax's makers published v0.1.26. With v0.1.25, the release before it, the machine was lost in the one crash that I played ([that page](https://github.com/StephenSook/as-you-were/blob/355b43b9f483222e79af3ac27fbfe2ea2d7b5105/results/lab-plain-0.1.25/README.md)). So: when the Linux of a server panics, does a machine of v0.1.26 go on, or is it still lost?

## What is played

- `./try plain --yes`, as with v0.1.25: the same virtual server, machine, caller, crash and judge. The server gets 4 GiB of memory and nothing of mine.
- One file is another one: `tests/qemu/virtax.txt` names v0.1.26 and the SHA-256 of its `SHA256SUMS`, dd7bbe127ddba8a9911e1327eafaca89ab4ee42a93d27398e47a6e5228a8cef7. That is the sum that the release page on GitHub gives. This change is one commit, and only on the branch that plays the round.
- It is played on a test computer, as a virtual server in QEMU there. The computer has an AMD EPYC 4345P.
- One round. If the judge gives it no verdict, one more round is played, and no more. Both are then listed.

## What counts

The judge is the one of every round, `./try check`, and nothing in it is changed for this.

- **Lost everything:** the connection was reset or fell silent, the machine started anew from its disk, and the value that was only in its memory is gone.
- **Not everything was lost:** any other judged round with a crash. If there is one, it says so wherever the result is told.
- **No verdict:** INCOMPLETE or INVALID.

A copy of the round with one answer taken out goes to the judge too, and has to be refused.

## What I expect

The round loses everything, as with the releases before it. The notes of v0.1.26 name nothing that keeps a machine over a panic of its server's Linux.

## What this cannot say

It is one kind of crash, one machine and one round, so it says what can happen and not how often. It says nothing about my build on v0.1.26, which was not made. The server is a virtual computer, so no time from here is a measurement of virtax.
