# The cluster never hears that a part of a disk was closed

**Without the repair none of 957 confirmed lines was on the machine's disk afterwards. With it each one was, in four of four rounds.** It took
three tries until our program made the fault: ten rounds before these show nothing, and they are told here too.

Rounds of 28 December 2026, on virtual servers. No real server is in any of it. There is one round of each kind, so the page says what can
happen, and not how often.

## The fault

virtax's storage server keeps a disk in parts. For some moves it closes the newest part, begins a new one and tells the cluster. If the
cluster does not hear that, and virtax's programs on that server start again, they open the old part. What the machine had written and
flushed since is in the new one, and nothing says so. We reported it to virtax's makers
([issue 2057](https://github.com/boxd-sh/virtax/issues/2057)), and they repaired it in v0.1.21
([pull request 2060](https://github.com/boxd-sh/virtax/pull/2060)). Commit 9c0ebec58 brings that repair to our version, with additions of our
own. It is a lab commit, as is every other one that this page names.

## How it was made

The fault was made on purpose, with virtax's own means. A worker can be set to move machines through the pool (`move_way = "pool"`), and such a
move closes the newest part by itself. When the worker holds the machine still for that, all three control nodes are held still too, inside
the virtual servers. The worker gives the cluster 30 seconds. Then it calls the move off, the machine runs on where it was, and it writes
into the new part. While the control nodes still stand, something ends virtax's programs on that server. Then the control nodes go on. In the
end the machine is stopped and started from its disk, and reads its own lines.

## The rounds that count

They are the third try. What we expected was written and hashed before the first of them: [`expected-3.txt`](expected-3.txt).

| Round | Repair | What ended virtax's programs | Verdict | The part was closed so long after all control nodes stood | Lines confirmed in the new part | Confirmed lines on the disk |
|---|---|---|---|---|---|---|
| `1-control-programs` | no | the storage server and the worker were killed | FAIL confirmed_lost, as expected | 472.7 ms | 226 | 0 of 957 |
| `2-programs` | yes | the same | PASS | 378.3 ms | 217 | 1054 of 1054 |
| `3-linux` | yes | Linux crashed, and the second one took over | PASS | 282.9 ms | 224 | 990 of 990 |
| `4-restart` | yes | the server was restarted as usual | PASS | 283.0 ms | 224 | 509 of 509 |
| `5-stopped` | yes | the same, and the machine was stopped by order meanwhile | PASS | 343.2 ms | 221 | 574 of 574 |

- **The control lost more than the new part.** While the machine ran on it still read each of its lines. After the start from its disk the
  file with them was a new one, so those from before the fault were missing too. We did not look into why. By its log the storage server had
  opened the old part to write to it, and it named no error for that.
- **In `2-programs`, `4-restart` and `5-stopped` the storage server says it itself:** the cluster did not hear of the freeze, and the disk goes
  on in the new part.
- **In `3-linux` it does not say so.** There the disk was opened from what was kept through the crash, which names the new part. This round has
  no control. By our tests a build without the repair brings a disk back after a Linux crash too.
- In `2-programs` and `3-linux` the one connection from outside went on.

## The two tries before

**Try 1: five rounds, all INCOMPLETE.** Our program waits for a line of the worker in the journal's own file. That line is longer than 512 bytes,
and journald packs such a line, so it was never found, and no control node was held. Changed after it: commit a59029d28 waits for a shorter line
that the worker writes in the same moment.

| Round | Verdict |
|---|---|
| `1-control-storage` | INCOMPLETE |
| `2-storage` | INCOMPLETE |
| `3-linux` | INCOMPLETE |
| `4-restart` | INCOMPLETE |
| `5-stopped` | INCOMPLETE |

**Try 2: four INCOMPLETE, and one PASS that shows nothing.** The control nodes were held in time now. But the machine stood still for the 30
seconds that the worker gives the cluster, and our program waited 30 seconds too. In `2-storage-b` it was just long enough.

| Round | Verdict |
|---|---|
| `1-control-storage-b` | INCOMPLETE |
| `2-storage-b` | PASS |
| `3-linux-b` | INCOMPLETE |
| `4-restart-b` | INCOMPLETE |
| `5-stopped-b` | INCOMPLETE |

`2-storage-b` killed the storage server alone. Its worker lived on, and what it answered to the next storage server had the new part already. So
nothing was missed there, and by that round the fault needs the worker to go as well. Changed after it: commit 982526c3e waits a minute, and
kills both programs. Commit 14c7da293, between the two, adds a kind of round that is not on this page.

The two builds stayed the same in all three tries, by the sums of the programs on the servers. Between the tries only our round program changed.

[`expected-1.txt`](expected-1.txt) was written for both of these tries, and we did not keep to it in two things. It said that a fault of our
program is mended before the next round, but all five rounds of try 1 were played with it. And it allowed one more try and not two. So what we
expected of the third was written down anew, before it.

## Ordinary moves and crashes with the repair

Six rounds came before all this, to see that a move and a crash still come back as before. In none of them did the cluster miss anything.
Each came out as written down before in [`expected-moves.txt`](expected-moves.txt). In no round were there two copies of the machine.

| Round | The crash | What the machine did | Its caller had no answer for | Confirmed lines on the disk |
|---|---|---|---|---|
| `1-none` | none, an ordinary move | went on at the new server | 0.42 s | 1913 of 1913 |
| `2-paused-both` | both servers, 0.1 ms after the machine stood still | went on at the old server | 12.17 s | 2547 of 2547 |
| `3-taken-both` | both, 0.1 ms after its state was given out | went on at the old server | 9.34 s | 2418 of 2418 |
| `4-agreed-alone` | the old one, 40.1 ms after its state was given out | went on at the new server | 0.69 s | 2226 of 2226 |
| `5-resumed-both` | both, 314.3 ms after it ran at the new server | went on at the new server | 3.5 s | 2555 of 2555 |
| `6-corner` | as `4-agreed-alone`. Then it was stopped at the new server and started on the old one, which had no network | started from its disk, as it should | | 760 of 760 |

## A disk that a live move had brought

Three more rounds were about a refusal that is not true. After this fault the storage server can call a disk another server's that a live move
had brought here, although it is this server's. [`docs/LIMITS.md`](../../docs/LIMITS.md) tells of it. One more change of ours is against
that. It is 0e7856e9c, a lab commit: the storage server judges and opens such a disk rightly. This version does not have it. We call it the
closure here. What we expected was written and hashed before the first round: [`expected-moved.txt`](expected-moved.txt).

**These rounds do not show that the closure does anything.** The control lacks it, and its storage server should have called the disk another
server's. It did not. The text from before the rounds says what that means: "If the control's storage server does not call the disk another
server's, these rounds do not show that the closure does anything, and we say so." They show that it did no harm in two rounds.

| Round | Closure | What ended virtax's programs | Verdict | Confirmed lines on the disk | Writes in the old part when the move handed it over | Writes in the new part |
|---|---|---|---|---|---|---|
| `1-control-programs` | no | the storage server and the worker were killed | PASS | 1004 of 1004 | 252 | 1770 |
| `2-programs` | yes | the same | PASS | 1098 of 1098 | 209 | 1793 |
| `3-linux` | yes | Linux crashed, and the second one took over | PASS | 1064 of 1064 | 244 | 2016 |

The last two columns say why. By the code the refusal comes only while the new part has fewer writes than the old one had when the move handed it
over. The machine was moved soon after its start, so that was a small number, and then it wrote into the new part for a minute. So the rounds
did not make the case. We had not seen this condition when we wrote down what we expected. The writes are counted in batches, as the log of the
disk has them.

## The builds

- With the repair: commit 7aef95a28. That is 9c0ebec58 with our round program on it, and nothing else. The SHA-256 of its `virtax-worker` begins
  with 0085afc943e2.
- The control: 592c7376d, a lab commit: a build of ours without the repair. The SHA-256 of its `virtax-worker` begins with 8bac0f0a7038.
- Under `virtax/` the two differ in the storage server and its tests alone. The control also has two newer changes in our second Linux and
  what loads it, which the other build lacks. One is c564ee67b, a lab commit: a card goes to a driver that was loaded early. The other is
  d5dd41fb0, a lab commit: the IOMMU's second kind of page tables is read too. No server crashed in the control's round, so they had no part in it.
- In the three rounds of a moved disk the control is the first build, with the repair. The other is b43d04cb8, a lab commit: the closure
  with our round program on it. The SHA-256 of its `virtax-worker` begins with e232df0f22c9.

## What this does not show

- That lines are lost without the repair after a crash of Linux, a usual restart or a stop. The control was played in one of the four ways, with
  both programs killed. The other three were played with the repair only.
- How often the fault happens in use. A cluster that does not answer for half a minute, a move that closes a part, and then the end of
  virtax's programs on that server have to come together.
- Real servers.
- What the repair does when another server had the disk meanwhile. Tests of the storage server cover that, and no round.

## How to count again

[`rounds.tar.xz`](rounds.tar.xz) has the raw output of all 24 rounds: `moves`, `try-1`, `try-2`, `try-3` and `moved`.
One word was taken out of the servers' journals and consoles, the name of an application in Ubuntu's own list of AppArmor profiles. The
`SHA256SUMS` of the 15 rounds that had it were made anew after that.

`python3 tests/rounds/move_crash.py check <folder>...` reads those of `moves` again, and `python3 tests/rounds/missed_freeze.py check
<folder>...` the others. `tests/rounds/test_missed_freeze.py` holds the tables above against them.
