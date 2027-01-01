# The file that keeps a machine from a second start

When a server's Linux ends and a second one brings its machines back, virtax's worker is started again too. It has to take the machines that came back as they are, and, but for the cases that the table below names, it must never start one that did not come back from its disks by itself: its memory would be lost without a word, and a copy of it may still run. For that, whoever brings the machines back writes one file for each machine. The worker reads them at its start and each time it looks at its machines (`virtax/worker/bin/src/work/raised.rs`).

`VIRTAX_RAISED_MACHINES=<folder>` in the worker's environment names the folder, for example `/keep/worker`. Without it the worker does what virtax does. The folder has to be there before the worker starts, also when it is empty: while it does not read, no machine is started on this server.

## The file

`<folder>/<the machine's id>.json`, one JSON object, no other fields:

```
{"machine": "mch_comes_back", "mode": "keep", "from": "11111111-1111-4111-8111-111111111111", "boot": "22222222-2222-4222-8222-222222222222", "owner": null, "until": "stop", "why": null, "socket": "/run/virtax/vmm/vmm-7f3a.sock"}
```

This is `docs/raised/mch_comes_back.json`, and `docs/raised/mch_refused.json` is one of a machine that is refused. The worker's own tests read both (`the_files_shown_to_whoever_writes_them_are_read_as_they_are_meant`).

| field | what |
|---|---|
| `machine` | the machine's id as virtax has it (`vx machine get`, field `id`), the same as in the file's name |
| `mode` | `keep` or `strict`, see below; one with another word is not taken back |
| `from` | the boot id of the Linux that ended, as its `/proc/sys/kernel/random/boot_id` said: 36 characters, no line end. Never empty, and never the same as `boot` |
| `boot` | the boot id of the Linux that brings the machine back, from the same place |
| `owner` | `null`. A number is an owner's number, which this worker does not know: it does not take that machine back |
| `until` | what frees the machine for a start from its disks when it did not come back: `stop`, a person stops it; `reset`, a person stops it and the server has gone through its firmware |
| `why` | why it was not brought back, in words for a person; `null` while that is not known |
| `handed_out` | `true` when the machine's state had been handed out for a move before its Linux ended, so that it may have run on another server since. Else the field is left out |
| `socket` | the socket of the monitor it is brought back in, by its whole path, or `null`. It has to lie in the folder where the worker looks for its monitors, `/run/virtax/vmm`, with a name like `vmm-<any word>.sock`, and never one that begins with `vmm.`, as the worker names its own; with `null` the worker ends a monitor there that has no machine yet, or uses it for another one |

## Who writes it, and when

1. For every machine that was kept and had not stayed down since an earlier crash, before the first one is restored and before anything can refuse: the file with `why` empty. Written beside its place under another ending than `.json`, synced, renamed, and the folder synced.
2. A machine that is refused: the same file with `why`, and with `until` at `stop`. Nothing in this build writes `reset`: it is for a processor of the Linux that ended and did not stop, and then the second Linux goes on with no machine and restarts the server (`raise/first`). The worker obeys `reset` in a file that has it, and takes one that does not read for such a file.
3. Only the worker takes a file away. It gives the file the ending `.taking` first, reads it once more and then removes it, so a refusal that is written at that moment stays. A `.taking` file that a worker left behind counts as the machine's file again, unless there is a newer one.

## What the worker does with it

