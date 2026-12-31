# My build on GitHub's public computers, with a crash

Until 24 December 2026 `./try` played 33 rounds with this build on such computers, in five runs. `all-rounds.txt` lists each with its verdict: 21 carried on, one is LOST, and 11 have no verdict.

The lost one is job 30 of run 51678261218, on an AMD EPYC 7763. The machine went on and a new connection was answered, but the old one gave its last answer 19.7 s after the crash. Its caller waited 152 s more for the next one, and then gave up. `./try` said `LOST As You Were on virtax v0.1.19: connection broken off, boot id same, value kept`. Why is not known. Its files are in `lost-51678261218-30`.

`tries.txt` says for each of the 33 rounds whether the worker had given up a try to start the machine's program. It had in the lost one and in the six others that ended badly, in two that carried on, and as far as the logs show in no other. That is a trace and no cause: the file names what speaks against it.

In 20 of 21 rounds that carried on I asked that connection only until 8.9 to 18.8 s after the crash, so a loss as late as this one would not have shown there. [`../github-long`](../github-long/README.md) has a longer look, of 31 December 2026 with the build that I hand in: each first caller was asked for at least 600 s after the crash. 64 of 64 judged crashes went on, and 54 more rounds have no verdict. Among them are all 46 on an AMD EPYC 7763, the processor of the lost round here, so that look says nothing about it.

What follows is the first run. The files of the other rounds are not here.

## The first run

24 December 2026, six jobs of GitHub Actions at once, each on a new computer: <https://github.com/StephenSook/as-you-were/actions/runs/51659962909>. My build of commit 9f075e0ac, made in the same run by the job before them. It is not the build of the release.

`./try ours --yes` from its first step to its last: it makes a virtual server, puts my build on it, starts a machine, talks to it from outside, crashes the server's Linux and judges what came out. `./try check` then read the files again, and refused a copy with one answer taken out (`refused.txt`).

| Job | Processor | What came out |
|---|---|---|
| 1 | AMD EPYC 9V45 | carried on, connection kept |
| 2 | AMD EPYC 9V45 | carried on, connection kept |
| 3 | AMD EPYC 9V74 | carried on, connection kept |
| 4 | AMD EPYC 9V74 | carried on, connection kept |
| 5 | AMD EPYC 7763 | not played |
| 6 | AMD EPYC 9V74 | carried on, connection kept |

Job 5 ended after it had read the name of its processor. Before the first job it was fixed that computers with an EPYC 7763 or a processor by Intel are left out: on an EPYC 7763 a machine of my build had not started before, and my build keeps machines only on processors by AMD. Every other job of this run counts, and none was repeated.

These computers are virtual ones. The server is a virtual computer in one, and its machine one more inside that. So the times in `summary.txt` say only how long such a round took there, and are no measurement of my build.

`job-<n>` has the files of the round, `job-<n>.log` what `./try` printed. `python3 tests/rounds/arms.py check results/github-ours/job-1` counts one of them again, and `./try check` counts all of them.
