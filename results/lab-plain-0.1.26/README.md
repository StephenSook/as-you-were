# virtax v0.1.26 alone, with a crash

On 29 December 2026 virtax's makers published v0.1.26. My build is made from v0.1.19. So I asked of the new release, with nothing of mine: does a machine go on when its server's Linux panics?

**No. It was lost, as with the releases before it.** One crash of a virtual server on a test computer: the open connection was reset, the machine started anew, and the value in its memory was gone. <!-- not a result: one round of a control -->

[`PLAN.md`](PLAN.md) was written before the round and has not been changed since. **It was not public before the round.** It was committed in my private repository at 06:10 UTC, as commit `26940fe81288`, and the round began at 07:53 UTC. Its SHA-256 is `bc7857230a5995b60c91bf7368a9f64b93f95351cdc777e0206d0535c55254fe`. It asked for one round, and for one more only if the judge gave the first no verdict. The first one had a verdict.

| Round | What the judge says | The connection, the machine, the value | A new connection was answered |
|---|---|---|---|
| 1 | lost everything | reset, started anew, gone | 11.7 s after the order to crash |

In the judge's words (`check.txt`): "CONTROL plain virtax v0.1.26: connection reset, boot id different, value gone", and "1 rounds with virtax v0.1.26: 1 lost everything, 0 did not". Over the open connection the machine answered 114 questions before the crash was ordered, and 4 after it until the server's Linux had stopped. When the judge last looked, 78 s after the crash, the new machine answered 96 of 96 new connections. <!-- not a result: one round of a control -->

## Which virtax it was

- Release v0.1.26, commit e16fa162809ef631bdc10aac1d9501f014ade150. `vx version` said so on the server (`round-1/meta.json`).
- `SHA256SUMS` of the release has the SHA-256 dd7bbe127ddba8a9911e1327eafaca89ab4ee42a93d27398e47a6e5228a8cef7, as in the plan. `./try` loads nothing of theirs that does not fit that list.
- The server's Linux was 7.0.0-56-generic, from Ubuntu, in QEMU on a test computer with an AMD EPYC 4345P.

## The judge's control

A copy of the round with one answer taken out of `caller.jsonl`, and its sum made anew, has to be refused. It was: `./try check` said INCOMPLETE for it, "line 118 of 237 is not what has to come there", and ended with 2 (`refused.txt`). `refused-copy` has the two files in which the copy differs. The others are those of `round-1`.

## What it does not say

It is one kind of crash, one machine and one round, so it says what can happen and not how often. It says nothing about my build on v0.1.26, which was not made. The server is a virtual computer, so no time in the table is a measurement of virtax.

## The files

- `round-1` has the raw files of the round, as `./try` left them. Its `SHA256SUMS` holds.
- `try.log` is what `./try plain --yes` printed, `round-1.log` the round's own log, and `control.log` what the script around both said. `check.txt` is the judge's verdict.
- In `try.log`, `control.log` and `round-1/report.txt` the folders of the test computer are written as `<folder>` and `<cache>`. No other byte is changed, and none of the three is in `SHA256SUMS`.
- The round ran from the commit of the plan, which also names the release in `tests/qemu/virtax.txt`: `version 0.1.26`, `megabytes 97`, and the sum above. My build stays on v0.1.19, so that change is not in this repository.

Count it again, on any computer with Python: `./try check results/lab-plain-0.1.26/round-1`. It ends with 0.
