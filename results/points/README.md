# What is lost when a machine starts from its last point after a crash?

26 December 2026. A server's Linux panics while a machine on it answers callers. virtax can save a machine at one instant, with its memory, its processors and its disks. It calls that a point, and any other server of the cluster can start a new machine from it. So a person can take points all the time, and go on from the last one after a crash. What is gone then?

**All that the machine did after the last point.** Callers had answers that the new machine does not know of. Lines that were synced are not on its disk. The open connection ends, and the machine has a new id and a new address. A point every 10 s makes the loss smaller and holds the machine still six times as often.

**Starting from the point worked in all six rounds of the second series.** The callers had answers again after 2.47 to 4.03 s <!-- fact: points-again-60s-list-silent-s -->, from another server and with the memory of the last point. About 2 s of that is our own program waiting before it acts. <!-- not a result: a setting of points_keeper.py --> Without it: 0.59 to 2.17 s. <!-- fact: points-again-60s-list-after-notice-s --> No person was at the keyboard: a small program of ours gave virtax's own commands. A point is made for copies of a machine and for going back to an earlier state. It is not made for a crash, so none of what is gone is a fault of virtax.

We played it with virtax v0.1.21 as its makers publish it, and the same kind of crash of the same machine with our build. There are two series, and both are here with every round. In the first a command did not come back in four rounds, and our own program waited for it. So we changed the program and played the rounds again, with a new plan that was public before.

## The second series: all six came back

Other work ran on this computer during all seven rounds, so the seconds are those of a busy server. The synced lines lost follow the age of the last point: 18.8 to 19.5 lines for each second of it, in all six rounds. <!-- not a result: lines gone by the age of the point, both in the table --> Of the answers 55.8 to 56.6 were lost for each second in five rounds, and 51.5 in `list-sixty-3`. <!-- not a result: answers gone by the age of the point, both in the table -->

| Round | Load before and after | Age of the last point | Answers that callers had and that the machine does not know of | Synced lines that are not on its disk | The connection that was open | No caller had an answer for | The same, without our 2 s wait |
|---|---|---|---|---|---|---|---|
| **A point every 10 s** | | | | | | | |
| `list-ten-1` | 18 and 7 | 2.26 s | 128 | 44 | reset | 3.40 s | 1.40 s <!-- not a result: one round, from again/summary.txt --> |
| `list-ten-2` | 7 and 17 | 5.63 s | 314 | 106 | reset | 3.12 s | 1.31 s <!-- not a result: one round, from again/summary.txt --> |
| `list-ten-3` | 53 and 55 | 9.02 s | 505 | 174 | reset | 2.47 s | 0.59 s <!-- not a result: one round, from again/summary.txt --> |
| **A point every 60 s** | | | | | | | |
| `list-sixty-1` | 6 and 7 | 10.67 s | 602 | 207 | reset | 3.81 s | 1.90 s <!-- not a result: one round, from again/summary.txt --> |
| `list-sixty-2` | 7 and 5 | 30.71 s | 1,733 | 588 | reset | 3.56 s | 1.67 s <!-- not a result: one round, from again/summary.txt --> |
| `list-sixty-3` | 65 and 63 | 50.77 s | 2,616 | 985 | reset | 4.03 s | 2.17 s <!-- not a result: one round, from again/summary.txt --> |
| **Our build, no points** | | | | | | | |
| `again-ours-3`, disturbed | 70 and 66 | no point | 0 | 0 | went on, after 3.37 s without an answer | 2.32 s | no such wait <!-- not a result: one round, from again/summary.txt --> |

- **The load** is Linux's 1-minute load average, from the files of each round: before its machine was made, and after the round. It counts the programs that run or wait to run, and also those that wait for a disk. The computer has 16 processors, and the rounds had half of them. Software was compiled on the other half in all seven rounds. The longest silence, in `list-sixty-3`, and the shortest, in `list-ten-3`, were both under a high load.
- **The age of the last point** is counted from when our program asked for it.
- **The machine that came back** has a new id and a new address, and the same public port. With our build the id and the address are the same too.
- **Our program waits 2 s before it acts.** <!-- not a result: a setting of points_keeper.py --> That time is ours and not virtax's. So the last column is without it: it is counted from when our program had noticed the crash.
- **One round with our build stands beside six of virtax alone, and it was disturbed.** While its servers started, another program searched through a large folder on the same computer. [`again/orders.txt`](again/orders.txt) has the times. Without our program's wait, all six were quicker than this one round. These are single numbers, and they do not say which way is quicker. An earlier build of ours has many rounds elsewhere: [a hundred crashes under one machine](../hundred/README.md). This same build, de53afe1b208, also went on in 100 of 100 crashes of a rented server: [rented-4](../rented-4/README.md). <!-- fact: rented-4-went-on-after-100 -->

