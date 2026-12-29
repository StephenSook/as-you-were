# virtax's own tests through five crashes of the server

One virtax machine ran virtax's own tests while the Linux of the server under it panicked five times, with no restart in between. I played
that twice, each time with a run with no panic to hold it against.

**The first pair is by [its plan](plan.txt) "not the same".** With no panic 4,702 of the 4,703 passed. One test failed there, and
[below](#the-test-that-failed-with-no-panic) is which one and why it can fail by itself.

**The second pair is by [its plan](plan-2.txt) "the same".** All 4,703 passed with five panics, and all 4,703 with none. It is a second try at
the comparison: I would not have made it if the first had come out as I hoped. Its plan says that and allows no third.

In both runs with panics all 4,703 tests passed. The machine started once in each run, and so did the run in it.

| | first pair: five panics | first pair: none | second pair: five panics | second pair: none |
| --- | ---: | ---: | ---: | ---: |
| tests that passed, of 4,703 | 4,703 | 4,702 | 4,703 | 4,703 |
| tests that failed | 0 | 1 | 0 | 0 |
| virtax's test programs that ended with 0, of 243 | 243 | 242 | 243 | 243 |
| starts of the machine, and starts of the run in it | 1 and 1 | 1 and 1 | 1 and 1 | 1 and 1 |
| panics of the server | 5 | 0 | 5 | 0 |
| time from the first program to the end of the last | 43 min 44 s | 37 min 42 s | 40 min 33 s | 36 min 33 s |

The server is a virtual one, the panics were ordered, and these are two runs of each kind: that shows that it can be done, and not how often
it goes wrong. The runs with panics took longer. After the first panic this server had three of its four processors, as it has until it is
restarted.

[The first plan](plan.txt) was public at 11:57:24 UTC on 28 December 2026 and [the second](plan-2.txt) at 15:57:34, and neither has been
changed since. They name what counts, and all that they name was played once, none of it again: on 28 December the run with panics from
13:30:42, the one without from 14:16:46 and the control from 14:55:07, and on 29 December the run with panics from 06:35:16 and the one
without from 07:16:25. The tests, their list and the programs are the same in both pairs. Each run made a machine of its own, from the same
disk image and with the same settings. The build under the machine is 16489dd1d84f, the one that I may hand in.

**What the tests are.** virtax v0.1.19 as its makers published it, built with the commands of their own `./check`. I changed nothing in it.
The 4,703 tests in [`tests.tsv`](tests.tsv) are 4,677 of the 5,270 test functions in their source. virtax itself marks 569 of the others as
ignored, most because they need KVM, a module of the kernel or root. Eight more are left off the list and stand in
[`left-out.tsv`](left-out.tsv): seven failed in practice before any panic, by limits of time of their own, and one needs a setting that the
machine's Linux does not have. The other 16 were not built, and the plan says why.

**What a panic is here.** `echo c > /proc/sysrq-trigger`, which ends in `Kernel panic - not syncing: sysrq triggered crash`. A second Linux
that waits in the same server wakes up and runs the machine on, with its memory and its open connections. Then it takes over the memory of
the dead one and gets a next second Linux ready. The server was not restarted in between, and the machine was not moved.

## The panics

The first pair, 28 December:

| panic | at, UTC | on processor | the test program that it met | tests over by then | asks: silence, ms | listens: silence, ms | next test over after, s | protected again after, s |
| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 13:36:15 | 1 of 4 | `virtax-cluster example order` | 1,762 | 3,412 | 3,437 | 221.5 | 10.3 |
| 2 | 13:40:48 | 0 of 3 | `virtax-cluster example order` | 1,763 | 1,847 | 2,090 | 150.8 | 8.4 |
| 3 | 13:46:31 | 0 of 3 | `virtax-cluster test seventh_rules` | 1,814 | 1,654 | 1,721 | 2.4 | 6.5 |
| 4 | 13:50:31 | 1 of 3 | `virtax-control test own_names` | 2,096 | 1,705 | 1,073 | 9.1 | 4.9 |
| 5 | 13:56:33 | 1 of 3 | `virtax-storage test engine` | 3,351 | 1,762 | 1,243 | 2.2 | 7.0 |

The second pair, 29 December:

| panic | at, UTC | on processor | the test program that it met | tests over by then | asks: silence, ms | listens: silence, ms | next test over after, s | protected again after, s |
| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 06:40:53 | 3 of 4 | `virtax-cluster example order` | 1,762 | 3,517 | 3,470 | 144.2 | 11.1 |
| 2 | 06:47:02 | 0 of 3 | `virtax-cluster test same_state` | 1,807 | 1,793 | 1,379 | 10.7 | 6.1 |
| 3 | 06:53:45 | 1 of 3 | `virtax-images lib virtax_images` | 2,381 | 1,495 | 1,547 | 1.5 | 6.3 |
| 4 | 06:59:58 | 2 of 3 | `virtax-storage test engine` | 3,388 | 1,731 | 1,368 | 11.6 | 5.5 |
| 5 | 07:06:31 | 1 of 3 | `virtax-storage test engine` | 3,581 | 1,318 | 1,344 | 31.5 | 5.8 |

"Tests over by then" counts each test once. `judge.py` and `page.py` say 3,582 at the last panic, because one test of virtax starts its own
program once more, and that one writes the same name and "ok". The two were fixed before the runs, so I left them as they are and wrote
[`once.py`](../../tests/virtax-suite/once.py) after the runs, which counts it once. No other number in the two tables changes by that, and
neither does a verdict.

The caller that asks sends a number, gets a line back, and sends the next number 50 ms after that. The one that listens gets a line about
every 100 ms. Each has one connection from before the first panic of a run to its end. None of their lines is missing and none came twice:
45,614 and 24,284 in the first run with panics, 43,400 and 22,780 in the second. In 526 and 488 looks the machine found no wrong page in the
80 MiB of its memory that it looks at. `tests/hundred/count.py` says HELD for all four runs.

The longest silence was 3.4 s in the first and 3.5 s in the second. A test with a shorter limit than that can fail because a panic fell into
it. In these runs none did.

## The test that failed with no panic

`a_follower_that_stops_answering_while_the_leader_waits_is_brought_up_to_date_once_back` of virtax's cluster, in the run with no panic of
the first pair, at 14:26:45 UTC. It said "the leader counted how far behind the node was", and an earlier line says "shown as not following
true, at most 0 entries behind" ([`tests/answering.rs`](https://github.com/boxd-sh/virtax/blob/v0.1.19/cluster/tests/answering.rs#L438),
lines 503 to 509 and 528).

