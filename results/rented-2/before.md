# Plan of three more crashes of the same rented server, with the release that is handed out, written down before the first one

This page is a plan. It says nothing about how the rounds end. `order.txt` has the names and the seeds. `what.txt` names the release and the commit of the judges, and is written when the release is there. All three files are committed before the first crash of the series.

**What is played.** A rented server (`server-a`: AMD EPYC 4245P, 6 cores, 32 GiB, two NVMe drives as RAID 1, Ubuntu 24.04) runs one machine that was made with `vx`, and it alone is judged. A second machine stands beside it (below). A second rented server, `server-b`, is the caller and starts the judge. Each round is `tests/rounds/run.py --rig metal --suite A --rounds 1 --takeover` with the seed of its line in `order.txt`. It plays three cases in an order that comes from the seed: no crash at all, a planned restart of the machine, and a real panic of the server's Linux (sysrq c).

**Why again.** `results/rented-1` was played with an older release, 35828c8be. What is handed out has changes in programs that run in a crash. So it is crashed anew, by the same rules, and no number of the older series is used here.

**What judges.** `tests/rounds/judge.py` and `tests/rounds/recheck.go`, two programs in two languages. Both are byte for byte those of `results/rented-1`, and so are their rules and `tests/metal/clocks.py`. What counts is that both say PASS for the panic, and in the same round PASS for the machine without a crash and FAIL for the machine that was started again.

**What is not the same as then.** The caller and the program that drives a round are newer than those of `results/rented-1` (`witness.py`, `run.py`, `faults.py` and `virtax.py` in `tests/rounds`). From the seeds of `order.txt` both make the same rounds. Two things differ that can be seen here:

- When a machine began anew, the caller waits until its two old connections are closed, now up to 130 s and then up to 60. Linux sends again after a pause as long as all pauses before it, at most 120 s, and a real server needs about 90 s for a new start, so 60 s could be too short. In the three controls of `results/rented-controls-1` both connections were closed at most 33 s after the machine answered again, so there the longer wait would have changed nothing. A round that goes on after its crash does not come to this wait.
- When a part of the caller ends with an error, it writes that down in a file of its own.

A third difference is on the server: in `results/rented-1` the judged machine was alone there. Now a second one is beside it, in every round of this series and of the controls.

**A second machine, and what it is asked.** The caller of a round asks over a few connections. One processor of the machine could stand still, or one queue of its card, and a round would not show it, because the others do the work. `tests/rounds/deaf.py` of the commit in `what.txt` asks for both. A program in the machine counts on each of its processors with that processor's own timer, and 16 new connections for each processor reach every queue of the card. `server-b` asks every 10 seconds, from at least two looks before the order to crash until 66 seconds after the crash.

It has a machine of its own, because there is no room for it in the judged one: `run.py` starts that one again about 14 seconds after the crash, or some seconds before it, and that belongs to the round. So nothing in the judged machine is changed. The second one has the same image, 2 processors and 512 MiB, is made with `vx` before the order to crash, and is taken away after the round.

- Its word (WHOLE, STARTED ANEW, SILENT, WAS SILENT, HALF DEAF or INCOMPLETE) stands in the table of the rounds in a column of its own, for every round and whatever it is.
- It is true of the second machine, and not of the judged one. It is not one of the judges. No word of it changes a word of theirs, and none of theirs changes one of its.
- Without WHOLE in all three rounds this page will not say that every processor and every queue of a machine went on.
- If it says anything but WHOLE in one of the three, the server stays as it is until somebody has looked why, and only then the next round is played.
- What it costs: the server keeps and brings back two machines instead of one. In the trials of `trials.txt` the one long wait of the comeback was 3.3 s with one machine (`long-1`) and 3.3 s with eight (`long-2`). Beside the judged machine two processes wake ten times a second each. `trials.txt` has the time of the uncounted round with it beside the one without it.

**What came before.** Before the first order there were uncounted trials on this server, most of them with builds before that of `what.txt`. `trials.txt` names each of them with its build and its end.

