# Ten crashes of one server with no restart in between

One virtual server with one small virtax machine crashed 10 times in a row, and the machine ran on each time with the same two
connections open. It is not a real server, the panics were ordered, and it is one start of one server: that shows that it can be
done, and not how often it goes wrong.

The Linux of the server panicked, our second Linux ran the machine on, took over the memory of the dead one and loaded the next
second Linux. Then that one panicked, and so on. The server was not restarted, and the machine was not moved.

**All 10 rounds held, and after each of them the server was whole again and protected.** Whole means here: at most 768 MiB of its
memory stay away, each piece with a name, and at most one processor is missing. The machine's Linux and its program started once.
Both connections stayed open and were never opened again. None of their 16,481 lines is missing, and none came twice. No page of
the 80 MiB that the machine looks at was wrong, in 117 looks. It took 4.9 to 7.8 s from a panic until the server called itself
protected against the next one.

After the first crash that is not on the processor with which the server had started, one processor is missing until the next
restart: here from crash 3 on, 3 of 4 are left. A Linux that woke on another processor cannot start that one again. The memory
comes back but for 352 of 6,399 MiB after the first crash and 256 after each later one, and the table below says why.

This is build 7a78a00dbe7d4a6004e0444825434afce309d002, and the ten are a result of that build. A later build that has other work
of ours in it plays a shorter series of its own before it is handed out, and this page names both.

[`orders.txt`](orders.txt) is the plan: the number, the seed, each crash's time and processor, what counts as held, and what ends
the series. Its first text was public at 11:32:59 UTC on 26 December 2026 and the changed one at 13:06:56, both before the
control. It says at its end what was changed and why. The first panic of the ten came at 13:29:04 and the last at 13:37:43. All that
was planned was played, nothing was played again, and the programs were not changed in between.

## The crashes

Before the first crash the server had 6,399 MiB, the place of the second Linux with it, and 4 processors.

| crash | at, UTC | processor | asks: silence, ms | listens: silence, ms | protected again after, s | processors | stays away, MiB | whole |
|---|---|---|---|---|---|---|---|---|
| 1 | 13:29:04 | 0 of 4 | 1,719 | 1,132 | 7.8 | 4 | 352 | yes |
| 2 | 13:29:58 | 0 of 4 | 1,728 | 1,206 | 6.3 | 4 | 256 | yes |
| 3 | 13:30:58 | 3 of 4 | 1,754 | 1,053 | 5.7 | 3 | 256 | yes |
| 4 | 13:31:59 | 0 of 3 | 1,716 | 1,118 | 5.6 | 3 | 256 | yes |
| 5 | 13:33:09 | 1 of 3 | 1,773 | 1,138 | 5.1 | 3 | 256 | yes |
| 6 | 13:33:58 | 0 of 3 | 1,164 | 1,168 | 5.2 | 3 | 256 | yes |
| 7 | 13:34:43 | 0 of 3 | 1,723 | 1,131 | 5.0 | 3 | 256 | yes |
| 8 | 13:35:42 | 0 of 3 | 1,699 | 1,118 | 4.9 | 3 | 256 | yes |
| 9 | 13:36:49 | 0 of 3 | 1,729 | 1,132 | 5.1 | 3 | 256 | yes |
| 10 | 13:37:43 | 1 of 3 | 1,749 | 1,084 | 5.0 | 3 | 256 | yes |

| From the panic, in ms | least | middle | most |
|---|---|---|---|
| to an answer of the machine | 1,150 | 1,725 | 1,789 |
| to a server that calls itself protected again | 4,938 | 5,159 | 7,769 |
| to a server that the cluster has again, with the machine on it | 5,307 | 5,537 | 8,158 |

| What stays away after the last crash | MiB |
|---|---|
| this Linux woke in a part of it | 143 |
| Reserved is in it | 112 |

A crash came at most 0.0 s after its time. The load of the computer was 0.4 to 1.6.

## Three programs counted

The connection that asks sends a number, gets a line, and sends the next one 50 ms later. The one that listens says nothing and
gets a line every 100 ms. How long each was without a line at the 10 panics, in ms, as least, middle and most:

| | asks: lines | asks: silence | listens: lines | listens: silence | says |
|---|---|---|---|---|---|
| the loop that played the rounds | 10,870 | 1,164, 1,726, 1,773 | 5,611 | 1,053, 1,132, 1,206 | held |
| the second counter, from the raw files alone | 10,870 | 1,164, 1,725, 1,773 | 5,611 | 1,053, 1,131, 1,206 | held |
| the third counter, written without sight of the other two | 10,870 | 1,164, 1,725, 1,773 | 5,611 | 1,053, 1,131, 1,206 | held through 10 |

The loop writes down whole milliseconds, so its middle of ten can be one higher. The third counter was finished and public before
the hundred crashes (`results/hundred`), on the branch `wip/hundred-third-count`. [`third-count.txt`](ten/third-count.txt.xz) is
all that it said.

What a second panic costs before the server calls itself protected again is on [a page of its own](second-panic/README.md).

