# Limits

In work. What this does not do, and what it costs.

- A continuous guest without a crash is a control only. The witness checks an honest guest from outside. A party that controls the guest or can rewrite all caller files is outside this test.
- The Linux test harness needs private storage with user extended attributes, process file descriptors and permission to create a network namespace. Setup allows 600 seconds, a whole crash round 300 and shutdown 30. A request that is on its way when the server dies gets 120 seconds. It is given up earlier only for a reset of the connection or for a second look, over a new connection, that shows a new start of the guest. An unverified resource stays in the journal. <!-- not a result: configured deadlines -->
- When the server is proven back and a request got no answer for the whole 120 seconds, the round is a FAIL: guest_silent if a new connection finds nothing either, connection_silent if it finds the same guest. A server that does not come back leaves the round INCOMPLETE. <!-- not a result: configured deadline -->
- A crash counts only if a request of the caller was sent after the order to crash and before the crash was seen. Else it met a silent connection and the round is INCOMPLETE.
- When a crash round passes, and what each file and field of a round means, is in tests/rounds/README.md. The files have schema 4. Older rounds are INCOMPLETE for the judges.
- The caller chooses a word before a round. The guest keeps only a hash of it, in a variable of its shell that no other program gets. A new guest never learns it: each proof uses it without showing it. This shows that a guest lives on, not that the guest is honest.
- A reply of the guest may be 131072 bytes long, and the guest closes a connection on which it heard nothing for 150 seconds. Both have a test just below and just above. The number of processors comes from the guest and has to be the number that the machine was made with. <!-- not a result: configured limits -->
- The console check listens at the host's end of the guest's serial port, through `vx machine console`. What was printed before it listens is lost, so the guest repeats its newest line for 40 seconds. If the caller heard nothing it asks whether the machine is there and listens for one more second, and only then it says FAIL. If it could not listen, the round is INCOMPLETE. <!-- not a result: configured deadlines -->
- virtax keeps no count of the starts of a machine. The guest keeps one on its own disk. A server crash can take that count back on plain virtax, see the next line, so an equal count alone proves nothing. The boot ID and the two secrets in the guest's memory have to be the same too.
- What plain virtax confirms is not yet safe from a crash of its server, and virtax says so: in its page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) a flush waits for the storage server alone, not for the server's own disk and not for the pool, and a server that loses power may lose what it had not pushed yet, up to 2 GiB of each disk. This is how virtax is meant to work, not a defect. So each crash round counts the confirmed numbers and those that are on the disk afterwards, and names the loss beside the restart of the guest. An orderly restart has to keep them all. <!-- not a result: a limit from virtax's page -->
- In the recorded crash rounds of plain virtax none of the 62, 16 and 62 confirmed numbers was on the disk afterwards. Read this beside the length of the rounds: the crash came less than a second after the first number. Linux writes such data out by itself after about 30 seconds, so a longer round should lose only the newest numbers. No longer round is recorded. <!-- not a result: a default of Linux -->
- test_a_real_disk_that_lost_a_confirmed_number mounts a small filesystem of its own. It needs root, or sudo without a password, and fails without.
- Results of earlier versions of the witness are in results/superseded and count for nothing. The caller's relative times come from the raw clock. A failed recovery has no pause duration. New rounds scan the fresh console even after an error and count platform faults as INVALID.
- The seeded rounds cover one isolated QEMU server. A planted panic on plain virtax is a negative control. Cluster and physical recovery need separate evidence.
- Stock tests use a private, disposable bridge. The database guests accept connections without passwords there. Never attach the bridge to a shared network. The long curl session sends Redis PING commands over one TCP connection.
- No run of the stock database clients is recorded in the present form yet, the old ones are under results/superseded. Stock runs record the parent commit and per-file source hashes. The earlier attempt stopped during a PostgreSQL read. The next attempt checks table existence separately. A fresh read cannot restore an earlier connection.
- The caller uses `vx port` and a second TCP connection opened by the guest. `vx host` connections on ports 80, 443 and 53 end in the ingress process and cannot survive its loss.
- A synchronized write and readback test guest disk progress. They do not test a power failure. A fresh boot can read that disk and still fail the memory check.
- Session, base image and allowlist folders must belong to the caller with mode 0700. Each overlay needs the expected SHA-256 of its base, checked again at creation.
- The comparison uses two sets of measurements on the same plain QEMU server. It measures variation on a shared computer. The warm measurements exclude setup. The guest file test times the write and fsync together. Pipeline replies share a send time. The many-client test sends once per socket before reading.

Test servers:

- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them. With them, on QEMU 8.2 and an AMD EPYC 4345P, init ran into faults in 3 of 3 idle test servers within an hour, and two of them panicked. Without them that was so in 0 of 3: `results/idle`. <!-- fact: idle-with-shadow-stacks, idle-without-shadow-stacks -->
- `./try` was run on Ubuntu 24.04, on two computers with AMD processors and on ten virtual ones of GitHub, five of them with Intel processors (`results/ten-github.txt`). On four of those ten, all with AMD processors, the caller's old connection was not reset after the crash: it got no answer any more, for more than three minutes after the server's new Linux had answered a new one. In a later run with the packets recorded, one of ten was like that, and there the cause is seen: Linux had confirmed the caller's last question before it crashed, and what was confirmed is not sent again (`results/silent`). It fits those four too, but their packets were not recorded. Another Linux and the desktop version of Ubuntu are not tried. It can install what is missing only where `apt-get` is.
- What `./try` loads is taken by its hash, wherever it comes from. Ubuntu's disk, its packages and the image for the machine have three addresses each. virtax's own release has one, `storage.googleapis.com`, and so has this repository, `github.com`. When none of the addresses of a file brings it, `./try` ends, names them with what each answered, and goes on from there at the next start. What this computer itself lacks comes from wherever its own `apt-get` takes it.
- On a public computer a test server once stopped answering about 20 seconds after the caller had connected, before any crash was asked for. ./try said so and did not count the round. It was seen once in about 14 public rounds, and in none of the ten recorded ones. Why is not known. <!-- not a result: seen once, the cause was not recorded -->
- `./try` takes addresses that this computer does not have and has no way to. It does not see a network that is behind a way wider than a /8, which it takes for the way to the internet.
- `./try` shows the control so far: what a crash does to a machine on virtax without our parts. It looks at three things: one open connection, which start of the machine answers (its boot ID), and one value that is only in its memory. It does not read the rest of that memory.
- The memory and the disk that `./try` asks for are estimates. What a run really takes at its highest was not measured.
- An answer of a strict machine that the receiver cannot tell apart from another (UDP, ping) can arrive twice after a take-over. After two take-overs in a row it can also be dropped without having left. So far this is a rule of the model (`docs/MODELS.md`, `AtMostTwice`), no round has tried it.
- An answer of a strict machine leaves after its save was read back in two of three memories. The memories are counted when they are read. If two of them are lost after that, the save lies in one. Then no copy can take the machine, so nothing goes back behind that save, but the machine stands still.
- The models (`docs/MODELS.md`) search small bounds, and each rule sees only what it is written for. What a rule would not see:
  - `OneOwner`: a second copy that has put the disk to its state and has not started yet, and a copy that runs under a number below the floor. Neither counts as an owner, because the receiver refuses what they send.
  - `SafeAnswer`: an answer with other bytes under the same owner number. The model knows an answer by its place and by the number under which it was made.
  - `Once`: an answer that never leaves.
  - `AtMostTwice`: a third copy that the network makes.
  - `NoLateEffect`: an effect under the number of the floor that belongs to a take-over that fails later, such as a disk put to a state before the acceptance vote is refused.
  - `Whole`: a start whose memory, processors and disk are the same wrong instant. A keep machine is not checked for it.
  - `Kept`: two states of one owner number with the same length and other content.

Network after a crash:

- The network of three kinds of servers is put back: one that runs all of virtax by itself, a worker of a cluster, and an
  ingress node of a cluster. `raise-net take` refuses a machine in a connected network, a server in a fabric, a way to the
  outside that is not a card itself (a bond, a bridge or a VLAN), and a server that chooses its routes by rules of its own
  (`ip rule`), as many VPN programs make them.
- A worker of a cluster has no list of the public ports. When it comes back, a caller's connection is taken for right if its
  machine is on this server and it came in by an ingress node of the cluster. On the other two kinds it also has to have
  come in by a public port that leads to that machine and port.
- A machine that moved to another worker still sends the connections it opened before over the card of the first one. When
  the first one crashes and the machine has been taken away since, those connections are lost.
- Connections through `vx host` (ports 80, 443 and 53) end in a program of the dead Linux and are lost. The caller has to
  connect again.
- IPv6 addresses of the card come back with the server's own network service, not before. virtax' packets are IPv4 alone.
- Until the network is back the server sends no reset and no "unreachable" for ports that can be a machine's. If putting it
  back fails, this stays so. It also stays so for a public port that had to wait for virtax, when it is given back later
  and leads nowhere: its callers hear nothing until the server starts anew. On an ingress node of a cluster with a damaged
  table of public ports that is every TCP port from 1024 on that no program has.
