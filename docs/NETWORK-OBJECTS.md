# Every network object of a virtax server

What the worker and the ingress node of a one-server installation make on the host, what of it only the running Linux
holds, and who puts it back in the second Linux. A crash takes all of it: a second Linux starts with none of these.

Read from the source (paths below `virtax/`) and from a running installation of virtax 0.1.18 on Linux 7.0.0-56, with
`tests/rounds/objects.py take` before the installation, after it, and with one machine that had a public port and a
connection of its own to the outside. After a comeback, `objects.py compare` between "before the crash" and "after the
comeback" is the check that nothing of this list is missing.

One program puts all of it back: `raise-net put <file>`. It ends with 0, or with 1 and one line that begins with the step
that failed. `raise/net/image.sh` gathers what it needs in the small root of the second Linux. The file is the list of the
network, which `raise-net follow <file>` keeps up to date while the server is well (`raise/net/raise-net.service`):

- It writes the list again when the kernel tells of a change of a device, an address, a route or a rule, when virtax' tables
  are not what they were (looked at every 200 ms), and when a setting has changed (every 5 s). <!-- not a result: intervals set in raise/net/src/follow.rs -->
  The position of a net in the cluster's state alone is no change: each thing that the cluster agrees on gives all nets a
  later one, several times a second under load. So the list can have an earlier one than the table, and that is harmless (see
  below, where the two are compared after a crash). One that went back is a change. `raise-net status` compares in the same way.
  On a slow server it looks less often, so that it takes about a fiftieth of one processor. The pause is never longer than 10 s, so it is more where one look and one list cost more than 0.2 s. <!-- not a result: limits set in raise/net/src/follow.rs -->
- Each time that it found the list right or wrote a new one, it leaves the time from before it looked in `/run/raise/followed`,
  in milliseconds since this Linux started, and at most once in 5 s. <!-- not a result: an interval set in raise/net/src/follow.rs --> That says that the list is up to date, and not that a second
  Linux could read this server's memory. Only the program that follows `/keep/raise/net.json` leaves it. It takes the sign away
  when it begins and when it cannot make the list right.
- The list is exchanged whole, so a crash finds the old one or the new one. In it are the boot id of its start and its
  number in that start. `put` refuses the list of another start than the one that crashed. Which one that was is read in the
  dead Linux' memory, or else in `RAISE_BOOT`, which `raise-first` sets. Where neither says it, the list is refused too.
- `put` runs once in a Linux that has just started. Where a folder of virtax' pins is there already, it changes nothing and
  ends with 1: that network is newer than the list. From before its first change until it is done there is the file
  `/run/raise/net-begun`. A second `put` that finds it changes nothing and ends with 1, whether the other one still runs or
  broke off half way: only a new start of the server makes such a network whole (`results/net/ended-tap`). A `put` that was refused before it changed
  anything takes the file away again.
- Who gets a packet is put back only where two say the same: the list, and virtax' tables as they stand in the dead Linux'
  memory (nets, taps, public ports, nodes, services). The list can be a moment too old, and the memory of a Linux that
  crashed can be damaged. A key that only one of them has, that they have with different values, or whose row cannot be
  read is not put back: it waits until virtax itself writes it from the state of its cluster. A key that was gone by then
  stays gone, and a machine that had no tap any more gets none. A machine gets its tap only if it had one alone and its
  net pointed at that tap. The one exception is `VIRTAX_NODES`, which only forbids: there one that says so is enough. Of a
  net, both may have a different position in the cluster's state, and the earlier one is written. Only virtax' worker and ingress programs
  and my `raise-net` read it, and only to compare: virtax' programs write over an entry from the same position on (`replaces` in
  `virtax/worker/network/src/entries.rs`). So an earlier one keeps nothing from being written, and a later one could. The programs in the
  kernel that send a packet on read the network, the kind and the place of a net, and never its position.
