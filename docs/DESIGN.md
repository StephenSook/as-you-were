# Design

When the Linux of a server crashes, its memory stays as it is, and the machines are still in it. So a second Linux waits in the same server, starts at the crash, finds the machines and lets them go on.

Seen so far:

- **The whole product, on virtual servers.** In the five counted crashes of a virtual server with virtax, our parts and machines made by `vx`, the judged machine went on, as both judges say (`results/vx/h-1` to `h-5`). The other machines beside it ran on too, by a check read by hand (`check.json` of each round). <!-- fact: vx-went-on-qemu-00354d0e-00354d0e -->
- **What those rounds do not show.** Each was the first crash of a new installation. The second Linux was made and loaded by the test rig's own script, not by the installed service. <!-- not a result: limits of those rounds -->
- **A cluster.** Three virtual servers run one virtax cluster and crash with one order, and a fourth with the shared pool stays up ([CLUSTER-TEST.md](CLUSTER-TEST.md)). <!-- not a result: the set-up of the test -->
  With our build 24 of 24 machines went on (`results/cluster-ours`). With virtax alone, in the kind of run in which it keeps most, 0 of 24 did. <!-- fact: cluster-ours-went-on, cluster-plain-old-went-on -->
- An earlier try, with too little memory for the second Linux, lost two machines (`results/superseded/README.md`). The installer now reckons the size. Rounds recorded before the present form of the judges are set aside there too, and nothing here rests on them.
- One machine went on without its disk (`results/vx/first`), and after the crashes tried before it none could be reached; their files are not kept (`results/vx/README.txt`).
- In our own rig a machine with two busy processors went on after each of six crashes. After one its test program missed 48 traps of a hardware breakpoint; in three other rounds some were missed before the crash. Traps are lost below such a test server without us too, but whether these were is not proven (`docs/LIMITS.md`). `results/crash-controls-1`, `results/crash-busy-1` <!-- fact: counted-busy-went-on -->

All the counted crashes above are planted panics of virtual servers on an AMD processor: no loss of power. The three of a real server are told below. The rounds of one server are on an AMD EPYC 4345P with Linux 7.0.0-56-generic, ended by `echo c > /proc/sysrq-trigger`, with at most 2 processors in a machine. <!-- not a result: the setting of those rounds -->
The rounds of our own rig were on virtax v0.1.18; the counted rounds and the cluster test are on v0.1.19. There too, a machine made by `vx` gave new callers the boot ID from before after each of three planted crashes of a virtual server (`results/net/late-wait-1` and two more). Neither judge was asked there, and old connections were not looked at. On a real server, rented for it, three planted crashes were counted, one after the other, and the machine went on in 3 of 3 (`results/rented-1`). There the installer had put our parts on the server, and its own service had loaded the second Linux. With one part missing, or with virtax alone, it did not go on (`results/rented-controls-1`). Before that there were only trials there: `results/metal/shut-way`, made to find a fault of ours, and a small test machine with throwaway programs (`results/metal`). <!-- fact: rented-1-went-on-metal-35828c8b-35828c8b --> No comeback is recorded of a machine that sleeps in the moment of the crash. <!-- fact: counted-late-wait-boot -->

Kept memory is one copy: a server that loses power loses it. More limits are in [LIMITS.md](LIMITS.md), what we believe in [ASSUMPTIONS.md](ASSUMPTIONS.md), who can read and change what in [SECURITY.md](SECURITY.md).

## Measured, and only built

