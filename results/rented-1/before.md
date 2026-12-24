# Plan of three crashes of a rented server, written down before the first one

This page is a plan. It says nothing about how the rounds end. `order.txt` has the names and the seeds. `what.txt` names the release and the commit of the judges, and is written when the release is there. All three files are committed before the first crash of the series.

**What is played.** A rented server (`server-a`: AMD EPYC 4245P, 6 cores, 32 GiB, two NVMe drives as RAID 1, Ubuntu 24.04) runs one machine that was made with `vx`. A second rented server, `server-b`, is the caller and starts the judge. Each round is `tests/rounds/run.py --rig metal --suite A --rounds 1 --takeover` with the seed of its line in `order.txt`. It plays three cases in an order that comes from the seed: no crash at all, a planned restart of the machine, and a real panic of the server's Linux (sysrq c).

**What came before.** Trials with older releases, on the same server and with the same script. They are not part of this series and no number of them is used. With the release of `what.txt` there may be trials too, before the first order: `trials.txt` then names each of them with its end.

**How many.** Three rounds in a row, in the order of `order.txt`. All three are shown, whatever they say. A round counts from the moment in which its order to crash is written into `log.txt`. If one fails or breaks off, it stays in the list with its reason, the others are still played, and no fourth is played in its place.

**What has to be so before each round.** The script checks it and stops if it is not so:

1. The four programs of virtax and the five of As You Were are byte for byte those of the release's package.
2. `raise status` says yes, and a second Linux is loaded. The server's own unit loaded it, no hand did.
3. No machine is there, both nodes are alive, the two drives are equal and not being compared.
4. The clone on `server-b` is the commit of `what.txt`, without a change.
5. The firewall has its usual rules, and nothing of an earlier trial is left.
6. The kept region has at least 5 GiB free, ten times the memory of the one machine of a round. A round whose machine could not have fitted would be INCOMPLETE. `before.txt` has the module's own count.

**Between two rounds.** The second Linux is restarted with `systemctl reboot`, as a person would do it. The server then comes up in its usual way. Nothing is installed or repaired in between.

**The clocks.** The machine writes its own clock into each answer, and `server-b` notes with its own clock when it asked and when the answer came. An answer cannot leave before its question or after it has come, so each exchange says between which two values the difference of the two clocks lies. One difference has to fit all exchanges of a round, from before the crash until after it; two good clocks may drift apart by 100 millionths of the time. If none fits, one of the clocks was wrong or set, and an answer that came too early could hide in it: the round is then called INCOMPLETE, whatever the judges say. If one fits, a second computer has seen that the machine's clock counted the time in which it stood still. `tests/metal/clocks.py` looks at this after each round. It is not one of the judges.

**What is measured beside it, and does not count.** `server-b` pings `server-a` every 20 ms. The serial port of `server-a` is recorded from outside, because the judges need to see the panic. The recording costs the comeback about 0.15 s, measured in one pair of trials. It stays on, and the times of the rounds hold it.

**Traffic.** Less than 0.1 GB for all rounds together.

**After the three.** The controls of `results/rented-controls-1`, on the same server with the same crash.
