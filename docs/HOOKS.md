# What virtax would need so that more of this could live beside it

virtax's makers want "More integration points: eBPF programs, plugins for placement, custom API endpoints, metering, and many other places" ([`virtax/README.md`](../virtax/README.md)). This page names the six that I would use. Two are built, 6 and 2, each as one patch on virtax 0.1.19. The other four are a proposal. My own build of virtax does not use the two yet.

## The problem

When a server's Linux panics, its machines end, although their memory is still in the server. A second Linux can let them go on, but it has to know which page is whose, what the processors and devices held, and which writes were confirmed. virtax has all of that in places that end with its Linux, so I changed virtax there, and a server needs my build of it.

What a person would run:

```
bash install-node.sh --role worker ...                                     # virtax, as its makers publish it
bash raise/install/install.sh --region 32 --keep 8 --programs raise/bin    # ours, beside it
raise status                                                               # would the machines outlive a panic?
```

Today the first line has to be my build of virtax.

## What I changed in it

From the import commit (`34a012b4f`, see [`VIRTAX-IMPORT.md`](VIRTAX-IMPORT.md)) to this tree: 311 files, 123 of them new, with 72,293 lines added and 1,564 taken away. Of the added ones 33,584 are code and 38,709 are tests. <!-- not a result: counted with git diff --numstat --> The table below and the counts of the hooks are of this tree. Until 1 January 2027 they were of an older build, commit `59704e324`, with 267 files, 103 of them new: the same command with `59704e324` in the place of `HEAD` counts that one. <!-- not a result: counted with git diff --numstat -->

| Part | What for | Files | Lines of code added | Lines of tests added | Lines taken away |
|---|---|---:|---:|---:|---:|
| kernel module | pages from kept memory, with a note for each; what KVM holds of a processor, written down in the crash; finding both again | 81 | 6,206 | 5,154 | 167 <!-- not a result: counted with git diff --numstat --> |
| monitor | writes down each device as it changes, and goes on from that | 66 | 11,172 | 9,514 | 348 <!-- not a result: counted with git diff --numstat --> |
| storage server | a write is on the drive before its answer; open requests and the worker's answers lie in kept files | 52 | 7,563 | 9,607 | 327 <!-- not a result: counted with git diff --numstat --> |
| worker | takes machines back, starts none that may still run, says which are protected | 77 | 7,526 | 12,374 | 634 <!-- not a result: counted with git diff --numstat --> |
| network | the packet programs are there sooner; a running machine's tap that has none gets one | 6 | 149 | 357 | 44 <!-- not a result: counted with git diff --numstat --> |
| the rest | the command line and its client; a control node says whether the machines of a worker would go on | 29 | 968 | 1,703 | 44 <!-- not a result: counted with git diff --numstat --> |

The gate of a strict machine is in the monitor's row: 1,575 lines in four files, `vmm/src/hold.rs`, `vmm/src/orders/gate.rs`, `vmm/src/vm/virtio/held.rs` and `vmm/proto/virtax/vmm/gate.proto`. Its test, `vmm/tests/strict.rs`, has 296 lines more. It is a separate part that is not finished ([`HOLD.md`](HOLD.md)), and nothing below is about it. <!-- not a result: counted with git diff --numstat -->

The counts are made by this. Tests that stand inside a file of code count as code.

```
git diff --numstat 34a012b4f189629e1b08e8d0f232e2cc74b2e916 HEAD -- virtax | awk '
  { split($3, p, "/"); part = p[2] == "worker" ? p[3] : "the rest"
    kind = $3 ~ /\/(tests|try)\/|tests\.rs$|vhost\/(coverage|former|ordering)\.rs$/ ? "tests" : "code"
    files[part]++; plus[part, kind] += $1; minus[part] += $2 }
  END { for (part in files) print part ": " files[part] " files, +" plus[part, "code"] + 0 " code, +" plus[part, "tests"] + 0 " tests, -" minus[part] }' | sort
```

To read only what I changed in virtax's own files, without my new ones, take the files that the import already had. For the kernel module, without its tests:

```
git diff --diff-filter=M 34a012b4f HEAD -- virtax/worker/kernel ':!virtax/worker/kernel/tests'
```

