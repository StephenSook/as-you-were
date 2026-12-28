# After an error of the hardware nothing goes on

Thirteen rounds on virtual servers on 26 and 27 December 2026: twelve with a build made after the release, 305660564 (a lab commit, not public under this id, [its id here](../../docs/COMMITS.md)), and one with the release de53afe1b beside them. None of them is counted: they say what happens, and not how often. Two of the twelve have no verdict. I repaired the test and played both again. One more was played twice, because my test and what I had expected were wrong the first time (below). <!-- not a result: uncounted rounds, tests/rounds/died.py -->

The release goes on with the machines after a processor reported that its state is damaged ([what I saw](../machine-check/README.md)). The later build looks at what ended Linux before anything goes on. When it sees that it was an error of the hardware, no machine and no connection goes on. The server starts again, and its machines start from their disks. `raise status` says why.

In each round server 3 had four machines, and four more ran on another server. Those four went on in every round. I had written down what I expected of each round before the first one began (`orders.txt`, and `orders-2.txt` for the rounds that I played again). The two rounds in which the program ends just as the server crashes had a list of their own each, and these lists are not in this folder.

| Round | What ended Linux on server 3 | Its four machines | What the server said of the hardware | No answer from them for |
| --- | --- | --- | --- | --- |
| `red-hardware-1`, the release | a processor reports that its state is damaged | 4 went on. They should not | nothing | 9.0 to 9.2 s |
| `ours-hardware-1` | the same | 0 went on, 4 started from their disks | "an error of the hardware ended the dead Linux (machine check)" | 22.0 to 22.3 s |
| `ours-hardware-2` | the same | 0 went on, 4 started from their disks | the same | 16.8 to 17.4 s |
| `ours-firmware-1` | the words with which Linux ends when the firmware reports a fatal error (GHES) | 0 went on, 4 started from their disks | "an error of the hardware ended the dead Linux (GHES: Fatal hardware error)" | 24.8 to 24.9 s |
| `ours-nmi-1` | an NMI that Linux does not know | 4 went on | "what ended the dead Linux is not known: it ended for an NMI, which can be a person's order or an error of the hardware" | 6.2 to 6.3 s |
| `ours-interrupt-1` | a wrong write in an interrupt | 4 went on | nothing | 4.3 to 4.5 s |
| `ours-stack-1` | a full kernel stack | 4 went on | nothing | 7.3 to 9.2 s |

<!-- not a result: uncounted rounds. Two builds ran on the same computer beside each of them, so these times are no measurement -->

Each of these seven crashes ended as I had expected. A line that each machine had put on its disk before was there afterwards, also in the machines that had started again.

**Both builds in one table,** with the two rounds of [`machine-check`](../machine-check/). Each crash was one of a server with four machines.

| Build | What ended Linux | Crashes | Machines that went on |
| --- | --- | --- | --- |
| the release de53afe1b | a processor reports that its state is damaged | 3 | 12 of 12. They should not |
| 305660564 | the same | 2 | 0 of 8 |
| 305660564 | the words of a fatal error from the firmware | 1 | 0 of 4 |
| 305660564 | an NMI that Linux does not know, a wrong write, a full stack | 3, one of each | 12 of 12 |

<!-- not a result: sums of the uncounted rounds above and of the two of machine-check -->

**A broken page in the memory of a machine.** In these two rounds server 3 had a fifth machine, and QEMU reported an error in one page of it. No page was really broken. <!-- not a result: two uncounted rounds -->

| Round | What was reported | The five machines of server 3 | What the server said of the hardware | No answer from the four with a caller for |
| --- | --- | --- | --- | --- |
| `ours-words-kernel-2` | the page, in the form that Linux takes for a read of its own | 0 went on, 5 started from their disks | "an error of the hardware ended the dead Linux (machine check)" | 20.6 to 22.0 s |
| `ours-words-read-panic-2` | the page, as read by its own machine. Linux gets over that. A few seconds later the test plants a wrong write in an interrupt | 4 went on. The fifth had ended before that | nothing | 4.1 to 4.3 s |

<!-- not a result: uncounted rounds. Two builds ran on the same computer beside each of them, so these times are no measurement -->

- `ours-words-kernel-2`: Linux wrote "Uncorrected unrecoverable error in kernel context" and ended. So an error in one page of one machine cost all five machines of that server a start from their disks. What virtax says at the fifth machine has the reason in it.
- `ours-words-read-panic-2`, the page: it was reported twice, 3.9 s apart. After the first report my module wrote down that it does not give out the page again. After the second one that machine's program ended. When Linux had crashed and the four others had gone on, four new machines filled the kept region until 119 MiB were left. The 16 pages beside the broken one all had an owner then, and the broken one had none. For this the server was told to promise its kept memory 4 times (`overcommit = 4.0`). Without that there was no room for a new machine. <!-- not a result: one uncounted round -->
- `ours-words-read-panic-2`, the server afterwards: `raise status` says "NOT PROTECTED: 2 pages of the dead Linux' memory were broken, and which memory is broken is not known here". So it has no second Linux until its restart. It was one page, reported twice. <!-- not a result: one uncounted round -->
- `ours-words-read-panic-2`, the machine whose program ended: 1.3 s before the crash virtax already called it stopped, and it stayed so. Its owner started it 84 s after the crash (`vx machine start`). virtax put it on the other server and called it running 4 s later. The owner stopped it and started it again, and virtax called it running after 3 s. My test looked for its program on server 3 only and wrote "it did NOT run within 30 s" both times. That was a fault of the test. Whether the program worked on the other server was not looked at. <!-- not a result: one uncounted round -->

