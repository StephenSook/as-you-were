# Design

When Linux panics on a virtax server, the caller waits. The machine's pages stay in memory, including the state of its TCP connections.

All processors of the server save the live registers of the machines on them. One then uses `kexec` to enter a second Linux already in memory. The second Linux silences the cards and checks that the other processors stopped. It brings back storage and the network. A new monitor resumes the machine over the same pages. The caller gets the next reply on the same connection.

A failed server check forces a restart. A power cut loses the memory.

![One connection across the pause and the change of kernel.](pictures/how.svg)

## When Linux panics

When the Linux of a virtax server panics, the machines on it can carry on where they were, with their memory and their open connections. A second Linux waits in memory of its own and takes over.

For a server that fails, [virtax's own runbook](https://docs.virtax.dev/setup/worker-failure) says: "you bring the worker back, and it starts its machines again." After a panic this spares them that start.

Going back to [virtax's last saved point](DESIGN.md#why-not-virtaxs-saved-points) can undo work the machine has already confirmed. A live move and [Linux Live Update](https://docs.kernel.org/core-api/liveupdate.html) need a working kernel. As You Were keeps the machine's memory in place.

1. **Before the panic**, `raise` loads a second Linux into memory of its own. Neither kernel uses the machine's pages for itself. The monitor records device state as it changes.
2. **At the panic**, each processor saves what it holds of the machine. One jumps into the second Linux by `kexec`. No firmware runs.
3. **While the caller waits**, a card can still write to memory. The second Linux disables PCI bus mastering or relies on the card's reset.
4. **To resume**, it brings back storage and networking and gives the machine a new monitor over its old memory. TCP sends unanswered data again. The server's own system starts alongside the running machines.

If a server check fails or none of its machines can resume, the server restarts. It stays up when its only machine is held down [for crashing it again and again](#whole-again). If others resume, someone must stop a [refused machine](RAISED.md) before it can start from disk.

**What was hard**

- The processors are inside the machines when the kernel dies. Their state has to be saved by a kernel that has just failed, and the second Linux has to know that each one has stopped.
- A device can have done its work while the machine still waits for the answer. The monitor saves the answer beside the device's new state, so the new monitor gives it back and does not do the work twice.
- A disk request can be half done. The storage server keeps the list of open requests through the panic and finishes those that are not done.
- The network has to come back without a reset. Until it does, the second Linux keeps the server silent.

## How a comeback goes

[The rented server](TESTS.md#what-i-timed) timed the handover from the stop order. The caller timed the gap between replies. The times below are of an earlier build, `59704e324c85`, on the server of [`rented-2`](../results/rented-2/README.md). [The front page](../README.md#what-was-crashed-and-what-was-held) has those of the build that I hand in.

1. **Reserve memory before the panic.** The installer reserves memory for the machines and a file system called `/keep`. It sets aside separate space for the second Linux. `raise arm` loads the kernel and initramfs, then reads them back.
   - [`raise/arm/src/load.rs::load`](../raise/arm/src/load.rs#L342) and [`raise/arm/src/load.rs::held`](../raise/arm/src/load.rs#L181)
2. **Record changes while the machine runs.** The monitor saves device state in `/keep`. The storage server uses it for the table of open disk requests. `raise-net` updates the network list.
   - [`virtax/worker/vmm/src/keep/record.rs::put`](../virtax/worker/vmm/src/keep/record.rs#L205), [`virtax/worker/storage/src/vhost/inflight.rs::taken`](../virtax/worker/storage/src/vhost/inflight.rs#L484) and [`raise/net/src/follow.rs::follow`](../raise/net/src/follow.rs#L157)
3. **Save the processors at the panic.** One processor records the stop order. Each processor saves its live registers. The processor handling the panic copies KVM state into a crash record in kept memory. Linux then jumps into the waiting kernel.
   - [`virtax/worker/kernel/c/still.c::virtax_still_ask`](../virtax/worker/kernel/c/still.c#L295), [`virtax/worker/kernel/c/crash.c::virtax_crash_save`](../virtax/worker/kernel/c/crash.c#L433) and [`virtax/worker/kernel/c/crash.c::virtax_crash_all`](../virtax/worker/kernel/c/crash.c#L631)
4. **Check the server.** The second Linux was running its startup program **785 to 813 ms after the stop order**. It checks PCI cards before reading the stop replies. Then it takes over the watchdogs, checks `/keep`, looks whether an error of the hardware ended Linux (`raise/first/src/hardware.rs::judge`) and compares processor features and KVM settings. <!-- fact: rented-2-within-linux -->
   - [`raise/first/src/main.rs::begin`](../raise/first/src/main.rs#L203) and [`raise/first/src/main.rs::main`](../raise/first/src/main.rs#L108)
5. **Recover the pages.** The second Linux loads the drivers of the devices that machines open, with virtax's module last. Those of the drives and the network follow in step 6. Just before the module, [`raise/first/src/main.rs::same_module`](../raise/first/src/main.rs#L384) saves and checks a copy of the crash record. `virtax/worker/kernel/c/keep.c::virtax_keep_after_crash` finds the kept region again.
6. **Bring back the machines.** [`raise/next/src/main.rs::next`](../raise/next/src/main.rs#L228) writes a file per machine to prevent a start from disk.
   - **Network and drives.** [`raise/net/src/taps.rs::put`](../raise/net/src/taps.rs#L99) restores the network. Meanwhile [`raise/next/src/main.rs::go_over`](../raise/next/src/main.rs#L335) mounts the drives and [`raise/next/src/processors.rs::wake`](../raise/next/src/processors.rs#L11) wakes other processors.
   - **Storage.** [`raise/next/src/main.rs::before_machines`](../raise/next/src/main.rs#L375) lets local storage start before the network is ready. For a remote pool, it waits for the network attempt to finish.
   - **Monitors.** In parallel, [`raise/next/src/machines.rs::go_on`](../raise/next/src/machines.rs#L207) combines saved device state with KVM's processor and interrupt controller state. It sends `Keep` with the exits to a new monitor, then `Prepare` once the taps are up.
   - **Resume.** [`raise/next/src/machines.rs::bring`](../raise/next/src/machines.rs#L286) waits for the network and storage startup attempts to finish or the wait to expire. It then sends `Restore`. The machine can run while its disk reconnects. The drives, network and machine came back in **another 1,037 to 1,062 ms**. <!-- fact: rented-2-within-back -->
   - **For the next crash.** `raise/next/src/ready.rs::again` tells the module anew where KVM keeps the processors.
7. **Make the server whole again.** The second Linux woke in the small piece that was set aside for it, and that piece is used up. `raise/arm/src/grow.rs::grow` takes the dead Linux' memory and loads the next second Linux. See [Whole again](#whole-again).
8. **Start the server's own system.** [`raise/first/src/main.rs::go_on`](../raise/first/src/main.rs#L437) switches to `/sbin/init` beside the running machines. The worker takes them back through `virtax/worker/bin/src/work/raised.rs::take_back`.

**When replies resume.** The [caller](EARLIER-BUILDS.md#on-a-real-server) saw gaps of **1,931, 2,029 and 2,019 ms** on the open connection. <!-- not a result: rented-2-silence-b-1 to b-3 -->

![Starting the second Linux took longest, then the wait for the network.](pictures/two-seconds.svg)

## The hard parts

What goes wrong when one Linux hands running machines to the next, why, and what I do. Five of these ten have a question of their own below.

| What goes wrong | Why | What I do | Test |
|---|---|---|---|
| A processor of the dead Linux goes on writing into the memory of the machines. | Linux waits one second for the others to stop. Then it goes on without those that gave no answer. | Each processor writes its answer into kept memory. If one is missing, no machine goes on. | [`raise/first/src/still.rs::the_silent_ones_are_named`](../raise/first/src/still.rs#L131) and `tests/rounds/still.sh::deaf` |
| A card writes on into memory. | It does not know that its Linux died. | The second Linux takes it off the bus and reads that back. For a few drivers it relies on their reset. | [`raise/first/src/devices.rs::the_second_linux_stops_them_all`](../raise/first/src/devices.rs#L720) and `tests/rounds/still.sh::stuck` |
| The next Linux hears no card any more, or stops in its own start. | Interrupts were waiting when Linux died. Linux 7.0 can be left with one that it never ends. | The first program ends them before it looks at anything else. | [`raise/first/src/apic.rs::a_second_one_that_waited_behind_the_first_is_ended_too`](../raise/first/src/apic.rs#L493). With two of them planted: [`results/left-interrupt`](../results/left-interrupt/README.md) |
| The caller's connection is reset, although the machine is still there. | The new Linux does not know the connection yet, and answers its next packet with a reset. | A rule that drops these resets comes before all that takes long. It goes when the network is back, but not for a port that still waits for its machine. | [`raise/net/src/taps.rs::a_port_that_waits_stays_silent_and_nothing_else_does`](../raise/net/src/taps.rs#L762) |
| A machine waits for a packet that it already has. | The packet is in its ring, but the interrupt that says so was lost in the crash. | The new monitor raises the interrupt of each queue once. | [`tests/rounds/test_signal.py::test_the_recorded_rounds_are_judged_again`](../tests/rounds/test_signal.py#L136) judges the recorded crashes again, half of them played without this step |
| A device gets one write twice. | KVM leaves the processor on a port write, but moves it past a memory-mapped one. So the place of the processor alone does not say what was done. | The monitor numbers each access and saves the answer beside the device. The new one gives that answer back. | [`virtax/worker/vmm/src/keep/access.rs::a_write_the_processor_stands_on_is_not_made_twice`](../virtax/worker/vmm/src/keep/access.rs#L555) |
| A disk request that has its answer is done again. | The answer is in the ring, and the crash came before the request was taken off the list of open ones. | The storage server holds its list against the ring's index and clears that request. | [`virtax/worker/storage/src/vhost/inflight.rs::an_answer_whose_clearing_was_cut_is_not_taken_again`](../virtax/worker/storage/src/vhost/inflight.rs#L613) |
| The clocks of the machines run a little wrong. | Each Linux measures the rate of the processor's time counter anew and finds another number. | The loader hands on the number of the first Linux (`tsc_early_khz`). | [`raise/arm/src/line.rs::the_whole_line`](../raise/arm/src/line.rs#L283), and `tests/rounds/still.sh::CONTROL-clock` without it |
| The server restarts in the middle of the comeback. | A watchdog of the hardware still counts, and the Linux that wound it is dead. | The second Linux loads its driver and takes it over. Without a known driver for one that runs, the server is not called protected. | [`raise/first/src/watchdogs.rs::each_watchdog_has_a_driver_or_a_reason`](../raise/first/src/watchdogs.rs#L99) and `tests/rounds/still.sh::watchdog` |
| The server comes back and crashes again, and again. | Its Linux may crash because of what it does for one machine. | The crash path writes down for which machine the crashed processor was at work. After the third such crash within ten minutes that machine stays down. When the crash cannot be written down, the machine goes on all the same. When the server has other machines and none of them goes on, it restarts, and that machine starts from its disk too. | [`raise/next/src/cause.rs::the_third_crash_in_ten_minutes_keeps_its_machine_down_and_no_other`](../raise/next/src/cause.rs#L194) |

### Do all processors stop, and how do you know?

The processor handling the panic writes its own reply and runs the second Linux. Each other processor switches to code and page tables in kept memory, writes its reply and halts. The second Linux checks the replies against the number assigned when the module loaded. A missing reply blocks every machine and leaves `/keep` unmounted.

- **Code** [`virtax/worker/kernel/c/still.c::virtax_stand`](../virtax/worker/kernel/c/still.c#L265) and [`raise/first/src/still.rs::judge`](../raise/first/src/still.rs#L22)
- **Test** [`raise/first/src/still.rs::the_silent_ones_are_named`](../raise/first/src/still.rs#L131) and `tests/rounds/still.sh::deaf`

### What does a processor hold that memory does not?

KVM's copy of the machine's vector and debug registers can be stale. The server processor saves live registers as it stops. If `LOADED` is set, recovery needs the matching processor's vector registers and refuses the machine without them. Otherwise it reads the vectors from KVM's copy.

- **Code** [`virtax/worker/kernel/c/crash.c::virtax_crash_save`](../virtax/worker/kernel/c/crash.c#L433) and [`raise/state/src/xsave.rs::area`](../raise/state/src/xsave.rs#L53)
- **Test** [`raise/state/examples/against_virtax/main.rs::processor`](../raise/state/examples/against_virtax/main.rs#L209) compares register bytes with virtax's save. A missing live copy blocked recovery in [the late stop test](ONE-WRITE.md#what-this-does-not-prove).

### Is an exit that the monitor was working on done twice?

KVM can leave a processor on a port write but move it past a memory-mapped write. The monitor numbers the access, marks the exit and saves the answer with the changed device state. The new monitor checks the open flag and instruction pointer against the record. It skips completed writes, finishes missing ones or supplies saved reads.

- **Code** [`virtax/worker/vmm/src/keep/access.rs::numbered`](../virtax/worker/vmm/src/keep/access.rs#L179) and [`virtax/worker/vmm/src/keep/access.rs::answer_again`](../virtax/worker/vmm/src/keep/access.rs#L340)
- **Test** [`virtax/worker/vmm/src/keep/access.rs::a_write_the_processor_stands_on_is_not_made_twice`](../virtax/worker/vmm/src/keep/access.rs#L555) and [`virtax/worker/vmm/src/keep/access.rs::a_write_the_processor_is_past_is_made_once`](../virtax/worker/vmm/src/keep/access.rs#L528)

### Two writes of one block are open. Which one wins?

The one that the disk took last, unless a queue is stopped before the other one is back. Neither had an answer, so the machine may not count on an order, but As You Were keeps the one from before the panic. All queues of a disk share a turn counter. If the server took A and then B, it waits for both queues and writes A and then B again. The monitor starts all queues of a disk before it stops one, unless a start fails twice in a row and leaves its link open. `halt` waits up to 5 s for the queues that run. Then it forces B through, and A follows it. That is an order which the machine has to expect too. <!-- not a result: a bound in the code -->

- **Code** [`virtax/worker/storage/src/vhost/room.rs::admit_again`](../virtax/worker/storage/src/vhost/room.rs#L316), [`virtax/worker/storage/src/vhost/room.rs::ready`](../virtax/worker/storage/src/vhost/room.rs#L206) and [`virtax/worker/storage/src/vhost/mod.rs::halt`](../virtax/worker/storage/src/vhost/mod.rs#L292)
- **Test** [`virtax/worker/storage/src/vhost/ordering.rs::two_writes_of_one_block_left_open_on_two_rings_end_as_the_one_taken_last`](../virtax/worker/storage/src/vhost/ordering.rs#L567)
- **An answered write** is the hard case: [`virtax/worker/storage/src/vhost/ordering.rs::replay_cannot_overwrite_an_answered_b`](../virtax/worker/storage/src/vhost/ordering.rs#L136). Unless a stop forces it, the disk of a kept machine answers no write while an older one in the same place is open.

### What does a card do that writes on?

A network card can still write into the old kernel's memory by DMA. The second Linux clears the PCI bus master bit and reads it back unless it trusts the driver's reset. An unlisted writer blocks recovery unless its driver shows it stopped. For listed cards with `virtio-pci` or `uhci_hcd`, the reset is an assumption.

- **Code** [`raise/first/src/devices.rs::quiet`](../raise/first/src/devices.rs#L296)
- **Test** [`raise/first/src/devices.rs::the_second_linux_stops_them_all`](../raise/first/src/devices.rs#L720) and `tests/rounds/still.sh::stuck`

### What if the note of a page was half written?

A page's note names its layer and position in that layer. The module writes all eight bytes in one store, so recovery sees the old note or the new one. It compares the note with the old kernel's `struct page` and refuses the machine if they disagree, or all machines if nothing says whose page it was. After the module finishes that comparison for all pages, a checksum protects the notes. <!-- not a result: a size -->

- **Code** `virtax/worker/kernel/c/keep.c::virtax_keep_compare` and `virtax/worker/kernel/c/keep.c::virtax_keep_settle`
- **Test** `virtax/worker/kernel/tests/crash/harm.rs::note-of-another` and `virtax/worker/kernel/tests/crash/harm.rs::note-moved-once-settled`

### What if one machine cannot go on?

Each machine has its own task. A failed task reports its reason while other machines can resume. If any resume, the worker leaves a refused machine alone until someone stops it. If the second Linux confirms that all failed, the server restarts.

- **Code** [`raise/next/src/machines.rs::each`](../raise/next/src/machines.rs#L77) and [`raise/next/src/main.rs::go_on`](../raise/next/src/main.rs#L393)
- **Test** [`raise/next/src/machines.rs::one_machine_that_cannot_go_on_holds_up_no_other`](../raise/next/src/machines.rs#L917)

### Can a processor reply too late?

Yes. After copying KVM state, the processor handling the panic scans once for saved host registers. If a save linked to a virtual processor began after copying started, recovery refuses that machine. A save after the scan has no link. If that processor still held the machine's registers, their mark `LOADED` is set and recovery refuses the machine too ([played once](../results/late-stop/README.md#a-processor-that-stops-later-still)). Without the mark Linux had saved them to memory, but for [one rare case](LIMITS.md), and the stop order comes before anything else that the processor would do. That part I read in the code and did not play.

- **Code** [`virtax/worker/kernel/c/crash.c::virtax_crash_all`](../virtax/worker/kernel/c/crash.c#L631) and [`raise/state/src/state.rs::find`](../raise/state/src/state.rs#L281)
- **Test** [`raise/state/src/state.rs::a_processor_that_stopped_only_during_the_copying_is_named`](../raise/state/src/state.rs#L1521) checks the linked case.

### What if a timer fired but KVM had yet to deliver the interrupt?

Recovery puts the interrupt back in the local APIC's pending set for an unmasked timer with a valid vector. A deadline timer can fire again by itself. Recovery also checks whether the machine already ended an interrupt.

- **Code** [`raise/state/src/state.rs::timer`](../raise/state/src/state.rs#L836), [`raise/state/src/state.rs::taken`](../raise/state/src/state.rs#L783) and [`raise/state/src/state.rs::ended`](../raise/state/src/state.rs#L807)
- **Test** [`raise/state/src/state.rs::a_timer_that_had_fired_is_an_interrupt_that_waits`](../raise/state/src/state.rs#L1230) and [`raise/state/src/state.rs::an_interrupt_that_the_guest_ended_is_not_in_service`](../raise/state/src/state.rs#L1240)

### Can the drive finish a write before the machine sees the answer?

Yes. With `/keep`, the storage server waits for the local drive and saves the batch count. A log shorter than that count blocks recovery. Until `used.idx` advances, the server can [repeat the write and publish one answer](ONE-WRITE.md).

- **Code** `virtax/worker/storage/src/engine/store.rs::write_through` and `virtax/worker/storage/src/engine/engine.rs::refuse_short`
- **Test** `virtax/worker/storage/tests/engine/kept.rs::a_disk_whose_log_ends_before_what_was_answered_is_refused`

### How does vhost-user tell which requests still need an answer?

Before publishing an answer, the server records the descriptor head in the in-flight table. The new monitor returns the table to the storage server via `SET_INFLIGHT_FD`. If `used.idx` differs from the saved index, recovery clears that head's flag. The server retries the remaining requests from machine memory and skips unreadable descriptor chains.

- **Code** [`virtax/worker/storage/src/vhost/queue.rs::answer`](../virtax/worker/storage/src/vhost/queue.rs#L124) and [`virtax/worker/storage/src/vhost/inflight.rs::recover`](../virtax/worker/storage/src/vhost/inflight.rs#L459)
- **Test** [`virtax/worker/storage/src/vhost/inflight.rs::an_answer_whose_clearing_was_cut_is_not_taken_again`](../virtax/worker/storage/src/vhost/inflight.rs#L613)

### Why does the caller's TCP connection survive?

The machine keeps its TCP state, but the new kernel needs routes and connection tables. The second Linux installs rules to drop resets on the relevant ports. It rebuilds the taps from the network list and recovers the return path to the caller from the old kernel's maps. For connections the machine opened, it restores address translations.

- **Code** [`raise/net/src/taps.rs::silence`](../raise/net/src/taps.rs#L398), [`raise/net/src/taps.rs::put`](../raise/net/src/taps.rs#L99), [`raise/net/src/flows.rs::find`](../raise/net/src/flows.rs#L165) and [`raise/net/src/nat.rs::carry`](../raise/net/src/nat.rs#L426)
- **Test** [`raise/net/src/flows.rs::a_callers_connection_is_kept_with_its_way_back`](../raise/net/src/flows.rs#L448) and `tests/rounds/test_counted.py::test_a_round_that_lost_connections_did_not_go_on`

### Can the monitor send a frame twice?

When the monitor sends frames itself, it records the next used index before writing to the tap. If that record is one ahead of the ring, the new monitor marks the frame used without sending it. A panic between recording and sending can lose a frame.

- **Code** [`virtax/worker/vmm/src/keep/sent.rs::set`](../virtax/worker/vmm/src/keep/sent.rs#L158) and [`virtax/worker/vmm/src/keep/sent.rs::is_unmarked`](../virtax/worker/vmm/src/keep/sent.rs#L56)
- **Test** [`virtax/worker/vmm/src/keep/sent_tests.rs::a_frame_leaves_at_most_once_wherever_its_vmm_ends`](../virtax/worker/vmm/src/keep/sent_tests.rs#L124)

### Can another monitor use the same saved state?

The monitor locks the machine's directory and checks the [records](KEPT.md) again. It rejects a stale read even if another monitor changed just the serial port. The worker takes back a running machine without starting it from disk.

- **Code** [`virtax/worker/vmm/src/keep/held.rs::hold`](../virtax/worker/vmm/src/keep/held.rs#L70) and `virtax/worker/bin/src/work/raised.rs::take_back`
- **Test** [`virtax/worker/vmm/src/keep/tests.rs::what_was_read_before_another_vmm_wrote_is_not_gone_on_with`](../virtax/worker/vmm/src/keep/tests.rs#L494) and `virtax/worker/bin/src/work/tests/raised.rs::a_machine_that_came_back_is_taken_back_without_a_start`

### Whole again

1. **What may be taken** (`raise/first/src/grow.rs::plan`). Not the kept region and the kept disk, and nothing that a device may still use: the IOMMU's old table of devices, its rings and its page tables. Their addresses are read from the IOMMU itself. A card without a driver loses the bus, is reset, and is looked at once more, because its driver may give it the bus back before it resets it. One that the kernel cannot reset gets its driver first, while all that it could still write to is the dead Linux'. If it only shows a picture, it stays off instead. A card that can only name low addresses gets its data copied by the kernel; on a kernel that would not do that, the server names the card as the reason (`raise/first/src/devices.rs::narrow`). A processor that never woke in this Linux may still run the dead one's code, and with some processors the hardware or the firmware keeps memory of its own there (`raise/first/src/holders.rs`). If one of these cannot be told, nothing is taken.
2. **A note** that the dead Linux' memory is no longer what it was. From then on no program of mine reads it (`raise/dead/src/lib.rs::give_away`).
3. **The place for the next second Linux.** It comes first, because later all memory is in use. It is one piece, or two where no piece in the low part of the memory is large enough: the kernel gives both to the Linux that wakes there (`raise/first/src/grow.rs::place`). Nothing is loaded into the low one, so it is only written down and need not be a whole block.
4. **As much memory as loading needs**, and then the next second Linux is loaded.
5. **The rest**, block by block, each to the kernel's own way of adding memory (`virtax/worker/kernel/c/next.c::virtax_next_take`).
6. **A look at the end:** what the kernel holds is what was loaded, and its list names all of the memory (`raise/arm/src/grow.rs::forgotten`).

The server says that it is not protected until the last step is done. Its own system waits for that, but not longer than a minute (`raise/next/src/grow.rs`): if the kernel is stuck there, somebody still has to be able to log in. Some cards get their driver only from that system, and may write from then on. So the list of cards for the next second Linux also has those that this one was told of itself (`raise/first/src/devices.rs::told_before`).

The place has to look like the one the kernel sets aside at a start: memory that is online, with pages that are reserved. Memory that was added but is offline does not do: `/proc/kcore` shows only zeros of it, so there would be no way to check whether the kernel really holds what it was given.

The kernel looks for that place in a struct of its own, `crashk_res`, and offers it to no module. `raise grow` takes the address from `/proc/kallsyms`. The module does not trust an address that it is given: before it writes there, it reads the struct in a way that cannot fault, and goes on only if it is the entry that the kernel calls `Crash kernel`, of that very kind, and empty (`virtax/worker/kernel/c/next.c::virtax_next_resource_wrong`). On a kernel without that name, or with another struct there, no place is made. The server then still takes the memory, says "not protected" with the reason, and a second crash restarts it.

Who can ask the module for this: `/dev/virtax-next` is there only in a Linux that woke after a crash. Only root can open it, and each call asks for the right to administer the system (`CAP_SYS_ADMIN`) as well (`tests/rounds/still/door.py`).

A server that goes on after each crash would also go on crashing. So the crash path writes down for which machine the crashed processor was at work: the kernel's code ran there for that machine's monitor, and no interrupt had only happened to come (`virtax/worker/kernel/c/crash.c`, `guilty`). The third such crash within ten minutes for one machine, and that machine stays down with the reason in `vx machine get`, while the others go on (`raise/next/src/cause.rs::may_go_on`). That needs the count: when its file in `/keep` cannot be read or written, the crash is not counted, and the machine goes on. It stays down also when the server crashes again (`raise/next/src/files.rs::stayed_down`). When a server has two or more machines and none of the others can go on either, it restarts, because they come back only by that. The restart then starts the one that stayed down from its disks as well (`raise/next/src/main.rs`, `restarts`). A crash of which no machine is known to be the cause counts for none. On a server that can keep machines each crash after which a second Linux goes on has a line in `/keep/raise/crashes.jsonl`, which holds the last 100. <!-- not a result: what the program does -->

What the dead Linux said last is still in its memory. Before that is given away, the end of its log is read out of it by the description that every kernel leaves for such readers (`raise/dead/src/words.rs::last`). It is kept in `/keep/raise/words.json`, for root alone, and `raise status` shows the line that says what it died of.

One processor may be missing at the end. The one that a server starts with cannot be started a second time by another processor. When the crash was on another one, it sleeps until the server is restarted.

## The bad moments

A **pause** ends with a reply on the same connection. **End** means the caller loses that connection.

| Moment | What happens | Caller | Test |
|---|---|---|---|
| Before the note of a new page | The page is still free. `virtax/worker/kernel/c/store.c::virtax_store_lay_one` records it before use. | Pause | `virtax/worker/kernel/tests/crash/steps.rs::ACTS` |
| While writing the note | The note changes in one store. A mismatch with `struct page` blocks recovery. | Pause or end | `virtax/worker/kernel/tests/crash/harm.rs::note-of-another` |
| While settling the notes | Until the final store, the next kernel repeats the comparison. After that it uses the checksum. | End | `virtax/worker/kernel/tests/crash/harm.rs::note-moved-once-settled` |
| While writing a layer or region entry | Recovery uses the old copy until `virtax/worker/kernel/c/tables.c::virtax_keep_close` writes the new number. | Pause | `virtax/worker/kernel/tests/crash/steps.rs::ACTS` |
| While writing the crash record | [`raise/state/src/record.rs::read`](../raise/state/src/record.rs#L219) rejects an unfinished record. | End | [`raise/state/src/record.rs::a_record_that_is_not_whole_is_refused`](../raise/state/src/record.rs#L495) |
| While writing a monitor record | [`virtax/worker/vmm/src/keep/record.rs::put`](../virtax/worker/vmm/src/keep/record.rs#L205) alternates slots and writes the number last. Recovery picks the newest slot whose checksum matches. An oversized record invalidates both. | Pause or end | [`virtax/worker/vmm/src/keep/record.rs::a_write_cut_off_anywhere_leaves_the_record_before`](../virtax/worker/vmm/src/keep/record.rs#L356) |
| While replacing a disk file or the network list | `virtax/worker/storage/src/keep.rs::write_whole` and [`raise/net/src/known.rs::write`](../raise/net/src/known.rs#L353) rename a new file over the old one. | Pause | No crash test in this gap |
| Between a device access and its record | The monitor finishes the access, gives the saved answer or refuses an ambiguous exit. An unrecorded kick can repeat. | Pause or end | `virtax/worker/vmm/tests/kept.rs::a_write_to_a_port_is_made_once_where_kvm_would_repeat_it`, `results/stops`, `results/stops-59704e324` |
| Between a disk answer and its record | The machine sees the answer when `used.idx` advances. Recovery skips it even if the table still says open. | Pause | [`virtax/worker/storage/src/vhost/inflight.rs::an_answer_whose_clearing_was_cut_is_not_taken_again`](../virtax/worker/storage/src/vhost/inflight.rs#L613) |
| Two open writes to one block | Both are written again, in the order in which the disk took them. If a queue stops before the other is back, the order can be the other one. Neither had an answer. | Pause | [`virtax/worker/storage/src/vhost/ordering.rs::two_writes_of_one_block_left_open_on_two_rings_end_as_the_one_taken_last`](../virtax/worker/storage/src/vhost/ordering.rs#L567) |
| Two processors panic together | As You Were relies on Linux to admit one to the crash path and stop the other. | Pause if it does | Not tested |
| A processor fails to stop | No machine resumes. `/keep` stays closed. | End | `tests/rounds/still.sh::deaf` |
| A card keeps writing | A failed bus check blocks all machines. | Pause or end | `tests/rounds/still.sh::stuck` |
| Another panic while machines come back, or before the next second Linux is loaded | None waits yet. The server restarts, and it had said "not protected". The machine starts anew from its disk. | End | `tests/chain/second-panic.sh`, with a machine and two callers: [`results/again/second-panic`](../results/again/second-panic/README.md). `tests/rounds/moments.sh`, before the machine runs again: [`results/moments`](../results/moments/README.md). `tests/rounds/still.sh::steps`, a crash after each step of `raise grow`, without a machine: `results/again/steps`. The network alone: `results/net/callers-twice-1` |
| Another panic while the rest of the memory comes | With each block the kernel writes its list for the next second Linux anew. In that moment nothing would start it. Else the next one wakes. | Pause or end | `tests/rounds/still/steps.txt` names each place and what has to follow |
| Another panic after that, and before the network's list of this start is written (which machines, addresses and ports there are) | The next second Linux wakes and the machine goes on. The list that it finds is of the start before, and it refuses that one. So the machine has no network until virtax makes it anew. The server had said "not protected". | Pause for the machine, end for its connections | [`results/again/second-panic`](../results/again/second-panic/README.md) |
| Another panic when the server calls itself protected again | The next second Linux wakes, as the first one did. | Pause | `tests/chain/chain.sh`, crash after crash with no restart in between, under one machine with two open connections: [`results/again`](../results/again/README.md). `tests/rounds/still.sh::again`, without a machine |
| The kept region fills | A new machine must fit. Running machines wait when they need another page. | Pause until space returns | `tests/qemu/short.sh` and `virtax/worker/kernel/tests/memory/kept.rs::a_fault_on_a_full_region_fails_and_harms_no_other` for an ordinary process: `results/module/suite.txt`, `results/full-region-59704e324` |
| A machine starts while `/keep` is full | It runs and is called not protected. | No change | `virtax/worker/vmm/tests/kept.rs::a_full_disk_costs_a_machine_its_protection_and_nothing_else`, run by hand: `results/tests-by-hand` and `results/full-disk-59704e324` |
| Panic with `/keep` full | [`raise/first/src/spare.rs::give_back`](../raise/first/src/spare.rs#L42) frees the space reserved for recovery if the spare file exists. | Pause if recovery succeeds | `tests/qemu/full.sh`, `results/full-kept-disk`, and [`raise/next/src/files.rs::a_full_disk_has_room_for_every_machine_when_the_spare_file_is_deleted`](../raise/next/src/files.rs#L124), run by hand: `results/tests-by-hand` |
| Kernel or module build differs | `raise arm` checks the kernel version and the module build in the image. | No change now, risk of loss at panic | [`raise/arm/src/load.rs::the_module_in_the_image_is_the_one_that_runs`](../raise/arm/src/load.rs#L746) |
| My programs differ | With a release list, `raise arm` checks running programs, files on disk and the image. | No change now, pause or end at panic | [`raise/arm/src/release.rs::another_build_is_named`](../raise/arm/src/release.rs#L252) and [`raise/arm/src/release.rs::the_image_is_looked_into`](../raise/arm/src/release.rs#L292) |
| Boot with newly reserved memory fails | GRUB falls back to the last working settings (`raise/install/menu.sh`). | End | `tests/qemu/install.sh` |
| Network recovery fails | [`raise/next/src/bare.rs::taps`](../raise/next/src/bare.rs#L82) tries to create disconnected taps. A machine still needs its taps up. | Silence, then a late reply or loss | [`raise/next/src/main.rs::a_network_that_never_comes_back_holds_up_no_machine`](../raise/next/src/main.rs#L855) |

Before restarting, the server reports the reason on the console. After the processor and card checks pass, [`raise/first/src/last.rs::leave`](../raise/first/src/last.rs#L22) also tries to save it in `/var/lib/virtax/raised/last.json`. If the recovery program fails but machines may still be running, the second Linux can continue with the server's own system mounted.

A server with no kept machines takes a different path. [`raise/next/src/main.rs::without_machines`](../raise/next/src/main.rs#L278) tries to restore the network if it has a list. On an ingress node without the module, [`raise/first/src/counted.rs::judge`](../raise/first/src/counted.rs#L39) checks the old kernel's count of outstanding stop replies.

## The same in short

These lines stood on the front page until 29 December 2026.

**In kernel terms.** The guest's pages lie in RAM that `memmap=` keeps from the server's Linux, so they cross the `kexec` where they are, with the guest's TCP sockets and virtio rings in them. At the panic the other processors save their live registers in the NMI that stops them, and the one that panicked saves its own and copies into that RAM what KVM holds of each vCPU, such as the VMCB and the local APIC. The state of the devices and the open disk requests were written there while the guest ran. The second kernel checks that each processor stopped, and a new monitor puts that state into new vCPUs over the same pages: the guest keeps its `boot_id`, and its clock steps forward by the pause.

**No custom kernel.** The server keeps its Ubuntu kernel, and the second Linux starts from that same kernel file in `/boot`. My kernel code is in [virtax's own module](../virtax/worker/kernel). The installer sets memory aside for the machines and for the second Linux, which takes a restart. So far machines are protected on [three kernel builds](LIMITS.md#what-to-know-first) only. <!-- not a result: what the installer does, and a limit -->

**Processors.** Each saves its registers itself, because KVM's copy can be stale. If one does not report that it stopped, no machine is brought back. Every panic in my tests was ordered, so I cannot say how often a real one leaves such a processor.

**Disk.** A drive can finish a write just before the panic, while the machine still waits for the answer. The storage server can then [repeat the write](ONE-WRITE.md) and publish one answer.

**Network.** As You Were holds back TCP resets while it rebuilds the way to the caller.

[Code by step](#how-a-comeback-goes) | [What can stop recovery](#when-linux-panics)

## What it rests on

Recovery relies on these assumptions without checking them.

- RAM retains its contents across `kexec`. The processors keep their caches and the second Linux maps the pages as write-back memory.
- The failing kernel did not damage the machine's pages. The module checks ownership. The pages themselves have no checksum.
- Once the bus master bit reads as clear, earlier writes have arrived and the card sends no more.
- Processor time counters run through the jump and agree closely enough to detect a late save. Equal readings pass.
- KVM fields still mean what the reader expects for the supported builds.
- The drive honors synchronous writes. The machine leaves write buffers intact until the answer appears. The queue publishes the answer before it advances the used index.
- KVM identifies a memory-mapped write before advancing the instruction pointer.
- The fault that caused the panic spares the second Linux.

[`raise/state/src/kernels.rs::check`](../raise/state/src/kernels.rs#L34) checks the kernel and KVM build IDs. [`virtax/worker/kernel/c/crash.c::virtax_crash_refuses`](../virtax/worker/kernel/c/crash.c#L979) requires `kvm_amd` and rejects encrypted machines and active AVIC.

## Why not virtax's saved points

virtax takes a saved point while a machine is paused. Suppose the machine confirms a write to a caller after that point. Restarting from the point takes the machine back before the write. The caller still has the reply.

**When you do not need this.** If your program already runs on several servers at once, and callers may connect again, use that. This is for the machine that runs once.

## Earlier work

The idea is older than this project. [Otherworld](https://doi.org/10.1145/1755913.1755933) (2010) restarted the kernel after a crash and restored its programs. [ReHype](https://doi.org/10.1145/1952682.1952692) (2011) booted a new hypervisor and kept the state of the running machines. <!-- not a result: the years of two papers -->
Otherworld did not yet restore open sockets, so a program with a connection needed a recovery procedure of its own. ReHype restarted Xen alone and kept the virtual machines that hold the drivers. When one of those had crashed too, it did not bring it back.
[Remus](https://www.usenix.org/conference/nsdi-08/remus-high-availability-asynchronous-virtual-machine-replication) (2008) goes another way. In "Remus: High Availability via Asynchronous Virtual Machine Replication" Brendan Cully and others keep a copy of the machine on a second server and bring it up to date many times a second. What the machine sends is held back until the copy has caught up with it. So the machine goes on even when its whole server is lost. But it takes a second server, and every answer waits for the copy, also on a day without a crash. <!-- not a result: what a paper says, and its year -->
My build keeps no copy, so no answer waits for one. It still costs something on such a day: memory is set aside, and synced writes take longer ([the cost](../README.md#on-a-day-without-a-crash)). And it needs the same server to come back: when that server loses its power, its machines start again from their disks.
I brought the idea to virtax on Linux and KVM. Its module, monitor, storage server, network and worker each hold a part of a running machine, and each of them has to hand its part on.

## How it is built

| Part | What it does |
|---|---|
| `raise/install` and `raise/image` | Shell scripts reserve memory and build the boot image. |
| `raise/arm` and `raise/first` | Rust programs load and check the image, then decide whether recovery can proceed. [`raise/arm/src/watch.rs::watch`](../raise/arm/src/watch.rs#L232) checks for changes between boot and panic. |
| `raise/dead` and `raise/state` | Rust code reads the old kernel's memory and builds virtax's saved state from the crash record. |
| `raise/net` and `raise/next` | Put the server's network back with virtax's own network library, then bring back the machines, each with a new monitor. Rust. |
| `virtax/worker/kernel` | C handles the crash path. C and Zig manage the kept pages. |
| `virtax/worker/vmm` and `virtax/worker/storage` | The Rust monitor records device changes. The Rust storage server tracks open vhost-user requests. |
| `virtax/worker/bin` | The Rust worker takes back running machines. |

**How I made it.** These lines stood on the front page until 29 December 2026.

I made all of my own work in this repository during the hackathon, which began on 21 December 2026. Its first commit is from 23 December. The rest is other people's work, used under its own license: virtax v0.1.19 by boxd in `virtax/`, which my changes build on; three fonts under the OFL-1.1 (Anybody, Instrument Sans and Martian Mono); and lines of virtax that some of my files quote. `REUSE.toml` names each one.

I built this with AI coding agents working in parallel under my direction. Changes had to pass tests, many written to fail first, and the riskier ones also had a review by a second AI model.

My work since 23 December 2026 includes everything outside `virtax/` except the third-party work named in [How I built it](../README.md#how-i-built-it), and my changes to the [virtax import](VIRTAX-IMPORT.md). [Licences](../LICENSE).

## What was tested

[Tests and controls](TESTS.md) include a lost connection. My two judges, one in Python and one in Go, check ten conditions, including a request in progress and a kernel change. <!-- not a result: what the programs do -->
Both judges reported success for the five counted virtual server crashes and for the crashes of the rented server, three with commit `59704e324`, three with `de53afe1b`, the 100-round build, and then [100 more](../results/rented-4/README.md) with it. <!-- fact: vx-went-on-qemu-00354d0e-00354d0e, rented-2-went-on-metal-59704e32-59704e32, rented-3-went-on-metal-de53afe1-de53afe1, rented-4-went-on-metal-de53afe1-de53afe1 -->

- **Rented server.** The installed service loaded the second Linux. With the 100-round build the machine resumed in 3 of 3 runs, and then in 100 of 100 under four loads, with a restart of the server before each. With `59704e324` it was 3 of 3. <!-- fact: rented-3-went-on-metal-de53afe1-de53afe1, rented-4-went-on-after-100, rented-2-went-on-metal-59704e32-59704e32 --> It resumed in 0 of 3 with virtax alone and 0 of 2 with a part missing. <!-- fact: rented-controls-2-went-on-metal-plain-59704e32, rented-controls-2-went-on-metal-59704e32-59704e32 -->
- **Virtual cluster.** Three servers panicked. A fourth held the shared pool. <!-- not a result: the set-up of the test -->
  With commit `59704e324`, 24 of 24 machines resumed. With an earlier build, 24 of 24 resumed. With virtax alone, 0 of 24 resumed. The runs of the earlier build and of virtax alone were on another computer. <!-- fact: three-59704e324-all-went-on, cluster-ours-went-on, cluster-plain-old-went-on -->

<details>
<summary>Other runs and what they leave open</summary>

- On the rented server a machine resumed in 3 of 3 runs with an earlier build. <!-- fact: rented-1-went-on-metal-35828c8b-35828c8b --> With eight machines at a time, 32 of 32 resumed, and 8 of 8 with the 100-round build. <!-- fact: rented-traps-1-went-on, rented-traps-2-went-on -->
- The judged machine resumed after five virtual server panics (`results/vx/h-1` to `h-5`). <!-- fact: vx-went-on-qemu-00354d0e-00354d0e -->
  Each installation had one panic. A script loaded the second Linux. <!-- not a result: limits of those rounds -->
  These runs used an AMD EPYC 4345P with Linux 7.0.0-56-generic and at most 2 processors per machine. <!-- not a result: the setting of those rounds -->
- New callers saw the old boot ID after three other panics. This test did not check open connections. <!-- fact: counted-late-wait-boot -->
- A machine with two busy processors resumed after six panics in my rig. It missed 48 breakpoint traps after one. The cause is unknown. <!-- fact: counted-busy-went-on -->
- `raise arm` rejects active RDMA cards it detects. In separate trials on rented servers, RDMA writes continued for up to 12.83 s, or 1.35 s with prompt bus removal. The drive tests did not show whether this protects against a drive that keeps writing. <!-- fact: dead-card-takes-data-for, stopped-card-takes-data-for -->
- The module recovered memory in 410 of 410 crashes during or between batches of returned pages. <!-- fact: module-batch-crashes --> The stop checks (`tests/rounds/still.sh`) of that commit's release gave the expected outcome in 12 of 12 runs. <!-- not a result: counted in results/release-gates/still.txt -->

</details>

[How it works and what was hard](../README.md#how-it-works) | [Changes to virtax](../README.md#built-on-virtax) | [The faults I found in it](FAULTS.md) | [More tests](MORE-TESTS.md) | [How I tested](MORE-TESTS.md#how-it-was-tested) | [Cost](../README.md#on-a-day-without-a-crash) | [Limits](../README.md#limits) | [Try it](../README.md#try-it)
