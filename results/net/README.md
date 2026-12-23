# Rounds for the network of a server that crashed

All on 23 December 2026, on virtual servers with Ubuntu 24.04 and Linux 7.0.0-56-generic. Each crash is planted: a real
panic through `/proc/sysrq-trigger`. After it a second Linux runs with one processor.

A fault of QEMU with shadow stacks can kill such a server by itself. All rounds ran with `nousershstk` on the kernel line,
which keeps that fault away; only `network-3` and `read-by-second-*` also ran with the processor setting that ends it.

## Every network object is there again

Made with `tests/rounds/network.sh`: a server with virtax v0.1.18, installed as its makers do it, and two machines.
`before.txt` is the list of objects before the crash, `empty.txt` the one of the second Linux as it starts, `after.txt` the
one after `raise-net put`. `counted.txt` says how many are gone or new, `different.txt` which. `console.txt` is cut to the
Linux that crashed and the one after it; before that it held the older starts of the same server. The fingerprint of Ubuntu's
kernel key, the same on every computer, is replaced by `(hash)` in it, because the search for secrets takes it for one. The names of the programs
for which Ubuntu loads a profile are left out as well: they have nothing to do with this.

| Folder | What was planted | Before | After | Gone | New | Verdict |
|---|---|---|---|---|---|---|
| `network-1` | nothing | 2,696 | 2,696 | 0 | 0 | PASS |
| `network-2` | nothing | 2,696 | 2,696 | 0 | 0 | PASS |
| `network-3` | nothing; `put` now also reads the dead kernel's connections | 2,697 | 2,697 | 0 | 0 | PASS |
| `network-nothing` | nothing is put back | 2,696 | 941 | 2,016 | 261 | FAIL, as it has to |
| `network-one-missing` | one machine's entry is left out | 2,696 | 2,694 | 3 | 1 | FAIL, as it has to |

No machine goes on in these rounds. They show the network alone.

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
the memory of the dead kernel (`raise/net/src/dead.rs`) and puts the connections back. In each of these rounds a caller of a
public port sends all the time.

| Folder | What was planted | Put back | Held connections that went on | Opened just before | UDP answers | Resets and ICMP errors after the crash |
|---|---|---|---|---|---|---|
| `read-by-second-1` | nothing | 3,572 | 4 of 4 | 400 of 400 | 200 of 200 | 0 |
| `read-by-second-many` | 240,000 packets, each of a connection of its own; the table then had room for 173,212 | 172,673 | 4 of 4 | 400 of 400 | 143 of 143 | 0 |
| `read-by-second-damaged` | four rows of the table are damaged while the kernel dies (`planted.txt`) | 1,797, and 4 rows counted as broken | 4 of 4 | 400 of 400 | 200 of 200 | 0 |
| `read-by-second-no-table` | the table is not put back | none | 1 of 4 | 1 of 400 | 0 of 200 | 409 |

`second.txt` has two answers of the program: one for the connections of the rig, and one for the whole network with the two
real machines, whose four connections were given back as well. In the second answer the step "connections of machines to
the outside" is reading the whole table and putting back those four: 15 to 38 ms with a few thousand connections, 300 ms with
173,243. One run each, on a computer with much other work.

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
