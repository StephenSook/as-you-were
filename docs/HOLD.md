# The gate of a strict machine

In work. This page says what is built, and what is only planned is marked so.

A strict machine sends nothing before the save that holds the sending is agreed. The part that keeps this is the gate in its monitor (`virtax/worker/vmm/src/hold.rs`).

## The rule: frames wait in the monitor, under the number of an instant

**Why not in the machine's ring.** Until this change a frame stayed a waiting entry of the machine's own ring until the gate let it leave, and the machine was told "sent" only then. A Linux guest keeps only a few packets of one TCP connection in the card until the card says they are sent, and it makes them small when the way has been slow. So what could leave with one instant was what the guest chose to keep in the ring, and that shrank as the instants came further apart: the longer a save takes, the fewer bytes each save let go. A buffer in the monitor takes that choice away from the guest. What it gives on a server is still to be measured, in turns with the way before. <!-- not a result: the rounds are not recorded yet -->

**The way of each frame** (`virtax/worker/vmm/src/hold.rs`, `virtax/worker/vmm/src/vm/virtio/held.rs`):

1. The machine hands a frame to the card. The monitor takes it off the ring at once: it copies it into a buffer of its own, checks it there, and marks it used. The machine is told "sent" and goes on.
2. The copy carries a number: that of the NEXT instant to be taken. The state of that instant is the earliest one that holds "this frame was sent".
3. When the save of an instant is agreed, the saver says `Open{machine, owner, instant}`. All copies with that number or an older one leave, in the order of the ring. An opening names an instant, not a place in the ring.
4. A copy is never part of a state. A monitor that ends takes its copies with it.

**Why nothing leaves that an unsaved state has sent.** A copy with the number N was handed over before the instant N. It leaves only when the state of N, or of a later instant, is agreed, and each of those states holds the frame as sent. If the machine is taken over from an older state, the frame was never made there, and it never left.

**What the bytes of a copy are.** Each byte of a copy is read once from the machine's memory, at some moment between the handing over and the instant, and all of those moments lie in the run that led to the state. So no byte leaves that comes from after the state. The copy is not said to be the frame of ONE moment: a frame can have several parts, and a machine that writes into them while the monitor reads can get a copy with a byte of one moment beside a byte of another. Such a frame also leaves a machine that is not strict, because a card reads the machine's memory while the machine runs; Linux lets that happen when a file is sent while it is written. (Bytes read after the instant would be another matter: that was finding 1 of the outside review, and this order has no such read.)

**The order that makes it right, for whoever reads the code.** The queue's thread reads the number of the next instant, then takes the frame, copies it, marks it used, and only then puts the copy where an opening can find it. `Still` pauses the processors, begins the instant (the number rises), and stops the thread and waits for its end before the state is read. So a frame that is marked used in the state of N carries N or, if the thread read the number late, N + 1: never a number below the state that holds it as sent. A frame with a number that is too high only leaves one instant later.

**A copy is not changed after it is taken, and whether it may leave is one comparison.** The gate keeps the highest instant that an opening named. A copy leaves when its number is not above that, and both are compared under the lock of the buffer that the copy is taken out of. There is no second step between "this opening reaches the copy" and "the copy is sent" in which another copy could come to stand in its place. (The way before had such a step: a copy could be replaced by that of a later instant between the two, and an old opening then let bytes leave that no agreed state held. An outside review found it.) An opening is refused by name, and opens nothing, when it names an instant that has not begun, an instant of another life than the gate's, or 0, which is no number.

**The numbers of instants never repeat, and no clock is asked.** A number is the life of its gate in the upper 24 bits and a count in the lower 40. A gate's life is one above the highest life that is written down for its machine: in kept memory for a machine whose monitor is replaced while it lives on (a word of the file `access` of `docs/KEPT.md`), and in the state for a machine that goes on from a state (`saved.Held.instant`). The gate has no life while the machine is built and its state restored; when both are known the life begins (`Gate::begin_life`), and it is written into kept memory before a frame is taken, because a queue takes no frame without a number. So the numbers of a monitor that takes a machine up lie above every number of the monitor before it, and a word for an instant of that monitor names no instant of this one. <!-- not a result: the layout of a number -->

