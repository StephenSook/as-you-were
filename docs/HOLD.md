# The gate of a strict machine

This page says what is built. What is only planned is marked so.

A strict machine is to send nothing before the save that holds the sending is agreed. The part that keeps this is the gate in its monitor (`virtax/worker/vmm/src/hold.rs`). Cases are known in which a frame can leave without such a save, or is lost: they stand first, in the next section. No worker closes that gate yet: a machine with the label `recovery=strict` alone runs without it (`docs/LIMITS.md`).

## Known gaps

- **A reset of the card while a frame waits.** When the machine sets its network card up anew while a frame waits behind the gate, the first frame of the new ring can leave on the opening that was given for a frame of the old ring, also when that opening comes after the reset. No save holds that frame. The cause: a place counts on through the reset, and an opening names only a place. Shown in a test of the queue's own code on this build; not played with a whole machine. Not repaired.
- **Two threads on one queue.** In the same case a machine with two processors can reset its card with one of them and start it again with the other before the thread of the old ring has ended. For that moment two threads serve one queue, and both can send under one place. By reading; not played. Not repaired.

Both need a machine that resets its own card while its output waits.

Two more, from reading the code, not seen:

- **The first frame after a card is set up again can be lost.** For a kept machine, when exactly one frame had been marked used in the old ring, the kept word is one ahead of the new ring, and the queue takes the first frame of the new ring for one that may have left: it is marked used and not sent. A frame is lost by that, none is let out.
- **An opening beyond what waited.** The gate takes an opening for any place. One that names a place beyond what waited at the queue's last look lets frames leave that came to wait after it, until the queue's thread looks again. A saver that opens only up to what its state holds does not do that; the gate does not refuse one that does.

## Where a frame waits

The network card of a virtax machine is the kernel's vhost-net on a tap. For a strict machine the transmit ring of the card is never given to vhost. The monitor serves it itself (`virtax/worker/vmm/src/vm/virtio/held.rs`); the receive ring stays with vhost as before.

A frame that waits is not copied anywhere. It stays what the machine made it: a waiting entry of its own transmit ring, in its own memory. From this follows:

- Every save of the machine carries the frames that have not left, without any part of mine.
- A ring that is full stops the machine's driver, and its programs wait. No frame is dropped because the gate is closed.
- When a frame may leave, the monitor reads it once into its own memory, checks it there, writes it to the tap as vhost would, header first, marks it used and tells the machine.
- When the kernel has no room or no memory for a frame at that moment, the frame is lost and counted (`lost`), and the queue goes on with the next one. The kernel's vhost-net would give such a frame again. A tap's send buffer has no limit unless somebody sets one, and nothing here does, so "no room" should not come; "no memory" can. <!-- not a result: read in the kernel's source, not played -->

The machine is not trusted. A frame outside the machine's memory, one that has a part to be written to, one that is shorter than its header or larger than the card takes, and a ring that says more frames wait than it has places: each ends that queue until the machine sets the card up again. The monitor goes on. A machine that changes a frame while it waits changes what it sends itself, and nothing else.

What a machine does while its gate is closed (seen in `results/hold-1`): it puts only a few frames into the ring and keeps the others in its own queues, so `Look` counts a few waiting frames, not all. After more than five seconds its driver prints that the transmit queue timed out, and goes on. When the gate opens, the frames leave in the order in which the machine made them.

What a burst costs (`results/burst-1/sum.txt`, a machine two levels deep on a shared lab, no save yet: an asker lets what waits leave 2,000 us or 330 us later): one answer needs one opening. Up to about twenty echoes of one frame each leave with one opening; a hundred need 4 to 5 openings, a thousand 27 to 44, that is 20 to 37 frames an opening. Answers on one TCP connection need 2 openings whether they are 5 or 1,000, because the machine packs what waits into few frames. The time of a burst is the time of the same burst on a machine that is not strict plus the openings it needs. The limit of frames in the ring is the guest kernel's own (its byte limit per transmit queue); the host cannot set it, and it grows by itself when frames are taken quickly. <!-- not a result: two settings of the round -->

What the first seconds cost when only saves open the gate (`results/strict-minute-waits-1`, with `notes.txt`: `tests/strict/minute.sh` played three times on a virtual test server, one save a second and ten echoes a second, read again by `tests/strict/minute_waits.py`). The machine puts into the ring only as many frames as that byte limit allows, and keeps the rest in its own queue. Each batch that leaves raises the limit; once it is above what a second brings, every answer leaves with the next save. Until then an answer waits over one or two saves, although each save is short and lets go all that its state holds.