The test cuts a node off and looks every 20 ms how far it is behind. It stops looking when the leader has said that the node does not
follow. When the leader has said that before the first look, or when each look comes too early, the test has seen no number but 0, and
fails. So it can fail with no crash anywhere. That is what I read in its source, and I did not make it happen a second time. It had passed
in eight earlier runs, five with no crash and three with five panics. Seven of these were practice.

By the plan no test is taken off the list for this, and no run is played again. The test stayed on the list of the second pair, and passed
in both of its runs.

## Who picked the moments, and what else the computer did

**No person picked the moments.** They come from two rounds of the public beacon drand that the plans name: 35220412, due at 13:30:00 UTC on
28 December, and 35239612, due at 05:30:00 UTC on 29 December. Each was due after its plan was public and before its first run began.
`python3 tests/virtax-suite/seed.py round 35220412` asks two of drand's servers for the signature and prints the seed.
[`seed.txt`](seed.txt) and [`seed-2.txt`](seed-2.txt) have both. `python3 tests/virtax-suite/seed.py moments 290109136 5 240 420 4` prints
the moments of the first run with panics, and the same with 917103608 those of the second.

**What else ran on that computer in the first pair.** The run with panics: the crashes of 24 hours in a row beside it all along, on another
virtual server, and until 13:49:40 a check of another branch, which had begun before. The run without: the same crashes of 24 hours, a check
of pages from 14:25:01 to 14:28:20, a search through the whole history of this repository from 14:25:26 to 14:29:59, and another check of
pages from about 14:31 to 14:35. The script that gives out the turns keeps such work on the other eight of the sixteen processors, but not
off the drive. The checks were an oversight of mine. The load of the computer was 10.5 when the test failed, and 5.4 two minutes before.
Whether the one has to do with the other I do not know.

**And in the second pair.** The 24 hours were over, and the second plan says that nothing else is started before both runs have ended. I did
not keep to that. The computer was all along also the one that asks in another series, `results/rented-12`, whose plan was public before it:
its programs send questions to a machine on a real server and count the answers. And from 06:45:48 to 06:48:13, over the second panic, a
check of pages ran, by an oversight of mine again. Another virtual server, which has no part in this, took about 4 % of a processor. I wrote
down the load of the computer every 30 s: the time, and the load of the last 1, 5 and 15 minutes ([`load-2.txt`](load-2.txt)). The highest
load of one minute among these samples was 4.97 in the run with panics and 4.14 in the one without.