That is 36 files, 1,085 lines added and 98 taken away. <!-- not a result: counted with git diff --shortstat --> The large new files of the module are `c/keep.c` (1,512 lines), `c/crash.c` (1,320) and `c/still.c` (501). <!-- not a result: counted with wc -l --> For all of virtax, `--diff-filter=M` gives the 188 files that I changed and `--diff-filter=A` the 123 that are new. <!-- not a result: counted with git diff --name-status --> The commands need the whole history: a clone with `--depth 1` has no import commit.

## The hooks

Six, from the memory up to the worker. A file and line with "stock" before it is one of the import commit: `git show 34a012b4f:virtax/worker/<file>`, or the whole path where it begins with `virtax/`. "Takes out" counts whole files of mine by the same `git diff --numstat`.

The two patches are in [`docs/hooks/`](hooks), under virtax's licence. `bash tests/hooks/apply.sh` shows that each one fits virtax 0.1.19 as its makers published it. [`tests/hooks/try.sh`](../tests/hooks/try.sh) tries both on a test server.

### 1. The kernel module takes its pages from another module

- **What:** a table of functions that a second module registers before the first layer is made. As a sketch, never compiled: `take()`, `let_go(page)`, `placed(page, layer, index)`, `left(page)`, and one call each for a layer or region that is made, changed or gone. The way back is one more call into virtax's module: lay this page, which exists, into that layer.
- **Where:** stock `kernel/c/page.c:7` and `:17` make and give back a layer's page. Pages go into and out of a layer in stock `kernel/c/store.c` (`:122`, `:204`, `:234`, `:345`, `:361`, `:376`, `:387`, `:412`). Names change in stock `kernel/zig/Layer.zig:40`, `kernel/zig/Region.zig:42` and `:78`, `kernel/zig/freeze.zig:9` and `kernel/zig/merge.zig:29`.
- **What it must promise:** `placed` comes after the page has its bytes and before a lookup in the layer can find it, under the store's lock. Then no machine ever has a page that a second Linux cannot name.
- **Takes out:** `c/keep.c`, `c/keep.h`, `c/tables.c`, `zig/tables.zig` and `zig/Keep.zig`, 2,541 lines. The calls themselves stay. <!-- not a result: counted with git diff --numstat -->
- **Without a crash:** with no second module, a branch that the kernel patches out, as `virtax_keeps()` in my `c/keep.h` is now. In an earlier build of mine that had no kept region, the times lay in the same range as with virtax's module ([`results/module/costs.txt`](../results/module/costs.txt), `before` and `kernel`). With one, pages cost more to hand out: [`LIMITS.md`](LIMITS.md) has it.

### 2. The monitor hands its processors to a device

- **Built:** [`2-processor-device.patch`](hooks/2-processor-device.patch), 132 lines of code and 98 of tests. <!-- not a result: counted with git diff --numstat -->
- **What:** `virtax-vmm --processor-device <path>`. The monitor opens the device and gives it each processor's KVM file with the machine's id and the processor's number, before any of them runs. The device takes it, or says why not. Then the machine does not start, and the order to start it gives the device's reason. The device stays open until the monitor lets go of the machine, so a driver sees the end of a monitor that was killed too.
- **Where:** in stock `vmm/src/vm/mod.rs`, after `:892`. There both ways of making processors meet: arm64 makes them early (`:719`), x86-64 late. `gate.set(wanted)` in `finish` (`:1039`) lets them run. A machine that is prepared for a move passes here too, so a device can be given processors that never run.
- **What is not in it:** the worker has no flag for it. Its `--vmm` can name a script that starts `virtax-vmm` with the flag, and that is how I tried it.
- **Takes out:** perhaps `c/crash.c`, `c/crash.h`, `c/still.c`, `c/still.h` and `zig/counters.zig`, 2,279 lines. They follow KVM and the kernel's crash path, and of the rest of the module they use only a place to write to. That they can be a module of their own is not shown: mine has another call ([`keep/crash.rs`](../virtax/worker/vmm/src/keep/crash.rs)), knows a machine by a number and not by its id, and can take a processor while its machine runs, when the module came after it. The hook asks once, before. <!-- not a result: counted with git diff --numstat -->
- **Without a crash:** without the flag, nothing. With it, one open of a device and one call for each processor when a machine is made, the ones kept for growth included. What my module then does while machines run (it follows KVM at seven functions and two tracepoints) is my cost and not the hook's. I have not measured it by itself.
- **Tried:** on the server of hook 6 (below), with a small kernel module that holds on to what it is given ([`tests/hooks/processors.c`](../tests/hooks/processors.c)). Machines with one and with two processors started and ran, and one was hibernated and woken. Each processor was given once each time a machine was made. When the module refused the second processor, that machine did not start and `vx machine get` gave the module's reason. When it took all again, the machine started by itself. After a stop, a hibernation and a monitor killed with SIGKILL, the device was closed.

