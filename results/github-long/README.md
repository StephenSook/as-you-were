# A longer look on GitHub's public computers: 64 of 64 judged crashes went on, and none of them on the slow processor

In [`github-ours`](../github-ours/README.md) 22 crashes on such computers were judged, and one is LOST: its first caller got its last answer 19.7 s after the crash. Most other callers there were not asked for that long. So I played a longer series with the released build, `build-969a6ec05115`. Here each first caller is asked for at least 600 s after the crash. [The plan](PLAN.md) was public before the first round.

- **Went on: 64 of 64 judged crashes. Lost: 0.** The first caller of each kept its connection. Its last answer came 600.1 to 605.0 s after the crash, and its longest wait was 5.5 s.
- **No verdict: 54 of the 118 rounds.** That is many. They are [below](#the-54-rounds-without-a-verdict), and their files are here.
- **This says nothing about the processor of the lost round.** That was an AMD EPYC 7763. Here 46 rounds were on one, and none of them has a judged crash.

| Processor | Computers | Crashes ordered | Judged | Went on | Lost | Silent without a crash | No verdict |
|---|---:|---:|---:|---:|---:|---:|---:|
| AMD EPYC 9V45 | 28 | 28 | 28 | 28 | 0 | 0 | 0 |
| AMD EPYC 9V74 | 44 | 42 | 36 | 36 | 0 | 0 | 8 |
| AMD EPYC 7763 | 46 | 4 | 0 | 0 | 0 | 0 | 46 |
| Intel, four kinds | 82 | not played | | | | | |
| **Together** | **200** | **74** | **64** | **64** | **0** | **0** | **54** |

[`list.txt`](list.txt) has a line for every computer. [`counted.txt`](counted.txt) has the words of the two counters.

## What it does not show

- **It does not explain the lost round, and it does not show that this loss is gone.** That machine had been asked again to begin its program, because it gave no answer in 20 s. Here the logs say the same of 36 rounds, 35 of them on an EPYC 7763. None of the 36 has a judged crash.
- **It does not show that there is no such fault on the other two processors.** A fault that comes once in 22 crashes stays hidden in 5 of 100 series of 64, because (21/22)^64 is 0.05.
- **Only machines that answered well were judged.** The judge asks for that before the crash, so a slow machine has no verdict here. That rule is older than the series. It was the same for good and for bad ends.
- **These servers are virtual ones,** each inside a virtual computer of GitHub. It is one kind of crash, a panic that was ordered. No time here is a measurement of my build.
- **The control with virtax alone was not played here,** as the plan says. It is in the `try-github` and `github-plain` folders.

## The 54 rounds without a verdict

[`without-verdict.txt`](without-verdict.txt) has a line for each. Why the machines answered so badly is not known. 46 of the 54 were on an EPYC 7763, where a machine of my build starts and answers slowly ([`docs/LIMITS.md`](../../docs/LIMITS.md)).

| Rounds | On an EPYC 7763 | What came |
|---:|---:|---|
| 36 | 34 | **No crash was ordered.** Before the crash `./try` looks twice at a second port of the machine, with 16 new connections or more at once. The second look had no answer in more than 32 s, in two rounds the first one too. |
| 8 | 8 | **No crash was ordered.** The machine ran, and its program gave no answer within 900 s. |
| 10 | 4 | **The crash was ordered, and it is not counted.** The same two looks had an answer, but it was late, or some connections had none. |

- **The 36:** the first caller's own connection still got answers there, until `./try` stopped the server. In two of these rounds its last question had been open for longer than that stop takes. The judge calls a machine silent only after 120 s without an answer. So the counter has 0 for "silent without a crash". Who counts a second port without answers as silence has 36.
- **The 10:** after the crash the first caller was answered until 600.5 s or later in each, with a longest wait of 10.2 s, and all looks were answered in full. I do not count them as gone on, because the judge does not.
- **With virtax alone the same happens.** On the day of the series an ordinary run broke off with the same words in the half without anything of mine. It is at the end of `list.txt`. How often it comes with virtax alone was not counted here.

## How it was played

1. **The plan.** Its text of 25 December named another build, which was never released. The part at its end fixed the series for the released one. It is commit 530573a7619043f3407bf1c13c440bc9a47e6d6b, and GitHub has its push at 03:11:46 UTC on 31 December 2026 (`gh api "repos/StephenSook/as-you-were/activity?ref=refs/heads/plan/github-long"`). It came to `main` at 05:17 UTC, while the first block ran.
2. **The branch.** `try/release` is at commit fead4a5fc5fd1b25ac151ae6fe4ef6c1b36f50f2. It was pushed at 03:12:11 UTC and not moved. That push started an ordinary run of `./try` by itself, [52892034844](https://github.com/StephenSook/as-you-were/actions/runs/52892034844). It is red, and it is not part of the series.
3. **The trial.** Run [52892070832](https://github.com/StephenSook/as-you-were/actions/runs/52892070832) got a computer with a processor by Intel. The workflow listed it as not played, as the plan says, and nothing had to be changed. So the count began, although the trial had shown no round. No round in `results/` had asked its first caller for 600 s before, so the first block was the first look at that too.
4. **The count,** in four blocks. After each I counted the judged crashes, and with fewer than 60 the next block began.

| Run | Computers | Began, UTC | Judged crashes until then |
|---|---|---|---:|
| [52894611644](https://github.com/StephenSook/as-you-were/actions/runs/52894611644) | 1 to 110 | 03:32:42 | 33 |
| [52912829414](https://github.com/StephenSook/as-you-were/actions/runs/52912829414) | 111 to 140 | 06:02:49 | 45 |
| [52917403912](https://github.com/StephenSook/as-you-were/actions/runs/52917403912) | 141 to 170 | 06:39:33 | 55 |
| [52922684526](https://github.com/StephenSook/as-you-were/actions/runs/52922684526) | 171 to 200 | 07:20:53 | 64 |

The series ended at 08:10 UTC, by both of its rules at once: more than 60 judged crashes, and 200 computers. No round was played again, none was left out, and nothing was changed after the trial. GitHub shows all four runs as red, because `./try` ends with 2 after a round without a verdict.

I read the first eight rounds while the first block was still running. That changed nothing.

## The files

- `try-<number>` has the files of a round without a verdict: the folder of the round, its log, the recording of the terminal, and `job.log`, which is what the job printed.
- The 64 rounds that went on, with the same files, are one archive of 35,284,240 bytes. The plan keeps it in this folder only up to 30 MB. So it is on a branch of its own, `archive/github-long`, commit 3543928e6452d7dc6cc762cd74270095e8545e0e. The SHA-256 of `went-on.tar.xz` is 6c4d56541982b332a1c170477510fb6e0f7bc7f85a5d8113e8746a036fb718c4.
- [`went-on.sha256`](went-on.sha256) has the SHA-256 of each file in the archive, and [`SHA256SUMS`](SHA256SUMS) of each file here except this page and itself.

This gets the archive, checks it and unpacks it into a new folder `went-on`, from the top of a clone:

```
git fetch origin archive/github-long && mkdir went-on && (cd went-on &&
  git show 3543928e6452d7dc6cc762cd74270095e8545e0e:went-on.tar.xz > went-on.tar.xz &&
  echo "6c4d56541982b332a1c170477510fb6e0f7bc7f85a5d8113e8746a036fb718c4  went-on.tar.xz" | sha256sum -c &&
  tar -xJf went-on.tar.xz && sha256sum --quiet -c ../results/github-long/went-on.sha256)
```

And this counts all 118 rounds again. It ends with 2, because of the rounds without a verdict:

```
python3 -I tests/rounds/how_long.py 600 results/github-long/try-*/ours-*Z went-on/try-*/ours-*Z
```

`./try check` with the same folders gives the judge's words for each. It ends with 2 too.