**A gate of whose machine nothing is written down has no life.** It takes no frame, begins no instant and opens for no word, also of its own owner; `Look` says why (`no_life`), and what the machine sends waits in its ring until the ring is full. A monitor cannot know which numbers a monitor before it used under the same owner number, so it uses none: a clock can stand earlier after a crash, and two monitors can start in the same moment. Kept memory that is fresh says nothing either: it is made anew at every fresh start, also for a machine that the same owner number had before, so its word of the life is 0 where lives were used. The same holds when the lives are used up. Neither a count nor the lives wrap: at the last count of a life the next frame is not taken and the next instant is refused, until the gate has a new life. **Not closed:** a state that is gone on from twice under the SAME owner number gives both monitors the same life when nothing is kept. The rule of owner numbers forbids that (a machine that goes back to a state has a new owner), and the gate cannot see it.

**The one exception is an owner number that is new, and who gives the numbers out has to keep to one rule.** No word of an earlier monitor carries a number that was never used for the machine, so the first life under it needs nothing written down. Only the giver can know that, and says it with `Close{owner, owner_is_new}`. The rule that the giver keeps, and that the part which gives out owner numbers in the cluster has to be built against: **a number is written down, in a file that is synced with its folder, BEFORE it is said to be new; and a number that is not above the last one written down for the machine is never new.** Without the first half a crash between the word and the writing lets a number be new twice. Without the second a giver that says the same at every start says "new" again after the server was started anew and what was kept is gone. The gate takes the word for one machine: for a second machine that the same monitor is given, it has to be said again. The record is kept under the machine's id, and is read and written under one lock on that machine's file, so that of two who ask at the same moment whether the same number is new, one is told that it is not; it only ever goes up. The cluster's record is the real giver and is not built. The stand-in is below, under "A strict machine without a worker that knows of it".

**An opening has one key: the machine, the owner number and the life.** The three are one value (`hold::Key`), compared as a whole, and what was opened is kept inside it. A word from outside names all three: the machine's id, the owner number, and the life in the upper bits of its instant. A word for another machine than the gate's, or one that names none, changes nothing here, whatever owner number it carries, and does not refuse the gate. When the monitor is given another machine, or the machine behind the gate is built anew, the gate has another key and nothing is opened under it: what was opened for one machine cannot be taken over by the next, also when owner number, life and count are the same numbers again.

**Queues end with their net.** The queues of a net at the gate, and the copies that they hold, end when the net is unplugged and when a machine is built behind the gate, anew or from a state (`Gate::retire`, `Gate::before_a_machine`). They live on only over a pause and over a reset of the same device. A net is known at the gate by a number that it gets when it is registered (`Gate::register`), not by its name: the end of a net that comes late, after a net of the same name was registered for the next machine, ends its own queues and none of the new ones. So a net of the same name that is plugged later, and a machine that is started afresh in the same monitor, cannot send what the one before handed over.

**What is given up, said plainly.**

- A frame that was copied and had not left is gone when its monitor ends or its machine is taken over. For the world it is a packet lost on the way: TCP sends it again by its own timer, and a program that uses UDP has to live with a lost packet on any network. Before this change such a frame waited in the ring, was part of every state, and was sent by the next owner by itself. Now a take-over costs the connections that were sending the wait for the sender's timer. **To be measured.**
- The same holds when only the monitor ends and the machine lives on in kept memory (`docs/KEPT.md`): what the buffer held is lost. No frame leaves twice in either order: a frame leaves only after it is marked used, and a monitor that comes later takes only frames that are not marked used. The words of "What a net has sent" are needed only to go on counting places.
- The buffer of one queue holds 16 MiB and 8,192 frames at most. Room is asked for before a frame is taken, never after: when the buffer has no room for the largest frame, the frame stays in the ring, the machine is slowed, and nothing grows without end. The queue's thread never waits for room, so `Still` never waits for a thread that waits for an opening. An opening wakes the thread; it lets the copies leave and takes what waited in the ring in the same turn, without a word of the machine. A frame that comes to wait while a queue goes to wait for the machine's word is taken without another word too: the queue looks at the ring once more after it has said that it waits. <!-- not a result: two limits, not measured -->

**What stays.** Owner numbers and their rule. `Still` and `GoOn` with the number of the instant. Frames that are still in the ring at an instant, because the buffer was full or the queue had not come to them: the state holds them as waiting, a new owner finds them there, and the rules of "Owner numbers, and what a new owner sends again" apply to them as before. The receive ring is the kernel's vhost as before; the transmit ring of a strict machine is never given to vhost.