| what it finds | what it does |
|---|---|
| the machine runs, and it is the one of the file | takes it back: no start, no question to the machine, the monitor counts its starts on. The file goes once the cluster has agreed that the machine runs on this server |
| the machine runs, and the cluster has it on another server by now | ends it, writes that into its log, and takes the file away. The other server speaks for the machine, so nothing is told to the cluster. That this worker has said before that the machine runs here changes nothing: only what the cluster agreed counts |
| the machine stands still, its file has `handed_out`, the cluster has it on this server, and tells that it was on no other server since | leaves it still until the cluster has agreed that the move is called off. Then it goes on. If the move was agreed first, it is ended |
| the same, or no monitor has it any more, and the cluster has it on this server but does not tell that | ends it, because its disks may be newer than the memory that came back here, and takes the file away. The machine then starts from its disks, as one that was brought back (`vx machine back`) or stopped and started here. One with the label `recovery=strict` that was brought back stands still until it was stopped |
| the monitor ended the machine because its storage server refused one of its disks, and the cluster still has it here | does not start it from its disks, also not after a restart of the worker. Its `waiting` text says why, until a person stops it. This is so with and without a file |
| the machine runs, and something does not fit | leaves it running and does nothing for it but a stop, and with `until` at `reset` not even that before the reset. To whoever asks whether the machine runs here it says that it cannot tell |
| the machine runs, and the worker before had written down that it is over for good and had not ended it yet | ends it. It stands still until a person stops it. This is so with and without a file |
| a monitor that waits for the machine's state, or the one at `socket` that has no machine yet | leaves it alone and looks again. When a person has stopped the machine and nothing came for 30 seconds, it ends that monitor, and the machine is free for a start from its disks <!-- not a result: a setting of the worker --> |
| a file that does not read, and a monitor that has no machine yet and that no other file names | leaves that monitor alone and looks again: it may be the one of this machine. The machine is told so. A monitor whose name begins with `vmm.` is one that a worker started, and after a restart through the firmware no monitor brings a machine back. With those it does what it does with every monitor that no file names: it ends them, or uses them for another machine |
| a monitor that runs on and whose socket's file is gone | names its process; neither ends it nor starts a second one |
| a monitor that listens at `socket` only after the worker started | finds it at its next look, 5 seconds later at most <!-- not a result: how often the worker looks --> |
| a monitor at `socket` that does not say which machine it has | asks it again at each look. Until then nothing is done for the machine and nothing of it is let go, and its `waiting` text names the monitor |
| the same, and the cluster has the machine on another server by now, or not at all | ends that monitor by its process, without an answer. The file goes once the process is gone |
| the file was written anew while the worker looked at the machine | leaves the file and looks again |
| no monitor yet, and `why` is still empty in the Linux of now | says that the machine is being brought back and does nothing for it, no stop either. To whoever asks whether the machine runs here it says that it cannot tell |
| no monitor any more, and `why` is still empty | the same as in the next row. That the monitor was there the worker writes down beside the file, in `<the machine's id>.came` with the boot id of now, also for the worker after it |
| no monitor | does not start the machine: not later, not after a restart of the worker or of the control, not when it is asked to hibernate or to move it |
| no monitor, and the server's firmware started the Linux of now after the one that `boot` names | the comeback ended with that Linux and nothing is left of the machine. One with mode `keep` and without the label is started from its disks, as without a file, and its `waiting` text says so with the reason; so is one with `until` `reset`, since no processor of before runs any more. One with mode `strict` or the label waits until a person stops it. One that was only on its way to this server is left to the server that it comes from |

That a machine was on no other server since its state was handed out shows by two things together. It is `running` or `paused` here and does not arrive: a stop, a hibernation and a move back to this server all show there until this worker says that it runs. And the last call-off that the cluster has of the machine is none, or the one that this worker had written into its own record while the machine was here. An agreed move takes that word away, and one that is undone leaves another one, also when the machine is ordered to move again (`last_off` in `virtax/cluster/src/apply.rs`). A call-off is told from another one by its time. A word without a time never counts as the same.

So some machines are ended though they were nowhere else: one whose move was undone before, and that was not moved, stopped or hibernated since; one whose server crashes in the moment after a call-off, before the worker has written that down; and each one in a cluster that is below the ninth rules, whose word does not tell it.

"The one of the file" means: the mode is one of the two, `boot` is this Linux, `from` is another one, `owner` and `why` are `null`, `socket` is `null` or the one of the monitor that has it, and each memory region that the worker's own record had for the machine is in the host module under its name with the layer it had, and is no other machine's.

