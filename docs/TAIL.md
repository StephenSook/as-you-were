# The disks in a save of a strict machine

Built: the file with the newest batches, the pool that waits for the save, and the way back to a save (`virtax/worker/storage/src/tail.rs`, `engine/strict.rs` and `engine/put.rs`), and the calls for all that. Not built yet: the parts of the monitor and of the receiver that use them. How answers wait is in [HOLD.md](HOLD.md), who may take a machine is in [MODELS.md](MODELS.md).

## The cut of a disk

A virtax disk is a chain of frozen layers and one live layer. The live layer is a log of numbered batches. The cut of a disk is the name of its live layer and the number of the next batch. It means: every batch below that number, and no other.

- The cut is taken while the machine's processors stand and its rings have settled, at the same moment as its memory. Every write that the saved memory shows as answered is below the number.
- A write that is below the number and not answered in the saved memory is still open in the saved ring. It is carried out again, with the same bytes.
- The save holds the batches that the pool may lack, as they lie in the log: from the first one that was not known to be in the pool, up to the number.
- A machine with more disks has one cut for each, in one save, under one check value with memory and processors.

A write is answered to the machine at once, as before. What waits for the save is only what goes outside.

## Who holds what

| Where | What | Who can read it after a crash |
|---|---|---|
| the pool | the log up to the newest agreed save, at most | the other servers too |
| kept memory of the owner's server, one file for each disk | the batches that the pool may lack, put there before the write is answered | the second Linux. A neighbour, if its card can read that file: not tried |
| each memory that votes | the batches themselves up to the cut of its save, not only the state's name | the one who wins the vote |
| the drive of the owner's server | its own log, also what is not agreed | this server alone |

A batch leaves these memories only when the pool has flushed it.

## The file

`tail` in the disk's folder under `/keep/storage` (`virtax_storage::kept_disk` gives the folder). While it is there, the disk is one of a strict machine, also for the next storage server.

| Page | What | Who writes it |
|---|---|---|
| 0 | what the file is: layer, size of a segment, room. Never changes | storage server |
| 1 and 2 | what it holds: the first batch, the end, and which batch each later segment begins with. Written in turn and last, each with its own check value | storage server |
| 3 | one number: up to which batch a save is agreed. It only grows. A number above what is written is refused, and the pool gets nothing more | who agrees the save |
| from 4 on | the batches, one behind the other, round to the start of this part where it ends | storage server |

- What it holds carries one check value over the descriptors of all batches in their order. Each descriptor has check values over itself and its data. So a torn file, a missing batch and a batch of another branch are refused by name.
- `tail::read` reads it, and gets its bytes through a function: from a file, a copy in a save, or the memory of a dead server. The file can be in use meanwhile.
- A reader with a card needs the addresses of the file's pages, or a copy in the save. The file has no holes, and it keeps its pages until protection ends or a server has to make it anew. Reading it with a card was not tried.
- When the file is full, no new write is taken from the machine's rings until a save is agreed, and what is behind it in the same ring waits too. A request that was taken always has its room: a save waits for every request that is taken, so one that waited for a save would stop both.
- A request has its room twice, because a crash can make it be written a second time. The log's cleaner takes at most half of the room, and nothing while a ring waits.

## The calls

They are on the storage server's own socket, beside `Attach` (`service Storage` in `storage.proto`).

| Call | Who asks | When |
|---|---|---|
| `BeginStrict(volume, room)` | the monitor | after it has attached the disk, and before the disk's rings run |
| `EndStrict(volume)` | the monitor, or anyone while no monitor has the disk | before a normal stop, and before the disk is frozen, made larger or moved |
| `PutToSave(volume, file, epoch, room)` | the receiver | while no monitor has the disk |

- `BeginStrict` and `PutToSave` answer with the file, the live layer and the number of the batch that is written next.
- `UNAVAILABLE` means not yet: the pool lacks more of the disk than there is room for, a ring runs, a monitor has the disk, or the cluster's record does not name this server. `FAILED_PRECONDITION` is a refusal.
- The room is whole blocks, at least what the largest request takes twice (`Engine::least_room`), and at most `MOST_ROOM` in `blocks.rs`.
- An order goes on to its end also when the one who asked is gone. No monitor can attach the disk meanwhile.

## One rule: the pool gets nothing that is not agreed