In four of the six the command that starts the machine said that it runs before the list of machines did. In `list-ten-1` and `list-sixty-3` the list said it before the command. Whether the command would have come back there is not recorded.

## What stays, and what it costs on an ordinary day

**The synced lines are not lost for good with virtax alone.** In all eight rounds that went on from a point, every one of them is still on the first machine's own disk. virtax starts that machine again from there when its server is back, without its memory. So a person can have the memory of the last point or every synced line, and not both in one machine, unless they bring them together by hand.

**With points** the machine stands still at each one. In the second series that was 81.7 ms in the median of 21 points with one every 10 s, and 114.9 ms at the most. <!-- fact: points-again-10s-list-still-ms --> With one every 60 s it was 71.3 ms in the median of 9 points, and 126.3 ms at the most. <!-- fact: points-again-60s-list-still-ms --> A caller measured this, so the machine itself stood still for no longer. But in two rounds the longest pause came at another time: 271.3 ms in `list-ten-2` <!-- fact: points-again-10s-list-otherwise-most-ms --> and 367.2 ms in `list-sixty-2`. <!-- fact: points-again-60s-list-otherwise-most-ms --> No point was being made then: no step of one lay within 3 s of them. <!-- not a result: from pulse.txt and keeper.jsonl of both rounds --> Other work ran on the computer. We do not know what made them.

**With our build** a synced write takes 1.8 times as long, and the longest took 43 ms, where none with virtax alone took longer than 1 ms. <!-- fact: rented-cost-1-write-ratio, rented-cost-1-write-longest-ms, rented-cost-1-write-makers-over-1-ms --> That is from [another server](../rented-cost-1/README.md). Memory is set aside at each start of the server. A pause at a point and a longer wait at each write cannot be set off against each other.

## The first series: in four rounds a command did not come back

Three rounds were played with each kind. In two of the six with points the callers were answered by the machine that was started from the point. In the other four they never were, and that is why each column of points in the table below has the losses of one round.

`vx machine create --wait` starts a machine and comes back when it runs. In `ten-1`, `sixty-1`, `sixty-2` and `ten-3` it had not come back 120 s after the crash, when the round stopped waiting. <!-- not a result: the limit is BACK in tests/rounds/points.py --> The machine itself ran: by the server's own journal, not in this folder, that was 4.0, 3.7, 3.7 and 3.5 s after the panic ([SHA-256 of the four archives that have it](whole.sha256)). <!-- not a result: from keeper.jsonl and the server's own journal of each round --> Our program looked at that command alone, so it never pointed the public address at the new machine. A person could have looked at the list of machines and done it by hand. So these four say nothing about how long virtax takes, and their silence is in neither table.

After the rounds we looked for the reason, with the same command on virtax v0.1.21. When `vx` was told of a control node that does not lead, 4 of 15 calls did not come back in 15 s. When it was told of the leader, all 15 did. <!-- not a result: a try beside the rounds --> The packets show that `vx` hears of the start from the one control node and then reads the machine from the leader, a moment too early. We told virtax's makers: [the report](https://github.com/boxd-sh/virtax/issues/2370). They confirmed it with a test of their own and repaired it in [v0.1.23](https://github.com/boxd-sh/virtax/releases/tag/v0.1.23). In our rounds `vx` was told of a control node that does not lead. We have no packets of these four rounds, so that this was the reason there too is likely and not shown.

