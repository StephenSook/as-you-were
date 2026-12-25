# The same crash of the same rented server, with something missing: five controls

**One start was stopped before it began.** `d-makers-1` was started twice. At 17:54:41 UTC on 25 December 2026 our own script stopped the first start before its order to crash. Nothing was crashed, no machine had been made, and nothing was seen of how it would end. The script takes an answer of the server only when its last line has come. The makers' server has no `raise`, so an error message came as well, behind that last line, and the script took it for a lost login. One line of the script (`play.sh`) was changed: both streams of the server now come as one. Its SHA-256 was `1d0392d6a12a31e7ea9a6a8fd96153975529f83ad3b95e1effc377c641f9b3b7` before and is `a5cccd776531357bd10d11a00205e2c6d532273762fff07c3a244a282102be5f` since. Then `d-makers-1` was played, with its seed. The plan (`before.md`) says that each of the five "counts from the moment in which its order to crash is written into `log.txt`", and none had been written, so by that rule it had not begun to count. The plan also says of a control that ends because of our own script that it "is not replaced either". A reader can hold that against this decision, so it stands here first. `log.txt` has both starts, and `not-begun/d-makers-1-1798221532` has the files of the first.

**One stop after a round.** When every word of `d-makers-1` had been written, the script began to take away the machines that had stood beside the judged one. It was not done with that at 18:06:18 UTC and stopped. For `d-makers-2` and the rounds after it one command was added to `play.sh`, behind all words of a round, and its SHA-256 is `20543e119de0757d19fbf4cb9ab5ce45f083a074655bb2e05d94326b37331403` since. The word of `d-makers-1` stands as it came.

Five controls for `results/rented-2`, played right after it on 25 December 2026, in the order of `order.txt`. `before.md` was public before the first order to crash of either series. In each of them the machine must not go on, and it did not.

| Control | What was missing | Both judges | The caller heard nothing for | Confirmed before the crash and on the disk after it | Who spoke first | Second machine, new connections | Third machine, one old connection |
|---|---|---|---|---|---|---|---|
| d-makers-1 | all of As You Were: virtax 0.1.19 as its makers publish it | FAIL, the machine started anew <!-- fact: rented-controls-2-went-on-metal-plain-59704e32 --> | 68 s <!-- not a result: from judged/rounds.jsonl, one crash --> | 0 of 653 <!-- not a result: counted out of judged/ as again.py counts its sum --> | caller | SILENT | ENDED |
| d-makers-2 | all of As You Were: virtax 0.1.19 as its makers publish it | FAIL, the machine started anew <!-- fact: rented-controls-2-went-on-metal-plain-59704e32 --> | 69 s <!-- not a result: from judged/rounds.jsonl, one crash --> | 0 of 235 <!-- not a result: counted out of judged/ as again.py counts its sum --> | guest | SILENT | ENDED |
| d-makers-3 | all of As You Were: virtax 0.1.19 as its makers publish it | FAIL, the machine started anew <!-- fact: rented-controls-2-went-on-metal-plain-59704e32 --> | 65 s <!-- not a result: from judged/rounds.jsonl, one crash --> | 0 of 156 <!-- not a result: counted out of judged/ as again.py counts its sum --> | guest | SILENT | ENDED |
| d-no-disk | the kept disk | FAIL, the machine started anew <!-- fact: rented-controls-2-went-on-metal-59704e32-59704e32 --> | 72 s <!-- not a result: from judged/rounds.jsonl, one crash --> | 0 of 632 <!-- not a result: counted out of judged/ as again.py counts its sum --> | caller | SILENT | ENDED |
| d-no-capture | what the processors were doing | FAIL, the machine started anew <!-- fact: rented-controls-2-went-on-metal-59704e32-59704e32 --> | 71 s <!-- not a result: from judged/rounds.jsonl, one crash --> | 158 of 158 <!-- not a result: counted out of judged/ as again.py counts its sum --> | guest | SILENT | ENDED |

<!-- not a result: the last two columns are of the two uncounted machines, `deaf.txt`, `old.txt` and `old-connection/rows.jsonl` of each round -->

