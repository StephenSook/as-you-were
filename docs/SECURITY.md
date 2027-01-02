# Who can do what

This page is about my own code: what it keeps, who can read or change that, what is checked before it is believed, and what is still open. The words are those of [DESIGN.md](DESIGN.md).

Each line names the code that enforces it. **Open** means that nothing does, and says what would close it. This page has had no review from outside.

In short: root on the server can read and change everything here, as without As You Were. virtax's monitors run as root too: the unit of its worker names no other user (`virtax/installer/node/systemd/virtax-worker.service`), and the worker starts each monitor as the user that it is itself (`virtax/worker/bin/src/vmm.rs::spawn`). So a machine that gets out of its monitor has root's rights on the server, and what is kept is open to it as everything else is. That is virtax's own setup, and I did not change it. Other users, the machines and the network get no new way to change anything that I know of. But some of what is kept stays longer than it has to.

## Kept memory: who can read it, and for how long

Everything in it is in clear text. A machine with encrypted memory is not taken (`virtax/worker/kernel/c/crash.c::virtax_crash_refuses`).

| What | Who can read it | For how long |
|---|---|---|
| The machines' memory, in the kept region | Root. The module's devices have mode 0600 (`virtax/worker/kernel/c/memory.c`, `virtax/worker/kernel/c/control.c`, `virtax/worker/kernel/c/crash.c`, `virtax/worker/kernel/c/storage.c`, and only after a crash `virtax/worker/kernel/c/next.c`). Which other ways Linux gives root, I did not list. | A page is overwritten with zeros when it is handed out again (`virtax/worker/kernel/c/keep.c::virtax_keep_new`), and not before. One that the hardware reported as broken is not handed out again, so it is not overwritten either. **Open 1.** |
| The machines' registers, in the room | Root, as above. | Until the room is overwritten with zeros: at the next usual start (`virtax/worker/kernel/c/keep.c::virtax_keep_clear`), or when the crash path is armed again (`virtax/worker/kernel/c/crash.c::virtax_crash_take_text`). **Open 2.** |
| The second Linux' copy of the room, `/run/raise/room` | Root: it is made with mode 0600, and only if no such file is there (`raise/first/src/host.rs::save`). | It is removed before the second Linux restarts the server because nothing goes on. After a comeback it stays until the server restarts. **Open 2.** |
| Kept state, `/keep/machines`; the files for the worker, `/keep/worker` | Root: folders with mode 0700 (`raise/install/virtax-worker.conf`), in `/keep`, which has it too (`raise/install/keep.sh`). `raise arm` refuses a server where `/keep` is open to others (`raise/install/kept.sh`). The files that the second Linux writes into `/keep/worker` have mode 0644 themselves (`raise/next/src/files.rs::write`), so only the folders above keep others out. | While the machine is there. Removed files are not overwritten. |
| Disks' tables, `/keep/storage` | Root: 0700 for the folder (`virtax/worker/storage/systemd/keep.conf`) and for each disk (`virtax/worker/storage/src/keep.rs::write`), 0600 for a table of open requests (`virtax/worker/storage/src/vhost/inflight.rs::create`). | While the disk is open. |
| `/keep/raise`: what happened at each crash, the end of the dead Linux' log, and the network's list, with the addresses of machines and which public port leads where | Root, because `/keep` is closed to all others (0700). Not each file says so itself. The first program of the second Linux writes with a mask that leaves others nothing (`raise/first/src/sys.rs::close`), but it starts all others with the usual mask (`raise/first/src/sys.rs::usual`). So `crashes.jsonl` has mode 0644 (`raise/next/src/cause.rs::note`). The end of the log has 0600 (`raise/next/src/words.rs`), and so has the network's list (`raise/net/src/known.rs::only_the_owner_can_read_the_list`). | Until lost power. The list of crashes, what went on after the last one, and that log are copied to `/var/lib/raise` on the server's own drive, for root alone, and stay there (`raise/install/arm.sh::remember`). <!-- not a result: who may read these files --> |
| All memory of the dead Linux, `/proc/vmcore` | Root in the second Linux. This file is Linux' own, as on any server that saves crash dumps. | Until the next restart, but for what `raise grow` has taken: that is ordinary memory of this Linux then, and it is overwritten as it is used. |

A server that is switched off loses all of it but the copies in `/var/lib/raise`, because it is ordinary memory. A restart alone does not promise that.

## What every user of the server can read

