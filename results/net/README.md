# Rounds for the network of a server that crashed

All on 23 and 24 December 2026, on virtual servers with Ubuntu 24.04 and Linux 7.0.0-56-generic. Each crash is planted: a real
panic through `/proc/sysrq-trigger`. After it a second Linux runs with one processor.

A fault of QEMU with shadow stacks can kill such a server by itself. All rounds ran with `nousershstk` on the kernel line,
which keeps that fault away; only `network-3` and `read-by-second-*` also ran with the processor setting that ends it.

## Every network object is there again

Made with `tests/rounds/network.sh`: a server with virtax v0.1.18, installed as its makers do it, and two machines.
`before.txt` is the list of objects before the crash, `empty.txt` the one of the second Linux as it starts, `after.txt` the
one after `raise-net put`. `counted.txt` says how many are gone or new, `different.txt` which. `console.txt` is cut to the
Linux that crashed and the one after it; before that it held the older starts of the same server. The fingerprint of Ubuntu's
kernel key, the same on every computer, is replaced by `(hash)` in it, because the search for secrets takes it for one. The names of the programs
for which Ubuntu loads a profile are left out as well, and so is one line with the name of an author of Linux: they have
nothing to do with this. The numbers in the tables are those of `counted.txt`, from the `objects.py` of that day. The one of
now leaves out one or two more objects (2,694 are left in `network-1`, 2,703 in `network-small`) and finds none gone or new.

| Folder | What was planted | Before | After | Gone | New | Verdict |
|---|---|---|---|---|---|---|
| `network-1` | nothing | 2,696 | 2,696 | 0 | 0 | PASS |
| `network-2` | nothing | 2,696 | 2,696 | 0 | 0 | PASS |
| `network-3` | nothing; `put` now also reads the dead kernel's connections | 2,697 | 2,697 | 0 | 0 | PASS |
| `network-nothing` | nothing is put back | 2,696 | 941 | 2,016 | 261 | FAIL, as it has to |
| `network-one-missing` | one machine's entry is left out | 2,696 | 2,694 | 3 | 1 | FAIL, as it has to |

No machine goes on in these rounds. They show the network alone.

The same with raise's own small image as the second Linux (`SMALL=1 tests/rounds/network.sh`): nothing of the server's own
system runs in it before `raise-net put` has ended, and it has 1 GiB of memory. There is no `empty.txt` then. `console.txt`
begins with the crash here, and every kernel key is replaced by `(hash)`.

| Folder | What was planted | Before | After | Gone | New | Verdict |
|---|---|---|---|---|---|---|
| `network-small` | nothing; a program older than the release | 2,704 | 2,704 | 0 | 0 | PASS |
| `network-small-built` | nothing; `raise-net` built from the release's commit, de53afe1b | 2,692 | 2,694 | 8 | 10 | FAIL |
| `network-small-release` | nothing; `raise-net` out of the release's own files | 2,692 | 2,694 | 8 | 10 | not as before either, see below |
| `network-small-one-missing` | one machine's entry is left out | 2,698 | 2,696 | 3 | 1 | FAIL, as it has to |
| `network-small-other-card` | a card is looked for by another hardware address than it has | 2,698 | 946 | 2,018 | 266 | FAIL, as it has to: `cards named: no card has the hardware address of enp0s1` |
| `network-small-other-start` | the list is of another start of the server | 2,704 | 941 | 2,024 | 261 | FAIL, as it has to: `the right list: ...` |

A round without a planted fault ran twice before `network-small` with 1 GiB. The first one failed: a setting of the kernel for
`lo` was not put back, and the list of objects did not know that one more number depends on the size of the memory. Both were
mended, and the second one passed. Before those, one round with 2 GiB failed, because in the small image nothing makes
`/dev/stdin`, and one because the kernel's settings for networks were missing.

The program of `network-small` was built on 23 December, before the release: the round ran at 22:12 UTC, and no file of it
names a commit. What it says has the words of commit 1d7f3734f, which was made seven minutes later. Since commit e798d1dbd of
24 December `raise-net put` sets three settings of each card to other values for a while, so that the router's hardware
address is there sooner. On 26 December the round was played again with the program of the release. `network-small-built`
(21:40 UTC) has one that was built from the release's commit (SHA-256 3cf0e8ea47c9...), and `network-small-release` (21:52 UTC)
the file that lies in the release (399c8f9f9b1c...). Both on one virtual server with virtax v0.1.19 as its makers install it,
uncounted. The same 18 lines differ in both (`different.txt`):

- Four settings on each of two cards, once with the value of before and once with the new one: `retrans_time_ms` 50 and not
  1000, `mcast_solicit` 100 and not 3, `unres_qlen_bytes` 1048576 and not 212992. The fourth, `unres_qlen`, is the kernel's
  other way to say the third.
- Two empty folders `doors` in /sys/fs/bpf. The network code of my worker makes them. That server had virtax's own worker,
  which has none.

By the rule of this table that is a FAIL, and `network-small-built` was judged so. `network-small-release` was judged by a newer
script that was given these 18 lines before the round: it found nothing beside them and none of them missing.

These rounds end before the server's own system runs. When it does, the first thing that `raise-net follow` does is to set the
three settings back. `settings-back` shows that with the release, on two virtual servers of a cluster on 26 December, uncounted.
Every 10 s a program read the settings of both cards of each server. `expected.txt` was written before the crashes,
`looks.jsonl` is what it read:

- The first server, 7 s after its crash at 22:15:16 UTC: 50, 100 and 1048576 on both cards, and `raise-net follow` did not run
  yet. At the next look, 18 s after the crash, it ran, and both cards had 1000, 3 and 212992 again. It crashed once more at
  22:20:17, and the look 5 s later found them so as well.
- On the second server a file in /etc/sysctl.d gave one card `mcast_solicit` 5 before the crash. After it that card had 3,
  with the file still there: `raise-net` gives back what the new Linux began with, and not what the owner had set. After the
  server's next ordinary restart it was 5 again. What was planned behind a second crash of this server, to read the file again
  with `sysctl --system`, was not reached.

`tables` is not a round: `maps.json` is what `bpftool -j -f map show` prints on a running server with virtax v0.1.18 as its
makers install it, without the names of the programs that hold a table, and `tables.txt` adds up what the kernel says each
table of virtax takes (`tests/rounds/objects.py maps`).

## The list is kept while the server runs

`follow.txt` in `follow-1` and `follow-2` is what `tests/rounds/follow.sh` found on a server with virtax v0.1.18 and two
machines. In both, 20 public ports and 5 nets of a machine came and went. A new one was in the list 286 ms after `vx` was done
at the latest, and one that was given back was out of it after 293 ms. `journal.txt` is what the program said meanwhile.

Between the first two, a check of the code found that any user could make `raise-net status` say that the list is kept: a lock for
reading on the file beside it was enough, and everybody could open that file. `follow-2` has three more checks for this, and
the same is in the tests of `raise/net/src/follow.rs`, which failed with the program of `follow-1`.

`follow-4` and `follow-5` are of 25 December, with my build of virtax v0.1.19, one machine and `raise-net` of commit a53f1cf6c. Since then the program pauses
after each look and each list for fifty times the processor time that it cost, and leaves a sign when the list is right. The test has
one more check for a server on which no machine runs, and five for that sign. In these rounds other programs were built on the
computer under the test server, because a list costs more there, and the pause is longer:

| Folder | Load of that computer | New ports, median and at most | Given back | While nothing changes |
|---|---|---|---|---|
| `follow-4` | 10.2 to 5.9 | 208 ms, 842 ms | 301 ms, 976 ms | 0.59 % of a processor |
| `follow-5` | 18.1 to 13.7 | 200 ms, 204 ms | 201 ms, 205 ms | 0.98 % of a processor |

`results/facts.json` takes its numbers from `follow-4`. That was settled before the rounds: the first one beside such builds that
came to its end. One before it broke off at its last check, because the test started a machine that had not stopped yet. Its
slowest port was there after 929 ms, and the slowest that was given back was gone after 1,406 ms. That round, three on a quieter
computer, and those of the program before are in `results/superseded/net-follow`.

`reader` is about the check that a second Linux could read this server's tables (`raise-net status`). Each line of both files has
the microseconds of a look, of a list and of that check: first as time, then as processor time. In `few.txt` the server had hardly
a connection, in `after-60000.txt` it had got 60,000 UDP packets just before, each of another connection. The check took 22 to
37 ms of a processor's time, and then 330 to 510 ms. A list took 9 to 44 ms on that computer, which was busy (a load of 24 when each was over). The
program that wrote these lines was made for this alone and is not kept.

Three runs before `follow-1` do not count, or are not kept. In one the test asked for a net before virtax had taken the old one
away, and for a port before virtax had it. In the next the test counted its own checks wrongly. The third passed, and was run
again because the name of one check was changed.

## Connections that were opened to the outside

A question about Linux 7.0, answered with a rig made by hand that is not part of this repository: does a connection go on
when the new kernel is given its entry of the connection table? The dying Linux wrote its table down with a kernel module
made for this test. The ends of the connections were programs on another server, not virtax machines: the inner ends in a
network namespace that has the crashing server as its router, with the same `masquerade` rule as virtax sets for its machines.

`ends.txt` is what both ends saw and what the server answered with resets and ICMP errors. `table.bin` is the table as the
dying Linux wrote it, 64 bytes for each entry. `second.txt` is what the second Linux did.

| Folder | What was planted | Held connections that went on | Opened just before | UDP answers | Resets after the crash |
|---|---|---|---|---|---|
| `opened-1` | nothing | 4 of 4 | 400 of 400 | 200 of 200 | 0 |
| `opened-2` | nothing, and a caller of a public port that sends all the time | 4 of 4 | 400 of 400 | 200 of 200 | 0 |
| `opened-no-table` | the table is not put back | 1 of 4 | 1 of 400 | 0 of 184 | 404 to the far end |
| `opened-card-early` | the card is up 3 s before anything keeps the Linux quiet | 4 of 4 | 400 of 400 | 200 of 200 | 424, of them 423 to the caller |
| `opened-gives-up` | putting back fails half way | 1 of 4 | 0 of 400 | 0 of 197 | 0 |

- `opened-2/ends.txt` counts 45 resets. All are from before the crash: the last one in `server-answers.pcap` is from
  19:33:46.558, the second Linux started at 19:33:47. They come from the test's own program, which closes old connections.
- In `opened-no-table` six ICMP errors belong to UDP answers that found no entry.
- The caller of the public port in `opened-2` heard no reset, but its connection did not go on: no machine runs in the
  second Linux of this rig.
- One run for each planted fault, two for the case without one.

## The same, read out of the dead kernel's memory

The rig is the one from above, but no module and no code of mine runs in the kernel that dies. `raise-net` finds the table in
the memory of the dead kernel (`raise/dead/src/lib.rs`) and puts the connections back. In each of these rounds a caller of a
public port sends all the time.

| Folder | What was planted | Put back | Held connections that went on | Opened just before | UDP answers | Resets and ICMP errors after the crash |
|---|---|---|---|---|---|---|
| `read-by-second-1` | nothing | 3,572 | 4 of 4 | 400 of 400 | 200 of 200 | 0 |
| `read-by-second-many` | a table with 173,243 connections beside those of machines | 172,673 | 4 of 4 | 400 of 400 | 143 of 143 | 0 |
| `read-by-second-damaged` | four rows of the table are damaged while the kernel dies (`planted.txt`) | 1,797, and 4 rows counted as broken | 4 of 4 | 400 of 400 | 200 of 200 | 0 |
| `read-by-second-no-table` | the table is not put back | none | 1 of 4 | 1 of 400 | 0 of 200 | 409 |

`second.txt` has two answers of the program: one for the connections of the rig, and one for the whole network with the two
real machines, whose four connections were given back as well. In the second answer the step "connections of machines to
the outside" is reading the whole table and putting back those four: 15 to 38 ms with a few thousand connections, 300 ms with
173,243. One run each, on a computer with much other work.

## Connections of callers from outside

Now the packet programs of virtax itself lead the connections: a caller on another server comes in by a public port and
through the ingress node to the machine. virtax v0.1.18 runs in the server that crashes, with its real taps, ports and maps.
No machine goes on yet after a crash, so the machine's end is a program: it stands in a network namespace on the other
server, and a program carries every packet between it and the machine's tap. `raise-net` reads the maps in the memory of the
dead kernel (`raise/net/src/hash.rs` and `flows.rs`) and puts them back. "Machine first" means that after the crash the
machine's end speaks before the caller does. The crash is planted, and the second Linux has one processor.

`first.txt` is from before the crash, `second-1.txt` and `second-2.txt` are what the second Linux did after the first and
the second crash, `ends.txt` is what both ends saw. Each number of the table is counted from these files.

| Folder | What was planted | Put back, worker / ingress | Held, machine first | Held, caller first | Opened just before a crash | UDP, machine first |
|---|---|---|---|---|---|---|
| `callers-1` | nothing | 1,707 / 1,707 | 2 of 2 | 2 of 2 | 400 of 400 | 200 of 200 |
| `callers-2` | nothing | 6,149 / 6,149 | 2 of 2 | 2 of 2 | 400 of 400 | 200 of 200 |
| `callers-3` | nothing | 2,766 / 2,766 | 2 of 2 | 2 of 2 | 400 of 400 | 200 of 200 |
| `callers-twice-1` | a second crash, 6 s after the network was back | 1,557 / 1,557, then 6,619 / 6,619 | 2 of 2 | 2 of 2 | 1,429 of 1,429 | 508 of 508 |
| `callers-twice-2` | the same | 4,243 / 4,243, then 8,596 / 8,596 | 2 of 2 | 2 of 2 | 1,160 of 1,160 | 668 of 668 |
| `callers-wrong-entries` | four entries that cannot be right (`first.txt`) | 1,119 / 1,119; 3 and 1 left out | 2 of 2 | 2 of 2 | 400 of 400 | 128 of 128 |
| `callers-full` | callers until the maps were full, which have room for 262,144 | 262,038 / 262,049 | 0 of 2, see below | 2 of 2 | 400 of 400 | 400 of 400 |
| `callers-smaller-map` | the maps of the second Linux have room for 1,000 only (a program built for this round) | 1,000 / 1,000, of which 977 stayed; 2,934 each had no place | 0 of 2 | 2 of 2 | 27 of 400 | 9 of 75 |
| `callers-no-entered` | the ingress node's map `VIRTAX_ENTERED` is not read | 1,426 / none | 0 of 2 | 2 of 2 | 1 of 400 | 0 of 153 |
| `callers-nothing` | none of these maps is read | none | 0 of 2 | 2 of 2 | 1 of 400 | 0 of 200 |