Where the worker leaves a machine of this server alone or does not start it, the reason is the machine's `waiting` text, together with what a person can do. The machine stays `running` for the cluster, on this server, with its disks held here. So no other server starts it.

A person who stops the machine gives up what it had in its memory. When the cluster has the stop, the worker takes the file away, and with it what is kept of the machine, and a later start is an ordinary one from the disks. With `until` at `reset` the stop waits until the server was restarted through its firmware. A file that does not read counts as `reset`.

## When there is no file

A server that lost its power, that restarted through its firmware or whose second Linux gave up comes back with none of its machines. Where the server's memory was emptied by that, the files are gone with it. On a server whose memory outlives such a restart they are still there, and count as the last row of the table above says. And a machine that ran without protection has none. The worker sees such machines by itself: `/var/lib/virtax/worker/ended.json` holds the boot id of the Linux it ran in last. When that is another one now, each machine in its record `held.json` that does not run ended with that Linux (`virtax/worker/bin/src/work/again.rs`).

| the machine | what the worker does |
|---|---|
| has no label, mode `keep` | starts it from its disks, as virtax does. Its `waiting` text says "started again from its disks: <why>, <when>" for as long as it runs in that monitor on that server |
| has the label `recovery=strict` | does not start it. Its `waiting` text says why, until a person stops it. After that a start is an ordinary one |

The label is read when the worker finds that the machine ended. Taking it away later frees nothing; adding it to a machine that was not started yet counts. A machine whose start was under way when the Linux ended counts as one that ran. While a server's Linux goes on, the label changes nothing here.

A worker that was started again knows two things only later: what the cluster agreed meanwhile, and what each monitor here holds. But for the two steps named below, it takes each step that cannot be undone only once it knows both for the machine in question (`virtax/worker/bin/src/work/known.rs`). Such steps are to start, stop, pause, resume, change, move or save a machine, to end a monitor, to let a disk or a memory region go and to take a file away.

- The view of the cluster may be older than what the cluster agreed: from before the machine came here, was started or got its label. It counts once the cluster has taken in a first report of this worker. Until then what runs here runs on, and each machine that is to be otherwise says "not known yet: it waits for this server's view of the cluster to catch up". What other servers ask is answered: each request carries the position it was made at, and one from a later position than this view is refused.
- What this worker has said itself counts only once the cluster has taken it.
- A monitor that does not answer may still hold its machine. It counts as gone once its process is gone, and the process is the one that the kernel names for its socket.

Two steps do not wait. A monitor's own word that it ended its machine for good is written down at once, because it is lost with the monitor. And a monitor in which no machine ever ran is ended by what it says itself.

`VIRTAX_RAISED_ENDED=<file>` names a file on the server's own drive, not in what a reset empties: `/var/lib/virtax/raised/last.json`. Whoever gives up on the machines of a Linux leaves the reason there before the reset, as `{"boot": "<the boot id of the Linux that ended>", "utc": <seconds>, "why": "<the reason>"}`. When `boot` is the Linux that the worker ran in last, it adds the first line of `why` to both texts. Without that, the texts say only that the server's Linux ended and the machine was not brought back.

## How long a comeback waits, and for what

`raise-next` brings the machines back in the second Linux. The table has each thing it waits for before the last machine goes on, in this order. What it gave up is in `/run/raise/steps.txt` with the reason and the time.

