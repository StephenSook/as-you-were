# The gate of a strict machine

In work. This page says what is built, and what is only planned is marked so.

A strict machine sends nothing before the save that holds the sending is agreed. The part that keeps this is the gate in its monitor (`virtax/worker/vmm/src/hold.rs`).

## Decided and not built: frames wait in the monitor, not in the machine's ring

This section says what changes. The sections below it still describe what is built today.

**What is so today.** A frame stays a waiting entry of the machine's own ring until the gate lets it leave. The machine is told "sent" only then. A Linux guest keeps only about two packets of one TCP connection in the card until the card says they are sent, and it makes them small when the way has been slow. So each such pair needs an instant of its own, and one connection that sends many bytes is slower than on a machine that is not strict by a factor of about a thousand on the test servers. That is the reason for the change. <!-- not a result: from trial rounds that are not kept -->

**What will be so.** The way of each frame:

1. The machine hands a frame to the card. The monitor takes it off the ring at once: it copies it into a buffer of its own, checks it there, and marks it used. The machine is told "sent" and goes on.
2. The copy carries a number: that of the NEXT instant to be taken. The state of that instant is the earliest one that holds "this frame was sent".
3. When the save of an instant is agreed, the saver says `Open{owner, instant}`. All copies with that number or an older one leave, in the order of the ring. An opening names an instant and no longer a place in the ring.
4. A copy is never part of a state. A monitor that ends takes its copies with it.

**Why nothing leaves that an unsaved state has sent.** A copy with the number N was handed over before the instant N. It leaves only when the state of N, or of a later instant, is agreed, and each of those states holds the frame as sent. If the machine is taken over from an older state, the frame was never made there, and it never left. The bytes of a copy are those the machine held when it handed the frame over, which is a moment of the same run that led to the state: so they are bytes that the state "has sent". (Bytes read after the instant would not be: that was finding 1 of the outside review, and this order has no such read.)

**What is given up, said plainly.**

- A frame that was copied and had not left is gone when its monitor ends or its machine is taken over. For the world it is a packet lost on the way: TCP sends it again by its own timer, and a program that uses UDP has to live with a lost packet on any network. Today such a frame waits in the ring, is part of every state, and is sent by the next owner by itself. After the change a take-over costs the connections that were sending the wait for the sender's timer. **To be measured.**
- The same holds when only the monitor ends and the machine lives on in kept memory (`docs/KEPT.md`): what the buffer held is lost, where today at most one frame of each queue can be missing. No frame leaves twice in either order: a frame leaves only after it is marked used, and a monitor that comes later sends only frames that are not marked used. The words of "What a net has sent" are then needed only to go on counting places.
- The buffer has a limit in bytes and in frames. When it is full, frames stay in the ring as today: the machine is slowed, and nothing grows without end. <!-- not a result: a limit, not measured -->

**What stays.** Owner numbers and their rule. `Still` and `GoOn` with the number of the instant. A refused gate: it throws the buffer away, and no order opens it. Frames that are still in the ring at an instant, because the buffer was full or the queue had not come to them: the state holds them as waiting, a new owner finds them there, and the rules of "Owner numbers, and what a new owner sends again" apply to them as before. The receive ring is the kernel's vhost as before; the transmit ring of a strict machine is never given to vhost, today and after the change.

**The order that makes it right, for whoever reads the code.** The queue's thread reads the number of the next instant, then takes the frame, copies it, marks it used, and only then puts the copy where an opening can find it. `Still` pauses the processors, begins the instant (the number rises), and stops the thread and waits for its end before the state is read. So a frame that is marked used in the state of N carries N or, if the thread read the number late, N + 1: never a number below the state that holds it as sent. A frame with a number that is too high only leaves one instant later.

**Two more orders of events, and how each ends.**