- Of the connections that machines opened to the outside only TCP and UDP over IPv4 are put back. The answers to a ping
  that a machine sent before the crash are lost, those to its next one are not. A put-back connection is not ended when
  the server's own address changes later, as the kernel does for others.
- Where the dead kernel's table of connections is damaged, the connections behind that place in the same row are lost and
  counted (`broken` in the answer of `raise-net put`). An entry is left out and counted too (`unfit`) unless both its
  directions stand in the row to which the kernel's own hash leads for their addresses and ports, its answers go to an
  address of the outside card and a port that virtax takes for machines, and no other entry has the same. A connection
  that was being made in the very moment of the crash can be in the table with one direction only and is left out as well.
  Damage in the rest of an entry (its state, its time) is not seen. If the table cannot be read at all, because the server
  encrypts its memory, does not tell its kernel's addresses or was changing the table's size, the machines go on without
  those connections.
- In virtax' own tables of connections nothing says a second time from which public address and port a caller is answered.
  If exactly that is damaged, and what stands there then leads to the same port of the same machine, the caller gets
  answers from an address that he did not ask, and this connection ends. It does not reach another machine or caller. On a
  worker of a cluster that answers by itself, any port of its public addresses is taken for right.
- The kernel's table says which address opened a connection, not which machine. virtax leaves such an entry there when a
  machine goes away, so another machine that gets the address soon after can receive packets of the old one's connection.
  That is so with and without a crash.
- What changed after the last list of the network is not there after a crash until virtax itself writes it again: a new
  machine or public port, and one that leads elsewhere now. Two numbers belong together here. In the running server a new
  one was in the list 220 ms after `vx` was done at the latest (`tests/rounds/follow.sh` with 20 ports and 5 nets on a
  test server; a little later in one of the rounds before, `results/net`). If the server crashes before that, callers of
  such a port hear nothing, and are not refused, for at most 23.24 s longer than those of a port in the list (`tests/rounds/late.sh`,
  three rounds on a test server that had much other work). While something is missing in the list, `raise-net status` says `NOT PROTECTED` with its name. It looks
  twice and tells what is missing both times.
- The same wait comes for every machine and public port whose entry in the dead Linux' memory is damaged, and for all of
  them if that memory cannot be read at all. `raise-net put` says so with the machine's address or the port.
- If `raise-net put` ends before it has given the network cards their names back, for example because its list cannot be
  read, the machines go on, but virtax and SSH come back up to two minutes later: the server's own system waits that long
  for a card under a name that is not there any more.
- While the second Linux asks its cards' neighbours for their hardware addresses, 1 MiB of packets waits for each address, counted with what Linux needs for each packet itself: 455 packets of 1,400 bytes, or 1,092 small ones (`results/net/neighbours`). All machines share that room for their router. When it is full, the oldest packet is lost, and its connection sends it again later. A machine that sends to many addresses that do not answer can fill this room for each of them, and has each asked for 20 times a second for up to 5 s. All this ends when `raise-net follow` starts in the server's own system. If that never starts, the cards go on so until the server's next ordinary restart: a router that does not answer for 150 ms is then asked for anew, and the packets wait for it. <!-- not a result: a setting of raise-net -->
- A server whose processors are all busy comes back slower. With 40 programs that did nothing but count beside a virtual server, on the processors that it uses itself, a caller heard nothing for 13.581 s at the shortest and for 18.236 s at the longest, in three rounds. Every connection from before went on. <!-- fact: network-busy-silence-shortest, network-busy-silence -->
- After a long silence one connection of many can stand still for up to two more minutes, although the machine runs and new connections to it work at once. TCP says a lost piece again after pauses that double each time, and what came behind that piece waits for it. It is the sender's Linux that waits, so this server cannot shorten it. Such a connection was seen once, and it had everything in the end (`results/net/neighbours/busy-switch-1`). <!-- not a result: how Linux does TCP -->
- If `put` is told which machines go on, one that is not in the list is not among them and loses its connections: another
  machine could have its address by the time that somebody answers in them.
- If a row of virtax' table of servers cannot be read, a server that was added after the last list is missing in it, and
  machines may open connections to that one until virtax writes the table.
- A setting of the kernel or of virtax that was changed less than 5 s before the crash comes back as it was before. <!-- not a result: how often it is read -->
- To keep the list takes 0.94 % of one processor while nothing changes.
- Where virtax' maps are full, virtax itself drops the connections that were silent for the longest time, with or without
  a crash. If the second Linux runs a virtax whose maps are smaller, those that have no place are left out and counted
  (`no_room`), and which ones they are is chance.
