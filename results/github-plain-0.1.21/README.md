# virtax v0.1.21 alone, with a crash

Our build is made from virtax v0.1.19, and README.md of this repository compares it with v0.1.19 as its makers publish it. On 25 December 2026 they published v0.1.21. So we asked of that release, with nothing of ours: does a machine go on when its server's Linux panics?

The same crash with virtax v0.1.21 alone, on public computers of GitHub: in 4 of 4 judged rounds the connection was reset, the machine started anew and the value in its memory was gone. <!-- fact: plain-0.1.21-lost --> With v0.1.19 it was the same (`../plain-0.1.19-1` to `-3`).

It was one run of `.github/workflows/newest.yml`, with eight computers of GitHub: <https://github.com/StephenSook/as-you-were/actions/runs/51802523340>. `PLAN.md` was written and pushed before it, and has not been changed since. Each computer that played ran `./try plain --yes`, the control of this repository: it makes a virtual server, installs what the makers of virtax publish, starts a machine, talks to it from outside, crashes the server's Linux and judges what came out.

The plan asked for at least 3 judged rounds, in runs of 8 computers. One run was enough. 3 of its computers had a processor by Intel and played nothing, and 5 had one by AMD. Of these 5 rounds 4 were judged and 1 is INCOMPLETE. <!-- fact: plain-0.1.21-not-played, plain-0.1.21-not-judged, plain-0.1.21-lost --> No round was played in place of another.

| Job | Processor | What the judge says | The connection, the machine, the value | A new connection was answered |
|---|---|---|---|---|
| 1 | Intel Xeon Platinum 8573C | not played | | |
| 2 | AMD EPYC 7763 | SILENT, after everything was lost | reset, started anew, gone | 129.3 s after the crash |
| 3 | AMD EPYC 9V45 | lost everything | reset, started anew, gone | 42.6 s after the crash |
| 4 | AMD EPYC 9V45 | lost everything | reset, started anew, gone | 41.4 s after the crash |
| 5 | Intel Xeon 6975P-C | not played | | |
| 6 | AMD EPYC 9V45 | lost everything | reset, started anew, gone | 42.7 s after the crash |
| 7 | AMD EPYC 7763 | INCOMPLETE, no verdict | not judged | |
| 8 | Intel Xeon 6973P-C | not played | | |

The counting program puts it like this: "4 rounds with virtax v0.1.21: 3 lost everything, 0 did not, 1 silent later", and "1 rounds have no result" (`counted.txt`). The table has every job of the run. GitHub shows the run as red, because `./try` ends with 1 after a round like that of job 2, and with 2 when a round has no verdict, like that of job 7. The note that the workflow put beside job 2 there, that its machine "did not lose everything", is wrong: it lost everything and fell silent later.

## Which virtax it was

- Release v0.1.21, commit defc4b89c7bf02fb8206424f1e828d8444fabe9f. `vx version` said so on the server in each round, and the tag of the release on GitHub names the same commit. The makers' `manifest.json` names it too, and has 8c7846ee18fee6db as the value of `cluster`.
- The server's Linux was 7.0.0-56-generic, from Ubuntu.
- The makers' own list of sums was checked: `SHA256SUMS` has the SHA-256 f1445eb6f4750fc387ff9350d5cee3960b3607bc5025b120f92764287325e4ec, as in the plan. `./try` loads nothing of theirs that does not fit that list, and `report.txt` in each folder names every file of theirs by its SHA-256.

## The two on an EPYC 7763

Before the crash and after it, the judge looks at the machine with 16 new connections for each of its processors, all at once. Both rounds in which such a look was not answered at once were on this processor, where the rounds took longest.

- Job 2: the crash took everything, and the machine that was started anew answered. At the last look, from 200 s to 232 s after the crash, none of 48 new connections was answered.
- Job 7: at a look before the crash nothing was answered at the first try, and all 32 connections at the second one. So the judge says that the machine was silent before the crash already, and gives no verdict. Over the caller's old connection the machine answered until the crash, and the longest wait between two answers was 0.3 s.

Why is not known, and we do not take it for a finding about virtax: the server is a virtual computer inside a virtual one there, and its machine one more inside that. `../silent-before` tells of other rounds on such computers that fell silent, with virtax alone and with our build.

## What the plan did not foresee

- It knows no round that lost everything and was silent later. Job 2 is one. It is listed by the judge's own word, and not among the 3.
- When `./try` ends with 1, the workflow of this run printed "its machine did not lose everything". For job 2 that is wrong, as the lines of the judge above it say. The sentence is another one since then. Nothing else in the workflow was changed.

## What it does not say

It is one kind of crash, a panic of the server's Linux, and a machine whose memory is all it has. It says nothing about our build on v0.1.21, which was not made. No time in the table is a measurement of virtax, for the reason above.

## The files

`job-<n>` has the raw files of a round, `job-<n>.log` what `./try` printed, and `refused.txt` what the judge said to a copy with one answer taken out. Jobs 2 and 7 ended before that step. The rounds ran from commit 7471cb7eb6c9f6d047bb0f88d5b8c04c82bdcf32 of the branch `newest/plain-0.1.21`, which differs from the commit before it only in the release that `tests/qemu/virtax.txt` names.

Count them again, on any computer with Python: `./try check results/github-plain-0.1.21/job-?`. It ends with 2, because of job 7.
