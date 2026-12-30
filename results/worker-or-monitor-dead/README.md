# The worker or a monitor is dead before the panic

As You Were relies on virtax's worker and on each machine's monitor. What if one of them is dead already when the server's Linux crashes?

**In 8 of 8 crashes the machine with living parts went on with both of its connections, and nothing hung.** A machine whose own monitor was dead did not go on. It was named, with the reason and what to do. One gap: `raise status` has no word about a dead worker. <!-- not a result: uncounted rounds, their files are here -->

29 December 2026, virtual servers, 969a6ec05115 (a lab commit, public as fb0fea232ff3, the same tree). One small machine with two callers is judged in each round. When a monitor dies, it is that of a second machine beside it.

| What is dead when the panic comes | Rounds | The judged machine | The machine without a monitor |
|---|---:|---|---|
| virtax's worker, killed 5 s before and kept stopped | 2 | went on in both, the callers heard nothing for 2.8 to 3.0 s | none was there |
| a monitor, killed 20 s before | 2 | went on in both, 3.1 to 3.6 s | had stopped before the crash, as virtax does it, and stayed stopped |
| a monitor, killed at least 0.1 s before | 2 | went on in both, 3.1 to 3.3 s | did not go on, and is named |
| a monitor, killed in the same moment | 2 | went on in both, 3.0 to 3.1 s | **went on too**: the panic was faster than the end of the monitor |

<!-- not a result: read in said.txt of each round -->

## What the server says

**With the worker dead**, `raise status` says "protected against a crash of this server's Linux: yes". That was right, both crashes were held, and the second Linux starts a worker of its own. **But it does not say that the worker is dead.** `systemctl is-active virtax-worker` says it.

**With a monitor dead for a tenth of a second**, `raise status` says after the crash:

> it went on in a second Linux with 1 of 2 machines; mch_459ab3f86e5431cef874 did not go on: the crash wrote nothing down about machine 0x655809e58ec68c9f

And `vx machine list` says beside that machine what to do:

> It is not started from its disks by itself; to give up what it had in its memory, stop it: after that it can be started from its disks

The list calls its phase "running" all the same, and `raise status` counts it under "this server keeps machines: 2 now". I did not try that stop and start here.

## Afterwards

In five of the eight rounds a new machine was made after the crash, and it ran. In the other three my program did not get that far: twice it stumbled over its own order, and once virtax said "no worker has room for the machine", about 28 s after the panic, for a machine of 256 MiB. I did not look into that. The later ones had 128 MiB. <!-- not a result: read in said.txt of each round -->

## A round that shows nothing

The first round of all is in `worker-1-void`. My order ended the whole unit of the worker, and the machines' monitors are in it too. So the judged machine was gone before the crash, and no crash was played. `raise status` said at once: "NOT PROTECTED: 1 machines run, and nothing would write their processors down in a crash".

## The files

`plan.md` was written before the first round and was not public. What was added to it on the way stands there with its time: the kind with a tenth of a second came after the rounds with the same moment, because the monitor was not dead in those. `dead.py` played the rounds with the judge of `tests/chain`. Each folder has what the round said (`said.txt`), `raise status` before and after, the second Linux's steps, the machine's own file and every line of the callers.

What becomes of a machine whose monitor dies while the server's Linux runs on stands in [`monitor-killed`](../monitor-killed/README.md).