- The kernel line of the second Linux has a random number, the address of the room and the boot ID of the dead Linux (`raise/first/src/order.rs::read`). `/proc/cmdline` shows them to every user. The number is no secret. It only tells the answers of one load from those of another, and writing a false answer takes the right to write kept memory.
- The kernel line of the usual Linux says where the kept region and the kept disk are (`raise/install/install.sh`), and every user can read it. An address alone opens nothing: reading memory by its address takes root.
- The module's parameters `still` and `still_watched` can be read by every user. They show the number, the address of the room and how many processors are watched (`virtax/worker/kernel/c/still.c::virtax_still_say`). `keep_state`, with the state of the kept region, is for root alone (`virtax/worker/kernel/tests/memory/kept.rs::only_root_reads_what_the_module_says_of_the_region`, run by hand: `results/module/suite.txt`). **Open 3.**
- The image of the second Linux on the server's drive has programs, kernel modules and firmware in it, and which drives and file systems the server's own system is on (`raise/next/src/drive.rs::describe`). `raise/install/arm.sh` and `raise/image/build.sh` make it so that every user can read it. Nothing of a machine is in it.
- After a crash every user of that Linux can go into `/run/virtax/vmm` (0755) and read what the monitor of each machine that came back says there, in `raised-<machine>.log` (0644). The second Linux makes them with the usual mask (`raise/next/src/programs.rs::monitor`). virtax's worker makes the logs of its monitors in the same way (`virtax/worker/bin/src/vmm.rs`). I read this in the code, and did not look for what a log could give away.

## What a machine can influence

A machine cannot write to notes, entries or the room: it only ever gets pages behind them (`virtax/worker/kernel/c/keep.c::virtax_keep_new`). What it can do is choose values that are written down for it.

| It chooses | Where that ends up | What is checked before use |
|---|---|---|
| its processors' registers | crash record | Each size and place has to lie inside the record (`raise/state/src/record.rs::any`). Modes that cannot be brought back are refused (`raise/state/src/state.rs::refuse`). A damaged record is refused and does not stop the reader (`raise/state/src/state.rs::a_damaged_record_is_refused_and_never_stops_the_reader`). |
| its accesses to devices | kept state | An access that is not clear is refused, not guessed (`virtax/worker/vmm/src/keep/access.rs::answer_again`; its test is `virtax/worker/vmm/src/keep/access.rs::what_is_unclear_is_refused`). |
| the numbers of its disk requests | the table of open requests | A number beyond the queue is passed over (`virtax/worker/storage/src/vhost/inflight.rs::taken`). The table's shape and file are compared with the kept ones (`virtax/worker/storage/src/vhost/inflight.rs::take_for`). |
| the used index in its own memory | which requests are done again | Nothing. A false one changes the work on that machine's own disk only. |
| how many connections it opens, and to where | the dead kernel's tables | Chains have a longest length and may not lead in a circle (`raise/net/src/rows.rs::walk`). Only connections that machines opened through this server are put back, also those of a machine that has moved away since (`raise/net/src/nat.rs::sort`). |
| how much memory it touches | the kept region | A machine larger than the free part is not made (`virtax/worker/kernel/zig/control.zig::createRegion`). But no machine has a part of its own reserved: one that touches much can leave too little for another, and that one then stands still until there is room again. **Open 4.** |

## What the second Linux believes

These checks find damage and mistakes. They do not stop root, who could write a correct checksum as well.

| It reads | It believes it only if |
|---|---|
| the head of the kept region | the mark, the checksum of the head, the place, the version, the kernel build and the layout are right (`virtax/worker/kernel/c/keep.c::virtax_keep_after_crash`) |
| a note | the kernel's own struct page says the same (`virtax/worker/kernel/c/keep.c::virtax_keep_agrees`). Once the second Linux has compared them, the notes count alone, and only with a right checksum over all of them (`virtax/worker/kernel/c/keep.c::virtax_keep_settle`; `virtax/worker/kernel/tests/crash/harm.rs::note-gone-once-settled`) |
| an entry | its checksum is right (`virtax/worker/kernel/c/tables.c::virtax_keep_slot_is`) |
| the answers of the processors | they carry the number of this load, and none is missing (`raise/first/src/still.rs::judge`) |
| the crash record | it is whole, has that number and stays inside itself. It has no checksum. **Open 5.** |
| kept state | its SHA-256 is right (`virtax/worker/vmm/src/keep/record.rs::newest`) |
| the files of a disk | their SHA-256, the server, the store and the boot are right (`virtax/worker/storage/src/keep.rs::checked`, `virtax/worker/storage/src/keep.rs::read`) |
| the dead kernel's memory | it is the build and the start that were known before, each address is found in its own page tables, and nothing of that memory was given away (`raise/dead/src/lib.rs::new`, `raise/dead/src/lib.rs::physical`, `raise/dead/src/lib.rs::is_untouched`) |
| the network's list | it is of the start that crashed (`raise/net/src/known.rs::only_the_list_of_the_start_that_crashed_is_taken`) and can be read as what it should be. Of virtax's tables in it, only what the dead kernel's memory has as well is put back; the rest waits for virtax (`raise/net/src/last.rs::at_the_end`). The one exception is the table of the servers that machines must not reach: there one of the two is enough. For cards, addresses, routes and settings the list is believed alone, and it has no checksum. **Open 5.** |

