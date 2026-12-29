# The old server crashes in a live move, after it gave the machine's state out

**Sixteen crashes in a live move, each after the machine stood still for it. In twelve the machine went on where the cluster has it, with its
connection. In one it started from its disk, as it should. In three it went on nowhere and waits for a person: there both servers had crashed.
No second copy ran, and no line was lost that the machine had confirmed.**

**With three more commits it goes on also when both servers crash and it already ran on the new one: in three of three such rounds. In the
first of them the cluster did not hear that it was there, and that is mended** ([below](#both-servers-crash-when-the-machine-already-runs-on-the-new-one)).

Rounds of 26 December 2026 with the build f0f2b5ae0, on virtual servers: six in the afternoon, from 17:36 UTC on, and the others in the
evening, from 22:26 UTC on. The rounds with the three commits are from 23:28 UTC on, the last began at 05:22 UTC on 27 December. No real
server is in any of it. The release that was played was built from 34a659318, a lab commit, not public. f0f2b5ae0 differs from that in
tests, comments and pages only, in no line of a program. It is not the build of [`../move-crash`](../move-crash), where such a machine did
not go on.

This is a rare case: a live move takes some seconds, and the crash has to fall into them. Each round is one crash in one step. It says
what can happen in that step, and not how often.

## What is new

When the old server had given the machine's state out and then crashed, its second Linux could not know where the machine runs, and held
it down for good. Now it has the machine back in its memory and lets no processor of it run. Then the worker there asks the cluster to call
the move off. The cluster takes what comes first, the call-off or the move:

- **The call-off came first.** The machine never left, and it goes on where it is, with its connections.
- **The move came first.** The machine runs on the new server. The copy on the old one is ended and has not run.
- **It is not certain that the machine never left.** It is ended there, and an ordinary one starts from its disk. What it had in its memory is lost.

## The rounds

| Round | Verdict | The crash came so long after the state was given out, if not said otherwise | Which servers | Expected | What the machine did | Its caller had no answer for | Confirmed lines on the disk | The cluster decided, in seconds after the crash |
|---|---|---|---|---|---|---|---|---|
| `2-taken-alone-2` | PASS | 0.1 ms | only the old one | goes on at the old server | went on there, the same connection | 13.49 s | 1908 of 1908 | called the move off, 12.89 to 13.51 |
| `3-taken` | PASS | 0.1 ms | both | goes on at the old server | went on there, the same connection | 9.79 s | 2464 of 2464 | called the move off, 9.26 to 9.87 |
| `5-taken-again` | PASS | 0.1 ms | both | goes on at the old server | went on there, the same connection | 9.79 s | 2229 of 2229 | called the move off, 8.83 to 9.43 |
| `4-taken-cut` | PASS | 0.1 ms, and the old server had no network for 45 s | only the old one | stands still until the network is back | went on there, the same connection | 74.56 s | 2127 of 2127 | called the move off, 73.64 to 74.26 |
| `5-let-go` | PASS | 3.1 ms | both | goes on at the old server | went on there, the same connection | 11.78 s | 2353 of 2353 | called the move off, 10.45 to 11.06 |
| `3-let-go-alone` | PASS | 3.1 ms | only the old one | goes on at the old server | went on there, the same connection | 10.57 s | 2196 of 2196 | called the move off, 9.52 to 10.11 |
| `6-paused` | PASS | 0.1 ms after the machine stood still. Its state was not given out yet | both | goes on at the old server | went on there, the same connection | 8.31 s | 2307 of 2307 | called the move off, 7.36 to 7.97 |
| `1-taken-held-2` | PASS | 0.1 ms | both | stands still until its owner lets it run, 73 s after the crash | went on at the old server, the same connection | 77.11 s | 1300 of 1300 | called the move off, 7.24 to 7.83 |
| `2-taken-held` | FAIL ran_while_paused, see below | 0.1 ms | both | stands still until its owner lets it run, 73 s after the crash | went on at the old server, the same connection | 76.83 s | 1339 of 1339 | called the move off, 6.64 to 7.24 |
| `2-agreed-alone-2` | PASS | 40.1 ms | only the old one | goes on at the new server | went on there, the same connection | 0.47 s | 2195 of 2195 | agreed to the move, -0.56 to 0.05 |
| `6-agreed-alone` | FAIL two_copies, see below | 40.1 ms | only the old one | goes on at the new server | went on there, the same connection | 0.38 s | 2336 of 2336 | agreed to the move, -0.6 to 0.04 |
| `11-agreed-held` | PASS | 40.1 ms | only the old one | stands still at the new server until its owner lets it run, 73 s after the crash | went on there, the same connection | 76.58 s | 940 of 940 | agreed to the move, -0.49 to 0.13 |
| `1-corner-2` | PASS | 40.1 ms. Then the machine was stopped, to start on the old server, which had no network | only the old one | starts from its disk | started from its disk |  | 740 of 740 | agreed to the move, -0.38 to 0.25 |
| `7-agreed-both` | FAIL goes_on_nowhere, as expected | 40.2 ms | both | goes on nowhere | went on nowhere, a person decides | | 375 of 375 | agreed to the move, -0.46 to 0.14 |
| `4-rounds` | FAIL goes_on_nowhere, see below | 196.8 ms. It was meant for an earlier step | both | goes on at the old server, in that earlier step | went on nowhere, a person decides | | 257 of 257 | agreed to the move, -0.51 to 0.09 |
| `8-control-ran` | FAIL goes_on_nowhere, as expected | 0.1 ms after it was let run at the new server | both | goes on nowhere, as `3-ran` in [`../move-crash`](../move-crash) | went on nowhere, a person decides | | 390 of 390 | agreed to the move, -0.56 to 0.03 |
| `1-control-2` | FAIL two_copies, as it has to | 40.1 ms | only the old one | two copies: this build lacks both guards | went on at the new server, and the old copy ran too | 0.35 s | 2275 of 2275 | agreed to the move, -0.57 to 0.08 |

The time of the cluster's word is an interval: the last answer in which it had not decided yet, and the first one in which it had. The
order of its words is from its own history. In the rounds of the afternoon my program read the clock of the wrong control node for
that history, so its times are 0.4 to 1.6 s too early there, and this page does not use them.

## The machine that started again: `1-corner-2`

It ran on the new server. There it was stopped, and it was to start on the old one, which still had the copy from before the crash. That
copy is older than the machine's disk. To let it run would be a second life of the machine from an old memory, with newer files under it.
So it was ended without having run, and the machine started from its disk. It did not go on, and that is right: what it had in its
memory was given up when it was stopped. Each of the 740 lines that it had confirmed was there.
Without this last step the same round goes wrong: `2-control-corner` was played with a build that lacks it, and the old copy ran.
226 answers came from it. That build was made for this and is in no release.

virtax without my changes can come to such an old copy in another way, without a crash of the server: only the worker's program ends in
the middle of a move. The machine runs on the new server and is stopped or hibernated there, and is then to start on the old one again.
I saw that in virtax's own worker tests with v0.1.24, with their stand-ins and on no server. The tests set the cluster's record so, and
run no machine on a second server. I [reported it](https://github.com/boxd-sh/virtax/issues/2842) on 28 December 2026, and virtax's makers confirmed it the same day and repaired it in [v0.1.26](https://github.com/boxd-sh/virtax/releases/tag/v0.1.26), the day after.

## Verdicts that stay as they fell

Four rounds came before those of the table, and they are in the archive too (`earlier`):

- **`3-corner` and `4-taken-alone`** were judged INCOMPLETE and FAIL. Both were faults of my judge. It got a test for each that was red
  before, and the two rounds were played again under the names `1-corner-2` and `2-taken-alone-2`. Today's judge says PASS of the files of
  both.
- **`1-control` did not go wrong, and it had to.** One guard was taken out of that build, the one that says that the state was given out.
  The monitor has a second one: it refuses by itself to let a machine run whose own record says so. So the control was too weak for the
  judge, and shows that the second guard holds alone. `1-control-2` has both taken out. There the old copy ran for 0.07 s, while the
  cluster had the machine on the new server, until the storage server refused it its disk. That is Linux's count of the machine's own
  time, and the second Linux says it too. KVM's count was not seen: that copy was gone before one could log in.
- **`2-control-corner` went wrong, as it had to.** It is told of above.

Of the rounds of the table:

- **`6-agreed-alone`: FAIL, two copies.** The rule was that no two monitors may work at once for 1.5 s, by the processor time that they
  use. The old copy's monitor used 0.05 s in that time and 0.08 s in all, for its worker's orders and for its end. By its log it had no
  order to let the machine run. The rule could not tell that from a machine at work. Now KVM's own count is read: how often it let a
  processor of the machine in. A copy that the cluster did not choose must have none. The round was played again as `2-agreed-alone-2`.
- **In five rounds of the table that went well KVM's count was not read: `1-corner-2`, `2-taken-alone-2`, `3-taken`, `4-taken-cut` and
  `5-let-go`.** They are those of the afternoon, and my program reads that count only since the evening. That no second copy ran there
  shows by less: by the answers, by the lines on the disk, by the words of the second Linux, and because no two monitors were at work at
  once for 1.5 s. A second copy that ran for a shorter time and gave no answer would not show in these five.
- **`2-taken-held`: FAIL, it ran while it was paused.** It did not. One answer of the machine was asked for 1 ms after virtax had answered
  the order to pause, 3.8 s before the crash, and the monitor held the machine 4 ms later. The judge had counted from virtax's answer.
  Now it counts from the monitor's word. An answer that comes more than 0.1 s after it counts in any case, and KVM's count may not grow
  from there to the crash: here it was 350,467 at each of the six looks. The held copy was looked at 134 times in 68 s. KVM had counted 0
  exits of it each time, it had no time of its own, and it had sent no frame. Its monitor used 0.11 s of a processor in that time for work
  of its own. The round was played again as `1-taken-held-2`.
- **`4-rounds`: FAIL, it goes on nowhere.** It was to crash while the machine still ran on the old server and what it wrote meanwhile was
  copied again. My program reads the begin of that copying in the old server's journal, and it heard of it 198 ms after the machine
  stood still. So the crash came when the cluster had agreed to the move, and the machine did what it does then, as in `7-agreed-both`.
- **`7-agreed-both` and `8-control-ran`: FAIL, as I had written down before.** The cluster had agreed to the new server, and that one
  crashed too. In `7-agreed-both` the machine did not run there yet, and no server has a copy that may go on. In `8-control-ran` it did,
  and only its disk was refused. In both the machine waits for a person, who stops it and starts it from its disk. The next section is
  about the second of the two.

## Both servers crash when the machine already runs on the new one

`8-control-ran` shows what happened before: the new server's second Linux let the machine run, but the storage server there refused its
disk for good, because by its own notes a move was still bringing that disk. The machine ended, and a person had to start it.
Three more commits change that:

- **181c89747**: such a disk waits until the cluster's record says that the machine is on this server, and opens then.
- **138e00415**: the worker there tells the cluster that the machine came.
- **542c597b2**: it does so also when the machine was paused, let run or ended before its disk was open.

| Round | Verdict | The crash came so long after the state was given out, if not said otherwise | Which servers | Expected | What the machine did | Its caller had no answer for | Confirmed lines on the disk | The cluster decided, in seconds after the crash |
|---|---|---|---|---|---|---|---|---|
| `9-way` | FAIL stopped, see below | 0.1 ms after it was let run at the new server | both | goes on at the new server | went on there, the same connection | 3.03 s | not read, the round broke off | agreed to the move, -0.72 to -0.08 |
| `1-way-2` | PASS | 0.1 ms after it was let run at the new server | both | goes on at the new server | went on there, the same connection | 3.55 s | 2348 of 2348 | agreed to the move, -0.86 to -0.22 |
| `1-way-4` | PASS | 0.1 ms after it was let run at the new server | both | goes on at the new server | went on there, the same connection | 3.59 s | 2444 of 2444 | agreed to the move, -0.54 to 0.09 |
| `10-way-alone` | PASS | 40.1 ms | only the old one | goes on at the new server | went on there, the same connection | 0.48 s | 2219 of 2219 | agreed to the move, -0.38 to 0.24 |
| `2-way-alone-2` | PASS | 40.1 ms | only the old one | goes on at the new server | went on there, the same connection | 0.41 s | 2289 of 2289 | agreed to the move, -0.62 to 0.01 |
| `2-way-alone-4` | PASS | 40.1 ms | only the old one | goes on at the new server | went on there, the same connection | 0.44 s | 2325 of 2325 | agreed to the move, -0.45 to 0.2 |

- **`9-way`: FAIL, it stopped.** It has the first commit only. The machine went on with its connection and its disk opened. But the cluster
  never heard that it had come, and refused 244 orders in 120 s to move it on. The second commit is for that. In this round one line was
  written to `far.jsonl` after the sum of that file was taken, because the machine of a round that breaks off goes on calling. So the sum
  does not fit, and today's judge calls the folder changed. Without that line the judge says FAIL stopped, as it did that evening. The
  file is left as it is. My program is mended, with a test that was red before.
- **`1-way-2` and `2-way-alone-2`** have the first two commits. The other server took the machine at the first order.
- **`1-way-4` and `2-way-alone-4`** have all three. By its journal the crash of `1-way-4` left the note that the third commit is for: "it
  was kept as on its way here and never run here, but it runs". What a pause, an order to run or an end does in that moment was in no round.
  Tests of the worker hold that, with a stand-in for the cluster: red without the third commit, green with it.
- **An order to move the machine on** was refused twice in `1-way-4` and once in `10-way-alone` and `2-way-alone-4`: no worker had room for
  it. The next order was taken, 1.3 s after the first at most. The refusals of `9-way` were others: the cluster had the machine on its way.
- **The three with only the old server crashing** use nothing of the three commits. They show that the usual case is as before.
- **`3-rounds-2`** is not in the table: INCOMPLETE, in the archive under `no-crash`. It was to crash while the machine is copied for the
  second time. My program did not hear of that copying within 120 s, so it ordered no crash. The files do not show why.

These builds were made before the last words of the commits were written. No line of a program differs, only comments, pages and tests. Those in the first column are lab commits, not public:

| Build that was played | Compared with | Rounds |
|---|---|---|
| 83b699b96 | 181c89747 | `9-way`, `10-way-alone` |
| d496c7166 | 138e00415 | `1-way-2`, `2-way-alone-2` |
| 4da4afcd4 | 542c597b2 | `1-way-4`, `2-way-alone-4` |

## Why a held copy has to show 0

KVM counts for each machine how often it came back out of it, and each time that it lets a processor of the machine in ends in one. So I
looked whether that count stands still while a machine is held. On one server its owner paused a machine for 65 s: its count was 54,664 at
the beginning and 54,664 at the end. In the same time the count of the machine beside it went from 67,166 to 92,812. Setting a
processor's registers 1000 times and an order to run that is broken off at once, 1000 times, left the count at 0. So there is no small
number that a held copy may have, and the rule has no limit in it. Files: [`paused`](paused). A line of the shell about
another file is left out of `exits.txt`.

## What no round here shows

- A machine that virtax takes back to the old server after it had agreed to the move. The judge has a rule for it, tested with made-up
  rounds only.
- A crash of a real server in a move, and how often such a crash comes.
- A disk on the new server that opens only after minutes, a storage server there that refuses it, or a machine with two disks of which one
  opens. A test of the worker holds the first of these, with a stand-in for the cluster.
- A crash while the machine still runs on the old server and is copied for the second time. That lasted 9 to 56 ms in eight rounds of the
  evening, and 2.2 to 3.1 s in five rounds earlier that day on a busy computer. No state is given out then, so what is new here has nothing
  to do.
- A rare chain: a machine is just arriving when its new server crashes, a person has it taken back to the old one, it is stopped there and
  started on the new one again, and all the while the new one hears nothing. A test of the worker plays it with a stand-in for the disk
  (`a_paused_machine_that_was_elsewhere_since_the_crash_starts_from_its_disks`): red without this change, green with it. `11-agreed-held`
  shows less: a paused copy that came back, of a machine that the cluster has on the other server, was ended and had not run. The other
  server answered there, and then the build before this change would have ended that copy too.

## Read the times with care

- The machine stands still until the worker runs again on the old server and has the cluster's word. That took its caller 8.31 to 10.57 s
  in the three rounds of the evening in which nothing else held it, and 9.79 to 13.49 s in the three of the afternoon.
- The computer under the virtual servers did other work of mine. Its load at the start of a round was 8 to 82 in the afternoon and 1.4 to
  5.1 in the evening, and in the night 5 to 11.4 (`load_before` in each `meta.json`). It has 16 processors.
- In the rounds of the afternoon the crash was up to 0.05 s later than my program had it, because it took the time of a server's
  word before it waited for that word. The program was mended before the rounds of the evening. The silences do not rest on this.
- KVM's count is read every 20 ms. What a copy did in the last moment before its end can be missing.

## Keys of the servers

My program does not search its rounds for keys. These were searched afterwards, on 27 December 2026. They were played on seven sets of four
virtual servers. None of the 70 key files of these sets is in the archive: the private keys that lie beside the servers, and virtax's own
keys and the login key on their drives. The search first found a line of a key that was put in on purpose.

## How to read it

`rounds.tar.xz` has the raw output of these rounds, with its sums in each folder and the output of my program beside it.
`python3 tests/rounds/move_crash.py check <folder>` judges a round again from it, with today's rules. [`expected.txt`](expected.txt) says
what was expected of each round, and when that was written. `bash tests/rounds/three.sh move-crash` plays one: three control nodes, two
workers, an ingress and the storage pool, spread over four virtual servers.