The push of a strict disk stops at the end of the newest agreed save. Checkpoints and segments that are given back stop with it, because virtax does both only behind what is pushed (`checkpoint` and `give_back` in `engine/layer.rs`). That is what makes a take-over safe, and not the order in which a new owner reads: the owner pushes only batches of an agreed save. So the pool is never newer than the agreed state, and it still has every segment that this state reads. To put a disk to the agreed state means to add batches. Nothing is ever cut off.

## The new owner

1. The receiver shuts the old owner out. From here on the pool does not change.
2. The state is chosen, by two of three, under the new owner number.
3. The cluster's record names the new server as the one that has the disk open. That is the receiver's duty. `save_is_of` in `engine/put.rs` reads the record before anything else and refuses the next step with `OpenElsewhere`, or with `NotWarm` when the record names no server.
4. `PutToSave(volume, file, epoch, room)`, with the owner number as `epoch`, puts the disk to the chosen state and opens it, strict from its first write on.
5. The machine starts.

The next owner, when this one dies anywhere in between, takes the state that was chosen, never one of its own. It does the same step with the same batches. What is there already is used.

What step 4 does:

- It checks the save's file and what the pool has. Until all of that is right, nothing is changed.
- It notes in the disk's folder that the disk is on its way to that state. While that stands, nothing else on this server opens the disk, unless the pool has all of the state.
- The batches go to their old places with the same bytes. A segment that the pool lacks is granted anew. A segment that was only begun is emptied and given back.
- After the flush the log is read as an opening reads it. It has to end where the save ends.
- The copy of the disk on this server's own drive is removed: after a crash of the monitor alone it has more than the save.
- The new owner takes a segment of its own before the machine runs. By this the old server's copy is known as old when that server comes back, also if the machine wrote nothing since.

Refused by name (`NotPut` in `engine/put.rs`):

| Name | When |
|---|---|
| `Unread` | the save's file is torn or is none |
| `OwnFile` | the file named is the one that the disk itself has in use |
| `OtherLayer` | the disk's live layer is not the save's |
| `Older` | a higher owner number put the disk here before |
| `OtherState` | the same owner number put it to another state |
| `Lacks` | the pool ends before the first batch of the save |
| `Newer` | the pool has a batch behind the end of the save |
| `OtherBatch` | the pool has a batch of another branch |
| `OtherEnd` | the pool's log goes on at other places than the save's, or with all batches added it does not end where the save does |

The storage server cannot tell whether an owner number is the one that won. It only knows the ones it was given itself, and what the pool has. After an owner that died early, another server can be asked for an older state of the same branch, and takes it while the pool has nothing behind that. The vote, the receiver and the cluster's record keep a wrong one out.

## Batches in the pool behind the agreed end

By the rule there are none. These are the ways in which some could come there:

| Way | What happens |
|---|---|
| The push is faster than the saves. | It stops at the agreed end and waits. |
| `strict` begins on a disk in use. | Nothing is pushed from then on until a save is agreed. The first cut is never behind the pool. |
| The owner died after a push landed and before it noted that. | The pool has more than the save says, but not more than its end. What is there is used, the rest is added. |
| The old owner wakes up and goes on pushing. | It pushes only up to its own newest agreed save, and the receiver refuses it. Once its worker reads in the cluster's record that another server has the disk, it lets go of the disk without another byte to the pool, and the file goes with it. |
| Only the monitor died, and the machine goes back to a save. | The later batches are in this server's log and file only. That copy is removed, and the disk is opened from the pool, as by a neighbour. |
| A batch behind the end is there all the same. | Refused by name, and the machine stays stopped. Pool and save do not belong together. An older save must not be taken: answers may have left since. |

## One round of it

`python3 tests/rounds/tail.py` lets three disks be written, saves them twice, ends their server and puts them to the second save on another one. It works out from the list of the writes alone what each disk was at that save, and compares every sector. The writes go over the ends of segments, some are zeroes and discards, and those to the pool land in the opposite order. One disk's pool has all of the save already, and the others lack it. The engines and the pool are real, but no machine runs and nothing crashes: the server ends in the test's own program.

## What does not go together with it

- A server whose kept folder is in ordinary memory for once, as its second Linux could not be made ready. `BeginStrict` and `PutToSave` are refused there: a crash would lose the newest batches.
- Freezing, growing or moving a disk while its machine is strict. Each is refused by name. Protection has to end first.
- A pool without a free segment. The new owner asks for one more than the batches need, and is refused until there is one.
- A start of the machine without its save. A server that opens the disk from the pool alone finds it as it was at the newest agreed save, at most.