| What was checked | On what | What that does not show |
|---|---|---|
| Memory module: finds its layers, regions and pages again | QEMU servers, no machine running on them: 390 of 390 and 1000 of 1000 crashes (`results/module`) | a running machine after the crash <!-- fact: module-crash-steps, module-crash-busy --> |
| Monitor: a machine goes on | the five counted crashes, 5 of 5 (`results/vx`); 200 of 200 stops made each access once (`results/stops`) | a machine that sleeps at the crash <!-- fact: vx-went-on-qemu-00354d0e-00354d0e, counted-stops --> |
| Storage: confirmed writes stay | the cluster runs, shared pool: 1,431 of 1,431 writes confirmed before the crash (`results/cluster-ours`) | lost power, a lying drive, a crash of the pool <!-- fact: cluster-ours-confirmed-before-on-disk --> |
| Network: objects and connections are back | virtual servers: callers without a machine 3 of 3, objects 3 of 3 (`results/net`) | real network cards <!-- fact: counted-callers, counted-network-objects --> |
| Second Linux: starts at the crash and takes over | the five counted crashes, 5 of 5 (`results/vx`), and on a real server, loaded by the installed service, 3 of 3 (`results/rented-1`), AMD processors | a processor by Intel; a server that was left alone from the installation to the crash <!-- fact: vx-went-on-qemu-00354d0e-00354d0e, rented-1-went-on-metal-35828c8b-35828c8b --> |
| Worker: what came back is not started again | no file of its own; seen only inside whole rounds (`results/vx`) | its own behaviour, apart from those rounds |
| Gate: answers of a strict machine wait | one virtual server, virtax v0.1.18 (`results/hold-1`, `results/still-2`) | nothing opens it by itself; no receiver outside the server; two known ways past it when the machine resets its card (`docs/HOLD.md`, "Known gaps") |
| Cluster: its servers crash at once | three virtual servers, 24 of 24 machines (`results/cluster-ours`) | real servers; the pool server crashing <!-- fact: cluster-ours-went-on --> |
| Models: take-over by another server | searches inside small bounds (`models/results`) | that the code is right; that take-over is not in this tree |

## The words

Machine, monitor (`virtax-vmm`), worker, storage server and layer are virtax's words. These are ours:

| Word | Meaning |
|---|---|
| dead Linux | The one that crashed. Its memory is read, its code never runs again. |
| second Linux | The one that starts at the crash, loaded before into its own memory. |
| kept region | Memory that both leave alone. The machines' memory is in it. |
| kept disk | A file system in memory, `/keep`, that both leave alone. |
| note | Eight bytes for each page of the kept region: which layer has it, and as which of its pages. <!-- not a result: a size --> |
| entry | What the module knows of one layer or region, written in two places by turns. |
| room | The part of the kept region that the crash path writes into. |
| answer | The word that a stopped processor writes into the room. |
| crash record | The state of the machines' processors, in the room. |
| kept state | What a monitor writes to `/keep` beside its machine while it runs. |
| open request | A disk request that is taken and not yet answered. |
| comeback | A machine going on in the second Linux. |
| refuse | Not to go on, and to say why, instead of guessing. |

## What must hold

`tests/rounds/judge.py` asks these ten points of a round. `tests/rounds/recheck.go` asks them again, and `tests/rounds/again.py` lets both ask about all crashes kept here. <!-- not a result: what the programs do -->
Points 2 and 10 are about the measurement. **Both say PASS for the five counted crashes of a virtual server (`results/vx/h-1` to `h-5`) and for the three of a real one (`results/rented-1`).** <!-- fact: vx-went-on-qemu-00354d0e-00354d0e, rented-1-went-on-metal-35828c8b-35828c8b --> "Also" names results of narrower tests.

**1. The server crashed, and another Linux took over.**
- Code: `raise/arm/src/load.rs::load` puts the second Linux in place, `raise/first/src/main.rs::begin` is what it does first.
- Red without it: `tests/rounds/test_accept.py::test_a_plain_restart_is_no_takeover`, `tests/rounds/still.sh::whole`

**2. A request of the caller was under way.**
- Code: `tests/rounds/judge.py::requests`
- Red without it: `tests/rounds/test_rounds.py::test_crash_on_a_silent_connection`

**3. The old connections go on, with no number missing, doubled or wrong.**
- Code: `raise/net/src/taps.rs::put`, `raise/net/src/nat.rs::carry`, `raise/net/src/flows.rs::find`
- Red without it: `raise/net/src/flows.rs::a_callers_connection_is_kept_with_its_way_back`
- Also: `results/net/callers-1`, without the tables `results/net/callers-nothing`, and in a cluster `results/net/cluster-both-1`

**4. The guest speaks by itself after the crash.**
- Code: `raise/state/src/state.rs::timer` gives a timer that had fired its interrupt.
- Red without it: the round `CONTROL-timer` in `tests/rounds/cpu/count.py::CONTROLS`, and for the judge `tests/rounds/test_rounds.py::test_pulse_predates_boundary`
- Also: with the timer taken away `results/crash-controls-1/CONTROL-timer-1`

