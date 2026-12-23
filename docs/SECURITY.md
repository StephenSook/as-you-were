# Who can do what

This page is about our own code: what we keep, who can read or change it, what is checked before it is believed, and what is still open. The words are those of [DESIGN.md](DESIGN.md).

Each line names the code that enforces it. **Open** means that nothing does, and says what would close it. This page has had no review from outside.

In short: root on the server can read and change everything here, as without us. Other users, the machines and the network get no new way to change anything that we know of. But some of what we keep stays longer than it has to, and two of our files can be read by every user.

## Kept memory: who can read it, and for how long

Everything in it is in clear text. A machine with encrypted memory is not taken (`virtax/worker/kernel/c/crash.c::virtax_crash_refuses`).

| What | Who can read it | For how long |
|---|---|---|
| The machines' memory, in the kept region | Root. The module's four devices have mode 0600 (`virtax/worker/kernel/c/memory.c`, `virtax/worker/kernel/c/control.c`, `virtax/worker/kernel/c/crash.c`, `virtax/worker/kernel/c/storage.c`). Which other ways Linux gives root, we did not list. | A page is overwritten with zeros when it is handed out again (`virtax/worker/kernel/c/keep.c::virtax_keep_new`), and not before. **Open 1.** |
| The machines' registers, in the room | Root, as above. | Until the room is overwritten with zeros: at the next usual start (`virtax/worker/kernel/c/keep.c::virtax_keep_clear`), or when the crash path is armed again (`virtax/worker/kernel/c/crash.c::virtax_crash_take_text`). **Open 2.** |
| The second Linux' copy of the room, `/run/raise/room` | Root: it is made with mode 0600, and only if no such file is there (`raise/first/src/host.rs::save`). | It is removed when no machine goes on. After a comeback it stays until the server restarts. **Open 2.** |
| Kept state, `/keep/machines`; the files for the worker, `/keep/worker` | Root: folders with mode 0700 (`raise/install/virtax-worker.conf`). | While the machine is there. Removed files are not overwritten. |
| Disks' tables, `/keep/storage` | Root: 0700 for the folder (`virtax/worker/storage/systemd/keep.conf`) and for each disk (`virtax/worker/storage/src/keep.rs::write`), 0600 for a table of open requests (`virtax/worker/storage/src/vhost/inflight.rs::create`). | While the disk is open. |
| `/keep/raise`: what happened at each crash, and the network's list | **Every user of the server.** Both files get the usual mode (`raise/first/src/main.rs::write_down`, `raise/net/src/known.rs::write`). The list has the addresses of machines and which public port leads where. **Open 3.** | Until lost power. |
| All memory of the dead Linux, `/proc/vmcore` | Root in the second Linux. This file is Linux' own, as on any server that saves crash dumps. | Until the next restart. |

A server that is switched off loses all of it, because it is ordinary memory. A restart alone does not promise that.

## What the kernel tells everybody

- The kernel line of the second Linux has a random number, the address of the room and the boot ID of the dead Linux (`raise/first/src/order.rs::read`). `/proc/cmdline` shows them to every user. The number is no secret. It only tells the answers of one load from those of another, and writing a false answer takes the right to write kept memory.
- The module's parameter `still` can be read by every user. It shows that number and the address of the room (`virtax/worker/kernel/c/still.c::virtax_still_say`). So can `keep_state`, which shows the place of the kept region when the module refuses to use it. **Open 4.**

## What a machine can influence

A machine cannot write to notes, entries or the room: it only ever gets pages behind them (`virtax/worker/kernel/c/keep.c::virtax_keep_new`). What it can do is choose values that are written down for it.

| It chooses | Where that ends up | What is checked before use |
|---|---|---|
| its processors' registers | crash record | Each size and place has to lie inside the record (`raise/state/src/record.rs::any`). Modes that we cannot bring back are refused (`raise/state/src/state.rs::refuse`). A damaged record is refused and does not stop the reader (`raise/state/src/state.rs::a_damaged_record_is_refused_and_never_stops_the_reader`). |
| its accesses to devices | kept state | An access that is not clear is refused, not guessed (`virtax/worker/vmm/src/keep/access.rs::answer_again`; its test is `virtax/worker/vmm/src/keep/access.rs::what_is_unclear_is_refused`). |
| the numbers of its disk requests | the table of open requests | A number beyond the queue is passed over (`virtax/worker/storage/src/vhost/inflight.rs::taken`). The table's shape and file are compared with the kept ones (`virtax/worker/storage/src/vhost/inflight.rs::take_for`). |
| the used index in its own memory | which requests are done again | Nothing. A false one changes the work on that machine's own disk only. |
| how many connections it opens, and to where | the dead kernel's tables | Chains have a longest length and may not lead in a circle (`raise/net/src/rows.rs::walk`). Only connections of machines of this server are put back (`raise/net/src/nat.rs::put`). |
| how much memory it touches | the kept region | A machine larger than the free part is not made (`virtax/worker/kernel/zig/control.zig::createRegion`). But no machine has a part of its own reserved: one that touches much can leave too little for another, and that one then ends. **Open 5.** |

## What the second Linux believes

These checks find damage and mistakes. They do not stop root, who could write a correct checksum as well.