| round | monitor built from | byte limit when the minute began | longest wait of an echo | longest wait after the seventh save |
|---|---|---|---|---|
| 1 | ee9d613b0 | 266 bytes | 1,429.2 ms | 1,009.3 ms <!-- fact: minute-waits-1-1-limit, minute-waits-1-1-longest, minute-waits-1-1-after-seven --> |
| 2 | 11ed0a59c | 266 bytes | 1,598.4 ms | 1,003.5 ms <!-- fact: minute-waits-1-2-limit, minute-waits-1-2-longest, minute-waits-1-2-after-seven --> |
| 3 | ee9d613b0 | 90 bytes | 2,934.5 ms | 1,010.0 ms <!-- fact: minute-waits-1-3-limit, minute-waits-1-3-longest, minute-waits-1-3-after-seven --> |

The limit at the start differs between the first and the third, which have the same monitor, and here it goes with the longest wait, and the monitor does not. After the seventh save no echo waited over a save in any of them: 539 of 539 came back with the first save that began a twentieth of a second or more after them. <!-- fact: minute-waits-1-1-with-its-save, minute-waits-1-2-with-its-save, minute-waits-1-3-with-its-save -->

The driver lowers its limit again when the queue had room to spare for a while. So a burst after a quiet time would start slowly again, and not only the first minute of a machine. That is read from the driver's rules and not seen here: no round shows it.

## Places

A place counts the frames of one transmit queue since the machine was made. It is a 64-bit number and never goes back as long as one monitor has the machine; the ring's own index has 16 bits and wraps. The gate knows for each queue: the place of the next frame, the place up to which frames wait, and the place below which frames may leave.

The gate is closed when it is made, and it never opens by itself. Whoever opens it names its owner number and a place. An opening reaches no frame that came to wait after the monitor looked at the ring for it. The queue's thread hears of each frame that comes to wait while it runs, also behind a closed gate: it tells the machine to say so from the index that it has seen, which there is not the one up to which frames have left, and it looks again when a frame came meanwhile. A thread that is stopped around a pause hears nothing; `Look` asks it when it runs. What it costs the machine to say so was looked for and not found: the two builds did not differ by more than one of them differs from itself (`results/strict-kicks-1`, with `notes.txt`).

## Owner numbers, and what a new owner sends again

A machine is to have one owner at a time, known by a number that only rises. No part of this build gives these numbers out yet. The gate is made under its owner's number, every frame leaves with that number, and an order to open that names another number opens nothing. So a word of an old owner that arrives late, such as "open to place 3" after a newer owner has the machine, is refused by its number, whatever place it names.

Each state of the machine holds, for each net (`Held` in `saved.proto`): the owner number under which it was saved, the owner before, and for each transmit queue the place of the next frame, the place up to which frames waited, the place at which this owner began, and the place below which nothing is sent again.

A monitor goes on from a state in one of three ways (`Kept::taken_by`):

- Same owner number: as it was.
- A higher number in the state than its own: refused. A newer owner has the machine.
- A lower number in the state: it takes the machine over. What waited in that state was made under the owner it takes the machine from, and it may send that. What waited there already when THAT owner took the machine is older, and that owner has perhaps sent it without any state saying so: the new owner takes such a frame from the ring and does not send it. This keeps a frame that the outside cannot tell from its double, a ping or a UDP datagram, from leaving more than twice. The price: after two take-overs in a row such a frame can be dropped without ever having left. TCP sends its own again.

- A number more than one above the state's: an owner in between may have had the machine, sent what waited, and ended before any state of its own was safe. Such an owner sends none of the waiting frames again.

A state names each transmit queue of the net by its number, once. A state that names a queue twice, one the net does not have, or leaves one out is refused: its places would open or skip another queue's frames.

A monitor without a gate refuses a state that has one, and a strict machine's monitor refuses a state that has none.

## Orders

Service `virtax.vmm.gate.Gate` on the monitor's socket (`virtax/worker/vmm/proto/virtax/vmm/gate.proto`):

