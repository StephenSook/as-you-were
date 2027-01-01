# virtax v0.1.29 alone, with a crash

My build is made from virtax v0.1.19. On 31 December 2026, at 07:16 UTC, virtax's makers published v0.1.29, the newest release when I played this, at 21:37 UTC. So I asked of that release, with nothing of mine: does a machine go on when its server's Linux panics?

**No. It is still lost.** With virtax v0.1.29 alone, on public computers of GitHub, in 5 of 5 judged rounds the connection was reset, the machine started anew and the value in its memory was gone. <!-- fact: plain-0.1.29-lost --> It was the same with [v0.1.21](../github-plain-0.1.21/README.md) and [v0.1.24](../github-plain-0.1.24/README.md) on such computers, and with [v0.1.26](../lab-plain-0.1.26/README.md) in one crash on a test computer.

It was one run of `.github/workflows/newest.yml`, with eight computers of GitHub: <https://github.com/StephenSook/as-you-were/actions/runs/53042360034>. [The plan](PLAN.md) is commit 375d86e0b, and GitHub has its push at 21:37:21 UTC on 31 December 2026 (`gh api "repos/StephenSook/as-you-were/activity?ref=refs/heads/fix/newest-29"`). The run began at 21:37:44, and the plan has not been changed since. <!-- not a result: two times of that evening --> Each computer that played ran `./try plain --yes`, the half with virtax alone of the round that `./try` plays: it makes a virtual server, installs what the makers of virtax publish, starts a machine, talks to it from outside, crashes the server's Linux and judges what came out.

The plan asked for at least 3 judged rounds, in runs of 8 computers. One run was enough. 3 of its computers had a processor by Intel and played nothing, and 5 had one by AMD. All 5 of these rounds were judged. <!-- fact: plain-0.1.29-not-played, plain-0.1.29-not-judged, plain-0.1.29-lost --> No round was played in place of another.

| Job | Processor | What the judge says | The connection, the machine, the value | A new connection was answered |
|---|---|---|---|---|
| 1 | Intel Xeon 6973P-C | not played | | |
| 2 | AMD EPYC 9V74 | lost everything | reset, started anew, gone | 32.6 s after the crash |
| 3 | AMD EPYC 9V45 | lost everything | reset, started anew, gone | 31.3 s after the crash |
| 4 | Intel Xeon Platinum 8573C | not played | | |
| 5 | Intel Xeon 6975P-C | not played | | |
| 6 | AMD EPYC 9V74 | lost everything | reset, started anew, gone | 31.7 s after the crash |
| 7 | AMD EPYC 9V45 | lost everything | reset, started anew, gone | 30.0 s after the crash |
| 8 | AMD EPYC 9V74 | lost everything | reset, started anew, gone | 33.4 s after the crash |

The counting program puts it like this: "5 rounds with virtax v0.1.29: 5 lost everything, 0 did not" (`counted.txt`). The table has every job of the run, and GitHub shows the run as green. The runs with v0.1.21 and v0.1.24 are red there, although each judged round lost everything: in both runs a new machine fell silent later, and with v0.1.21 one more round had no verdict. `./try` does not end with 0 after such a round.

## Which virtax it was

- Release v0.1.29, commit 9b72aa87b587c453deee2bed14985a1e7dbb6124. `vx version` said so on the server in each round, and the tag of the release on GitHub names the same commit. The makers' `manifest.json` names it too, and has d1c2a2fb533ba4f0 as the value of `cluster`.
- The server's Linux was 7.0.0-56-generic, from Ubuntu.
- The makers' own list of sums was checked: `SHA256SUMS` has the SHA-256 dbd040441d5030233b10844b15c89176e64fbfa1825ca5bf1c1ab48bc1256803, as in the plan. `./try` loads nothing of theirs that does not fit that list, and `report.txt` in each folder names every file of theirs by its SHA-256.

## What was expected

The plan expected that every judged round loses everything, and so it was.

## What it does not say

- It is one kind of crash, a panic of the server's Linux, and a machine whose memory is all it has.
- It says nothing about my build on v0.1.29, which was not made. My half of the round was not played in this run.
- GitHub gave no computer with an AMD EPYC 7763, the slow processor of other rounds here, so nothing is known of v0.1.29 on it.
- The servers are virtual computers inside virtual ones, so no time in the table is a measurement of virtax.

## The files

`job-<n>` has the raw files of a round, `job-<n>.log` what `./try` printed, and `refused.txt` what the judge said to a copy with one answer taken out. The rounds ran from commit 3827513a1d81fb7a155818a93fe0bd6f0907b5bb of the branch `newest/v0.1.29`, which differs from the plan's commit only in the release that `tests/qemu/virtax.txt` names.

Count them again, on any computer with Python: `./try check results/github-plain-0.1.29/job-?`. It ends with 0.