| It reads | It believes it only if |
|---|---|
| the head of the kept region | the mark, the checksum of the head, the place, the version, the kernel build and the layout are right (`virtax/worker/kernel/c/keep.c::virtax_keep_after_crash`) |
| a note | the kernel's own struct page says the same (`virtax/worker/kernel/c/keep.c::virtax_keep_agrees`) |
| an entry | its checksum is right (`virtax/worker/kernel/c/tables.c::virtax_keep_slot_is`) |
| the answers of the processors | they carry the number of this load, and none is missing (`raise/first/src/still.rs::judge`) |
| the crash record | it is whole, has that number and stays inside itself. It has no checksum. **Open 6.** |
| kept state | its SHA-256 is right (`virtax/worker/vmm/src/keep/record.rs::newest`) |
| the files of a disk | their SHA-256, the server, the store and the boot are right (`virtax/worker/storage/src/keep.rs::checked`, `virtax/worker/storage/src/keep.rs::read`) |
| the dead kernel's memory | it is the build and the start that were known before, each address is found in its own page tables, and nothing of that memory was given away (`raise/dead/src/lib.rs::new`, `raise/dead/src/lib.rs::physical`, `raise/dead/src/lib.rs::is_untouched`) |
| the network's list | it can be read as what it should be. It has no checksum. **Open 6.** |

## What `raise arm` refuses

It takes away the second Linux that was loaded before, loads none and prints `NOT PROTECTED` with the reason. The checks of cards, watchdogs and server are all made, and all their reasons are printed. Any other reason ends it at once.

- a kernel that is not the very build that runs (`raise/arm/src/main.rs::same_build`), or an image without the build of virtax's module that runs (`raise/arm/src/load.rs::has_build`);
- a kept area that is not on the running kernel's line, or a line that would be too long (`raise/arm/src/line.rs::line`);
- a card that may write into memory and has no driver, or one that we do not know, and a card that lets other computers write (`raise/first/src/devices.rs::unknown`);
- a watchdog that runs and whose driver we do not know (`raise/first/src/watchdogs.rs::drivers`);
- no kept disk, a dump tool that would take the crash for itself, other code of the kernel that runs before the second Linux, an error that Linux would survive broken, too little room, interrupts that reach a machine past KVM, or encrypted machines switched on (`raise/arm/src/server.rs::reasons`).

After the load it reads kernel, image and line back out of the kernel and compares them with what it gave (`raise/arm/src/load.rs::held`). `raise loaded` asks all this again later (`raise/arm/src/load.rs::check`). Nothing asks by itself between two calls, and the installer sets up no service that does. **Open 7.**

## What it costs in security

- The kernel has to run without lockdown and without Secure Boot (`raise/install/preflight.sh`), because both stop programs from reading kernel memory by its address. A server that needs them cannot use this.
- An error in the kernel that would end one program now ends this Linux (`raise/install/panic.conf`). So whoever can cause such an error can make every machine of the server pause, and a second one before the server has restarted ends them all.
- A card without an IOMMU that holds it back can write to all memory until the second Linux takes its bus. `raise arm` prints a note for each such card and goes on (`raise/first/src/devices.rs::reach`).
- The guards against faults of the processor stay as they were: the second Linux gets the same words on its line (`raise/arm/src/line.rs::PROCESSOR`), and a difference that a machine could see is a reason not to go on (`raise/first/src/processor.rs::differences`).
- `crash_at` and the other switches of our tests are only in a module that is built with `VIRTAX_TEST_HOOKS`, and the builds of the first program that skip a check are features that are off (`raise/first/Cargo.toml`).

## The network after a crash

**What listens.** No program of ours opens a port, before or after a crash. The storage server and the monitors that `raise/next` starts listen on files (`raise/next/src/programs.rs::storage`, `raise/next/src/programs.rs::monitor`). Until the server's own system starts, only the machines and the kernel itself answer the network.

**What a stranger in the same network can do.**

- Reach the public ports that led to machines before, and no others: the table is the one from before (`raise/net/src/taps.rs::put`).
- See that the server is silent for a while. Until every connection is back it sends no reset from a port that can be a machine's, and no "unreachable" (`raise/net/src/taps.rs::silence`). The card stays down until then.
- Not lead a machine's answers to another place with a row of the caller's making: a row counts only if its machine, its public port and its nodes are known (`raise/net/src/flows.rs::flow`, `raise/net/src/flows.rs::what_would_send_packets_to_a_wrong_place_is_left_out`).
- Fill virtax's table of connections, so that silent ones are dropped. virtax does that without a crash too: `results/net/callers-full`.

**Firewall.** virtax's own rules are put back. The rules of the server's owner come back with the server's own system, some time after the card is up. What is reachable in between we have not looked at. **Open 8.**

If putting the network back fails half way, the silence stays. That is safe and not friendly: callers wait instead of getting an error.

## Open

| | What | What would close it |
|---|---|---|
| 1 | Memory of ended machines lies in the kept region, also over a restart, until the page is used again. | Overwrite pages when they are given back, or all free ones at a usual start. It costs time, which we have not measured. |
| 2 | Registers of machines stay in the room, and in `/run/raise/room` after a comeback. | Remove the copy and overwrite the room once the last machine goes on. |
| 3 | `/keep` and `/keep/raise` can be read by every user. | Mode 0700 for `/keep`, 0600 for both files, and a check of the modes in `raise/install/kept.sh`. |
| 4 | Two parameters of the module can show an address to every user. | Mode 0400. |
| 5 | A machine has no part of the kept region for itself. | Promise no more than there is, or reserve what a machine was made with. |
| 6 | The crash record and the network's list have no checksum. | One over each, written last. |
| 7 | Nothing asks again by itself whether the second Linux would start. | A service that runs `raise loaded` and arms again, as the test servers have (`tests/rounds/next/server.sh`). |
| 8 | The server's own firewall comes after the card is up. | Put its rules back before the card is raised, or let only the machines' ports through until its system runs. |