- *A machine is handed over on purpose* (a move, or a save that is given to another server). `Vmm.Save` under an order begins an instant like any other and gives it its number, which `Look` answers. The copies with that number or an older one are frames that the state holds as sent, and the machine does not run on here: they have to leave, or a planned move would lose frames where virtax's own loses none. So whoever hands the machine over says `Open{owner, instant}` with that number once the other side has the state, and only then stops the machine here; and a queue's thread that is ended because its machine is stopped sends every copy that an opening reaches before it ends. A machine that is stopped without that opening loses its copies as in a crash, and the monitor says how many. That call is the worker's part and is not built: until it is, the limits say that a planned move of a strict machine loses what the buffer held.
- *A `Still` whose state is then never agreed* (the saver ends, a neighbour does not answer, a newer `Still` comes). Its copies keep their number and wait. They leave with the next instant that is agreed, because an opening reaches its own number and every older one; nothing waits for ever as long as some later instant is agreed. In the meantime the buffer fills to its limit, then frames stay in the ring, then the ring is full and the machine's programs wait: the machine is slowed to a stand, and nothing is lost. If no instant is agreed at all, that stand is what "the gate waits" means, and `Wait{why}` says why.

**Tests that come before the code.** On a ring in memory: a copy does not leave before an opening for its instant; an opening for an older instant does not reach it; a monitor that ends with copies has sent none of them, and the one after it sends none of them and goes on counting. On a server: one connection that sends many bytes, in turns the old way and the new one. A crash planted between "sent" and the leaving, with a connection that must go on without a wrong byte: for a machine in kept memory with the harness of the lane that owns it; for a take-over from a state not before something restores a state on another monitor, which nothing in this tree does yet.

## Where a frame waits

The network card of a virtax machine is the kernel's vhost-net on a tap. For a strict machine the transmit ring of the card is never given to vhost. The monitor serves it itself (`virtax/worker/vmm/src/vm/virtio/held.rs`); the receive ring stays with vhost as before.

A frame that waits stays what the machine made it: a waiting entry of its own transmit ring, in its own memory. From this follows:

- Every save of the machine carries the frames that have not left, without any part of ours.
- A ring that is full stops the machine's driver, and its programs wait. No frame is dropped because the gate is closed.

**What leaves is the frame of the instant, not the frame of the opening.** The machine runs on between the instant of a save and the opening of the gate, and it may write into a frame that waits: a Linux guest that sends a file hands the card pages of its file cache, and those change when the file is written. Bytes read at the opening could then be bytes that no save holds. So the monitor copies the waiting frames into its own memory while the machine stands, under the number of that instant: as the queue's thread is stopped for an instant, and before a queue that comes from a state is started. Each part is read once and checked there. When the gate opens, the copy is written to the tap as vhost would, header first; then the entry is marked used and the machine is told. The rules:

- A frame that no instant copied does not leave, whatever place an opening names.
- An opening names the instant whose save is agreed. It reaches the frames that were copied at that instant or before it, and no frame whose copy is of a later instant.
- A frame that an opening already reaches keeps its copy when the machine stands again: that copy is the one whose save was agreed.
- A queue's thread that starts again after an instant copies nothing. The processors may run before it does, and the copies of its stop are the ones that the instant holds.
- A queue that is stopped while no instant is begun copies nothing either: when the machine sets its card up again, or when its state is taken by an order that began no instant.
- A ring that the machine sets up again loses its copies and everything that was opened of it. The frames of the new ring are copied at a later instant, and an opening for the old ring's instant does not reach them.

At most one ring of frames is copied, which is what the machine sent since the last instant. What the copy costs is not measured in a release build yet.

The machine is not trusted. A frame outside the machine's memory, one that has a part to be written to, one that is shorter than its header or larger than the card takes, and a ring that says more frames wait than it has places: each ends that queue until the machine sets the card up again, and so does a ring whose entry is another one at the opening than at the instant. The monitor goes on.

What a machine does while its gate is closed (seen in `results/hold-1`): it puts only a few frames into the ring and keeps the others in its own queues, so `Look` counts a few waiting frames, not all. After more than five seconds its driver prints that the transmit queue timed out, and goes on. When the gate opens, the frames leave in the order in which the machine made them.

