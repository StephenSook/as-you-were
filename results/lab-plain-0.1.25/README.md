# virtax v0.1.25 alone, with a crash

My build is made from virtax v0.1.19, and README.md of this repository compares it with v0.1.19 as its makers publish it. On 28 December 2026 they published v0.1.25. So I asked of that release, with nothing of mine: does a machine go on when its server's Linux panics?

The same crash with virtax v0.1.25 alone, on a virtual server of a test computer: the connection was reset, the machine started anew and the value in its memory was gone. That is what happened with v0.1.19 and with v0.1.21 too. <!-- not a result: one round of a control -->

[`PLAN.md`](PLAN.md) was written and pushed before the round, and has not been changed since. On GitHub its SHA-256 is `038792ee499282c06b4bccc8a4df7649ff81456446f51390070b02634ce7ca7c`. It asked for one round, and one more only if the judge gave the first no verdict. The first one had a verdict.

| Round | What the judge says | The connection, the machine, the value | A new connection was answered |
|---|---|---|---|
| 1 | lost everything | reset, started anew, gone | 12.6 s after the order to crash |

In the judge's words (`check.txt`): "CONTROL plain virtax v0.1.25: connection reset, boot id different, value gone", and "1 rounds with virtax v0.1.25: 1 lost everything, 0 did not". Over the open connection the machine answered 113 questions before the crash was ordered, and 4 after it until the server's Linux had stopped. When the judge last looked, 79 s after the crash, the new machine answered 96 of 96 new connections. <!-- not a result: one round of a control -->

## Which virtax it was

- Release v0.1.25, commit b04059eb6d59dd6b3a74f2d1f6763a46e4064843. `vx version` said so on the server (`round-1/meta.json`), and the tag of the release on GitHub names the same commit.
- The makers' own list of sums was checked: its `SHA256SUMS` has the SHA-256 3e7012a0842616bf7a01da086acefa65a3a694e05810172032d8398e082758f9, as in the plan. `./try` loads nothing of theirs that does not fit that list.
- The server's Linux was 7.0.0-56-generic, from Ubuntu, in QEMU on a test computer with an AMD EPYC 4345P.
- `./try doctor` said before the round that the computer had all it needs, so `--yes` changed nothing on it.

## The judge's control

A copy of the round with one answer taken out of `caller.jsonl`, and its sum made anew, has to be refused. It was: `./try check` said INCOMPLETE for it, "line 116 of 235 is not what has to come there", and ended with 2 (`refused.txt`).

## What it does not say

It is one kind of crash, a panic of the server's Linux, and a machine whose memory is all it has. It is one round, so it says what can happen and not how often. It says nothing about my build on v0.1.25, which was not made. The server is a virtual computer, so no time in the table is a measurement of virtax.

## The files

- `round-1` has the raw files of the round, as `./try` left them. Its `SHA256SUMS` holds.
- `try.log` is what `./try plain --yes` printed, and `round-1.log` the round's own log. `check.txt` is what the judge said, and `refused.txt` what it said to the copy with one answer less.
- In `try.log` and in `round-1/report.txt` the folders of the test computer are written as `<folder>`, `<cache>` and `<drive>`. No other byte is changed, and neither file is in `SHA256SUMS`.
- The round ran from a lab commit: this plan, and one change to `tests/qemu/virtax.txt`, which named the release so: `version 0.1.25`, `megabytes 97`, `sums 3e7012a0842616bf7a01da086acefa65a3a694e05810172032d8398e082758f9`. My build stays on v0.1.19, so that change is not in this repository.

Count it again, on any computer with Python: `./try check results/lab-plain-0.1.25/round-1`. It ends with 0.
