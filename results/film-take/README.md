# One shot of the film: a transaction that was open while its server crashed

**This is a take for the film and no counted series.** No number of any other page counts these crashes, and no share is made from them. The plan was public before the first of them: [`before.md`](before.md).

A transaction is open in `psql`. The real server under that Postgres crashes. Then the transaction is committed over the same connection. **2 of at most 4 crashes came, and the machine and its connection went on in both.** The film's take is `t-1`, the first of those that may be used whose recording is fit. The other two were not played.

The build is the one that I hand in: 969a6ec05115, a commit of my lab, public as fb0fea232ff3, the same tree.

**One start before them crashed nothing, and my own check passed it.** [What was wrong](#the-start-that-crashed-nothing).

## The takes

All times are UTC on 29 December 2026.

| Take | Crash ordered | What came of it | `COMMIT` was typed | It was answered after | In the film |
|---|---|---|---|---|---|
| `dry` | none | the rehearsal, as planned without a crash | 1.09 s after the moment of the order | 0.04 s | no |
| `p-1`, first start | 05:49:08, and it did not arrive | **nothing crashed** | 1.09 s after the order | 0.04 s | no |
| `p-1`, second start | 06:03:00 | the machine and its connection went on | 1.09 s after the order | 1.99 s | no, it is the practice |
| `t-1` | 06:06:45 | the machine and its connection went on | 1.09 s after the order | 2.25 s | **yes** |

Before the plan I had practised the shot twice with a virtual server.

## What `t-1` shows

| After the order | What happened | Where it stands |
|---|---|---|
| 0.65 s | the line of the panic is on the server's console | `console.out`, `console.tm` |
| 1.09 s | `COMMIT` is sent, to a server that has crashed | `events.jsonl` |
| 2.69 s | the second Linux says "the network is there" | `console.out`, `console.tm` |
| 2.72 s | it says that the machine goes on | the same |
| 3.33 s | `COMMIT` is answered | `events.jsonl` |

- **The same row before and after the crash.** Transaction 732, process 56 of Postgres, the connection from port 36944 that began at 06:06:37, and a Postgres that has run since 06:06:17.
- **The server's Linux is another one.** It began at 06:06:46, after that Postgres (`after.txt`). `raise status` says yes again.
- **The server's own console** has one line of a panic and "it went on in a second Linux with 1 of 1 machines". By its own count since the crash the network was there after 1,810 ms and the machine went on after 1,842 ms.
- **Fit means three things by the plan:** the panic is in the picture, the two clocks of the server that asks stay together, and both recordings are whole. All three are so. The rehearsal is not judged by them, because nothing crashed in it.
- Transaction 732 and process 56 are the same in each take, because the machine is made anew for each one.
- The recording is not cut. The program waited 12 seconds more after the last answer, and nothing came.

To see it at real speed, in the folder of a take:

```
xz -dk psql.out.xz console.out.xz
scriptreplay -T psql.tm -O psql.out
scriptreplay -T console.tm -O console.out
```

The replay ends with the last answer. The console in the picture shows only five kinds of lines, as the plan says. `console-whole.txt` has all of them, without the blanks at their ends. The two takes without a crash have no such file, because the console stayed empty.

`events.jsonl` has each line that was typed and each answer, with the time. The first line of each recording had the command with the paths of my lab, and that part is taken out. `sums.txt` was made after that and has the SHA-256 of each unpacked file.

## The start that crashed nothing

The program that types also orders the crash. It did not tell `ssh` in which file the server's own key stands, so that login failed and the order did not arrive. The server went on as if nothing had been asked, and `COMMIT` was answered at once.

My check correctly matched the two rows, but it passed a take in which the server never crashed. It compared only the two answers of `psql`, and without a crash they are the same too. Its word "THE SAME CONNECTION, THE SAME TRANSACTION" still stands in `takes/p-1-broke-off-1/check.txt`. I saw that the console was empty, and stopped the next take before it ordered anything.

Now the order names that file. And the check also asks for exactly one line of a panic on the console and for "it went on in a second Linux with 1 of 1 machines". Both changes were public before the first crash. The plan has no rule for an order that does not arrive. That `p-1` would be played again stood in the public `takes.txt` before that crash too.

The rehearsal is older than both changes. Its script does the same as the published one and differs in its quotes. The published check calls the rehearsal wrong as well, because its `events.jsonl` does not say yet that no crash was meant.

## What it does not show

- That it always works. This is the easier case: the first crash after a usual start, on processor 1, without a load. The row of 100 was lost at a second crash, on processor 0. The counted series tell how often it was tried and what was lost: [`rented-9`](../rented-9/README.md) and [`rented-10`](../rented-10/README.md). With this same build the planned series is [`rented-12`](../rented-12/before.md).
- How long a client waits as a rule. 2.25 seconds are the time of this one take. In [`rented-11`](../rented-11/README.md), with the same build, a client that asks heard nothing for up to 3.97 seconds.
- A database under load. It is one row, one connection and one machine.