| it waits for | at most | what happens then |
|---|---|---|
| each of the server's own drives, by its file system's id | 60 s; 3 s for the second drive of a RAID1 once one is there | no machine goes on, the server starts again and says which drive: virtax's programs are on it. With one drive of a RAID1 it goes on <!-- not a result: a limit in the program --> |
| `raise-net put`, the server's network. It waits up to 10 s for a card that its driver finds late | 20 s, and 0.2 s more for each tap, from when those drives are there | it is ended with all that it started. The machines go on without a network: `raise-next` makes their taps, each with a door at which everything that the machine sends is lost. Their connections are lost where the end that did not open them has to speak first, the others wait ([`LIMITS.md`](LIMITS.md)), and new ones work once virtax's worker has made its network anew and set up those taps. It does so once its view follows the cluster. A machine at whose tap no door can be put does not go on. The same when it fails or refuses <!-- not a result: a limit in the program --> |
| the end of `raise-net put` after that | 1 s | it is left alone: the kernel is stuck in what it asked for <!-- not a result: a limit in the program --> |
| these taps, and after a network that came back those of a machine that it left out: `raise-net put` makes no tap for one that it is not sure of | 1 s | a machine whose tap is not up by then does not go on, with that reason <!-- not a result: a limit in the program --> |
| the storage server | not at all: it is started, and nothing waits for its answer. When its pool is behind the network it starts after that | a machine runs without it, and its requests to a disk wait |
| a monitor, from its start until it has taken a machine back | 30 s for each machine | this machine does not go on, its monitor is ended, the others go on <!-- not a result: a limit in the program --> |
| a machine's taps, and the word that it is over with the network | 30 s longer than `raise-net put` may take | a machine whose taps are up goes on, another one does not <!-- not a result: a limit in the program --> |
| the monitor's answer that it has the machine's devices | 30 s | as for its start <!-- not a result: a limit in the program --> |
| the monitor's answer that the machine runs | 30 s | as for its start <!-- not a result: a limit in the program --> |
| the disks of a machine that runs | 1 s | the machine runs on and its requests to these disks wait. The step has the last line of its monitor's log. The monitor writes there what a disk waits for, once for each disk and again when that is another reason. Nothing here waits longer, because a storage server that ended is started again by the server's own system, which starts after this program <!-- not a result: a limit in the program --> |

