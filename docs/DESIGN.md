# Design

When the Linux of a server crashes, its memory stays as it is, and the machines are still in it. Only the program that ran them is gone. So a second Linux waits in the same server, starts at the moment of the crash, finds the machines and lets them go on.

What has been seen so far, each with its raw files:

- In our own rig, without virtax's worker, a machine with one processor went on in 5 of 5 crashes: program, timer, disk, console and connection. It stood still for 1,263 to 1,468 ms. `results/crash-1` <!-- not a result: counted from results/crash-1, no fact is made of it yet -->
- A machine made with `vx` went on once, after 3.264 s without a word, on the same connection. Its disk did not go on. `results/vx/first` <!-- not a result: counted from results/vx/first, no fact is made of it yet -->
- In one round with two busy processors the machine went on, but its test program missed 48 traps of a hardware breakpoint. Another round missed one before the crash. We do not know the cause. `results/crash-controls-1` <!-- not a result: counted from the rounds themselves, no fact is made of it yet -->

Kept memory is one copy: a server that loses power loses it. What else this does not do is in [LIMITS.md](LIMITS.md), what we believe and how it could be shown false in [ASSUMPTIONS.md](ASSUMPTIONS.md), and who can read and change what in [SECURITY.md](SECURITY.md).

## The words

Machine, monitor (`virtax-vmm`), worker, storage server and layer mean what virtax means by them. These are ours:

| Word | Meaning |
|---|---|
| dead Linux | The one that crashed. Its memory is read. None of its code runs again. |
| second Linux | The one that starts at the crash. It was loaded before, into its own piece of memory. |
| kept region | Memory that both Linuxes leave alone. The machines' memory is in it. |
| kept disk | A file system in memory, `/keep`, that both Linuxes leave alone. |
| note | Eight bytes for each page of the kept region: which layer has it, and as which of its pages. <!-- not a result: the size of a field in the module --> |
| entry | What the module knows of one layer or one region of a machine. It is written in two places by turns. |
| room | The part of the kept region that the crash path writes into. |
| answer | The word that a stopped processor writes into the room. |
| crash record | The state of the machines' processors, written into the room by the crash path. |
| kept state | What a monitor writes to `/keep` beside its machine while it runs. |
| open request | A disk request that the storage server has taken and not yet answered. |
| comeback | A machine going on in the second Linux. |
| refuse | Not to go on, and to say why. The other choice would be to guess. |

## What must hold

These are the ten points that `tests/rounds/judge.py` asks of a round. `tests/rounds/recheck.go` asks them again in another language. **This tree has no round with a comeback that this judge has passed.** The results below come from narrower tests, and each counts only what is said beside it.

**1. The server crashed, and another Linux took over.**
- Code: `raise/arm/src/load.rs::load` puts the second Linux in place. `raise/first/src/main.rs::begin` is what it does before anything else.
- Red without it: `tests/rounds/test_accept.py::test_a_plain_restart_is_no_takeover`, `tests/rounds/still.sh::whole`
- Result: `results/crash-1`

**2. A request of the caller was under way.** This is a condition of the measurement, not of the product.
- Code: `tests/rounds/judge.py::requests`
- Red without it: `tests/rounds/test_rounds.py::test_crash_on_a_silent_connection`
- Result: `results/plain-1`, which is virtax without our parts

**3. The old connections go on, with no number missing, doubled or wrong.**
- Code: `raise/net/src/taps.rs::put`, `raise/net/src/nat.rs::carry`, `raise/net/src/flows.rs::find`
- Red without it: `raise/net/src/flows.rs::a_callers_connection_is_kept_with_its_way_back`
- Result: `results/net/callers-1`, and with the tables left out `results/net/callers-nothing`

**4. The guest speaks by itself after the crash.**
- Code: `raise/state/src/state.rs::timer` gives a timer that had fired its interrupt.
- Red without it: the round `CONTROL-timer` in `tests/rounds/cpu/count.py::CONTROLS`, and for the judge `tests/rounds/test_rounds.py::test_pulse_predates_boundary`
- Result: `results/crash-1`, and with the timer taken away `results/crash-controls-1/CONTROL-timer-1`

**5. It is the same life of the guest.**
- Code: `virtax/worker/kernel/zig/Keep.zig::makeRegions` finds its memory. `virtax/worker/bin/src/work/raised.rs::take_back` takes it back without a start.
- Red without it: `virtax/worker/bin/src/work/tests/raised.rs::a_machine_that_did_not_come_back_is_never_started_from_its_disks`
- Result: `results/crash-1`, and without our parts `results/plain-1`