**5. It is the same life of the guest.**
- Code: `virtax/worker/kernel/zig/Keep.zig::makeRegions` finds its memory. `virtax/worker/bin/src/work/raised.rs::take_back` takes it back without a start.
- Red without it: `virtax/worker/bin/src/work/tests/raised.rs::a_machine_that_came_back_is_taken_back_without_a_start`
- Also: `results/module/layers.txt`, the bytes of ten machines, and without our parts `results/plain-0.1.19-1`

**6. A new connection reaches the same guest.**
- Code: `raise/net/src/taps.rs::put`
- Red without it: `tests/rounds/network.sh`, which compares every object of the network
- Also: `results/net/network-1`, with a machine `results/net/late-wait-1`

**7. Every processor and its timer go on.**
- Code: `raise/state/src/state.rs::state`, `raise/state/src/state.rs::taken`, `virtax/worker/vmm/src/vm/arch/x86_64/crashed.rs::count_on`
- Red without it: `raise/state/src/state.rs::an_interrupt_that_the_guest_ended_is_not_in_service`, `virtax/worker/vmm/src/vm/arch/x86_64/crashed.rs::on_kvm_a_machine_s_counter_goes_on_over_the_pause_only_after_a_crash`
- Also: `results/state-4`: our reading against virtax's own save

**8. Every confirmed write is on the disk.**
- Code: `virtax/worker/storage/src/keep.rs::saved`, `virtax/worker/storage/src/vhost/inflight.rs::recover`, `virtax/worker/storage/src/engine/engine.rs::refuse_short`
- Red without it: `virtax/worker/storage/src/vhost/ordering.rs::replay_cannot_overwrite_an_answered_b`, `virtax/worker/storage/tests/engine/kept.rs::a_disk_whose_log_ends_before_what_was_answered_is_refused`, `tests/rounds/disk.sh::written`
- Also: `results/disk-list-thrown-away` and `results/disk-list-thrown-away-2`, without the list of open requests: in most of these rounds some stay unanswered

**9. The guest's console goes on.**
- Code: `virtax/worker/vmm/src/keep/access.rs::numbered`
- Red without it: `virtax/worker/vmm/tests/kept.rs::a_byte_is_sent_once_where_kvm_would_send_it_again`, and for the judge `tests/rounds/test_rounds.py::test_stale_console`
- Also: `results/stops`

**10. The server did not die by itself.**
- Code: `tests/rounds/judge.py::platform_faults`
- Red without it: `tests/rounds/test_invalid.py::test_invalid`

## How a comeback goes

1. **Before the crash** `raise arm` loads the second Linux and reads it back from the kernel's memory (`raise/arm/src/load.rs::held`). If anything is missing it says `NOT PROTECTED` and why. Where the installer got our programs, a service calls it at each start, and a timer looks a minute after its last look whether something has changed since, as far as that can be told without reading a file whole. If so, all is looked at again at once, and else in parts, which begin once a day (`raise/arm/src/watch.rs::watch`). `docs/LIMITS.md` names what only these find. `raise-net` keeps a list of the network up to date on every kind of node (`raise/net/src/follow.rs::follow`).
2. **In the crash path** each processor writes down what only its own registers hold of a machine (`virtax/worker/kernel/c/crash.c::virtax_crash_save`). All but the one that crashed then go to a place in kept memory with its own code and page tables, answer from there and sleep (`virtax/worker/kernel/c/still.c::virtax_stand`). The one that crashed copies the rest from KVM's structs (`virtax/worker/kernel/c/crash.c::virtax_crash_all`) and jumps.
3. **Silence.** The second Linux takes the bus from the cards (`raise/first/src/devices.rs::quiet`) and counts the answers (`raise/first/src/still.rs::judge`). Cards come first because a network card goes on writing into the dead Linux' memory until then (`results/metal/bus-master`). The strongest case is RDMA, which `raise arm` refuses: another server went on writing into the memory of a dead one for up to 12.83 s, until the bus was taken. With the bus taken at once that ended after 1.35 s at most (`results/metal/orders-under-way`). That taking the bus protects against a drive is NOT PROVEN: the drives did the same with it and without it. This was on two rented servers of one kind, with throwaway programs. <!-- fact: dead-card-takes-data-for, stopped-card-takes-data-for -->
4. **More checks:** watchdogs, the kept disk, the same processor and settings of KVM, and the devices that machines need. With a single reason against it, no machine goes on.
5. **The module** is loaded last. It finds the kept region again or says why not (`virtax/worker/kernel/c/keep.c::virtax_keep_after_crash`).
6. **The machines.** `raise/next` writes a file for each one: do not start this from its disks. Then, side by side, the network comes back, the storage server starts, the other processors are woken (`raise/next/src/processors.rs::wake`), and each machine gets a new monitor. Before that the module is told anew where KVM keeps the processors (`raise/next/src/ready.rs::again`): it writes them down in the next crash too. A machine runs once the network and the storage server are there or have failed (`raise/next/src/main.rs::before_machines`, `raise/next/src/machines.rs::go_on`).
7. **The server is whole again.** The second Linux woke in the small piece that was set aside for it, and that piece is used up. `raise grow` takes the dead Linux' memory and loads the next second Linux (`raise/arm/src/grow.rs::grow`), before the server's own system starts. See below.
8. **The server's own system** starts beside the running machines.

