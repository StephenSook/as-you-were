# Installing it on a server

The installer sets memory aside that a crash of this server's Linux leaves alone, and loads a second Linux that waits in it. After a crash that one starts, finds the machines in the kept memory and lets them go on. virtax has to run on the server before.

What it does was tried on virtual servers (`tests/qemu/install.sh`), and it put the build before the release on our one real server (`results/rented-2/trials.txt`). `docs/LIMITS.md` says what was not.

## How to install

To make a release yourself, call `bash tests/qemu/release.sh <commit> <folder>`. What it needs stands at the top of that file.

Take a release apart and call these in its folder, as root. The sizes are in GiB and fit a server with 64 GiB. What fits yours: "The two sizes" below. <!-- not a result: an example of sizes -->

1. `bash raise/install/preflight.sh --region 32 --keep 8 --programs raise/bin` says for each need whether this server has it. It changes nothing.
2. `bash raise/install/install.sh --region 32 --keep 8 --programs raise/bin` installs it. When a need is not met it says which one and writes nothing.
3. Restart the server when the installer says so.
4. `raise status` says whether this server is protected, and against what. Each reason against it has its own line.

`--region` is the memory for the machines: a machine that does not fit in the free part of it is not made. `--keep` is the memory for what else has to survive, as the open writes of disks. A server that only has an ingress node keeps connections and no machines, and gets no `--region`.

The second Linux gets as much memory as it needs for the machines that the region can hold. `--machines` says how many there will be at most, and then it is less. `raise/install/size.sh 32 8` shows the sum.

## The two sizes

On a protected server the region is the memory of its machines, and virtax is told so. `vx node get` shows the region as the memory of this server, and virtax gives it away once. You set nothing for that.

The region has to hold all machines of this server at once. Count each with the most memory that it may ever have (`--most-memory`), not with what it gets now.

| The server has | `--region` | `--keep` | The second Linux takes | Left for its own Linux, about | Machines, up to |
|---|---|---|---|---|---|
| 16 GiB, 8 processors | 6 | 2 | 2,560 MiB | 4.6 GiB | 24 <!-- not a result: worked out from the sizes --> |
| 32 GiB, 16 processors | 12 | 4 | 3,504 MiB | 10.8 GiB | 48 <!-- not a result: worked out from the sizes --> |
| 48 GiB, 16 processors | 20 | 8 | 4,624 MiB | 12.8 GiB | 80 <!-- not a result: worked out from the sizes --> |
| 64 GiB, 16 processors | 32 | 8 | 6,208 MiB | 14.4 GiB | 128 <!-- not a result: worked out from the sizes --> |
| 128 GiB, 32 processors | 72 | 8 | 11,744 MiB | 29.4 GiB | 288 <!-- not a result: worked out from the sizes --> |

Firmware and the kernel take a part of each server. Here it is as much as on the computer that holds our virtual servers, which has 64 GiB and shows 60.4. <!-- not a result: what /proc/meminfo says there -->

The last column is four machines for each GiB of the region. The second Linux is made for so many, unless `--machines` says another number. The server's own Linux needs some memory for each of them too: virtax's worker reckons with 64 MiB for a machine and 8 MiB for each GiB of its memory. On the servers that we looked at, a machine of 512 MiB took 18 to 56 MiB. When it could not carry one more, the server gets no new machine. A larger region than here is possible, and step 1 says how many machines it would then carry. <!-- not a result: numbers of measure.rs and size.sh -->

A server with less than 16 GiB is good for a trial and does not pay otherwise. The second Linux needs about 2 GiB however small the region is, and so does the server's own. Of 8 GiB about 2 are left for machines. <!-- not a result: worked out from the sizes -->

virtax's `overcommit` in `cluster.toml` still works, and on a protected server it is a number of regions. Without a word there it is 1. On a single server `virtax-install` takes a new number only while no machine runs. With more than that virtax promises memory that is not there. A machine that runs then stands still as soon as it needs one more page of a full region, and it goes on when another one gives memory back (`docs/LIMITS.md`).

## A newer release over this one

virtax and our programs of a release belong together. While only one of the two is the new one, `raise status` says no and names what `is of another build`. This way was tried once, on a virtual server with one machine, and is not counted. A cluster was not tried.

Does `cluster.toml` have an `overcommit` for this server that was the region divided by the rest of the memory? An earlier release needed that line, and with this one it would promise the region so many times. Take it out before step 2. The installer names it when it is still there.

