# A machine is given to another server while its own is on its way back

Can one machine run twice? With the build 00354d0e3 it can, when an operator gives a machine away right after its server crashed. The second one then does no visible harm while both run, but the machine's disk does not start again afterwards. That is a fault of ours, and these are the rounds that found it. virtax alone does not have it in the same round. The named build 35828c8be repairs it: it played the same list, `cut` three times, and the disk started again in all three (`ours-35828c8be/`).

A machine runs on server A and moves to server B. The control nodes do not hear that it arrived. B's Linux crashes, and the operator has virtax bring the machine back to A with `vx machine back --silent`. By that word the operator says that the machine does not run on B.

- With virtax alone that word is true: B comes back without the machine.
- With our second Linux it is true for about a second. Then B has brought the machine back as well.

| round | what happens to B | build | what came out |
|---|---|---|---|
| `plain-crash-3` | it crashes and has no network for the next 17 s | virtax 0.1.19 alone | one machine, on A. Its disk started again, with each line that it had confirmed on A |
| `cut-1` | the same, for 18 s | ours, 00354d0e3 | two, until 37 s after the crash: then B had its network again for 19 s, and its worker ended its one. The disk did not start again |
| `cut-2` | the same, for 18 s | ours, 00354d0e3 | two, for at least 110.3 s, until the test stopped looking. B's worker let its one run on. The disk did not start again |
| `straight-1` | it crashes and keeps its network | ours, 00354d0e3 | one machine all the time, on B, with its memory. virtax asked B's worker, which ran again within the 5 s that it waits, and refused to bring the machine back |
| `plain-alive-2` | it does not crash and has no network for 18 s | virtax 0.1.19 alone | two, for at least 73.1 s, until the test stopped looking. The disk did not start again |
| `alive-1` | the same | ours, 00354d0e3 | the same, for at least 92.9 s |
| `cut-1`, `cut-2`, `cut-3` | it crashes and has no network for 18 s | ours, 35828c8be | two, for at most 37.0 s: B had its network again after 18 s, heard that the machine is A's, and ended its one 38.6 s after the crash at the latest. The disk started again in all three, with the lines the machine had confirmed on A after it was given back. The machine started again there: it did not go on from its memory. All three PASS |
| `straight-1` | it crashes and keeps its network | ours, 35828c8be | one machine all the time, on B. virtax refused to give it back. INCOMPLETE: there never were two |
| `alive-1` | it does not crash and has no network | ours, 35828c8be | two, for at least 73.1 s. The disk did not start again. This is the LIMIT: B did not crash, so the operator's word was false from the start |

With 00354d0e3 and with virtax alone it is one round each, and `cut` twice. With 35828c8be `cut` is there three times. None of them counts for more than what it shows. In all, `cut` was played 4 times with the build 00354d0e3, and the disk did not start again in 4 of 4. The other two are not here: they were for trying a newer `vx`, one of them with an operator who waited 20 seconds. `orders.txt` says what was expected of each before it began. For 35828c8be it also says which part of it is older than the rounds. `summary.txt` in each folder is counted from the files of its rounds: `python3 tests/rounds/elsewhere_sum.py --check results/elsewhere/ours-00354d0e3 results/elsewhere/ours-35828c8be results/elsewhere/plain-0.1.19` counts again.

## What the two could do

- Only A's machine answered callers. No answer came from B's one after the machine had been given away.
- B's machine wrote on: 394 lines in `cut-2`, 485 in `alive-1`, 388 in `plain-alive-2`. They were found on B's own drive, and none of them on the machine's disk.
- What the machine had done on B after its move is lost by the operator's word, with virtax alone too: of 32 lines confirmed between the order to move and the crash 2 are on the disk in `plain-crash-3`, and 3 of 33 in `cut-2`. With 35828c8be it is 4 of 35, 3 of 34 and 3 of 34 in the three `cut`. By `--silent` the operator says that the machine does not run on B any more, and virtax goes on with what the pool has.

## Why the disk does not start again

B's storage server is told to let the disk go. It first writes what it holds into the shared storage, as pieces of the very disk that A has by then. A's machine runs on. At its next start A's storage server finds two pieces with one number and refuses: "two segments are its Log segment 1". So a person sees the damage only when the machine is stopped and started, which can be much later.

This way of letting a disk go is virtax' own, and `plain-alive-2` ends with the same words. But there the server never crashed, and the operator's word was false from the start: that is no fault of virtax. After a crash virtax alone has no second machine and nothing left to write. We bring it back, so there it is ours to repair.

## Why B's machine was ended in one round and not in the other

When B hears from the cluster again, its worker first tells the cluster that the machine runs here. For a few hundredths of a second it then reads its own words, which are still on their way, as if the cluster had said them, and takes the machine for its own. If it asks in that moment (`cut-2`), it lets the machine run for good. If it asks a little later (`cut-1`), it ends it. Chance decides.

## How to read the files

- `cut-1` is in no number of `summary.txt`. It broke off at its last step, because the test had no name yet for a disk that does not start again. What it shows stands in its files and in the second list of `orders.txt`.
- `alive-1` and `cut-2` ended as "incomplete" for the test of that time, because its two watches ended 10 s apart. The judge now counts the time in which both servers were watched.
- `plain-crash-1`, `plain-alive-1` and `plain-crash-2` broke off by faults of the test, and show nothing. `orders.txt` says which.
- Linux stands still after a panic. In `plain-crash-3` the test told B before its crash to start again 10 s after one, as an operator would set it. With our build the second Linux does that part.
- In all rounds A started the machine from its disk. `orders.txt` had expected that A goes on with it as it was when it moved.
- `servers/` in each round holds what virtax' programs wrote on A (61) and B (62).

## What this does not show

- How often this happens. An operator has to give the machine away in the seconds after a crash, while the control nodes do not know yet that it moved.
- What becomes of more than one such machine, or of one with several disks.
- What becomes of the machines when all three servers crash. In each `cut` one server crashes, and its machine is given to the neighbour, where it starts again from its disk. The crash of all three is in `results/cluster-ours`.
- Real servers: these are virtual ones.
