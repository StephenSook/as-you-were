# virtax v0.1.24 alone, with a crash

My build is made from virtax v0.1.19, and README.md of this repository compares it with v0.1.19 as its makers publish it. On 27 December 2026 they published v0.1.24, the newest release on that day. So I asked of that release, with nothing of mine: does a machine go on when its server's Linux panics?

The same crash with virtax v0.1.24 alone, on public computers of GitHub: in 4 of 4 judged rounds the machine started anew, the value in its memory was gone, and the caller's open connection was lost. In three of them it was reset, and in one it fell silent. <!-- fact: plain-0.1.24-lost --> With v0.1.19 it was the same (`../plain-0.1.19-1` to `-3`), and with v0.1.21 too ([that page](../github-plain-0.1.21/README.md)).

It was one run of `.github/workflows/newest.yml`, with eight computers of GitHub: <https://github.com/StephenSook/as-you-were/actions/runs/52190265073>. [The plan](PLAN.md) is commit aaeb7513a, and GitHub has its push at 23:46:44 UTC on 27 December 2026 (`gh api "repos/StephenSook/as-you-were/activity?ref=refs/heads/plan/plain-0.1.24"`). The run began at 23:47:00, and the plan has not been changed since. <!-- not a result: two times of that evening --> Each computer that played ran `./try plain --yes`, the control of this repository: it makes a virtual server, installs what the makers of virtax publish, starts a machine, talks to it from outside, crashes the server's Linux and judges what came out.

The plan asked for at least 3 judged rounds, in runs of 8 computers. One run was enough. 4 of its computers had a processor by Intel and played nothing, and 4 had one by AMD. All 4 of these rounds were judged. <!-- fact: plain-0.1.24-not-played, plain-0.1.24-not-judged, plain-0.1.24-lost --> No round was played in place of another.

| Job | Processor | What the judge says | The connection, the machine, the value | A new connection was answered |
|---|---|---|---|---|
| 1 | AMD EPYC 9V45 | lost everything | reset, started anew, gone | 52.8 s after the crash |
| 2 | AMD EPYC 9V74 | lost everything | reset, started anew, gone | 39.8 s after the crash |
| 3 | Intel Xeon 6975P-C | not played | | |
| 4 | Intel Xeon 6975P-C | not played | | |
| 5 | AMD EPYC 7763 | SILENT, after everything was lost | silent, started anew, gone | 162.3 s after the crash |
| 6 | AMD EPYC 9V45 | lost everything | reset, started anew, gone | 36.4 s after the crash |
| 7 | Intel Xeon Platinum 8573C | not played | | |
| 8 | Intel Xeon 6975P-C | not played | | |

The counting program puts it like this: "4 rounds with virtax v0.1.24: 3 lost everything, 0 did not, 1 silent later" (`counted.txt`). The table has every job of the run. GitHub shows the run as red, because `./try` ends with 1 after a round like that of job 5.

## Which virtax it was

- Release v0.1.24, commit f7e1cdbd367136525934cd8ce0f84f4637a5a61b. `vx version` said so on the server in each round, and the tag of the release on GitHub names the same commit. The makers' `manifest.json` names it too, and has 725b80e7220e75ca as the value of `cluster`.
- The server's Linux was 7.0.0-56-generic, from Ubuntu.
- The makers' own list of sums was checked: `SHA256SUMS` has the SHA-256 191998ac5dfb77721834c69c23857039eb38af7bbb344ee7900270e0cacafce0, as in the plan. `./try` loads nothing of theirs that does not fit that list, and `report.txt` in each folder names every file of theirs by its SHA-256.

## The one on an EPYC 7763

Job 5 is the only round on this processor, and it took longest. The crash took everything, and the machine that was started anew answered 162.3 s after it. At the last look, from 233 s to 265 s after the crash, none of 48 new connections was answered. The caller's old connection got no answer and no reset. Its last question had arrived before the crash, so it is not sent again. <!-- not a result: one round, from counted.txt -->

Why the new machine fell silent is not known, and I do not take it for a finding about virtax: the server is a virtual computer inside a virtual one there, and its machine one more inside that. With v0.1.21 the two rounds in which such a look was not answered at once were on this processor too, and `../silent-before` tells of others, with virtax alone and with my build.

## What was expected

The plan expected that every judged round loses everything, and so it was. It also said that the open connection may fall silent where it was reset before, by a line in the notes of v0.1.22. That happened in one round of the four. One round does not show that this line is the reason.

## What it does not say

It is one kind of crash, a panic of the server's Linux, and a machine whose memory is all it has. It says nothing about my build on v0.1.24, which was not made. No time in the table is a measurement of virtax, for the reason above.

## The files

`job-<n>` has the raw files of a round, `job-<n>.log` what `./try` printed, and `refused.txt` what the judge said to a copy with one answer taken out. Job 5 ended before that step. The rounds ran from commit f65b884c61397b57495eda07dd6d9a6d8b8d2722 of the branch `newest/plain-0.1.24`, which differs from the plan's commit only in the release that `tests/qemu/virtax.txt` names.

Count them again, on any computer with Python: `./try check results/github-plain-0.1.24/job-?`. It ends with 1, because of job 5.
