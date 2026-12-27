# The server's Linux dies of a fault, and not of an order

In most of our tests we order Linux to panic. Here a small module breaks something in it, or QEMU does, and Linux dies of that by itself. There are seven ways. Each was played twice with our release and twice with virtax v0.1.19 alone. With so few runs this says what happens, and not how often. <!-- not a result: how the runs were set up -->

Three virtual servers run one virtax cluster. Four machines are on server 3 and four on server 2. Server 3 dies. Each machine has a caller who asks it all the time on new connections, and who has two old connections open.

- `interrupt`: a wrong write in an interrupt
- `program`: a wrong write in a program's call to the kernel
- `receive`: a wrong write while Linux takes packets from a network card
- `memory`: a program uses up all memory, and the server is set to panic then (`vm.panic_on_oom`). Ubuntu leaves that off
- `stack`: a function in the kernel that calls itself until the kernel's stack is full
- `triple`: a processor that has no place for its exceptions any more (a triple fault). The computer starts again at once, and Linux writes nothing
- `hardware`: a processor reports that its state is damaged. QEMU reports it, and the hardware below was whole

| What ended Linux | Our release: machines that went on | No answer from them, at the longest | virtax alone: machines that went on | No answer from them, at the longest |
| --- | ---: | ---: | ---: | ---: |
| `interrupt` | 8 of 8 | 7.3 s <!-- fact: planted-faults-ours-interrupt-went-on, planted-faults-ours-interrupt-silent-s --> | 0 of 8 | 23.8 s <!-- fact: planted-faults-plain-interrupt-went-on, planted-faults-plain-interrupt-silent-s --> |
| `receive` | 8 of 8 | 9.2 s <!-- fact: planted-faults-ours-receive-went-on, planted-faults-ours-receive-silent-s --> | 0 of 8 | 23.8 s <!-- fact: planted-faults-plain-receive-went-on, planted-faults-plain-receive-silent-s --> |
| `memory` | 8 of 8 | 5.1 s <!-- fact: planted-faults-ours-memory-went-on, planted-faults-ours-memory-silent-s --> | 0 of 8 | 24.5 s <!-- fact: planted-faults-plain-memory-went-on, planted-faults-plain-memory-silent-s --> |
| `stack` | 8 of 8 | 5.1 s <!-- fact: planted-faults-ours-stack-went-on, planted-faults-ours-stack-silent-s --> | 0 of 8 | 24.3 s <!-- fact: planted-faults-plain-stack-went-on, planted-faults-plain-stack-silent-s --> |
| `program` | 8 of 8 | 5.1 s <!-- fact: planted-faults-ours-program-went-on, planted-faults-ours-program-silent-s --> | 8 of 8 | 0.3 s <!-- fact: planted-faults-plain-program-went-on, planted-faults-plain-program-silent-s --> |
| `triple` | 0 of 8 | 15.2 s <!-- fact: planted-faults-ours-triple-went-on, planted-faults-ours-triple-silent-s --> | 0 of 8 | 14.1 s <!-- fact: planted-faults-plain-triple-went-on, planted-faults-plain-triple-silent-s --> |
| `hardware` | 8 of 8 | 7.6 s <!-- fact: planted-faults-ours-hardware-went-on, planted-faults-ours-hardware-silent-s --> | 0 of 8 | 26.0 s <!-- fact: planted-faults-plain-hardware-went-on, planted-faults-plain-hardware-silent-s --> |

A time goes from one good answer to the next one, and each is the longest of 8 machines in 2 runs. The page `machine-check` has the times that the test itself wrote down. They begin at the order for the fault and are up to 0.1 s longer. A line that each machine had put on its disk before was there afterwards in all of them. The four machines on server 2 went on in every run. Two builds ran on the same computer beside each run, so the times are no measurement. <!-- not a result: how the table is counted, and what ran beside the runs -->

All 28 runs ended as we had written down before the first of them (`orders.txt`). <!-- not a result: the length of the list, tests/rounds/test_planted_faults.py counts it -->

**What the table says**

- **`interrupt`, `receive`, `memory`, `stack`:** with our build the machines and their open connections went on after a pause. With virtax alone the server started again, and its machines started from their disks, without what they had in memory.
- **`triple`: our machines do not go on.** Linux does not end here, the computer does, and nothing starts the second Linux. The machines start again from their disks, as with virtax alone.
- **`hardware`: our machines went on, and they should not have.** This is a fault of the release. When the state of a processor is damaged, a machine that it worked for can be damaged too. With virtax alone they start again from their disks, and that is right. A later build lets nothing go on after such an error ([its rounds](../hardware-refusal/README.md)).
- **`program`: with virtax alone the machines did not notice anything.** Ubuntu's Linux ends only the program that made the call, and runs on. Our installer tells Linux to end as a whole then (`kernel.panic_on_oops`), because the rest of the kernel can be broken after that, with its locks held. So with our build the machines pause here, and without it they do not.

**What was set**

- `kernel.panic` was 10 on all servers. So a server started again by itself 10 seconds after its Linux had ended. Ubuntu leaves it at 0, and then a server without our build stands still until somebody presses reset. <!-- not a result: a setting of the test -->
- `vm.panic_on_oom` was 1 for `memory`. Ubuntu leaves it at 0. Linux then ends one program and not itself, and that is another case, which was not played. <!-- not a result: a setting of the test -->
- In each run the test looked on the server's console for the words with which Linux dies of this fault and of no other. A triple fault leaves none.
- All servers had their disks on one drive (KIOXIA KCD8XPUG1T92, xfs).

**What this does not show**

- A real server. All of these were virtual ones.
- A fault that Linux makes by itself. We planted each one, always on a server that was otherwise well.
- That nothing in a machine is damaged after a wrong write in its server's kernel. Our wrong write goes to an address where nothing is.
- How often it goes well. There are two runs of each way. <!-- not a result: how many runs there are -->

**The list was written three times.** The first two times no run had begun: first the test looked for another word than the module writes, and then the computer got a second drive. After the twelfth run, before any of virtax alone, we put those of virtax alone before the last two of ours. No run was taken out. During `plain/program-1` and the first seconds of `plain/receive-1` a search of ours over a drive ran on the same computer. It is written down in `orders.txt`. <!-- not a result: how the list came about -->

| File | What it is |
| --- | --- |
| `orders.txt` | The list with what we expected of each run, written before the first one, and how each one ended |
| `ours`, `plain` | The files of each run, and `summary.txt`, which `python3 tests/rounds/died_sum.py` counts from them. The two runs `ours/hardware` are also those of [`machine-check`](../machine-check/README.md) |
