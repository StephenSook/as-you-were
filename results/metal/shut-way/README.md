# A way that stayed shut for 13 seconds, and only sometimes

These rounds are trials of As You Were itself on a real server, not counted ones. They show a fault that no virtual server had shown, how it was found, and what repairs it.

**What was seen.** After a crash the machine went on after 2.0 s, as in every other round. Its caller heard nothing for 13.2 s. The next rounds with the same programs were silent for 2.3 to 3.4 s. The judge lets such a round pass, because nothing was lost and 13 s are less than its limit. A person at the other end would have seen a dead connection.

**How it was looked for.** Ideas first, each with a test that could end it: the provider's gateway had forgotten the server's address (no: a round without any machine answered after 2.0 s). A queue of the machine's network device was not read any more (no: 60 of 60 quiet connections were answered). The server's own firewall dropped the packets (no: it wrote none down). Then a small program in the second Linux wrote down every packet on every network device between the card and the machine, and one round after the other was played until it happened again. That was `k1`.

**What it was.**

1. The second Linux makes a pair of network devices, `vx-ing` for the server and its other end for virtax's ingress node. The kernel gives `vx-ing` a random hardware address. The first packets pass, and the ingress node notes that address.
2. A moment later udev, a part of Ubuntu that knows nothing of this, gives `vx-ing` its lasting address, as Ubuntu does with each such device (`MACAddressPolicy=persistent`). The ingress node is not told.
3. From then on the ingress node sends to the old address. Linux drops a packet that is for another address, without a word.
4. As soon as the machine sends anything, the server asks for the ingress node, and that question carries the new address. Then all is well again. So it is seen only when the machine's first answer got through before step 2 and the machine has nothing more to say. In `k1` the way stayed shut until virtax's own services asked, 9 s later.

| Round | What was changed for it | The address changed at | Packets of callers dropped for the old address | The way was open again |
|---|---|---|---|---|
| `k1` | nothing | 1.649 s | 60, from 2.877 to 6.205 s | at 10.922 s, by virtax's services |
| `k2` | nothing | 1.703 s | 0 | at 1.728 s, by the machine |
| `k3` | nothing | 1.694 s | 0 | at 1.754 s, by the machine |
| `u1` | the gateway's address given at once | 1.673 s | 65, from 1.678 to 1.757 s | at 1.763 s, by the machine |
| `u2` | the same, and udev told to leave the device alone | **never** | **0** | it was never shut |

| `q1` | the control of the repair: the network's part asks its neighbours 20 times a second, and is not repaired | 1.684 s | 96, from 1.700 to 9.521 s | at 11.030 s, by virtax's services |
| `q2` | the same, with one caller | 1.679 s | 0 | the first answer came after the change |
| `r1` | asks 20 times a second, **and is repaired** | **never** | **0** | it was never shut |
| `r2` | the same, with one caller | **never** | **0** | it was never shut |
| `r3` | the same, with callers that are never silent | **never** | **0** | it was never shut |

The times are seconds since the second Linux began, which is about one second after the crash.

**What it shows.** Where the packets went, device by device (`passed.txt`), and that it is udev that changes the address: told not to, it does not. In three more rounds like `u2` it did not either; in those no caller was asking, so they are not here.

**The repair.** The second Linux gives `vx-ing` the hardware address that it had before the crash, by name (commit 78d06d4f8). Linux then says that somebody has set it, and udev leaves such an address alone. The rounds `q1` to `r3` play the worst case on purpose: callers that hear the first answer after the crash and then say nothing for 5 s, so that nothing opens the way for them. In `q1`, without the repair, the next answer took more than 0.5 s for 29 of 30 callers, and up to 16.6 s. In `r1`, with it, it took 25 to 37 ms for all 30. The two programs differ in the repair alone. In both, the server asks for the hardware address of the provider's gateway 20 times a second and no longer once (commit e798d1dbd), so that it hears the answer sooner.

**What it does not show.** `q2` had no callers in the way when the address changed, so it shows nothing for or against the repair: the fault needs an answer that leaves before the change. The repaired programs were played three times, by one caller or thirty, on one server. The first round with 13.2 s had no captures. It looks the same from outside, and that is all that can be said of it. The quicker the first answer gets through, the likelier this is, so a repair of the network that saves time would have made it more frequent.

**The files.** `round.txt` what was played, `passed.txt` the packets, `link.txt` the hardware addresses over time, `asked.jsonl` what each caller waited for: number of the connection, its port, number of the question, when it was asked, how long the answer took in ms, whether it was the right one, the machine's clock. Addresses are words here: `caller`, `server`, `machine`. The hardware addresses that are left were made up by Linux or by virtax. The captures themselves are left out because they hold the addresses of strangers; `rig/passed.py.txt` is what made the texts out of them, and `rig/shutway.py.txt` works the table out from the texts (`check.sh`).

In `u1`, `u2` and `q1` to `r3` the callers sat at a computer at home whose own line broke off now and then, so a wait of 3 to 4 s there says nothing about the server. What passed on the server does. The texts of `r1` and `r3` end after 7.8 s and 2.02 s of the second Linux, because more of them would be too large to keep here. The whole captures, until 16.2 to 17.7 s, hold no dropped packet of a caller either.
