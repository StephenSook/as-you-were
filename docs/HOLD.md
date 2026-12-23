# The gate of a strict machine

In work. This page says what is built, and what is only planned is marked so.

A strict machine sends nothing before the save that holds the sending is agreed. The part that keeps this is the gate in its monitor (`virtax/worker/vmm/src/hold.rs`).

## Where a frame waits

The network card of a virtax machine is the kernel's vhost-net on a tap. For a strict machine the transmit ring of the card is never given to vhost. The monitor serves it itself (`virtax/worker/vmm/src/vm/virtio/held.rs`); the receive ring stays with vhost as before.

A frame that waits is not copied anywhere. It stays what the machine made it: a waiting entry of its own transmit ring, in its own memory. From this follows:

- Every save of the machine carries the frames that have not left, without any part of ours.
- A ring that is full stops the machine's driver, and its programs wait. No frame is dropped because the gate is closed.
- When a frame may leave, the monitor reads it once into its own memory, checks it there, writes it to the tap as vhost would, header first, marks it used and tells the machine.

The machine is not trusted. A frame outside the machine's memory, one that has a part to be written to, one that is shorter than its header or larger than the card takes, and a ring that says more frames wait than it has places: each ends that queue until the machine sets the card up again. The monitor goes on. A machine that changes a frame while it waits changes what it sends itself, and nothing else.

What a machine does while its gate is closed (seen in `results/hold-1`): it puts only a few frames into the ring and keeps the others in its own queues, so `Look` counts a few waiting frames, not all. After more than five seconds its driver prints that the transmit queue timed out, and goes on. When the gate opens, the frames leave in the order in which the machine made them.

## Places

A place counts the frames of one transmit queue since the machine was made. It is a 64-bit number and never goes back; the ring's own index has 16 bits and wraps. The gate knows for each queue: the place of the next frame, the place up to which frames wait, and the place below which frames may leave.

The gate is closed when it is made, and it never opens by itself. Whoever opens it names its owner number and a place. An opening reaches no frame that came to wait after the monitor looked at the ring for it.

## Orders

Service `virtax.vmm.gate.Gate` on the monitor's socket (`virtax/worker/vmm/proto/virtax/vmm/gate.proto`):

| call | what |
|---|---|
| `Close{owner}` | before the monitor is given a machine: that machine is strict, its gate is closed from its first instruction on |
| `Open{owner, upto[]}` | lets the waiting frames of the named queues leave, up to a place each; another owner number opens nothing |
| `Look{}` | owner number and, for each queue, the three places and the frames the tap did not take |

A monitor that is not told `Close` builds and runs its machine as virtax does, with the transmit ring at vhost.

**Who may open it.** Only the part that knows that a save is agreed, and only up to the places that this save holds. The monitor's socket is open to the worker alone (virtax keeps it so), and `Open` carries the caller's owner number: a number that is not the gate's own, so also an older one, opens nothing. Today nothing ties `Open` to a save yet: the tests open it by hand, and `docs/LIMITS.md` says so.

`Look` and `Open` ask each queue's thread to look at its ring before they answer, so the places they give are those of that moment.

**A strict machine without a worker that knows of it.** Until virtax's worker passes a machine's recovery mode, a monitor reads `VIRTAX_STRICT_OWNER=<owner number>` from its environment and closes the gate of each machine it is given. A value that is empty, 0 or not a number stops the monitor at its start. This setting is marked in the code as to be removed.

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