With the makers' virtax alone the machine went on in 0 of 3 crashes <!-- fact: rented-controls-2-went-on-metal-plain-59704e32 -->, and with one of our two parts missing in 0 of 2. <!-- fact: rented-controls-2-went-on-metal-59704e32-59704e32 --> Of the writes that had been confirmed before the kernel said that it dies, 0 of 1,044 were on the disk with the makers' virtax <!-- fact: rented-controls-2-confirmed-before-on-disk-metal-plain-59704e32 --> and 158 of 790 in the other two. <!-- fact: rented-controls-2-confirmed-before-on-disk-metal-59704e32-59704e32 -->

**Three against three.** `d-makers-1`, `-2` and `-3` have the seeds of `b-1`, `b-2` and `b-3`: the same case comes first, the same side speaks first, and the work goes on for as long before the crash. On the server only the build is another one. With As You Were the same machine went on in all three (`results/rented-2`). With the makers' virtax alone the server started again, and the machine began anew.

**The writes.** In a round that crashed about 4 s after its first write none of 653 confirmed writes was on the disk. Another machine on the same server had written once a second for 50 s: the newest 20 of its 51 were gone, the older 31 were there. virtax's page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says of a flush: "It waits neither for the worker's own disk nor for the pool." That is how virtax is meant to work, and no fault. So the 0 in the first three rows says how short those rounds were, and no more. The table counts what was confirmed before the kernel said that it dies. The lines of `again.txt` count all writes of a round, also the few after that. <!-- not a result: `d-makers-1`, and `written.txt`, one uncounted look -->

**What the kept disk does for the writes** shows in the two controls of our own build. They crashed 4.2 and 4.3 s after their caller had begun. In `d-no-disk`, without the kept disk, 0 of 632 confirmed writes were on the drives. In `d-no-capture`, with it, it was 158 of 158, although the machine was lost in both. With the kept disk a write is on the server's own drives before it is answered. That makes each write slower, and `results/rented-cost-1` says by how much. It is one round each. <!-- not a result: the two rows of the table above -->

That other machine is the third one of `d-makers-1`. After the round it was started once more, its file was read, and it was taken away (`written.txt`). It is one look at one machine, beside the control and uncounted. The newest write that was still there was 20.3 s older than the order to crash.

**How the two of ours failed.** Not by letting a broken machine go on. In both the second Linux came up, looked, refused, wrote down why, and started the server again through its firmware (`console.txt`):

- `d-no-disk`: "the machine is not protected: block boot: its storage server keeps no table of its requests in flight beside what is kept of the machine" (3 of 3 machines).
- `d-no-capture`: "nothing in kept memory says what the machines' processors were doing".

`raise status` had said no before the crash in both, with the part that was missing (`raise-status.txt`).

**The second and the third machine** stood beside the judged one in each of the five, as in `results/rented-2`, and neither may go on. The program in the second is not started again with the machine, so it is SILENT after the crash. The one connection to the third ended. Both are uncounted.

**The makers' build.** `turn-1-plain.txt` has the steps: our own `remove.sh`, a restart, the makers' installer, one more restart. The makers' own list of sums was checked, and `before.txt` says of all five programs that they are the makers' own, byte for byte.

**What it does not show.** One server, small machines, a panic that was ordered. The times hold what this server's firmware takes for a restart, so another server will be quicker or slower.

**The files** are as in `results/rented-2`. `turn-*.txt` is how the server was changed before a control and changed back after it. `line-<name>.txt` has the ten pings before each. `again.txt` is what both judges say today, from the files alone: `python3 tests/rounds/again.py results/rented-controls-2`, with Linux and Go.

**What `verdict.json` is.** In each folder `judged/<n>-panic` it holds the first word of the caller's own program, from before the two judges read the files. After a crash that is `INCOMPLETE` with the reason `recovery_checks_pending`, or `FAIL` when another start of the machine answered (`guest_restarted`). The word of the judges is in `judged/rounds.jsonl` beside it, and in `again.txt` as they give it when they are asked again.
