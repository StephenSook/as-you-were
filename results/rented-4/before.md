# Plan of a long series of crashes of the same rented server, under load and at drawn moments, written down before the first one

This page is a plan. It says nothing about how the rounds end. `order.txt` has all 100 rounds with their seeds, loads and waits, and `practice/order.txt` the four before them. `what.txt` names the release, the commit of the judges and the SHA-256 of the program of the loads. `count.py` counts the rounds by the rule below. `raw.py` packs the large files of each round into one archive with a checksum for every file, and unpacks them for the unchanged judges. All files are committed before the first crash of the series.

**What is asked.** In `results/rented-3` the same build was crashed three times on this server, with little else running, always soon after the machines were made. (The raw files of `results/rented-2`, `results/rented-3` and `results/rented-traps-2` are published with the release. On this branch only their plans can be read.) Here the server works while it crashes, and the moment of the crash is drawn. How often does the judged machine go on?

**What is played.** It is the server of `results/rented-3` (`server-a`), with the release that `what.txt` names, and the same caller (`server-b`). Each round is `tests/rounds/run.py --rig metal --suite A --rounds 1 --takeover`, as there: no crash at all, a planned restart of the machine, and a real panic of the server's Linux (sysrq c), in an order that comes from the seed. The two judges are byte for byte those of `results/rented-3`, and so are `run.py`, `witness.py`, `faults.py`, `virtax.py`, `deaf.py`, `clocks.py` and `tests/metal/server.sh`.

**The loads.** The 100 rounds are 25 blocks of four. Each block has each load once, in an order that was drawn.

- `idle`: nothing beside the judged machine and the one of `deaf.py` (below).
- `net`: two more machines on one network of virtax, both on this server. One sends numbered blocks of 64 KiB to the other over one connection, as fast as it can. The other looks at every byte and answers each block with its number. The connection is never opened a second time.
- `disk`: one more machine. It gets one number after the other from `server-b` over one connection, writes each to its disk with O_DSYNC, and confirms it only then. Beside that it writes up to 100 MiB a second to the same disk. At the end it reads all lines again, past its own memory.
- `eight`: six more machines, so that eight run at once. The six count traps, as in `results/rented-traps-2`, with 18,000 turns each.

**The moment.** Two waits were drawn for each round, and they stand in `order.txt`. The load runs for 0 to 300 seconds before the judges' program begins (0 to 60 with eight machines, because the ones that count traps have an end of their own). And when that program orders the crash, the order is held for 0 to 12 more seconds while its numbered requests run. `tests/metal/server.sh` has a switch for that, made for two servers that crash together: it waits until so many are ready. Here a line of ours on `server-b` is the second one. No program of the judges is changed for it.

**One old connection in each ten.** In one round of each ten, which was drawn, one more machine is asked over one connection until 600 seconds after the comeback, as in `results/rented-3`.

**What a round counts as.** It gets one of four words, out of the files that the judges and the others leave, and the rule is written here before the first crash:

1. **Whole.** Both judges say PASS for the panic, PASS for the machine without a crash and FAIL for the machine that was started again. The clocks fit, the caller had no error, the round is of this build and was played after its written order. `deaf.py` says WHOLE of the second machine. The load is right: no block and no confirmed line is missing or wrong, no trap was missed. In each tenth round the old connection went on.
2. **It went on, and a trap was missed.** All of that is so, and one or more of the six machines that count traps missed one. This is counted as a round in which the judged machine went on, and not as a whole one. It has a column of its own and is told in the same sentence as the number of rounds that went on. The series does not stop for it. Our virtual test servers miss such traps too, also without a crash and with virtax alone (`docs/LIMITS.md`). But there is no virtual computer below this server. So the cause of one that is missed here is not known, and it may be ours.
3. **No verdict.** The line of the panic came too late to `server-b`, only because the line of the computer in between stood still, and nothing else is wrong or missing. The four points that have to be so are below, under "A round without a verdict".
4. **Not whole.** Everything else, with what it was. A round whose files give no answer is here too. It is never made again, and none is added in its place.

**What follows a round that is not whole.** The script orders nothing more by itself. We read the files of the round, with the server left as it is, and write down what we found before anything else is ordered. That note is published with the rounds (`looked.txt`). Nothing more is ordered before the owner of this project has read it and said yes to going on after that round, also when the reason lies outside of As You Were. Without that yes the series ends there. Then there are three ways, and no other:

- **The reason is a fault in As You Were itself.** The series ends there, and its rounds stand as they are, this one too. The rounds that were not played are named as not played. A repaired build gets a series of its own from its first round on, and no number of the two is put together.
- **The reason is outside of it:** our script, the recording of the console, a line, the server's hardware. It is named. The round stays not whole, and after that yes the next one is played with the same build. If a script was changed for it, the note says in which line.
- **We do not find the reason.** Then the note says that, the round stays not whole, and after that yes the next one is played with the same build.

The number that a page gives is the number of rounds in which both judges said PASS for the panic, out of all that were ordered and have a verdict. If a round has none, the same sentence says so and gives the number out of all that were ordered too, with that round counted as lost. The rounds that are not whole, and those with a missed trap, stand beside it.

**How many, and what is told if it ends early.** 100 rounds are planned. The result is told at two places that are fixed here: after round 50 and after round 100. If the series ends between them, for whatever reason, the first 50 are the number, and every round after them is shown beside it. If it ends before round 50, that is said, with all rounds that were played. It may end for a reason that has nothing to do with its rounds: the server is rented until a fixed hour, and another build may need it. Then it ends after a whole block, and the page says why.

**Before the first round.** Four rounds of practice, one with each load, by the same scripts (`practice/order.txt`). They are not counted, and `trials.txt` names each with its end.

**What has to be so before each order.** The script checks it, and orders no crash if it is not so: the points of `results/rented-3`, and four more. Every machine of the round is protected. The load runs. And a mark that `server-a` writes to its console is on `server-b` within one second, three times in a row, because the judges need the line of the panic in time. The small questions of the computer in between had their answers within half a second for the last 30 seconds. If one of them is not so, the machines are taken away and the round is begun again later. That crashes nothing, and it is no round.

**What can be lost without a fault of the server.** The console goes through one computer outside. The judges need the moment of the panic, and for them it is the moment at which its line arrives on `server-b`. If the line arrives only after the machine has answered again, they say INCOMPLETE, with the reason `answer_read_late`. If it does not arrive within 20 seconds, there is no crash that they could judge, and the round is not whole. In the ten crashes of this server before this plan the line could have come 2.04 to 3.33 seconds later than it did. <!-- not a result: calculated from the files of rounds that were played before --> We tried that limit on a copy of round `e-1` of `results/rented-3`. There it is 3.29 seconds. With the line 3.28 seconds later both judges said PASS, and with the line 3.30 seconds later both said INCOMPLETE. <!-- not a result: a trial on a changed copy --> On 26 December that computer asked `server-b` 17,974 small questions in one hour, one every 0.2 seconds. 87 answers took more than 2.0 seconds, in six standstills of 2.0 to 10.1 seconds, while it was busy with other work. <!-- not a result: a measurement of that computer's line --> During the series it does no other heavy work.

The number of writes that were confirmed before the panic uses the moment at which that line arrives by way of this computer. So that number can be too large and never too small. Whether the confirmed writes are on the disk does not depend on it: both judges ask that of every write that was confirmed in the whole round.

**A round without a verdict.** So such a round can come, and its rule is written here before the first crash. A round gets this word only if all of this is so:

- Both judges say INCOMPLETE for the panic, with that reason. A fault that they see is a FAIL, also when the line came late, because they make all their checks before they give a word.
- `judge.py` says PASS for the same files when it is asked for all its checks but that one (`others.txt`).
- That computer sends a small question to `server-b` every 0.2 seconds, for the whole series. By the clock of `server-b` none of them came for more than 1.5 seconds when the line of the panic had to come (`line.txt`, `line-gaps.txt`).
- Everything else is as in a whole round.

The round stays in the list, with its reason. It counts neither as one that went on nor as one that did not. No round replaces it. The script goes on after it, and after the third one it stops and we look. If one of these points is not so, the round is not whole.

**If that computer or its line fails in the middle of a round.** Everything but the recording of the console runs on `server-b` and goes to its end there. The files are fetched afterwards, and no crash is ordered for that. The round gets its word from them by the same rule. If a word was written before out of files that had not all come over, it stays beside the new one (`word-1.txt`). A round that has no word is not whole. A round that was ordered and never reached `server-b` is not whole either, although nothing crashed.

**Between two rounds.** The second Linux is restarted with `systemctl reboot`. Nothing is installed or repaired in between.

**What 100 rounds can show.** If all 100 went on, the true share for crashes like these is at least 96.3 of 100, and after 50 of 50 at least 92.8 (Clopper-Pearson, 95 of 100). <!-- not a result: calculated from the number of rounds --> That holds for this one server, for this build, for these loads and for a panic that was ordered. It says nothing about another server, a larger machine, broken hardware, or a crash that came by itself.