**The first try of these two rounds has no verdict, because my test was wrong.** <!-- not a result: two rounds without a verdict -->

- `ours-words-kernel-1`: Linux itself was to read the broken page and end for it. The test reported the error in a place where this Linux takes every such error for one of a program. So Linux went on and ended only at the panic that the test planted next. All five machines went on, also the one with the broken page. This says nothing about the refusal. <!-- not a result: a round without a verdict -->
- `ours-words-read-panic-1`: the error was reported twice here too, the machine's program ended, and then the test planted a panic. The four other machines went on. The fifth did not: my second Linux wrote `does NOT go on: the crash wrote nothing down about machine`. Whether its owner could start it again was not tried in this round, and it was in two later ones (below). It had no caller, so what its user sees was not looked at. The test then broke off, because virtax had no room for one more machine and the test did not know that answer. <!-- not a result: a round without a verdict -->

**The program of the machine with the broken page ends just as the server crashes.** Two more rounds of `ours-words`, in which the test planted the wrong write in the moment in which that program ended. <!-- not a result: two uncounted rounds -->

| Round | The four other machines of server 3 | No answer from them for | The fifth machine |
| --- | --- | --- | --- |
| `ours-words-read-at-once-1` | 4 went on | 5.0 to 6.2 s | did not go on |
| `ours-words-read-at-once-2` | 4 went on | 4.6 to 4.7 s | did not go on |

<!-- not a result: uncounted rounds. Two builds ran on the same computer beside each of them, so these times are no measurement. A row has the shortest and the longest of the four machines -->

- My second Linux wrote of the fifth machine `does NOT go on: the crash wrote nothing down about machine`, and did not bring it back. `raise status` said "NOT PROTECTED: 2 pages of the dead Linux' memory were broken, and which memory is broken is not known here" (`words.txt`).
- The reason stands in the field `waiting`, which `vx machine get` prints as "Waiting for". It was there 17.3 to 18.0 s after the crash in the first round and 11.2 to 11.3 s in the second: "it ran when this server's Linux ended and did not come back: the crash wrote nothing down about machine 0x3a5b8598b611342e. It is not started from its disks by itself; to give up what it had in its memory, stop it: after that it can be started from its disks".
- So its owner has to stop that machine and then start it. The test did that, with `vx machine stop --force --wait` and `vx machine start`. Its program ran 3.8 s and 6.2 s after the order to start, on the other server.
- The first of the two rounds corrected me, and I do not count it as a proof. I had expected that the machine starts again by itself, and it did not. My test ended with 0 all the same: it took the age of the machine's monitor for the time that the machine had run. I repaired the test and wrote down the new expectation before the second round was played (`tests/rounds/page.py`). <!-- not a result: what was seen and done in two uncounted rounds -->

**A server that keeps only connections.** Server 1 has no machine and keeps the connections of the callers. It died three times (`ours-alone-2`) and was restarted between, because such a server has no second Linux after a crash until its restart.

| What ended Linux on server 1 | My second Linux | What the server said of the hardware |
| --- | --- | --- |
| a wrong write in an interrupt | went on | nothing |
| the same, after the count of machine checks could not be found | went on | "what ended the dead Linux is not known: its count of machine checks cannot be read". `raise status` sends a person to look at the hardware |
| a processor reports that its state is damaged | let nothing go on. The server started again | "an error of the hardware ended the dead Linux (machine check)" |

<!-- not a result: three uncounted crashes -->

One could log in there again 4.8 to 8.4 s after each crash, and virtax's ingress ran. What became of the callers' connections was not looked at. In the first list only the first of the three was played (`ours-alone-1`), because my test had forgotten the restart. The entry `ours/hardware-2` stands in `orders.txt` with the end 1 for this reason alone. <!-- not a result: what was played on server 1 and what was not -->

**The build was installed from its own files first,** on a new server, with `tests/qemu/package.sh` of its own commit (`package.log`). The tests are those of lab commits as well: of 70cda7a75, of 2f44562b5 for the rounds of `orders-2.txt`, and of 2bbce19b6 and fdbff6b6c for the two rounds in which the program ends just as the server crashes. <!-- not a result: names of commits -->

**The look took 0.47 to 0.65 ms** before anything went on. That is `looked_us` in `/keep/raise/wakes.jsonl`, of the ten rounds with a verdict and the four crashes of server 1. <!-- not a result: fourteen crashes on virtual servers that share a computer with builds -->

**With virtax v0.1.19 alone** the server also starts again after such an error, and its machines start from their disks. 0 of 8 went on in two runs ([`planted-faults`](../planted-faults/README.md)). So the later build does here what virtax does by itself. <!-- fact: planted-faults-plain-hardware-went-on -->

**What this does not show.**

- What a real error does. QEMU reported the errors, and the hardware below was whole. For the words of the firmware a module of mine wrote them and ended Linux: these virtual servers have no such firmware.
- That every error of the hardware is seen. The words are those of Linux 7.0, and [the limits](../../docs/LIMITS.md#an-error-of-the-hardware) name the ones that only a test has read.

| File | What it is |
| --- | --- |
| `orders.txt`, `orders-2.txt` | The two lists of rounds, each written before its first round, with what I expected, and below it how each one ended |
| `package.log` | The installation from the build's own files |
| `words.txt` | For each round: what the dying Linux wrote of its end, what the Linux after it said of that, and `raise status` after the round |
| `*.tar.xz` | All files of a round, as in [`machine-check`](../machine-check/). `ours-alone-1` and `ours-alone-2` are server 1 |