If no machine goes on, the reason goes to the console and, once nothing of the dead Linux can write any more, to `/var/lib/virtax/raised/last.json` on the server's own drive (`raise/first/src/last.rs::leave`). Then the server restarts. A server without a kept machine gets its network back and starts its own system (`raise/next/src/main.rs::without_machines`). One that is only an ingress node has no module: there the dead kernel's own count says that all processors stopped (`raise/first/src/counted.rs::judge`).

### Whole again

1. **What may be taken** (`raise/first/src/grow.rs::plan`). Not the kept region and the kept disk, and nothing that a device may still use: the IOMMU's old table of devices, its rings and its page tables. Their addresses are read from the IOMMU itself. A card without a driver loses the bus, is reset, and is looked at once more, because its driver may give it the bus back before it resets it. One that the kernel cannot reset gets its driver first, while all that it could still write to is the dead Linux'. If it only shows a picture, it stays off instead. A card that can only name low addresses gets its data copied by the kernel; on a kernel that would not do that, the server names the card as the reason (`raise/first/src/devices.rs::narrow`). A processor that never woke in this Linux still runs the dead one's code, and with some processors the hardware or the firmware keeps memory of its own there (`raise/first/src/holders.rs`). If one of these cannot be told, nothing is taken.
2. **A note** that the dead Linux' memory is no longer what it was. From then on no program reads it (`raise/dead/src/lib.rs::give_away`).
3. **The place for the next second Linux.** It comes first, because later all memory is in use. It is one piece, or two where no piece is large enough: the kernel gives both to the Linux that wakes there (`raise/first/src/grow.rs::place`). Nothing is loaded into the low one, so it is only written down and need not be a whole block.
4. **As much memory as loading needs**, and then the next second Linux is loaded.
5. **The rest**, block by block, each to the kernel's own way of adding memory (`virtax/worker/kernel/c/next.c::virtax_next_take`).
6. **A look at the end:** what the kernel holds is what was loaded, and its list names all of the memory (`raise/arm/src/grow.rs::forgotten`).

The server says that it is not protected until the last step is done. Its own system waits for that, but not longer than a minute (`raise/next/src/grow.rs`): if the kernel is stuck there, somebody still has to be able to log in. Some cards get their driver only from that system, and may write from then on. So the list of cards for the next second Linux also has those that this one was told of itself (`raise/first/src/devices.rs::told_before`).

The place has to look like the one the kernel sets aside at a start: memory that is online, with pages that are reserved. Memory that was added but is offline does not do: `/proc/kcore` shows only zeros of it, so there would be no way to check whether the kernel really holds what it was given.

The kernel looks for that place in a struct of its own, `crashk_res`, and offers it to no module. `raise grow` takes the address from `/proc/kallsyms`. The module does not trust an address that it is given: before it writes there, it reads the struct in a way that cannot fault, and goes on only if it is the entry that the kernel calls `Crash kernel`, of that very kind, and empty (`virtax/worker/kernel/c/next.c::virtax_next_resource_wrong`). On a kernel without that name, or with another struct there, no place is made. The server then still takes the memory, says "not protected" with the reason, and a second crash restarts it.

Who can ask the module for this: `/dev/virtax-next` is there only in a Linux that woke after a crash. Only root can open it, and each call asks for the right to administer the system (`CAP_SYS_ADMIN`) as well (`tests/rounds/still/door.py`).