The same with raise's own small image, in which `raise-net put` runs before anything else, and 1.5 GiB of memory:

| Folder | What was planted | Put back, worker / ingress | Held, machine first | Held, caller first | Opened just before a crash | UDP, machine first |
|---|---|---|---|---|---|---|
| `callers-small-1` | nothing | 873 / 873 | 2 of 2 | 2 of 2 | 400 of 400 | 59 of 59 |
| `callers-small-2` | nothing | 691 / 692 | 2 of 2 | 2 of 2 | 400 of 400 | 68 of 68 |
| `callers-small-followed` | nothing; the port was made just before, and only `raise-net follow` wrote the list | 664 / 664 | 2 of 2 | 2 of 2 | 400 of 400 | 54 of 54 |

- In every round, numbers ran in one connection both ways through the crash. None is missing, twice or in a wrong place. The
  longest silence was 13.1 to 15.0 s: it is the time that this rig's second Linux needs to start.
- In all rounds with a second crash the numbers count the connections opened before both crashes.
- `callers-full`: in the last seconds before the crash nothing new was opened, and `compared.txt` compares the maps from
  before it with those after `raise-net put`: the same entries in both, none gone, none new. The two held connections in
  which the machine spoke first had been silent, and virtax itself had already dropped them before the crash, because its
  map was full: they were looked for in the list from before the crash and were not in it. That list is not kept here.
- `callers-smaller-map`: a map that gets full drops some more by itself. 1,000 were put in and 977 were in it afterwards.
- `callers-wrong-entries`: `compared.txt` shows that exactly the four planted entries are gone. This case ran
  twice with the same outcome, and only the second run is kept.
- Resets and ICMP errors of the server: none, but three in `callers-full`. One came before the program that carries the
  packets was started again. Two came at the end of the test, to the two connections that virtax had dropped.
  `callers-small-1` has three ICMP errors as well. They answer the program of this rig that carries the packets between
  the servers (UDP port 7777), which had not started again; the later rounds do not count those.
- The tap had another number in the second Linux than before the crash in each round (`index of`), but in `callers-1`.
- Reading took 27 to 128 ms and putting back up to 117 ms with up to 8,596 connections; with the full maps 738 ms, and then
  262 ms (worker) and 173 ms (ingress) at the same time. The computer had much other work.

## Connections of a machine that goes on

Made with `tests/rounds/port.sh` on 24 December between 05:56 and 06:04 UTC, on one virtual server with four processors and
virtax v0.1.19. All programs of the server are those of one build of this repository, commit 00354d0e3 (`release.txt` of
that build has the sha256 228f0ab6d6952b1c4dce643c0fff25ece2258028ad66f92d59d98148aacd0a80), put in by its installer, and
nothing was exchanged by hand. `programs.txt` has their hashes. The machine is made with `vx`, and now it does go on. The
crash is that of a round of `run.py`, whose own machine is beside this one; `results/round` is what that round recorded and
how it was judged. The scripts are those of commit affc4e390.

On each TCP connection only one side says a number, so it is known who has to be the first there after the crash. "Went on"
means that the other side has each of these numbers, once and in order.

| Folder | What was planted | Way | Machine speaks first | Caller speaks first | Of these opened in the last 5 ms | UDP | The caller heard nothing for | Verdict |
|---|---|---|---|---|---|---|---|---|
| `ways-1` | nothing | in | 26 of 26 | 26 of 26 | 5 of 5 | 36 of 36 | 1.998 s | PASS |
| | | out | 26 of 26 | 26 of 26 | 3 of 3 | 36 of 36 | | PASS |
| `ways-2` | nothing | in | 27 of 27 | 27 of 27 | 5 of 5 | 36 of 36 | 1.901 s | PASS |
| | | out | 26 of 26 | 26 of 26 | 4 of 4 | 36 of 36 | | PASS |
| `ways-3` | nothing | in | 27 of 27 | 28 of 28 | 6 of 6 | 35 of 35 | 2.907 s | PASS |
| | | out | 26 of 26 | 26 of 26 | 2 of 2 | 36 of 36 | | PASS |
| `ways-4` | nothing | in | 27 of 27 | 27 of 27 | 4 of 4 | 33 of 33 | 2.948 s | PASS |
| | | out | 25 of 25 | 26 of 26 | 3 of 3 | 34 of 34 | | PASS |
| `ways-5` | nothing | in | 27 of 27 | 27 of 27 | 5 of 5 | 36 of 36 | 1.916 s | PASS |
| | | out | 26 of 26 | 26 of 26 | 2 of 2 | 35 of 35 | | PASS |
| `ways-no-entered` | the second Linux does not put back which callers came in through the ingress | in | 0 of 29 | 30 of 30 | 3 of 6 | 0 of 34 | 3.040 s | FAIL, as it has to |
| | | out | 26 of 26 | 26 of 26 | 2 of 2 | 33 of 33 | | PASS |
| `ways-no-outside` | it does not put back the kernel's table of the connections to the outside | in | 31 of 31 | 30 of 30 | 5 of 5 | 36 of 36 | 1.876 s | PASS |
| | | out | 27 of 27 | 4 of 29 | 2 of 2 | not measured | | FAIL, as it has to |

"In" are connections that callers opened through a public port of `vx port allocate`, "out" are those that the machine opened
to a program outside. All were opened before the crash. Each folder has a few more that were opened after it, and they all
went on too. `ways-facts.txt` has the sums, counted anew from `told.json` by `tests/rounds/ways.py fact`.

- **The crash was on a processor without other work.** A dying Linux writes its last words to the console first. That took
  30 to 60 ms here, in which the processor that crashed does nothing else. What waits for it opens no connection any more.
  So that there are connections from the last 5 ms, the round draws a processor for the crash, and keeps the machines and
  the packets of the card on the others (`processors.txt`). What the last milliseconds are like when a machine or the card
  used that processor, these rounds do not show.
- The two controls show the two tables apart: without the one only the connections of callers fail, without the other only
  those of the machine.
- `verdict-out.txt` in `ways-5` says 36 of 36 for UDP, and here it is 35 of 35: one of them was asked only after the crash. The
  machine took a crash shorter than 2 s for lost answers, and asked anew. `ways.py` now counts only what was asked before,
  and the machine knows a crash from 1 s on. In `ways-no-outside` all twelve were such, so UDP is not measured there.
- The case `restart` in `results/round` is `run.py`'s own control: a server that starts anew in the ordinary way has to FAIL.
- The computer had other work (`load.txt`), and the server had four of its cores to itself.

### A caller who is silent after the first answer

Made with `tests/rounds/asked.sh` on 24 December between 06:52 and 07:25 UTC, on the same server. These rounds are trials and
not counted ones: `raise-net` was exchanged by hand, and virtax's own start in the second Linux was held up for 10 s
(`planted.txt`), as late as it comes on a real server. One caller has a question under way when the server crashes, hears the
answer, says nothing for 5 s, and asks again. The scripts are those of commit 3dbef3cfe, and in `asked-before-3` and
`asked-repair-*` of the ones before it, with the same `asked.py`.

