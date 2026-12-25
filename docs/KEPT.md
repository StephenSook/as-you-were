# What a machine's monitor leaves behind

A monitor (`virtax-vmm`) that is told to keep its machine writes everything a new monitor needs into one directory while the machine runs. The bodies are the messages of `virtax/worker/vmm/proto/virtax/vmm/kept.proto`; this page says how the bytes lie in the files. All numbers are little-endian. The code is the authority: `virtax/worker/vmm/src/keep/record.rs` and `access.rs`.

## Keeping a machine, and going on with it

The monitor serves one more service on its socket, `virtax.vmm.kept.Keeping`, with two calls. `Keep` is called before the monitor is given a machine, and it holds for that machine. `Protection` says while the machine runs whether it could go on if the server's Linux ended now.

| | calls, in this order |
|---|---|
| a machine that starts | `Keeping.Keep{directory}`, `Vmm.Take`, `Vmm.Start` |
| a machine that arrives in a move | `Keeping.Keep{directory}`, `Vmm.Prepare`, `Vmm.Restore` |
| a machine that goes on after its monitor or its server's Linux ended | `Keeping.Keep{directory, back{exits, run}}`, `Vmm.Prepare`, `Vmm.Restore` |

Each call is sent when the one before is answered; virtax's worker does so. A take that `Keep` overtakes is refused with `ABORTED`, a prepare whose machine was started meanwhile with `virtax.machine.WrongPhase`, and so is a start of a kept machine that is prepared. Of two `Keep` calls before one machine the second counts.

`directory` is one machine's own, by its whole path, and is made if it is missing. For the last row, everything comes from it, through `virtax_vmm::keep`:

```
pub fn load(directory: &Path, after: After) -> Result<Kept, Refused>;
pub enum After { Vmm, Panic }
pub struct Kept { pub prepare: PrepareRequest, pub state: saved::State, pub paused: bool, pub backing: kept::Backing, pub crash: u64, pub run: u64, pub assets: Vec<kept::Asset> }
```

`Kept::prepare` goes into `Vmm.Prepare` as it is. In `Kept::state` two things are missing, because no monitor can write them: `processors` and `chips`. The caller fills them in. `processors[i]` is the processor with the number `present[i]`. KVM has all `possible` processors of the machine, also those that are off, and the record of a crash too: those that are off are left out here, and the new monitor makes them anew. Among the exits below they are not left out. Then `Vmm.Restore{state: virtax_vmm::saved::encode(&state), paused: Some(kept.paused)}`.

`Kept::run` names what `load` read, and goes with the exits into `ComeBack`. It is the start of a SHA-256 over the number and the content of each record, and over the port that the next connection from this side gets, so whatever a monitor writes makes it another one, also when the clock was set back. Between `load` and the lock on the directory another monitor may have gone on with the same machine, or begun to and ended: a device can have answered the machine before its processors ran. So the monitor that takes the machine up reads all of it again, now that no other one can change it, and refuses what was read before (`RanOn`). The starter then calls `load` again and goes by what it says.

After a crash of the server's Linux both come from the host module's record (`virtax/worker/kernel/c/crash.h`), under the name `Kept::crash`. The monitor opens `/dev/virtax-crash` and hands over every processor of the machine, also those that are not switched on, before the machine runs or runs again. Then it writes the name into `order`. Until that is written, `order` has the name from before: a machine that has not run since the last crash goes on from that crash's record. Without the device, or when the module refuses one processor, the machine runs all the same, `load` with `After::Panic` answers `NotProtected` with the reason, and `After::Vmm` still works.

## Starting the monitor of a machine that goes on

One monitor for each machine, started by whoever starts it the way virtax's worker does (`virtax/worker/bin/src/vmm.rs`):

```
virtax-vmm --orders /run/virtax/vmm/<any name>.sock --storage /run/virtax/storage/blocks.sock
```