## What `raise arm` refuses

It loads nothing and prints `NOT PROTECTED` with the reason. The checks of cards, watchdogs and server are all made, and all their reasons are printed. Any other reason ends it at once.

A second Linux from before stays loaded while all this is looked at (`raise/arm/src/load.rs::load`). So after a `NOT PROTECTED` a crash can still start it. It looks for itself at the processors' answers, the cards, the watchdogs, the kept disk, KVM and virtax's module, and goes on only if they are right (`raise/first/src/main.rs::begin` and what follows it there). It does not ask every point of this list again, for example not whether all programs are of one release. Only if something fails once the old one is taken out, for example when the kernel does not take the new one or then holds something else, none is left.

- a kernel that is not the very build that runs (`raise/arm/src/main.rs::same_build`), or an image without the build of virtax's module that runs (`raise/arm/src/load.rs::has_build`);
- a program, mine or virtax's, that is of another release: one that runs, one on the drive or one in the image (`raise/arm/src/release.rs::running`, `raise/arm/src/release.rs::strangers`, `raise/arm/src/release.rs::image`). Without the list of a release a word about it is printed, and only a running program of virtax that is too old to go on with machines is refused;
- a processor on which machines cannot be kept (`raise/install/processor.sh`);
- a server whose own system the second Linux could not bring up, because of the drive or the file system it is on (`raise/next/src/drive.rs::describe`);
- a kept area that is not on the running kernel's line, or a line that would be too long (`raise/arm/src/line.rs::line`);
- a card that may write into memory and has no driver, when it does not leave the bus (`raise arm` takes it off first, `raise/first/src/devices.rs::unused`), or one that `raise` does not know, and a card that lets other computers write (`raise/first/src/devices.rs::unknown`);
- a watchdog that runs and whose driver `raise` does not know (`raise/first/src/watchdogs.rs::drivers`);
- no kept disk, or one that others than root can enter, storage server or worker started without it, a dump tool that would take the crash for itself, other code of the kernel that runs before the second Linux, an error that Linux would survive broken, too little room, interrupts that reach a machine past KVM, old-style DMA, or encrypted machines switched on (`raise/arm/src/server.rs::reasons`).

After the load it reads kernel, image and line back out of the kernel and compares them with what it gave (`raise/arm/src/load.rs::held`). `raise loaded` does that again later, and asks the checks of cards, watchdogs and server anew (`raise/arm/src/main.rs::judge`). It also asks whether the network's list is kept up to date, if the loaded image can put the network back. `raise arm` asks that only on a server that keeps connections and no machines (`raise/arm/src/server.rs::network`).

Where the installer got my programs, a service arms at each start of the server, and a timer looks again a minute after its last look (`raise/install/raise-watch.timer`, `raise/arm/src/watch.rs::watch`). Such a look asks the kernel and the drives, and holds the size, the times and the number of my files, virtax's, those that were loaded and the settings of systemd against those of the last look at everything. A file or a folder of these that is there and cannot be read is never as before. When something is not as it was, that look follows at once (`raise/install/arm.sh::watch`). It loads anew for a new reason, and for one that stays with the first look after ten minutes. When the drives or the drivers are other ones it makes the image anew too, at most once an hour. Once a day all begins to be looked at without a reason, one part with each look, and a new image is compared with the one that is there: whoever can write to the drive past its file system, or put a file back with its old number and times, is found only then or when something else makes it look at everything, and `docs/LIMITS.md` names what else is. What is still wrong then goes to this server's journal, and `vx node get` shows it at the line `Protected` to whoever asks. **Open 6.** `tests/qemu/install.sh` tests this, and its result is in `results/release-gates`.

## What it costs in security

- The kernel has to run without lockdown and without Secure Boot (`raise/install/preflight.sh`), because both stop programs from reading kernel memory by its address. A server that needs them cannot use this.
- An error in the kernel that would end one program now ends this Linux (`raise/install/panic.conf`). So whoever can cause such an error can make every machine of the server pause, and a second one before the server is ready for it ends them all. A machine for which the kernel was at work in three such crashes within ten minutes stays down, as long as `/keep` can be read and written: a crash that cannot be counted there holds no machine back. It does not stay down either when the server has two or more machines and none of the others goes on. Then the server starts again, and the ordinary machines start from their disks, that one too (`raise/next/src/main.rs::go_on`).
- A card without an IOMMU that holds it back can write to all memory until the second Linux takes its bus. That is why it does this before anything else (`raise/first/src/devices.rs::quiet`). `raise arm` prints a note for each such card and goes on (`raise/first/src/devices.rs::reach`).
- The guards against faults of the processor stay as they were: the second Linux gets the same words on its line (`raise/arm/src/line.rs::PROCESSOR`), and a difference that a machine could see is a reason not to go on (`raise/first/src/processor.rs::differences`).
- `crash_at` and the other switches of my tests are only in a module that is built with `VIRTAX_TEST_HOOKS`, and the builds of the first program that skip a check are features that are off (`raise/first/Cargo.toml`).