| Folder | `raise-net` | First answer | The next one, 5 s later | One more | Verdict |
|---|---|---|---|---|---|
| `asked-before-1` | of build 00354d0e3 | 1.598 s | 6.971 s | 0.001 s | FAIL |
| `asked-before-2` | the same | 2.076 s | 6.731 s | 0.004 s | FAIL |
| `asked-before-3` | the same | 3.598 s | 6.902 s | 0.001 s | FAIL |
| `asked-quick-1` | the same source, and commit e798d1dbd: the card asks for its router 20 times a second | 2.077 s | 7.453 s | 0.001 s | FAIL |
| `asked-quick-2` | the same | 1.924 s | 7.024 s | 0.001 s | FAIL |
| `asked-quick-3` | the same | 1.951 s | 6.646 s | 0.002 s | FAIL |
| `asked-quick-4` | the same | 1.934 s | 6.522 s | 0.001 s | FAIL |
| `asked-repair-1` | with commit 78d06d4f8: `vx-ing` has its address from before the crash | 1.922 s | 0.001 s | 0.003 s | PASS |
| `asked-repair-2` | the same | 1.915 s | 0.001 s | 0.001 s | PASS |
| `asked-repair-3` | the same | 1.882 s | 0.001 s | 0.001 s | PASS |
| `asked-1` | the source of 00354d0e3 with both commits | 1.948 s | 0.001 s | 0.001 s | PASS |
| `asked-2` | the same | 1.979 s | 0.001 s | 0.001 s | PASS |
| `asked-3` | the same | 1.972 s | 0.001 s | 0.009 s | PASS |

- What closed the way: the second Linux makes the pair of devices to the ingress node, and the kernel makes up a hardware
  address for the host's end. The ingress node notes it with the first packet. When the server's own system starts, udev
  gives that end another one, and Linux drops what still comes for the old one. Anything that the machine or the server
  sends to the ingress node opens the way again. `devices.txt` shows that udev's own rule for that (`99-default.link`)
  looked at the device in each of these rounds.
- "One more" is asked after udev was told to look at `vx-ing` once more.
- **Two versions of this test before that one were green for nothing.** `run.py` played beside the caller, and its own caller
  never stops asking, so the way was open again before anybody could notice.

### A server whose processors are all busy

`tests/rounds/port.sh` of commit e089bf861 as it was before its last change, with `LOAD=40`: 40 programs that do nothing but
count, on the same eight threads of the computer on which the server has its four processors. The build is that of `ways-1`.
`verdict-out.txt` is made anew from `told.json` with the judge of commit 03107e41e, which leaves out questions that were
asked after the crash. "In" and "out" are connections, and then questions on UDP ways.

| Folder | In | Out | The caller heard nothing for | Verdicts |
|---|---|---|---|---|
| `busy-1` | 66 of 66, 36 of 36 | 51 of 51, 33 of 33 | 13.581 s | none opened in the last 5 ms: INCOMPLETE |
| `busy-2` | 60 of 60, 36 of 36 | 51 of 51, 34 of 34 | 18.236 s | PASS both ways |
| `busy-3` | 66 of 66, 36 of 36 | 50 of 50, 30 of 30 | 16.682 s | none opened in the last 5 ms: INCOMPLETE |

Everything takes longer, and nothing was lost. `busy-facts.txt` has the sums.

### A switch that opens late

In `neighbours`. `table.txt` is a measurement in three network namespaces without a crash, made with `measure.sh.txt`: a
router behind a switch that passes nothing for the first N milliseconds after the card is up, and somebody who sends a
number every 10 ms. "Plain" is Linux as it is, "stale" and "probe" have the router's address from before, "often" asks every
50 ms, and the two with "wrong" have an address that is no longer right. Two runs each:

| N | Linux as it is | The address from before is kept | It asks every 50 ms |
|---|---|---|---|
| 300 ms | first packet after 1,032 and 1,060 ms, 0 lost | 313 to 321 ms, 30 lost | 306 and 308 ms, 0 lost |
| 1,500 ms | 2,042 and 2,049 ms, 0 lost | 1,510 to 1,522 ms, 150 lost | 1,538 and 1,539 ms, 0 lost |
| 3,500 ms | 4,121 and 4,124 ms, 310 lost | 3,514 to 4,119 ms, 309 to 350 lost | 3,534 and 3,542 ms, 0 lost |

An address that is no longer right keeps the server silent for 3.1 s ("probe") or 8.2 to 8.3 s ("stale"), without any switch.
`room.txt` and the last lines of `table.txt` have many senders at once: how many packets wait in 1 MiB. The room that Linux
counts for a packet is more than its bytes, so 1,092 small ones fit, and by the same count 455 of 1,400 bytes.

The folders are crashes with `tests/rounds/switch.sh`, whose switch passes nothing for 300 ms after the card came up. They
are trials and not counted ones. `raise-net` is that of build 00354d0e3 in `switch-before`, one with what is commit e798d1dbd now in all
others, and with 78d06d4f8 too in `switch-4` to `switch-6` and `busy-switch-2` to `busy-switch-4`.

| Folder | Questions lost in the closed switch | First packet after it opened | In | Out | The caller heard nothing for |
|---|---|---|---|---|---|
| `switch-before` | 1 | 723 ms: FAIL | 54 of 54, 36 of 36 | 50 of 50, 36 of 36 | 2.980 s |
| `switch-1` | 6 | 41 ms | 61 of 61, 35 of 35 | 56 of 56, 35 of 35 | 2.268 s |
| `switch-2` | 6 | 41 ms | 54 of 54, 36 of 36 | 50 of 50, not measured | 2.209 s |
| `switch-3` | 5 | 39 ms | 54 of 54, 36 of 36 | 51 of 51, 35 of 35 | 2.302 s |
| `switch-4` | 6 | 44 ms | 66 of 66, 36 of 36 | 55 of 55, 36 of 36 | 2.697 s |
| `switch-5` | 7 | 41 ms | 54 of 54, 35 of 35 | 52 of 52, 34 of 34 | 4.275 s |
| `switch-6` | 6 | 44 ms | 55 of 55, 34 of 34 | 52 of 52, 36 of 36 | 2.741 s |
| `busy-switch-1` (40 programs count) | 3 | 44 ms | 50 of 50, 24 of 24 | 49 of 50, 36 of 36: FAIL | 24.504 s |
| `busy-switch-2` (the same) | 3 | 0 ms | 57 of 57, 36 of 36 | 54 of 54, 31 of 31 | 19.140 s |
| `busy-switch-3` (the same) | 6 | 59 ms | 64 of 64, 36 of 36 | 54 of 54, 36 of 36 | 17.587 s |
| `busy-switch-4` (the same) | none: INCOMPLETE | 73 ms | 66 of 66, 36 of 36 | 57 of 57, 35 of 35 | 21.200 s |

- Eight of these rounds have no connection from the last 5 ms on one of the two ways, or no UDP question under way, and are
  INCOMPLETE by the rule of `port.sh`. What `run.py` recorded of its own machine beside them is left out here.
- **A connection that stands still although the machine runs.** In `busy-switch-1` one connection had 6,270 of 11,521 numbers
  when the round ended, 59 s after the server was back. Nothing was lost: one piece of 85 bytes was missing, and everything
  behind it had arrived and waited in the machine's Linux (`held.txt`). TCP waits twice as long after each try that fails,
  and after 24.5 s without the server the caller's Linux came to say this piece again only 67 s after the server was back.
  8 s after the round had ended the machine's Linux had everything. A person sees one connection of many stand still for up
  to two minutes, which is Linux' longest pause, while new connections to the same machine work at once. `port.sh` waits
  for such a piece now, for 130 s at most, and the three rounds after that have every number.

