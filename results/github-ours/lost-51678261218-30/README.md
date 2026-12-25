# The round that was lost

- What it is: job 30 of the public run <https://github.com/StephenSook/as-you-were/actions/runs/51678261218>, 24 December 2026, with our build of commit 9f075e0ac on an AMD EPYC 7763. The files are as `./try` left them.
- `./try check results/github-ours/lost-51678261218-30` ends with 1, and that is meant: the machine went on, and its caller's old connection gave no answer any more, from 19.7 s after the crash until the caller gave up.
- The cause is not known. What the server could have said about it was not taken: `./try` of that day did not ask for it.