**How many.** Three rounds in a row, in the order of `order.txt`. All three are shown, whatever they say. A round counts from the moment in which its order to crash is written into `log.txt`. If one fails or breaks off, it stays in the list with its reason, the others are still played, and none is made again or added in its place. One that ends because of our own script, and not because of the server, is called "not valid, our script", and that too stays in the table and is not replaced. If vx does not come back before any crash was ordered, the round is INCOMPLETE. It stays in the list with that reason, it does not count as a round in which the machine went on, and it is not replaced. If the reason is a fault in As You Were itself, the series may end there. Then the rounds that were not played are named as not played, with the reason, and what was played stays as it is. The round in which the fault showed counts as it was judged. If a repaired build is played later, it gets a series of its own from the first round on, and this one stays beside it. This run is the result.

**A script of ours beside the judges.** Beside the two judges a script of ours asks whether the round is of the named build and was played after its written order. If it says no, the series stops, and the round is listed as not valid with the reason. It counts as a round in which the machine was not shown to go on, it is not played again in its place, and a FAIL of a judge stays a FAIL whatever the script says. The series stands still until somebody has looked why. Then the rounds after it are played.

**What has to be so before each round.** The script checks it and stops if it is not so:

1. The four programs of virtax and the five of As You Were are byte for byte those of the release's package.
2. `raise status` says yes, and a second Linux is loaded. The server's own unit loaded it, no hand did.
3. No machine is there before the two of the round are made, both nodes are alive, the two drives are equal and not being compared.
4. The clone on `server-b` is the commit of `what.txt`, without a change. The caller there can log in to `server-a` with its own key, and the file with that key is written out to the drives.
5. The firewall has its usual rules, and nothing of an earlier trial is left.
6. The kept region has at least 5 GiB free, five times the memory of the two machines of a round. A round whose machine could not have fitted would be INCOMPLETE. `before.txt` has the module's own count.

Before the first order there is one more condition, for the computer that starts the series and records the console: ten pings from it to each of the two servers come back, all of them, and half of them within 200 ms. If not, the series does not begin yet. This is a condition for beginning and never one for judging: after the first order it is not looked at again, and what the judges hold a round to stays as it is. `line.txt` has the ten.

**Between two rounds.** The second Linux is restarted with `systemctl reboot`, as a person would do it. The server then comes up in its usual way. Nothing is installed or repaired in between.

**The clocks.** The machine writes its own clock into each answer, and `server-b` notes with its own clock when it asked and when the answer came. An answer cannot leave before its question or after it has come, so each exchange says between which two values the difference of the two clocks lies. One difference has to fit all exchanges of a round, from before the crash until after it; two good clocks may drift apart by 100 millionths of the time. If none fits, one of the clocks was wrong or set, and an answer that came too early could hide in it: the round is then called INCOMPLETE, whatever the judges say. If one fits, a second computer has seen that the machine's clock counted the time in which it stood still. `tests/metal/clocks.py` looks at this after each round. It is not one of the judges.

**What is measured beside it, and does not count.** `server-b` pings `server-a` every 20 ms. The serial port of `server-a` is recorded from outside, because the judges need to see the panic. The recording costs the comeback about 0.15 s, measured in one pair of trials. It stays on, and the times of the rounds hold it. The console and the log of the steps are also written down with the time of each piece, by a second reader of these two files on the computer that starts the series. It touches neither server.

**Traffic.** Less than 0.1 GB for all rounds together.

**After the three.** The five crashes of `results/rented-controls-2`, on the same server: three with the makers' virtax alone and the seeds of these three rounds, then one with each of two parts of our build taken away. They are in the same commit as this plan, and every one of them counts too. Between the crashes, on the same server, something is measured in which nothing crashes and which is no part of these eight: `results/rented-cost-1/before.md`.

**After all eight: four crashes with another question.** With the same release, on the same server, `tests/rounds/traps-crash.sh` makes eight machines at once. In each, both processors set a hardware breakpoint again and again and count whether it answers every time, 10,000 turns of about 13 ms. The server crashes some seconds after the last one is protected, so they go on counting for almost two minutes after the comeback. 180 s after it each machine is asked what it missed. Three crashes are plain. In the fourth, one write is left out on purpose in turn 4000 of the last machine, and the answer has to name that machine and that turn, or it proves nothing about the other three. All four are shown, in this order, whatever they say, and none is made again. One that ends because of our own script, and not because of the server, is called "not valid, our script" here too, and is not replaced. No judge of the rounds above has a word in them. They are the last thing on the server: if the time that is left does not allow all four, the ones not played are named as not played.