## A public port that the list does not have yet

Made with `tests/rounds/late.sh`: virtax v0.1.19, installed as its makers do it from the release of commit 365fe78ab, with
the `raise-net` of commit ddc08bb70 in it, and a machine that goes on after the crash. A public port that only the dead
Linux' memory has is not put back, because one witness is not enough to lead callers to a machine. So its callers wait
until virtax itself writes it. What is planted is that nothing keeps the list any more when the second port is given. The
caller opens a new connection to each port every 50 ms. `heard.txt` has when, how long it took and what came: the machine's
boot id, or silence. The other answers that are possible, a refusal among them, did not come once.

| Folder | First answer after the crash, port in the list | Port not in the list | Longer | Verdict |
|---|---|---|---|---|
| `late-wait-1` | 10.80 s | 34.04 s | 23.24 s | PASS |
| `late-wait-2` | 8.56 s | 21.64 s | 13.08 s | PASS |
| `late-wait-3` | 6.33 s | 21.16 s | 14.83 s | PASS |

The computer had much other work (`load.txt`). On a server by itself the times were not measured. `late-wait-3/fact.txt` is made from all three rounds.

## When the list and the dead Linux' memory do not agree

Made with `tests/rounds/late.sh`, one crash each, with virtax v0.1.19 on one server. What does not agree is planted: `LATE` is
its name, and `round.txt` says it in words. The programs are trial builds, not a release: `programs.txt` has the hash of
each. `raise-net` is that of commit ddc08bb70, except in the two folders with `list-alone`. `net.txt` is what it said, and
`before.txt` and `after.txt` have the boot id of each machine. These rounds look at planted cases. They do not say how often
it goes well.

| Folder | `LATE` | First answer after the crash, port in the list | The other port | Verdict |
|---|---|---|---|---|
| `doubt-port` | `port` | 4.50 s | 12.58 s | PASS |
| `doubt-moved` | `moved` | 5.15 s | 11.44 s | PASS |
| `doubt-machine` | `machine` | 4.22 s | 8.99 s | PASS |
| `doubt-damaged` | `damaged` | 5.21 s | 14.07 s | PASS |
| `doubt-unread` | `unread`: no machine is sure | 16.75 s | 16.67 s | PASS |
| `doubt-moved-list-alone` | `moved`, with the `raise-net` from before the rule that two witnesses have to say the same | 4.87 s | 4.89 s, from the wrong machine | FAIL, as it has to: 114 answers at that port came from the machine to which it did not lead any more, until virtax wrote the port |
| `doubt-damaged-list-alone` | `damaged`, with the same old `raise-net` | 3.45 s | 3.40 s | FAIL, as it has to, but only because nothing named the damage: that program goes by the list alone, and here the list was right |
| `doubt-machine-no-tap` | `machine`, with a starter that makes no tap for a machine without a network | not judged | not judged | FAIL, as it has to: the second machine did not go on (`steps.txt`). The script of that hour ended with 2 there, the one of now says FAIL |

So in a planted case the program without the rule led callers to a wrong machine, and with the rule it stayed silent until it was
sure. One crash each. The computer had much other work (`load.txt`). The machine that did not come back in
`doubt-machine-no-tap` was still written down on the server's kept disk after `vx` had removed it, so `steps.txt` and
`net.txt` of the later rounds name one more.

`list-of-another-version` is no round. The image for a crash had a newer `raise-net` than the server, so it could not read the
list. The machines went on, but callers were refused until virtax came back, 133 s after the crash (`docs/LIMITS.md`).

### When one of two machines cannot go on

`gone-1` to `gone-3`, 24 December between 09:34 and 09:41 UTC, with `LATE=gone`: the list and the dead Linux' memory agree, but
files are missing without which the second machine cannot go on. `raise-net` has to end that machine's connections then, so
that a caller does not wait for a machine that is not there any more, and only those. These rounds open new connections to
both ports and look at the first machine from inside. What a caller hears on an old connection to the lost one is not looked
at here.

| Folder | First answer of the machine that went on | Connections of the lost one that were ended | Verdict |
|---|---|---|---|
| `gone-1` | 6.54 s | 296 | PASS |
| `gone-2` | 3.98 s | 222 | PASS |
| `gone-3` | 3.91 s | 222 | PASS |

The machine that went on is the same start as before in all of them, and it never answered at the port of the lost one.
`raise-net` is the trial build that makes the silence first, the other programs are those of commit 00354d0e3
(`programs.txt`). The computer had much other work (`load.txt`).

## When `raise-net put` is ended in the middle

Made with `tests/rounds/late.sh` and `LATE=unfinished` on 24 December between 07:57 and 08:18 UTC, on one virtual server with
four processors, with virtax v0.1.19. A program that has the real `raise-net` in itself takes its place in the second Linux.
It ends `put`, with all that this has started, as soon as a certain path is there (`ENDED_AT`), and then asks for `put` once
more. `unfinished-1.txt` is what the network was made of before the second one, `unfinished-2.txt` after it: links,
addresses, routes, nft's rules and virtax' pins. What stands in virtax' tables was not compared. The callers are outside and
open new connections all the time, to one port of each of two machines.

| Folder | Ended when this was there | `raise-net` | The second `put` | First answer after the crash | Tries that were refused | Verdict |
|---|---|---|---|---|---|---|
| `ended-tap` | the tap of the second machine | 00354d0e3 with the repair of the way to the ingress node | refused, nothing changed | 30.61 s | 0 | PASS |
| `ended-host` | the way to the ingress node | the same | refused, nothing changed | 40.10 s | 0 | PASS |
| `ended-all` | everything, and the cards were not up yet | the same | refused, nothing changed | 17.13 s | 0 | PASS |
| `ended-card-old` | the name of the server's card | the same | refused, nothing changed | 23.63 s | 416 | FAIL |
| `ended-card-1` | the same | silence first | refused, nothing changed | 13.17 s | 0 | PASS |
| `ended-card-2` | the same | silence first | refused, nothing changed | 15.92 s | 0 | PASS |
| `ended-card-3` | the same | silence first | refused, nothing changed | 16.61 s | 0 | PASS |

- In all of them both machines are the same start as before the crash, and no caller was answered by a wrong machine.
- `ended-card-old` is a fault that this round found. The card had its name and nothing kept the server from answering, so
  the server's own system brought the card up and callers were refused until virtax led them again. Since then `put` makes
  the silence before it names a card.
- `raise-net` is a trial build in all of them, put in by hand; `programs.txt` has its hash. The other programs are those of
  commit 00354d0e3.
- The computer had much other work (`load.txt`), so the seconds are no measurement of how long this takes on a server.

### And the connections from before the crash

The same planted program in rounds of `tests/rounds/port.sh`, 24 December between 08:25 and 09:01 UTC, with the `raise-net` that
makes the silence first. Trials, one crash each. "In" and "out" are as in "Connections of a machine that goes on", and so
is who speaks first. The numbers are those of connections opened before the crash (`verdict-in.txt`, `verdict-out.txt`).

