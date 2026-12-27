# Three crashes of the rented server with the release

Played on 26 December 2026 as `before.md` says, which was public before the first order to crash, with the seeds of `order.txt`, the package and the judges of `what.txt`, and after the trials of `trials.txt`. All rounds that were ordered are here, and one more that does not count.

**What was done.** The build is de53afe1b, the release. It was installed on the server from its package with its own installer. Its own unit loaded the second Linux at each start. In each round three machines made with `vx` ran on the server. The first counted, wrote each number to its disk and answered a caller on another server, over connections that stayed open. It alone is judged. Then the running kernel was made to panic. The judges asked whether the same machine went on with the same connections, the same memory and every confirmed write.

| Round | Both judges | The caller heard nothing for | After the order to crash a new connection was answered in | Second machine, new connections | Third machine, one old connection | It heard nothing for | Its last answer after the order to crash | Its confirmed writes on the disk |
|---|---|---|---|---|---|---|---|---|
| e-1 | PASS | 3,367 ms <!-- fact: rented-3-silence-e-1 --> | 2,540 ms <!-- fact: rented-3-new-e-1 --> | WHOLE, 256 of 256 | WENT ON | 3,430 ms <!-- fact: rented-3-old-wait-e-1 --> | 614.8 s | 658 of 658 |
| e-2 | PASS | 2,036 ms <!-- fact: rented-3-silence-e-2 --> | 2,529 ms <!-- fact: rented-3-new-e-2 --> | WHOLE, 224 of 224 | WENT ON | 3,450 ms <!-- fact: rented-3-old-wait-e-2 --> | 614.3 s | 662 of 662 |
| e-3 | PASS | 1,860 ms <!-- fact: rented-3-silence-e-3 --> | 2,529 ms <!-- fact: rented-3-new-e-3 --> | WHOLE, 224 of 224 | WENT ON | 3,401 ms <!-- fact: rented-3-old-wait-e-3 --> | 615.0 s | 663 of 663 |

<!-- not a result: the last five columns are of the two uncounted machines, `deaf.txt`, `old.txt` and `longest-wait.txt` -->

In 3 of 3 crashes the machine went on. <!-- fact: rented-3-went-on-metal-de53afe1-de53afe1 --> All 1,388 writes that had been confirmed before the crashes were on the disk afterwards. <!-- fact: rented-3-confirmed-before-on-disk-metal-de53afe1-de53afe1 --> The seed of a round says who speaks first. In e-1 and e-3 it was the caller, in e-2 the machine.

**The longest waits.** The caller of the judged machine heard nothing for 3,367 ms at the longest, and the one of the third machine for 3,450 ms. <!-- fact: rented-3-longest-wait-judged, rented-3-longest-wait-third --> So a client that is to live through such a crash has to wait for longer than that.

**Why the waits differ, although the server did not.** In all three rounds the server's network was there 1,829 to 1,852 ms after the crash path told the other processors to stop, and the judged machine went on 1,837 to 1,861 ms after it. <!-- not a result: added up from `two-seconds.txt` --> What a caller waits beyond that comes from both ends of its connection:

- **TCP repeats a lost question after pauses that double.** In e-1 the caller repeated its question 0.21, 0.42, 0.84 and 1.68 s after the last answer. All four came to a server that was not back yet. The machine's own repeat reached the caller at 2.33 s, so the way was open then. But the caller's next repeat was due at 3.35 s, and that one was answered. <!-- not a result: read out of `e-1/judged/1-panic/packets.pcap` --> In e-3 the answer came at 1.86 s, after the repeat of 1.67 s and long before the next one was due. In e-2 the machine speaks first. The third machine is asked one question at a time. I think that its waits ended as the one of e-1 did, but its packets were not recorded.
- **A server does not fall silent all at once.** In e-1 the caller got no more answers and the pings were lost, while two more packets of the machine still came, 40 and 205 ms later. In e-2 the machine's answers stopped, and the pings were answered for another 0.12 s. The processor that crashes writes its last words to the serial console before it tells the others to stop. Most likely what fell silent early was what this processor had to do. I read that from the times and did not look for it in the server. <!-- not a result: read out of packets.pcap and second-ruler.txt -->

`two-seconds.txt` takes the three silences apart. In e-1 a ping was lost before the stop, so there the latest moment of the stop comes from the first ping that was heard again.

