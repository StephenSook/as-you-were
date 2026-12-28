# Ten crashes of the same rented server with a newer build

Ten real panics of the server's Linux, under the same four loads as the 100 of [`results/rented-4`](../rented-4/README.md), with a build that has more work in it. **In 10 of 10 the machine went on**, with the same memory, the same connections and every confirmed write on its disk. <!-- fact: rented-5-went-on --> **The server was not ready for the next crash afterwards, also in 10 of 10.** <!-- fact: rented-5-said-no-after --> The build was made to do that by itself, and on this server it did not.

| Load | The judged machine went on |
|---|---|
| `idle` | 2 of 2 <!-- fact: rented-5-idle --> |
| `net` | 2 of 2 <!-- fact: rented-5-net --> |
| `disk` | 3 of 3 <!-- fact: rented-5-disk --> |
| `eight` | 3 of 3 <!-- fact: rented-5-eight --> |

- All 10 of 10 rounds are whole: the load, the second machine, the old connection and the clocks were right too. <!-- fact: rented-5-whole -->
- All 7,919 writes that had been confirmed before the crashes were on the disk afterwards. <!-- fact: rented-5-confirmed-before-on-disk-metal-0c6fcfa0-de53afe1 -->
- The caller heard nothing for 1,643 to 3,494 ms, in half of the rounds for 1,732.5 ms or less. <!-- fact: rented-5-silent, rented-5-silent-half -->
- `raise status` said yes right before the order in 10 of 10 rounds. <!-- fact: rented-5-said-yes-before -->

**What ten rounds can show.** The true share for crashes like these is at least 69.1%, with 95% confidence (Clopper-Pearson, two-sided). <!-- fact: rented-5-went-on, rented-5-least --> So they can find a fault that comes often, and not that a rare one is not there. They are not put together with the 100. Ten rounds in one afternoon do not show that this build is faster than the one before, and nothing here says so.

## Not ready again, and why

After a crash this build takes the memory of the Linux that died, and loads the next second Linux into it. Then a second crash would be held as the first one was. In my virtual servers it does that within seconds. Here `raise status` still said no when it was asked, 74 to 220 s after each second Linux woke, and gave the same two reasons each time: <!-- not a result: read out of raise-status-after.txt of each round -->

- `card 0000:07:00.2 (1022:1649) had the bus in the dead Linux, has no driver here and offers no reset`. That is AMD's security processor.
- `0000:07:00.0 has page tables of a kind that is not read yet`. That is the graphics unit of the processor.

In both cases the build could not be certain that the device no longer writes into the dead Linux's memory. So it left that memory alone, as it is meant to. In one round, `n-06`, it was asked again five and ten minutes after the crash, and nothing had changed. <!-- not a result: the third and fourth look at one round, by hand -->

The rounds do not depend on this. After each of them the server is restarted, as in the 100 rounds. A build with a repair for both devices has a plan of its own, `results/rented-6`.

## What was done

Played on 27 December 2026, from 18:58 to 20:19 UTC, as [`before.md`](before.md) says. The plan, the order and the seeds were public before the first crash, on the branch `wip/ten-plan`. All ten rounds that were ordered are here. None was replaced, none was made again, and there was no practice.

Only the build is new: it is 0c6fcfa0f, a lab commit, not public under this id ([its id here](../../docs/COMMITS.md)). The two judges, the caller and the scripts are those of the 100 rounds, byte for byte. [`addendum.md`](addendum.md) has the sums of the build. In `n-06` one more machine was asked over a connection that was opened before the crash and never again. It was still answered 600 s after the comeback. <!-- not a result: old.txt of one round, an uncounted machine -->

## A third count, and one round that it does not decide

`tests/second-count` was written apart from both judges. From the raw files alone it says `WENT ON` for nine of the ten rounds, and `NOT KNOWN` for `n-05`. For none does it say that the machine began anew. In `n-05` all its checks but one are right. That one compares the clocks of the machine and the caller around the crash, and does not decide there. The page of the 100 has seven such rounds and says why. <!-- not a result: second-count.txt, a count beside the judges -->

## What it does not show

What the page of the 100 does not show, this one does not show either: one server, one kind of processor, one kernel, small machines, a panic that was ordered.

## The files

- `python3 results/rented-4/count.py results/rented-5` counts the rounds from the files of this folder. It is the program of the 100 rounds and was public before the first of these. `counted.py` takes its numbers for this page, and `counted.txt` is what it prints.
- In each round `raise-status-after.txt` is what `raise status` said after the crash, and `word.txt` is the word of the round.
- In each round `raw.tar.xz` holds the large files, and `raw.txt` lists all of them with length and SHA-256: `python3 results/rented-5/raw.py unpack results/rented-5 <new folder>`.
- `again.txt` is what both judges say today, from the files alone (`python3 results/rented-5/raw.py again`, with Linux and Go), and `second-count.txt` is what the third count prints.