- Both are what the worker gives. A machine that goes on needs no `--assets`: its files lie in its kept directory.
- As root, in a session of its own (`setsid`), standard input from `/dev/null`, standard output and error into a file, `VIRTAX_LOG=info`. With virtax's worker that file is the socket's name with `.log`. The program goes on when the one that started it ends: it must not be in a systemd unit that kills all of its processes when it stops (`KillMode=process`, as `virtax-worker.service` has it). That unit also gives `LimitNOFILE=1048576` and `LimitMEMLOCK=infinity`.
- `--orders` is where it listens. The directory is made if it is missing. The worker takes in every `*.sock` it finds in its `--vmms` directory (`/run/virtax/vmm`) when it starts, so a monitor started before it is the worker's from then on, by whatever name.
- `VIRTAX_KEEP_MACHINES=<directory>` belongs into its environment too, with the parent of the machine's directory: `Keep` holds for the one machine, and the worker may give this monitor another one later.
- No descriptor is handed to it. It opens `/dev/kvm`, `/dev/net/tun`, `/dev/vhost-net`, `/dev/virtax-memory` when the memory is the host module's (`Kept::backing` is `MODULE`), and `/dev/virtax-crash` when it is there. Its vsock needs no device.

What has to be there before `Vmm.Prepare`:

1. the kept file system, at the same path as before the crash: the records name the assets and the disks' tables by their whole paths;
2. the machine's memory in the host module, by the name `Kept::prepare.fittings.memory`, when the module has it;
3. every tap in `Kept::prepare.fittings.taps`, by its name, persistent, up, and made with `multi_queue vnet_hdr` (`ip tuntap add dev <tap> mode tap multi_queue vnet_hdr`, `ip link set <tap> up`). The monitor makes none and refuses one that is not there or is down. What the machine reaches through it is not the monitor's matter.

The storage server may come later, and need not have made its socket yet.

The calls, in this order, over gRPC on the socket:

1. `keep::load(directory, After::Panic)` in the starter, before it starts a monitor at all. `Err(Refused)` is the answer for this machine: it does not go on, and the text says why.
2. The starter fills `state.processors` and `state.chips` in, and makes one `Exit` for every processor (below).
3. Start the program and wait until the socket is there: it listens from the moment it is.
4. `Keeping.Keep{directory, back: ComeBack{exits, run: kept.run}, or_unprotected: false}`.
5. `Vmm.Prepare(kept.prepare)`. It opens and maps everything, and nothing of the machine runs.
6. `Vmm.Restore{state, paused: Some(kept.paused)}`. Its answer is the word that the machine runs: `Busy{phase: RUNNING}` comes after every processor was let go, and `PAUSED` for a machine that was held. Nothing has to be called after it.
7. If somebody wants to know: `Keeping.Protection{}` says since when a next crash is survived, and `Vmm.Changes{}` is a stream of `Busy`, one now and one for each change.

What can go wrong is always the status of one of these calls, never an exit code. The program goes on listening after a refused call. The starter then ends it with SIGTERM and leaves the machine's directory as it is.

| call | status | what it is |
|---|---|---|
| `Keep` | `INVALID_ARGUMENT`, `FAILED_PRECONDITION` with `virtax.vmm.Occupied` | a path that is not whole, a monitor that has a machine already: a fault of the starter |
| `Prepare` | `UNAVAILABLE` with `virtax.machine.CannotStart` | the text says what is missing: a tap, the memory, a file, that another monitor lives in the directory (`Held`), that another monitor wrote of the machine after it was read (`RanOn`), or that the exits cannot be this machine's (`NotItsExits`) |
| `Prepare` | `UNAVAILABLE` with `virtax.vmm.CannotShow` | this Linux gives machines less of the processor than the last one did; `lacks` names it |
| `Restore` | `UNAVAILABLE` with `virtax.machine.CannotStart` | the machine cannot go on from this: an access that does not fit its record, a clock rate this processor cannot give, a state KVM refuses |
| `Restore` | `FAILED_PRECONDITION` or `INVALID_ARGUMENT` | a call out of its order, or a state of another machine |

`Keep` and `Prepare` change nothing in the machine's directory. So when `Prepare` was refused for something that was not there yet, the calls can be made again with a new monitor and the same `exits`. A refused `Restore` is final: what it had done until then is not taken back, and a second try after it is not tested. Once `Restore` has answered `Busy`, the same `exits` must never be used again: the machine is further by then.

The program's exit code says only how it ended itself: 0 after SIGTERM or SIGINT, within 6 seconds; 1 when it could not listen or its server failed; 2 for a wrong command line. A machine that switches itself off does not end its monitor. The other way round it does: SIGTERM for a monitor whose machine runs ends the machine and takes its kept directory away, as a stop by the worker does. <!-- not a result: a time limit in the monitor -->

## Whether a running machine is protected

