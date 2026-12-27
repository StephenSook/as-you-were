# Away from a crashed server and home again: what is fixed before the first round

State: a draft of 25 December 2026. No round of it was played. The list with the times (`orders.txt`) is written right before the first round, after this page and the programs that it names are in the repository.

## The question

After a comeback the machine runs on the second Linux of its server. Nothing waits behind that one. A second crash would end the machine, and so would the restart that makes the server ready again. Is there a way out that the machine and its callers get through? virtax can move a running machine to another server. So:

1. Server A crashes, and its machine goes on there in the second Linux.
2. The machine is moved to server B, with `vx machine move`.
3. A is restarted in the usual way, and is ready for the next crash.
4. The machine is moved home to A, with the same command.

One connection from outside is opened before the crash, asks fifty times a second at most, and is never opened again.

## What is played

- **Three rounds with our build.** The build is 59704e324c8510093f8a6c4f6685b693088d2d46, the one that is handed in, from its release archive (SHA-256 99679dba393a1b843ea358d81c1e84c4eaada3b5153a2476af2acc44575943f7). Each worker says before a round which programs it runs, with their sums, and `three.sh` holds them against the release.
- **Three rounds with virtax v0.1.19 alone,** as its makers publish it. Here nothing crashes, because after a crash of virtax alone there is no running machine to move. The rest is the same: the move, the restart, the move home. So these rounds show which part of what a caller notices belongs to virtax's own moves, and which part to the crash and the second Linux.

All rounds run on virtual servers on one computer, made by `tests/rounds/three.sh away`: three servers of one cluster, and one with the shared pool. The machine has 2 processors and 1 GiB of memory. It holds 256 MiB that never change and 64 MiB in which one page after another changes all the time, and it writes numbered lines to its disk, each one synced before anybody hears of it. No other machine is on these servers.

| round | server A | server B | seed | age of the machine at the crash | from the comeback to the order to move | on B before A is restarted |
|---|---|---|---:|---:|---:|---:|
| `ours-1`, `plain-1` | 61 | 62 | 1 | 22.7 s | 30 s | 18.5 s |
| `ours-2`, `plain-2` | 62 | 61 | 2 | 39.1 s | 0 s | 19.5 s |
| `ours-3`, `plain-3` | 61 | 62 | 3 | 24.8 s | 60 s | 15.4 s |

- The three delays before the move are chosen: at once, when the server has just come back and has the most to do, and after half a minute and a minute. "0 s" is as soon as the cluster calls A's worker alive. When virtax refuses the move, it is ordered again each second for a minute at most, and each refusal is kept.
- The other two times are drawn from the seed by `away.py`, and the seed is the number of the round.
- With virtax alone the third time runs from the moment at which the crash would have come.

The order is `ours-1`, `ours-2`, `ours-3`, `plain-1`, `plain-2`, `plain-3`, one after the other, each on servers that were just started. While a round runs, no other test server crashes on that computer and nothing is built there.

## What counts as "went on"

`away.py check` decides it, from the raw files alone. A round is a PASS when all of this is so:

- **The connection:** the one connection from outside was never closed or reset, and it had answers until the machine was home again.
- **The machine:** all answers, on that connection and on others, came from one start of its Linux and one run of its program. Its counter, its newest line and its clock never went back, and no number was given twice.
- **Its memory:** before the crash, after the comeback, on B, after A's restart and at home the machine looked at all 320 MiB, and no page was wrong. In round 2 the look after the comeback is left out, because the move is ordered at once, and with virtax alone there is no comeback.
- **Its disk:** each line that was confirmed to anybody outside is there, whole and once, in the running machine at the end and again after a start from the disk alone.
- **One place at a time:** on B, and at home, one monitor of it ran on the server where virtax has it, and none on the other one. A kept nothing of it once it was gone.
- **The point of it all:** with our build `raise status` called B protected while the machine was there, and A after its restart and with the machine at home. While A ran on its second Linux it did not call A protected.
- **The machine's own connection:** the machine opens a connection to the outside itself. What it sent there came once each and in order, at least until A was restarted.

Anything else is a FAIL with the name of what was wrong. It does not matter whether the fault is ours, virtax's or the test's.

## A round that does not get that far

- **From the order to crash on a round counts,** with virtax alone from the order to move. If virtax refuses the move for a minute, calls it off, or a step does not come to its end in its time, the round is a FAIL ("stopped"), also when the machine goes on on A unharmed. It is not played again.
- **Before that,** or when the crash itself did not come, or when the caller had no answer in the last second before the order to crash, the round says nothing: INCOMPLETE. The same holds when a server died of the computer under it, or when the computer ran out of memory or room on its drive. Such a round is shown with its reason and played again at the end of its three, with the same seed and the same delay, under a new name (`ours-2b`). There are at most two such repeats for each kind. After that the series ends with what it has.
- After a FAIL the servers stay as they are until somebody has looked at them. The next round then gets new ones, and the series goes on.
- **All rounds are shown,** in the order in which they were played, with their raw files. The number that is told is the number of PASS out of all that count, of each kind for itself. The two kinds are never added together, and neither are the practice rounds.
- The programs are not changed between the first round and the last. If the judge has to be changed afterwards, the page of the results says what was changed and why, and shows both words on each round.

## What we expect

This is not blind. Seven practice rounds went on all the way: five with our build and two with virtax alone. One of each was played with the programs as they are here, the other five with an earlier form of them. An eighth round broke off before its crash, because the program that watches could not open its port. None of them is counted.

1. Each of the six rounds goes on.
2. **The connection that the machine opened itself is not safe when A is restarted,** with our build and with virtax alone. virtax carries what a machine opened over the card of the server on which it was opened, also after a move. In the practice it was reset in two of the seven rounds, both with our build. In the other five it was silent for 6 to 14 seconds and then went on. So for a machine that needs such connections this way out is none, and the page of the results says beside the number how many of them ended.
3. The longest silence on the connection from outside comes from the crash: from one second to four. At each move it is less than one second, with our build and with virtax alone. While A restarts it is less than 300 ms, because the machine is on B.
4. No new connection fails from the order to move away until the machine is home.
5. With our build `vx machine get` goes on saying "Waiting for: a planned restart of this server" after the move and also at home. That is a known fault of our text. `raise status` is right. It does not count as a fault of the round.

The times are written down for every round, and they are times of virtual servers on one computer. They are no measurement of virtax, and no promise for a real server.

## What this cannot say

- One machine of 1 GiB that writes little. A large one, or one that changes its memory faster than the network carries it, was not tried after a crash.
- Virtual servers, and a planted panic of Linux. On real servers the way was not tried.
- A crash of A or B during a move, or of B while the machine is there, is not played here.
- Three rounds of each kind find a fault that comes often. They say little about one that comes seldom.