A server that goes on after each crash would also go on crashing. So the crash path writes down for which machine the crashed processor was at work: the kernel's code ran there for that machine's monitor, and no interrupt had only happened to come (`virtax/worker/kernel/c/crash.c`, `guilty`). The third such crash within ten minutes for one machine, and that machine stays down with the reason in `vx machine get`, while the others go on (`raise/next/src/cause.rs::may_go_on`). It stays down also when the server crashes again (`raise/next/src/files.rs::stayed_down`). When a server has two or more machines and none of the others can go on either, it restarts, because they come back only by that. The restart then starts the one that stayed down from its disks as well (`raise/next/src/main.rs`, `restarts`). A crash of which no machine is known to be the cause counts for none. On a server that can keep machines each crash after which a second Linux goes on has a line in `/keep/raise/crashes.jsonl`, which holds the last 100. <!-- not a result: what the program does -->

What the dead Linux said last is still in its memory. Before that is given away, the end of its log is read out of it by the description that every kernel leaves for such readers (`raise/dead/src/words.rs::last`). It is kept in `/keep/raise/words.json`, for root alone, and `raise status` shows the line that says what it died of.

One processor may be missing at the end. The one that a server starts with cannot be started a second time by another processor. When the crash was on another one, it sleeps until the server is restarted.

## The bad moments

"A pause": the next answer comes later, on the same connection. "The end": the connection is lost, as it is without us. The module's own crash tests (`virtax/worker/kernel/try/crash`) ask for memory, not for running machines: `results/module/crashes.txt`. Their results named on this page are of a build from before the module gave pages back in batches. The cases for that are `virtax/worker/kernel/tests/crash/batch.rs`: a second crash in or between the batches came back as it must in 410 of 410 cases. <!-- fact: module-batch-crashes --> `tests/rounds/still.sh` has no result here.

