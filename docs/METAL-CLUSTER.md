# Three rented servers crash at once: the hour

[CLUSTER-TEST.md](CLUSTER-TEST.md) crashes three virtual servers. This page is for the same test on real ones: what to rent, what is another there, and each step in its order. No run of three was made. A smaller one, with two rented servers of one cluster, was played on 28 December 2026 and did not pass ([the run](../results/rented-cluster/README.md)). So there is no result on this page.

## What to rent

Four servers in one place, on one network of their own: <!-- not a result: what to rent -->

| Server | Its part | It needs |
| --- | --- | --- |
| 1 | control node 1 and the ingress | an AMD processor, 16 GiB of memory <!-- not a result: what is asked for --> |
| 2 and 3 | a control node and a worker with four machines each | an AMD processor with KVM, 32 GiB of memory <!-- not a result: what is asked for --> |
| 4 | the shared pool, `vx`, the callers, and it hears what the others say on their consoles. It never crashes | 20 GiB free on its drive <!-- not a result: what the script asks for --> |

All with Ubuntu and the kernel that `raise/state/src/kernels.rs` knows, without Secure Boot, and with a login as root by a key.

Ask the provider before the hour begins:

- May a server use a second address on the private network? virtax wants one address for a control node and one for the worker, and here both are on one server. Many private networks let only the address through that the provider gave out. The servers can answer this by themselves, before anything is installed: `tests/metal/pair.py` gives a pair of them second addresses for a few minutes, asks from each address to each one of the other server, with small packets, full ones and those of virtax's tunnel, and takes it all back.
- How many bytes does a packet have at most on the private network? virtax gives a machine 1,450 and needs 50 more on the way between two servers. <!-- not a result: constants of virtax --> With less than 1,500 Linux sends such a packet in two parts, and the network has to let parts through. `pair.py` asks that too.
- Is there a console of the serial port, or a screen in the browser? It is the way in when the network is gone.
- Is there a button that restarts a server that hangs, and how long does it take?

## What is another there

| | Virtual servers | Rented servers | What the scripts do about it |
| --- | --- | --- | --- |
| Console | a file that the test computer writes | nothing keeps it | server 4 hears it: `tests/metal/hear.py` for the provider's serial console, or `tests/metal/listen.py` for one over the network card (`speak.sh` on the others) |
| Three crashes at once | one program on the computer under them | three logins | each server is made ready by itself, then all wait until the last one is ready, and only then each gets the order (`AYW_TOGETHER` in `tests/metal/server.sh`). The judge still wants the last panic within one second <!-- not a result: how the scripts do it --> |
| Who sees a server come back | the computer under it counts resets | nothing does | another start of Linux that can be logged in to, or the first line of the second Linux on the console |
| A server that hangs | is switched off by the test | stands there | the chipset's own watchdog runs from before each crash and each restart, and starts the server anew after 10 or 15 minutes. <!-- not a result: settings of the scripts --> After that only the provider's button is left |
| A normal start | seconds | minutes, and another time on each | the rule that servers with the same kind of comeback are back within one second of each other holds for the second Linux only |
| Between two rounds | the servers are stopped and started | cannot be switched off | all three restart in order, at the same time <!-- not a result: how the scripts do it --> |
| Second address | made with the server | comes beside what the provider wrote for the card | a file for `systemd-networkd` next to the provider's own. A server that is not in its hands is refused |
| The way back to the callers | in one network with the test | many providers let in nothing but logins | each machine opens a connection to its caller on server 4. That comes from the server that the machine is on. Before anything is installed, servers 2 and 3 knock there once, and a closed door is named with the address that has to be let in |
| The pool | a drive of its own | one file on the drive of server 4 | `tests/metal/cluster.sh` makes it, and refuses with less than 20 GiB free <!-- not a result: what the script asks for --> |
| The firmware's store for crashes | none | a crash can fill it, and then the server does not start | `efi_pstore` is taken out and blocked before anything is crashed |
| The internet | no way in | everybody can knock | a public port of virtax lets only the caller in (`vx port ... --from`) |

## With a firewall on the servers

virtax takes the packets for its public ports from the card before Linux' firewall sees them. All else goes through it. With ufw on, each server needs its login and what `tests/metal/ufw.sh <server> <card>` prints. No line is for the card to the internet. Each line was taken away once on a virtual cluster that ran, the connections that ufw knew were forgotten, and it was asked again what still went. <!-- not a result: how it was tried, on virtual servers -->

