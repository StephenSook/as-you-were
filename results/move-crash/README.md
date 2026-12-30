# Two servers crash while a machine moves from one to the other

**In no round were there two copies of the machine, and no confirmed line was missing on its disk. But in three of the seven the
machine did not go on by itself: a person has to stop it and start it again from its disk, and what it had in its memory is lost.**
It depends on how far the move was. Seven rounds of 26 December 2026 with our build, commit de53afe1b, on virtual servers. No real
server is in it, and one round has no result.

In a later build such a machine goes on in more of these steps: [`../move-held`](../move-held).

This is a rare case: a live move takes some seconds, and the crash has to fall into them. The page gives no rate for it. Each round is
one crash in one step, so it says what can happen in that step, not how often.

| Round | The crash came | Which servers | Expected | What the machine did | Its caller had no answer for | Confirmed lines on the disk |
|---|---|---|---|---|---|---|
| `7-copying` | while its memory was copied for the first time | both | goes on at the old server | went on there, and 20 s after the crash at the new one, one copy, the same connection | 3.65 s | 2229 of 2229 |
| `6-rounds` | wanted: while what it wrote meanwhile was copied again | both | goes on at the old server | no result: there was no crash | | |
| `5-paused` | when it stood still, 0.1 ms after that | both | goes on at the old server, once the cluster has agreed that it stays | went on there, one copy, the same connection | 17.73 s | 1858 of 1858 |
| `1-taken-alone` | when its state had been given out, 0.1 ms after that | only the old one | does not go on | did not go on | | 328 of 328 |
| `2-agreed` | when the cluster had agreed to the new place, and it did not run there yet | both | does not go on | did not go on | | 440 of 440 |
| `3-ran` | 0.1 ms after it was let run at the new server | both | does not go on | did not go on | | 220 of 220 |
| `4-resumed` | 300 ms after that | both | goes on at the new server | went on there, one copy, the same connection | 3.38 s | 1821 of 1821 |

What was expected stands in [`expected.txt`](expected.txt), written before the first round. Five of the six rounds with a crash came as
expected there. In `7-copying` the machine went on at the old server, as expected. But the move was not over: virtax finished it, and
from about 20 s after the crash the machine ran at the new server. An earlier text of this page did not say that. What was expected leaves
open whether the caller's connection goes on in `4-resumed`, and it did. The step "taken" with both servers stands there too and is not
in this series.

On each server ran a second machine that was not moved. All twelve of them went on in the six rounds with a crash. At the end of each of
these rounds a new machine was made, and it answered 4.6 to 5.2 s after the first order for it.

## Why it does not go on, in the three rounds

- **`1-taken-alone` and `2-agreed`.** The old server had given the machine's state out. After the crash its second Linux says "the
  machine's state was handed out: it may run somewhere else" and holds it down. In both rounds it ran nowhere else, but the old server
  cannot know that. In `2-agreed` the new server says "the machine was still being started".
- **`3-ran`.** The second Linux of the new server says "goes on", and a minute later the machine's monitor says that it does not run any
  more. By reading our code we take this for the cause: the disk was still written down as on its way there, because the new server
  finishes that only some milliseconds after it lets the machine run, and this build refused such a disk after a crash. The logs that would show
  the refusal were not kept, so it is not shown.

In all three, `vx machine stop` and then `vx machine start` brought the machine back from its disk with each line that it had confirmed to
its caller. That order gives up the machine's memory. Stop it only when it is sure that the other server does not have it either.

## Read the times with care

- The computer under the virtual servers was busy with other work of ours in the rounds 4 to 7. From 10:10 to 10:19 UTC it ran twenty
  turns of a storage test, six at a time, beside two builds. At 10:21 a build began, and at 10:25 more storage tests. The load at
  the start of each round is in its `meta.json`: 14, 11, 8, 47, 70, 21 and 17 in the order of the rounds.
- So the 17.73 s of `5-paused` are the time of a slowed server. 13.1 s of them went by until the worker ran again on that server. The
  machine stands still until the worker has the cluster's word that it stays. How long this takes on a quiet server was not measured.
- With the state given out, it took 0.21 s (`3-ran`), 0.31 s (`6-rounds`, without a crash) and 0.81 s (`4-resumed`) until the machine ran
  at the new server. A crash of the old server in this time finds the machine held down there.
- Our program took the time of a server's word before it waited for that word. So it has the crash 203 ms too early in `4-resumed`, 40 ms
  in `2-agreed` and less than 1 ms in the others, and an earlier text of this page had 0.85 s in the line above. The silences of the
  callers do not rest on these times. The program takes the time when the word has come since then.

## The round without a result

In `6-rounds` our program waited for the third round of copying, to crash the servers in it. The move had only two, and went through
without a crash. That is a fault of the program and not of the build. The program now takes the last round that the move has. This step
was not played again yet.

## What came before

Five rounds before these seven made the program itself right, and they are not kept here. An ordinary move went through. In the three with
a crash after the state was given out the machine did not go on either. In two of them each confirmed line was on the disk after a
start, 412 of 412 and 374 of 374. In the third the start was refused, because no server had room for the machine while both ran in
their second Linux. Since then the program restarts them first, as an operator would. One round, in the step "paused", had no result.

## How to read it

`rounds.tar.xz` has the raw output of the seven rounds, with its sums in each folder. `python3 tests/rounds/move_crash.py check <folder>`
counts a round again from it. The head of that program says what each step and each fault means. `bash tests/rounds/three.sh move-crash`
plays one: three control nodes, two workers, an ingress and the storage pool, spread over four virtual servers.