| Folder | `put` was ended | Way | Machine speaks first | Caller speaks first | UDP | The caller heard nothing for |
|---|---|---|---|---|---|---|
| `ended-ways-host` | when the way to the ingress node was there, before any connection was put back | in | 0 of 33 | 25 of 33 | 0 of 36 | 35.505 s |
| | | out | 26 of 26 | 0 of 25 | 0 of 31 | |
| `ended-ways-all` | when all was there, and the cards were not up yet | in | 26 of 26 | 25 of 25 | 36 of 36 | 17.721 s |
| | | out | 26 of 26 | 25 of 25 | 36 of 36 | |
| `ended-ways-by-next-1` | by `raise-next`, after its limit of 20.4 s | in | 17 of 33 | 32 of 33 | 16 of 33 | 47.276 s |
| | | out | 27 of 27 | 30 of 30 | 36 of 36 | |
| `ended-ways-by-next-2` | the same | in | 28 of 28 | 31 of 31 | 32 of 32 | 30.771 s |
| | | out | 25 of 25 | 25 of 25 | 24 of 24 | |

- What is lost depends on how far `put` came. When nothing was put back, the connections were lost in which the end that did
  not open them speaks first. I take it that nothing on the server knows such a connection then, so that the packet of that
  end leads nowhere; I have not looked at the packets. Of those that callers had opened and in which the caller speaks
  first, 8 of 33 did not go on either, and I do not know why.
- In the two with `by-next` the planted program was so slow with some thousand connections that `raise-next` ended `put`
  before the place was reached. So these two show what `raise-next` does with a `put` that takes too long, and not where `put` stood.
  After them `unfinished.c` was made faster, and `ended-ways-all` was played with that one.
- No round has the verdict PASS: in each of them a kind has no connection from the last milliseconds, which counts as not
  measured, or connections were lost, which is a FAIL.

## When virtax' tables have too little room

`room-small` is a round of `tests/rounds/port.sh` on the same server at 08:39 UTC, with a `raise-net` built for it: its three
tables of connections have room for 64 each, and not for 262,144. The dead Linux had 15,223, 13,730 and 15,239 in them.
64 were put into each, and the kernel forgot 6 of those by itself, so 58 stayed. `raise-net` names all 44,018 entries that
are missing, by machine: 43,938 of the one and 80 of the other (`net.txt`). The callers saw it too: of the connections that
they had opened, 0 of 33 went on in which the machine speaks first, and 33 of 33 in which the caller does. FAIL, as it has to.

## When the list cannot be read, and the wait for a card