| On server | Line | What was seen to stop without it |
| --- | --- | --- |
| 1 | `ufw allow in on <card>` | no caller reached a machine, and control node 1 gave no answer to server 4 |
| 2 and 3 | `ufw allow in on <card>` | a machine on that server was reached by its caller no more, nor by the machine on the other server, and `vx` could run nothing in it. The control node there gave no answer to server 4. On the server whose control node led the others, the other worker and the ingress were also called dead |
| 2 and 3 | `ufw route allow from 10.64.0.0/10` | the machines of that server could open no connection to their caller. All else went on |
| 4 | `ufw allow in on <card>` | no machine could open a connection to its caller, and `cluster.sh` refuses to install anything. A worker that was started again reached the pool no more, was not alive to the others, and no machine could be made there until the line was back |

What the machines wrote still reached the pool on server 4 without its line, over the connections that were there before. ufw has the same lines in the second Linux, and there they were enough too: in the practice below all machines went on and full packets arrived. <!-- not a result: a practice, on virtual servers, that counts for no number --> virtax itself names two more lines for servers 2 and 3, `ufw route allow in on virtax-net-tun` and `ufw route allow to 10.64.0.0/10`: nothing was seen to stop without them. And machines find no names until `ufw allow in on virtax-net0` is there too. The machines of these rounds ask for none.

## The hour

On server 4, as root, in a `git clone` of this repository without a change: the judges count no round of other files. `$AYW_STATE` is a new folder that only root may read.

1. **Ways in.** Make the folders `$AYW_STATE/metal-60` to `metal-63`, one for a server, with `ssh.conf`, `known_hosts` and `lock` (the head of `tests/metal/server.sh` says what is in them), and the file `cluster.txt` with the addresses (the head of `tests/metal/cluster.sh`). Try each: `tests/metal/server.sh show 60`. Where ufw is on, `tests/metal/ufw.sh <server> <card>` prints what it has to let in, and with `back` at the end how that is taken away again.
2. **Ears.** Start what hears the console of servers 1 to 3, one program each. It writes to `$AYW_STATE/metal-<n>/console.txt`.
3. **One crash of a bare server.** Before virtax is there: `tests/metal/server.sh crash 61 --restart 2`, then `tests/metal/server.sh wait 61`. This shows that the ear hears a dying server, that the watchdog runs, and that the server comes back at all. Do it for all three.
4. **Everything else is one order.** It makes the pool, installs virtax, puts the second Linux on all three, plays one whole round, and looks at the end whether ufw lets in what it should and nothing else, and whether a full packet of a machine arrives on the other server:

   ```bash
   AYW_RIG=metal THEN=$PWD/tests/metal/after.sh tests/rounds/three.sh ours /root/runs/1 /root/release/unpacked
   ```

5. **More rounds.** The same order with a new folder. Before the next one begins the servers restart in the usual way.
6. **The control.** Plain virtax on the same servers needs an `$AYW_STATE` of its own and servers without a second Linux (`tests/metal/raise.sh remove`, or installed anew by the provider).
7. **Before the servers are given back:** the folders of the runs, packed, with `tests/metal/clean.py check` run over them. Then `tests/metal/after.sh back` takes the lines of ufw away and looks whether only the login is left. No address and no key of a rented server may get into this repository: `clean.py` looks for addresses when I call it, and a job on GitHub looks for keys.

## Tried without them

`tests/metal/practice.sh <new folder> [our release]` does steps 1, 2, 4 and 5 on four virtual servers, with two rounds. <!-- not a result: what the script does --> The order runs on server 4 itself, which reaches all servers, also itself, by a login and by a file with their console. They are made as rented ones often are: `/boot` on a RAID1, cards that carry 1,450 bytes at once, and ufw with the lines above. <!-- not a result: how the servers are made --> After each round `tests/metal/after.sh` looks whether ufw has these lines and lets in nothing else, also in the second Linux, and `tests/rounds/across.py` sends full packets from a machine on server 2 to one on server 3 and back. After the last round it shows that both are seen when they fail: it drops the parts of packets on server 3, and then takes the line of server 4 away. With `CRASH=no` no server crashes, and only these questions are asked. <!-- not a result: what the script does -->

Two things in it are played: the watchdog, which virtual servers do not have, and the ear, which reads the file that the virtual server's console is written to. It cannot show how long the firmware of a real server takes, what the provider's console and private network do, how a real network card and a real drive take a crash, or a machine that is not nested in another virtual server. A round of it does not count for any number.
