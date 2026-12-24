# The disks in a save of a strict machine

Planned. None of this is built yet, except where a line names a part of virtax. How answers wait is in [HOLD.md](HOLD.md), who may take a machine is in [MODELS.md](MODELS.md).

## The cut of a disk

A virtax disk is a chain of frozen layers and one live layer. The live layer is a log of numbered batches. The cut of a disk is the name of its live layer and the number of the next batch. It means: every batch below that number, and no other.

- The cut is taken while the machine's processors stand and its rings have settled, at the same moment as its memory. Every write that the saved memory shows as answered is below the number.
- A write that is below the number and not answered in the saved memory is still open in the saved ring. It is carried out again, with the same bytes.
- `end` is the address behind the last batch. `pushed` is how far the pool had the log on its drive. They say what the save must hold: the batches from `pushed` to `end`, as they lie in the log.
- A machine with more disks has one cut for each, in one save, under one check value with memory and processors.

A write is answered to the machine at once, as before. What waits for the save is only what goes outside.

## Who holds what

| Where | What | Who can read it after a crash |
|---|---|---|
| the pool | the log up to `pushed` | the other servers too |
| kept memory of the owner's server, one file for each disk | the batches from `pushed` to now, put there before the write is answered | the second Linux. A neighbour, if its card can read that file: not tried |
| each memory that votes | the batches from `pushed` to `end` of its save, and for each its place in the pool | the one who wins the vote |
| the drive of the owner's server | its own log, also what is not agreed | this server alone |
| the cluster | after a take-over: layer, end and number (`left`, which virtax has for a move) | the other servers too |

A batch leaves these memories only when the pool has flushed it. When the file is full, no new request is taken from the machine's ring. A request that was taken always has room. Otherwise it would wait for a save, and the save would wait for it.

## One rule: the pool gets nothing that is not agreed

The push of a strict disk stops at the end of the newest agreed save. Checkpoints and segments that are given back stop with it, because virtax does both only behind what is pushed (`checkpoint` and `give_back` in `engine/layer.rs`). So the pool is never newer than the agreed state, and it still has every segment that this state reads. To put a disk to the agreed state means to add batches. Nothing is ever cut off.

The new owner, in this order:

1. The receiver has shut the old owner out. From here on the pool does not change.
2. The state is chosen, and agreed under the new owner number.
3. The batches that the pool lacks go to their old places, with the same bytes, and are flushed.
4. The block behind the end is read. A batch of this log there is refused. Then virtax's own take-over opens the disk (`take_over` in `engine/follow.rs`): it refuses a pool that ends before the cut, and does not look behind it.
5. The new owner takes a segment of its own before the machine runs. By this the old server's copy is known as old when that server comes back, also if the machine wrote nothing since.

## Batches in the pool behind the agreed end

By the rule there are none. These are the ways in which some could come there:

| Way | What happens |
|---|---|
| The push is faster than the saves. | It stops at the agreed end and waits. |
| `strict` begins on a disk in use. | Nothing is pushed from then on until a save is agreed. The first cut is never behind the pool. |
| The owner died after a push landed and before it noted that. | The pool has more than the save says, but not more than its end. What is there is used, the rest is added. |
| The old owner wakes up and goes on pushing. | The receiver refuses it. |
| Only the monitor died, and the machine goes back to a save. | The later batches are in this server's log and file only. That copy is set aside, and the disk is opened from pool and save, as by a neighbour. |
| A batch behind the end is there all the same. | Refused by name, and the machine stays stopped. Pool and save do not belong together. An older save must not be taken: answers may have left since. |

## What does not go together with it

- Freezing, growing or moving a disk while its machine is strict. Each is refused by name. Protection has to end first.
- A pool without a free segment. The place of a segment is asked for when the log enters it, not at the push, because the push waits for the save. A cut that cannot name a place for each batch is not given, and the answers wait.
