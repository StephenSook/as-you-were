# A crash while a program starts, and a second crash during the comeback: started once in 21 of 21, and no machine kept in 22 of 22

My pages said of two moments that no round was in them. I played both with the build that I hand in, `build-969a6ec05115`, on GitHub's public computers. [The plan](PLAN.md) was public before the first round. It is a copy, byte for byte, of [the plan in the commit that the count was played from](https://github.com/StephenSook/as-you-were/blob/bc42b6d34b44ab46802a1953f15198574cc3eab7/results/moments/PLAN.md).

- **The server crashes while a machine starts its program for the first time: the machine went on, and its program was started once, in 21 of 21 crashes.** It was never started twice. One more round has no verdict: init had answered before the crash was due, so none was ordered (computer 24).
- **The server crashes again while the second Linux is bringing its machine back: no machine went on, in 22 of 22.** That is what [the limits](../../docs/LIMITS.md#what-to-know-first) say: no other Linux waits at that moment. Each machine was started again from its disk without help, with the last question on it that the machine had confirmed.

**If you open the run on GitHub, 22 of its 60 `moments` jobs are red, and that was expected.** It is run [53065988843](https://github.com/StephenSook/as-you-were/actions/runs/53065988843). A computer that played has one round of each kind in one job, and the job is green only when the machine went on in both. In `back` no machine is expected to go on. It is started again from its disk, and that makes the job red. The 38 green jobs are the computers on which nothing was played. Three other jobs of the workflow stand there as skipped.

`start`, by processor:

| Processor | Computers | Rounds | Started once | Started twice | Did not go on | No verdict |
|---|---:|---:|---:|---:|---:|---:|
| AMD EPYC 9V45 | 9 | 9 | 9 | 0 | 0 | 0 |
| AMD EPYC 9V74 | 13 | 13 | 12 | 0 | 0 | 1 |
| AMD EPYC 7763 | 8 | not played | | | | |
| Intel, four kinds | 30 | not played | | | | |
| **Together** | **60** | **22** | **21** | **0** | **0** | **1** |

`back`, on the same computers:

| Processor | Rounds | Went on | Started from its disk | Lost a write | Did not come back | No verdict |
|---|---:|---:|---:|---:|---:|---:|
| AMD EPYC 9V45 | 9 | 0 | 9 | 0 | 0 | 0 |
| AMD EPYC 9V74 | 13 | 0 | 13 | 0 | 0 | 0 |
| **Together** | **22** | **0** | **22** | **0** | **0** | **0** |

[`list.txt`](list.txt) has a line for every computer and every round, as `moments.py` says it. [`counted.txt`](counted.txt) has the sums.

## What happened in each

**`start`.** The worker on the server gives the machine's init the order to start the program. The server's drive was held to 800,000 bytes a second, so the order took long. The crash came when the worker had waited 20 s for the answer, or 8, 16, 24 or 32 s later. The worker gave the order again after the comeback in all 21, and init answered it without a second start of the program. By the machine's own clock init had started the program before the crash in 7 of them, by up to 4.8 s. In 12 it started it within 1.8 s after the crash, and in 2 about 13 s after it. Some tenths of a second of these times are not sure.

I had expected another result. The plan says: "the program is started twice in most rounds". I had read that in the code: the connection on which init got the order is gone after the comeback, and the worker gives the order again. About the worker that was right. About init it was not, or none of the 21 crashes came at the one point where it happens. I did not look for the reason.

**`back`.** A caller had one connection to the machine, and the machine wrote the number of each question on its disk before it answered. The server was ordered to panic. Its second Linux started, and 0 to 0.8 s after it had started the storage server it ended too, by an error of the processor that QEMU reports. No other Linux is ready at that moment, so the server started as any computer does. virtax started the machine again, and a new connection was answered 49 to 169 s after the second crash. Each disk had the number of the last question that its machine had confirmed, or of the one after it. A machine had confirmed 40 to 47 of them. The old connection was reset in 7 rounds. In 15 it stayed silent, so the caller learns nothing. At the end every server called itself protected again.

## What it does not show

- **How often a crash meets one of these moments.** The test looks for them. On a usual server both are short.
- **A start on a drive that is as fast as it can be.** Here the drive was held until 20 s after the crash.
- **Every point of a start.** The crash came at five points, all of them after init had the order for 20 s. What init does in its first 20 s was not met. A second start at another point is not ruled out.
- **A disk that is mounted just then.** The machine had only its first disk. That such a disk can be mounted a second time is still only read in the code.
- **Every point of a comeback.** The second crash came after the storage server had started and before the machine ran. A crash before that was not played.
- **Every line on the disks.** A machine writes its questions one after the other into a file, and the last line of it was read. That no line before it is missing was not looked at.
- **A real server.** These servers are virtual ones inside a virtual computer. QEMU keeps the memory of a server over its restart, and a real one may not.
- **An AMD EPYC 7763.** The series leaves that processor out, as the plan says. Nothing of it is known from here.
- **virtax alone.** It was not played in these moments.
- **Times.** No time here is a measurement of my build.

## How it was played

1. **The plan.** It is commit 99058c1a2a4760e5ae587e9808ebace36eb62435 on the branch `try/new-rounds`. GitHub has its push at 22:01:52 UTC on 31 December 2026 (`gh api "repos/StephenSook/as-you-were/activity?ref=refs/heads/try/new-rounds"`), and the first practice round was ordered after it.
2. **Practice,** uncounted: five runs, with the numbers from 901 to 952. 17 of these computers played, and one of the runs I ended before its first job. [`practice.txt`](practice.txt) has a line for each round, by the program of its own commit. It showed faults of my test, and the test was changed. The part of the plan from 1 January says what was changed and why. In the first run two rounds are called "did not go on" there. That was one of these faults: the program had been started once in both.
3. **The count.** All of it is from commit bc42b6d34b44ab46802a1953f15198574cc3eab7 of that branch. Nothing was changed until it had ended. Run [53065988843](https://github.com/StephenSook/as-you-were/actions/runs/53065988843) played the computers 1 to 60, from 01:00:05 to 01:43:01 UTC on 1 January 2027. Then both kinds had 20 rounds with a verdict or more, and the count ended there, as the plan says. I read some rounds while others were still running. That changed nothing.

The practice runs that have `back` in them are red for the same reason as the count.

## The files

- `raw.tar.xz` has every file of every counted computer: `raw/<number>/computer.txt`, the folders `start` and `back` with the files of the rounds, and their logs. `practice.tar.xz` has the same of the practice.
- [`SHA256SUMS`](SHA256SUMS) has the SHA-256 of each file here except this page and itself.

This counts the rounds again, from the top of a clone:

```
mkdir counted-again && tar -xJf results/moments/raw.tar.xz -C counted-again && python3 -I tests/rounds/moments.py list counted-again/raw
```

It ends with 2, because one round has no verdict. The programs are [`moments.sh`](../../tests/rounds/moments.sh), [`moments.py`](../../tests/rounds/moments.py) and [`moments_guest.py`](../../tests/rounds/moments_guest.py). The workflow that ran them is the one of [that commit](https://github.com/StephenSook/as-you-were/blob/bc42b6d34b44ab46802a1953f15198574cc3eab7/.github/workflows/try.yml).
