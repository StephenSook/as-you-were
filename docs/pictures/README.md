# Pictures

Made by `python3 tests/pictures/draw.py results/rented-2 --plain results/rented-controls-2`, and not by hand. Each is there as SVG and, for posts, as PNG. `contrast`, `commit`, `how` and `silences` are there a second time for narrow screens: [`contrast-narrow.svg`](contrast-narrow.svg), [`commit-narrow.svg`](commit-narrow.svg), [`how-narrow.svg`](how-narrow.svg) and [`silences-narrow.svg`](silences-narrow.svg). They say the same in shorter small print.

## contrast

![contrast, told in words below](contrast.svg)

The answers of one machine to a caller on another server. With virtax alone they stop at 672 when the server's Linux panics, and the connection is reset. With As You Were they stop at 636 for 1,931 ms, go on with 637 and rise to 1,494. <!-- fact: rented-2-silence-b-1 -->

On the left the caller waited 68,465 ms on the open connection. Then a new connection met another boot ID, so the machine had started again, and the old connection was reset. The judges' words for it are `guest_restarted`, `wrong_word`, `connection_reset`, `disk_lost_writes`, and the plan of the round expected `guest_restarted` before the crash. <!-- not a result: from judged/rounds.jsonl, one crash of virtax alone -->

The new start found its file of numbers empty. That virtax alone loses writes there is its documented design, as [EARLIER-BUILDS.md](../EARLIER-BUILDS.md#on-a-real-server) says.

Each half has the time of its own round, and its panic stands where the console showed it in that round.

From `results/rented-controls-2/d-makers-1/judged/1-panic` and `results/rented-2/b-1/judged/1-panic` (`caller.jsonl`, `guest.jsonl`, `tcp.jsonl`, `events.jsonl`, `meta.json`), with `judged/rounds.jsonl` of both rounds and `again.txt` of both series.

## commit

![commit, told in words below](commit.svg)

Two sessions of psql in which the same is typed while the Linux of the machine's server panics. With virtax v0.1.19 alone COMMIT gets no answer: the connection is lost 7.49 s after the panic, and psql says that it is not connected to a database. With As You Were COMMIT is answered 1.14 s after the panic, and the row is there, with the same transaction, 732, and the same process, 55. <!-- not a result: two sessions, read from their recordings -->

One session of each kind, each on a virtual server of its own. They show what somebody at `psql` sees, and are no measurement: how often a machine went on stands in the tables of [EARLIER-BUILDS.md](../EARLIER-BUILDS.md). A program typed the words, and the key that crashes the server is in [`tests/rounds/psql.sh`](../../tests/rounds/psql.sh). On a real server the connection of virtax alone was lost much later: `contrast` shows it.

From `results/psql-pair/plain` and `results/psql-pair/ours` (`psql.cast`, `console.cast`, asciicast v2: each line has its second), with `about.json`. The console is kept to the end of the panic's line.

## silences

![silences, told in words below](silences.svg)

How long nothing came over each open connection when its server's Linux panicked. With virtax alone 35 lines, 31 of 6,667 to 14,816 ms and 4 of 65,461 to 68,867 ms, each lost. With As You Were 83 lines of 1,253 to 5,554 ms, and each went on. <!-- not a result: counted from the raw files -->

These are the crashes in the tables of [EARLIER-BUILDS.md](../EARLIER-BUILDS.md) and [MORE-TESTS.md](../MORE-TESTS.md) for which one program, the witness of [`tests/rounds`](../../tests/rounds/README.md), wrote down every question and answer. With As You Were a line goes from the last answer before the silence to the next one on the same connection. With virtax alone it ends when the caller's connection broke, or when a new connection met a machine that had started again. That moment comes from how the caller asks, so it is not the time that a start takes.

What is not in it: the three rounds of virtax alone in the left column of the table of virtual servers, because another program with files of another form made them; the six with `psql`, `redis-cli` and `curl`, because no judge wrote down a silence there to hold the raw files against; the hung servers of `results/ways-to-die`, because there the old connection was not asked while the server hung; the four crashes of `results/rented-traps-1` and the one of `results/rented-commit-1`, because there no caller asked all the time; and the six other runs in which three servers with virtax alone crashed ([`docs/CLUSTER-TEST.md`](../CLUSTER-TEST.md)), because the tables of those two pages do not have them. No machine went on in those six. <!-- not a result: which crashes are not in the picture -->

Also not in it, with As You Were:

- The 3 crashes of [`results/rented-3`](../../results/rented-3/README.md) and the 100 of [`results/rented-4`](../../results/rented-4/README.md), with the 100-round build. On the rented server virtax alone was crashed beside the two builds that are drawn here, and not beside the 100-round build. So these crashes would have no line of virtax alone to stand against. The machine went on in 3 of 3 and in 100 of 100, and its caller heard nothing for 1,860 to 3,367 ms and for 1,842 to 3,535 ms. [`hundred-real`](#hundred-real) draws the 100. <!-- fact: rented-3-went-on-metal-de53afe1-de53afe1, rented-4-went-on-after-100, rented-3-silence-e-1, rented-3-silence-e-3, rented-4-silent-after-100 --> The crashes of `results/rented-5`, `results/rented-6` and `results/rented-7`, with later builds, are left out for the same reason.
- 22 judged crashes of `./try` on public computers of GitHub, with my build 9f075e0ac7ff. `./try` writes files of another form, and most of these are only in the public runs. In 21 of 22 the machine and its caller's connection carried on, and 1 of 22 is lost: [`results/github-ours`](../../results/github-ours/README.md) lists them, and has the files of the lost one. In 20 of 21 that carried on I asked that connection only until 8.9 to 18.8 s after the crash, so a loss as late as this one would not have shown there. <!-- fact: ours-public-carried-on, ours-public-lost, ours-public-asked-shorter, ours-public-last-answer-shortest, ours-public-asked-shorter-longest -->
- Rounds in which I planted a fault, took a card away or left a part of mine out, and the machine did not go on: `results/rented-controls-1`, `results/rented-controls-2`, `results/late-monitor`, server 3 of `results/cluster-ours-one-normal`, `results/card-taken-away`.
- Trials with programs that were still being changed. [`results/vx/orders.txt`](../../results/vx/orders.txt) lists them, with those in which a machine did not go on.

The picture does not show how long a silence a connection can stand.

From `results/vx/h-*`, `results/witness-checks`, `results/cluster-ours/*.tar.xz`, `results/three-59704e324/all/*.tar.xz`, `results/cluster-plain-old/*.tar.xz`, `results/one-of-three/ours/*.tar.xz`, `results/three-59704e324/one/*.tar.xz`, `results/one-of-three/plain/*.tar.xz`, and `judged/` in the folders of `results/rented-2`, `results/rented-controls-2`, `results/rented-1`, `results/rented-controls-1` whose kind in `order.txt` is `ours` or `plain`.

## answers

![answers, told in words below](answers.svg)

A chart of the answers that one machine gave to a caller on another server, counted over one open connection. The server's Linux panics, the count still rises to 636, no answer comes for 1,931 ms, and the count goes on with 637 and rises to 1,494. <!-- fact: rented-2-silence-b-1 -->

The line of the panic stands where the server's console showed it, and the machine still answered for a moment after it. The line of the answers gets flatter along the round, before the crash too. One reason is known: the machine reads back its whole file of numbers before each answer ([`tests/rounds/README.md`](../../tests/rounds/README.md)). This round does not show whether the comeback adds to that.

From `results/rented-2/b-1/judged/1-panic` (`caller.jsonl`, `guest.jsonl`, `tcp.jsonl`, `events.jsonl`, `meta.json`), `results/rented-2/b-1/judged/rounds.jsonl` and `results/rented-2/again.txt`.

## console

![console, told in words below](console.svg)

Lines from the serial console of a real server, set as light text on a dark ground, in three parts. The server's Linux says "Kernel panic". A second Linux starts and says that all processors of the dead one stopped. It brings back the drives, the storage server and the network, and then: the machine goes on.

From `results/rented-2/b-1/console.txt`.

## how

![how, told in words below](how.svg)

A drawing in three parts: before, the panic, after. A caller has one connection to the server through all three, with a pause at the panic. The server's Linux runs virtax while a second Linux waits, then it panics and jumps, then the second Linux runs virtax. One band of memory with the machines in it goes through all three.

From [`docs/DESIGN.md`](../DESIGN.md). The program looks for the code of each step before it draws.

## moving

<picture>
<source media="(max-width: 640px)" srcset="moving-narrow.svg">
<img alt="Two panics of a real server's Linux, seen by a caller on another server. With virtax v0.1.19 alone the connection is lost: answer 672 is the last, the caller waits 68,465 ms, and a TCP reset comes later. With As You Were, build 59704e324c85, answer 637 comes 1,931 ms after answer 636, on the same TCP connection. The VM keeps running." src="moving.svg"> <!-- not a result: read from the raw files of the two rounds by tests/pictures/moving.py -->
</picture>

It plays both rounds of [contrast](#contrast) side by side on one clock, wide or [for a narrow screen](moving-narrow.svg). Both are from the same rented server. The dashed line is the panic on the server's console. The grey band is the time in which the caller heard nothing. Both charts have the same scale and begin one second before the picture does.

The large words say what became of the caller's connection. The caller runs on another server, and the silence is the time on its clock between two answers. A few answers still came after the panic's line on the console, so the silence begins a little after the dashed line.

The small number in each chart is the last answer that had come at that moment. A screen can skip answers between two of its pictures. The replay stops after 11 seconds and holds the result for 5 seconds. The left caller waited 68,465 ms in all, and the reset came later. [The still](contrast.svg) shows the round on the right to its last answer. <!-- not a result: the window of the replay, and the wait in the files of the plain round -->

Who has asked their system for less motion sees the result and no movement. The picture printed by itself is that result too, and a printed page shows the moment at which it was printed. The picture has no script and loads nothing.

`python3 tests/pictures/moving.py` draws both sizes from the raw files, and `--check` compares them byte for byte. `python3 tests/pictures/test_moving_picture.py` reads the times back out of the finished pictures, holds them against the files and tries spoiled copies.

## two-seconds

![two-seconds, told in words below](two-seconds.svg)

The bars are the three crashes of `results/rented-2`, from the caller's last answer to its next one. <!-- not a result: what the picture shows --> The start of the second Linux takes the longest part, the wait for the network the next. Between them virtax's worker is told of the machines, the drives come up and the storage server starts.

From [`results/rented-2/two-seconds.txt`](../../results/rented-2/two-seconds.txt). A program of its own makes it, wide and narrow: `python3 tests/pictures/two_seconds.py`.

## kubernetes

![kubernetes, told in words below](kubernetes.svg)

A small Kubernetes in two machines of one virtual server whose Linux crashed, once with each build. With virtax alone both nodes started again and Kubernetes mended itself: each of its three containers was started a second time, the open transaction of `psql` and the counter in the memory of Redis were gone, and so were the rows of the last seconds. With As You Were both nodes are in the Linux that they had, each container is the one from before, `psql` committed its transaction, and Redis counted on without a gap.

These are the topmost round of each kind in the list of orders. How often it went so stands in [`results/k3s`](../../results/k3s/README.md). That the rows of the last seconds are gone with virtax alone is how virtax is meant to work: its flush waits neither for the worker's own disk nor for the pool.

From `results/k3s/1-plain` and `results/k3s/1-ours` (`events.jsonl`, `kube.jsonl`, `clients.jsonl`, `old.json`), with `orders.jsonl`. A program of its own makes it, wide, [narrow](kubernetes-narrow.svg) and as PNG: `python3 tests/pictures/kubernetes.py results/k3s`.

## squares

![squares, told in words below](squares.svg)

One square for each crash that the build I hand in went through on two rented servers, in three groups: 20 of [`rented-11`](../../results/rented-11/README.md), a trial with two crashes in each round, 25 of [`rented-12`](../../results/rented-12/README.md), the counted series, in which the server died in five other ways, and 100 of [`rented-13`](../../results/rented-13/README.md), fifty rounds of two crashes on a third server, of another kind. The number is how long a caller heard nothing, in seconds. Two callers were counted, one that asks for each line and one that only listens, and the square has the longer of their two silences. <!-- not a result: what the picture shows -->

143 of the 145 crashes are held. The two squares with an outline are hangs, and they are not held: my third counter could not explain a jump of the machine's clock there. Their silences are the longest, 60,631 and 61,962 ms. [What was not held](../../results/rented-12/README.md#what-was-not-held) has the rest. On the third server all are held, and the silences after the first crash of a round were 7,895 to 14,692 ms long: its second Linux [waits 5 s for a USB controller](../../results/rented-13/README.md#why-the-first-silence-is-longer-here) there. <!-- not a result: counted again from the files of each round by tests/pictures/test_squares_picture.py -->

The scale is fixed, from 0 to 62 s, and the same for all three groups. The longer the silence, the further its colour is from the background: darker on the light one, lighter on the dark one. Its colour changes faster up to 4 s, so that the short silences can be told apart. The connection of the load is not in the picture. In `rented-12` it was silent for up to 3,982 ms, and in the hangs for up to 39,425 ms. <!-- not a result: the scale of the picture, and two numbers of the page of rented-12 -->

From `what.txt`, `order.txt` and the `rounds.jsonl`, `word.txt`, `way-word.txt` and `third-count.txt` of each round. A program of its own makes it, wide and [narrow](squares-narrow.svg): `python3 tests/pictures/squares.py`, and `--check` compares both byte for byte. <!-- not a result: what the picture is made from -->

## hundred-real

![hundred-real, told in words below](hundred-real.svg)

One bar for each of the 100 crashes of the rented server, in four groups by load, and in each group in the order played. A bar is the time in which the caller heard nothing. The machine went on after each crash, in 25 of 25 with each load. The silences are 1,842 to 3,535 ms long, half of them 2,121.5 ms or less. <!-- fact: rented-4-went-on-after-100, rented-4-idle-after-100, rented-4-net-after-100, rented-4-disk-after-100, rented-4-eight-after-100, rented-4-silent-after-100, rented-4-silent-half-after-100 -->

In 10 of 100 rounds the caller heard nothing for more than three seconds. <!-- fact: rented-4-over-three -->
The machine was not away for longer in them: it was sending again after 2.43 s at the latest. <!-- fact: rented-4-again -->
[The report](../../results/rented-4/README.md#why-ten-rounds-were-silent-for-longer) says how the caller's TCP makes the rest of the wait.

The scale is fixed, from 0 to 4,000 ms. The bars say nothing about other servers, and give no limit for the next crash. <!-- not a result: the height of the charts -->

From `results/rented-4` (`order.txt`, and the files that [`count.py`](../../results/rented-4/count.py) reads), held against `results/facts.json`. A program of its own makes it, wide and [narrow](hundred-real-narrow.svg): `python3 tests/pictures/hundred_real.py`, and `--check` compares both byte for byte.

## hundred

![hundred, told in words below](hundred.svg)

The virtual machine started once. Both TCP connections stayed open through 100 crashes. Two virtual servers on one computer took turns crashing. After a crash virtax moved the machine to the other server, as planned. <!-- fact: hundred-held -->

A pair of bars shows the time between two lines at one crash, in milliseconds. On the left the caller asks for each line. On the right it only listens. Both waits were longest at crash 2. The caller waited 2.937 s on the left and 3.057 s on the right. <!-- fact: hundred-asks-silent-s, hundred-listens-silent-s -->

The [strip](hundred-strip.svg) shows the same pairs without the table of times, on the fixed scale of [hundred-real](#hundred-real), so that the two hundreds can be compared by eye. On a narrow screen see the [full picture](hundred-narrow.svg) or the [strip](hundred-strip-narrow.svg).

The bars leave out the controls, the trial and the waits during moves and restarts. The times say how long the caller went without a line. They give no limit for the next crash.

From [`results/hundred/hundred-1`](../../results/hundred/hundred-1) (`panics.txt`, `asks.txt.xz`, `listens.txt.xz`, `numbers.txt.xz`, `asks.pcap.xz` and `listens.pcap.xz`). The build and date come from [`orders.txt`](../../results/hundred/orders.txt), with the first crash checked against `rounds.txt` and the [series report](../../results/hundred/README.md). The tests compare the bars with `rounds.txt` and the counts with `second-count.txt`.

A program of its own makes both pictures, wide and narrow. Run `python3 tests/pictures/hundred.py` to draw them or `python3 tests/pictures/hundred.py --check` to compare them byte for byte.