`list-damaged-any-card`, 24 December at 08:47 UTC: the list was replaced by one that breaks off, and the server crashed. So
the cards did not get their names back from `raise-net`. The files `generator.sh` and `any-card.conf` are those of commit
e77d9d59d (`files.txt`), put by hand over the programs of commit 00354d0e3. netplan had written down `eth0` and `eth1`, which
were not there any more, and the server's own system waited 1.23 s for a card all the same; SSH was there 9.79 s after that
Linux had begun (`said.txt`, without the lines of SSH's sessions). One crash.

## A machine that virtax does not take back

`region-of-another` is a round that failed at 08:51 UTC, with the programs of commit 00354d0e3 but `raise-net` and the two
files above. A machine had come back after a crash, and the server was started again in the ordinary way while it was there.
A new machine was made then, and its memory got the name `region-1`, which the worker still had written down for the first
one. After the next crash the new machine went on, and callers got its answers at both ports until the end (`round/heard.txt`).
But virtax' worker did not take it back: "its memory region region-1 is machine mch_e64546da3c6ea7a00af7's in this worker's
record" (`journal.txt`), and `vx machine exec` said "no such machine".

`lost-before-1` and `lost-before-2` play this on purpose, at 09:24 and 09:28 UTC with the programs of commit 00354d0e3:
`tests/rounds/late.sh` with `LATE=left`. There the first machine is lost in a simpler way: files of it are missing at its
crash, so it does not go on, and virtax still has it after the ordinary restart. `left.txt` says that the memory of both
machines has the same name. The round ends with FAIL in both, for two reasons:

- virtax does not have the machine that went on. Callers get its answers all the same.
- The machine that was lost cannot be stopped, though virtax asks a person to do that: `vx machine stop` had not ended after
  60 s (`stop.txt`), and the worker wrote "its memory on this worker is still in use" (`journal.txt`). The try did not harm
  the machine that went on: 10 s later it answered at both ports, as the same start of itself (`callers-after-stop.txt`).
  Only when that one was stopped too, both were free.

Before these two, a round of the same kind passed because the memory of its machines had different names. Since then the
round starts the server again first, and says INCOMPLETE when the names differ.

## Servers of a cluster

Three virtual servers with virtax v0.1.18 as a cluster, as its makers install it: server 60 is the ingress node, 61 and 62
are workers, and each of them is a control node too. A fourth server has the program `vx`, the callers and the storage pool.

The network objects of one server each, with raise's own small image as the second Linux for the worker, and with Ubuntu's
own image for the ingress node:

| Folder | Server | Before | After | Gone | New | Verdict |
|---|---|---|---|---|---|---|
| `network-worker` | a worker with one machine | 1,406 | 1,406 | 0 | 0 | PASS |
| `network-ingress` | the ingress node | 1,236 | 1,236 | 0 | 0 | PASS |

The same, with a change between the last list of the network and the crash (`LATE`, what it was stands in `late.txt`). The
crash came about a second after it, but no list was written in between: in these rounds `raise-net take` writes one list, and
nothing follows. `before.txt` is from after the change, so it is what the server really had at its end. Both servers are of
the cluster, and the second Linux has Ubuntu's own image. One line is taken out of `late.txt` where `vx` prints the
machine: the fingerprint of a key of the makers of the machine's image, which the search for secrets takes for a secret.

| Folder | What changed after the list | What was planted | Before | After | Gone | New | Verdict |
|---|---|---|---|---|---|---|---|
| `late-port` | a public port went to another machine, and one is new | nothing | 1,242 | 1,242 | 0 | 0 | PASS |
| `late-port-from-the-list` | the same, and one was given back | none of virtax' tables is found in the dead Linux' memory | 1,242 | 1,242 | 3 | 3 | FAIL, as it has to: the port leads to the wrong machine |
| `late-gone` | the only machine of a worker was stopped | nothing | 1,273 | 1,273 | 0 | 0 | PASS |
| `late-gone-from-the-list` | the same | as above | 1,273 | 1,406 | 1 | 134 | FAIL, as it has to: the machine has a tap again |
| `late-new` | a machine was started on a worker without one | nothing | 1,406 | 1,274 | 133 | 1 | FAIL: this is a limit, and `second.txt` says that this machine has no network |

"From the list" is also what the program did before it read these tables in the dead Linux' memory. The answer of `put` says
in `keys` how many keys came from which side. To read them took 21 to 85 ms, on a computer with much other work.

The connections, with the rig of the rounds above: no machine goes on, its end is a program on the fourth server, and a program
carries every packet between it and the machine's tap on server 61. The callers come in by the public address of server 60.
All servers that crash do so in the same second. "Just before" are the connections that were opened last before the crash, 400
and more. In the one half the machine speaks before the caller after the crash, in the other half the caller.

| Folder | Crashed | What was planted | Put back, worker / ingress | Held, machine first | Held, caller first | Just before, machine first | Just before, caller first | UDP, machine first |
|---|---|---|---|---|---|---|---|---|
| `cluster-ingress-1` | ingress node | nothing | - / 633 | 2 of 2 | 2 of 2 | 400 of 400 | 400 of 400 | 61 of 61 |
| `cluster-ingress-2` | ingress node | nothing | - / 966 | 2 of 2 | 2 of 2 | 400 of 400 | 232 of 232 | 76 of 76 |
| `cluster-worker` | worker | nothing | 1,204 / - | 2 of 2 | 2 of 2 | 400 of 400 | 400 of 400 | 114 of 114 |
| `cluster-both-1` | both | nothing | 913 / 913 | 2 of 2 | 2 of 2 | 400 of 400 | none | 75 of 75 |
| `cluster-no-entered` | both | the ingress node's map `VIRTAX_ENTERED` is not read | 3,597 / none | 0 of 2 | 2 of 2 | 1 of 400 | 400 of 400 | 0 of 200 |
| `cluster-no-flows` | both | the worker's maps are not read | none / 771 | 0 of 2 | 2 of 2 | 0 of 400 | none | 0 of 67 |
| `cluster-not-kept` | worker | `put` is told that only another machine goes on | none, 769 entries left out and said so / - | 0 of 2 | 2 of 2 | 0 of 400 | 400 of 400 | 0 of 77 |
| `cluster-ended` | worker | after `put`, `raise-net end` is told that the machine did not go on | 1,053, then 1,114 entries taken away / - | 0 of 2 | 2 of 2 | 1 of 400 | 360 of 360 | 0 of 90 |

- Numbers ran in one connection both ways through the crash, and none is missing or twice, in all of them but
  `cluster-not-kept`, where that connection was lost, as it has to be.
- The longest silence was 13.5 to 14.2 s when one server crashed and 28.9 s when both did at once. That is the time this
  rig's second Linux needs to start with everything of Ubuntu in it, on a computer with much other work.
- Resets: `cluster-ingress-1` counts 12 from server 61. The five that `ends.txt` names went to the storage pool (port
  4420). The other seven were not looked at. The rounds after it leave the pool out and count none, but the three that
  belong to the lost connection of `cluster-not-kept`.

## Virtax starts beside machines that run already

After a comeback virtax's own programs start and open the network anew, while machines run and callers talk to them. These
rounds (`tests/rounds/anew.sh`) look at that change alone, on the cluster of above with virtax v0.1.18 as its makers install
it and a machine made with `vx`. There is no crash in them. virtax and the server's program for its cards are stopped, the
maps and programs of virtax are taken away and `raise-net put` puts them back. Then the program for the cards starts
(`cards`), and then virtax (`again`), first on the worker, then on the ingress node. `plain` is an ordinary new start of
virtax, for comparison. On each of four held ways a number goes to the machine and back every 2 ms: TCP and UDP, begun by
the caller and by the machine. New connections are opened both ways, up to 50 a second.

All four rounds together:

| Part | Numbers on the held ways | Lost | Sent again | New connections | Failed | A second late | Sent again | Longest silence |
|---|---|---|---|---|---|---|---|---|
| nothing happens | 17,853 | 0 | 0 | 1,467 | 0 | 0 | 0 | 95 ms |
| `plain`, worker | 51,263 | 0 | 0 | 3,886 | 0 | 0 | 0 | 120 ms |
| `plain`, ingress node | 59,331 | 0 | 1 | 4,941 | 0 | 0 | 0 | 122 ms |
| `cards`, worker | 14,315 | 0 | 0 | 1,126 | 0 | 0 | 0 | 100 ms |
| `again`, worker | 51,205 | 0 | 0 | 3,675 | 0 | 0 | 0 | 161 ms |
| `cards`, ingress node | 17,754 | 0 | 0 | 1,393 | 0 | 0 | 0 | 96 ms |
| `again`, ingress node | 51,576 | 0 | 0 | 4,198 | 0 | 0 | 1 | 146 ms |
| `planted`: the machine's tap is down for 0.1 s | 16,331 | 311 | 16 | 1,019 | 0 | 24 | 27 | 336 ms |

- `anew-1`, `anew-3` and `anew-4` pass. `anew-2` fails: in the last part one of 901 new connections sent one piece twice.
  The cause is not known. No new connection of that part failed or took longer than 133 ms. In all four rounds this
  happened to 1 of 7,873 new connections beside `again` and to none of 8,827 beside `plain`, too few to tell the two apart.
  So it stays a FAIL.
- Other programs worked on the same computer: its load at the end of these rounds was 37 to 54 on 16 processors
  (`load.txt`). Whether the longest silences come from that was not looked into.
- The held connections are new ones from after `put`. Without a dead Linux nothing can be read of those before, so they end
  there. What becomes of connections that were put back is for the rounds with a crash.

## The hardware address of the worker's device

`device-address`, 24 December between 20:24 and 20:50 UTC. A machine's packets to the outside are handed to the device
`virtax-net0`, addressed to the gateway. Linux drops them there when the device has another address. virtax v0.1.19 makes the
device and sets its address right after, and udev gives a new device without a set address one of its own. I reported that with
other rounds, on v0.1.21, in [2199](https://github.com/boxd-sh/virtax/issues/2199). `loop.rs.txt` calls
the worker's own `Network::open` again and again on a virtual server with udev running and virtax stopped, waits until udev is
done, and writes down the address that the device has in the end. `before` is the commit before the repair, `after` has the
address in the message that makes the device. `counts.txt` is counted from the raw lines by `count.py.txt`.
`loop.rs.txt` is the program of `names-2`; that of the other files lacked only the part that opens the network again.

| File | Server | Address given | Made | Wrong in the end |
|---|---|---|---|---|
| `second/before-1.txt`, `second/before-2.txt` | in the second Linux after a crash | after the device was made | 120 | 15 |
| `ordinary/before.txt` | started as usual, 4 processors | after the device was made | 60 | 5 |
| `second/without-udevd.txt` | in the second Linux, udev stopped | after the device was made | 100 | 0 |
| `second/after.txt` | in the second Linux after a crash | with the device | 300 | 0 |
| `ordinary/after.txt` | started as usual, 4 processors | with the device | 200 | 0 |

The wrong address is always the same one on a server, and without udev there is none, so udev writes it. The loop looks at the
address and sends no packet.

`second/names-1.txt` and `second/names-2.txt` are the same for two devices that cannot get their address this way, because
Linux makes no tap by such a message: the tap of a machine, which needs no address of its own (`docs/NETWORK-OBJECTS.md`), and
the device for the names of a connected network, which does (`docs/LIMITS.md`). In `names-2` a device for names that was wrong
had the right address after the network was opened again, as a new start of the worker does. That happened once.

`crash` is the one crash after which the device was looked at: it had the same address and the same number before and after,
the second Linux made it before udev ran (`steps.txt`, `journal.txt`), and the worker that started later took it as it was.
`host-test.txt` is the test `the_workers_device_is_never_seen_without_its_hardware_address` before and after the repair, and
`suite.txt` all tests of the worker's network with it, in two halves on one server. `server.txt` names the system and the
fingerprints of the programs.

## Runs that do not count

| Time | Case | Why |
|---|---|---|
| 19:16:53 | nothing planted | A rule of the rig had a fault in it, so no connection was ever opened. |
| 19:17:53 | nothing planted | The program with both ends ran out of open files before the crash. |
| 19:18:51 | nothing planted | Sockets of the run before still held two ports, so the program with both ends did not start. |
| 19:20:55 | no table | The rig never brought the card up in the second Linux, so the server could not be reached. |
| 19:26:32 | no table | The caller ran out of open files, and the ends had no result when the time was over. |
| 20:00:36 | damaged table | The damage was not planted, because of a fault in the rig's own command. |
| 20:01:24 | many connections | A fault in the program, found by this run: the connections were put back before the new kernel was allowed to hold as many. It refused them with "Cannot allocate memory". Mended before `read-by-second-many`. |
| 20:24:05 | callers, `VIRTAX_ENTERED` missing | Sockets of the run before still held a port, so the program with both ends did not start. |
| 20:29:23 | callers, two crashes | The rig gave the third Linux the kernel line of the second one, with the address of the first dead kernel in it. `raise-net` found that what it knew was of another start, and read nothing. |
| 20:35:53 | callers, 200,000 entries | The program with both ends did not write down the last TCP connections. |
| 20:39:30 | callers, full maps | New connections were opened until the crash, so it cannot be told which ones virtax itself had dropped. Repeated as `callers-full`. |
| 20:57:37 | callers, smaller map | Only 947 connections were there, and all of them had a place. |
| 23:14:28 | network objects of a worker | One line differed: the kernel lists the module `tls` among those of TCP once a program has asked for it, and virtax's worker had. `objects.py` now knows that. Repeated as `network-worker`. |
| 23:15:23 | network objects of the ingress node | 42 settings were new: the round itself had loaded the module for connections, which that server does not use. Mended, and repeated as `network-ingress`. |
| 23:18:58 | worker and ingress node at once | The verdict on the first 400 connections came before all of them had been heard: 399 went on and one was called unknown to the machine. The rig now waits longer. |
| 23:23:27 | worker and ingress node at once, the worker's maps not read | virtax had not started the machine again, so there was no tap to lead away. Repeated as `cluster-no-flows`. |
| 00:07:34 to 00:17:44, five runs | virtax starts beside machines | The test was still being written. One had no end. One held on to connections that `put` had ended, one had no new way of UDP after it, and two called what was only late lost: pieces that the other side then had twice, and two new connections that took up to 213 ms. |
| 00:20:37, 00:30:11 and 00:43:15 | the same | All passed, but the pins of virtax were still there when `put` ran, which it refuses now. In the last one virtax had not opened its network anew in one part, and the test did not see that. It does now. |
| 00:31:32, 00:31:57, 01:05:22 and 01:06:39 | the same | The machine's program of the run before still held its port. |
| 00:58:06 | the same | After `put` the machine waited for ever on a connection that nothing knew any more, so the caller got no new one. The program in the machine now gives up after 5 s without a number. |
| 01:02:20 | the same | The machine could not be asked to begin: the run before had left virtax stopped. The test now starts it again at its end, whatever happened. |

The rounds with `port.sh` on 24 December, all with the build of `ways-1` (00354d0e3), each a crash that was ordered. Not one
number of a connection is missing in them but in the one of 05:43. "None late" means that no connection was opened in the
last 5 ms before the crash, and then a round is INCOMPLETE, or FAIL when something was wrong too. Their raw files are not
kept here.

| Time (UTC) | In | Out | Why it does not count |
|---|---|---|---|
| 05:30:17 | none late | none late | The test was still being tried. Its threads that open connections waited for each other. |
| 05:31:35 | PASS | none late | the same |
| 05:33:15 | none late | none late | the same |
| 05:34:54 | none late | none late | the same |
| 05:36:58 | none late | none late | the same |
| 05:39:53 | none late | none late | the same |
| 05:43:17 | FAIL | FAIL | A trial with a switch beside it. The caller's only thread that listens had died: `caller-errors.txt` says that a number came on a connection before its name. So nothing was heard any more, and it says nothing about the server. Mended: a connection says its name first, and a side of which a thread dies ends with its error, without a verdict. |
| 05:46:42 | none late | none late | One thread opens the connections now. The server ran on the cores that all others use. |
| 05:48:49 | PASS | none late | The same way to open them, on quiet cores. |
| 05:49:49 | PASS | PASS | A trial, and UDP out was not measured, as in `ways-no-outside`. |
| 05:50:56 | PASS | FAIL | A trial with a switch beside it. All TCP connections went on. What was called wrong are 12 questions that were asked after the crash, as in `ways-no-outside`. |
| 05:52:42 | none late | none late | These four were to count. The crash was to be on a processor that the card's packets do not use, but the interrupts of another card had been moved. In the two without a late connection it was processor 1, on which Linux takes the card's packets in when that server has started. |
| 05:53:48 | PASS | PASS | the same |
| 05:54:45 | none late | none late | the same |
| 05:55:46 | PASS | PASS | the same; `ways-1` to `ways-5` and the two controls came next, in a row |

After the counted rounds, trials all of them. The ones that are kept are in the three sections above; these are the others:

| Time (UTC) | Case | What it said | Why it is not kept here |
|---|---|---|---|
| 06:24:02 | busy, and a switch | no verdict | Stopped by hand for a more urgent order, after the crash. |
| 06:30:34 | silent after the answer, over TCP, `raise-net` before the repair | PASS | Green for nothing: `run.py` played beside it. |
| 06:32:02 | the same, after the repair | PASS | the same |
| 06:34:00 | the same over UDP, before the repair | PASS | the same |
| 06:35:24 | the same, after the repair | PASS | the same |
| 06:37:22 | the same, before the repair | no verdict | A unit of my own that was to watch the device was taken for one that saves crash dumps, so `raise arm` refused the new image. The old image had a `raise-net` that did not know the list, and the network did not come back. |
| 06:41:10 | the same, before the repair | PASS | Green for nothing. The record of the device showed why. |
| 06:43:33, 06:45:20, 06:47:07 | alone with the caller, before the repair | FAIL, 6.671, 6.951 and 6.360 s | The programs were not from a commit yet. |
| 06:44:29, 06:46:13, 06:47:55, 06:56:03 | the same, after the repair | PASS, 0.001 s each | the same |
| 06:53:21, 06:54:09 | the same, after the repair | no verdict, 0.001 s each | The round asked virtax for the machine's log while its start was held up. |
| 06:54:59 | `port.sh`, after the repair | in PASS, out none late | One round, to see that nothing else changed. |
| 07:35, 07:37, 07:40 | `raise-net put` ended in the middle | never began | Another machine was on the server, then the image of the second Linux was made of the wrong folder, then that Linux had not enough room for the machines that the server still had written down. No crash. |
| 08:04, 08:05 | the same | never began | Not enough room, as at 07:40, because of the removed machines of the rounds before. They were taken away by hand from then on. No crash. |
| 08:21:04, 08:23:12 | the same, at the tap and at the way to the ingress node, with the `raise-net` that makes the silence first | PASS, PASS | Trials like `ended-tap` and `ended-host`, to see that nothing else changed. |
| 08:53 | `port.sh`, `raise-net put` ended when all was there | no verdict | The computer's disk was full. `ended-ways-all` is the same case. |
| 09:01:55, 09:03:36, 09:05:29 | `raise-net put` ended at the tap, at the card's name and at the way to the ingress node | PASS each, 12.41, 11.53 and 16.36 s | Trials of the faster `unfinished.c`: the same verdicts as `ended-tap`, `ended-card-1` and `ended-host`. |
| 09:11, 09:14:10 | `late.sh` with `LATE=left` while it was being made | no verdict, PASS | In the one the first machine was started again from its disks, because nothing protected it at the restart. In the other the memory of the machines had different names, so it was green for nothing. |
