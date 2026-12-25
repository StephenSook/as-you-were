# What virtax would need so that more of this could live beside it

virtax's makers want "More integration points: eBPF programs, plugins for placement, custom API endpoints, metering, and many other places" ([`virtax/README.md`](../virtax/README.md)). This page names the ones that we would use. It is a proposal: none of the hooks is built.

## The problem

When a server's Linux panics, its machines end, although their memory is still in the server. A second Linux can let them go on, but it has to know which page is whose, what the processors and devices held, and which writes were confirmed. virtax has all of that in places that end with its Linux, so we changed virtax there, and a server needs our build of it.

What a person would run:

```
bash install-node.sh --role worker ...                                     # virtax, as its makers publish it
bash raise/install/install.sh --region 32 --keep 8 --programs raise/bin    # ours, beside it
raise status                                                               # would the machines outlive a panic?
```

Today the first line has to be our build of virtax.

## What we changed in it

From the import commit (`34a012b4f`, see [`VIRTAX-IMPORT.md`](VIRTAX-IMPORT.md)) to commit `59704e324`: 267 files, 103 of them new. <!-- not a result: counted with git diff --numstat -->

| Part | What for | Files | Lines of code added | Lines of tests added | Lines taken away |
|---|---|---:|---:|---:|---:|
| kernel module | pages from kept memory, with a note for each; what KVM holds of a processor, written down in the crash; finding both again | 79 | 5,570 | 5,127 | 167 <!-- not a result: counted with git diff --numstat --> |
| monitor | writes down each device as it changes, and goes on from that | 66 | 11,076 | 9,415 | 347 <!-- not a result: counted with git diff --numstat --> |
| storage server | a write is on the drive before its answer; open requests and the worker's answers lie in kept files | 49 | 5,956 | 8,166 | 325 <!-- not a result: counted with git diff --numstat --> |
| worker | takes machines back, starts none that may still run, says which are protected | 58 | 6,245 | 9,358 | 538 <!-- not a result: counted with git diff --numstat --> |
| network | the packet programs are there sooner; a running machine's tap that has none gets one | 6 | 149 | 357 | 44 <!-- not a result: counted with git diff --numstat --> |
| the rest | the command line and its client | 9 | 82 | 253 | 19 <!-- not a result: counted with git diff --numstat --> |

The gate of a strict machine is in the monitor's row: 1,575 lines in four files. It is a separate part that is not finished ([`HOLD.md`](HOLD.md)), and nothing below is about it. <!-- not a result: counted with git diff --numstat -->

The counts are made by this. Tests that stand inside a file of code count as code.

```
git diff --numstat 34a012b4f189629e1b08e8d0f232e2cc74b2e916 59704e324 -- virtax | awk '
  { split($3, p, "/"); part = p[2] == "worker" ? p[3] : "the rest"
    kind = $3 ~ /\/(tests|try)\/|tests\.rs$|vhost\/(coverage|former|ordering)\.rs$/ ? "tests" : "code"
    files[part]++; plus[part, kind] += $1; minus[part] += $2 }
  END { for (part in files) print part ": " files[part] " files, +" plus[part, "code"] + 0 " code, +" plus[part, "tests"] + 0 " tests, -" minus[part] }' | sort
```

## The hooks

Six, from the memory up to the worker. A file and line with "stock" before it is one of the import commit: `git show 34a012b4f:virtax/worker/<file>`, or the whole path where it begins with `virtax/`. "Takes out" counts whole files of ours by the same `git diff --numstat`.

### 1. The kernel module takes its pages from another module