```
pub fn protection(directory: &Path) -> Result<kept::Protection, Refused>;
message Protection { repeated string lacks = 1; uint32 processors = 2; uint32 written = 3; uint64 started = 4; uint64 since = 5; string ended = 6; }
```

`Keeping.Protection{}` answers the same from the monitor. The machine is protected when `lacks` is empty, and only then. Otherwise each entry is one reason, the ones `load` with `After::Panic` would give at this moment. `processors` counts the machine's processors, also those that are not switched on, and `written` how many of them the host module writes down. It is 0 or all of them: a machine with one processor missing cannot go on. `order` holds both numbers. `started` is when this monitor had the machine ready to run, and `since` when the last reason went away, in milliseconds since 1970 by the server's clock. `since` is 0 while `lacks` is not empty, so `since - started` is how long the machine ran without protection after its start, and `since` moves when it lost its protection later and got it back. A machine that comes back starts anew in both. Both answers read what is written, not what the monitor remembers. `Refused::Nothing` means that no machine is kept in the directory.

A machine that the host module did not take is offered to it again every 2 seconds while it runs. A processor that is in KVM is held back for the length of that call. So the answer changes by itself when the module is loaded or made ready later. A module that has a machine cannot be unloaded: the monitor holds its device open until it ends. All processors are handed over at the start, so switching one on later changes nothing. <!-- not a result: how often the monitor asks -->

A machine whose memory comes from the host module is protected only when that module says `armed` in `/sys/module/virtax_host/parameters/keep_state`. The monitor reads it as it begins to keep the machine, and gives what stands there as the reason when it is anything else, and when it does not read. The module sets it as it is loaded and not again.

## Machines of a worker

A worker that knows nothing of this keeps its machines too: a monitor started with `VIRTAX_KEEP_MACHINES=<directory>` in its environment keeps each machine that it is not told about in `<directory>/<the machine's id>`. virtax's worker hands its own environment on to every monitor, so one line in a drop-in of its unit is enough. Such a machine runs also when it cannot be kept, on a full disk for example: `Protection` then says why, nothing half written stays, and the next start tries again.

A new machine leaves 64 MiB of that disk free (`keep::STAYS_FREE`), because after a crash the storage server and `raise-next` write there before any machine goes on. The monitor looks before it writes a file of the machine there and again after it, because others may start at the same moment. It does not ask this of a machine that starts itself again: that one had its place there. A file counts with its whole length, also where it has holes: how much of it is written is known only once it is read. Where there is less, the reason begins "no room in what is kept for", and names the machine's records, its kernel, its initramfs or the files it is shown. <!-- not a result: the bound that the code has -->

A caller of `Keep` decides that by `or_unprotected`. With it, the machine is one of those. Without it, `Vmm.Start` and `Vmm.Prepare` refuse. They also refuse, with it or without, when another monitor that lives keeps its machine in the directory, because that machine may be this one and may run. The refusal is known by its detail and not by its text: `virtax.vmm.kept.NotKept{why}`, read with `virtax_program::failure_detail::<kept::NotKept>(&status, "virtax.vmm.kept.NotKept")`. Every other failed start has `virtax.machine.CannotStart` as before.

A machine comes back once from what is kept: the new monitor writes on in the same files. The exits it was given count until its processors are handed over for the next crash, which is before any of them runs; after that they are refused (`RanOn`). If the monitor ends in between, the same exits may be given to another one, with what `load` says then: `access` names what was carried out for them already, and that is not done a second time.

`Refused` says why a machine cannot go on: `Nothing`, `Starting`, `HandedOut` (it may run somewhere else), `Ended` (it had switched itself off or asked for a restart), `NotProtected` with every reason, `Unreadable`, `Held` (another monitor that lives keeps its machine there), `RanOn` (another monitor went on with it, or began to, since it was read), `NotItsExits` (a processor is missing or there twice, or an access has not the bytes or the size it says). The last two come only when a monitor takes the machine up.

A monitor holds its machine's directory with a lock (`flock` on the directory itself) for as long as it lives. The kernel takes the lock back when the monitor ends, in any way. A second monitor that is told to keep a machine there, or to go on with it, waits two seconds for that and then refuses, and changes nothing.

When the machine is over (stopped, or its monitor ended with SIGTERM or SIGINT), its monitor takes everything away: `order` first, which is written through before the next one goes, then the other files, and the directory last. So wherever a crash comes in between, there is the whole machine or none. A directory without `order` is no machine: `load` says `Nothing`, and who lists all machines passes over it. The next monitor of the same machine uses it again. A machine that came back keeps its assets, and with them its directory, until its monitor ends, because it may be started again and has them nowhere else. A monitor that is killed takes nothing away, also when its machine is not wanted any more.