**A refused gate** throws its copies away and says how many (`Look`, `thrown_away`). "Refused" means that nothing leaves any more: the refusal is answered only when a copy that was on its way into the tap has left, and no copy leaves after it. A frame that a queue had marked used at that moment, and puts into the buffer after it, is thrown away and counted in the same way. The threads of the queues are stopped and waited for before the refusal is answered, also for a machine that an order had paused: such a machine has only its processors stopped.

**Other orders of events, and how each ends.**

- *A machine is handed over on purpose* (a move, or a save that is given to another server). The copies that the state holds as sent would have to leave before the machine is stopped here, or a planned move would lose frames where virtax's own loses none. That last sending is not built: the threads of the queues are ended for the state, and an opening that comes after it wakes none. So `Vmm.Save`, the order that answers a state for a move, is refused by name for a strict machine, until the last sending exists and is tested. A strict machine's saver takes its states with `Gate.Still`.
- *A `Still` whose state is then never agreed* (the saver ends, a neighbour does not answer, a newer `Still` comes). Its copies keep their number and wait. They leave with the next instant that is agreed, because an opening reaches its own number and every older one. That is a promise only while some later instant is agreed. In the meantime the buffer fills to its limit, then frames stay in the ring, then the ring is full and the machine's programs wait: the machine is slowed to a stand, memory stays bounded, and nothing is lost. If no instant is agreed at all, that stand is what "the gate waits" means, and `Wait{why}` says why.
- *A save that fails after the list of written pages was asked.* The host module forgets a page when it has told it. The pages of a save that is not agreed therefore belong to the next save: a saver that throws them away would later agree a state with pages missing. That is a rule for the saver, which is not built; the stand-in of the rounds copies no page.
- *The machine sets its card up again.* What waited in the old ring is gone with the ring. The copies stay: they were handed over, the machine was told "sent", and they leave when their instant is agreed.
- *One frame and then silence.* The copy waits in the buffer while the ring is empty. So a saver begins an instant when a queue's buffer holds a copy that no opening reaches yet, not only when the ring holds a frame (`Look`: `taken_to` above `open_to`). The stand-in of the rounds does so.
- *A machine that lies about its ring.* A machine that writes an older value over its used index gets its own frames taken again, under new places: it could hand the same frames over again in any case. The places never go back by it, and the word that is kept for a later monitor stays right.

Tested on a ring in memory (`virtax/worker/vmm/src/hold.rs`, `virtax/worker/vmm/src/vm/virtio/held_tests.rs`); each rule of this section has a test that fails when its line is taken out, and the list of those trials is in the commit. Not tested there, because one thread cannot show it: that the number is read before the frame is taken. On a server the new way is not tried yet: see "Not tested".

## Where a frame waits

The network card of a virtax machine is the kernel's vhost-net on a tap. For a strict machine the transmit ring of the card is never given to vhost. The monitor serves it itself (`virtax/worker/vmm/src/vm/virtio/held.rs`); the receive ring stays with vhost as before.

When the gate opens for a copy, the copy is written to the tap as vhost would, header first.

The machine is not trusted. A frame outside the machine's memory, one that has a part to be written to, one that is shorter than its header or larger than the card takes, and a ring that says more frames wait than it has places: each ends that queue until the machine sets the card up again. The monitor goes on. A frame that cannot be taken stays the next one of the ring: the queue ends at it with both of its indexes before it, so that whatever serves the ring later, after a pause or in another monitor, ends at the same frame and marks no frame behind it used.

**The rounds below were made with the way before the buffer**, when a frame waited in the machine's ring. They are kept as what that way cost, and the rounds with the buffer are still to be made.

What a machine did while its gate was closed (seen in `results/hold-1`): it put only a few frames into the ring and kept the others in its own queues, so `Look` counted a few waiting frames, not all. After more than five seconds its driver printed that the transmit queue timed out, and went on. When the gate opened, the frames left in the order in which the machine made them. With the buffer the machine is told "sent" when a frame is taken, so its driver has no reason for that message; this is not tried on a server yet.

