# A crash in two moments that no round has yet: what is fixed before the first round

State: written on 31 December 2026, 21:13 UTC, before any round of it, and before any practice. Nothing below has a result yet.

## Why

My pages say of two moments that no round is in them.

- `docs/LIMITS.md`, "Programs that can start twice": when the server crashes while a machine starts its program for the first time, that program can start twice after the comeback. "This is read in the code, no test shows it."
- `docs/LIMITS.md`, "What to know first": a second crash before the next second Linux is loaded takes the machines. The runs of that crashed the server when its machines already ran again. A second crash before they run again was not played.

## What is played

The build of the release `build-969a6ec05115`, as `tests/qemu/release.txt` names it. Only the test is new: `tests/rounds/moments.sh` with `moments.py` and `moments_guest.py`. It uses the parts that `./try` uses. `tests/qemu/image.sh` and `server.sh` make the server, `tests/rounds/next.sh` installs the build, and `plain.py` asks the machine from outside. Each round has a new virtual server and one new machine with two processors and 512 MiB.

**`start`: the server crashes while the machine starts its program for the first time.**

1. QEMU lets the server read only 800,000 bytes a second from its drive. That is the rate of `results/started-twice`. It makes the start slow enough to be met.
2. The machine is ordered. virtax's worker gives the machine's init the order to start the program, and waits 20 s for the answer.
3. When the worker says that no answer came within its 20 s, the server is ordered to panic. From then on the drive is as fast as before.
4. After the comeback a caller asks the machine until it answers. The round waits until the worker says that init has answered the order, or until the machine has ended, and then 60 s more. Then a caller asks once more.

The program writes one line on the machine's own disk each time that it starts, before all else. Then it opens a port. A second start in the same machine finds that port taken and ends, as a usual program does. If the machine gives no answer at the end, the test starts it again by hand, only to read the lines on its disk.

**`back`: the server crashes a second time while the second Linux is bringing the machine back.**

1. A caller keeps one connection to the machine and hands it a value that is only in its memory. The machine writes the number of each question on its own disk, with `fsync`, before it answers.
2. The server is ordered to panic. The second Linux starts.
3. The test reads the console of the server. When the second Linux says there that it has started the storage server, QEMU reports an error that cannot be repaired at the processor on which that Linux runs, and that Linux panics. The machine does not run yet then: in the ten rounds of `results/github-long` whose console is in that folder, it went on 1.1 to 1.5 s after that line.
4. A caller asks until a new connection is answered, for up to 900 s.

I take an error of the processor for the second crash because no login works at that moment, so the server cannot be ordered to panic as in the first one. `tests/rounds/died.py` has ended a Linux in the same way.

## How a round shows that the crash was in its moment

From its own files, and by `moments.py` alone:

- `start`: the worker's log, which is read outside of the server while it is written, has "did not answer within 20s" for this machine, and it does not have "init began what the machine runs". The machine's own log says in which order two things came: that init started the program, and that the machine came back. That order is told for each round. It decides nothing.
- `back`: the console has two panics, the ordered one and the one by that error. The line of the storage server is between them, and the line that the machine goes on is not before the second one.

A round in which that is not so is "not hit". It is listed and has no verdict.

## What counts

`start`:

- **Started once:** the machine went on, its disk has one start of the program in it, and at the end it answers.
- **Started twice:** the machine went on, and its disk has more than one start of the program while it ran without a new start of its own.
- **Did not go on:** the second Linux did not go on with the machine, or the machine went on and gives no answer at the end.

`back`:

- **Went on:** the machine answers with the value that was only in its memory.
- **Started from its disk:** virtax started the machine again without help, and every question that it had confirmed is on its disk.
- **Lost a write:** it was started again, and a question that it had confirmed is not on its disk.
- **Did not come back:** no new connection was answered within 900 s.

No verdict: "not hit", a round that broke off, files that are not whole, and a server that died of the computer under it.

## Which computers, and how many

They are GitHub's public computers, one job each, started by hand with `.github/workflows/try.yml` on the branch `try/new-rounds`, where `moments` is `start back`. Each job reads its processor before anything is played.

- Intel: not played. My build keeps no machine there.
- AMD EPYC 7763: not played. In `results/github-long` none of 46 rounds on it had a verdict. So this series says nothing about that processor.
- Any other AMD processor on which my installer agrees to run: played. Each such computer plays one round of each kind, each on a new server. On a computer with an odd number `start` comes first, on one with an even number `back`.

The count begins with 60 computers. If one of the two kinds has fewer than 20 rounds with a verdict then, 20 computers more, and again until both have 20 or 200 computers are reached. So it ends by the number of verdicts or of computers, and never by what the verdicts say. All rounds of all computers count, also those after the twentieth.