| Moment | What happens | The caller sees | Test |
|---|---|---|---|
| Before the note of a new page | The page counts as free. The machine never had it: the note comes first (`virtax/worker/kernel/c/store.c::virtax_store_lay_one`). | a pause | `virtax/worker/kernel/tests/crash/steps.rs::ACTS`, a crash at each step: `results/module/crash-steps.txt` |
| In the write of a note | It is one store, there or not, and the kernel's struct page says it again. Where they differ, the machine is refused (`virtax/worker/kernel/c/keep.c::virtax_keep_compare`). | a pause, or the end | `virtax/worker/kernel/tests/crash/harm.rs::note-of-another` |
| While the second Linux settles the notes | Until the last write the next Linux compares again. Then the notes count alone, with a checksum (`virtax/worker/kernel/c/keep.c::virtax_keep_settle`). | the end | `virtax/worker/kernel/tests/crash/harm.rs::note-moved-once-settled` |
| In the write of an entry | Its number is written last (`virtax/worker/kernel/c/tables.c::virtax_keep_close`). Until then the one before it counts. | a pause | the same steps |
| In the crash record | One that is not whole is refused (`raise/state/src/record.rs::read`). | the end | `raise/state/src/record.rs::a_record_that_is_not_whole_is_refused` |
| In the write of kept state | It has two places. The number goes in last, and a SHA-256 covers the rest (`virtax/worker/vmm/src/keep/record.rs::put`). | a pause | `virtax/worker/vmm/src/keep/record.rs::a_write_cut_off_anywhere_leaves_the_record_before` |
| In the write of a disk's file or of the network's list | It is written beside the old one and renamed (`virtax/worker/storage/src/keep.rs::write_whole`, `raise/net/src/known.rs::write`). | a pause | NOT TESTED with a crash in between |
| Between an access of the guest and the monitor's word for it | Each access has a number. The new monitor makes it, gives the recorded answer or refuses (`virtax/worker/vmm/src/keep/access.rs::answer_again`). | a pause | `virtax/worker/vmm/tests/kept.rs::a_write_to_a_port_is_made_once_where_kvm_would_repeat_it`, `results/stops` |
| Between a disk's answer and the word for it | The table names the last answer, the ring in the guest's memory says whether it got there (`virtax/worker/storage/src/vhost/inflight.rs::recover`). | a pause | `virtax/worker/storage/src/vhost/inflight.rs::an_answer_whose_clearing_was_cut_is_not_taken_again` |
| Two writes of one block are open | Both are done again, in the order in which the disk took them (`virtax/worker/storage/src/vhost/queue.rs::run`). | a pause | `virtax/worker/storage/src/vhost/ordering.rs::two_writes_of_one_block_left_open_on_two_rings_end_as_the_one_taken_last` |
| Two processors crash at once | We rely on Linux, which lets one into the crash path and stops the other. | a pause, if that is so | NOT TESTED |
| A processor does not stop | It may still run a machine, so none goes on. It may be at work in `/keep` too, so that stays closed (`raise/first/src/main.rs::main`). | the end | `raise/first/src/still.rs::the_silent_ones_are_named`, `tests/rounds/still.sh::deaf` |
| A card writes on | Its bus is taken before anything uses kept memory, and the bit is read back. Only a card that a driver of the second Linux's own kernel has reset keeps its bus. If any other keeps it, or a card is not on the list and no such driver shows that it stopped, no machine goes on. | a pause, or the end | `raise/first/src/devices.rs::the_second_linux_stops_them_all`, `tests/rounds/still.sh::stuck` |
| A second crash while machines come back, or before the next second Linux is loaded | None waits yet. The server restarts, and it had said "not protected". | the end | `tests/rounds/still.sh::steps`, a crash after each step of `raise grow`, without a machine: `results/again/steps`. The network alone: `results/net/callers-twice-1` |
| A second crash while the rest of the memory comes | With each block the kernel writes its list for the next second Linux anew, and in that moment nothing would start it. Else the next one wakes. | a pause, or the end | `tests/rounds/still/steps.txt` names each place and what has to follow |
| A second crash after that | The next second Linux wakes, as the first one did. | a pause | `tests/chain/chain.sh`, crash after crash with no restart in between, under one machine with two open connections. `tests/rounds/still.sh::again`, without a machine |
| The kept region is full | A machine larger than the free part is not made. A running one that needs a page too many stands still until there is room again, and so do the others when they need one. | a pause, for as long as the region is full | `tests/qemu/short.sh`, and for an ordinary program, which ends: `virtax/worker/kernel/tests/memory/kept.rs::a_fault_on_a_full_region_fails_and_harms_no_other`, `results/module/suite.txt` |
| `/keep` is full | The machine runs on and is called not protected. | nothing | `virtax/worker/vmm/tests/kept.rs::a_full_disk_costs_a_machine_its_protection_and_nothing_else` |
| A crash while `/keep` is full | The first program deletes a file that waits there for that, and what brings the machines back writes into its room (`raise/first/src/spare.rs::give_back`). | a pause | `tests/qemu/full.sh`, and `raise/next/src/files.rs::a_full_disk_has_room_for_every_machine_when_the_spare_file_is_deleted` |
| Another build of the kernel or of the module | `raise arm` refuses to load it. The module asks again after the crash. | nothing; at a crash, the end | `raise/arm/src/load.rs::the_module_in_the_image_is_the_one_that_runs` |
| Another build of our own programs | `raise arm` compares what runs, the drive and the image with the list of the release (`raise/arm/src/release.rs`). | nothing; at a crash, a pause or the end | `raise/arm/src/release.rs::another_build_is_named`, `raise/arm/src/release.rs::the_image_is_looked_into` |
| The first start with kept memory does not come up | The start after it is as before the installation (`raise/install/menu.sh`). | the end | `tests/qemu/install.sh` |
| The network does not come back | The server sends no reset if that fails half way (`raise/net/src/taps.rs::silence`). The machines go on, with taps that lead nowhere until virtax makes its network anew (`raise/next/src/bare.rs::taps`). | silence, then the end | `raise/next/src/main.rs::a_network_that_never_comes_back_holds_up_no_machine`; ended in the middle `results/net/ended-tap`; without a machine `results/net/opened-gives-up` |
| One machine cannot go on | It holds up no other. | the end, for that machine | `raise/next/src/machines.rs::one_machine_that_cannot_go_on_holds_up_no_other` |

## How it is built

Lines count the tests and are rounded to hundreds. For `virtax/` it is what we added to v0.1.19 (`tests/ours.sh`).

