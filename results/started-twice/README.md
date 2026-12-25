# Is a machine's program started once when its start is slow?

virtax's worker orders the init of a new machine to start its program, waits 20 s for the answer, and then breaks that order off and gives it again. With virtax v0.1.19 the first order can still go on inside the machine, and then the second one starts the program a second time. virtax's makers took in a repair of their own on 25 December 2026, [#2053](https://github.com/boxd-sh/virtax/pull/2053), which is not in v0.1.21 yet; ours is another one in our tree. #2053 changes init. Ours changes the monitor: an order that is on its way goes on when the one who gave it hangs up. #2053 did not play here.

25 December 2026, AMD EPYC 4345P, Linux 7.0.0-56-generic. Each start had a new virtual server (QEMU, 4 processors) and one new machine in it, with 1 processor and 512 MiB. "Held" is: QEMU let the server read only 800,000 bytes a second from its drive, until init had answered or for 110 s. Nothing in virtax, in the server or in the machine was changed or stopped for it.

| The server's drive | The program | Side | Starts | Started once, and running | Started twice, and running | Stopped with "Address in use" | Tries that the worker gave up in a start | From the machine's start to init's answer |
|---|---|---|---|---|---|---|---|---|
| held | sleeps | virtax alone | 5 | 0 | 5 | 0 | 2 to 3 | 66.6 to 75.4 s |
| held | sleeps | our build | 5 | 5 | 0 | 0 | 3 | 65.8 to 67.5 s |
| held | has a port | virtax alone | 5 | 0 | 1 | 4 | 2 to 3 | 66.5 to 78.4 s |
| held | has a port | our build | 5 | 5 | 0 | 0 | 3 | 60.7 to 70.2 s |
| as it is | sleeps | virtax alone | 5 | 5 | 0 | 0 | 0 | 1.4 to 2.7 s |
| as it is | sleeps | our build | 5 | 5 | 0 | 0 | 0 | 1.4 to 2.0 s |
| as it is | has a port | virtax alone | 5 | 5 | 0 | 0 | 0 | 1.5 to 3.3 s |
| as it is | has a port | our build | 5 | 5 | 0 | 0 | 0 | 1.4 to 2.3 s |

With the drive held, virtax v0.1.19 alone started the program a second time in 10 of 10 starts, and our build of commit 9201a574d in 0 of 10. With the drive as it is neither did, in 10 starts of each.

The program that sleeps writes one line into a file when it starts, so two starts are two lines there. The program with a port ends when its port is taken, and the machine ends with it. The log of init is gone then, so in those four the second start is read from that error: nothing else in the machine takes this port.

What was fixed before the first start of each series is in `rules.txt`. For our build it was foretold that tries are given up as before and that the program starts once, and so it came. No start of a series is left out, and none was added.

## Two more, one start each

Both with our build (`restart-and-sleep.txt`):

- The drive was held, and the worker itself was started again while the first order was on its way, 81 s after the machine was asked for. The new worker gave the order again. The program was started once.
- With the drive as it is, a machine was hibernated and woken. A command in it worked before and after, the program was the same process, and it was started once.

## What this does not show

- How often this happens to somebody. The rate was chosen because it had shown the second start before the series (`looking.txt`). At 1,000,000 bytes a second it did not come in the one try.
- The two sides by turns. virtax alone played from 06:30 to 07:05 UTC, our build from 07:28 to 08:10.
- The same server for both. It had 6 GiB with virtax alone and 8 GiB with our build, which keeps a part of the memory for its machines.
- Another computer. All starts are from one, and its servers are virtual ones.
- A server that crashes in the middle of that first order, and the two ways to a second start that are left. `docs/LIMITS.md` names them.
- Why a try ended with "No such file or directory" in `d1-3-slow`, with virtax alone. We have not looked into it.

## Files

- `starts.txt`: one line for each of the 40 starts. `python3 -I tests/rounds/started_sum.py results/started-twice` counts them again from `raw.tar.xz`, and with `--check` before the folder it says whether anything here differs.
- `plays/`: what each start printed. s1 and d1 are virtax v0.1.19 alone, with the program that sleeps and with the one that has a port. o2-play and o2-door are the same with our build.
- `rules.txt`: what was fixed before each series.
- `looking.txt`: the starts before the series and beside them. None is counted.
- `raw.tar.xz`: every file of every start as it was written, those of `looking.txt` too, but for the two that had no server.