## The network after a crash

**What listens.** No program of mine opens a port, before or after a crash. The storage server and the monitors that `raise/next` starts listen on files (`raise/next/src/programs.rs::storage`, `raise/next/src/programs.rs::monitor`). Until the server's own system starts, only the machines and the kernel itself answer the network. That is read in the code, and no test looks at it.

**What a stranger in the same network can do.**

- Reach the public ports that led to machines before, and no others (`raise/net/src/taps.rs::put`). A port that is not the same in the list and in the dead kernel's memory leads nowhere and stays silent until virtax writes it again (`raise/net/src/taps.rs::silent`, `results/net/late-wait-1`).
- See that the server is silent for a while. Until every connection is back it sends no reset from a port that can be a machine's, and no "unreachable" but the one that says that a packet is too large (`raise/net/src/taps.rs::silence`). The card stays down until then.
- Not lead a machine's answers to another place with a row of the caller's making: a row counts only if its machine and its nodes are known, and its public port too, but for a worker of a cluster, which has no list of those ports (`raise/net/src/flows.rs::flow`, `raise/net/src/flows.rs::what_would_send_packets_to_a_wrong_place_is_left_out`).
- Fill the table of connections, so that silent ones are dropped (`results/net/callers-full`).

**Firewall.** virtax's own rules are put back. The rules of the server's owner come back with the server's own system, some time after the card is up. What is reachable in between I have not looked at. **Open 7.** They never close virtax's public ports, also without a crash: virtax takes those packets before Linux' firewall sees them ([LIMITS.md](LIMITS.md)).

**A machine that came back without its network.** That is one that `raise-net` left out, or each one when the whole network did not come back. Nothing of virtax stands at its tap then, and this server's own Linux would hear what it sends.

- `raise-next` puts a door at each tap that it makes: a packet program that drops everything the machine sends (`raise/next/src/door.rs::shut`). virtax's worker takes it away as its last step, when its own program and the settings of the tap are there (`virtax/worker/network/src/network.rs::tap`). When the worker cannot do that, the door stays and the machine has no network. The worker tries it again at each of its passes, for each tap alone (`virtax/worker/bin/src/work/found.rs::taps`).
- To set such a tap down does not help. Linux then refuses only what a program writes to the tap. A machine's packets come from vhost-net, and that way does not ask whether the tap is up (`tun_xdp_one` in the kernel's `drivers/net/tun.c`). The test of the door shows it. No job runs it: `raise/next/src/door.rs::this_server_hears_a_machine_at_a_tap_without_a_door_also_when_it_is_down`, by hand in `results/tests-by-hand`.
- When the door itself cannot be made, the tap stays down and its machine does not go on (`raise/next/src/machines.rs::taps`). The console, `/run/raise/steps.txt` and the machine's `waiting` text say why. When no machine of the server goes on, an ordinary one starts again from its disks, as after a power cut, unless it is the only one and stays down because the server crashed for it again and again. When others do, this one waits until a person stops it.

If putting the network back fails half way, the silence stays. That is safe and not friendly: callers wait instead of getting an error. The silence is there before a card has its name back, because the server's own system brings a card up as soon as it knows it, also when `raise-net` was ended in the middle (`results/net/ended-card-1`). With the names first, callers were refused then (`results/net/ended-card-old`).

## Open

| | What | What would close it |
|---|---|---|
| 1 | Memory of ended machines lies in the kept region, also over a restart, until the page is used again. | Overwrite pages when they are given back, or all free ones at a usual start. It costs time, which I have not measured. |
| 2 | Registers of machines stay in the room, and in `/run/raise/room` after a comeback. | Remove the copy and overwrite the room once the last machine goes on. |
| 3 | Two parameters of the module show the address of the room and a number to every user. | Mode 0400. |
| 4 | A machine has no part of the kept region for itself. | Promise no more than there is, or reserve what a machine was made with. |
| 5 | The crash record has no checksum, and neither has the network's list, of which only virtax's tables are compared with a second source. | One over each, written last. |
| 6 | A change between two looks of the timer is not seen until the next one. That a server is not protected stands in its own journal, in `raise status`, in `vx node get` at the line `Protected`, and at each of its machines in `vx machine get`. Where the installer did not get my programs, nothing asks. | Let virtax's worker ask by itself. What the last look said it tells the control servers already. |
| 7 | The server's own firewall comes after the card is up. | Put its rules back before the card is raised, or let only the machines' ports through until its system runs. |
