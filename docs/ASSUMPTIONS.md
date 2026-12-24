# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- The witness checks that a Linux boot ID changes on a disk restart. It also compares the shell start ticks and two memory digests, since a new shell can have the same process ID.
- A program that is bound to one processor and sleeps arms the timer of that processor, not of another. If Linux moved such timers, one healthy processor could hide a dead one. test_dead_timer_of_one_processor plays the dead one.
- A read with O_DIRECT shows what the disk holds and not what Linux still has in its memory. If it did not, a disk that lost confirmed writes would pass after a takeover, because the guest's memory is alive then. test_a_real_disk_that_lost_a_confirmed_number wipes a block below ext4 and has to see it.
- Only a Linux that a crash started has /proc/vmcore and `elfcorehdr` among its arguments. The round notes its release, its build and its boot ID, and the release has to be the one that the console shows. A server that only started again is no second Linux.
- A server inside a server can die by itself when the processor's shadow stacks are on. So a round runs only on a server that was started with `nousershstk`, and the forms of such a death on the console make a round INVALID. test_invalid holds six of them, and the ordinary error codes that are none.
- The runner checks that the server reports crash_kexec_post_notifiers off before and after each trial. A missing setting stops the run.
- A direct crash jump needs a fresh Oops or BUG, then a Linux version and that boot's kernel command line with a nonzero elfcorehdr. A process death alone cannot count. The server boot ID must change too.

Test servers and virtax itself:

- Linux sends a question on an open connection that got no answer again after 120 s at the latest (TCP_RTO_MAX). So a caller who heard nothing for so long, after the server's new Linux had answered somebody else, has asked that Linux too. Not seen, but concluded. Shown false by: a recording of the network in which no question goes out for longer. <!-- not a result: a constant of Linux -->
- virtax alone loses a machine when its server's Linux crashes: the connection is reset or stays silent, and the machine starts from zero. Shown false by: `tests/rounds/plain.sh`, which then ends with 1.
- One panic is like another for what comes after it: a planted one (sysrq) stands for a real fault, and one by an interrupt from outside (NMI) shows that no program of the server is needed. Shown false by: `tests/qemu/servertest.sh`.
- virtax refuses addresses of its own networks, 10.64.0.0/10 and 10.255.0.0/16, for a server. The test servers are in 192.168.<n>.0/24. Those of `./try` are in 198.18.<n>.0/24, a range that is kept for tests of networks (RFC 2544): the next number when one is in use, and a word and an end when somebody else uses the range. Shown false by: an `up` in such a network that comes up.
- virtax's installer goes by the version number alone: a changed program in a release with a known number is left out, and the installer says "already up to date". Each own build therefore gets a version made from its bytes. Shown false by: `tests/qemu/servertest.sh <n> <dir>`.
- A test server that is told of shadow stacks, but not of their saved state (qemu 8.2 with `migratable=off`), dies by itself: programs, or init, end with a fault at a shadow stack. It was seen when one program asked for such a stack while another one ran on the same processor, and not with `nousershstk` or without `migratable=off`; no files of those trials are kept, so no count of them is given. The test servers have both. Which program asks for one in a server with nothing to do is not known. Shown false by: `tests/qemu/servertest.sh`, whose control then stays alive. <!-- not a result: settings of the test servers -->
- QEMU keeps the file that `-pidfile` names open until it ends. So a test server is known by its words together with that open file, and a number that another program has by now is not taken for it. Shown false by: `python3 tests/qemu/test_try.py Alive`.
- The package kdump-tools takes the second Linux for itself: on each start it loads its own crash kernel into the one place that there is, and after a crash it saves a dump and restarts the server. Next to it, nothing that lived through the crash stays alive. It has to be off (`systemctl mask kdump-tools kdump-tools-dump`). Shown false by: a server made with `--add kdump-tools` that crashes and is not restarted 20 s later. <!-- not a result: the wait that the named test uses -->
- Of two `crashkernel=` arguments the last one counts, but one with `,high` loses to any without, wherever it stands. Shown false by: `/sys/kernel/kexec_crash_size` on a server made with `--add kdump-tools --append crashkernel=3G,high` that says more than 512 MiB. <!-- not a result: a setting of the kernel command line -->

Network after a crash:

- Whoever puts virtax' maps back runs the same build of virtax as the server did: values are copied as bytes. A map with
  another size of key or value is refused, another meaning of the same size is not seen. `tests/rounds/network.sh`.
- What `virtax-worker` finds in a second Linux is what it finds after a mere restart, when the list of
  `tests/rounds/objects.py` is the same. Shown for the list; that the worker then changes nothing is not tested yet.
- The pins of a server say what it is. `VIRTAX_PUBLIC` is pinned with virtax' network on an ingress node and on no worker,
  because `Network::open` unpins it when there is no edge; the ports in `/sys/fs/bpf/virtax-single-node` are there only on
  a server by itself. Shown false by: `raise-net take`, which prints the kind, on a server of another kind.
