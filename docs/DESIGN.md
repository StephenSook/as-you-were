# Design

In work. This page explains how a virtax machine keeps running when the Linux under it crashes. Each part is described here in the same merge that brings its code.

## One server: a second Linux beside the first

When Linux crashes, the memory of the server stays as it is, and so do its processors. Only the program that ran everything is gone. So a second Linux waits in memory, starts at the moment of the crash, and goes on with the machines. The code is in `raise/` and in `virtax/worker/kernel/c/still.c`.

### Memory that a crash leaves alone

`raise/install/install.sh` sets three pieces of memory aside at every start of the server. Both Linuxes have the first two on their kernel line, with the same words, and so neither of them puts anything of its own there.

| piece | who writes there | what is in it |
|---|---|---|
| kept region | virtax's kernel module | the memory of machines, and a room for what the crash path writes down |
| kept disk, `/keep` | everybody, as files | requests of disks that are open, the state of each machine, what happened at each crash |
| place of the second Linux | the kernel, once | a kernel, its image and its line |

### The second Linux

`raise arm` loads it and `raise loaded` says whether it is still the one that was loaded. The word "protected" is only used when the kernel holds exactly that load: the loader reads it back from the kernel's own memory and compares it with the files, byte for byte. Its command line is made in one place, `raise/arm/src/line.rs`. It is made from the settings each time, so nothing that belongs to one start gets into the next.

A crash jumps straight into it. Nothing of the first Linux runs any more, neither notifiers nor dump tools: `raise/install/dumps.sh` switches these off.

### Silence before kept memory is used

Before any kept memory is used, two kinds of writers have to be silent.

- **Processors.** The module puts its own step into the crash path. The processor that crashed writes down when it asked the others to stop. Each other one goes to a place in kept memory that has its own code and page tables, writes its answer from there and sleeps. So an answer means that this processor does not even need the memory of the dead Linux any more. The first program counts the answers. When one is missing, no machine goes on, and the reason names the processor: it may still run a machine, and then that machine would run twice.
- **Cards.** A drive or a network card goes on with what it was asked for, also when Linux is dead. The first program takes the bus from each card that is not a bridge or an IOMMU, reads back that it is off, and compares with the list that `raise arm` has made. Left on are only cards that a driver of the second kernel has reset already.

### What the first program does

`raise/first` is the first program of the second Linux. The order is part of the design, because each step relies on the ones before it:

1. take the bus from the cards;
2. count the answers of the processors;
3. take over watchdogs that would restart the server;
4. mount the kept disk, and only the one with the right place, size and id;
5. load KVM with the settings that it had, and compare what it offers to machines with what it offered before;
6. look for every device that machines need;
7. copy the room of the crash path and load virtax's module, which finds the kept region again;
8. start `/next`, which brings back networks, disks and machines, and mounts the server's own system;
9. become the first program of the server's own system. It starts beside the machines.

If any of the steps 1 to 7 finds something wrong, no machine goes on. The reason is written to the console, to `/keep/raise/wakes.jsonl` and, when it is certain that nothing else writes there any more, to the server's own drive. Then the server starts again in the usual way.

### virtax's services

`raise/install` puts a file beside virtax's units for the storage server and the worker, and changes none of virtax's own. With it both keep what a crash must not lose in `/keep`. Neither starts while `/keep` is not mounted: the files that say which machines must not be started again are there. After a crash a storage server runs before the server's own system does; the one that the unit starts asks it to stop and takes over from it (`virtax/worker/storage/systemd/keep.conf`). `raise/install/remove.sh` takes everything back.

### The next crash

The second Linux runs in the place that was set aside for it, so it is small, and there is no place for another. Once the machines go on and before the server's own system starts, `raise grow` changes both, in this order:

1. See which of the dead Linux' memory may be taken. Not the kept region and the kept disk, and nothing that a device may still use: the old IOMMU's table of devices, its rings and page tables, whose addresses are read from the IOMMU itself. A card that has no driver now is taken off the bus. If one of these cannot be told, nothing is taken.
2. Write down that the dead Linux' memory is no longer what it was, so that no program reads it any more.
3. Make the place for the next second Linux. It comes first, because later all memory is in use.
4. Take as much memory as loading needs, and load the next second Linux.
5. Take the rest, block by block.
6. Compare what the kernel holds with what was loaded, and see that its list names all of the memory.

Only then the server says that it is protected. The place has to look like the one the kernel sets aside at a start: memory that is online, with pages that are reserved. Memory that was added but is offline does not do: `/proc/kcore` shows only zeros of it, so there would be no way to check whether the kernel really holds what it was given.

One processor may be missing then. The one that a server starts with cannot be started a second time by another processor. When the crash was on another one, it stays asleep for good, over every later crash too. That is why it does not sleep in the code of the dead Linux, as it would without us: a sleeping processor still wakes for the stop of the next crash, for a machine check or for an interrupt of the firmware, and it would then run whatever is in that memory by then.