- **What:** a table of functions that a second module registers before the first layer is made. As a sketch, never compiled: `take()`, `let_go(page)`, `placed(page, layer, index)`, `left(page)`, and one call each for a layer or region that is made, changed or gone. The way back is one more call into virtax's module: lay this page, which exists, into that layer.
- **Where:** stock `kernel/c/page.c:7` and `:17` make and give back a layer's page. Pages go into and out of a layer in stock `kernel/c/store.c` (`:122`, `:204`, `:234`, `:345`, `:361`, `:376`, `:387`, `:412`). Names change in stock `kernel/zig/Layer.zig:40`, `kernel/zig/Region.zig:42` and `:78`, `kernel/zig/freeze.zig:9` and `kernel/zig/merge.zig:29`.
- **What it must promise:** `placed` comes after the page has its bytes and before a lookup in the layer can find it, under the store's lock. Then no machine ever has a page that a second Linux cannot name.
- **Takes out:** `c/keep.c`, `c/keep.h`, `c/tables.c`, `zig/tables.zig` and `zig/Keep.zig`, 2,294 lines. The calls themselves stay. <!-- not a result: counted with git diff --numstat -->
- **Without a crash:** with no second module, a branch that the kernel patches out, as `virtax_keeps()` in our `c/keep.h` is now. In an earlier build of ours that had no kept region, the times lay in the same range as with virtax's module ([`results/module/costs.txt`](../results/module/costs.txt), `before` and `kernel`). With one, pages cost more to hand out: [`LIMITS.md`](LIMITS.md) has it.

### 2. The monitor hands its processors to a device

- **What:** a flag of `virtax-vmm` that names a device. The monitor opens it and gives it each processor's KVM file, with a name for the machine, before that processor runs for the first time. It passes on the answer: taken, or why not.
- **Where:** after stock `vmm/src/vm/mod.rs:690`, where the processors are made, and before `gate.set(wanted)` in `finish` (`:996`), which lets them run. Ours is [`keep/crash.rs`](../virtax/worker/vmm/src/keep/crash.rs), 86 lines. <!-- not a result: counted with git diff --numstat -->
- **Takes out:** `c/crash.c`, `c/crash.h`, `c/still.c`, `c/still.h` and `zig/counters.zig`, 2,267 lines. They follow KVM and the kernel's crash path, and of the rest of the module they use only a place to write to. So they can be a module of their own. <!-- not a result: counted with git diff --numstat -->
- **Without a crash:** one open of a device, and one call for each processor when a machine starts. What our module then does while machines run (it follows KVM at seven functions and two tracepoints) is our cost and not the hook's. We have not measured it by itself.

### 3. A restore can say that it is the same run

- **What:** two optional fields. In `RestoreRequest`: this is the same run, so do not tell the machine that it was resumed. In the saved `Chips`: the server's time counter at the moment of the state, so that the machine's time goes on over the pause.
- **Where:** stock `vmm/proto/virtax/vmm/vmm.proto:113` and `saved.proto:56`. They would be obeyed in stock `vmm/src/vm/mod.rs:1033`, where a restored machine is told, and `vmm/src/vm/arch/x86_64/state.rs:347`, where its clock is set to where the save left it.
- **Takes out:** no file. The code for it (`arch/x86_64/crashed.rs`, 332 lines) belongs in the monitor. A state from after a crash could then go in through virtax's own call. What a processor was in the middle of would still need ours (`Keep` with `back`, [`KEPT.md`](KEPT.md)). <!-- not a result: counted with git diff --numstat -->
- **Without a crash:** nothing. Both are unset.

### 4. The storage server can wait for its own drive

- **What:** a setting: a write is confirmed only when it is on the server's drive. By virtax's own page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes), a flush waits for the storage server and not for the drive. That is quicker, and a panic of the server's Linux can take what was not on the drive yet.
- **Where:** stock `storage/src/engine/store.rs:937` (`write_local`, called for each batch at `engine/layer.rs:2093`), and a field beside `push_before_stop_seconds` in stock `storage/src/config.rs`.
- **Takes out:** no file. What keeps the wait short, a log whose next piece is filled with zeros beforehand, belongs in `store.rs` too.
- **Without a crash:** this one costs the most, because each write waits for the drive. [`LIMITS.md`](LIMITS.md) has the one drive that we measured. Unset, it costs nothing.

### 5. The storage server lets a program around it keep answers and tables

- **What:** two arguments of `virtax_storage::serve`. One wraps the `Cluster` through which it asks the worker, so that a wrapper can keep the answers. The other makes the tables of requests in flight, so that they can be files in a folder.
- **Where:** stock `storage/src/lib.rs:283` (`serve`) and `:322`, where the `Cluster` is chosen; the trait is there already, at `engine/cluster.rs:297`. The tables are made in stock `storage/src/vhost/inflight.rs:53`. `take` at `:130` refuses one that could be made shorter; for a file, the maker would have to vouch for that.
- **Takes out:** most of `storage/src/keep.rs`, 1,867 lines, into a program of ours that uses the storage server as a library. `raise-net` uses virtax's network that way today. <!-- not a result: counted with git diff --numstat -->
- **Without a crash:** one call through a pointer more for each question to the worker. What a wrapper writes down is its own cost.