The steps say of a machine that it `goes on` when it runs and each of its disks is attached. One that runs before that has a line of its own, `runs, and waits for its disks`, with their names. When some are still missing after one second, a second line names those. `went.json` and `raise status` take the names from the first line alone, so they can name a disk that was back already ([a fault of this build](LIMITS.md#what-is-written-down-of-a-crash-and-what-raise-status-sees)). When the storage server says that a disk is not this server's any more, the monitor ends the machine again, and its last line is `does NOT go on: it ran again, and was ended`, with the reason. That can still happen after the steps have ended, and then the worker's text about the machine has the reason. The server does not start again for such a machine, because that would bring nothing back. A machine that stood still at the crash `is back, and stands still`: its disks are attached when it is told to run.

After the last machine it still waits for `raise-net end` (as long as for `put`, and then says so), for the server's other processors, where the kernel itself gives each one up, and at most 2 s more for this start's list of the network (`raise-net take <file> after-put`, begun once those connections are ended). The server's own system starts after all three. <!-- not a result: the bounds in raise/next/src/main.rs -->

One thing has no limit here: a call into the kernel that does not come back, such as a read from a drive that is there and does not answer. `raise-first` waits for this program, and that has one.

## What of the server's own system does not run in the second Linux

One program: cloud-init. The first program has put the network back before the server's own system starts, and cloud-init would set it up anew by asking the provider, and take the routes away on the way. `raise arm` puts `cloud-init=disabled` on the kernel line of the second Linux, and there alone. The other programs of the server start as after a restart. One of them waits for less: `systemd-networkd-wait-online` is content with any card that has an address, and gives up after 15 seconds, because the names it would wait for can be gone (`raise/install/any-card.conf`). <!-- not a result: a setting of the installer -->

## What is written down of a crash, and of what would be lost in one

| file | who writes it, and when | what is in it |
|---|---|---|
| `/keep/raise/wakes.jsonl` | the first program of the second Linux, when its checks are done and before anything goes on. A line for each crash after which every processor stopped: `/keep` is not opened beside one that still runs <!-- not a result: what the program does --> | what it found, `went_on` for whether every check passed, and `reasons` when not; `unclear`, why nothing says what ended the dead Linux, so that a person looks at the hardware, `null` when it is known; `looked_us`, how many microseconds the look at that took |
| `/keep/raise/went.json` | the same program, when `raise-next` has ended or was given up. The newest crash alone | `boot`, the Linux that ended; `machines`, those that go on; `refused`, the others with why; `waits`, which disks were not attached yet to the ones that run, by the first word about each, and only there when some were not; `network`, whether it came back, `null` when there was none to bring back; `ended`, why the server starts again after all, `null` when it does not |
| `/keep/raise/crashes.jsonl` | `raise-next`, on a server that can keep machines, before the guilty one goes on. A line for each crash after which this program runs, the last 100 <!-- not a result: what the program does --> | `utc` and `boot` of the Linux that ended; `machine`, the one that its crashed processor was at work for, `null` when none is known |
| `/keep/raise/words.json` | the same program, before the dead Linux' memory is given away. The newest crash alone, for root only | `boot`; `reason`, the line that says what it died of, after an Oops with "a fault of its own (Oops)" before it, `null` when there is none; `lines`, the end of its log |
| `/run/raise/cards` | the first program of the second Linux | the cards that had the bus in the dead Linux, from the loader's list: `raise grow` resets those that have no driver here |
| `/run/raise/left.json` | the same program puts it there, `raise grow` adds to it, and each load takes it along into the next Linux | the memory that stays unused until the server is restarted: `at`, `bytes`, `why`, and `by`, the Linux that left it. `free` names the pieces of it that nothing is in. `raise grow` takes such a piece later, when it gets the rest of the block too, and looks there for the low part of the next second Linux |
| `/run/raise/grow.json` | `raise grow`, when it is done | what this Linux has now, what stayed away and why, and the time of each step; `reasons` why no second Linux waits, empty when one does |
| `/var/lib/virtax/raised/last.json` | the same program, before the server starts again | see above |
| `/run/raise/server.json` | `raise` at each `loaded`, `status`, `arm`, `disarm`, `grow` (not with `--early`) and `watch`, and so once a minute | `boot`, the Linux of now; `at_ms`, when that was, in milliseconds since its start; `lacks`, a line for each reason why a crash now would end what the server keeps. Empty means that none is known. `restart`, whether only a restart of the server ends them: that is so in a Linux that woke after a crash, has no place for a second one, and in which `raise grow` is not at work on one. When nothing has changed since the last look at everything, `watch` says the same again with the new time, unless somebody else has said something since |
| `/run/raise/looked.json` | `raise watch`, before and after it looks at everything, and when a look has found a change that means nothing or has done a part of the look of each day | `marks`, how all that leaves a mark was right after that, so that the next looks see whether something has changed; `doubt`, why these and the answer that was found may not belong together, as after a look that did not come to its end, and then the next look is one at everything; `due_ms`, from when on all is looked at again without a reason, in milliseconds since the start, and `parts`, how much of that is done; `looks`, how many of these looks there were and why the last one was made, which `raise status` shows too |
| `/run/raise/watched` | `raise watch`, when a look begins and when it has come to its end, and `arm.sh now` at its end | that time, in milliseconds since this Linux started |
| `/run/raise/looking` | `raise watch`. It is there from the first look that begins until one comes to its end | when that first one began. One that is cut off leaves it there |
| `/run/raise/followed` | the `raise-net follow` of `raise-net.service`, each time that it found the list of the network right or wrote a new one, and at most once in 5 s <!-- not a result: an interval set in raise/net/src/follow.rs --> | the time from before it looked, in milliseconds since this Linux started. Whoever reads it needs not hold the whole network against the list once more. It goes away when that program begins and when it cannot make the list right. It does not say that a second Linux could read this server's memory: `raise-net status` tries that |

The kept disk is made anew at a start before which its memory was lost: after a power cut, or where the firmware clears it. So `arm.sh remember` copies `wakes.jsonl`, `went.json` and `words.json` to `/var/lib/raise` when the server's own system starts in the second Linux, and `arm.sh watch` at the first look after one of them has changed. The first is a unit of its own, `raise-remember.service`: after 60 seconds systemd begins to end it, <!-- not a result: a limit in the unit --> and the watchdog for a restart that hangs does not wait for it. A program that waits for a drive that hangs can last longer than that. Lines that are there stay. `raise status` reads both places.

`raise status` puts those in `/keep` and `last.json` together for the newest crash. Passed checks without the second file are no comeback, and it says that nothing is written down of how it went on. A file that does not read is named.

The answer is only as good as the last look. On an installed server `raise-watch.timer` looks a minute after its last look has ended, and `raise` counts it as a reason of its own when none has begun for ten minutes, or when none of those that began has come to its end for that long. A check of another program that gives no answer within 20 seconds is a reason too, and within 60 in the look of each day, which works behind all others; to make an image can take longer. <!-- not a result: limits in the program --> Most looks only ask whether something has changed since the last look at everything, and the one program that they start is `raise-next check`: with which drives the server's own system comes back, or why it would not (`raise/arm/src/watch.rs`). After a machine has come or gone they start one more, and `raise-net status` when its tables are other ones or its list was not looked after for a minute. <!-- not a result: a limit in the program --> When the drives or the drivers are other ones than the image was made from, an hour after the last one a new one is made. It counts as made only when it was compared with the one that is there or has taken its place (`/run/raise/made`). When whoever makes it ends without a word, that is a reason, and it is tried again after ten minutes. <!-- not a result: limits in the program --> An answer that is older than five minutes is not said again before everything was looked at. <!-- not a result: a limit in the program --> When five looks at everything came in less than half an hour, `raise status` says so and names what changes. <!-- not a result: limits in the program -->

Whoever reads `server.json` must take each of these for a reason too: the file is missing or does not read, `boot` is another Linux, `at_ms` is more than five minutes ago or still to come, or `/sys/kernel/kexec_crash_loaded` is not 1. <!-- not a result: a limit for who reads it --> The steps of `raise-next` with their times are in `/run/raise/steps.txt` and in the journal of the second Linux. When it ends badly it writes why into `/run/raise/why`. `raise-first` hands that on as one line of 4000 bytes at most, with how the program ended behind it, to the console, `went.json` and `last.json`. <!-- not a result: a limit of mine -->

## How long the first program of the second Linux waits

`raise-first` runs before and around `raise-next`. The table has each thing it waits for. It says on every console what it gave up.

| it waits for | at most | what happens then |
|---|---|---|
| a console that takes no line | not at all; 0.5 s before the server's own system starts or the server starts again | the rest of what it had for that console is lost there <!-- not a result: a limit in the program --> |
| the end of `raise-next`, which `raise-net put`, the drives and every machine are part of | 180 s, and 0.2 s more for each folder in `/keep/machines` | when a machine goes on already, the server's own system starts beside it and `raise-next` is left where it is. When none does, the server starts again. It is the same when `raise-next` ends badly or is killed. Whether a machine goes on is not read from the steps, because `raise-next` can be killed before it has written one down: a second start of it, `raise-next living`, asks each monitor <!-- not a result: a limit in the program --> |
| the answers of the monitors to that question | 10 s | each machine counts whose monitor takes a connection, so the server does not start again over a machine that may run <!-- not a result: a limit in the program --> |
| the server's own drive, for the reason that it leaves there | 10 s until it is mounted, 10 s until the file is written | the server starts again without it, and the worker's texts say only that the server's Linux ended <!-- not a result: a limit in the program --> |
| every drive, for what is still to be written | 10 s | the server starts again <!-- not a result: a limit in the program --> |
| a kernel module that it loads, a card that it takes off the bus | no limit of mine: the kernel's | it runs before anything else, so no machine goes on before it is done |
| the restart of the server | two minutes, when the server has a watchdog of the hardware that this program knows: it starts it before it asks for the restart | the watchdog restarts the server. Without one a driver that hangs there is ended by a person who presses reset <!-- not a result: a setting in the program --> |

What a machine loses when a comeback ends in a restart, for example because a drive hangs: what it had in its memory and had not flushed to its disk, and its connections. It is as after a power cut. An ordinary machine starts again from its disks, and its `waiting` text says so. One with `recovery=strict` waits for a person.
