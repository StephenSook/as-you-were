# A machine whose last state was not saved whole is not started

The rig keeps the state of each processor of the machine at the moment of the crash. It learns of that moment by a probe, a place in the kernel where a small program of its own is called. The kernel leaves such a call out when the same processor is inside another probe just then. So a processor of the machine was sometimes not saved, and a machine that starts without the last state of all its processors would lose work or do it twice.

| Round | Program | What was wanted | What happened |
|---|---|---|---|
| `in1` | with the earlier probe, 2 processors, stopped inside the other probe on purpose | refused | `REFUSED: the guest is not started` |
| `in2` | with the earlier probe, 1 processor, the same | refused | `REFUSED: the guest is not started` |
| `in3` | with a hook that the kernel never leaves out, 2 processors, six crashes in a row, each at the same place | goes on six times | 6 of 6 with exactly the next number, 744 to 916 ms |

**What it shows.** The check before the start sees that the state is not whole, and refuses. With the other hook the state was there six times in a row at the same place.

**What it does not show.** How often this happens without help: it was planted here. It had happened once by itself, in a round that is not in this folder.