What a burst costs (`results/burst-1/sum.txt`, a machine two levels deep on a shared lab, no save yet: an asker lets what waits leave one "save" later, first as long as a save of unchanged virtax took on this lab and then as long as one took with our own monitor on real servers): one answer needs one opening. Up to about twenty echoes of one frame each leave with one opening; a hundred need 4 to 5 openings, a thousand 27 to 44, that is 20 to 37 frames an opening. Answers on one TCP connection need 2 openings whether they are 5 or 1,000, because the machine packs what waits into few frames. The time of a burst is the time of the same burst on a machine that is not strict plus the openings it needs. The limit of frames in the ring is the guest kernel's own (its byte limit per transmit queue); the host cannot set it, and it grows by itself when frames are taken quickly.

## Places

A place counts the frames of one transmit queue since the machine was made. It is a 64-bit number and never goes back; the ring's own index has 16 bits and wraps. The gate knows for each queue: the place of the next frame, the place up to which frames wait, and the place below which frames may leave.

The gate is closed when it is made, and it never opens by itself. Whoever opens it names its owner number and a place. An opening reaches no frame that came to wait after the monitor looked at the ring for it.

## Owner numbers, and what a new owner sends again

A machine has one owner at a time, known by a number that only rises. The gate is made under its owner's number, every frame leaves with that number, and an order to open that names another number opens nothing. So a word of an old owner that arrives late, such as "open to place 3" after a newer owner has the machine, is refused by its number, whatever place it names.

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
| `Open{owner, instant, upto[]}` | lets the frames of the named queues leave that were copied at that instant or before it, up to a place each; another owner number opens nothing |
| `Look{}` | owner number, whether the gate is refused, the number of the last instant and of the one for which the machine stands, and for each queue the three places and the frames the tap did not take |
| `Still{owner}` | the machine stands still for one instant of a save; the answer is the number of the instant, its state of that instant and how the gate stood then |
| `GoOn{owner, instant}` | the machine that stands still for that instant runs on; the number ends its instant once, and no other. The answer says how long the machine stood, as the monitor measured it |
| `Wait{owner, why}` | the saver says why no save is agreed yet; `Look` shows the word |
| `Refuse{seen, why}` | refuses the gate for good, by whoever saw the owner number named |

A monitor that is not told `Close` builds and runs its machine as virtax does, with the transmit ring at vhost.

**Every order asks first whose word it is.** An owner number is above 0. A word under the gate's own number is taken. A word under a lower number is an old one that arrives late: it changes nothing. A word under a higher number says that a newer owner has the machine: it refuses the gate, whatever the order was and also when it names no queue. `Close` on a gate that is closed already keeps that gate for the same number, gives it to a higher one, and refuses a lower one. A refused gate keeps the highest number that was seen at it, also of words that it did not take, and is followed only by a gate of an owner above that number: the owner that a refusal was about does not close a gate here either. `Look` says whether the gate is refused in a field of its own (`is_refused`), so that a refusal without a reason does not read as none.

**Who may open it.** Only the part that knows that a save is agreed, and only up to the places that this save holds. The monitor's socket is open to the worker alone (virtax keeps it so), and `Open` carries the caller's owner number: a number that is not the gate's own, so also an older one, opens nothing. Today nothing ties `Open` to a save yet: the tests open it by hand, and `docs/LIMITS.md` says so.

`Look` and `Open` ask each queue's thread to look at its ring before they answer, so the places they give are those of that moment.

**A strict machine without a worker that knows of it.** Until virtax's worker passes a machine's recovery mode, a monitor reads `VIRTAX_STRICT_OWNER=<owner number>` from its environment and closes the gate of each machine it is given. A value that is empty, 0 or not a number stops the monitor at its start. This setting is marked in the code as to be removed.

## A monitor that ends in the middle of a frame

