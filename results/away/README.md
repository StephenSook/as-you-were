# Away from a crashed server and home again

After a comeback the machine runs on the second Linux of its server, and nothing waits behind that one. The way out is another server: the machine is moved there with virtax's own live move, the crashed server is restarted, and the machine is moved home. These are the six counted rounds of that way, played on 25 December 2026.

- **With our build: 3 of 3 went on.** A server's Linux crashed, and its machine went on there, on the other server, and at home again, with one connection from outside open all the time.
- **With virtax v0.1.19 alone: 3 of 3 went on.** Here nothing crashed: the same move away, restart and move home, to show which part belongs to virtax's own moves.

The two are never added together, and neither are the practice rounds before them.

| round | verdict | the machine's own connection to the outside | longest silence at the crash | at the move away | while the first server restarts | at the move home | first server ready again after | new connections answered |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `ours-1` | PASS | went on, silent for 13.2 s | 1,831 ms | 422 ms | 22 ms | 268 ms | 14.9 s | 201 of 201 |
| `ours-2` | PASS | went on, silent for 13.1 s | 3,320 ms | 542 ms | 22 ms | 181 ms | 10.0 s | 192 of 192 |
| `ours-3` | PASS | went on, silent for 13.4 s | 3,458 ms | 437 ms | 22 ms | 191 ms | 9.8 s | 173 of 173 |
| `plain-1` | PASS | went on, silent for 13.4 s | no crash | 144 ms | 25 ms | 148 ms | 7.9 s | 172 of 172 |
| `plain-2` | PASS | went on, silent for 13.5 s | no crash | 175 ms | 22 ms | 88 ms | 8.6 s | 175 of 175 |
| `plain-3` | PASS | went on, silent for 13.6 s | no crash | 183 ms | 22 ms | 152 ms | 7.5 s | 159 of 159 |

The silences are those of the one connection from outside, which asks fifty times a second at most. They are times of virtual servers on one computer: no measurement of virtax, and no promise for a real server. The new connections are those from the order to move away until the machine was home.

## The connection that the machine opened itself

None of the six was reset or closed before the test itself stopped the machine at the end. **That does not make it safe.** Of the seven practice rounds that went on all the way, which count for nothing here, it was reset in two, both with our build, when the first server was restarted. It is not our build that does it: with virtax v0.1.21 as its makers publish it, such a connection was reset in 3 of 3 restarts when the outside was the one that sends ([four trials](../outbound-reset/README.md), and [our report](https://github.com/boxd-sh/virtax/issues/2172)). In the rounds here the machine sends. So a machine that needs such a connection has to be able to open it again. In the six rounds here it was silent for 13.1 to 13.6 s around that restart, and then went on with nothing missing. virtax carries what a machine opened over the card of the server on which it was opened, also after a move.

## What was expected, and what came

`PLAN.md` was fixed before the first round and is as it was then, so its first line still says that no round was played.

1. "Each of the six rounds goes on." So it was.
2. "The connection that the machine opened itself is not safe when A is restarted." It went on in all six: see above.
3. "The longest silence on the connection from outside comes from the crash: from one second to four." It was 1.8 to 3.5 s. At each move it stayed under one second, and under 300 ms while the first server restarted. At the move away it was longer after a crash (422 to 542 ms) than with virtax alone and no crash (144 to 183 ms). We have not looked for the reason.
4. "No new connection fails from the order to move away until the machine is home." None did: 566 of 566 with our build, 506 of 506 with virtax alone. At the crash itself, before that order, it is different: in each of the three rounds the one new connection that was opened 0.3 s after the order to crash had no answer within its 2 s.
5. "`vx machine get` goes on saying "Waiting for: a planned restart of this server" after the move and also at home." It did, in all three rounds with our build. That is a fault of our text. `raise status` was right each time.

In `ours-2`, where the move is ordered as soon as the cluster calls the server alive, the first order was answered with "the change may or may not have been made: ask again before trying again". The test ordered it again 1.2 s later, as `PLAN.md` says, and that order was carried out in 3.6 s. From the first order it took 4.8 s.

From the order to crash until the machine was home and its server ready for the next crash it took 103, 66 and 125 s. More than half of that is waiting that the test does on purpose: the times that `PLAN.md` names, and 15 s before the move home.

## How to count again

`python3 tests/rounds/away_sum.py --check results/away/ours-59704e324 results/away/plain-0.1.19` judges each round again from its raw files, which lie beside each `summary.txt`. How long the machine's own connection was silent is not in `summary.txt`: it is the longest gap in `far.jsonl`. The programs and the judge were not changed between the first round and the last, nor since. `orders.txt` was in this repository before the first round. The lines in it that begin with a time were added while the rounds ran: when each began, and how it ended.

## What this does not show

- A large machine, or one that changes its memory faster than the network carries it. This one had 1 GiB, and no other machine was on these servers.
- Real servers: these are virtual ones, and the crash is a planted panic of Linux.
- A crash during a move, or of the other server while the machine is there.
- How often a machine's own connection ends at that restart. Six rounds are too few to say.