What a burst cost (`results/burst-1/sum.txt`, a machine two levels deep on a shared lab, no save yet: an asker lets what waits leave one "save" later, first as long as a save of unchanged virtax took on this lab and then as long as one took with our own monitor on real servers): one answer needs one opening. Up to about twenty echoes of one frame each leave with one opening; a hundred need 4 to 5 openings, a thousand 27 to 44, that is 20 to 37 frames an opening. Answers on one TCP connection need 2 openings whether they are 5 or 1,000, because the machine packs what waits into few frames. The time of a burst is the time of the same burst on a machine that is not strict plus the openings it needs. The limit of frames in the ring is the guest kernel's own (its byte limit per transmit queue); the host cannot set it, and it grows by itself when frames are taken quickly.

## Places

A place counts the frames of one transmit queue since the machine was made. It never goes back; the ring's own index has 16 bits and wraps. The gate knows for each queue (`Look`): the place of the next frame to leave (`next`), the place below which frames may leave (`open_to`), the place up to which frames are taken into the buffer (`taken_to`), and the place up to which frames wait in the ring behind them (`waiting_to`).

The gate is closed when it is made, and it never opens by itself. Whoever opens it names its owner number and an instant.

## Owner numbers, and what a new owner sends again

A machine has one owner at a time, known by a number that only rises. The gate is made under its owner's number, every frame leaves with that number, and an order to open that names another number opens nothing. So a word of an old owner that arrives late, such as an opening after a newer owner has the machine, is refused by its number, whatever instant it names.

Each state of the machine holds, for each net (`Held` in `saved.proto`): the owner number under which it was saved, the owner before, the number of the gate's last instant, and for each transmit queue the place up to which frames were taken (the state holds those as sent), the place up to which frames waited in the ring, the place at which this owner began, and the place below which nothing is sent again.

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
| `Open{machine, owner, instant}` | the save of that instant is agreed: the copies with that number or an older one leave, in every queue; another owner number opens nothing. Refused by name and without effect: a word for another machine or for none, an instant that has not begun, one of another life, 0, and any word to a gate without a life |
| `Look{}` | the machine's id, owner number, whether the gate is refused, why it has no life if it has none, the number of the last instant and of the one for which the machine stands, and for each queue its four places, the bytes its buffer holds, the copies thrown away at a refusal and the frames the tap did not take |
| `Still{machine, owner}` | the machine stands still for one instant of a save; the answer is the number of the instant, its state of that instant and how the gate stood then |
| `GoOn{machine, owner, instant}` | the machine that stands still for that instant runs on; the number ends its instant once, and no other. The answer says how long the machine stood, as the monitor measured it |
| `Wait{owner, why}` | the saver says why no save is agreed yet; `Look` shows the word |
| `Refuse{seen, why}` | refuses the gate for good, by whoever saw the owner number named |

A monitor that is not told `Close` builds and runs its machine as virtax does, with the transmit ring at vhost.

**Every order asks first whose word it is.** `Still`, `GoOn` and `Open` ask before that which machine the word is for: one for another machine, or for none, is answered with a refusal by name and changes nothing. An owner number is above 0. A word under the gate's own number is taken. A word under a lower number is an old one that arrives late: it changes nothing. A word under a higher number says that a newer owner has the machine: it refuses the gate, whatever the order was and also when it names no queue. `Close` on a gate that is closed already keeps that gate for the same number, gives it to a higher one, and refuses a lower one. A refused gate keeps the highest number that was seen at it, also of words that it did not take, and is followed only by a gate of an owner above that number: the owner that a refusal was about does not close a gate here either. `Look` says whether the gate is refused in a field of its own (`is_refused`), so that a refusal without a reason does not read as none.

**Who may open it.** Only the part that knows that a save is agreed, and only for the instant of that save. The monitor's socket is open to the worker alone (virtax keeps it so), and `Open` carries the caller's owner number: a number that is not the gate's own, so also an older one, opens nothing. Today nothing ties `Open` to a save yet: the tests open it by hand, and `docs/LIMITS.md` says so.

`Look` asks each queue's thread to look at its ring before it answers, so the places it gives are those of that moment.

**A strict machine without a worker that knows of it.** Until virtax's worker passes a machine's recovery mode, a monitor reads `VIRTAX_STRICT_OWNER=<owner number>` from its environment and closes the gate of each machine it is given. A value that is empty, 0 or not a number stops the monitor at its start. The value `<owner number>:new` says that the number is new. A setting says that again at every start, so the monitor believes it only against a record: `VIRTAX_STRICT_OWNERS` names a folder with one small file for each machine, in which the monitor writes the number down, file and folder synced, before it takes the word, and a number that is not above the one written there is refused by name as not new (`virtax/worker/vmm/src/hold/given.rs`). Without that folder the value with `:new` stops the monitor at its start. Both settings are marked in the code as to be removed.