**6. A new connection reaches the same guest.**
- Code: `raise/net/src/taps.rs::put`
- Red without it: `tests/rounds/network.sh`, which compares every object of the network
- Result: `results/net/network-1` for the network alone. No new connection to a machine that came back is recorded in this tree.

**7. Every processor and its timer go on.**
- Code: `raise/state/src/state.rs::state`, `raise/state/src/state.rs::taken`, `virtax/worker/vmm/src/vm/arch/x86_64/crashed.rs::count_on`
- Red without it: `raise/state/src/state.rs::an_interrupt_that_the_guest_ended_is_not_in_service`, `virtax/worker/vmm/src/vm/arch/x86_64/crashed.rs::on_kvm_a_machine_s_counter_goes_on_over_the_pause_only_after_a_crash`
- Result: `results/state-1` and `results/state-2` compare our reading with virtax's own save

**8. Every confirmed write is on the disk.**
- Code: `virtax/worker/storage/src/keep.rs::saved`, `virtax/worker/storage/src/vhost/inflight.rs::recover`
- Red without it: `virtax/worker/storage/src/vhost/ordering.rs::replay_cannot_overwrite_an_answered_b`, `tests/rounds/disk.sh::written`
- Result: only the broken version is kept here. In `results/disk-list-thrown-away` the list of open requests is thrown away, and requests stay without an answer in every round.

**9. The guest's console goes on.**
- Code: `virtax/worker/vmm/src/keep/access.rs::numbered`
- Red without it: `virtax/worker/vmm/tests/kept.rs::a_byte_is_sent_once_where_kvm_would_send_it_again`, and for the judge `tests/rounds/test_rounds.py::test_stale_console`
- Result: `results/crash-1`, `results/stops`

**10. The server did not die by itself.** This too is a condition of the measurement.
- Code: `tests/rounds/judge.py::platform_faults`
- Red without it: `tests/rounds/test_invalid.py::test_invalid`
- Result: every round is asked, and one that fails is INVALID

## How a comeback goes

1. **Before the crash** `raise arm` loads the second Linux and reads it back from the kernel's memory (`raise/arm/src/load.rs::held`). If anything is missing it prints `NOT PROTECTED` and the reason.
2. **In the crash path** each processor writes down what only its own registers hold of a machine (`virtax/worker/kernel/c/crash.c::virtax_crash_save`). Each one but the one that crashed then goes to a place in kept memory that has its own code and page tables, answers from there and sleeps (`virtax/worker/kernel/c/still.c::virtax_stand`). So an answer means that this processor needs nothing of the dead Linux any more. The one that crashed copies the rest out of KVM's structs (`virtax/worker/kernel/c/crash.c::virtax_crash_all`) and jumps.
3. **Silence.** The second Linux takes the bus from the cards (`raise/first/src/devices.rs::quiet`) and counts the answers (`raise/first/src/still.rs::judge`).
4. **More checks:** watchdogs, the kept disk, the same processor and the same settings of KVM, and the devices that machines need. All reasons are collected. With a single one, no machine goes on.
5. **The module** is loaded last. It finds the kept region again, or says why not (`virtax/worker/kernel/c/keep.c::virtax_keep_after_crash`).
6. **The machines.** `raise/next` writes a file for each one: do not start this from its disks. Then it brings back the network and the storage server, and then all machines at the same time, each in a new monitor (`raise/next/src/machines.rs::go_on`).
7. **The server's own system** starts beside the running machines.

If no machine goes on, the reason goes to the console. Once nothing of the dead Linux can write any more it also goes to `/var/lib/virtax/raised/last.json` on the server's own drive (`raise/first/src/last.rs::leave`). Then the server starts again in the usual way.

## The bad moments

In the third column "a pause" means that the next answer comes later, on the same connection. "The end" means that the connection is lost, as it is without us.