A machine that is kept (`docs/KEPT.md`) can get a new monitor on the same server while it lives on. That monitor must not send a frame again that the one before may have sent. For this each transmit queue of a strict net writes one word before each frame leaves, into the file that `docs/KEPT.md` describes under "What a net has sent": the place of the next frame, and the ring's used index once this frame is marked used (`virtax/worker/vmm/src/vm/virtio/held.rs`, `pass`). The order for each frame is: read it from the ring, write the word, write the frame to the tap, mark it used. A frame that is not sent again goes the same way without the tap.

When a queue's thread starts (`begin` in the same file) it reads how far the ring in the machine's memory is marked used, and goes on from there. If the word is one ahead of the ring, the frame at that index may have left: it is marked used and not sent. Any other distance is a ring that the machine set up again, and nothing is marked. The queue goes on at the later of the two places, the word's and its own record's. Then it writes the word again, for where it stands now. When the machine sets a ring up again, the word is set at once to a ring that stands at its beginning (`ring_gone`): the old word could be one ahead of the new ring by chance, and the new ring's first frame would be taken for one that may have left.

So no frame leaves twice through a change of monitors. One can be missing: the frame whose word was written and that had not reached the tap. A net with more queues than can be written down gets no words; the machine runs on and is noted as not protected (`Keep::sent`). That holds for a first start only. A machine that comes back has to find the words that the monitor before it wrote: when their file is gone, cannot be read, or says nothing of a strict net, that net cannot come back and the machine is not taken up (`Keep::words`). To begin the words anew there would be to send again what may have left.

A place has 48 bits. A state that names a larger one is refused before anything changes.

Tested in `held_tests.rs` on a ring in memory: the word is there when each frame leaves; the frame that may have left is marked and not sent, and the next one leaves under its own place; a ring set up again; a word one ahead of an empty ring. Each of these fails when its line is taken out. A real tap and a monitor that ends at the write to it are not tried in this tree: see "Not tested".

## One instant for a save

A save needs the memory, the processors, the devices and the places of the gate of ONE moment. `Still` makes that moment and `GoOn` ends it (`virtax/worker/vmm/src/orders/gate.rs`).

`Still` pauses the processors and takes the state with virtax's own `Vm::save_timed`, unchanged: it makes every device quiet first, so the kernel's vhost writes no frame into the machine after the instant either. The state says for each transmit queue of a strict net which frame is the next to leave and up to which place frames wait (`saved.Device.held`). The same answer says how the gate stood, and what the pause and the state took.

The order of work of a saver:

1. `Still`. It answers the number of the instant.
2. Ask the host module which pages were written since the last instant; copy those pages and the state. **This step is not built: no save exists yet.**
3. `GoOn` with that number.
4. When the save is agreed, `Open` with that number, each queue up to the place that the state of step 1 holds.

One number ties the three together. A `GoOn` for an earlier instant that arrives late does not end the instant for which the machine stands now. An `Open` for an earlier instant that arrives late lets no frame go whose copy is of a later one. The numbers of a monitor rise, and they begin above those of any monitor that the server ran before it, so a word for an instant of a monitor that is gone names no instant of this one. A machine that came from a state has that state's frames copied under the number that `Look` answers as `instant`.

`tests/strict/save-cost still` does these steps as a stand-in, without step 2's copy.

**What begins an instant: output that waits, not a clock.** An answer leaves only with the instant after it. So with instants by a clock a line and its answer cost one interval, whatever the machine does: 23.69 ms with 50 instants a second and 103.79 ms with 10 instants a second (middle of 60 lines each, `results/slow-1`), where the same line took 2.9 ms on a machine that never stood. <!-- fact: slow-1-still-20000-line, slow-1-still-100000-line, slow-1-pump-line --> The saver therefore begins an instant when a frame comes to wait at the gate, and a clock is only the upper limit for a machine that sends nothing. **Not built: the stand-in of the rounds goes by a clock.**

What holds:

