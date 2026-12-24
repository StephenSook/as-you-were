# Our build on GitHub's public computers, with a crash

24 December 2026, six jobs of GitHub Actions at once, each on a new computer: <https://github.com/StephenSook/as-you-were/actions/runs/51659962909>. Our build of commit 9f075e0ac, made in the same run by the job before them. It is not the build of the release.

`./try ours --yes` from its first step to its last: it makes a virtual server, puts our build on it, starts a machine, talks to it from outside, crashes the server's Linux and judges what came out. `./try check` then read the files again, and refused a copy with one answer taken out (`refused.txt`).

| Job | Processor | What came out |
|---|---|---|
| 1 | AMD EPYC 9V45 | carried on, connection kept |
| 2 | AMD EPYC 9V45 | carried on, connection kept |
| 3 | AMD EPYC 9V74 | carried on, connection kept |
| 4 | AMD EPYC 9V74 | carried on, connection kept |
| 5 | AMD EPYC 7763 | not played |
| 6 | AMD EPYC 9V74 | carried on, connection kept |

Job 5 ended after it had read the name of its processor. Before the first job it was fixed that computers with an EPYC 7763 or a processor by Intel are left out: on an EPYC 7763 a machine of our build had not started before, and our build keeps machines only on processors by AMD. Every other job counts, and none was repeated.

These computers are virtual ones. The server is a virtual computer in one, and its machine one more inside that. So the times in `summary.txt` say only how long such a round took there, and are no measurement of our build.

`job-<n>` has the files of the round, `job-<n>.log` what `./try` printed. `python3 tests/rounds/arms.py check results/github-ours/job-1` counts one of them again, and `./try check` counts all of them.
