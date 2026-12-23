# Rounds for the network of a server that crashed

All on 23 December 2026, on virtual servers with Ubuntu 24.04 and Linux 7.0.0-56-generic. Each crash is planted: a real
panic through `/proc/sysrq-trigger`. After it a second Linux runs with one processor.

These rounds came before the rule that a server must be checked for the shadow stack fault of QEMU. They ran with
`nousershstk` on the kernel line, which keeps that fault away.

## Every network object is there again

Made with `tests/rounds/network.sh`: a server with virtax v0.1.18, installed as its makers do it, and two machines.
`before.txt` is the list of objects before the crash, `empty.txt` the one of the second Linux as it starts, `after.txt` the
one after `raise-net put`. `counted.txt` says how many are gone or new, `different.txt` which. `console.txt` is cut to the
Linux that crashed and the one after it; before that it held the older starts of the same server. The fingerprint of Ubuntu's
kernel key, the same on every computer, is replaced by `(hash)` in it, because the search for secrets takes it for one.

| Folder | What was planted | Before | After | Gone | New | Verdict |
|---|---|---|---|---|---|---|
| `network-1` | nothing | 2,696 | 2,696 | 0 | 0 | PASS |
| `network-2` | nothing | 2,696 | 2,696 | 0 | 0 | PASS |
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

## Runs that do not count

| Time | Case | Why |
|---|---|---|
| 19:16:53 | nothing planted | A rule of the rig had a fault in it, so no connection was ever opened. |
| 19:17:53 | nothing planted | The program with both ends ran out of open files before the crash. |
| 19:18:51 | nothing planted | Sockets of the run before still held two ports, so the program with both ends did not start. |
| 19:20:55 | no table | The rig never brought the card up in the second Linux, so the server could not be reached. |
| 19:26:32 | no table | The caller ran out of open files, and the ends had no result when the time was over. |