Every computer gets a line in a list: its number, its run, its processor, and for each round its verdict or why it has none. No round is played again and none is left out.

## Practice before that

The test is new, so rounds of practice come first. They have the numbers from 901 on. They are listed as practice and never counted, whatever comes out. If the test is changed because of them, this page gets a dated part at its end that says what was changed and why. That part names the commit with which the count begins. From then on nothing is changed until the count has ended.

## What I expect

- `start`: the program is started twice in most rounds, as `docs/LIMITS.md` says that it can. The comeback tells the machine's Linux that its old connections are gone. Then init drops the order that it was carrying out and does not know that the program has started. The worker gives the order again. The second program finds its port taken and ends, and the machine ends with it.
- `back`: no machine goes on. Each one is started again from its disk, with all that it had confirmed.

If it comes otherwise, the page of the results says so. A loss is told as a loss, on that page and in `docs/LIMITS.md`.

## What this will not show

- How often a crash meets one of these moments. The test looks for the moment. On a usual server both are short.
- A start on a drive that is as fast as it can be. Here the drive is held until the crash.
- A disk that is mounted while the crash comes, and so could be mounted a second time. The machine has only its first disk.
- A second crash at another point of the comeback: before the storage server starts, or in the last steps before the machine runs.
- A real server. These servers are virtual ones, inside a virtual computer. QEMU also keeps the memory of a server over its restart, and a real one may not.
- Another kind of crash. The first one is a panic that was ordered, the second one an error that QEMU reports.
- virtax alone in the same moments. It is not played here.
- How long anything takes on a real server. No time of these rounds is a measurement of my build.

## Fixed before the first counted round

Added on 1 January 2027, 00:08 UTC. Nothing above this heading was changed. No round was counted until now. The practice rounds below are not counted, and the part above was public before the first of them: GitHub has its push at 22:01:52 UTC on 31 December 2026 (commit 99058c1a2a4760e5ae587e9808ebace36eb62435).

**Practice until now**

| Run | Computers | What came |
|---|---|---|
| [53045291501](https://github.com/StephenSook/as-you-were/actions/runs/53045291501) | 901 to 910, 3 of them played | `back` 3 times: started from its disk. `start` 3 times: no crash came in one. In the two others the program was started once, and the test said "did not go on", which was wrong |
| [53052025123](https://github.com/StephenSook/as-you-were/actions/runs/53052025123) | 911 to 924, 6 of them played | `back` 6 times: started from its disk in 5. In the sixth the machine gave no answer for 900 s before any crash, so it has no verdict. `start` 6 times: started once. 6 starts without a crash |
| [53054447347](https://github.com/StephenSook/as-you-were/actions/runs/53054447347) | none | I ended it before its first job. It waited for the run before it |
| [53056846818](https://github.com/StephenSook/as-you-were/actions/runs/53056846818) | 925 to 936, 4 of them played | `start` 4 times: started once |

So the practice does not show what I expected of `start`. I leave that expectation above as it is.

**What was changed in the test, and why**

1. The crash of `start` is ordered by a login that is there before the drive is held. A new login took more than 20 s then, and one crash never came.
2. The machine's log does not say that the machine came back. So the test goes by the machine's own clock: a machine that began before the crash is the one that went on, and a machine that began after it was started again from its disk. Without this the two rounds above were called "did not go on". The order that init has started the program is told as so many seconds before or after the crash, by the same clock.
3. virtax calls a machine stopped until init has answered its first order. The test took that for a machine that had ended, and asked too early.
4. The crash comes at more than one point. In `start` it comes 0, 8, 16, 24 or 32 s after the worker has waited its 20 s, by the number of the computer. In the starts without a crash init answered 33 to 68 s after that point, so these five points lie in the whole of it. In `back` it comes 0, 0.2, 0.4, 0.6 or 0.8 s after the line of the storage server.
5. In `start` the drive stays slow for 20 s after the crash. Before, it was as fast as it can be from the crash on, and what init still had to read came at once. A slow drive does not get fast because its server crashed. This gives a second start more time to happen.
6. In `start` the program's line on the disk and the lines of init's own log are both counted. More than one in either is "started twice".
7. A server that gives no login after a crash is no gap in a round. What the caller outside heard decides then.

**The count**

- The programs are those of the commit that adds this part. `moments` is `start@0+8/800000~20 back@0+0.2`, `at_once` is at most 16.
- One more run of practice with exactly this comes before it, with the numbers from 941 on. If nothing has to be changed after it, the count begins with computer 1. If something has to be changed, there is one more dated part here first.
- The rest is as the part above says: 60 computers, then 20 more each time, until both kinds have 20 rounds with a verdict or 200 computers are reached.