## A monitor that ends in the middle of a frame

A machine that is kept (`docs/KEPT.md`) can get a new monitor on the same server while it lives on. For this each transmit queue of a strict net writes one word before it takes a frame, into the file that `docs/KEPT.md` describes under "What a net has sent": the place after this frame, and the ring's used index once this frame is marked used (`virtax/worker/vmm/src/vm/virtio/held.rs`, `pass`). The order for each frame is: read the number of the next instant, read the frame from the ring, write the word, mark the frame used, put the copy into the buffer.

When a queue's thread starts (`begin` in the same file) it reads how far the ring in the machine's memory is marked used, and goes on from there: every frame is marked used as it is taken, so that index is also where the next frame is read. It goes on counting at the later of the two places, the word's and its own record's, and writes the word again for where it stands now. A frame whose word was written and that was not marked used was never put where it could leave: it is taken again from the ring like any other, under the word's place, so one number stays unused.

So no frame leaves twice through a change of monitors: a frame that the ring holds as used is taken by no later monitor. What can be missing is every copy that the monitor before held and had not sent. A net with more queues than can be written down gets no words; the machine runs on and is noted as not protected (`Keep::sent`). That holds for a first start only. A machine that comes back has to find the words that the monitor before it wrote: when their file is gone, cannot be read, or says nothing of a strict net, that net cannot come back and the machine is not taken up (`Keep::words`).

A place has 48 bits. A state that names a larger one is refused before anything changes; frames that would get a place beyond the last one are not said to wait, so the monitor gives no state that it would refuse itself; and a queue that would count past the last place ends like a queue whose ring cannot be followed, while the monitor goes on. At a million frames a second a queue needs more than eight years for that. <!-- not a result: reckoned from the size of a place -->

Tested in `held_tests.rs` on a ring in memory: the word is there before any frame has left; a frame whose word is written and that is not marked used is taken again under the word's place; a monitor that ends with copies has sent none of them, and the one after it sends none of them and goes on counting; a ring set up again; a ring whose index goes round. A real tap and a monitor that ends between "sent" and the leaving are not tried in this tree: see "Not tested".

## One instant for a save

A save needs the memory, the processors, the devices and the places of the gate of ONE moment. `Still` makes that moment and `GoOn` ends it (`virtax/worker/vmm/src/orders/gate.rs`).

`Still` pauses the processors and takes the state with virtax's own `Vm::save_timed`, unchanged: it makes every device quiet first, so the kernel's vhost writes no frame into the machine after the instant either. The state says for each transmit queue of a strict net up to which place frames were taken, which it holds as sent, and up to which place frames wait in the ring (`saved.Device.held`). The same answer says how the gate stood, and what the pause and the state took.

The order of work of a saver:

1. `Still`. It answers the number of the instant.
2. Ask the host module which pages were written since the last instant; copy those pages and the state. **This step is not built: no save exists yet.**
3. `GoOn` with that number.
4. When the save is agreed, `Open` with that number.

One number ties the three together. A `GoOn` for an earlier instant that arrives late does not end the instant for which the machine stands now. An `Open` for an earlier instant that arrives late lets no frame go whose copy is of a later one. The numbers of a monitor rise, and they begin above those of the monitor that had the machine before it (see "The rule"), so a word for an instant of a monitor that is gone names no instant of this one.

`tests/strict/save-cost still` does these steps as a stand-in, without step 2's copy.

**What begins an instant: output that waits, not a clock.** An answer leaves only with the instant after it. So with instants by a clock a line and its answer cost one interval, whatever the machine does: 23.69 ms with 50 instants a second and 103.79 ms with 10 instants a second (middle of 60 lines each, `results/slow-1`), where the same line took 2.9 ms on a machine that never stood. <!-- fact: slow-1-still-20000-line, slow-1-still-100000-line, slow-1-pump-line --> The saver therefore begins an instant when a frame comes to wait at the gate, and a clock is only the upper limit for a machine that sends nothing. **Not built: the stand-in of the rounds goes by a clock.**

What holds:

- Only the owner's word makes the machine stand still or go on. An old owner's word that arrives late changes nothing. A word under a higher owner number refuses the gate for good, as with `Open`.
- A machine that goes on after an instant is not told that it was resumed. After `Vmm.Resume` virtax writes a page of the machine and sends it an interrupt, so that it puts its clock right; after an instant there is nothing to put right, because its clock is the host's counter and that went on.
- Inside the monitor a machine that stands still is paused, so every other order treats it as virtax treats a paused machine. The monitor does not tell its watchers of each instant.
- **Who may let it run: only its owner.** `Vmm.Resume` names no owner, and on a machine that stands still for a save it is refused with that reason. virtax's worker lets a machine go on that it finds paused and did not pause itself; the state of the instant may be agreed elsewhere by then, so that tidy-up must not move the machine. A saver that ends between `Still` and `GoOn` leaves the machine standing until its owner says `GoOn` with the owner number. A machine that an order paused (`Vmm.Pause`) is resumed as before.
- A state that cannot be taken lets the machine go on at once, and `Still` answers the reason.
- **A state is answered only when no thread serves a queue of a strict net any more.** Each queue says whether a thread serves it, from before the thread is made until the thread has ended (`Lane::is_served`), and `Still` asks that after the state is taken, whatever the driver's status says of the device. virtax makes a device quiet for a state only when its driver's status says that it runs; a thread that were left alive behind such a status would take a frame, mark it used and give it a number after the state was read, and its copy would leave on the word for that state. A net whose start fails after its transmit threads were started ends them again before it gives the error (`Net::activate`), so that no such thread is left; an outside review found that one was.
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
- **It is refused.** A higher owner number was seen, or the receiver said no (`Refuse{seen, why}`, or a word that reaches the gate under a higher owner number). The gate never opens again. The machine is paused at once and its devices are made quiet, as for a state: the threads of its queues are stopped, and the kernel's vhost writes no frame into it any more. So the machine is kept as it stood when the refusal was answered, and nothing is taken down. The copies that waited are thrown away. A copy that was on its way into the tap when the refusal came has left before the refusal is answered, and none leaves after the answer. Tried on a running machine in a server round, see "Not tested". No order sets such a machine going: its start, its restore, its resume and the end of an instant (`GoOn`) are each refused for the gate, and that is asked under the same lock that guards the machine's phase, so that a refusal cannot fall between the question and the start. A `GoOn` under a higher owner number refuses the gate and pauses the machine as any other such word does. For a machine that is kept (`docs/KEPT.md`) the refusal and its reason are written into the kept order before the refusal is answered. A monitor that takes that machine up reads it before it builds anything: its gate is refused from the start, and a monitor that was given no gate for such a machine does not take it up. The life of the gate is written down there too: a monitor that takes a machine up starts with a closed gate, an empty buffer and instant numbers above those of the monitor before it, so nothing leaves on an old word. What becomes of that stopped copy is for whoever owns the machine now.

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
| a monitor that ends between "sent" and the leaving, with a real tap and a connection that must go on without a wrong byte | the lane that owns the kept machine tried the way before the buffer (`a_frame_of_a_strict_machine_leaves_once_wherever_its_vmm_ends`, a debugger ended the monitor); with the buffer the trial has to be made again, with a stream of TCP that is read to its end and compared byte by byte, and with copies waiting at the end |
| the buffer on a server: one connection that sends many bytes, in turns with the way before | the rounds are still to be made; the tests of the buffer run on a ring in memory |
| a take-over from a state with copies lost | nothing in this tree restores a state on another monitor yet |
| that the number of the next instant is read before the frame is taken | an order of two threads; argued in "The rule" and read in the code, shown by no test |
| that `Still` refuses a state while a queue is still served | the question itself is tested with a real thread that stands in the middle of a frame (`an_instant_waits_for_a_thread_that_is_in_the_middle_of_a_frame`), and a net whose start fails is tested with a real tap (`a_net_whose_start_fails_leaves_no_thread_that_serves_a_queue`, run by hand as root); the asking inside `Still` needs a machine that runs |
| a gate's life at the monitor's orders | that the life is written into kept memory before a frame is taken, and that the gate after begins above it, is tested with the kept file and with a queue (`the_life_of_a_gate_is_kept_with_the_machine_and_the_gate_after_begins_above_it`, `a_queue_of_a_gate_without_a_life_takes_no_frame_until_the_life_begins`); the calls when a monitor builds a machine and when the machine is there (`orders.rs`, `before_a_machine` and `install`) are not |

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