Who can tell that such a machine is not to come back calls `virtax_vmm::keep::remove(directory, over)`. It holds the directory, reads whose machine is there, and asks `over` with that (`Whose`: the machine's id and since when it runs, as in `Protection.started`), or with `None` when there is no whole machine. So what decides is looked at while no monitor can go on with the machine. After a yes it takes the same things away in the same order. It answers `false` without touching anything after a no, or when a monitor that lives has the machine: then `over` is not asked. It cannot tell a machine that is over from one that still waits for its new monitor after a crash: that is for `over` to say. Who is killed after `order` went leaves a directory without one, and the next call clears it with `None`. An `order` that is there and cannot be read is an error, and nothing is touched. A file that is not one of these stays where it is, with the directory, and is named in the error.

The files, in this order when the machine starts: `order` with the phase `STARTING`, `access`, `devices`, `serial`, `hotplug`, `processors`, `memory`, and `plugged` when its memory device is made. A machine with a net whose frames the monitor sends itself has `sent` too, and `Order.sent` says so. The phase becomes `RUNNING` or `PAUSED` when the machine is whole.

What a comeback opens depends on what the machine has: always `order`, `access`, `devices`, `serial`, `hotplug` and `processors`, `plugged` when it has the memory device, `sent` when `Order.sent` is set, `memory` in its full length when its memory is that file, the table of each disk, and the assets. One function looks at all of them (`standing` in `keep.rs`), for `protection`, for `load` and for the monitor that takes the machine up. So a machine without one of them is not protected and says which. The running monitor also compares the files it writes with the ones that have their names, because it writes on in a file that was moved away or replaced by a copy, and a comeback would open the other one. While a machine is taken up nothing that is missing is made anew.

## What has to lie on the same file system

In the directory or beside it, on the same file system: the files the machine was started from, and the tables of its disks' requests. If one of them does not, the machine runs and is not protected, and `order` or `devices` says why.

- The assets, and the kernel and initramfs the machine was started from. The monitor's `--assets` lies in `/run` on a normal server, which a crash empties, and a normal machine runs its first program straight from such a file. So the monitor puts each of these files beside what is kept, as `asset-<SHA-256 of all of it>` in the machine's directory, before the machine starts and again when its assets gain a file. The prepare in `order` names these and not where they came from. A file is there once for all machines that have it: the name in each machine's directory is a hard link to one file, and `.assets/<SHA-256>` beside the machines' directories is one more. So a name that begins with a dot there is no machine. Assets that already lie on the same file system are linked and not copied. The last machine that ends takes the file along. What a killed monitor left there goes with the next machine that ends or lets one of its files go. `load` and `protection` read each file and compare its SHA-256, once in a process for all machines that share it. After a crash the program that brings the machines back is a new process, so it reads each of these files once before it starts a machine; a monitor that comes back relies on that and does not read it again. A file that cannot be put there makes the machine not protected, and it runs on. A machine sees a file that it gains before the monitor has put its assets beside what is kept anew: from just before that until then, and for good when the monitor could not do it, `order` says that it is not protected.
- A disk's table (message `Table`): the monitor finds the file by the name behind the descriptor that GET_INFLIGHT_FD answers with, and notes its inode, length and shape, or that the server gives none. It asks for the table before the machine runs, always one of 256 places for each queue, and writes the answer down before it enables a queue. So a machine whose disk has no table says so before its first request. After the end it opens the same file, checks inode and length, and gives it back with SET_INFLIGHT_FD before it enables a queue. It never asks for a new one then, and a storage server that refuses the table gets no queue. Nor does one that no longer takes tables, or that does not say whether it took one (no REPLY_ACK).
- The disks of a machine that goes on from a saved state (a point, a move): its queues run from the moment its state is set, which is before anything of it is written down. So they are told before that where the machine will be kept, and ask for their tables then. Every storage server has to say that it takes its table before a queue of any disk runs: what the machine left in a queue is carried out as soon as it runs, and a second try from the same state would do it again. Only a disk that will run is given there: one that its driver has not started, or that needs a reset, has nothing to go on with. A storage server that refuses a table makes the order fail, with the reason. One that has none makes the machine one that is not protected, and its disk goes on from the used index as in a machine that is not kept. That it has none counts until the machine resets the disk or the disk is joined again. A storage server that has none either says nothing new then. When a link breaks in the middle of a start, the queues that ran go on behind what was answered, also when a new table is written down in between.
- A disk that its driver let go (`Disk.spent`): when the machine resets a disk, nothing in its table counts any more, but the record keeps the table. When the driver starts the disk again, the monitor takes all marks out of the old table, gives it back, asks for a new one and writes that down, and only then enables a queue. This order is what makes a crash between the reset and the start harmless: the storage server of the second Linux makes no new table before it has the one from before, and refuses while a request in it is open. A table that the storage server had made and that was not written down yet is found in the place of the old one; so for such a disk only the length is checked.
- A machine that starts again in the same monitor, by itself or by orders: the monitor remembers the disks of the run before with their tables, and gives each table back with no mark in it before it asks for a new one, as after a reset. What is owed belongs to one run of a machine and not to a process, and only the monitor knows when that run is over. So a storage server that waits for the requests of a crash hears that they are void. A machine that restarts itself while its storage server is not there does not stop for it: its disk is made as it was, its requests wait, and it is joined when the storage server comes. A start by orders is refused then, as in virtax.
- A block that is a file on this server, which the monitor writes by itself: its writes wait in the page cache and end with the kernel. The machine is not protected while `order` names one, and `order` names it before the machine has it. It comes back after the end of its monitor alone.

What the storage server has to do for this: answer SET_INFLIGHT_FD with an error when it refuses (REPLY_ACK), and make a new table each time it is asked with GET_INFLIGHT_FD, also in the second Linux once it has the old one back and nothing in it is open. It may refuse one with no answer at all, as vhost-user has no word for it: the monitor breaks the link off after 5 seconds and joins the disk again. The start of a kept machine's disk takes at most 30 seconds, with every time it is joined again, whatever a storage server does not answer; then the disk needs a reset, or the machine's start fails. A disk of a machine from a saved state has as long to take its table, before that. The first link of a disk and each try to open a broken one again have as long too, and the wait for the answer that a disk is let go is a part of it. <!-- not a result: two time limits in the monitor -->

An interrupt can be lost between what the machine finds and its delivery, so a comeback raises them before the machine runs: each queue's, for answers it was not told of, and each device's for its configuration, with the next generation number, because the monitor may have ended between a new size and its word of it. While a machine runs, that word comes after the record of the new number. A disk whose storage server comes later is called twice: at once, for what was answered before the end, and when it is joined, as after every broken link. An interrupt with nothing new behind it does no harm, a missing one would.

A machine does not wait for its storage server to come back: `Vmm.Restore` returns, the machine runs, and a disk whose server is not there yet keeps the size, features and queues it had. Its requests wait. When the server is there, the monitor compares what it offers with what the machine knows, and only then starts the queues. A larger disk is the same disk; a smaller one, another shape or a missing feature is refused and tried again.

One refusal is final: `FAILED_PRECONDITION` with `virtax.storage.NotServed`, which the storage server gives when the disk is another server's or can be by now (it is open there, was on its way there, or is open nowhere), or when what was kept of it is of another server, local store or boot. It can come when the monitor asks for the disk for the first time, or later, after the storage server dropped the disk's link because the worker had said so. A machine that came back ends on that word: its nets and its vsock stop first, then its processors, and the disk is not asked for again. Its phase is `STOPPED` then, `Protection.ended` of `Keeping.Protection` has the reason, and nothing of it is kept any more. A `Vmm.Resume` of a machine that was held is refused with the same reason. A machine that did not come back was placed here by a worker that knew where it belongs; for it such a refusal is tried again like every other, as virtax does.

After every other refusal the machine runs on, what it asks of the disk waits in its queues, and the monitor asks for the disk again. Some of these are left by a crash: the kept answer about the disk is missing or damaged, the table of its open requests is not there, its log is not as its machine was told, a layer of it is open here with places from before the worker's word, there is no room to keep it, or two ends of its log do not agree. The storage server then says once for each reason, as an error, that the disk is withheld, and `vx machine show` says that the machine gets no answer from it. For 30 seconds it tries to open the disk each time the monitor asks, and after that at most once in 5 seconds: until then it repeats its last refusal. A word of the worker about the disk (its link open again, an order, another answer than before) begins the 30 seconds anew. A log that was refused is not read again as long as the answer about the disk, the marks, and the names, lengths and times of the files on the server's own drive are the same. The disk is served once the reason is gone: by the worker's word, by a new start of the storage server, or by what the refusal names. The worker's word can also be that the disk is open nowhere. Another server can have run the machine since then, so for a machine that waits this word is final, and only one that the worker starts gets the disk. <!-- not a result: a limit in the program -->

## A record

Files `order`, `devices`, `serial`, `hotplug`, `processors`, `plugged`: one record each, in two slots.

| at | bytes | what |
|---|---|---|
| 0 | 8 | `virtax-k` |
| 8 | 4 | version, 1 |
| 12 | 4 | bytes of a slot, S |
| 64 | 24 | how many writes, the nanoseconds they took, the longest |
| 88 | 8 | bytes of the last record, when it did not fit into a slot; otherwise 0 |
| 96 | 8 | since when records fit again, in milliseconds since 1970; 0 when they always did |
| 4096 | S | slot 0 |
| 4096 + S | S | slot 1 |

A slot: u64 number, u64 length of the body, 32 bytes SHA-256 over number, length and body, and at 64 the body. The number is 0 while the slot is written. The whole slot with the higher number is the record. <!-- not a result: the layout of a slot -->

A record that does not fit makes both slots count for nothing, with the one store at 88: the one before is not what the machine is any more. The machine runs on and is not protected, `Protection` names the file and the bytes, and the next record that fits gives the protection back.

No cache line is flushed before the number is stored, and none has to be. Linux ends in a panic or a stopped monitor, and in neither case does the memory lose its power or a processor its caches. The stores of one processor are seen in their order by every other one and by a card, now and by the next kernel. A flush would cost time on every access and would protect only against a loss of power, which nothing here promises to survive. Two things would make this wrong: a processor that drops its caches without writing them back (`INVD`, which Linux never does after its start, or a reset by the firmware), and a second Linux that maps this memory as uncached. It has to be ordinary write-back memory there too, as the pmem driver maps it.

## The accesses

File `access`: the numbers of each processor's accesses to devices.

| at | bytes | what |
|---|---|---|
| 0 | 8 | `virtax-n` |
| 8 | 4 | version, 1 |
| 12 | 4 | processors |
| 64 | 4 each | words: the PCI address, the clock's index, vsock's next port, how the machine ended (0: it runs) |
| 4096 + 64 n | 24 | processor n: u64 begun, u64 finished, u64 the one carried out again (0: none; highest bit set: a write the processor is past), until the processors are handed over |

An access that changed a device stands with its answer (message `Access`) in the record of that device's new state, so that both are there or neither.

In the processor's `kvm_run`, the monitor sets `exit_reason |= 0x4b500000` when it has begun the access. KVM writes the field afresh at its next exit.

## What a net has sent

Only for a net whose frames the monitor sends itself, one at a time, instead of the kernel's vhost. `Keep::sent(net, queues)` gives it its words before its queues start, and makes the file `sent` at the first such net. `Sent::set(queue, place, used)` is one store and cannot fail.

| at | bytes | what |
|---|---|---|
| 0 | 8 | `virtax-s` |
| 8 | 4 | version, 1 |
| 64 | 8 each | the names of 8 nets: the first 8 bytes of the SHA-256 of each, 0 for none <!-- not a result: the layout of kept memory --> |
| 4096 + 512 n | 512 | net n: 64 words of 8 bytes, one for each transmit queue <!-- not a result: the layout of kept memory --> |

A word: in the upper 48 bits how many frames were taken out of the queue so far, in the lower 16 the ring's used index after the last of them is marked used.

The order of each frame: take it from the ring, set the word, write it to the tap, mark it used. A frame that is dropped goes the same way without the tap. The word is also set when the queue starts, before its first frame.

A new monitor reads the word with `Sent::stood` and the used index in the machine's memory. When the word is one ahead (`Stood::is_unmarked`), the last frame may have left: it is marked used and not sent again. Any other distance is a ring that was set up again since, and nothing is left to be marked. So no frame leaves twice. One can be missing: the frame whose word was set and that had not reached the tap.

More than 8 such nets, or more than 64 transmit queues of one, cannot be kept: `sent` gives none, the machine runs on and is not protected, with that reason.

## What the new monitor is told of each processor

Message `Exit` of `kept.proto`, one for every processor of the machine, as the last kernel left it:

| field | from |
|---|---|
| `processor` | the processor's number in its machine, `vcpu->vcpu_id` |
| `reason` | `vcpu->run->exit_reason`, with the monitor's mark |
| `port`, `write`, `place`, `size`, `count`, `data` | `run->io` with its data at `run->io.data_offset` when the reason without the mark is 2, `run->mmio` when it is 6; `count` is 1 for memory |
| `part`, `parts` | `vcpu->mmio_cur_fragment` and `vcpu->mmio_nr_fragments`; 0 and 0 for a port |
| `open` | `vcpu->arch.pio.count != 0 \|\| vcpu->mmio_needed != 0`, whatever the reason |
| `instruction` | the processor's `rip` |
| `inside` | whether the processor was stopped inside the KVM_RUN call |

While KVM waits for the answers of a read, the processor stands on the instruction. A string instruction (`rep insb`) stands there also after KVM took the answers, with its count and its address moved on: only `open` tells the two apart, not `rip`.

For any other reason the fields of the access stay empty. What is done then:

| the processor's last exit | done |
|---|---|
| a read that changed the device | the recorded answer is given, once |
| a read that changed nothing, or was not begun | the processor makes it again |
| a write to memory, or a string of a port, not carried out | the monitor makes it, once: the processor is past it |
| a write to a port not carried out | the processor makes it again: KVM left it on the instruction |
| a write to a port that was carried out | the processor is moved past it, and the device sees nothing |
| a write to memory, or a string of a port, that was carried out | nothing: the processor is past it |
| anything that does not fit together | the comeback is refused, with the reason |

A request for memory (plugging in, unplugging) is one record in `plugged`: the request, the new state and the answer. When the machine comes back and its queue stands at that request, the request in the machine's memory has to be the same one, with the same descriptor, and gets the recorded answer. When the queue is past it, the answer had arrived. Another request at its place refuses the comeback.

The record is there before the device answers anything, also for a machine that goes on from a state here (moved, woken or from a point): its device answers from the moment its state is set. When the machine resets the device, the recorded request goes with it, once what the queue still had is answered: a new queue counts from 0 again, and an equal request at an equal place is a new one.

Free memory that the machine reports is given back before the machine is told so. When the monitor ends between the two, the new one finds the report still open, because a queue goes on from the used index in the machine's memory, and gives the same memory back once more. The machine waits for that answer and does not use the memory meanwhile, so nothing is lost (`balloon.rs`, `memory_is_given_back_twice_only_while_the_machine_still_waits`). A machine whose memory is a file of the kept directory gives nothing back at all.

Two places decide it, and they are opposite for the two kinds of write. How often an access was made in all, with the monitor stopped exactly there, its end, and a new monitor that is told everything, or not told one of the two things it needs:

| the monitor ends when | access | with the notes | without `Exit` | without the monitor's mark |
|---|---|---|---|---|
| KVM has given it the access | OUT to a register that is read back | 20 stops: 1 | 3 stops: 1 | 3 stops: 1 |
|  | OUT of a byte to the serial port | 20 stops: 1 | 3 stops: 1 | 3 stops: 1 |
|  | a write to a register in memory that is read back | 20 stops: 1 | 3 stops: 0 | 3 stops: 1 |
|  | OUT of seven bytes by one instruction | 20 stops: 1 | 3 stops: 0 | 3 stops: 1 |
|  | IN of a byte from the serial port | 20 stops: 1 | 3 stops: 1 | 3 stops: 1 |
| it has made the access, KVM has not gone on | OUT to a register that is read back | 20 stops: 1 | 3 stops: 2 | 3 stops: 2 |
|  | OUT of a byte to the serial port | 20 stops: 1 | 3 stops: 2 | 3 stops: 2 |
|  | a write to a register in memory that is read back | 20 stops: 1 | 3 stops: 1 | 3 stops: 2 |
|  | OUT of seven bytes by one instruction | 20 stops: 1 | 3 stops: 1 | 3 stops: 2 |
|  | IN of a byte from the serial port | 20 stops: 1 | 3 stops: 0 | 3 stops: 0 |

Each cell is counted from one line for each stop in `results/stops/stops.txt`. `tests/rounds/stops.sh 20` makes the stops again, and `tests/rounds/stops.sh table results/stops` makes this table.

So the monitor's mark and numbers say whether the effect has happened, and only the saved registers with `open` say whether the processor has moved on. Neither is enough alone.