**The second machine.** `tests/rounds/deaf.py` asked it over new connections alone, 16 at a time for each of its two processors, until more than a minute after the crash. In all three rounds both processors counted on, each connection was answered, and it was the same start of the machine as before. So every processor and every queue of a machine went on here. It is not the judged machine, and `deaf.py` is not one of the judges.

**The third machine.** It was asked over one connection that was opened before the crash and never again, ten times a second, and each tenth question was a write that is on the disk before its answer. In all three rounds that connection was still answered 600 seconds after the comeback. Each had one long wait, the one of the comeback. After it no two answers were more than 0.11 s apart. <!-- not a result: `old.txt`, uncounted --> The page of `results/rented-2` gives the time that one question took, which is about 0.1 s shorter than the time without an answer here.

**When each processor stopped.** `stops.py` read all 12 processors in each round (`late.txt`). Each had stopped before the copying of the machines' state began, the last one 1.0 ms before it. <!-- not a result: `late.txt` of each round -->

**What each round shows beside the crash.** Without a crash the judges say PASS, and after a planned restart of the machine they say FAIL, as they must. The clock of the machine and the clock of the caller fit in each round (`clocks.txt`). A script of mine beside the judges says of each that it is of the named build and was played after its written order (`mine.txt`).

**The round that does not count** is `first-3`, played before the three to see that release, judges and console work together. Its files are in `first-3/first-3`. Both judges say PASS, the caller heard nothing for 1,887 ms, the second machine was WHOLE and the third one WENT ON. <!-- not a result: uncounted --> After its judges had said their word I also looked once at the clock of the server's processors.

**The computer that gave the orders** also recorded the console, and it was not idle all the time. For about two minutes at 10:04 UTC, before e-1, and from about 10:25 to 10:30 UTC, after the judges had said their word on e-2, other work ran on it. It can have made the times in the console's recording late there. The callers, the judges and the pings ran on `server-b` and not on it. <!-- not a result: from my own notes -->

**A third count.** [`tests/second-count`](../../tests/second-count/README.md) was written apart from both judges, before these rounds. From the raw files alone it also says `WENT ON` for each of the three: `python3 tests/second-count/count.py --table results/rented-3/e-?/judged/?-panic`, with Python 3.12 on any computer.

**The script that plays a round** is `play.sh`, on the computer that starts the series. It is no judge and is not in this repository. It was the same in all four rounds, SHA-256 `dad42f7ba2609fbe27210a1a1de4277f404f9c151a3e76bd80e9790cfe882200`.

**What did not come back.** The graphics part inside the server's processor (PCI `1002:13c0`, driver `amdgpu`) has no driver in the second Linux, as in `results/rented-2`. Its driver writes "Fatal error during GPU init" in each round (`console.txt`).

**After the three** came one crash with eight machines, `results/rented-traps-2`. These five are all crashes of the server with this build that were ordered until then, and none broke off. There were no controls with this build beyond those in each round: the crashes without my parts and with virtax alone are those of `results/rented-controls-2`, with the build before it.

**What it does not show.** One server, one kind of processor (AMD EPYC 4245P), one kernel, small machines, a panic that was ordered. No hang, no lost power, no broken drive. The caller was in the same data centre. The server had been restarted before each round, so nothing here was old. Recording the console from outside costs about 0.15 s and is part of each time. <!-- not a result: one pair of trials, see before.md -->

**The files.** `log.txt` all steps with their time. `orders.jsonl` each order to crash, written before it. `again.txt` what both judges say today, from the files alone: `python3 tests/rounds/again.py results/rented-3`, with Linux and Go. `two-seconds.txt` what the silences were made of, `python3 tests/rounds/two_seconds.py results/rented-3`, with Linux, and `longest-wait.txt` the longest wait of both connections, `python3 tests/rounds/longest_wait.py results/rented-3`. In each round: `judged/` what the caller wrote, byte for byte; `deaf.jsonl` each look at the second machine; `old-connection/` each answer of the third; `late.txt` when each processor stopped; `console.txt` what the server said on its serial port, recorded from outside; `before.txt` and `after.txt` the server's programs, drives, firewall and kept region; `raise-status.txt` that it said yes before the crash. In `judged/<n>-panic`, `verdict.json` holds the first word of the caller's own program, from before the two judges read the files. The word of the judges is in `judged/rounds.jsonl` beside it.