| Moment | What happens | The caller sees | Test |
|---|---|---|---|
| Before the note of a new page | The page counts as free. The machine never had it, because the note is written before the page can be found (`virtax/worker/kernel/c/store.c::virtax_store_lay_one`). | a pause | `virtax/worker/kernel/try/crash` crashes at each step of `virtax/worker/kernel/tests/crash/steps.rs::ACTS`. No result kept here. |
| In the write of a note | It is one store, so it is there or not. The kernel's own struct page says the same thing again. Where the two differ, the page is lost and its machine is refused (`virtax/worker/kernel/c/keep.c::virtax_keep_compare`). | a pause, or the end | `virtax/worker/kernel/tests/crash/harm.rs::note-of-another`. No result kept here. |
| In the write of an entry, and after it | The number that makes it count is written last (`virtax/worker/kernel/c/tables.c::virtax_keep_close`). Until then the one before it counts. | a pause | `virtax/worker/kernel/tests/crash/harm.rs::region-damaged`. No result kept here. |
| In the crash record | One that is not whole is refused (`raise/state/src/record.rs::read`). | the end | `raise/state/src/record.rs::a_record_that_is_not_whole_is_refused` |
| In the write of kept state | There are two places. The number that makes one count goes in last, and a SHA-256 covers the rest, so a cut one leaves the one before it (`virtax/worker/vmm/src/keep/record.rs::put`). | a pause | `virtax/worker/vmm/src/keep/record.rs::a_write_cut_off_anywhere_leaves_the_record_before` |
| In the write of a disk's file or of the network's list | It is written beside the old one and renamed, so it is the old one or the new one (`virtax/worker/storage/src/keep.rs::write_whole`, `raise/net/src/known.rs::write`). | a pause | NOT TESTED with a crash in between |
| Between an access of the guest and the monitor's word for it | Each access has a number. The new monitor makes it, gives the recorded answer, or refuses (`virtax/worker/vmm/src/keep/access.rs::answer_again`). | a pause | `virtax/worker/vmm/tests/kept.rs::a_write_to_a_port_is_made_once_where_kvm_would_repeat_it`, `results/stops` |
| Between a disk's answer and the word for it | The table names the last answer, and the ring in the guest's memory says whether it got there (`virtax/worker/storage/src/vhost/inflight.rs::recover`). | a pause | `virtax/worker/storage/src/vhost/inflight.rs::an_answer_whose_clearing_was_cut_is_not_taken_again` |
| Two processors crash at once | Linux lets one of them into the crash path and stops the other like the rest. We rely on that and add nothing. | a pause, if that is so | NOT TESTED |
| A processor does not stop | It may still run a machine, and then that machine would run twice. No machine goes on. The processor is named. | the end | `raise/first/src/still.rs::the_silent_ones_are_named`, `tests/rounds/still.sh::deaf`. No round kept here. |
| A card writes on | Its bus is taken before anything uses kept memory, and the bit is read back. A card that keeps the bus, or that is not on the list, is a reason. | a pause, or the end | `raise/first/src/devices.rs::the_second_linux_stops_them_all`, `tests/rounds/still.sh::stuck`. No round kept here. |
| A second crash while machines come back | No other Linux waits. The server starts again. | the end | The module alone: `virtax/worker/kernel/try/crash` with `^all` has a third kernel look for the machines. No result kept here. |
| A second crash after the comeback | The same: nothing in this tree makes a place for the next Linux. | the end | The network alone, with a third Linux that the test's own rig loaded: `results/net/callers-twice-1` |
| The kept region is full | A new machine that is larger than the free part is refused. A running one that touches a page too many ends. The others go on. | the end, for that machine | `virtax/worker/kernel/tests/memory/kept.rs::a_fault_on_a_full_region_fails_and_harms_no_other` |
| `/keep` is full | The monitor says that its machine would not come back, and the machine runs on. | nothing | `virtax/worker/vmm/tests/kept.rs::a_full_disk_costs_a_machine_its_protection_and_nothing_else` |
| Another build of the kernel or of the module | `raise arm` refuses to load it. The module asks again after the crash. | nothing; at a crash, the end | `raise/arm/src/load.rs::the_module_in_the_image_is_the_one_that_runs` |
| Another build of our own programs | Nothing in this tree compares them. | not known | NOT TESTED |
| The network does not come back | If that fails half way, the server goes on sending no reset (`raise/net/src/taps.rs::silence`). A machine goes on without a network, or its monitor refuses it because its tap is not there. | silence | `results/net/opened-gives-up`, without a machine |
| One machine cannot go on | It is named and holds up no other. | the end, for that machine | `raise/next/src/machines.rs::one_machine_that_cannot_go_on_holds_up_no_other` |

## How it is built

All lines of the files are counted, tests with them. For `virtax/` it is what we added to v0.1.18.

