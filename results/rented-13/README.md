# A third rented server: 50 of 50 rounds of two crashes held, installed from the public pages with two gaps, and no price yet

This is what came of [the plan](before.md) that was public before anything on the server was changed. The build is the one that is handed in: the public release `build-969a6ec05115`.

| Part | What came of it |
|---|---|
| 1. The installation from the public pages alone | **WITH GAPS.** 18 minutes and 31 seconds from the first command to the yes. Two things were missing on the pages |
| 2. The price | **No number.** One of its three measurements broke off before it had begun, and by the plan it is not made again. [`rented-14`](../rented-14/before.md) is a new plan for it |
| 2. `pgbench` beside it | With 8 clients the makers' virtax does **1.72 times** the transactions of mine. With one client nothing is seen |
| 3. 50 rounds of two crashes | **50 of 50 held,** 100 crashes. A stuck interrupt did not come up, so they show nothing on that repair |
| 4. The same crash, with and without the keeping | **Three of three as said:** the kept Postgres went on with its open transaction, and the other one started anew |

- **Programs were changed after the plan was public,** before part 3 and part 4 began. [What and why](#what-differs-between-the-plan-and-what-was-done).
- **This server is silent for longer after a first crash than the second one was:** 8 seconds, and mostly 14 for a client that asks. There it was 2 to 4. The second Linux waits 5 seconds for a USB controller, and that controller is away until the next crash. After that one it worked again in 50 of 50 rounds, with no usual start between. [Why](#why-the-first-silence-is-longer-here).
- **It is a third server and a second kind,** and a close one: an AMD EPYC 4345P with 16 processors. The two before had an EPYC 4245P with 12. It has one system drive and no mirror ([`server.txt`](server.txt)). The kernel is 7.0.0-44. Nearly all my crashes before were on 7.0.0-56.

## Part 1: installed, with gaps

**WITH GAPS.** `raise status` said yes 18 minutes and 31 seconds after my first command. Then one machine answered from outside over its port.

| | |
|---|---|
| From the first command to the yes | 1,111 s, from 04:15:17 to 04:33:48 UTC on 30 December |
| Of it, waiting for two restarts | 547 s |
| Of it, commands that loaded something | 61 s |
| Of it, reading and typing | 465 s |
| Commands that no page told me | 5, for 2 things that were missing |

[`install/steps.tsv`](install/steps.tsv) has every command with its time, its exit code and where it came from. [`install/terminal.txt`](install/terminal.txt) is what the terminal showed.

**What was missing:**

1. **No page said how virtax is installed from this release.** virtax's installer wants a release in the layout of its makers. It asked for `releases/build-969a6ec05115/manifest.json`, and the release page has no such file. A public script does it, `tests/metal/virtax.sh`, but no page named it. A stranger stands still here.
2. **That script broke off, and a clock ran on.** It had started the server's own watchdog, which restarts the server after 15 minutes. The script fetches a test image at its end, got its name wrong and ended there, before it stopped the watchdog. virtax was installed by then. I stopped the watchdog by hand.

**What went as written:**

- **The kernel.** The server came with 6.8.0-155, which neither virtax nor my build takes. [virtax's page](https://docs.virtax.dev/setup/install/servers#what-you-need) names the command, and it brought 7.0.0-44, one of the three that my build takes.
- **My own two programs.** `preflight.sh` said what was wrong, `install.sh` did what it says, and the first start after it was a good one.

**What to know for the parts after it:**

- **Nearly all my crashes before were on 7.0.0-56.** 7.0.0-44 had been crashed on virtual servers only. I kept it, because the pages brought it.
- **I switched Ubuntu's own updates off** on 30 December, 04:40:26 UTC, so that no other kernel comes in between: `apt-daily.timer` and `apt-daily-upgrade.timer` disabled, their two services masked. They stay off until the server is given back.
- **A restart of this server takes 271 to 276 seconds,** four minutes of it in its firmware. The second server needed 65 to 87. So a round takes longer here than the plan reckoned.

## Part 2: no price

**There is no number for the price here.** The measurement of the makers' virtax broke off before its first turn, and by the plan it is not made again.

| Measurement | Begun, UTC, 30 December | Rows | What came of it |
|---|---|---|---|
| `c-ours-1`, my build | 04:55:09 | 1,680 of 1,680 | whole, over at 05:56 |
| `c-makers`, virtax 0.1.19 as its makers publish it | 06:15:01 | 0 of 1,680 | **broke off after 20 seconds** |
| `c-ours-2`, my build again | 06:32:41 | 1,680 of 1,680 | whole, over at 07:34 |

**Why it broke off:** before the first turn, `measure.py` finds out which of KVM's numbers belong to which machine. It asks one machine alone and looks whose exits grow, and the largest growth has to be 5 times the next one. For the first machine it was 10,814 against 2,726, so 3.97 times, and the program ended ([`price/c-makers/said.txt`](price/c-makers/said.txt)). It asked once and not again. That is a weakness of my program and says nothing of virtax.

**What follows:** the price is measured once more under a plan of its own, [`rented-14`](../rented-14/before.md), with all three made anew.

The rows of the two that are whole are in [`price/`](price/). I made no number from them before `rented-14` had its own.

### `pgbench` beside it

`pgbench` does not need that program, so all three have their six runs, 18 in all, and no transaction failed. It ran inside a machine with 2 processors and 1 GiB, 60 seconds for each run.

**With 8 clients the makers' virtax does 1.720 times the transactions of mine.** Each of its three runs is above all six of mine. With one client it is 1.079 times, and by the plan's rule that is **not seen**, because the runs overlap: its worst one is slower than my best two.

| Clients | virtax on the server | Transactions a second, each run | Median | 99 of 100 within, median and worst | The longest one |
|---|---|---|---|---|---|
| 1 | mine, before | 2312, 2318, 2328 | 2318 | 0.91 and 1.04 ms | 88 ms |
| 1 | the makers' | 2508, 2536, 2385 | 2508 | 0.57 and 0.57 ms | 62 ms |
| 1 | mine, after | 2310, 2391, 2425 | 2391 | 0.88 and 1.04 ms | 97 ms |
| 8 | mine, before | 4112, 3877, 3803 | 3877 | 4.60 and 4.86 ms | 63 ms |
| 8 | the makers' | 6982, 6684, 6537 | 6684 | 2.41 and 2.47 ms | 41 ms |
| 8 | mine, after | 4147, 3897, 3851 | 3897 | 4.55 and 4.64 ms | 68 ms |

- **The control,** mine before divided by mine after, is 0.969 with one client and 0.995 with 8.
- **The two do not promise the same.** With mine a synced write is on the server's own drive before it is answered. With virtax alone a flush is answered as soon as the storage server has the write. virtax's page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says of it: "It waits neither for the worker's own disk nor for the pool."
- **I had expected something else for one client:** between 1.2 and 2 times. With 8 clients 1.720 lies between the 1.05 and 1.8 that I had written down.
- [`pgbench/table.txt`](pgbench/table.txt) is what `bench.py` said. The plan's rule can be read by the ratio or by the difference, and both give the same words here ([`pgbench/both-readings.txt`](pgbench/both-readings.txt)).

## Part 3: 50 rounds of two crashes

**50 of 50 rounds are held, by all three counters.** That is 100 crashes of this server, from 08:06 to 15:29 UTC on 30 December. In each round both machines went on after both crashes, on the same three connections, and the checks of the asked machine's memory found no wrong page. The three counters look at the asked machine alone. That the loaded one went on is the word of one check, from the record of its connection and its disk (`load/word.txt`). No round broke off and none was started twice.

One round is a usual start of the server, a crash on a drawn processor under load, and then one on processor 0, which is where Linux had crashed before. The processors came from round 35271429 of the public beacon drand, which was named in public six minutes before it was due ([`order.txt`](order.txt), [`starts.txt`](starts.txt)). A trial without a crash went before them, on its first try.

| Over the 50 rounds | After the first crash, on a drawn processor | After the second, on processor 0 |
|---|---|---|
| The connection that asks was silent | 7.9 to 14.7 s, in the middle 14.4 | 3.6 to 3.7 s, in the middle 3.7 |
| The connection that listens was silent | 7.8 to 8.4 s, in the middle 7.9 | 2.4 to 3.3 s, in the middle 2.5 |
| First yes of `raise status` | 20.4 to 25.2 s | 14.8 to 16.1 s |
| Memory of the server that stays away until the next start, at most | 548.5 MiB | 612.5 MiB |

**What these 50 rounds do not show:**

- **Nothing on the repair for a stuck interrupt.** None was left in any of the 100 crashes. The plan had expected about 3, and it says that with none the series shows nothing on it. In each of the 50 second crashes one interrupt of the dead Linux did reach the next one ("No irq handler for"). Linux ends one by itself, and for the stuck kind [two have to wait](../rented-11/README.md#the-crash-with-the-stuck-interrupt).
- **Nothing on many machines at once,** on other kinds of crash or on another kind of server. Two machines ran, and each crash was ordered in the same way. [`rented-12`](../rented-12/README.md) has five other ways on the second server.
- **15 of the 16 processors run from the first crash on.** The one on which the server had started stays out until its next start.

**After the series I counted everything once more** on another computer, from the raw files. All counters gave the same files, byte for byte, in 50 of 50. Then I searched the kernel's logs after all 100 crashes for words like "error", "fail" and "timeout" ([`counted-again.txt`](counted-again.txt)). There is no error of a drive, of the network card, of the memory or of a file system. Four things are there, or in the files beside them, that the page has to name:

- **One of the server's USB controllers is away after the first crash,** in 50 of 50 rounds. It is the one that the second Linux waits for (below), and it has no driver then. After the second crash it had its driver again and worked, in 50 of 50, with no usual start between ([`round-1/after-devices.txt`](round-1/after-devices.txt) and the kernel's log beside it). By that log `raise-first` had taken it off the bus and reset it in between, about 9 seconds after the first crash. That may be what brings it back. I read that, and it is not shown.
  **Corrected on 30 December 2026, 17:34 UTC:** until then this page said here and at its top that the controller is lost "until the next usual start". That was wrong. No number of this page changes by it.
- **One processor did not wake at the first call** ("Device or resource busy"), after 31 of the 100 crashes. When the round looked some seconds later, it ran in all of them. On the second server that line is in none of 69 logs, and I do not know why it is here.
- **In 5 rounds the load's first try for its connection was refused** (14, 18, 31, 32 and 39, `load/said.txt`). That was before the crash: its machine did not listen yet. The program tries again only as long as it never had a connection, and from then on it was one connection to the end, as in the other 45.
- **journald loses its last lines.** After each crash it says that its own file was "corrupted or uncleanly shut down" and begins a new one.

**No login with another key** stands in the server's journal in any round. In 47 rounds that journal was whole. In rounds 8, 28 and 40 a crash had taken some of its lines, so there it is not known ([`round-8/logins.txt`](round-8/logins.txt)).

### Why the first silence is longer here

**After the first crash of each round the second Linux waits 5 seconds for a USB controller that does not answer any more.** Its own log says so in 50 of 50 rounds, here in round 1 ([`round-1/after-kernel.txt.xz`](round-1/after-kernel.txt.xz)):

```
[    0.243831] pci 0000:07:00.3: enabling device (0000 -> 0002)
[    5.572294] pci 0000:07:00.3: xHCI HW not ready after 5 sec (HC bug?) status = 0xffffffff
```

- **Nothing else goes on in that time.** In round 1 the network was there after 7.9 seconds, and both machines went on right after it. After the second crash of the same round it was 2.4 seconds. The line is in none of the 50 logs of a second crash.
- **The connection that asks is silent for longer still,** because of TCP: when no answer comes, the server that asks waits about twice as long before each new try. The machines were back after 8 seconds, and mostly the next try came only after 14. In 4 of 50 rounds one came just in time, and then it was 8.
- **On the second server it did not happen.** The line is in none of the 69 logs of its comebacks that are published here. In one of them the kernel says how long the same look at that controller took there: 16 ms.
- **I have not tried to repair it.** The second Linux could be told to leave that controller alone. That is a change of the build, and none is made for this plan.

### Each round

`table.py` makes this table out of the files. A silence has two values: of the connection that asks, and of the one that listens.

| Round | Processors | Word | Crash 1: the one that asks was silent, the one that listens | Crash 2 | First yes of `raise status` after each | Waited for a USB controller | An interrupt was left | The journal of the logins |
|---|---|---|---|---|---|---|---|---|
| 1 | 3, 0 | HELD | 14.4 and 8.0 s | 3.7 and 2.5 s | 24.0 s and 15.0 s | crash 1 | no | whole |
| 2 | 15, 0 | HELD | 14.6 and 8.0 s | 3.6 and 2.5 s | 24.0 s and 14.9 s | crash 1 | no | whole |
| 3 | 15, 0 | HELD | 14.4 and 7.9 s | 3.6 and 2.5 s | 24.0 s and 14.9 s | crash 1 | no | whole |
| 4 | 10, 0 | HELD | 14.4 and 7.8 s | 3.6 and 2.4 s | 23.8 s and 14.9 s | crash 1 | no | whole |
| 5 | 8, 0 | HELD | 14.2 and 7.9 s | 3.7 and 2.6 s | 23.8 s and 15.0 s | crash 1 | no | whole |
| 6 | 12, 0 | HELD | 14.3 and 7.9 s | 3.6 and 2.4 s | 23.9 s and 14.9 s | crash 1 | no | whole |
| 7 | 8, 0 | HELD | 14.2 and 7.9 s | 3.6 and 2.5 s | 24.5 s and 14.9 s | crash 1 | no | whole |
| 8 | 12, 0 | HELD | 14.6 and 7.8 s | 3.6 and 2.4 s | 25.2 s and 14.8 s | crash 1 | no | not known |
| 9 | 4, 0 | HELD | 14.4 and 7.8 s | 3.7 and 2.4 s | 23.8 s and 15.0 s | crash 1 | no | whole |
| 10 | 1, 0 | HELD | 14.3 and 8.0 s | 3.6 and 2.5 s | 23.6 s and 15.0 s | crash 1 | no | whole |
| 11 | 5, 0 | HELD | 14.2 and 8.0 s | 3.6 and 2.5 s | 23.9 s and 15.0 s | crash 1 | no | whole |
| 12 | 4, 0 | HELD | 14.4 and 7.9 s | 3.6 and 2.4 s | 24.4 s and 15.0 s | crash 1 | no | whole |
| 13 | 9, 0 | HELD | 14.5 and 7.8 s | 3.7 and 2.5 s | 23.9 s and 15.0 s | crash 1 | no | whole |
| 14 | 13, 0 | HELD | 8.2 and 8.1 s | 3.7 and 2.6 s | 20.7 s and 15.9 s | crash 1 | no | whole |
| 15 | 2, 0 | HELD | 14.5 and 7.9 s | 3.6 and 2.5 s | 23.9 s and 14.9 s | crash 1 | no | whole |
| 16 | 10, 0 | HELD | 14.6 and 7.9 s | 3.6 and 3.3 s | 24.2 s and 15.8 s | crash 1 | no | whole |
| 17 | 2, 0 | HELD | 14.5 and 7.8 s | 3.7 and 3.2 s | 24.6 s and 16.1 s | crash 1 | no | whole |
| 18 | 6, 0 | HELD | 7.9 and 7.9 s | 3.7 and 2.4 s | 20.9 s and 14.9 s | crash 1 | no | whole |
| 19 | 11, 0 | HELD | 14.3 and 7.9 s | 3.6 and 2.4 s | 23.8 s and 14.9 s | crash 1 | no | whole |
| 20 | 7, 0 | HELD | 14.6 and 7.9 s | 3.7 and 2.5 s | 24.1 s and 14.8 s | crash 1 | no | whole |
| 21 | 5, 0 | HELD | 14.6 and 8.0 s | 3.6 and 2.5 s | 24.0 s and 14.8 s | crash 1 | no | whole |
| 22 | 14, 0 | HELD | 14.6 and 7.8 s | 3.7 and 2.4 s | 24.0 s and 14.9 s | crash 1 | no | whole |
| 23 | 14, 0 | HELD | 14.6 and 7.9 s | 3.6 and 2.6 s | 24.1 s and 15.0 s | crash 1 | no | whole |
| 24 | 2, 0 | HELD | 14.3 and 7.9 s | 3.7 and 2.4 s | 23.9 s and 14.9 s | crash 1 | no | whole |
| 25 | 1, 0 | HELD | 14.5 and 7.8 s | 3.7 and 2.4 s | 23.8 s and 15.0 s | crash 1 | no | whole |
| 26 | 9, 0 | HELD | 14.7 and 7.9 s | 3.7 and 2.6 s | 24.1 s and 15.8 s | crash 1 | no | whole |
| 27 | 7, 0 | HELD | 14.2 and 7.9 s | 3.7 and 2.8 s | 23.7 s and 16.0 s | crash 1 | no | whole |
| 28 | 15, 0 | HELD | 14.7 and 7.8 s | 3.7 and 2.5 s | 24.8 s and 14.8 s | crash 1 | no | not known |
| 29 | 12, 0 | HELD | 14.7 and 8.4 s | 3.7 and 2.5 s | 24.8 s and 15.0 s | crash 1 | no | whole |
| 30 | 1, 0 | HELD | 8.0 and 8.0 s | 3.7 and 2.5 s | 20.5 s and 14.9 s | crash 1 | no | whole |
| 31 | 4, 0 | HELD | 14.3 and 7.9 s | 3.7 and 2.6 s | 23.8 s and 15.0 s | crash 1 | no | whole |
| 32 | 2, 0 | HELD | 14.4 and 7.9 s | 3.6 and 2.6 s | 24.2 s and 15.0 s | crash 1 | no | whole |
| 33 | 6, 0 | HELD | 14.5 and 7.8 s | 3.6 and 2.5 s | 24.0 s and 14.9 s | crash 1 | no | whole |
| 34 | 15, 0 | HELD | 14.4 and 8.0 s | 3.7 and 2.4 s | 23.8 s and 14.8 s | crash 1 | no | whole |
| 35 | 3, 0 | HELD | 14.4 and 8.0 s | 3.7 and 2.5 s | 24.0 s and 15.0 s | crash 1 | no | whole |
| 36 | 11, 0 | HELD | 14.5 and 7.8 s | 3.7 and 2.4 s | 24.0 s and 14.9 s | crash 1 | no | whole |
| 37 | 5, 0 | HELD | 14.3 and 8.0 s | 3.7 and 2.4 s | 24.7 s and 14.9 s | crash 1 | no | whole |
| 38 | 6, 0 | HELD | 14.7 and 7.9 s | 3.6 and 2.5 s | 24.2 s and 15.8 s | crash 1 | no | whole |
| 39 | 13, 0 | HELD | 14.3 and 7.9 s | 3.6 and 2.5 s | 23.9 s and 14.9 s | crash 1 | no | whole |
| 40 | 5, 0 | HELD | 14.5 and 7.9 s | 3.6 and 2.6 s | 24.9 s and 16.0 s | crash 1 | no | not known |
| 41 | 9, 0 | HELD | 14.2 and 7.9 s | 3.7 and 2.5 s | 23.7 s and 14.9 s | crash 1 | no | whole |
| 42 | 8, 0 | HELD | 14.5 and 7.8 s | 3.7 and 2.5 s | 24.0 s and 15.0 s | crash 1 | no | whole |
| 43 | 2, 0 | HELD | 14.6 and 8.0 s | 3.6 and 2.5 s | 23.8 s and 14.9 s | crash 1 | no | whole |
| 44 | 4, 0 | HELD | 14.4 and 7.9 s | 3.6 and 3.2 s | 23.9 s and 15.8 s | crash 1 | no | whole |
| 45 | 14, 0 | HELD | 14.3 and 7.8 s | 3.6 and 2.5 s | 23.8 s and 14.8 s | crash 1 | no | whole |
| 46 | 11, 0 | HELD | 14.5 and 7.9 s | 3.7 and 2.5 s | 24.0 s and 14.8 s | crash 1 | no | whole |
| 47 | 11, 0 | HELD | 8.0 and 7.9 s | 3.6 and 2.5 s | 20.4 s and 15.0 s | crash 1 | no | whole |
| 48 | 7, 0 | HELD | 14.4 and 7.9 s | 3.7 and 3.2 s | 24.0 s and 15.9 s | crash 1 | no | whole |
| 49 | 15, 0 | HELD | 14.3 and 8.0 s | 3.7 and 2.6 s | 23.7 s and 15.8 s | crash 1 | no | whole |
| 50 | 13, 0 | HELD | 14.2 and 7.9 s | 3.7 and 2.5 s | 23.8 s and 14.8 s | crash 1 | no | whole |

## Part 4: the same crash, with and without the keeping

**Three of three rounds came as said: the machine that is kept went on, and the one that is not kept started anew from its disk.**

My build can run a machine that it does not keep beside one that it keeps. So two machines with the same Postgres ran on this server, and the server crashed once under both. In each, one connection had a transaction open with a row in it, and another one wrote number after number and waited until each was confirmed.

| Round | Crash on processor | The machine that is kept | The one that is not kept | The round |
|---|---|---|---|---|
| before them | none | went on | went on | nothing was crashed, both went on |
| 1 | 3 | went on: silent for 14.4 s, 300 numbers confirmed | started anew: a new connection after 29.5 s, 178 numbers confirmed | both as said |
| 2 | 15 | went on: silent for 14.3 s, 303 numbers confirmed | started anew: a new connection after 29.4 s, 179 numbers confirmed | both as said |
| 3 | 15 | went on: silent for 14.4 s, 302 numbers confirmed | started anew: a new connection after 29.4 s, 178 numbers confirmed | both as said |

- **With the keeping,** the open transaction was committed after the crash, on the same connection and by the same process of Postgres, and its row is there. A client felt 14.3 to 14.4 seconds of silence and nothing else.
- **Without it,** both connections ended, Postgres had a later start, and the row of the open transaction is gone. It was never committed, so that is right. A new connection had its answer 29.4 to 29.5 seconds after the order to crash.
- **No confirmed number is missing in either.** What the keeping saves here is the running program with its connections and its open work, and not data that was already confirmed.
- **Postgres's own checks find nothing** in either machine of any round: `pg_amcheck` looked at every table and index, and `pg_basebackup` read the checksum of every page.
- **It is not in the 50 rounds,** because one of the two machines is of a kind that no counted crash was played with.

## What differs between the plan and what was done

- **Programs were changed after the plan was public,** before part 3 and part 4 began and after part 2 had. Three outside readings had named gaps. [`changes.txt`](changes.txt) has each change with its reason and the sums before and after, and [`tests-changed.txt`](tests-changed.txt) has what the tests say of them. The three counters, the repaired one, `word.sh`, the judge in `beside.py` and the words are the ones of the plan.
- **One try of the measuring programs was made before the first measurement,** at 04:41 UTC and on the start of the server before it: one turn, 42 rows, of six machines that were made for it and taken away again. It was to see that the programs run. Its numbers are not counted and were not used for anything.
- **One practice round of the changed `pair.sh`** was played on a virtual server inside the server that asks, between part 2 and the trial. It is not counted, and `practice.txt` stays as it was when the plan became public. It was at 07:41 UTC on 30 December, and it was held.
- **Part 2 has no price,** because one of its three measurements broke off (above). [`rented-14`](../rented-14/before.md) measures it once more, under its own plan.
- **`bench.py` measures "farther from 1" by the ratio.** The plan can also be read as the difference. Both readings give the same words here.
- **Ubuntu's own updates are off** since 30 December, 04:40:26 UTC (above, part 1).
- **[`counted.py`](counted.py) had made the repaired counter decide too,** against [the plan](before.md#the-third-counter-and-a-repaired-one-beside-it), which says that it is printed beside the third one and decides nothing. I wrote that program after the series, for the numbers of other pages. **Changed on 30 December 2026, 20:14 UTC:** it prints what the repaired one says for every round, and only the three counters decide. No number changed by it, because both said "HELD through 2" in all 50 rounds.
- **A round takes longer here than the plan reckoned,** because a usual restart takes about four and a half minutes. From one round to the next it was 8.9 minutes in the middle, and the plan had reckoned with 6.3 to 7.6. The 50 rounds still ended long before the last moment that the plan names.

## Files

| Where | What |
|---|---|
| [`before.md`](before.md), [`what.txt`](what.txt), [`changes.txt`](changes.txt) | the plan, the sums of the build and of all programs, and what was changed after the plan was public |
| [`server.txt`](server.txt) | the server as it was delivered |
| [`install/`](install/) | part 1: every command and what the terminal showed |
| [`price/`](price/), [`pgbench/`](pgbench/) | part 2: the rows of the two measurements that are whole (packed with `xz`), and every run of `pgbench` |
| [`starts.txt`](starts.txt), [`order.txt`](order.txt) | every start of a part, and the draw of the processors |
| `round-1/` to `round-50/`, [`series.txt`](series.txt) | part 3: each round, and the ledger with the time of each begin and each word |
| [`table.py`](table.py), [`counted-again.txt`](counted-again.txt) | make the table above out of the rounds; what the recount and the look through the logs gave |
| [`counted.py`](counted.py), [`counted.txt`](counted.txt) | the numbers of this page that other pages name, made once more out of the files |
| `try-1/` | the trial before the 50 rounds |
| `both-dry/`, `both-1/` to `both-3/` | part 4 |

Addresses, keys, ids and the provider's name are left out, with a word in brackets in their place.