- What waits is counted (`keys` in the answer: `same`, `gone`, `different`, `unread`) and named, one line `LEFT OUT` for
  each public port and each machine. A caller of a port that waits hears nothing, neither an answer nor a reset: the rules
  for that are in the nft table `ip raise-net`, on the host and in the ingress node's namespace, and stay until this Linux
  ends. Once virtax has written the port, its packets do not come there any more.
- The connections are in the dead Linux' memory alone, so for them the list is not asked. Each is checked against the
  machines and ports of both, and those of a machine or a port that waits are put back with it: they go on when virtax has
  written where their packets go.
- `raise-net status <file>` prints one line `NOT PROTECTED: <reason>` for each machine and public port that is not in the
  list, for any other change that is missing, and when no program follows. It also reads this Linux' own memory
  (`/proc/kcore`) in the very way in which `put` reads the dead one's, and compares what it finds with what virtax' maps
  and the kernel's clock say themselves. If that fails or differs, it says `NOT PROTECTED` with the reason: after a crash
  every public port and every machine would have to wait for virtax. It ends with 1 then, and with 0 without a line
  when everything is in the list. Only root can read the list and the file beside it, because it says where things lie in
  the kernel's memory; anybody else who asks gets `NOT PROTECTED` with that reason. That a program follows is told by its
  lock for writing on the file beside the list, and no other lock counts. `raise-net take <file>` writes the list once, for
  a server where the unit does not run. `raise-net take <file> after-put` does so right after a comeback, and only when
  the cards and virtax's settings are those of the list in the file. A line `NOTE: <words>` names a node that is on a bond, a bridge or a VLAN: after a
  crash nothing of the network is put back there, and it is back when the server's own system has made that device and virtax
  has opened its network by itself. That was seen with a VLAN; for a bond and a bridge it is read in the code. The line does
  not make `status` end with 1. `raise-net notes <file>` prints these lines alone, and `raise status` shows them.
