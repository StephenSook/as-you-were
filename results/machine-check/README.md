# The hardware reports an error that ends Linux

Two rounds on three virtual servers on 26 December 2026, with the release, commit de53afe1b208. They are not counted: they say that something happens, and not how often. <!-- not a result: two uncounted rounds, tests/rounds/died.py -->

When a processor finds an error that cannot be repaired, it tells Linux in a machine check. If Linux cannot go on, it panics. We had QEMU report such an error to server 3, on its processor 1, with four machines on that server and four on another one. <!-- not a result: how the two rounds were set up -->

| | Round 1 | Round 2 |
| --- | --- | --- |
| What Linux wrote last | `Fatal local machine check` | the same |
| The status that the processor reported | `b200000000000000`, "Processor Context Corrupt" | the same |
| Machines of that server that went on | 4 of 4 | 4 of 4 |
| No answer from them for | 6.1 to 6.4 s | 5.1 to 7.7 s |

<!-- not a result: two uncounted rounds. Two builds ran on the same computer beside them, so these times are no measurement -->

**This is a fault of the release and not a success.** "Processor Context Corrupt" says that the state of the processor is damaged. A machine that it worked for can be damaged with it. Our second Linux does not look at why the first one ended, so it goes on with the machines as after any other panic. They should start again from their disks. We had expected that they go on when we ordered the rounds, and only the status in the log showed us that they should not.

**A later build looks at it.** After the same error it lets nothing go on, and `raise status` says why ([its rounds](../hardware-refusal/README.md)).

**What the test looked at in each of the four machines.** It had not started again. Two connections that were open before went on with each number in its order. Two secrets in its memory were the same, one in a program and one in a file in memory. A line on its disk was there. The test found nothing wrong. <!-- not a result: what the caller of each round checks, tests/rounds/README.md -->

**With virtax v0.1.19 alone** the server started again after the same error, and its machines started from their disks. 0 of 8 went on in two runs. <!-- fact: planted-faults-plain-hardware-went-on -->

**What this does not show.**

- That nothing in the machines was damaged. The test looks at a small part of a machine's memory.
- What a real error does. QEMU only reported one, and the processor below was whole.
- An error that the server's firmware reports, or one on the bus. The release does not look at these either. That is from reading, we did not play one.

Two builds ran on the same computer during both rounds. The times above are no measurement for that reason. <!-- not a result: what ran beside the rounds -->

| File | What it is |
| --- | --- |
| `hardware-1.txt`, `hardware-2.txt` | What Linux wrote about the error, and below it what the second Linux found in the registers of the processor when it started. It runs on the same processor and calls it CPU 0: the other one of the two sleeps then |
| `hardware-1.tar.xz`, `hardware-2.tar.xz` | All files of a round: what each caller and each machine wrote down, the server's console, and `way.json` with what became of the machines |

The rounds are part of a list of 28, about ways in which a server's Linux can die. Its test is `tests/rounds/died.py` with the way `hardware`, and all 28 are in [`planted-faults`](../planted-faults/README.md). <!-- not a result: the length of a list -->
