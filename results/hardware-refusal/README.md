# After an error of the hardware nothing goes on

Nine rounds on virtual servers on 26 December 2026: eight with a build made after the release, commit 305660564, and one with the release de53afe1b beside them. None of them is counted: they say what happens, and not how often. Two of the eight have no verdict. <!-- not a result: uncounted rounds, tests/rounds/died.py -->

The release goes on with the machines after a processor reported that its state is damaged ([what we saw](../machine-check/README.md)). The later build looks at what ended Linux before anything goes on. When it was an error of the hardware, no machine and no connection goes on. The server starts again, and its machines start from their disks. `raise status` says why.

In each round server 3 had four machines, and four more ran on another server. Those four went on in every round. We had written down before the first round what we expected of each (`orders.txt`).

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

Each of these seven crashes ended as we had expected. A line that each machine had put on its disk before was there afterwards, also in the machines that had started again.

**Both builds in one table,** with the two rounds of [`machine-check`](../machine-check/). Each crash was one of a server with four machines.

| Build | What ended Linux | Crashes | Machines that went on |
| --- | --- | --- | --- |
| the release de53afe1b | a processor reports that its state is damaged | 3 | 12 of 12. They should not |
| 305660564 | the same | 2 | 0 of 8 |
| 305660564 | the words of a fatal error from the firmware | 1 | 0 of 4 |
| 305660564 | an NMI that Linux does not know, a wrong write, a full stack | 3, one of each | 12 of 12 |

<!-- not a result: sums of the uncounted rounds above and of the two of machine-check -->

**Two more rounds have no verdict, because our test was wrong.** They were about a broken page in the memory of a fifth machine on server 3. <!-- not a result: two rounds without a verdict -->

- `ours-words-kernel-1`: Linux itself was to read the broken page and end for it. The test reported the error in a place where this Linux takes every such error for one of a program. So Linux went on and ended only at the panic that the test planted next. All five machines went on, also the one with the broken page. This says nothing about the refusal. <!-- not a result: a round without a verdict -->
- `ours-words-read-panic-1`: a machine read its own broken page, and Linux survived that. Our module wrote down that it does not give out the page again. The error was reported a second time 3.9 s later, and that machine's program ended. Then the test planted a panic. The four other machines went on. The fifth did not: our second Linux wrote `does NOT go on: the crash wrote nothing down about machine`. The cluster still called it "running" at the end, while that server ran four machines. Whether it starts again by itself later, no file of the round says. It had no caller, so what its user sees was not looked at. The test then broke off, because virtax had no room for one more machine and the test did not know that answer. <!-- not a result: a round without a verdict -->

**A server that keeps only connections.** After `ours-hardware-2` the same was to be tried on server 1, which has no machine and keeps the connections of the callers. It was to die three times. The first time was a wrong write in an interrupt, and it went on and said nothing of the hardware, as expected (`ours-alone-1`). Such a server has no second Linux after a crash until its restart, and our test had forgotten that restart. So the two others were not played: a crash after which the count of machine checks cannot be read, and the error of the hardware. The entry `ours/hardware-2` stands in `orders.txt` with the end 1 for this reason alone. <!-- not a result: what was played on server 1 and what was not -->

**The build was installed from its own files first,** on a new server, with `tests/qemu/package.sh` of its own commit (`package.log`). The tests are those of commit 70cda7a75. <!-- not a result: names of commits -->

**The look took 0.49 to 0.57 ms** before anything went on. That is `looked_us` in `/keep/raise/wakes.jsonl`, of the six rounds with a verdict and the crash of server 1. <!-- not a result: seven crashes on virtual servers that share a computer with builds -->

**What this does not show.**

- What a real error does. QEMU reported the errors, and the hardware below was whole. For the words of the firmware a module of ours wrote them and ended Linux: these virtual servers have no such firmware.
- That every error of the hardware is seen. The words are those of Linux 7.0, and [the limits](../../docs/LIMITS.md#an-error-of-the-hardware) name the ones that only a test has read.
- The refusal on a server without machines, and after an error that Linux met when it read a broken page itself.
- What virtax alone does after such an error. We expect that the server starts again and its machines from their disks, and those rounds are not played yet.

| File | What it is |
| --- | --- |
| `orders.txt` | The order of the rounds, written before the first, with what we expected, and below it how each one ended |
| `package.log` | The installation from the build's own files |
| `words.txt` | For each round: what the dying Linux wrote of its end, what the Linux after it said of that, and `raise status` after the round |
| `*.tar.xz` | All files of a round, as in [`machine-check`](../machine-check/). `ours-alone-1` is server 1 |
