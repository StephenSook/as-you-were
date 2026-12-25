# A test server with virtax alone that stopped answering, and no crash was asked for

One round of `./try` on one of GitHub's public computers: run 51476887670, job `look (3)`, 24 December 2026. The server is a virtual computer in that virtual one, whose processor is an AMD EPYC 7763. On the server ran virtax v0.1.18 as its makers publish it. Nothing of ours was on it: `./try` of that day played no other half. <!-- not a result: which round this is -->

1. The caller got 27 answers over one connection, each within 8.6 to 213.5 ms (`caller.jsonl`). The last one came 2.7 s after it had connected. <!-- not a result: counted in the files of this folder -->
2. Its next question left 0.05 s later. In `packets.txt` it goes out on the bridge and on the server's own network card, and so do its 11 repeats in the 247 s after it. No packet of this connection came back from the server, not even a confirmation. <!-- not a result: counted in the files of this folder -->
3. No crash had been asked for. The server's console says nothing after the login prompt but one line of KVM about a register, 19.9 s after its start. <!-- not a result: a time on the console -->
4. `./try` waited, said `INCOMPLETE ... the machine did not go on answering before the crash`, and did not count the round (`meta.json`).

It shows that a test server on such a computer can fall silent with nothing of ours in it. It does not show why. Whether the server's Linux still ran is not known: it was not asked. It is one round and no rate.

It has been seen with our build too: `rounds.txt` lists every public round of `./try` until that day.

| Processor | virtax alone: a machine answered | of these silent before a crash was ordered | our build: a machine answered | of these silent |
|---|---|---|---|---|
| AMD EPYC 7763 | 19 | 1 | 7 | 2 |
| AMD EPYC 9V74 | 27 | 0 | 17 | 1 |
| AMD EPYC 9V45 | 8 | 0 | 6 | 0 |
| Intel | 9 | 0 | not played | |
| Together | 63 | 1 | 30 | 3 |

<!-- not a result: the table counts the lines of rounds.txt -->
So it may come more often with our build. That is not decided. Two things differ between the sides, and neither is shown to be the reason: our build answers more slowly on such computers, so its caller waits longer before the crash is ordered, and 36 of the 63 were with virtax v0.1.18, while ours were all with v0.1.19. <!-- not a result: counted in rounds.txt --> In one of the three (run 51678261218, job 44) the machine's Linux had still confirmed the caller's last question, and its program did not answer it. So these need not have one cause. The three rounds with our build kept no log of the machine's monitor.

What came out of the rounds with our build in which a crash was played, the lost one too, is in [`results/github-ours`](../github-ours/README.md).

`packets.txt` is what `tcpdump -i any` wrote about TCP on the computer outside the server, and of that only the caller's connection. The full lines are kept, each packet twice: once at the bridge, once at the server's card.