## What came before the series

On the same computer and with the same build, each on a server started anew, and as the plan says:

| | Crashes | asks: lines, silence | listens: lines, silence | What came |
|---|---|---|---|---|
| [`control`](control), 13:22 | 2 | 2,062 lines; 1,704 ms | 1,060 lines; 1,199 ms | the first held; before the second the next second Linux was taken out, the machine started anew, and both connections were lost |
| [`trial`](trial), 13:25 | 2 | 2,397 lines; 1,723 and 1,171 ms | 1,232 lines; 1,217 and 1,176 ms | held, and whole after both |

At 13:19 the control was played once as an exercise, with an older build (24c403a05e), to see that the test itself works. It came
the same way and counts for nothing. What the test collected from the server after the loss in the control is not here.

Before the plan had its last form, on the same day, each on a server started anew:

| Began | Build | Crashes | What came |
|---|---|---|---|
| 08:54 | d0771c02c5 | 1 of 2 | BROKE: the machine and both connections held, but the server was not protected again within 240 s. A fault of ours, repaired |
| 09:13 | 5a1ca70aea | 2 | held; the test said no, because it had counted each panic twice. Repaired |
| 11:12 | 24c403a05e | 2 | held, and whole after both |
| 11:15 | 24c403a05e | 5 | held, and whole after all five |
| 12:58 | the build of the ten | 2 | held, and whole after both: 480 MiB away after the first crash, 256 after the second |

**The plan was changed once.** Its first text named the build 24c403a05e. Then a round of another test with three Linuxes in a
row, on a virtual server with an IOMMU, ended without a place for the next second Linux, and we found a fault of ours in that: a
block of memory stayed away that did not have to. None of the rounds of the plan had been played, so we repaired it and named the
new build. Both texts are in the history of [`orders.txt`](orders.txt).

The folder [`uefi`](uefi) is no part of the series. It is one round of another test with a build of the same source, on a server
with UEFI, and has its own page. So have the trials on servers of another size in [`shapes`](shapes): 32 GiB, 66 GiB with eight crashes
in a row, and one without a machine. <!-- not a result: that page says what they are -->

In that one round the server hung when it was restarted afterwards. That hang was not traced. The rounds that we played because of it,
and the word that ended such failures on virtual servers, stand in [`restart`](restart). <!-- not a result: that page counts them -->

More pages have rounds that are no part of the series: why the second Linux takes longer after some crashes
([`first-crash`](first-crash)), a second crash in the middle of `raise grow` ([`steps`](steps)), one machine that crashes its server
again and again ([`guilty`](guilty)), and a server three minutes after a crash ([`after`](after)).
Four small servers with two crashes in a row are in [`size`](size): those with 8,960 and 8,448 MiB were protected again after
each, one with 7,680 MiB was not until its restart, and another one with 7,680 MiB and a newer build was protected again after
each. <!-- not a result: that page says what they are -->

## What this does not show

- The server is virtual. It has no card that has to be reset, no IOMMU at work, and less memory than a real one.
- 10 crashes under one start of one server are one series. By the rule 1 - 0.05^(1/10), ten that held
  leave room for up to 26 failures in 100 such crashes.
- The crashes are alike: one small machine, two connections, a panic by `sysrq`, and at least 45 s between two of them. A crash that
  comes before the server calls itself protected again takes the machine with it, as the control shows.
- The waits are shown and not promised.

## Count it again

    python3 tests/hundred/count.py results/again/ten
    python3 tests/chain/row_page.py results/again/ten

The first gives [`second-count.txt`](ten/second-count.txt), the second the tables above. `tests/rounds/test_chain_played.py` does
both, holds each crash against the plan, and looks in the record of each Linux for the name of the one that died before it.

Taken out of the three consoles: the hash of a key that Ubuntu's kernel makes for itself, `(hash)`, and one word, the name of an
application in Ubuntu's own list of AppArmor profiles, `(name)`, because our checks of what goes into this repository refuse both.

| In [`ten`](ten) | What it is |
|---|---|
| `asks.txt.xz`, `listens.txt.xz` | each line that came, with the caller's clock before and after |
| `asks.pcap.xz`, `listens.pcap.xz` | the heads of the packets of each connection |
| `numbers.txt.gz` | the machine's own file: each line, written there before it was sent |
| `console-A.txt` | what the server said, with its panics |
| `panics.txt` | when each panic was, between two readings of the caller's clock |
| `rounds.jsonl`, `rounds.txt` | each crash and the time of each step after it |
| `looks/` | what each Linux of the row had: its memory by address, its processors, and what stays away and why |
| `whole.txt` | those looks counted |
| `own-count.txt`, `second-count.txt`, `third-count.txt.xz` | what the three programs said |
| `../room.txt.xz` | the memory and the room on both drives of the computer under it, once a second |
| `facts.txt` | the numbers that other pages name, from `row_page.py` with the word `facts` |
| `meta.json` | the programs on the server by their SHA-256, the seed, and the two connections |