### 6. The worker leaves a machine alone while a note says so

- **What:** a folder with one small file for each such machine: which one, and why. While it is there, the worker neither starts the machine nor ends its monitor, and shows the reason as what the machine is waiting for. Ours is described in [`RAISED.md`](RAISED.md), with [an example](raised/mch_comes_back.json). The hook needs only the machine and the reason.
- **Where:** stock `bin/src/work.rs:8664` (`start_now`). Its first check is such a refusal already, for a machine whose disks could not be opened. And `take_in` at `:3698`, where the worker finds the monitors that run. The text has its place too: a new `Source` in stock `bin/src/waiting.rs:9`.
- **Takes out:** a part of `work/raised.rs`, 1,290 lines: how it reads our file, but not how it judges what it finds. <!-- not a result: counted with git diff --numstat -->
- **Without a crash:** one look into an empty folder at each start of a machine.

We would begin with 6 and 2. They are small, they change nothing for whoever does not use them, and 2 lets a whole part of ours leave virtax's module.

## What cannot become a hook

The files that the hooks name as taken out hold 7,718 of the 29,078 lines of code that we added, and not all of `keep.rs` and `raised.rs` would go. So the hooks alone do not get us out of virtax. <!-- not a result: counted with git diff --numstat -->

- **What the monitor writes down of each device.** This is the largest part ([`keep.rs`](../virtax/worker/vmm/src/keep.rs), `keep/`, and the places in `vm/` that call them). A change is written under the lock that it is made under, and before the machine sees it: before its access returns, before a queue is answered, before an interrupt. A program outside the monitor does not get to act at that point, and the content is each device's own. It could only be a feature of the monitor. It writes nothing until it is told to keep its machine ([`KEPT.md`](KEPT.md)).
- **How far the storage server's log has come.** The count is written after the batch and before the answer, under the log's lock (`engine/layer.rs`, `mark.reached`). A count from outside would come too early or too late.
- **Whether the worker may act yet.** Before a step that cannot be undone, ours asks whether its view follows the cluster ([`work/known.rs`](../virtax/worker/bin/src/work/known.rs)). Only the worker knows its view.

The network needs no hook. `raise-net` calls virtax's own library from outside (`Network::tap`, `Network::carry`), which was open to that before we came. We are thankful for it, and would like to use the other parts in the same way. One call there is ours, `Network::open_in_haste`, and only saves time.

## Which would be of use without us

- **6, for anybody who looks after one machine by hand.** The worker has the refusal and the text already. What is missing is a way to ask for it from outside.
- **1, for an update of the kernel module.** The installer refuses to change a module that still holds something, or waits for a drained worker to give it up, because unloading destroys layers and regions (stock `virtax/installer/node/install-node.sh:244` to `:290`). Pages that lie in another module could outlast that. It is only half of the way: the monitors have the memory mapped and would have to let go and come back.
- **5, for a storage server that starts while the worker is away.** It asks the worker for each disk and waits for the answer (stock `storage/src/link.rs:708`). With kept answers it could begin before.
- **4, for a server that loses its power.** Whoever would rather wait for the drive could choose that. A confirmed write is then still there, if the drive keeps what it says is written.
- **The monitor's records, for a monitor that ended alone.** A new one goes on with the machine, and the server's Linux need not have crashed (`virtax/worker/vmm/tests/kept.rs`).
- **1 and 2 together, for looking at a machine after a crash.** The notes say which page is whose, and the record has the registers. We built no tool for that.

For 3 we know no use in virtax as it is today.

## What we did not try

- None of the six is written as it stands here, and none was discussed with virtax's makers. The sketch of 1 is from reading, and so is every "takes out".
- Whether 1 can do its work through function pointers without a cost that shows. Ours is compiled in.
- An update of virtax's module with machines on the server. Ours cannot do it either: it gives its layers up when it is unloaded.
- 2 without a hook. A program with the right to it can copy a file out of another process (`pidfd_getfd`), and so might get the processors from an unchanged monitor.
- All of this on arm64. Our part for the processors is for x86-64, and so far for AMD alone.