| Part | Work | Language, and why | Lines | Touches in virtax |
|---|---|---|---|---|
| `raise/arm`, `raise/first` | load, check, decide | Rust, linked into one file, because the second Linux has no libraries yet | 3,625 | the module's parameters |
| `raise/dead`, `raise/state` | read the dead kernel's memory, and make virtax's saved state of what KVM held | Rust, because each length and address comes from a dead kernel and is checked before use | 5,034 | the format of a saved machine |
| `raise/net` | the network, from a list and the dead kernel's memory | Rust, to use virtax's own network library | 3,304 | taps, packet programs, maps |
| `raise/next` | bring all machines back | Rust, to use virtax's monitor as a library | 1,033 | the orders to a monitor |
| `raise/install`, `raise/image` | set the areas aside, make the image | shell, because it only calls tools that the server has | 667 | files beside its units |
| `virtax/worker/kernel` | kept region, crash path | C for what touches the kernel, Zig for the module's own rules: it had both | 8,418 | page store, faults, freeze, merge |
| `virtax/worker/vmm` | kept state, comeback | Rust, as the monitor | 10,652 | processors, buses, serial port, disks |
| `virtax/worker/storage` | open requests, disks after a crash | Rust, as the storage server | 5,848 | vhost, opening of disks |
| `virtax/worker/bin` | what came back is not started again | Rust, as the worker | 2,861 | the start of machines |
| `tests/rounds/judge.py`, `tests/rounds/recheck.go` | the ten points | Python and Go, so that one reader's mistake is not made twice | 1,522 | nothing |

`tests/ours.sh` lists every file of virtax that we changed.

## What it rests on

We take these as given. A running server does not check them.

- Memory keeps its bytes while one kernel jumps into the other. The jump is not a reset, and the caches are not thrown away.
- The dying Linux did not write into a machine's memory before it stopped. Notes and entries can show such damage. The machines' own pages have no checksum.
- Linux lets only one processor into the crash path.
- A card without the bus writes no more, and what it had sent has arrived once the bit is read back.
- The processors' time counter runs through the jump at the same rate.
- KVM's structs mean what they meant in the kernel builds that we tried. Another build is refused (`raise/state/src/kernels.rs::check`).
- What killed the dead Linux does not kill the second one at once.

All rounds with a crash here ran on virtual servers on AMD processors. With any other the module takes no machine into the crash record (`virtax/worker/kernel/c/crash.c::virtax_crash_refuses`).

## What N of N shows

If N rounds in a row go well, the true rate of failure can still be as high as `1 - 0.05^(1/N)`, with 95% confidence; from about 30 rounds on that is close to 3/N. That holds only for rounds that are alike and independent, so it says little about another server, another load or a real fault, and no number of rounds shows that a failure cannot happen. <!-- not a result: a rule of statistics, no measurement -->

| What went well | Folder | Rounds | May still fail in up to |
|---|---|---|---|
| a quiet machine with one processor goes on | `results/crash-1` | 5 of 5 | 45% <!-- not a result: counted from the folder, the bound is computed --> |
| every network object is there again | `results/net/network-1` and two more | 3 of 3 | 63% <!-- not a result: counted from the folders, the bound is computed --> |
| callers' connections go on, without a machine | `results/net/callers-1` and two more | 3 of 3 | 63% <!-- not a result: counted from the folders, the bound is computed --> |
| an access is made once although its monitor was stopped | `results/stops` | 200 of 200, in ten cells of 20 | 1.5%, for one cell 14% <!-- not a result: counted from the folder, the bound is computed --> |
| our reading of a machine is virtax's own save, but for timers that fired between the two | `results/state-1`, `results/state-2` | 90 of 90 | 3.3% <!-- not a result: counted from the folders, the bound is computed --> |
| virtax without our parts loses the machine (control) | `results/plain-1` and two more | 3 of 3 | 63% <!-- not a result: counted from the folders, the bound is computed --> |

Most of this page is not a count. It is an argument about the order of writes in the code, with tests that crash between them. No model checks it: the searches in [MODELS.md](MODELS.md) are about a takeover by another server, which is not in this tree.

## Why not virtax's saved points

We do not build on virtax's own points for this. A point is a machine at one instant (v0.1.18, `README.md` line 67), and it is only taken while the machine is held still (`worker/bin/src/work.rs` line 9626, `worker/vmm/src/orders.rs` line 1405). A machine that starts again from its last point has lost all that it answered since, unless it was held still before every answer.
