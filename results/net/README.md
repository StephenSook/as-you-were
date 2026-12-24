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
| `network-small` | nothing | 2,704 | 2,704 | 0 | 0 | PASS |
| `network-small-one-missing` | one machine's entry is left out | 2,698 | 2,696 | 3 | 1 | FAIL, as it has to |
| `network-small-other-card` | a card is looked for by another hardware address than it has | 2,698 | 946 | 2,018 | 266 | FAIL, as it has to: `cards named: no card has the hardware address of enp0s1` |
| `network-small-other-start` | the list is of another start of the server | 2,704 | 941 | 2,024 | 261 | FAIL, as it has to: `the right list: ...` |

A round without a planted fault ran twice before `network-small` with 1 GiB. The first one failed: a setting of the kernel for
`lo` was not put back, and the list of objects did not know that one more number depends on the size of the memory. Both were
mended, and the second one passed. Before those, one round with 2 GiB failed, because in the small image nothing makes
`/dev/stdin`, and one because the kernel's settings for networks were missing.

`tables` is not a round: `maps.json` is what `bpftool -j -f map show` prints on a running server with virtax v0.1.18 as its
makers install it, without the names of the programs that hold a table, and `tables.txt` adds up what the kernel says each
table of virtax takes (`tests/rounds/objects.py maps`).

## The list is kept while the server runs

`follow.txt` in `follow-1`, `follow-2` and `follow-3` is what `tests/rounds/follow.sh` found on a server with virtax v0.1.18 and two
machines. In each, 20 public ports and 5 nets of a machine came and went. A new one was in the list 286 ms after `vx` was done
at the latest, and one that was given back was out of it after 293 ms. `journal.txt` is what the program said meanwhile.

Between the first two, a check of the code found that any user could make `raise-net status` say that the list is kept: a lock for
reading on the file beside it was enough, and everybody could open that file. `follow-2` has three more checks for this, and
the same is in the tests of `raise/net/src/follow.rs`, which failed with the program of `follow-1`.
`follow-3` is the round from which `results/facts.json` takes its numbers. It has one more check, for a server on which no
machine runs: before, such a server had no list at all.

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

The rig is the one from above, but no module and no code of ours runs in the kernel that dies. `raise-net` finds the table in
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