What the callers saw instead was the first machine. Its server came back, because we had told the servers with virtax alone to start again 10 s after a panic, <!-- not a result: a setting of the test --> and virtax started the machine again from its own disk, as its page on a [failed worker](https://docs.virtax.dev/setup/worker-failure) says. It answered again after 25.4 to 35.0 s of silence, without its memory. Its count of lines went on after the last one that a caller had heard of, so none of those was missing from the count. <!-- not a result: from new.jsonl of the four rounds --> We did not compare its disk line by line in these four.

The second series, above, looks at the list too. This one is not replaced by it.

| | a point every 60 s | a point every 10 s | our build |
|---|---|---|---|
| Age of the last point at the crash | 50.72 s <!-- fact: points-rounds-60s-point-age-s --> | 5.76 s <!-- fact: points-rounds-10s-point-age-s --> | no points |
| Answers that callers had and that the machine does not know of | 2,938 | 322 | 0 |
| Synced lines that are not on that machine's disk | 988 | 111 | 0 |
| The connection that was open | reset | reset | went on, after 3.36 and 3.34 s without an answer <!-- fact: points-rounds-ours-old-silent-s --> |
| The machine's id and address | new | new | the same |
| No caller had an answer for | 3.55 s <!-- fact: points-rounds-60s-silent-s --> | 3.92 s <!-- fact: points-rounds-10s-silent-s --> | 2.45 and 2.59 s <!-- fact: points-rounds-ours-silent-s --> |
| The same, without our 2 s wait | 1.65 s <!-- fact: points-rounds-60s-after-notice-s --> | 2.03 s <!-- fact: points-rounds-10s-after-notice-s --> | no such wait |
| What it costs on an ordinary day: a pause at each point, or a longer wait at each synced write. The two cannot be set off against each other | each point holds the machine still: 77.0 ms in the median of 9 points, 150.7 ms at the most <!-- fact: points-rounds-60s-still-ms --> | the same, six times as often: 87.6 ms in the median of 21 points, 174.8 ms at the most <!-- fact: points-rounds-10s-still-ms --> | a synced write takes 1.8 times as long, and the longest took 43 ms, where none with virtax alone took longer than 1 ms. <!-- fact: rented-cost-1-write-ratio, rented-cost-1-write-longest-ms, rented-cost-1-write-makers-over-1-ms --> Memory is set aside at each start of the server |
| Rounds that these numbers are from | one of three, the pauses from all three | one of three, the pauses from all three | two of three, the cost from [another server](../rented-cost-1/README.md) |

For each second since the last point about 57 answers and 19 lines were gone, with both times between points. <!-- not a result: 2,938 and 988 by 50.72 s, 322 and 111 by 5.76 s --> Our program waits 2 s before it acts. <!-- not a result: a setting of points_keeper.py --> Without that wait the start from a point was quicker than our build in these rounds.

### All nine rounds

| Round | Crash planned at | Machines beside it | Was software compiled on the same computer? | What came out |
|---|---|---|---|---|
| `ten-1` | a sixth of 10 s | none | yes | the command did not come back |
| `ours-1` | the same | none | until 25 s before the crash, and a short one in its last minute | went on, silent for 2.59 s <!-- not a result: one round, from summary.txt --> |
| `sixty-1` | a sixth of 60 s | 2 | a short one at its start | the command did not come back |
| `ours-2` | half of 10 s | none | no | went on, silent for 2.45 s <!-- not a result: one round, from summary.txt --> |
| `sixty-2` | half of 60 s | 4 | no | the command did not come back |
| `ten-2` | half of 10 s | 6 | no | went on from the point, silent for 3.92 s <!-- fact: points-rounds-10s-silent-s --> |
| `sixty-3` | five sixths of 60 s | 6 | no | went on from the point, silent for 3.55 s <!-- fact: points-rounds-60s-silent-s --> |
| `ten-3` | five sixths of 10 s | 6 | no | the command did not come back |
| `ours-3` | five sixths of 10 s | none | no | broke off before it began |

**Machines beside.** A round that stopped left its two machines in the servers, and the next round with virtax alone had them beside its own. That was a fault of our test. It does not explain the command: `ten-1` had none beside it and the command did not come back, `ten-2` and `sixty-3` had six and it did.

**`ours-3` broke off.** This was a round with our build, and our test asked for its machine 26 s after the round began. <!-- not a result: from meta.json of the round --> The cluster of our build had just started and refused: "no worker has room for the machine". No crash was played, so it is in no number, and our column has two rounds and not three. The test now asks again for up to a minute.

**The compiling beside.** It ran on the other half of the computer's processors. `orders.txt` has its times, and the load at the start of each round.

## What we had expected

`orders.txt` was public before the first round. It says seven things.

1. With points all six go on. **They did not: two of six did.** What happened in the other four is above.
2. All answers and synced lines since the point are gone. So it was in the two. The last point was 5.76 s and 50.72 s old at the crash. <!-- fact: points-rounds-10s-point-age-s, points-rounds-60s-point-age-s -->
3. Nothing answers for 3 to 6 s. <!-- not a result: what was expected --> So it was in the two.
4. The open connection does not go on. It was reset, in the two 6.69 s and 6.67 s after the panic. <!-- fact: points-rounds-10s-old-ended-s, points-rounds-60s-old-ended-s -->
5. A point holds the machine for less than 0.2 s. <!-- not a result: what was expected --> So it was at all 30 points that were ready before the crashes. The longest pause of each round was at its first point. At any other time the longest pause was 100.4 ms with a point every 60 s <!-- fact: points-rounds-60s-otherwise-most-ms -->, 65.0 ms with one every 10 s <!-- fact: points-rounds-10s-otherwise-most-ms --> and 61.8 ms with our build. <!-- fact: points-rounds-ours-otherwise-most-ms -->
6. The replacement has a new id and a new address, and the public port stays. So it was in the two.
7. With our build all three go on, nothing is gone, and nothing answers for 1.5 to 4 s. <!-- not a result: what was expected --> So it was in the two that were played.

**The second series** had its own list, [`again/orders.txt`](again/orders.txt), public before its first round. It expects the same as above, and we knew by then how the first series had ended.

- All go on, the answers and the synced lines since the point are gone, the open connection does not go on, and the replacement has a new id and a new address: so it was in all six rounds with points. The open connection was reset 3.36 to 6.69 s after the panic. <!-- fact: points-again-60s-list-old-ended-s -->
- Nothing answers for 3 to 6 s: so it was in five. <!-- not a result: what was expected --> In `list-ten-3` nothing answered for 2.47 s, and that is less than we had expected. <!-- not a result: one round, from again/summary.txt -->
- A point holds the machine for less than 0.2 s: so it was at all 30 points before the crashes. But two rounds had a longer pause at another time, and we had not expected that. <!-- not a result: what was expected -->
- With our build the machine goes on, nothing is gone, and nothing answers for 1.5 to 4 s: so it was in the one round. <!-- not a result: what was expected -->

## How it is counted

- `points.py check` counts each round from its files alone.
- **The servers' own journals are not in this folder.** [`whole.sha256`](whole.sha256) and [`again/whole.sha256`](again/whole.sha256) have the SHA-256 of each round's archive with them, and `SHA256SUMS` in each round that of each journal. No number in the tables of the rounds is read from them. Two things on this page are: when the machine ran in the four rounds that stopped, and the 0.06 s below. <!-- not a result: one round, see below -->
- **The answers that are gone** are those of two callers. One asks again and again on one connection. The other makes a new connection each time, ten times a second. <!-- not a result: a setting of points.py --> A third caller has a number from the machine every 5 ms for the pauses, and those numbers are in no count of answers. <!-- not a result: a setting of points.py -->
- **Silence** runs from the last answer before the pause that the crash made to the first answer with the memory of before. Our program acts when nothing answered for 2 s. <!-- not a result: a setting of points_keeper.py --> That time is ours, so each table gives the silence with it and without it.
- **When the machine from the point ran.** No single clock saw it. So we add two times: when our program gave the order, and how long the start took by the server's own journal, not in this folder. In the two rounds in which the command came back, it came back within 0.06 s of that moment. <!-- not a result: from keeper.jsonl and the server's own journal of ten-2 and sixty-3 -->
- **The pauses at points** are seen by a caller, so what the network does is in them too.

`python3 tests/rounds/points_sum.py --check results/points/rounds`, and the same with `results/points/again`, counts again what is marked as a fact of these rounds. A test holds each row of the second series' table against the files of its round. The other numbers of the four rounds that stopped are read from their files.

## What this does not show

- **How fast virtax is.** These are virtual servers on one computer that was busy with other work. How much is gone depends on how old the last point is and how much the machine does. The three moments of the crash were chosen and are no average.
- **What our build does not do.** It is for a panic of the server's Linux, and not for lost power, a broken processor or a broken drive ([limits](../../docs/LIMITS.md)). A point lies in the pool and outlives its server, so it helps there too. After a comeback our server is not ready for a second crash until it is restarted, and the machine has to be moved away before that. The machine from a point runs on another server at once.
- **The two halves on one release.** virtax alone is v0.1.21. Our build de53afe1b208 is made from v0.1.19.
- **The cost of our build on these servers.** The 1.8 times is from [a rented server](../rented-cost-1/README.md) and an earlier build of ours, beside virtax v0.1.19 alone. <!-- fact: rented-cost-1-write-ratio --> There 13,120 MiB of 32 GiB were set aside. <!-- not a result: server settings in server.txt --> Here 6 GiB of the 8.5 GiB of each server with machines were set aside, 3 GiB of them for the memory of its machines. With virtax alone such a server had 5 GiB in all. <!-- not a result: settings of tests/rounds/three.sh and tests/qemu -->
- **Two better ways with points.** A person can change their own program so that it holds each answer back until a point has it. Then no answer is lost, and every answer waits for a point. And a person can keep a second machine running from the newest point. Then only the port has to be routed, the loss stays, and the second machine does the work of the first a second time.
