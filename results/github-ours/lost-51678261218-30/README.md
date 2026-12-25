# The round that was lost

- What it is: job 30 of the public run <https://github.com/StephenSook/as-you-were/actions/runs/51678261218>, 24 December 2026, with our build of commit 9f075e0ac on an AMD EPYC 7763. The files are as `./try` left them.
- `./try check results/github-ours/lost-51678261218-30` ends with 1, and that is meant: the machine went on, and its caller's old connection gave no answer any more, from 19.7 s after the crash until the caller gave up.
- The cause is not known. What the server could have said about it was not taken: `./try` of that day did not ask for it.
- What may have to do with it is the start of the machine. Its first answer came 13.1 s before the crash, after 458 s in which every connection to it was refused. Its program may have been started twice. Nothing that was kept shows it. The 13.1 s alone explain nothing: the five rounds beside this folder had answered for 5.1 to 9.0 s, and they carried on.
- What the second Linux's console shows of it: nothing. Its last line with a time is from 8.0 s after that Linux began, and it has no line that the kept rounds of this folder lack. Until the server's own system runs, that console shows only what the kernel calls critical, so of that time this says little. The silence began later: a login to the server was answered 17.1 s after the crash, and the last answer came 2.7 s after that.
