# The file that keeps a machine from a second start

When a server's Linux ends and a second one brings its machines back, virtax's worker is started again too. It has to take the machines that came back as they are, and it must never start one that did not come back from its disks by itself: its memory would be lost without a word, and a copy of it may still run. For that, whoever brings the machines back writes one file for each machine. The worker reads them at its start and each time it looks at its machines (`virtax/worker/bin/src/work/raised.rs`).

`VIRTAX_RAISED_MACHINES=<folder>` in the worker's environment names the folder, for example `/keep/worker`. Without it the worker does what virtax does. The folder has to be there before the worker starts, also when it is empty: while it does not read, no machine is started on this server.

## The file

`<folder>/<the machine's id>.json`, one JSON object, no other fields:

```
{"machine": "<id>", "mode": "keep", "from": "<boot id>", "boot": "<boot id>", "owner": null, "until": "stop", "why": null, "socket": null}
```

| field | what |
|---|---|
| `machine` | the machine's id, the same as in the file's name |
| `mode` | `keep`, the only one this worker takes back |
| `from` | the boot id of the Linux that ended |
| `boot` | the boot id of the Linux that brings the machine back |
| `owner` | `null`. A number is an owner's number, which this worker does not know: it does not take that machine back |
| `until` | what frees the machine for a start from its disks when it did not come back: `stop`, a person stops it; `reset`, a person stops it and the server has gone through its firmware |
| `why` | why it was not brought back, in words for a person; `null` while that is not known |
| `socket` | the socket of the monitor it is brought back in, by its whole path, or `null` |

## Who writes it, and when

1. For every machine that was kept, before the first one is restored and before anything can refuse: the file with `why` empty. Written beside its place under another ending than `.json`, synced, renamed, and the folder synced.
2. A machine that is refused: the same file with `why`, and with `until` set to `reset` when a processor of the Linux that ended did not stop.
3. Only the worker takes a file away.

## What the worker does with it

| what it finds | what it does |
|---|---|
| the machine runs, and it is the one of the file | takes it back: no start, no question to the machine, the monitor counts its starts on. The file goes |
| the machine runs, and something does not fit | leaves it running and does nothing for it but a stop |
| a monitor that waits for the machine's state, or the one at `socket` that has no machine yet | leaves it alone and looks again |
| a monitor that runs on and whose socket's file is gone | names its process; neither ends it nor starts a second one |
| no monitor | does not start the machine: not later, not after a restart of the worker or of the control, not when it is asked to hibernate or to move it |

"The one of the file" means: the mode is `keep`, `boot` is this Linux, `from` is another one, `owner` is `null`, and each memory region that the worker's own record had for the machine is in the host module under its name with the layer it had, and is no other machine's.

In every row but the first the reason is the machine's `waiting` text, together with what a person can do. The machine stays `running` for the cluster, on this server, with its disks held here. So no other server starts it.

A person who stops the machine gives up what it had in its memory. When the cluster has the stop, the worker takes the file away, and a later start is an ordinary one from the disks. With `until` at `reset` the stop waits until the server was restarted through its firmware. A file that does not read counts as `reset`.