- Only the owner's word makes the machine stand still or go on. An old owner's word that arrives late changes nothing. A word under a higher owner number refuses the gate for good, as with `Open`.
- A machine that goes on after an instant is not told that it was resumed. After `Vmm.Resume` virtax writes a page of the machine and sends it an interrupt, so that it puts its clock right; after an instant there is nothing to put right, because its clock is the host's counter and that went on.
- Inside the monitor a machine that stands still is paused, so every other order treats it as virtax treats a paused machine. The monitor does not tell its watchers of each instant.
- **Who may let it run: only its owner.** `Vmm.Resume` names no owner, and on a machine that stands still for a save it is refused with that reason. virtax's worker lets a machine go on that it finds paused and did not pause itself; the state of the instant may be agreed elsewhere by then, so that tidy-up must not move the machine. A saver that ends between `Still` and `GoOn` leaves the machine standing until its owner says `GoOn` with the owner number. A machine that an order paused (`Vmm.Pause`) is resumed as before.
- A state that cannot be taken lets the machine go on at once, and `Still` answers the reason.
- A disk that could not be made quiet makes the instant fail. virtax marks such a disk as lost and takes a state all the same, with that disk's queues left out; `Still` does not answer that state, and lets the machine go on. If the machine cannot go on either, because the disk is still lost, the instant is over and the machine is a paused one with a lost disk, as virtax leaves a machine whose resume fails. **Not tested: it needs a disk whose link breaks under a running machine.**

Tested at the monitor's socket, without a running machine (`virtax/worker/vmm/tests/strict.rs`): whose word is taken, and that a machine that is not strict has no such order.

Tested on a running machine by `tests/strict/still.sh`, with an asker as the stand-in for the saver: instants of an idle machine and under load, the order of what leaves, the machine's clock, whether a page changes while it stands, and a saver that ends in the middle.

What the rounds showed (`results/still-1` and `results/still-2`, each with `notes.txt`; the server was a virtual computer on a shared lab, so the times only compare steps with each other):

- An idle machine stood still for 2,325 us for one instant (middle of 200 instants): 58 until its processors stood, 613 for the state, 199 for the list of written pages, 854 to let it go on. Under load it was 1,699 us (middle of 12,063 instants). The round before gave 1,653 and 1,549. Making the devices quiet and letting them go again is more than half of an instant. <!-- fact: still-2-idle-stood, still-2-load-stood -->
- In every instant of both rounds the state said of the transmit queue what the gate said in the same answer. 5,000 echoes came back in the order in which they were sent, and each frame left only up to the place that its state held.
- While the machine stood still and frames came in, 0 pages of it changed. With only its processors paused, 80 pages or more changed in the first round and 88 or more in the second, and each of them was in the host module's list of written pages. <!-- fact: still-2-pages-while-still, still-1-pages-while-paused -->
- The machine's clock did not stay behind. It stood still for 22.3 s in all, and its clock moved by 3.5 ms against the host's, which is less than the way there and back. <!-- fact: still-2-stood-in-all, still-2-clock-moved -->
- A saver that ends. In the first round the worker resumed the machine between `Still` and `GoOn` in 4 of 15,007 instants. With the refusal it was 0 of 12,063; and a machine whose saver had ended still stood after more than two of the worker's intervals, an order without an owner number did not move it, and its owner's word did. <!-- fact: still-1-load-not-whole, still-2-load-not-whole -->
- **Answers were slow while one instant followed the other closely, and the cause is the asking of the list of written pages.** With about 190 instants a second, one line and its answer took 44.59 ms (middle of 200 lines), and 3.17 ms on the same machine when it never stood still; 5,000 echoes sent at 500 a second took 54.65 s to come back. Three further rounds took it apart (`results/slow-1`, `results/slow-3`, and `results/slow-plain-2` on a machine that is not strict, each with `notes.txt`): <!-- fact: still-2-line-with-instants, still-2-line-without-instants, still-2-echoes-took -->
  - No wake-up is lost. One packet that came in while the machine stood was answered without another packet 20 of 20 times, on the strict machine and on the plain one. <!-- fact: slow-1-one-packet-answered, slow-plain-2-one-packet-answered -->
  - The time is lost on the way INTO the machine, not at the gate: with 500 instants a second by the clock the machine took fewer packets than were sent, and the way out stayed short.
  - It is not the pause and not the stopping and starting of vhost. On the plain machine a line took 0.16 ms with only the processors paused and resumed 500 a second, and 0.11 ms with the state taken in between, as fast as without either. <!-- fact: slow-plain-2-paused-2000-line, slow-plain-2-saved-2000-line -->
  - It is the list. With 500 instants a second and the list asked: 41.84 ms a line, and KVM fixed 898,441 faults of the machine meanwhile. The same instants without asking the list: 4.89 ms a line and 647 faults. On the plain machine, only the processors paused and resumed, with the list asked each time: 729.25 ms a line. <!-- fact: slow-3-still-2000-line, slow-3-still-2000-unlisted-line, slow-plain-2-paused-2000-listed-line -->
  - Why: virtax's host module protected, at each asking, every page between the lowest and the highest page it told, and KVM then dropped its mappings of all of them, also of pages that the machine only reads. The lane that owns the module counted 4,130 faults after an asking that told 87 pages, and has repaired the asking so that only the pages told are protected. These rounds were made without that repair. <!-- fact: still-2-load-pages -->
  - On this lab one such fault is dear, because the machine runs in a virtual computer inside a virtual computer. So no number of these rounds says how many answers a second a strict machine gives: a real server decides that, with the repaired module.
