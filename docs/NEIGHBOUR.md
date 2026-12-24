# Starting on the neighbour

A save holds the memory of a machine and the state of its monitor. This page
says how the neighbour turns the two back into a machine that runs.
Paths start at virtax/worker. Worker lines are those of fe0f9b3f9, monitor
lines those of the strict monitor, 7a236530f.

## The road taken: the receiving end of a move

| Step | Where virtax has it | A save has it |
|---|---|---|
| The source stands still and gives its state | bin/src/work/switch.rs:497. A strict monitor refuses that call and gives the state with Gate.Still instead (vmm/src/hold.rs:645) | yes |
| A region of the host module takes the pages before the start | bin/src/work.rs:6286. A state goes only into memory that keeps its bytes (vmm/src/vm/mod.rs:576) | yes |
| The machine is described: name, size, boot disk, address | bin/src/work.rs:6218-6249 | no |
| Its fittings: assets, taps, the name of the memory, the state | bin/src/work.rs:6250-6279 | only the state |
| Take checks the fittings and holds the machine, stopped | vmm/src/orders.rs:1487 | |
| Start builds the devices and sets them from the state | vmm/src/orders.rs:1624, 1053, vmm/src/vm/mod.rs:1149 | |
| The gate opens for an instant that is saved | Gate.Open | |

What a save does not hold, and who gives it in a trial with virtual servers:

- The description and the fittings. The source puts them in front of the
  image, so the vote's digest covers them too.
- The tap, with the same hardware address as at the source, because the
  machine knows its neighbour by it. The trial makes it.
- The way to the machine's address. The neighbour answers for the address on
  its own card, and the old server must not. A move sends the connections
  that virtax keeps separately (bin/src/work/switch.rs:643).
- The clock. The state has it, and the processors must suit it. The virtual
  servers of the trial run on one computer, so theirs do.
- A storage server for the boot disk, see below.
- The start of the monitor itself. A worker does it in virtax. In the trial a
  program does it by hand, and only with a won vote and the unchanged image.

## The disk

Take wants a boot disk by name (vmm/src/orders.rs:1530) and refuses a file of
the server in a strict machine (vmm/src/orders.rs:1523). The disk comes from a
storage server (vmm/src/vm/mod.rs:447). So the trial gives both servers
virtax's own storage server with an empty disk. The machine starts from a
kernel and an image in its memory, and never reads or writes that disk.

A machine that uses its disk needs more, and no trial has shown it: the end of
the disk up to the save has to be in the pool, and the cluster has to name the
new server before its storage server may open the disk.

## The trial

`door2/tests/live/run.sh` shows this in the rig, and not through a worker, with
three virtual servers in five kinds. The caller asks questions, and the machine
answers each with its start number, which it drew at its start, and with the
count of its answers.

| Kind | What happens to the source | What has to be so |
|---|---|---|
| take-over | stands still, goes on after the takeover | question 4 is answered by the neighbour with the same start number and the next count, over a connection from before the takeover too. The old server's machine answers no caller, not even one on that server |
| off | its power is cut | the same, without the old server |
| early | nothing | the control of the check on the answers. The gate is opened once without an agreed save, and the check has to find the answer that leaves |
| alone | stands still, and the neighbour gets no second voice | refused: "this server does not hold the vote for the machine", no monitor on the neighbour, no answer |
| changed | stands still, and one bit of the memory changes after the vote | refused: "the image is not the one that the vote chose", no monitor on the neighbour, no answer |

Which server an answer came from is read from the card's address in the frame
on the bridge, and not taken from the machine. Before its save is agreed, no
answer may be on the bridge. [LIMITS.md](LIMITS.md) says what the trial does
not show.

## The road not taken: memory kept through a crash

There the monitor takes up a folder that the monitor before it left
(vmm/src/keep.rs:694, vmm/src/orders.rs:241). It wants the lock, the order, the
same run, the exits of the processors and the words of the network queues
(vmm/src/keep.rs:930). A save has none of them. To make them up would write
the same state down a second time, and the disk and the tap would be missing
as before.
