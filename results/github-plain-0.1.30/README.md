# virtax v0.1.30 alone, with a crash

My build is made from virtax v0.1.19. On 1 January 2027, at 05:47 UTC, virtax's makers published v0.1.30, the newest release when I played this, at 07:29 UTC. So I asked of that release, with nothing of mine: does a machine go on when its server's Linux panics?

**No. It is still lost.** With virtax v0.1.30 alone, on public computers of GitHub, in 4 of 4 judged rounds the connection was reset, the machine started anew and the value in its memory was gone. <!-- fact: plain-0.1.30-lost --> It was the same with [v0.1.21](../github-plain-0.1.21/README.md), [v0.1.24](../github-plain-0.1.24/README.md) and [v0.1.29](../github-plain-0.1.29/README.md) on such computers, and with [v0.1.26](../lab-plain-0.1.26/README.md) in one crash on a test computer.

It was one run of `.github/workflows/newest.yml`, with eight computers of GitHub: <https://github.com/StephenSook/as-you-were/actions/runs/53107039488>. [The plan](PLAN.md) is commit 0be558ceb, and GitHub has its push at 07:13:43 UTC on 1 January 2027 (`gh api "repos/StephenSook/as-you-were/activity?ref=refs/heads/fix/newest-030"`). The run began at 07:29:09, and the plan has not been changed since. <!-- not a result: two times of that morning --> Each computer that played ran `./try plain --yes`, the half with virtax alone of the round that `./try` plays: it makes a virtual server, installs what the makers of virtax publish, starts a machine, talks to it from outside, crashes the server's Linux and judges what came out.

The plan asked for at least 3 judged rounds, in runs of 8 computers. One run was enough. 4 of its computers had a processor by Intel and played nothing, and 4 had one by AMD. All 4 of these rounds were judged. <!-- fact: plain-0.1.30-not-played, plain-0.1.30-not-judged, plain-0.1.30-lost --> No round was played in place of another.

| Job | Processor | What the judge says | The connection, the machine, the value | A new connection was answered |
|---|---|---|---|---|
| 1 | Intel Xeon Platinum 8573C | not played | | |
| 2 | AMD EPYC 9V45 | lost everything | reset, started anew, gone | 29.1 s after the crash |
| 3 | Intel Xeon 6975P-C | not played | | |
| 4 | Intel Xeon Platinum 8573C | not played | | |
| 5 | Intel Xeon 6975P-C | not played | | |
| 6 | AMD EPYC 9V45 | lost everything | reset, started anew, gone | 30.9 s after the crash |
| 7 | AMD EPYC 9V45 | lost everything | reset, started anew, gone | 29.5 s after the crash |
| 8 | AMD EPYC 9V74 | lost everything | reset, started anew, gone | 36.1 s after the crash |

The counting program puts it like this: "4 rounds with virtax v0.1.30: 4 lost everything, 0 did not" (`counted.txt`). The table has every job of the run, and GitHub shows the run as green.

## Which virtax it was

- Release v0.1.30, commit ffa62d95155b3dc170f036f0379750c07e4de904. `vx version` said so on the server in each round, and the tag of the release on GitHub names the same commit. The makers' `manifest.json` names it too, and has dba406df9d07b3d9 as the value of `cluster`.
- The server's Linux was 7.0.0-56-generic, from Ubuntu.
- The makers' own list of sums was checked: `SHA256SUMS` has the SHA-256 384443728e2633dd03492e2f8ed396fee6a4a1c5c9f881cd789e6b1cbab67c8a, as in the plan. `./try` loads nothing of theirs that does not fit that list, and `report.txt` in each folder names every file of theirs by its SHA-256.

## What was expected

The plan expected that every judged round loses everything, and so it was.

## What it does not say

- It is one kind of crash, a panic of the server's Linux, and a machine whose memory is all it has.
- It says nothing about my build on v0.1.30, which was not made. My half of the round was not played in this run.
- GitHub gave no computer with an AMD EPYC 7763, the slow processor of other rounds here, so nothing is known of v0.1.30 on it.
- The servers are virtual computers inside virtual ones, so no time in the table is a measurement of virtax.

## The files

`job-<n>` has the raw files of a round, `job-<n>.log` what `./try` printed, and `refused.txt` what the judge said to a copy with one answer taken out. The rounds ran from commit de79a86dfe21ad31137c83d72cab4160bcd6dce0 of the branch `newest/v0.1.30`, which differs from the plan's commit only in the release that `tests/qemu/virtax.txt` names.

Count them again, on any computer with Python: `./try check results/github-plain-0.1.30/job-?`. It ends with 0.