- vsock is measured now. The monitor sends a ping on its connection into the machine every few seconds, also while the machine is paused, and that lands in the machine's memory: with only its processors paused for longer than two such pings and nothing sent to it, 3 pages changed, on the strict machine and on the plain one, each of them in the module's list. With the machine paused and its state taken, which makes the devices quiet as `Still` does, 0 pages changed in the same time, after a call that had made the connection (`results/slow-plain-2/long.jsonl`). The look with the control and the look without change were made on the plain machine, because a strict machine takes no call that would make the connection anew. <!-- fact: slow-3-long-0-pages, slow-plain-2-long-0-pages, slow-plain-2-long-1-pages -->

## Closed for two reasons

- **It waits.** No save is agreed yet, a neighbour does not answer, a vote has no end. The machine runs on; what it sends waits, and its full queue brakes it. The saver may say why (`Wait{owner, why}`), and `Look` shows that word. The next opening ends it. A refused gate is not said to wait.
- **It is refused.** A higher owner number was seen, or the receiver said no (`Refuse{seen, why}`, or a word that reaches the gate under a higher owner number). The gate never opens again. The machine is paused at once and its devices are made quiet, as for a state: the threads of its queues are stopped, and the kernel's vhost writes no frame into it any more. So the machine is kept as it stood when the refusal was answered, and nothing is taken down. One thing is not undone: a frame that the gate had let go before the refusal may still have left while it came. Tried on a running machine in a server round, see "Not tested". No order sets such a machine going: its start, its restore, its resume and the end of an instant (`GoOn`) are each refused for the gate, and that is asked under the same lock that guards the machine's phase, so that a refusal cannot fall between the question and the start. A `GoOn` under a higher owner number refuses the gate and pauses the machine as any other such word does. For a machine that is kept (`docs/KEPT.md`) the refusal and its reason are written into the kept order before the refusal is answered. A monitor that takes that machine up reads it before it builds anything: its gate is refused from the start, and a monitor that was given no gate for such a machine does not take it up. An instant is not written down: a monitor that takes a machine up starts with a closed gate and with instant numbers above those of the monitor before it, so nothing that waited leaves on an old word. What becomes of that stopped copy is for whoever owns the machine now.

## The other ways out of a machine

A strict machine has no way out that the gate does not hold, except two. Its console, a call that runs a program inside it or reaches a service of it, and a file shared with it later are refused by name ("the machine is strict, and ... is a way out of it that its gate does not hold").

