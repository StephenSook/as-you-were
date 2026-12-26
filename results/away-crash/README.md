# A download goes on when the server that the machine had left crashes

A machine was in the middle of a download and was moved to another server. Then the server that it had left crashed. **With our build the download went on in 3 of 3 rounds, and each byte came. With virtax v0.1.19 alone it was reset in 3 of 3.** Only the outside sends in these rounds. They were played on 25 December 2026, on virtual servers of one computer. <!-- fact: away-crash-ours-59704e324-went-on, away-crash-plain-0.1.19-reset -->

- **Why the crash of a server reaches a machine that is not there any more.** virtax goes on sending what a machine opened to the outside by way of the server on which it was opened, also after a move. So the other end sees no change.
- **A planned restart of that server is another matter: our build does nothing there.** Such a connection can be reset then, with our build as with virtax alone. That is our report to virtax's makers, and they confirmed it ([issue 2172](https://github.com/boxd-sh/virtax/issues/2172)).
- **With virtax alone the server waits 10 s after the panic and then starts again.** The test told it so before the crash, as an operator would. Without that a Linux that panicked stands still, and no server comes back at all. With our build the second Linux begins at once.

| Round | The machine has | Of the bytes that were sent | Nothing new reached the machine for | A reset came | The crashed server's worker ran again |
|---|---:|---:|---:|---|---:|
| `ours-1` | 1,901,568 | 1,901,568 | 3.19 s | no | 10.9 s after the panic |
| `ours-2` | 2,163,712 | 2,163,712 | 3.16 s | no | 6.8 s |
| `ours-3` | 1,753,088 | 1,753,088 | 3.17 s | no | 6.4 s |
| `plain-1` | 945,152 | 1,095,014 | never again | 26.66 s after the panic | 17.0 s |
| `plain-2` | 1,296,384 | 1,446,246 | never again | 26.55 s | 16.9 s |
| `plain-3` | 924,672 | 1,074,534 | never again | 26.25 s | 17.8 s |

A build ran on the other half of the computer's processors. So the times are those of a busy computer and no measurement.

## What happens

- **With virtax alone.** What leads the outside's packets on to the machine is in the memory of the server that crashed, and its new Linux knows nothing of it. The outside's TCP says the lost piece again, after pauses that double each time. The first of these packets that met the new Linux was answered with a reset, by that server itself: its TTL is 64, and what the machine sends arrives with 63. It is the same as after a restart, in issue 2172.
- **The machine is not told.** Its side of the connection stayed open. It still waited for more when the round ended, 26 to 27 s after the reset. What the outside had sent and the machine had not confirmed is lost for it: 149,862 bytes each time.
- **With our build.** The second Linux reads the entries of such connections out of the crashed one's memory and puts them back (`raise-net put`, see [`docs/NETWORK-OBJECTS.md`](../../docs/NETWORK-OBJECTS.md)). No machine was kept on that server, so it brought back its network and nothing else. The silence of about 3.2 s is the outside's own pause: the packets that it repeated after about 0.7 and 1.5 s found no server, and the next one got through.
- **The caller's own connection noticed nothing in any of the six.** It comes in at the machine's public port, and not by way of the server that crashed. It was asked all the time and was never silent for more than 0.04 s after the crash.

## What was expected, and what came

[`orders.txt`](orders.txt) was public in this repository before the first round, in commit 226fc2323. The lines in it that begin with a time were added while the rounds ran. One practice round of each kind was played before. They count for nothing, and the list says so.

1. "ours: 3 of 3 go on, every byte comes, and no reset. For 1 to 6 seconds nothing new reaches the machine." So it was.
2. "virtax alone: 0 of 3 go on. The server that the machine left has forgotten the connection and resets it when it is back. The machine hears nothing of that and waits on." So it was.

Each round of the list was played once. None broke off.

## How to count again

`python3 tests/rounds/away_crash_sum.py --check results/away-crash/ours-59704e324`, and the same with `results/away-crash/plain-0.1.19`, judges each round again from its raw files, which lie beside each `summary.txt`. What the files are is in [`tests/rounds/README.md`](../../tests/rounds/README.md#a-crash-of-the-server-that-a-machine-left). PASS and FAIL mean the same for both sides: whether the machine has every byte and heard the end. When the outside repeated a packet stands in `capture.pcap`, and the caller's silence in `old.jsonl`. No program counts these two.

## What this does not show

- A connection on which the machine sends, too. Then a packet of the machine itself can put back what the crash took, as virtax's makers say of a restart in issue 2172.
- A server that other machines were on as well, or one with many such connections.
- Real servers. These are virtual ones, and the crash is a planted panic of Linux.
- How long such a connection may have been silent before the crash. Here it was in use all the time.