### 3. A restore can say that it is the same run

- **What:** two optional fields. In `RestoreRequest`: this is the same run, so do not tell the machine that it was resumed. In the saved `Chips`: the server's time counter at the moment of the state, so that the machine's time goes on over the pause.
- **Where:** stock `vmm/proto/virtax/vmm/vmm.proto:113` and `saved.proto:56`. They would be obeyed in stock `vmm/src/vm/mod.rs:1033`, where a restored machine is told, and `vmm/src/vm/arch/x86_64/state.rs:347`, where its clock is set to where the save left it.
- **Takes out:** no file. The code for it (`arch/x86_64/crashed.rs`, 350 lines) belongs in the monitor. A state from after a crash could then go in through virtax's own call. What a processor was in the middle of would still need mine (`Keep` with `back`, [`KEPT.md`](KEPT.md)). <!-- not a result: counted with git diff --numstat -->
- **Without a crash:** nothing. Both are unset.

### 4. The storage server can wait for its own drive

- **What:** a setting: a write is confirmed only when it is on the server's drive. By virtax's own page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes), a flush waits for the storage server and not for the drive. That is quicker, and a panic of the server's Linux can take what was not on the drive yet.
- **Where:** stock `storage/src/engine/store.rs:937` (`write_local`, called for each batch at `engine/layer.rs:2093`), and a field beside `push_before_stop_seconds` in stock `storage/src/config.rs`.
- **Takes out:** no file. What keeps the wait short, a log whose next piece is filled with zeros beforehand, belongs in `store.rs` too.
- **Without a crash:** this one costs the most, because each write waits for the drive. [`LIMITS.md`](LIMITS.md) has the one drive that I measured. Unset, it costs nothing.

### 5. The storage server lets a program around it keep answers and tables

- **What:** two arguments of `virtax_storage::serve`. One wraps the `Cluster` through which it asks the worker, so that a wrapper can keep the answers. The other makes the tables of requests in flight, so that they can be files in a folder.
- **Where:** stock `storage/src/lib.rs:283` (`serve`) and `:322`, where the `Cluster` is chosen; the trait is there already, at `engine/cluster.rs:297`. The tables are made in stock `storage/src/vhost/inflight.rs:53`. `take` at `:130` refuses one that could be made shorter; for a file, the maker would have to vouch for that.
- **Takes out:** most of `storage/src/keep.rs`, 1,895 lines, into a program of mine that uses the storage server as a library. `raise-net` uses virtax's network that way today. <!-- not a result: counted with git diff --numstat -->
- **Without a crash:** one call through a pointer more for each question to the worker. What a wrapper writes down is its own cost.

### 6. The worker leaves a machine alone while a note says so

- **Built:** [`6-machine-notes.patch`](hooks/6-machine-notes.patch), 109 lines of code and 262 of tests. <!-- not a result: counted with git diff --numstat -->
- **What:** `virtax-worker --machine-notes <folder>`. A file `<machine id>.txt` there holds one line, the reason. While it is there, the worker neither starts the machine nor ends its monitor, and `vx machine get` shows the reason under "Waiting for". Moves, hibernation and captures of it wait too. Work that has begun is finished first, but a machine that does not shut down in time is no longer ended. A note that cannot be read holds its machine, and a folder that is missing holds every machine.
- **Where:** three places in stock `bin/src/work.rs`: `pass` (`:4083`), where the worker looks at each machine, `end_now` (`:11229`), and `take_in` (`:3698`), where it finds the monitors that run. I first named `start_now` (`:8664`) here. That was wrong: a refusal there counts as a start that failed, and after a few of them the worker gives up. The reason is a new `Source` in stock `bin/src/waiting.rs:9`.
- **Takes out:** a part of `work/raised.rs`, 1,435 lines: how it reads my file, but not how it judges what it finds. My file ([`RAISED.md`](RAISED.md), [an example](raised/mch_comes_back.json)) says more than a note. Whatever brings the machine back would write a note beside it. <!-- not a result: counted with git diff --numstat -->
- **Without a crash:** without the flag, nothing. With it, one look for a file for each machine at every pass of the worker, which comes at least every 5 seconds, and not only at a start as I wrote here before. For a machine that is held, one report to the cluster every 5 seconds. I have not measured either. <!-- not a result: the worker's own interval, TICK in work.rs -->
- **Tried:** on one server with virtax 0.1.19 and this worker ([`results/two-hooks/tried.txt`](../results/two-hooks/tried.txt)). A stop waited for as long as the note was there, also while the worker was started again, and was carried out when it was gone. So was a start. With the folder moved away, the worker left alone the machine without a note too. A second machine, without a note, did what was asked each time.
- **On virtax 0.1.21:** the patch does not go on by itself there, because the lines around its places in three files are others. Laid on by hand, with two of its lines changed (`with_runs` answers with a result there that has to be looked at), it builds, and of the worker's tests 983 of virtax's own and my 7 are green, none is red, and 14 did not run, as on virtax alone. <!-- not a result: a count of tests, on virtax's own release --> It was not tried on a server with that version. The patch of hook 2 goes on as it is; I did not build it there.

