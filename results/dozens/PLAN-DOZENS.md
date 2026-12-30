# Plan: dozens of machines on one server, one crash

Written on 27 December 2026 before the first crash of this kind. Whatever comes out is told, also when it is not what we expect.

**The question.** How many machines go on when a server with 32 of them crashes, how long is each of them silent, and how much memory does it take? Until now the most were eight on one server.

**What runs.** The release `0c6fcfa0f832` as it is handed out (archive `c6dbaccbf08846888a78625afa9ab2b021b18bdbc78525a2bb7c0002076ec894`), on a virtual server with 4 processors, 15,616 MiB of memory, Ubuntu's 7.0.0-56-generic and a kept region of 8 GiB. On it 32 machines, each with 1 processor, 128 MiB of memory, a disk and a network of its own. The programs are `tests/rounds/dozens.py` and `dozens_judge.py` of the commit that `run.txt` of the round names.

**One round**
1. Each machine gets a caller of its own, the outside witness of every other round, and a round without a crash. If one of the 32 is not well there, no crash is ordered.
2. virtax and `raise status` are asked whether each machine would outlive a crash now. If one would not, no crash is ordered, and the reason is the result.
3. All 32 callers have a request on its way, and one order crashes the server's Linux.
4. Both judges are asked about each of the 32.

**The control.** The same 32 machines on virtax 0.1.19 as its makers publish it, on a server of the same size, crashed the same way. There no machine may go on. If one does, the test sees nothing, and neither round counts.

**What is told**
- How many of 32 went on. A machine whose files do not say it is counted as one that did not.
- The silence of each of the 32 in a table, and the shortest, the middle and the longest.
- The memory at four times (no machines yet, before the crash, right after it, a minute later): what the server's Linux says, what the kept region has, and what the server's QEMU has of the computer under it.

**What we expect.** 32 of 32 go on, and none in the control. The silences are longer than those of a single machine, because the second Linux brings the machines back one after the other: the shortest about 4 s, the longest under 15 s. This is a guess and no bar.

**What these rounds cannot say**
- It is one crash, so it gives no rate.
- The 32 callers run on the same computer as the virtual server and share its processors. So these silences are those of a virtual server under load. They say nothing about a real one.
- The machines are small and do little. Nothing is said about 32 that are large or busy.

**When something goes wrong.** A round that breaks off before the order to crash is no result. It is named, and played once more under a new name. From the order on it counts. If a machine does not go on with our release: nothing more is played, all files are kept, and the coordinator hears it first.

**Order.** A try with our release and no crash, then the round `dozens-1`, then the control `dozens-plain-1`.