| call | what |
|---|---|
| `Close{owner}` | before the monitor is given a machine: that machine is strict, its gate is closed from its first instruction on |
| `Open{owner, upto[]}` | lets the waiting frames of the named queues leave, up to a place each; another owner number opens nothing |
| `Look{}` | owner number and, for each queue, the three places and the frames the tap did not take |
| `Still{owner}` | the machine stands still for one instant of a save; the answer is its state of that instant and how the gate stood then |
| `GoOn{owner}` | a machine that stands still for a save runs on |

A monitor that is not told `Close` builds and runs its machine as virtax does, with the transmit ring at vhost.

**Who may open it.** Only the part that knows that a save is agreed, and only up to the places that this save holds. The worker is the one that uses the monitor's socket, but nothing keeps another program of root from it, the monitor of another machine included. `Open` also carries the caller's owner number: a number that is not the gate's own, so also an older one, opens nothing. Today nothing ties `Open` to a save yet: the tests open it by hand, and `docs/LIMITS.md` says so.

`Look` and `Open` ask each queue's thread to look at its ring before they answer, so the places they give are those of that moment.

**A strict machine without a worker that knows of it.** Until virtax's worker passes a machine's recovery mode, a monitor reads `VIRTAX_STRICT_OWNER=<owner number>` from its environment and closes the gate of each machine it is given. A value that is empty, 0 or not a number stops the monitor at its start. This setting is marked in the code as to be removed.

## A monitor that ends in the middle of a frame

A machine that is kept (`docs/KEPT.md`) can get a new monitor on the same server while it lives on. That monitor must not send a frame again that the one before may have sent. For this each transmit queue of a strict net writes one word before each frame leaves, into the file that `docs/KEPT.md` describes under "What a net has sent": the place of the next frame, and the ring's used index once this frame is marked used (`virtax/worker/vmm/src/vm/virtio/held.rs`, `pass`). The order for each frame is: read it from the ring, write the word, write the frame to the tap, mark it used. A frame that is not sent again goes the same way without the tap.

When a queue's thread starts (`begin` in the same file) it reads how far the ring in the machine's memory is marked used, and goes on from there. If the word is one ahead of the ring, the frame at that index may have left: it is marked used and not sent. Any other distance is a ring that the machine set up again, and nothing is marked. The queue goes on at the later of the two places, the word's and its own record's. Then it writes the word again, for where it stands now.

So no frame leaves twice through a change of monitors. One can be missing: the frame whose word was written and that had not reached the tap. The counts `lost` and `skipped` are one monitor's own: no state and no kept word holds them, and the next monitor begins both at 0. A frame that a monitor marked used at its start and had not counted yet when it ended in turn is in no count. <!-- not a result: read in the code --> After a reset of the card by the machine the word can be one ahead of the new ring by chance, and a frame is lost: see "Known gaps". A net with more queues than can be written down gets no words; the machine runs on and is noted as not protected (`Keep::sent`).

A place has 48 bits. A state that names a larger one is refused before anything changes.

Tested in `held_tests.rs` on a ring in memory: the word is there when each frame leaves; the frame that may have left is marked and not sent, and the next one leaves under its own place; a ring set up again; a word one ahead of an empty ring; a frame published as the last one leaves, with event indexes and without, and one published behind a closed gate after the machine was told from where to say so. Each of these fails when its line is taken out. **Not tested: a real tap, and a monitor killed at the write to it.**

## One instant for a save

A save needs the memory, the processors, the devices and the places of the gate of ONE moment. `Still` makes that moment and `GoOn` ends it (`virtax/worker/vmm/src/orders/gate.rs`).

`Still` pauses the processors and takes the state with virtax's own `Vm::save_timed`, unchanged: it makes every device quiet first, so the kernel's vhost writes no frame into the machine after the instant either. The state says for each transmit queue of a strict net which frame is the next to leave and up to which place frames wait (`saved.Device.held`). The same answer says how the gate stood, and what the pause and the state took.

The order of work of a saver:

1. `Still`.
2. Ask the host module which pages were written since the last instant; copy those pages and the state. **This step is not built: no save exists yet.**
3. `GoOn`.
4. When the save is agreed, `Open` each queue up to the place that the state of step 1 holds, and never up to where frames wait by then: those belong to the next instant.

`tests/strict/save-cost still` does these steps as a stand-in, without step 2's copy.

What holds:

- Only the owner's word makes the machine stand still or go on. An old owner's word that arrives late changes nothing. A word under a higher owner number refuses the gate for good, as with `Open`.
- A machine that goes on after an instant is not told that it was resumed. After `Vmm.Resume` virtax writes a page of the machine and sends it an interrupt, so that it puts its clock right; after an instant there is nothing to put right, because its clock is the host's counter and that went on.
- Inside the monitor a machine that stands still is paused, so every other order but `Vmm.Resume` treats it as virtax treats a paused machine. The monitor does not tell its watchers of each instant.
- **Who may let it run: only its owner.** `Vmm.Resume` names no owner, and on a machine that stands still for a save it is refused with that reason. virtax's worker lets a machine go on that it finds paused and did not pause itself; the state of the instant may be agreed elsewhere by then, so that tidy-up must not move the machine. A saver that ends between `Still` and `GoOn` leaves the machine standing until its owner says `GoOn` with the owner number. A machine that an order paused (`Vmm.Pause`) is resumed as before.
- A state that cannot be taken lets the machine go on at once, and `Still` answers the reason. One that cannot go on either stays paused.
- One case of that is not clean. When the receive side of a net cannot be stopped (the kernel's vhost refuses), the state is refused as it should be, but the thread of that net's transmit queue is neither stopped nor waited for, and the card has let it go (`quiesce` in `virtax/worker/vmm/src/vm/virtio/net.rs`). It serves its ring on by the gate's rules, and nothing ends it before the monitor does. Not repaired and not played. <!-- not a result: read in the code -->

Tested at the monitor's socket, without a running machine (`virtax/worker/vmm/tests/strict.rs`): whose word is taken, and that a machine that is not strict has no such order.

Tested on a running machine by `tests/strict/still.sh`, with an asker as the stand-in for the saver: instants of an idle machine and under load, the order of what leaves, the machine's clock, whether a page changes while it stands, and a saver that ends in the middle.

What a round on a running machine can show, and what not. `tests/strict/hold.sh` takes no save: it opens the gate itself. With a monitor that held every frame for ever around a save, it said "ok" in all of its steps. So it shows only that a closed gate lets nothing out and that an opened one does. `tests/strict/minute.sh` is the round for saves: only saves open the gate there, one a second, and every echo that is sent has to come back. With that same monitor it said NOT and no echo came back; with the monitor of ee9d613b0 every echo came back. Both are looks at older builds and no counted rounds (`results/strict-minute-control-1`, with `notes.txt`).

What the rounds showed (`results/still-1` and `results/still-2`, each with `notes.txt`; the server was a virtual computer on a shared lab, so the times only compare steps with each other):

- An idle machine stood still for 2,325 us for one instant (middle of 200 instants): 58 until its processors stood, 613 for the state, 199 for the list of written pages, 854 to let it go on. Under load it was 1,699 us (middle of 12,063 instants). The round before (`results/still-1`) is not set beside it: neither round wrote down which monitor it ran. Making the devices quiet and letting them go again is more than half of an instant. <!-- fact: still-2-idle-stood, still-2-load-stood -->
- In every instant of both rounds the state said of the transmit queue what the gate said in the same answer. 5,000 echoes came back in the order in which they were sent, and each frame left only up to the place that its state held.
- While the machine stood still and frames came in, 0 pages of it changed. With only its processors paused, 88 pages or more changed, and each of them was in the host module's list of written pages. <!-- fact: still-2-pages-while-still, still-2-pages-while-paused -->
- The machine's clock did not stay behind. It stood still for 22.3 s in all, and its clock moved by 3.5 ms against the host's, which is less than the way there and back. <!-- fact: still-2-stood-in-all, still-2-clock-moved -->
- A saver that ends. The first round showed that the worker resumed a machine between `Still` and `GoOn`, in 4 of 15,007 instants under load (`results/still-1/notes.txt`). With the refusal it did so in 0 of 12,063 instants; and a machine whose saver had ended still stood after more than two of the worker's intervals, an order without an owner number did not move it, and its owner's word did. <!-- fact: still-1-load-not-whole, still-2-load-not-whole -->
- **Open: answers are slow while one instant follows the other closely.** With about 190 instants a second, one line and its answer took 44.59 ms (middle of 200 lines), and 3.17 ms on the same machine when it never stood still. 5,000 echoes sent at 500 a second took 54.65 s to come back: in that round about one frame got through for every two instants. That is no rule: later rounds with the same monitor were three times as fast and others as slow, and the swing is not explained either. The cause is not found yet. Until it is, these rounds say nothing about what a save costs a machine that answers. <!-- fact: still-2-line-with-instants, still-2-line-without-instants, still-2-echoes-took -->
- vsock is read and not measured. The monitor sends a ping on its connection into the machine every few seconds, also while the machine is paused, and that lands in the machine's memory. While a machine stands still for a save, the vsock device's thread is ended with the other devices (`vm/virtio/vsock/mod.rs`, `quiesce`), so nothing is written. The rounds looked for it and saw 0 pages change, but their control saw no change either, because the look was shorter than the time between two pings. <!-- fact: still-2-pages-while-still -->

## Closed for two reasons

- **It waits.** No save is agreed yet, a neighbour does not answer, a vote has no end. The machine runs on; what it sends waits, and its full queue brakes it. The saver may say why (`Wait{owner, why}`), and `Look` shows that word. The next opening ends it.
- **It is refused.** A higher owner number was seen, or the receiver said no (`Refuse{seen, why}`, or a word that reaches the gate under a higher owner number). The gate never opens again, the machine is paused at once and kept whole as it stood: nothing is taken down, and an order to let it run on is refused. What becomes of that stopped copy is for whoever owns the machine now.

## The other ways out of a machine

Beside its disks, whose writes the gate does not hold, and the gaps named above, I know of only two ways out of a strict machine that its gate does not hold. Its console, a call that runs a program inside it or reaches a service of it, and a file shared with it later are refused by name ("the machine is strict, and ... is a way out of it that its gate does not hold").

Two calls stay open, because without them virtax cannot start or end the machine at all: `/virtax.init.Init/Begin` and `/virtax.init.Init/Stop`. They are answered by virtax's own first program in the machine, to the worker of the same server. Their answers do leave the machine before any save holds them. What can be read from them is that the machine has begun or has stopped; a machine that goes on from an older save may contradict that for a moment and begin again. The other calls of the worker into a machine (`Told`, `Root/Which`, `Root/Replace`) are refused; virtax starts the machine without them and logs a warning.

The machine's vsock is no further way out. virtax's device opens connections only from the server's side, and those are the calls above. A connection that the machine itself asks for is answered with a reset (`virtax/worker/vmm/src/vm/virtio/vsock/connections.rs`, `receive`: a request for a connection that the host did not open); the one thing the server takes from such a request is the sign that the machine has come up. So no byte of a program in the machine leaves over vsock except in the answers of `Begin` and `Stop`.

Each of the three refusals has a test that was red before it was there and is red again when it is taken out (`virtax/worker/vmm/tests/strict.rs`), and so has the setting written wrong.

## A take-over from a save is a step back

A machine that comes back in its own server's memory after a crash of Linux goes on at the instruction where it stood: nothing went back. A machine that a new owner takes over from a save is to go back, by the time since that save, to a state that no caller outside has seen: every answer that left is in the save, and what the machine did after it left no trace outside. The model shows this (`SafeAnswer`); no save exists in this build. Inside, the step back can be seen: the clock, and random values. **Not built yet:** after such a take-over the machine has to be told that it is a new life of itself, so that it renews what must differ between two lives (virtax has a way for this after a move); until that is built, a take-over from a save is not offered.

## The way out, and the receiver that is not built yet

Every frame leaves through one call, `Way::send(owner, queue, place, frame)`. Today there is one form of it: it writes the frame to the machine's tap. There the owner number and the place end, and virtax's own programs at the tap see the frame as they always did.

**Not built:** a receiver outside the server that compares the owner number with the lowest one it still lets through and passes each place on once. For it the second form of `Way` will put a wrapper of my own around the frame:

| bytes | what |
|---|---|
| 4 | a fixed mark and the version of this wrapper |
| 16 | the machine |
| 8 | the owner number of the sender |
| 2 | the queue |
| 8 | the place |
| 4 | the length of the frame |
| | the frame as it would be written to the tap, header first, so that a large TCP frame stays one piece |

The receiver takes the wrapper off and writes the frame to a tap of this machine on its own side. That tap has to be set up by virtax's worker there, with virtax's programs on it, so that these see the same frame from the machine's tap as today. Where that tap lies and how frames for the machine come back is open; it belongs to the builder of the receiver.

Until the receiver stands, a strict machine has one copy.