I began with 6 and 2. They are small, they change nothing for whoever does not use them, and with 2 a whole part of mine could leave virtax's module.

## What cannot become a hook

The files that the hooks name as taken out hold 8,150 of the 33,584 lines of code that I added, and not all of `keep.rs` and `raised.rs` would go. So the hooks alone do not get As You Were out of virtax. <!-- not a result: counted with git diff --numstat -->

- **What the monitor writes down of each device.** This is the largest part ([`keep.rs`](../virtax/worker/vmm/src/keep.rs), `keep/`, and the places in `vm/` that call them). A change is written under the lock that it is made under, and before the machine sees it: before its access returns, before a queue is answered, before an interrupt. A program outside the monitor does not get to act at that point, and the content is each device's own. It could only be a feature of the monitor. It writes nothing until it is told to keep its machine ([`KEPT.md`](KEPT.md)).
- **How far the storage server's log has come.** The count is written after the batch and before the answer, under the log's lock (`engine/layer.rs`, `mark.reached`). A count from outside would come too early or too late.
- **Whether the worker may act yet.** Before a step that cannot be undone, mine asks whether its view follows the cluster ([`work/known.rs`](../virtax/worker/bin/src/work/known.rs)). Only the worker knows its view.

The network needs no hook. `raise-net` calls virtax's own library from outside (`Network::tap`, `Network::carry`), which was open to that before I came. I am thankful for it, and would like to use the other parts in the same way. One call there is mine, `Network::open_in_haste`, and only saves time. In `Network::tap` I changed the order: the program is at the tap before anything else changes there.

## Which would be of use without As You Were

- **6, for anybody who looks after one machine by hand.** The patch has a part for virtax's `README.md` that says how.
- **1, for an update of the kernel module.** The installer refuses to change a module that still holds something, or waits for a drained worker to give it up, because unloading destroys layers and regions (stock `virtax/installer/node/install-node.sh:244` to `:290`). Pages that lie in another module could outlast that. It is only half of the way: the monitors have the memory mapped and would have to let go and come back.
- **5, for a storage server that starts while the worker is away.** It asks the worker for each disk and waits for the answer (stock `storage/src/link.rs:708`). With kept answers it could begin before.
- **4, for a server that loses its power.** Whoever would rather wait for the drive could choose that. A confirmed write is then still there, if the drive keeps what it says is written.
- **The monitor's records, for a monitor that ended alone.** A new one goes on with the machine, and the server's Linux need not have crashed (`virtax/worker/vmm/tests/kept.rs`).
- **1 and 2 together, for looking at a machine after a crash.** The notes say which page is whose, and the record has the registers. I built no tool for that.

For 3 I know no use in virtax as it is today.

## What I did not try

- 1, 3, 4 and 5 are not written. None of the six was discussed with virtax's makers. The sketch of 1 is from reading, and so is every "takes out".
- 6 with a move, a hibernation or a capture on real servers. Tests hold a move back, but no machine was moved to another server.
- 2 with a move, and with a module behind it that does something with the processors. Whether my own part would work that way is open.
- Whether 1 can do its work through function pointers without a cost that shows. Mine is compiled in.
- An update of virtax's module with machines on the server. Mine cannot do it either: it gives its layers up when it is unloaded.
- 2 without a hook. A program with the right to it can copy a file out of another process (`pidfd_getfd`), and so might get the processors from an unchanged monitor.
- All of this on arm64. My part for the processors is for x86-64, and so far for AMD alone.