- virtax' packet programs have tables of 537 MB together on a server that is worker and ingress node, and the second
  Linux needs them as well. 1 GiB was enough for `raise-net put` with nothing else in it (`results/net/network-small`). <!-- not a result: a setting of the test -->
  They are that large however few machines there are, because
  the kernel takes the memory of such a table when it is made, for as many entries as it may ever have: 1,048,576 for the
  connections of nodes (92 MB), and 262,144 each for the nets (25 MB), for three kinds of connections (23 MB each) and for
  when a machine was last heard (21 MB). The worker has these and the ingress node has them once more, because each has a
  network of its own; the ingress node also has a fourth kind of connections (23 MB). The other 55
  tables are smaller (`results/net/tables`). Smaller ones would not do in place of all these: when virtax starts, it takes over only tables of its own size, and makes the others anew without what was in them.
- The programs, modules and settings in the image are those of the moment when it was made. After an update of virtax, of
  the kernel or of the server's cards the image has to be made again.
- The dead Linux' memory has to be read before the second one takes any of it for itself. After that `raise-net put` still
  makes the network, but without the connections.

The crash and the second Linux:

- The kept areas and the place of the second Linux are taken from the server for good: nothing else can use that memory. `/keep` is memory too, so it is empty after lost power and is then made again.
- A kept disk that a crash has damaged beyond a simple repair is never made anew by itself, because it may hold the only copy of machines. The server starts, but it is not protected until a person has repaired the disk or thrown it away (`raise/install/keep.sh new`).
- One processor that does not answer the stop within the crash path, and no machine of that server goes on.
- Only cards on the PCI bus are looked at. A card that is passed on to a program (vfio), one that lets other computers write into memory (RDMA), and one whose driver is not on our list make a server not protected.
- With an IOMMU the second Linux goes on with the tables and buffers of the first one, which lie in the first one's memory. Nothing here gives that memory to anybody. Whoever does it later has to leave them out, or a card writes where somebody else is now: `raise old` names them all in the second Linux and takes the bus from each card that has no driver there. It reads the tables of AMD's IOMMU only, and only its older kind of page tables; on any other server with an IOMMU it says that nothing may be given away. The tables for interrupts were never there in a round, because QEMU's IOMMU has none that Linux uses: only a test with made-up tables covers them. The record of each comeback says per card whether such tables held it (`held`) or it could write anywhere (`free`). The rounds with an IOMMU (`IOMMU=amd-iommu tests/rounds/still.sh`) ran with the one that QEMU imitates, not with a real one.
- The dead Linux' memory is read only until the second one uses any of it, also when that is a piece that was not to be read. Of the five ways to use that memory, four are seen by their name in `/proc/iomem`. The fifth, a module that maps pages without asking for them, has no name there and needs the mark `/run/raise/given`, which has to be written before the first byte is used.
- The second Linux has to be the same build of the kernel as the first.
- A machine is not protected on a server whose processors run the interrupt controllers of the machines themselves (`avic=1` of kvm_amd, `enable_apicv=1` of kvm_intel). virtax's installer switches that on. `raise/install/apic.sh check` says so with the reason, `apic.sh off` switches it off from the next load of KVM on, and virtax's installer then warns at each of its runs that it stayed off.
- No crash dump is saved any more: only one second Linux can be loaded, and a dump tool (kdump-tools, kdump) would load its own or restart the server after ours. `raise/install/dumps.sh off` switches these tools off.
- A server with Secure Boot or a locked kernel is refused.
- A watchdog of a kind that is not on our list, and any that `ipmi_watchdog` drives, makes a server not protected while it runs. For `hpwdt` and `sp5100_tco` we only read their source, there was no such hardware to try. One that the firmware started and that shows as inactive in `/sys/class/watchdog` is not seen.
- The security processor of AMD (encrypted machines, `sev`) is not started in the second Linux. A server where `kvm_amd` has `sev=Y` is not protected until the module is loaded with `sev=0`.
- Zeros written over a page of a shared layer take a page of memory; without a kept region they take none.
- The image of the second Linux holds virtax's module, and it has to be the very build that runs. After an update of the module the server is not protected until the image is made again and loaded; `raise arm` says so.
- When no machine goes on, the reason is left for the server's own system in `/var/lib/virtax/raised/last.json` (`boot`, the Linux that died, `utc`, `why`), but only when all processors of the dead Linux stopped and no card of its can write any more. A processor that does not answer is therefore named on the console and in `/keep` only, and `/keep` may be gone after a restart. The restart waits 10 s at most for the drive. The file is about the last restart only when its `boot` is the one that ran before.