## The control

It belongs to the first plan and was not played again for the second. One panic at 14:57:24 UTC on 28 December, with my second Linux taken
out right before it, so that the server restarts as it does with virtax alone. **The machine and its tests were lost,** as the plan wanted
it: both connections broke off, the machine started a second time, and of the tests only 1,193 had come to their end. So this test can tell
the one from the other. `run.txt.xz` in [`control`](control) has both starts of the machine, and `tests/hundred/count.py` says LOST.

## See for yourself

What virtax's test programs printed as their sums, run against run, without a program of mine:

    cd results/virtax-suite
    for run in crashes plain crashes-2 plain-2; do xz -dc $run/viewed.txt.xz | grep -a 'test result:' | sed 's/.*test result:/test result:/; s/; finished in.*//' > /tmp/$run; done
    diff /tmp/crashes /tmp/plain
    diff /tmp/crashes-2 /tmp/plain-2

The first `diff` prints the one line that differs, that of the program with the failed test: 7 passed with panics, and 6 passed and 1 failed
without. The second prints nothing.

Test by test, with every condition that the plans set for "the same", from the root of the repository. `judge.py` says NOT THE SAME for the
first pair and SAME for the second. `count.py` says HELD for the machine and for both connections, in each of the four runs. The last command
prints the table of the second pair:

    python3 tests/virtax-suite/judge.py results/virtax-suite/plain results/virtax-suite/crashes --tests results/virtax-suite/tests.tsv --crashes 5
    python3 tests/virtax-suite/judge.py results/virtax-suite/plain-2 results/virtax-suite/crashes-2 --tests results/virtax-suite/tests.tsv --crashes 5
    for run in crashes plain crashes-2 plain-2; do echo $run; python3 tests/hundred/count.py results/virtax-suite/$run | grep -E '^(HELD|LOST)'; done
    python3 tests/virtax-suite/once.py results/virtax-suite/crashes-2

`tests/rounds/test_virtax_suite.py` does all of that, plants a fault for each condition of `judge.py`, and holds both plans and the programs
against their sums from before the runs.

## What this does not show

- How often it goes well. Five panics under one start of a server are one run, and there are two such runs.
- A real server. This one is virtual, and it has no card that has to be reset.
- A machine exactly as virtax starts it. [The plan](plan.txt) lists four changes, such as Rust and other programs that the tests call. The
  runs without a panic had the same four.
- Anything about my own changes to virtax. The tests are the work that this machine did, and they test virtax as published.

## Files

Taken out of the consoles: the hash of a key that Ubuntu's kernel makes for itself, `(hash)`, and one word, the name of an application
in Ubuntu's own list of AppArmor profiles, `(name)`, because my checks of what goes into this repository refuse both.

| File | What it is |
| --- | --- |
| [`plan.txt`](plan.txt), [`seed.txt`](seed.txt) | What was fixed before the first pair, and its round of the beacon |
| [`plan-2.txt`](plan-2.txt), [`seed-2.txt`](seed-2.txt) | The same for the second pair |
| [`tests.tsv`](tests.tsv), [`left-out.tsv`](left-out.tsv) | The tests, and those that are not among them |
| [`crashes`](crashes), [`plain`](plain), [`control`](control) | The raw files of the first pair and of the control |
| [`crashes-2`](crashes-2), [`plain-2`](plain-2) | The raw files of the second pair |
| [`load-2.txt`](load-2.txt) | The load of the computer during the second pair |
| `viewed.txt.xz` | In each: every line that the tests said, as it came over one connection, with the clock outside and the machine's own |
| `run.txt.xz` | The same lines from the machine's own disk |
| `asks.*`, `listens.*`, `numbers.txt.gz` | The two callers: each line, the heads of the packets, and the machine's own file |
| `console-A.txt`, `panics.txt` | What the server said, and when it panicked |
| `rounds.jsonl`, `looks`, `whole.txt` | Each panic with its times, and what the server had back after it |
| `log.txt`, `meta.json` | What was printed while it ran, and the programs on the server by their SHA-256 |
| [`practice.txt`](practice.txt), [`practice-failed.tsv`](practice-failed.tsv) | The runs before the plan, and why 362 tests failed in the first one with five panics |
| [`programs.tsv`](programs.tsv), [`programs.sha256`](programs.sha256), [`packages.txt`](packages.txt) | The test programs, and what else is on the machine's disk |