1. Stop the machines of this server: `vx machine stop <machine> --wait`. In a cluster with several control nodes let `VIRTAX_API` point at the one that leads, or this command [can wait for ever](LIMITS.md#the-whole-list). As long as one runs, step 2 changes nothing and says `stop or hibernate its machines`.
2. Set `url` and `version` in `cluster.toml` to the new release, and call `./virtax-install up cluster.toml` with the `virtax-install` from there.
3. Take the new release apart and call the installer in its folder, as above and with the same sizes. It loads the new second Linux. Restart the server only if the installer says so.
4. When `raise status` says yes, start the machines: `vx machine start <machine>`. They start from their disks. When virtax had promised more than the region has, the last of them wait until there is room.

## What stops the installer

It writes nothing and names the reason when:

- **A unit that it does not know reads `/proc/vmcore`.** That can be a tool that saves a crash dump and then restarts the server, over the machines that went on. It can as well be something that this server needs. So a person has to look, and switch it off or change it. The tools that it knows (`kdump-tools`, `kdump`) it switches off itself, and `remove.sh` switches them on again.
- **The memory is not enough** for the kept areas, the second Linux and the usual one. This is asked again at every change of a size.
- **Secure Boot or lockdown is on, memory is encrypted, or the processor is of a kind that was not tried.**
- **The kernel is not one of the three builds of Ubuntu that were tried.** Look yourself too, with `uname -r`: machines are protected on `7.0.0-56-generic`, `7.0.0-44-generic` and `6.17.0-42-generic` alone. The last two were crashed with our build 6db2bdf1b and some later files in it, not yet with this one ([what was played, each file by commit and sum](../results/kernels/README.md)). The release de53afe1b protects them on `7.0.0-56-generic` alone. Its installer let the other builds of 7.0.0 through, and only `raise status` said no there, after the restart. <!-- not a result: the names of three builds, and what the installer asks for -->
- **Another program changes packages** and does not end in two minutes. A new kernel can take an old one away, and the boot menu must not name one that is gone. <!-- not a result: a setting of packages.sh -->
- **This Linux is the second one,** awake since a crash. Restart the server before.

## The start after it is a try

A start with new words for the kernel is tried once. When it does not come up, the start after it is as before the installation. When it hangs, press reset once.

The same holds for every later change of the size of the second Linux: that start is a try too, and the one behind it has the last words that came up. In between the server runs, and `raise status` says what is wrong.

A start counts as one that came up when the network is there and ssh runs. Where only the socket of ssh waits, ssh is started to see that it can. If you are logged in and want to keep a start that does not count: `/usr/lib/raise/came-up.sh done`.

Where GRUB cannot write, as with `/boot` on RAID or LVM, it cannot note that a start failed. There the installer names another command for the restart, `/usr/lib/raise/start.sh`.

## The kept disk

`/keep` is a file system in the kept memory. It is made at the start after the installation, and made anew after a loss of power, because then that memory is empty. 32 MiB of it are set aside for what is written after a crash, in the file `/keep/raise/spare`. <!-- not a result: the size that raise gives the file -->

- **What is somebody else's there is never made anew.** When the server finds a file system or a partition table in this memory that is not ours, it says what it is and how to give it up. It is never made anew by itself, also when it lies over an old one of ours.
- **One of ours that is damaged beyond a simple repair** stays too, because it says which machines are not to be started again without a person. All of it is checked at every start. To throw it away: `/usr/lib/raise/keep.sh new`, then restart the server.
- **An empty one is made anew only where the memory is this server's own.** The line of the running Linux has to have our word for that place, and the firmware has to call it usual memory.
- **In the second Linux nothing is ever made anew,** whoever asks.

When the kept disk is refused, virtax starts all the same. `/keep` is ordinary memory then, as large as the kept disk at most. Machines run, each of them says that it is not protected, and one with the label `recovery=strict` is not started. No second Linux is loaded, so a crash is what it was before the installation. `raise status` says why the disk was refused and what to type. After that the next start has it again. It is the same when the disk cannot be mounted, when its memory does not appear, or when all that has not come to an end after 30 seconds. <!-- not a result: the limit in raise-keep.service -->

## Is there always a place for the second Linux?

At each start Linux puts itself at another place in memory. On a small server that can be the only free piece that is large enough, and then that start is not protected until the next one. The installer works out how often that would be. Where it can happen it asks for two smaller pieces instead of one.

This was measured with starts of Linux 7.0.0-56-generic in virtual servers of QEMU, no real one. They had 6, 7 or 8 GiB, on two kinds of board, 20 starts of each. 2 GiB were kept and 2 GiB asked for the second Linux: <!-- not a result: what was started -->

- With one piece, 34 of 120 starts had no place. <!-- fact: place-one-none -->
- With the words of the installer, 0 of 120. <!-- fact: place-placed-none -->

With UEFI it is not chance: once Linux is given `memmap=`, it lay at the same address at every start of a virtual server (`results/place/uefi.txt`). A place that is missing there is missing at every start, and `raise status` says so.

An installed virtual server was restarted too. After 0 of 20 starts it was without a second Linux. <!-- fact: restarts-unprotected --> `results/place` has all starts by size and board, and what they do not show.

After each start it takes some seconds until the second Linux waits. On that server it was 5544 ms in the middle and 8118 ms at most, from the start of virtax's worker. <!-- fact: restarts-alone --> A crash in that time ends every machine.

After a crash the next second Linux needs a place in what the dead Linux leaves, and not all of that comes back ([limits](LIMITS.md#the-whole-list)). So a small server can be protected at its start and not again after its first crash, until it is restarted. The installer says so before, with the note `next crash`, and `raise status` says it after each crash. Two crashes in a row were played on virtual servers with SeaBIOS and a kept disk of 1 GiB, once at each size. Where 2 GiB were kept for machines, the second Linux needed 1,952 MiB ([the plays](../results/again/size/README.md)): <!-- not a result: one play of each, on their own page -->

- With 8,960 and 8,448 MiB, of which 2 GiB were kept for machines, the server was protected again after each crash. <!-- not a result: one play of each, on their own page -->
- With 8,960 MiB, of which 3 GiB were kept for machines, it was not protected again in the 240 s that the test waited after the first crash. The second Linux needs 2,080 MiB there, and after the crash the memory had 2,063 MiB at most free in one piece or two, by our sum of its own list. Before that crash the installer had said that this can happen: "After it this server may have no room for the next second Linux until it is restarted". The machine and both connections went on through the crash. <!-- not a result: one play with this build, whose files are not public yet -->
- With 7,680 MiB, of which 2 GiB were kept for machines, it was protected again after each crash with this build. With an earlier build it was not, until its restart. <!-- not a result: one play of each, on their own page -->

## After a crash

The machines went on, and the server runs on its second Linux. That one takes the memory of the Linux that died and loads the next second Linux, with no restart. A second crash before that ends the machines. So look at `raise status` on this server. When it says `protected against a crash of this server's Linux: yes`, there is nothing to do. When it still says `no` after some minutes, it names the reason, and the server has to be restarted. That ends the machines too, so where another server of the cluster has room, move them away first. `raise status` runs on the server itself, `vx` where you always call it.

1. **Move each machine away:** `vx machine move <machine> --to <the other server>`. It answers that the machine is moving. The machine has arrived when `vx machine get <machine>` names the other server at "Worker" and has no line "Moving to". When all are gone, `raise status` on the server that crashed says `this server keeps machines: 0 now`. On the other one it has to say `protected against a crash of this server's Linux: yes`.
2. **Restart the server that crashed:** `systemctl reboot`. It is right when `raise status` there says `protected against a crash of this server's Linux: yes` and ends with code 0. Before, it said `no` and ended with code 1. <!-- not a result: the codes that raise status ends with -->
3. **Move each machine home:** `vx machine move <machine> --to <this server>`. It is right when `vx machine get <machine>` names this server at "Worker" and `raise status` here counts the machine again.

- The second Linux takes the memory of the one that died unless you say otherwise. With the word `off` in `/etc/raise/grow` it does not: `install -d /etc/raise && echo off > /etc/raise/grow && sync`. Without the `sync` a crash in the seconds after it can take the word away, as it does with every file that was not written to the disk yet. The machines go on as before, but this server's Linux keeps the little memory that it woke with, no further second Linux waits, and `raise status` says `no` and why, until the server is restarted. The word counts from the next crash on, and no new build or start is needed for it. After a crash that found `off`, take the file away and call `raise grow` to have it done then. A word that is neither `on` nor `off` counts as `off`.
- Read what `raise status` says at "the last crash". When it names an error of the hardware, nothing went on, and the server has started again by itself. When it says "Look at the server's hardware", all went on, and what ended Linux is not known. In both cases look at the server's own log of errors, and test its memory and its processor before it gets new machines.
- A caller's open connection goes along at both moves. A connection that the machine itself opened still leaves by the server that crashed. At step 2 it is silent for some seconds, and it can end there. It went on in 3 of 3 counted rounds with our build and in 3 of 3 with virtax alone, and was reset in two of the seven practice rounds before them (`results/away/README.md`). <!-- fact: away-ours-59704e324-own-went-on, away-plain-0.1.19-own-went-on --> When the outside is the one that sends, count on a reset: virtax v0.1.21 alone had one in 3 of 3 restarts ([our report](https://github.com/boxd-sh/virtax/issues/2172)). <!-- not a result: trials for a report, results/outbound-reset -->
- A server that a machine has left still matters to it: when that server crashes, the connections go on that the machine had opened there. For that, `raise status` on the server that the machine has left has to say `protected against a crash of this server's Linux: yes`, also when it keeps no machine any more. After a start of the server that takes [some seconds](#is-there-always-a-place-for-the-second-linux). We know of no longer time that it has to be up. After a crash it says `no` until the server is ready for the next one, and a second crash before that ends these connections.
- That was played on virtual servers, with only the outside sending, as in a download: each byte came in 3 of 3 crashes of the server that the machine had left, and in 0 of 3 with virtax v0.1.19 alone (`results/away-crash/README.md`). <!-- fact: away-crash-ours-59704e324-went-on, away-crash-plain-0.1.19-went-on --> The machine had been gone for 15 to 20 s then. <!-- not a result: the times that the seeds gave, results/away-crash --> A crash sooner after the move was not tried.
- When the other server crashed too and cannot make itself ready either, step 1 cannot end with that `yes`. The same steps then go in turns: move all machines to one of the two, restart the empty one, and only when it says `yes`, move them there and restart the other. Restart one server at a time, because the control nodes need most of them to agree. Until a machine is on a restarted server, another crash of the server under it ends it. It was tried once on virtual servers, and not counted: two machines went through it on the same start ([what was played](CLUSTER-TEST.md#what-this-does-not-show)).
- A server that is the only ingress node has no such way out. Its restart ends the open connections of the callers, and the machines run on.
- Our words at "Waiting for" in `vx machine get` may go on saying that the machine waits for a planned restart, also after the move. `vx machine pause` and then `vx machine resume` take them away. `raise status` is right.
- When virtax calls a move off, the machine runs on where it is, and `vx machine get` says why at "Called off".

## Another kernel while the machines run

A new kernel of Ubuntu counts from the next start of the server, and a start ends its machines. `raise patch` has the server go over to another kernel at once, and the machines go on there. Their callers wait as after a crash.

1. Install the kernel with its headers and its modules as always. virtax's module is built for it by itself: `dkms status` names both.
2. `/usr/lib/raise/raise patch --kernel <version>`, with the version as `uname -r` says it. Your login ends with the old Linux. When something speaks against it nothing is changed, and each reason is a line with `NOT CHANGED`.
3. Log in again. `uname -r` names the other kernel, and `raise status` says `yes` as soon as the next second Linux is loaded.

With the version that runs already the server gets a fresh start of the same kernel. Which kernels it can go to, and what happens when the other one does not take the machines, says [LIMITS.md](LIMITS.md#the-whole-list). At its next usual start the server takes the kernel that its boot menu names first.

## How to take it back

`bash raise/install/remove.sh` puts the boot menu, the settings and the services back as they were. The memory comes back with the next restart. A second Linux that something else has loaded stays loaded. When that was done over ours, the removal changes nothing and says so: `kexec -p -u` takes the other one out when it is not needed. It changes nothing either while `/boot` has no drive, because the boot menu lies there.

And it changes nothing while a machine that did not come back after a crash waits for a person, because without this build virtax would start it from its disks. Who waits is written on the kept disk. So the removal also refuses when that disk was not mounted at this start, or cannot be read, and says why. When what is on it is not needed, `grub-reboot raise-without && systemctl reboot` starts the server once without it, and then the removal goes on.

virtax's own programs stay those of our build, and they run on without protection. To have those of its makers again, restart the server first. Then set `url` and `version` in `cluster.toml` back to their release, take `virtax-install` and `vx` from there, and call `./virtax-install up cluster.toml`. That was done on one rented server without machines running, and the disks of its machines stayed. With machines running it was not tried.