- `raise-net put <file> <tap>...` puts connections back only for the machines of this server with these taps: those that
  were kept and are about to go on. All machines keep their nets and public ports. Without a tap everyone's connections
  come back. `--none` in place of the taps says that no machine of this server goes on. The machines behind an ingress node
  of a cluster are on other servers, which did not crash: their connections come back with every one of these words.
  So do those of a machine that moved to another server before the crash: virtax still sends what the machine opened here
  out through this server (`VIRTAX_LEFT` there, the kernel's translation here), also when none of its machines goes on.
  Played on virtual servers, with only the outside sending: each byte came in 3 of 3 crashes, and with virtax v0.1.19 alone, whose new Linux ends them with a reset, in 0 of 3 ([the rounds](../results/away-crash/README.md)). <!-- fact: away-crash-ours-59704e324-went-on, away-crash-plain-0.1.19-went-on -->
  An ordinary restart is another matter, with my build as with virtax alone up to v0.1.21: nothing puts them back then until the machine
  itself sends again, and before that this server can end them with a reset
  ([issue 2172](https://github.com/boxd-sh/virtax/issues/2172)).
- `raise-net end <file> <tap>...` is for a machine that was to go on and then did not. It takes its connections and its net
  away again, out of the tables of the Linux that runs now: the dead Linux' memory may be other machines' by then. Whoever
  the machine had connected to outside gets a reset for the next packet and does not wait. A caller of a public port hears
  nothing: virtax' program for the outside drops what is for a machine without a net, as it does for one that is stopped.
  `end` changes nothing and ends with 1 when virtax itself runs here, because it can have given the address to another
  machine by then. It asks for the lock on the pin folders that virtax' own programs keep each other out with. A tap that
  does not have the machine's address in this Linux is refused too; the others are ended, and `end` ends with 1.
- What did not come back is said in one line for each machine: `LEFT OUT: machine <address> (<tap>): <n> entries of its
  connections did not come back: <reason>`. `put` and `end` print it, the unit writes it into the server's log when it
  starts, and `raise-net status` prints it until the server starts anew. It does not make `status` end with 1: it is about
  the crash that was, not about the next one.

A server of a cluster has one half of this list. `raise-net take` prints which kind it sees, by the pins that are there:

| `server` | Its network | In the list | Not in it |
|---|---|---|---|
| `by itself` | worker in `/sys/fs/bpf/virtax-net`, ingress node in `/sys/fs/bpf/virtax-ingress` | `alone` (part 2), `worker`, `ingress` | |
| `worker of a cluster` | in `/sys/fs/bpf/virtax-net`, without `VIRTAX_PUBLIC` | `worker`, `taps`, `connections` | `alone` and `ingress` are null |
| `ingress node of a cluster` | in `/sys/fs/bpf/virtax-net`, with `VIRTAX_PUBLIC`; its edge is the server's own card | `ingress` | `alone`, `worker` and `connections` are null, `taps` is empty |

Part 2 then does not exist, and part 4 is in the host's own namespace. The nets and the nodes of the whole cluster are in
the tables of each server, so every one of them has a route over `virtax-net0` for each machine, wherever it runs. <!-- not a result: what virtax itself does -->

"Settings" means that the object follows from files that outlive the crash. "Crash" means that its content is lost with the
Linux and has to come from the kept memory.

## 1. What has to be there before a packet moves

| Object | Made by | Content from | Put back by |
|---|---|---|---|
| Modules geneve, dummy, veth, vhost_net, tun, nf_tables, nft_masq, nft_chain_nat, nf_conntrack, nf_conntrack_netlink | the kernel, when asked for | nothing | `put` loads those that `image.sh` listed; vhost_net is for the machines and comes with `raise/image` |
| The cards' drivers and their firmware | udev | nothing | the same way |
| `/sys/fs/bpf` | systemd | nothing | `put` mounts it |
| The host's settings for networks: `net.core.default_qdisc`, `net.ipv4.conf` of all, default, lo and the cards, `net.netfilter` | sysctl.d, udev, systemd-networkd | what they were | `put`, before it makes a device |
| Three of the host's settings for the neighbours of each card, `net.ipv4.neigh.<card>`: `retrans_time_ms`, `mcast_solicit`, `unres_qlen_bytes` | sysctl.d | what they were. `put` gives them other values for the time until then, see "Hardware addresses of the neighbours" | `raise-net follow`, when it starts in the server's own system |
| The card's name | udev | the name before | `put` names it, by its hardware address, and waits up to 10 s for the driver to find it <!-- not a result: a limit set in raise/net/src/ground.rs --> |
| The card's addresses, routes, up | systemd-networkd | what they were | `put`, as they were when `take` ran; the card goes up last |
| `net.ipv4.ip_forward=1` on the host | `ingress/bin/src/single_node.rs:353`, or the installer's file on a server of a cluster | settings | `put`, before the other settings, because the kernel changes some of them with it |
| `ip_local_reserved_ports` = the range's ports | `single_node.rs:369` | settings | `single-node up` |

Nothing under `/etc` turns forwarding on in this installation, only `single-node up` does, at every start. The installer has
a file for it, `/etc/sysctl.d/60-virtax-forward.conf`, but writes it only when it finds forwarding off
(`installer/node/install-node.sh:2202-2212`). On one server `single-node up` ran before that look and had turned it on.
`60-virtax-endpoint.conf` (line 2127) is only written with a fabric.

## 2. Between the host and the ingress node: `virtax-ingress single-node up`

All of it follows from `/etc/virtax/single-node.env`. A second run keeps what is there.

| Object | Made by |
|---|---|
| Namespace `vx-ingress` (`/run/netns/vx-ingress`) | `single_node.rs:293` |
| Pair `vx-ing` (host) and `vx-ing0` (namespace, hardware address `02:76:78:69:6e:67`) | `single_node.rs:297`, `:21` |
| The hardware address of `vx-ing`. The kernel makes one up, and udev gives the device a lasting one as soon as the server's own system runs. The ingress node is not told: it would send to the one from before, until something from the host's side asks for it. So `put` gives the device the address that it had before the crash, right after the pair is made and before a packet can pass; udev leaves one alone that was set. Of the other devices that are there before udev it changes only `virtax-net-tun`, and no packet carries that address: the inner ones are made from the IP addresses | the kernel, then udev |
| On `vx-ing`: the worker's and the control's address; on `vx-ing0`: the ingress node's; on the namespace's `lo`: the public address /32; its default route over the worker | `single_node.rs:301-335` |
| In the namespace `arp_announce=2` and `ip_forward=1` | `single_node.rs:345-350` |
| nft table `ip virtax-single-node`: masquerade of the ingress node's own connections | `single_node.rs:374` |
| Programs `to_the_ingress` (card, incoming) and `from_the_ingress` (`vx-ing`, incoming), pinned in `/sys/fs/bpf/virtax-single-node` | `worker/network/src/single_node.rs:114` |
| Map `VIRTAX_SINGLE_NODE_CONFIG`: public address, **numbers of the card and of `vx-ing`**, spans of ports | `worker/network/src/single_node.rs:114-175` |
| Map `VIRTAX_SINGLE_NODE_PORTS`: the public ports that go to the ingress node | the ingress node, `ingress/bin/src/public.rs:91-120` |

## 3. The worker's network: `Network::open`, pinned in `/sys/fs/bpf/virtax-net`

| Object | Made by | Content from |
|---|---|---|
| Tunnel `virtax-net-tun` (geneve, port 6082, hardware address by lot, `rp_filter=0`) | `worker/network/src/network.rs:30`, `TUNNEL` in `Network::open_checking` | settings |
| `virtax-net0` (dummy, no ARP, hardware address `02:00:` + gateway, the gateway /32) | `network.rs:31`, `:374-378` | settings |
| Programs `from_other_hosts` (tunnel, incoming), `from_this_host` (`virtax-net0`, outgoing) | `Network::open_checking` in `network.rs` | settings |
| 34 pinned maps, and 2 more on a single server | `MAPS` and `SINGLE_NODE_MAPS` in `network.rs` | see part 6 |
| nft table `ip virtax-net`: set `nets`, masquerade of the machines' connections by the **name** of the card | `worker/network/src/outside.rs:13-48` | the rule: settings; the set: the machines |
| Lock (flock) on the pin folder | `hold_the_pins` in `network.rs` | none; the program that comes next takes it |
| Listeners on the gateway, port 53, and on the worker's address, 7402 and 7403 | the worker | settings; back when the worker starts |

With a fabric or a connected network there are also `virtax-net-fab`, `vxn-<number>` and the speaker's two maps. A one-server
installation has none of them; `Network::open` makes them from the same settings.

## 4. The ingress node's network: the same code a second time, in the namespace

`/sys/fs/bpf/virtax-ingress`, opened by `ingress/bin/src/public.rs:312`. The namespace has its **own** `virtax-net-tun`,
its own `virtax-net0` and its own set of maps, with the numbers of the namespace's devices in them. On top of part 3:
programs `back_out` (tunnel, incoming, before `from_other_hosts`) and `at_the_edge` (`vx-ing0`, incoming, pinned under
`edges/`), and the maps `VIRTAX_PUBLIC`, `VIRTAX_ENTERED`, `VIRTAX_FROM_WORKER`, `VIRTAX_SEGMENTS`. A comeback that forgets
this second network loses every connection through a public port: the answers of a machine come back through its tunnel.

## 5. Per machine and net

| Object | Made by | Content from |
|---|---|---|
| Tap `virtax-x` + hash of machine and net (`tap_name` in `worker/bin/src/vmm.rs`): persistent, no packet information, network header, several queues, hardware address of the gateway, mtu 1450, `rp_filter=0`, no IPv6 address | `worker/network/src/network.rs::Network::tap`, `system.rs:74` | the machines |
| Two queues and the offloads of the tap | the monitor, `worker/vmm/src/vm/virtio/tap.rs:67-85`, `:204` | the machine's own agreement with its card; the monitor sets it again |
| Program `at_the_machine` (tap, incoming), pinned as `taps/<tap>` | `Network::tap` and `Program::at_the_tap` in `network.rs` | settings |
| Entry in `VIRTAX_TAPS`: **number of the tap** to address | `Network::enter_tap` in `network.rs` | the machines |
| Entries in `VIRTAX_NETS` and `VIRTAX_EGRESS`; route to the machine's address over `virtax-net0` (protocol 157), on the host and in the namespace | `Network::apply` in `network.rs` | the cluster's state |
| Its address in the nft set `nets` | `outside.rs:36` | the machines |
| Entry in `VIRTAX_PUBLIC` and `VIRTAX_SEGMENTS` of the ingress node for each public port | `Network::apply` in `network.rs` | the cluster's state |

A machine's frames to its gateway do not depend on the hardware address of the tap. The tap carries the program `at_the_machine` at `tc` ingress, set last (`Network::tap` in `network.rs` attaches it before the tap is brought up, and it stays through any later change of the device). Linux runs the `tc` ingress program as a frame comes in, before it reaches `ip_rcv_core`, where the kernel drops a frame whose destination hardware address is not the device's own (`PACKET_OTHERHOST`). The program ends every frame of the machine with one of two answers (`worker/ebpf/src/decision.rs`, `Decision::conclude`): it sends it on to another device (`bpf_redirect`, `bpf_redirect_peer`: the gateway device, a peer, the tunnel) or it drops it (`TC_ACT_SHOT`); it never lets a frame fall through to the host's own stack (no `TC_ACT_OK` in the program). A redirected frame leaves the tap before `ip_rcv_core`, a dropped one is freed, so the kernel's check of the tap's address never acts on it. The tap's own hardware address is therefore not on the path: whatever a race with udev leaves on the tap, the machine's frames still go on. The connections of the age trial all went on with none wrong and none backwards, which is this. It is virtax's own code.

The hardware address of `virtax-net0` is on that path. What a machine sends to its gateway or through it to the outside is handed to this device as if it had come in there (`Decision::Host`, `bpf_redirect` with `BPF_F_INGRESS`), addressed to the gateway. There Linux does compare, and drops it when the device has another address. virtax up to v0.1.21 makes the device and sets its address a moment later. udev also gives a new device an address when it has only the kernel's random one, and when its look falls between the two, it writes its own over the right one. Then no machine of that worker opens a connection to the outside, and nothing says so (`results/net/device-address`, [my report](https://github.com/boxd-sh/virtax/issues/2199)). Here the address is in the message that makes the device (`netlink.rs`, `make`), so udev finds it set and leaves it alone. After a crash this could not happen before either, as long as the network came back early: `put` makes the device when no udev runs yet, and the worker takes the one that is there. When `raise-next` has no network to bring back, or cannot (`raise/next/src/main.rs`), the worker makes the device later and beside udev, as after any start, and there the old order had the same gap.

## 6. What only the dead Linux had

| What | Where | Without it |
|---|---|---|
| Which ingress node a caller's connection came through | worker `VIRTAX_FLOWS` | the machine's answers have no way back until the caller speaks (`worker/ebpf/src/from_other_hosts.rs:109` writes it anew with each packet of the caller) |
| The public address and port that a connection entered by | ingress `VIRTAX_ENTERED` | the machine's answers are dropped until the caller speaks (`ingress/ebpf/src/back.rs:28-30`) |
| Answers that leave straight from the worker | worker `VIRTAX_ANSWERS` | as above, on a fleet |
| Connections that a machine opened | worker `VIRTAX_OPENED`: time of the last packet | they do not go along when the machine moves to another server later; the packet programs only write it |
| Connections of a machine that came from another server, which still leave by that one | `VIRTAX_LEFT`: until when | what the machine sends on them leaves here instead, and the far end refuses it |
| Connections that nodes opened to machines | `VIRTAX_BY_NODES`: state, and for ended ones a time | the node's connection, whose other end is dead as well |
| When a machine was last heard | `VIRTAX_SEEN` | nothing breaks |
| **Address and port translation of connections to the outside** | the kernel's connection table (nf_conntrack) | the far end's data meets no connection, and the host answers with a reset, as after an ordinary restart of virtax alone up to v0.1.21 ([issue 2172](https://github.com/boxd-sh/virtax/issues/2172)) |
| Hardware addresses of the neighbours | the kernel | asked for again, every 50 ms and not every second as Linux does by itself, because a switch often passes nothing in the first moment after a card came up. The packets wait until the answer is there. An address kept from before the crash would send them into the closed switch, and a wrong one to a wrong computer. For this `put` changes three settings of each card: `retrans_time_ms` from 1000 to 50, `mcast_solicit` from 3 to 100 and `unres_qlen_bytes` from 212992 to 1048576. `raise-net follow` sets them back as the first thing when it starts in the server's own system, to what they were before the crash. The 100-round build, `de53afe1b208`, gave back what the new Linux began with (`results/net/settings-back`) <!-- not a result: settings of raise-net and of Linux --> |

Two kinds of values cannot be copied as they are:

- **Times** (`OPENED`, `LEFT`, `SEEN`, `BY_NODES`) count from the start of the Linux that wrote them. The second one starts at
  zero, so an old time lies in its future.
- **Numbers of devices** (`TAPS`, `NETS`, `CONFIG`, `SINGLE_NODE_CONFIG`) are given in the order of making. They are written
  again from the names, never copied.

## 7. Where the source and the running installation differ from what was expected

1. The ingress node has a complete network of its own (part 4), not only its map of entered connections.
2. On one server, answers always go through the ingress node. The worker refuses a one-server network whose answers leave
   straight from it (`AnsweredFromOnASingleNode`), so `VIRTAX_ANSWERS` stays empty there; that way exists only on a fleet.
3. A caller's connection through a public port is not in the kernel's connection table of the host: the packet programs take
   it before. Only what a machine opened itself is.
4. `single-node up`, `Network::open` and the nft tables call the programs `ip`, `sysctl` and `nft`. The small root of the
   second Linux needs all three.

## 8. What the list alone says

What is in the dead Linux' memory cannot be old. `put` reads there every table that says who gets a packet, and the
connections. The rest it takes from the list and compares with nothing. Read from the source, not tried: an old value here
can cost a machine its network, and I know of none that leads a packet to another machine. Which address belongs to which
device is in the tables, and they are compared; the name of that device is the one thing here that a wrong machine could
come from.

| In the list alone | In the dead Linux' memory too? | How old it can be |
|---|---|---|
| Where things lie: the kernel's build, the places of its variables and of virtax' maps | Of no use there: it is the key to that memory | A map that was made anew is not found, and its keys wait for virtax |
| The words for `single-node up`, the card and the ports for machines' own connections | No. They are in files below `/etc/virtax`, on a drive that is not there yet when `put` runs | Up to 5 s after a change of the file, which virtax reads when it starts <!-- not a result: a setting of raise-net --> |
| The name of a tap | Yes, in the kernel's device; not read | Not old where number and address agree: the kernel gives a number to one device only |
| The cards' names, addresses and routes | Yes, in the kernel's devices and its tree of routes; not read | Until the kernel's message is read, some 20 ms, and the list is written <!-- not a result: a setting of raise-net --> |
| The kernel's settings for networks | Yes, each in a place of its own; not read | Up to 5 s <!-- not a result: a setting of raise-net --> |
| How large the table of connections may be | Yes; not read | Up to 5 s <!-- not a result: a setting of raise-net --> |
| The network's own addresses (`VIRTAX_CONFIG`), the blocks that a worker answers for (`VIRTAX_ANSWERED_FROM`) | Yes, in maps like the others; not read | They change only when virtax starts with other words |

So two things have to be written down while the server is well: the key to the memory, and what is in virtax' files. All
else could be read after the crash, with more code that has to be right about the inside of the kernel. It is not done,
because these things change seldom and the last word about a packet is not theirs.