Two calls stay open, because without them virtax cannot start or end the machine at all: `/virtax.init.Init/Begin` and `/virtax.init.Init/Stop`. They are answered by virtax's own first program in the machine, to the worker of the same server. Their answers do leave the machine before any save holds them. What can be read from them is that the machine has begun or has stopped; a machine that goes on from an older save may contradict that for a moment and begin again. The other calls of the worker into a machine (`Told`, `Root/Which`, `Root/Replace`) are refused; virtax starts the machine without them and logs a warning.

The machine's vsock is no further way out. virtax's device opens connections only from the server's side, and those are the calls above. A connection that the machine itself asks for is answered with a reset (`virtax/worker/vmm/src/vm/virtio/vsock/connections.rs`, `receive`: a request for a connection that the host did not open); the one thing the server takes from such a request is the sign that the machine has come up. So no byte of a program in the machine leaves over vsock except in the answers of `Begin` and `Stop`.

Two more ways are shut. A console that was opened while the monitor had no gate ends when the gate is closed: it would otherwise go on reading what the strict machine writes. And a block that the monitor serves from a file of the server is refused, when the machine is given and when the block is plugged later: the monitor writes such a file the moment the machine writes the block, which no gate holds and no save's marks know of. A strict machine's blocks are those of virtax's storage server. What becomes of their writes between two instants is not answered here yet.

Each of these refusals has a test that is red when it is taken out (`virtax/worker/vmm/tests/strict.rs`), and so has the setting written wrong. The tests give the monitor a machine that does not run.

## A take-over from a save is a step back

A machine that comes back in its own server's memory after a crash of Linux goes on at the instruction where it stood: nothing went back. A machine that a new owner takes over from a save went back, by the time since that save, to a state that no caller outside has seen: every answer that left is in the save, and what the machine did after it left no trace outside. Inside, the step back can be seen: the clock, and random values. **Not built yet:** after such a take-over the machine has to be told that it is a new life of itself, so that it renews what must differ between two lives (virtax has a way for this after a move); until that is built, a take-over from a save is not offered.

## Not tested

These parts are written and read, and no test runs them. Each needs a machine that runs, or a disk that breaks.

| what | why no test yet |
|---|---|
| `Still` refuses a state that lacks a disk which could not be made quiet | needs a disk whose link breaks under a running machine |
| a monitor that takes a machine up refuses its gate when the kept order says so (`prepare`) | the kept file and its reading are tested; the take-up inside the monitor's orders is not |
| a saver that asks `Still` while the worker resumes the machine | seen in a server round (`results/still-1`, `results/still-2`), not in a test that runs with the others |
| the word before each frame, with a real tap and a monitor that is ended at the write | tried by the lane that owns the kept machine, in a test that is not in this tree yet (`a_frame_of_a_strict_machine_leaves_once_wherever_its_vmm_ends`): a monitor ended before the write, and one ended right after it, each followed by a new monitor; no frame was seen twice, and with the words set to zero the frame was seen twice. A debugger ended the monitor, not a real crash |

Two things of this list were tried since in a round on a test server, and not in a test that runs with the others (`results/still-3`, the last step of `tests/strict/still.sh`): a word under a higher owner number that reaches a machine which runs refuses the gate and pauses the machine; after that 0 of 50 echoes came back, no page of the machine changed while frames came in, and neither `Vmm.Resume` nor the owner's own `GoOn` set it going. <!-- fact: still-3-refused-echoes -->

## The way out, and the receiver that is not built yet

Every frame leaves through one call, `Way::send(owner, queue, place, frame)`. Today there is one form of it: it writes the frame to the machine's tap. There the owner number and the place end, and virtax's own programs at the tap see the frame as they always did.

**Not built:** a receiver outside the server that compares the owner number with the lowest one it still lets through and passes each place on once. For it the second form of `Way` will put a wrapper of our own around the frame:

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

Until the receiver stands, every report of a strict machine says: one copy, no receiver.