| Part | Work | Language, and why | Lines | Touches in virtax |
|---|---|---|---|---|
| `raise/arm`, `raise/first` | load, check, decide | Rust, one file: the second Linux has no libraries yet | 5,400 | the module's parameters |
| `raise/dead`, `raise/state` | read the dead kernel's memory, make virtax's saved state of what KVM held | Rust: each length and address of a dead kernel is checked | 5,100 | the format of a saved machine |
| `raise/net` | the network, from a list and the dead kernel's memory | Rust, to use virtax's own network library | 6,200 | taps, packet programs, maps |
| `raise/next` | bring all machines back | Rust, to use virtax's monitor as a library | 2,300 | the orders to a monitor |
| `raise/install`, `raise/image` | set the areas aside, make the image | shell: it only calls the server's tools | 1,400 | files beside its units |
| `virtax/worker/kernel` | kept region, crash path | C for the kernel's side, Zig for the module's rules: it had both | 10,400 | page store, faults, freeze, merge |
| `virtax/worker/vmm` | kept state, comeback, the gate of [HOLD.md](HOLD.md) | Rust, as the monitor | 17,100 | processors, buses, serial port, disks |
| `virtax/worker/storage` | open requests, disks after a crash | Rust, as the storage server | 8,900 | vhost, opening of disks |
| `virtax/worker/bin` | what came back is not started again | Rust, as the worker | 6,200 | the start of machines |
| `tests/rounds/judge.py`, `tests/rounds/recheck.go` | the ten points | Python and Go: no mistake is made twice | 1,900 | nothing |

## What it rests on

Taken as given, unchecked:

- Memory keeps its bytes while one kernel jumps into the other: no reset, and no cache is thrown away.
- The dying Linux did not write into a machine's memory. Notes and entries can show such damage, the machines' own pages have no checksum.
- A card without the bus writes no more, and what it had sent has arrived once the bit is read back.
- The processors' time counter runs through the jump.
- KVM's structs mean what they meant in the builds that we tried. Another one is refused (`raise/state/src/kernels.rs::check`).
- What killed the dead Linux does not kill the second one at once.

On other processors than AMD's the module takes no machine into the crash record (`virtax/worker/kernel/c/crash.c::virtax_crash_refuses`).

## What N of N shows

If N rounds in a row go well, the true failure rate can still be as high as `1 - 0.05^(1/N)`, with 95% confidence. That holds only for rounds that are alike and independent, so it says little about another server, load or fault. <!-- not a result: a rule of statistics -->

| What went well | Folder | Rounds | May still fail in up to |
|---|---|---|---|
| a quiet machine with one processor goes on, in our own rig | `results/crash-1` | 5 of 5 | 45% <!-- fact: counted-quiet-machine, counted-quiet-machine-bound --> |
| every network object is there again | `results/net/network-1` and two more | 3 of 3 | 63% <!-- fact: counted-network-objects, counted-network-objects-bound --> |
| callers' connections go on, without a machine | `results/net/callers-1` and two more | 3 of 3 | 63% <!-- fact: counted-callers, counted-callers-bound --> |
| an access is made once although its monitor was stopped | `results/stops` | 200 of 200, in ten cells of 20 | 1.5%, for one cell 14% <!-- fact: counted-stops, counted-stops-bound --> |
| the module finds memory again after a crash at each of its steps | `results/module/crash-steps.txt` | 390 of 390 | not said: each step was tried once <!-- fact: module-crash-steps --> |
| the same after a crash at a random moment, with 16 threads that write | `results/module/crash-busy.txt` | 1000 of 1000 | 0.3% <!-- fact: module-crash-busy, module-crash-busy-bound --> |
| our reading of a machine is virtax's own save, but for timers that fired in between | `results/state-4`, `results/state-1`, `results/state-2` | 330 of 330 | 0.9% <!-- fact: counted-state, counted-state-bound --> |
| virtax v0.1.19 without our parts loses the machine (control) | `results/plain-0.1.19-1` and two more | 3 of 3 | 63% <!-- fact: counted-plain-0.1.19, counted-plain-0.1.19-bound --> |

No model checks the order of writes: those in [MODELS.md](MODELS.md) are about a takeover by another server, which is not in this tree.

## Why not virtax's saved points

A point is a machine at one instant (v0.1.19, `README.md` line 67), and it is only taken while the machine is held still (`worker/bin/src/work.rs` line 9626, `worker/vmm/src/orders.rs` line 1405). A machine that starts again from its last point has lost all that it answered since, unless it was held still before every answer.