- Whatever changes in the network of a virtax server either makes the kernel send a message about a device, an IPv4 address,
  a route or a rule, or is an entry in one of the tables that `raise-net follow` looks at, or a setting that it reads every
  5 s. Shown false by: `tests/rounds/follow.sh`, for public ports and nets of machines. <!-- not a result: a setting -->
- The kernel gives the folder of a module in `/sys/module` a new number each time the module is loaded, so the same number
  means that its variables lie where they did. Not shown by a test: no module was taken out and loaded again.
- The dead kernel's boot id lies at `sysctl_bootid`, 16 bytes as they are read in `/proc/sys/kernel/random/boot_id`. Shown
  false by: `tests/rounds/network.sh`, which would then refuse its own list, and with `--leave-out start` not refuse it.
- `raise-net put` needs nothing of the server's own drive: with raise's own image alone the list is the same as before the
  crash. Shown false by: `SMALL=1 tests/rounds/network.sh`. The card of a test server has its driver in the kernel itself,
  so that a driver is loaded from the image is not shown.
- A connection that a machine opened goes on when the new kernel is given its entry with the same address and port in the
  translation, and is told not to judge packets by their numbers. Seen on kernel 7.0 after a real crash, by hand
  (`results/net`); a round of this repository that repeats it is still missing.
- The dead kernel's table of connections is read out of its memory by the second Linux (`raise/dead`), so no code
  for it runs in the kernel that dies. Addresses and the places of structure members are asked from the healthy kernel and
  hold for its build id and its present start alone; with another one nothing is read. A module `nf_conntrack` that is
  taken out and loaded again after `raise-net take` lies elsewhere, and then its table is not found or is refused.
- The table of connections is whole when the kernel's `nf_conntrack_generation` is even: the kernel makes it odd before it
  moves the entries into a table of another size, and even after it. An odd one is refused, and then no connection to the
  outside comes back. The row of an entry follows from its addresses, `nf_conntrack_hash_rnd` and `hash_mix` of the
  network namespace, by SipHash-2-4. With another hash each entry stands in the wrong row, so none is put back, and
  `raise-net status` says so before a crash. Shown false by: `tests/rounds/network.sh`, on a server whose machines have
  connections to the outside.
- What `/proc/kcore` shows of the running kernel is what the second Linux finds in `/proc/vmcore` after a crash, at the
  same addresses. So `raise-net status` can try the reader before it is needed. Shown false by: a crash round after a
  `status` without a line, in which `put` says that something cannot be read.
- The packet programs' own maps are read the same way (`raise/net/src/hash.rs`): the kernel's list of maps by number
  (`map_idr`), the rows of a hash map, and the hash that kernel 7.0 works out from a key (`jhash2`). An entry whose hash is
  not that of its key is taken for damaged, so a kernel with another hash gives no connections back and never wrong ones.
- The clock of the dead kernel is taken from its last tick (`timekeeper_data`). The packet programs read it in between, so
  a time up to a minute after that is believed.

The crash and the second Linux:

- Linux puts nothing of its own into an area named by `memmap=`, also not itself at its random place, and finds the same areas again at every start. Shown false by: `tests/qemu/install.sh`.
- In a crash each other processor passes `kdump_nmi_callback`, and the crashing one `kdump_nmi_shootdown_cpus`, before the second Linux starts; ftrace reaches both. Shown false by: `tests/rounds/still.sh`, kinds `whole` and `deaf`.
- A card that has lost its leave to use the bus (bus mastering) writes no more. Shown false by: `tests/rounds/still.sh`, kinds `whole` and `CONTROL-cards`.
- What `/proc/kcore` shows of the place for the second Linux is what will start there. Shown false by: `tests/rounds/still.sh`.
- When two files in `/etc/modprobe.d` set one option of a module, the file with the later name wins, so ours can stand beside virtax's `99-virtax-kvm-amd.conf` without a change to it: `tests/rounds/apic.sh`.
- KVM offers the same processor in both Linuxes when it is loaded with the same settings and the kernel line has the same switches. The first program compares it at each comeback: CPUID, the registers that KVM saves, and their values, the microcode's number among them. Shown false by: `tests/rounds/still.sh`, kinds `switches` and `other`.
- A watchdog that runs is stopped or wound by its own driver when that loads (i6300esb, iTCO_wdt). Shown false by: `tests/rounds/still.sh`, kinds `watchdog` and `CONTROL-watchdog`.
- `memremap_pages()` puts the struct pages of the region where it is told to, inside the region, one after the other. Checked at each load (`virtax_keep_structs_lie` in `virtax/worker/kernel/c/keep.c`); without it the region is not used.
- A page of such a region keeps one reference that is the region's own, and `zone_device_data` and `private` of its struct page are ours to use. Shown false by: `kept::` tests of virtax's module (`virtax/worker/kernel/tests/memory/kept.rs`) and a module that does not unload.
- `/proc/vmcore` has all memory of the dead Linux, and the notes in it (`phys_base`, `init_top_pgt`, `pgtable_l5_enabled`) lead to its page tables, so each of its own addresses can be read. Shown false by: `tests/rounds/still.sh`, kind `old`.
- udev leaves the hardware address of a device alone that a program has set (`addr_assign_type` 3), and gives one that the kernel made up by chance another one (`MACAddressPolicy=persistent` in `99-default.link`). Shown false by: `tests/rounds/asked.sh`.
- Memory of the dead Linux that the second one uses has a name in `/proc/iomem` when it was added to that Linux (`System RAM`), when it is the place for the next second Linux (`Crash kernel`), and when a module asked for it by name, as virtax's does (`virtax ...`). Pages that a module maps without asking have none, so whoever gives such memory away writes `/run/raise/given` first. A reader of the dead Linux' memory looks at both before and after. Shown false by: `tests/rounds/still.sh`, kind `old`, where a module uses that memory in all of these ways.
- The registers of AMD's IOMMU name everything that it reads or writes by itself: the table of devices, the ring of commands, its logs, and through the table all page tables and tables for interrupts. Shown false by: the kernel's own words in kind `old` of `tests/rounds/still.sh`, which name what it uses again.
- The storage server uses what a crashed Linux kept in `/keep/storage` only when `/run/virtax/storage/raised` names the boot that `/keep/storage/life` names. The first program writes it, with the boot id that the loader put on the kernel line of the second Linux before the crash. Shown false by: `tests/rounds/still.sh`, kinds `old` and `disks`, with a stand-in for that server.
- systemd leaves programs alone that were started before it: it ends none of them before the last step of a shutdown, and one that is in the control group of a service stays there when that service starts, starts again or ends, as long as the service has `KillMode=process`, which virtax's worker has. One that is in no group is taken into `init.scope`. Shown false by: `tests/rounds/still.sh`, kind `monitors`, with two stand-ins for the monitors.
- What systemd has no order to stop at a shutdown stays mounted until the last program has ended, and is unmounted then. `/keep` is such a mount. Shown false by: the same kind, which counts each time that a file there cannot be opened by name.
- The same build of virtax's module, loaded with the same words, finds in the kept memory what a crashed one left there, and says so itself when it does not. It writes over the crash path's room while it loads, so that room is copied before. Shown false by: `tests/rounds/still.sh`, kinds `layout` and `unused`, and every round that goes on, which wants the copy to be of this crash and the room itself to be written over.
- The programs that go on with machines (virtax's monitor, its storage server) open the devices in `raise/image/devices` by name and no others, and no program loads a kernel module for them before the server's own system starts. Shown false by: a test of `raise/first` that compares the list with virtax's source, and each comeback, which does not go on when one is missing (`tests/rounds/still.sh`, kind `device`).
- The server's own drives are mounted by what goes on with the machines and by nothing else: `/next` of the image mounts them at `/real`, before it starts the storage server, whose own store lies there, and `/mount` does only that when no machine goes on. The first program looks whether a system is there. When it is not, it says so on the console and starts the server again. Shown false by: `tests/rounds/still.sh`, kinds `system` and `monitors`, where the own system starts from there, and `whole`, where it is left out.

The models:

- The models take as given (`docs/MODELS.md`): a program that crashed or hangs has no effect outside, except by writes that were already on their way, and these may land at any later time. Shown false by: a round that freezes a worker with writes queued, takes its machine over and wakes it, when one of those writes changes the disk or reaches the outside. This round is not written yet.
- The models take as given: writes of one writer into one lane over one connection land in the order in which they were sent, and a new connection writes into a new lane. Shown false by: the card contract with a write held back across a reconnect. Not written yet.
- The models take as given: a memory that lost its power is known as lost to every reader. A read of it fails, it is never read as empty. Shown false by: a read with the old generation of a region that gives bytes. Not written yet.
- The models take as given: the receiver keeps its floor, and its record of the places of the queue that it passed on, for as long as the machine lives. Shown false by: a round that restarts the host of the receivers and then gets a lower owner number, or a place for the second time, through. Not written yet.
- The models take as given: the second Linux of a server runs only when the first one is dead. Both never run at once. Shown false by: a step of the first Linux after the second one started.
- The models take as given: a writer never uses an owner number twice, also not after it was installed anew. Shown false by: two claims of one server with the same number in the lanes.
- The models take as given: the crash instant holds the disk rows up to that instant, so a copy that starts from it has its disk. Shown false by: a round with a disk write that ends without any output, then a panic, whose machine comes back without that row. Not written yet.
- The models take as given: a held answer carries the owner number under which it was made, in every save and in the crash instant. Shown false by: a save whose held answers show no such number.
- The models take as given, for the control log: the disk of a server holds every entry that the server counted in its own memory. Shown false by: a control server stopped right after it counted an entry, whose disk lacks that entry. Not written yet.
- The models take as given: while no owner is attached, the node where the callers come in answers a packet for the machine with a reset or with nothing, and a rule on that node can drop every such reset. Shown false by: a round that counts resets at the caller during a take-over with the rule on, and finds one.
