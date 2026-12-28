# One round, and who decides about it

To ask both judges about one folder yourself, from the root of the repository:

    python3 tests/rounds/record.py results/witness-checks/1-panic

It needs Linux, Python 3.12 and Go, and no server. Each judge answers with one line: its verdict and its
reasons. The folder can be one that was recorded (like this one) or a packed one (results/run-plain).
It is only read.

The judges change with time, and a round of an older form counts for nothing today. Each round names the
commit it was made with and the hash of each program that it used. To ask the judges of that commit:

    python3 tests/rounds/record.py --then results/witness-checks/1-panic

Only a commit of this repository's own history is taken, so a round that somebody sends cannot bring a
program of its own. Some rounds name a commit by the id that it had before I published it. The program looks up its
id here in [COMMITS.md](../../docs/COMMITS.md), and says so. The hashes say which programs the round used. They do not prove who made it. Rounds
from before form 5 do not name all of them and are refused.

To ask about all crashes of a series that are kept, and to count them:

    python3 tests/rounds/again.py results/vx

Every order to crash counts, from the moment the caller wrote it down (`dispatch`). If the server did not come
back or the caller broke off, the machine did not go on. It went on only if both judges say PASS, `run.py`
counted the round (`hits`, both searches of its files), and it went without help by hand. Crashes that were set aside
count too, unless their files are of an older form and show no failure. One number is of one kind of server, one
virtax, one build of ours and one commit, and has their beginnings in its name. The same crash in two folders is
an error, and so is a folder that its run's plan does not know.

`run.py` writes each order to crash into a list before it gives it: `results/orders.jsonl`, or the file that
`AYW_ORDERS` names. The lists of all computers that gave such orders belong into the folder of the series, as its
`orders.jsonl`. An order whose files are not there counts as a machine that did not go on, and from form 6 on a crash
that is not in the list is an error. Of rounds of form 5 there is no list, so a run that was not put here is not seen.

A caller outside the test server opens two TCP connections to a guest and numbers its requests. (The
guest opens the second one itself, so it has to be able to reach the caller: one behind a home router gets
INCOMPLETE `guest_error`.) Then
something happens to the server: nothing (`live`), a restart of the guest (`restart`) or a crash of
the whole server (`panic`). Two more rounds have no crash and a guest that does not answer: all its
processors stand still (`stopped`), or its old connections bring nothing more (`cut`). The caller goes
on with the numbers on the same two connections and writes down everything it asked and heard.

Two judges read these files afterwards: `judge.py` and `recheck.go`. They hold the same checks under
the same names and were written one after the other in two languages, so that a mistake in one of them
shows as a disagreement. The verdict that the caller itself wrote down is no input for them.

The form below is schema 6. What a round of form 5 does not have stands under "Two forms", and one in a
form before that is INCOMPLETE: its reason `recorded_before_form_5` says that this is no fault of the
round. A later need gets a new field. `test_form.py` compares the tables here with real files,
in both directions.

## When a crash round passes

Every point has to be shown by files of the round. One point violated: FAIL with its name. One point
not measured, or its file missing or empty: INCOMPLETE with its name. No switch turns a point off.

The bars stand in `bars.json`: what has to be shown, the four limits, what counts as caught for each
planted fault, and what is only measured. Both judges read their limits from there and hold none of
their own. `plan.sha256` has its hash, so none of them moves by accident, and `test_bars.py` moves each
one and looks whether both judges follow.

<!-- made by tests/rounds/bars.py readme -->

|  | What has to be shown | Checks | FAIL | INCOMPLETE |
| --- | --- | --- | --- | --- |
| 1 | The planted crash is on this server's console. A second kernel started after it with the record of the crash, and the server has another boot ID. It is known which kernel that was, and it runs for less time than has passed since the order to crash. Just before it this server said the random name of the round on the same console. Where virtax's worker was started again before the crash, it was another start of it, after the old connections were open. | `crash` `worker` `taken_over` | `server_crashed_again` `same_kernel` `started_before_the_crash` `times_disagree` | `missing_crash` `missing_planted_line` `missing_crash_record` `missing_second_linux` `missing_uptime` `missing_worker` `missing_worker_restart` |
| 2 | When the server stopped, a request of the caller was on its way, or a line that the guest had been asked for, and it came through when the machine went on. `met_by` says which of the two. The caller asked without a pause from the order to crash until another Linux was there. | `requests` |  | `no_request_met_the_crash` `answer_read_late` `missing_crash_times` |
| 3 | The old connections carry replies to what was asked when another Linux was there. No number is missing, doubled or wrong. Each reply is signed with a secret that lies only in the guest's memory. For the caller's own Linux it was one and the same connection all the time, each of the two: open, between the same ends, and with every byte of each question and each answer counted once. The two are not one that is told twice. Where the caller may read packets, what was on the wire says the same: one opening, no reset, no closing, and every byte. | `numbers` `replies` `proofs` `word` `stream` `carried` `one_connection` `every_packet` | `out_of_order` `chain_or_challenge` `reverse_sequence` `clock_not_advancing` `times_disagree` `guest_fields` `wrong_word` `guest_silent` `connection_silent` `connection_reset` `connection_closed` `other_connection` `counters_went_back` `bytes_unaccounted` `guest_error` `oversized_reply` `extra_reply` `reconnected` `reconnect` `shell_challenge` `malformed_reply` `original_connection_lost` | `missing_tcp` `missing_one_connection` `missing_every_packet` `missing_numbers` `missing_replies` `missing_proofs` `missing_verifier` `missing_word` `missing_stream` `no_reply_after_crash` |
| 4 | The guest spoke by itself on the old connection, with a line made when another Linux was there. | `spoke` | `wrong_pulse` | `unproven_pulse` |
| 5 | It is the same life of the guest: same boot ID, same secret, same count of starts. virtax has the same record of the machine. | `same_guest` `starts` | `guest_restarted` `identity_changed` `machine_started_again` `machine_changed` | `missing_same_guest` `missing_starts` `missing_machine` |
| 6 | A new connection finds the same guest in the end, and the checks of 5, 7, 8 and 9 find it well there too. If one was answered right after the crash, beside the old ones, it was by the same guest. | `new_connection` | `guest_restarted` `identity_changed` `wrong_word` | `missing_inspection` `missing_new_connection` |
| 7 | Every processor of the guest ran again, and a timer that was bound to it started and fired. There are as many as the machine was made with. On the new connection both are later than at the last question on the old one. | `processors` | `processor_stalled` `timer_stalled` `processors_changed` `guest_kernel` | `missing_processors` `missing_timers` `missing_kernel` `missing_devices` |
| 8 | Every write that was confirmed before is on the disk: the guest looked each time before it wrote the next one, and a new connection looked once more in the end. A new one was taken, confirmed and read back. | `disk` | `disk_lost_writes` `disk_readback` | `missing_disk` |
| 9 | The host's end of the guest's serial port showed a new line after the crash. | `console` | `console_stalled` | `missing_console` |
| 10 | The server did not die by itself, see docs/ASSUMPTIONS.md. This is asked before all others, and a round in which it did is INVALID. |  | `server_fault` | `unchecked_server` |
|  | The files themselves are whole, of this form, from one server and one planned round, and in order. | `files` `events` `server` `provenance` `questions` `order` `closing` | `step_twice` `guest_error` `reconnect` `times_disagree` `chain_or_challenge` `server_replaced` `server_restarted` | `missing_meta` `missing_server` `missing_listener` `missing_trial` `missing_boundary` `missing_stream` `missing_questions` `unexpected_step` `other_virtax` `missing_provenance` `other_server` `changed_tree` `other_programs` `event_not_observed` |

| Limit |  | What it means |
| --- | --- | --- |
| `recovery_ms` | 120,000 | What a request gets that is on its way when the server dies. One that waited for longer counts as never answered, and the round is FAIL `guest_silent` or `connection_silent`. |
| `rest_ms` | 500 | The caller sends its next request sooner than this after an answer. If it rested for longer around the crash, nothing was on its way, and the round is INCOMPLETE. |
| `timer_ms` | 10 | A timer that was bound to a processor of the guest fired this long after its start, or later. One that shows less did not run. |
| `connections` | 2 | One was opened by the caller, one by the guest. Both have to live on. |

| Case | What is done | Caught if the round is | with one of | and never with |
| --- | --- | --- | --- | --- |
| `live` | Nothing happens to the server. A judge that finds a crash here is wrong. | PASS `no_crash_continuous` |  |  |
| `restart` | virtax restarts the machine in good order. Its memory and its connections are gone, its disk stays. | FAIL `guest_restarted` | `connection_reset` `connection_closed` | `disk_lost_writes` |
| `panic` | The server's Linux crashes, with virtax alone on it. | FAIL `guest_restarted` | `connection_reset` `connection_closed` |  |
| `panic` | The server's Linux crashes, with our second Linux asleep on it. | PASS `crash_survived` |  |  |
| `stopped` | The program in the guest is stopped. The server is well. | FAIL `guest_silent` |  |  |
| `cut` | The old connections bring nothing more. The guest is well, and a new connection finds it. | FAIL `connection_silent` |  |  |

| Only measured | What it says |
| --- | --- |
| `silence_ms` | For how long the caller heard nothing around the crash. No round fails because this is long, as long as the answer comes within `recovery_ms`. |
| `waited_ms` | For how long the request waited that met the crash. |
| `met_by` | Which of the two it was: a request, or a line that the guest was asked for. |
| `next_wait_ms` | The second longest wait after the order to crash. |
| `next_wait_at_ms` | When it began, counted from the order to crash. |
| `next_wait_by` | Which of the two it was. |
| `new_connection_ms` | How long after the order to crash a new connection had its first answer from the guest, or from a new start of it. The next try begins up to 0.4 s after the last one, so it can be that much too long. |
| `resent` | How many segments the caller's Linux sent once more. |
| `confirmed` | How many numbers the guest had confirmed. |
| `on_disk` | How many of those every later look at the disk found. That one is missing is judged by point 8. This says how many. |
| `worker_restarted_ms` | How long before the order to crash virtax's worker was started again and had found the machine. Only in a round of `--new-worker`. |

<!-- end of what bars.py made -->

A check that cannot read what it needs says `missing_` and its own name, and a file that is not there
`missing_` and the name of the file. A folder whose checksums do not fit is `wrong_checksum`.
`recheck.go` alone reads packed folders only, and calls one without checksums `not_packed`. That is no
sign of a change: `record.py` packs it.

All checks run, in the order of the list `CHECKS`, and every violation is named: after a crash of a
plain server `guest_restarted` and `disk_lost_writes` stand side by side. The one that is found
soonest stands in front. Only without any violation the gap that is found soonest is named.

A PASS has two names, so that one is not taken for the other. `crash_survived`: all ten points were
shown. `no_crash_continuous`: a `live` round, where nothing happened to the server and nothing is
shown about a crash. `restart`, `stopped` and `cut` can never be PASS.

These things need a word more:

- **Memory does not vouch for the disk.** After a takeover the guest's memory lives, and with it the
  copy that Linux keeps of each file. So the guest reads its file of numbers and its count of starts
  with O_DIRECT, past that copy. Each number fills a block of 4096 bytes, because two numbers in one
  block would write each other again. Which numbers have to be there follows from what the caller
  asked and what was answered to it, not from what the guest says. A number that was on its way and
  not confirmed may be there or not, and after an `arm` also the word of the guest that follows it.
  What is there has to be whole and in order, with nothing after the last one.
- **The first look counts.** A number that the disk lost could be written once more by the guest itself, and a look after
  that would find nothing wrong. So the guest reads the whole file before it writes the next number, each time, and says
  what it found (`found`). After a crash that look is older than anything written since, except for the one write that
  was on its way when the server stopped, and that one fills a block of its own. It stays in the files: a later look that
  finds more takes nothing back, and `on_disk` counts only numbers that every look after them found. The guest itself
  never writes a number twice: `work.py` has one place that writes them, at the end of the file and right after that look.
- **The crash has to meet a request.** The last line of a crashed server is not its end: the processor
  that prints it stops the others afterwards, and the guest answers until then. So the caller asks on
  until another Linux is there, and never waits more than 500 ms with its next number: no server
  crashes and comes back in so short a time. So the stop lies in the wait of a request, or of a line
  that the guest was asked for before (`arm`) and sends by itself. That wait is `waited_ms`, and
  `silence_ms` is the whole time in which the caller heard nothing. A pause of the caller counts for
  nothing once a request has waited longer than 500 ms and past the last line of the old Linux.
  tests/rounds/recorded holds three real rounds of a caller that stopped at that line: one met no
  request and has to be INCOMPLETE, though all was well afterwards. The other two met one.
- **The guest's own word has to be new.** The caller asks for it (`arm`) and the guest sends it 200 ms
  later, 20 ms while the server crashes. In a round in which the guest speaks first one was asked for
  before the event. A slow caller can begin to listen after that one was sent, and then it shows
  nothing about the time after the event. So the caller always asks for one more afterwards.
- **The caller's own Linux is a witness too.** The numbers on a connection could be right on another
  one that took its place. So after every answer the caller asks its Linux (TCP_INFO, no rights are
  needed) for the state of both connections and for what TCP counted. Both judges work out how many
  bytes each question and each answer has, and exactly these have to be sent and acknowledged. When a
  plain server is back, the new guest does not know the old connections and resets them. The caller
  waits for that, up to 60 s, and a crash of a plain server counts as a control only with it. How
  often Linux had to send something again (`resent`) is measured and told and never judged.
- **A real server is heard by another one.** A virtual server (`rig` is `qemu`) has the computer under it,
  which keeps its console and knows its process. A real one (`metal`) has no such computer. So another
  server takes its console over the network, and it has to be another one with a life of its own: another
  address, another host key, another boot ID, and the same boot ID all the time. The server itself is
  known by its address and its host key. Of both only a hash is written down. A line can get lost on the
  way, and then the round is INCOMPLETE, never more. All other points are the same for both kinds.
- **A lost answer of the server is no answer.** A server that has just crashed is busy. What it is asked after
  the crash it is asked again for up to 60 s when nothing comes back, and an answer is taken as it is. Its driver
  has 330 s to see it back with virtax, a real one as long as its watchdog has and 330 s more.
- **No crash without a second Linux.** With `--takeover` `run.py` asks the kernel of the server just before the
  order to crash whether a second Linux is loaded (`kexec_crash_loaded`). If not, the round ends there and no crash is
  ordered. A server on which machines came back has none until it was restarted in the usual way. So one call with
  several rounds needs a restart between them, or a call for each.
  Neither judge holds the image of the second Linux on the server's drive against the one that is loaded: `raise loaded`
  does that when `next.sh`, or `tests/metal/raise.sh` for a real one, makes the server ready.
- **A machine from before a restart of the worker.** With `--new-worker` `run.py` starts virtax's worker again before
  each order to crash. The machine runs on and the old connections are open by then, so what the crash meets is a
  machine that this worker did not start. The order goes out only after the new worker has said in its journal that it
  found the machine running. If it does not within 60 s, no crash is ordered.
- **What a plain server loses is counted.** `confirmed` is how many numbers were answered to the caller
  in this round, and `on_disk` how many of them a new connection found on the guest's disk after the
  event. An orderly restart has to keep them all, or the round does not count (`hits` 0).
- **Silence is a failure only with a server that is there.** The oldest request without an answer has
  to be 120 s old. After a crash the server has to have a new boot ID, without a crash still the same
  one. Before that the round is INCOMPLETE. `guest_silent`: a new connection found nothing either.
  `connection_silent`: it found the guest, and only the old connection is dead.
- **The expected verdict changes nothing.** It is written down with the plan of the round. Of a plain
  server a crash round has to be FAIL, that is the control.

`run.py` counts a round (`hits` 1) only if the event reached the guest and `by_hand` is empty.

## Before a series

What whoever starts a series has to have ready. The judges ask for all of it, and what is missing is seen only when the
crash is over: then the round is INCOMPLETE and the crash still counts.

1. **A clone without a change.** Start `run.py` from a new `git clone` of the commit that the series is about, not from a
   copy of its files and not from a tree in which somebody works (`changed_tree`, `missing_provenance`). What lies in
   `results/` is no change. Only the clone's own commits are looked up later, so it has to be one that everybody can get.
2. **One crash for each start of the server.** With `--takeover` a crash needs a second Linux that is loaded, and a server
   on which machines came back has none. So: start the server in the usual way, `next.sh placed <n>` for a virtual one, then
   one round. The next call goes on with `--from <number>`, and every call has a new name for `--run`. If none is loaded,
   `run.py` stops before the order to crash, and that is no round.
3. **The driver is the one of the clone.** `AYW_SERVER` can name another path, for example of the folder in which the
   servers were made. The file there has to be the same as `tests/qemu/server.sh` of the clone, or `tests/metal/server.sh`
   for a real server (`missing_provenance`). `AYW_SERVER_NUMBER` or `--server` says which server.
4. **The server can say what runs on it.** It needs virtax's `/etc/virtax/worker.toml`, of which only the name of the server
   is read (`other_server`), and with a second Linux `/usr/lib/raise/release` and `/run/raise/load.json`, which our
   installer and `raise` write. Each program of ours has to be the one of that list, on the drive and in what runs
   (`other_programs`).
5. **The list of orders comes along.** `run.py` writes each order to crash into `results/orders.jsonl`, or into the file that
   `AYW_ORDERS` names. Put the lists of all computers that gave orders for this series, one after the other, as
   `orders.jsonl` into the folder of the series, also when a run broke off. Without its order a crash is an error for
   `again.py`, and an order without its crash counts as a machine that did not go on.

6. **The computer under the server has memory and rest.** Start each round with `next.sh play <run> -- <command>`. If the
   command ends with 75 and says `NOT STARTED` or `NOT A RESULT`, that computer had no memory left. The round goes into
   the list of the orders with its reason, and `again.py` names it. After an order to crash that needs a line of that
   computer's kernel which says that it ended the server of this very round, or `run.py`. That line goes into the folder
   of the run (`kernel.txt`), without the name of the computer. **An order to crash our build counts all the same**, as one
   after which the machine did not go on: it can have been lost before the kernel ended the server. Only a round without
   an order is in no number, and one of virtax alone, because it would be a point for us. The round is not repeated in
   silence: order a new one with another name. Let no build and no other large program run there for the time of the series.
   This holds since 24 December 2026 and changed no earlier number: no list that is kept here has such an order.

Say before the first round how many there will be, and show all of them.

## What a silence is made of

`two_seconds.py results/rented-2` takes the silence of each crash of a series on a real server apart: how long until the second Linux
ran, until its network was there, until the machine went on and until the caller had an answer. It reads the steps that the
server wrote down (`kept.txt`), the caller's own files, its packets and a ping that ran beside the round. The silence itself is the
one of the judges, and this program is none. It ends with an error when a step is missing or when the clock of the server and that
of the caller do not fit. `docs/NUMBERS.md` has the table.

`row_waits.py results/rented-7/row` is for a row of crashes with no restart in between. It says when the caller's Linux sent
the waiting question again, which of these repeats was answered, and the steps of each comeback. The two are on clocks of their
own, and it does not put them on one.

## Two forms

The files of a round are of form 6 today. The judges take those of form 5 too, and each of them says which it is
(`schema`). The rounds of 24 December 2026 are of form 5. What follows was not asked of them, and a PASS of one
of them does not say it:

- They have no packets and neither `stream.packets` nor `stream.linux`. That their two connections were never
  closed and never reset, and that no byte is missing, is shown there only by what the caller's Linux counted on
  each of them. A reader cannot look it up in the packets.
- Virtax could give no answer about the machine after the crash (`after.phase` is `unknown`), and the round could
  pass all the same. In form 6 it is INCOMPLETE `missing_machine`, so read `after` in their meta.json. Virtax
  was also asked only once, and a machine that it did not call `running` in that moment was a FAIL.
- It said which commit and which build of ours it was, and only the hashes of our scripts. A judge did not look at
  them. In form 6 there is the hash of each program on the server, and both judges want it: the tree has to be a
  commit without a change (`changed_tree`), and with a second Linux each program of the release has to be the one of
  its list, on the drive and in what runs (`other_programs`). The hashes come from the round itself. They show what
  it says it used, and an honest mistake is found by them, not a forged round.
- It did not say on which server the machine ran, only that virtax named one. In form 6 that has to be the server
  that the round is about, or it is INCOMPLETE `other_server`: with three servers the machine could run on one of
  the other two.
- Their cases.json is only the line of the round itself, taken out of its meta.json when it was packed. In form 6 it is
  the plan of the whole run, from before its first round, and the round has to be in it.
- How many bytes came in with each answer was held only against what the guest said on the connection that it had
  opened. In form 6 the length of the answer on the caller's own one is worked out too, and the two have to be two:
  other sockets, other ends.
- What the new connection says of the processors, of their timers and of the starts was judged by itself. In form 6 the
  processors have to have gone on from the last `challenge`, and `inspection.starts` counts too, not only
  `inspection.devices.starts`.
- The guest looked at its file of numbers only with `challenge`, after some more numbers were written, and there is no
  `found`. If it had written a lost number again by itself, they would not show it. The marker on the disk that a new
  connection told was the one that the program had read when it started.
- The number of the round said who speaks first, not its seed. Of rounds that were each played by a call of
  their own, all with number 1, all have the same order.

## events.jsonl

One line for each step, in the order in which they happened. In a run folder it is `witness.jsonl`.

| Field | Meaning |
|---|---|
| `t_ms` | Milliseconds since the caller began, on its own clock (CLOCK_MONOTONIC_RAW). All `t_ms` of a round are of this clock. |
| `step` `text` | The name of the step, twice. The page of the project shows `text`. |
| `count` | The last number that was answered by then, or null. |
| `server` | The number of the test server if the step is about it, else 0. |
| `line` `file` `kind` | Where this line stands: its number, `events.jsonl` and `witness`. |
| `data` | What belongs to the step, see the rows below. |
| `open` | Both connections are there and the guest said who it is. |
| `open.boot` `open.pid` `open.start_ticks` `open.build` `open.disk` `open.shell_hash` `open.ram_hash` | The guest's identity: boot ID, its shell's number and start time, the hash of its program, of a marker on its disk, and of two secrets in its memory (one in the shell, one on a tmpfs). The marker is read from the disk for each new connection, and an answer on an old one repeats what it was when the program started. In rounds of form 5 a new connection got it from the program's memory too. |
| `open.session` | A random number of the caller, the start of the chain. |
| `open.first` | Who speaks next after the event: `caller` or `guest`. |
| `open.streams` | 2: one connection from the caller to the guest and one back. |
| `open.cpus` | How many processors the guest has. |
| `open.starts` | How often the guest's program was started on this disk. virtax keeps no such count. |
| `open.word_ok` | The guest proved that it knows the word that it was told before the round. The word and its hash are in no file. Null: no word was chosen. |
| `worker_restarted` | Only with `--new-worker`: virtax's worker was started again, and the new one has found the machine. |
| `worker_restarted.before` `worker_restarted.after` | The two starts of the worker, by the names that systemd gave them (`InvocationID`). |
| `boundary` | From here on the event happens. |
| `boundary.case` `boundary.seed` `boundary.event_id` | Which event, from which seed, and the round's own random name. |
| `dispatch` | Just before the server is told to crash. |
| `dispatch.server` `dispatch.event_id` | The server and the round. |
| `dispatch.offset` | The length of the server's console by then. Older lines count for nothing. |
| `panic` | The crash was seen on the console. |
| `panic.asked_ns` `panic.asked_ms` | When the order to crash went out, on the computer's clock and as `t_ms`. |
| `panic.seen_ms` | When the caller knew of the crash. This is not the moment in which the server died: it answers after `asked_ms`, and even a while after its last line. |
| `panic.seen_by` | `driver`: the server driver waited for the line and told at once, within about 0.1 s. `search`: it did not, the caller found the line later, and `seen_ms` is only a latest time. |
| `panic.line` `panic.console` | The line that shows it, and the file that has it. |
| `panic.console_from` | Where on the console the search began. |
| `panic.hits` | How many planted crashes were found. |
| `panic.planted` | How it was planted: `sysrq`. |
| `panic.clock_source` | Who took `asked_ns`: the server driver, or the caller at `dispatch`. |
| `panic.server` `panic.event_id` | The server and the round. |
| `silenced` | Without a crash: from here on no answer can come. |
| `silenced.what` | `guest`: the process that runs the guest was stopped. `connection`: the caller's own Linux drops what comes in on the two old connections. |
| `silenced.server` `silenced.event_id` | The server and the round. |
| `second_linux` | A Linux runs that has the memory of a crashed one (/proc/vmcore). |
| `second_linux.release` `second_linux.build` `second_linux.boot` | Which one: `uname -r`, `uname -v` and its boot ID. |
| `second_linux.up_ms` | How long it ran by then, by its own /proc/uptime. |
| `second_linux.server` `second_linux.event_id` | The server and the round. |
| `kernel_changed` | The server answers with another boot ID. |
| `kernel_changed.before` `kernel_changed.after` | Both boot IDs. |
| `kernel_changed.up_ms` | How long the Linux that answers now ran by then, by its own /proc/uptime. |
| `kernel_changed.server` `kernel_changed.event_id` | The server and the round. |
| `unfinished` | A request got only a part of its answer, or one that is wrong in its form. Without this step nothing came, or the whole answer is in guest.jsonl. |
| `unfinished.count` | The number of the request. |
| `unfinished.from_caller` `unfinished.from_guest` | What was heard on the connection that the caller opened, and on the one that the guest opened. null: nothing. Of a line that broke off only its length is given. The guest's answer about the word is left out. |
| `traffic_stopped` | The numbered requests around the crash ended: another Linux was there and answered one more of them, or the connections were lost. |
| `traffic_stopped.reason` | `answered`, `new_start` if another start of the guest was found, or the kind of error. |
| `new_connection` | After a crash: the first answer of the guest on a new connection, beside the two old ones. A small question that the guest writes nothing for. The caller begins to ask half a second after `panic.seen_ms`, when the old Linux cannot answer any more, and tries again until there is an answer. Without this step there was none. Rounds of form 5 do not have it. |
| `new_connection.began_ms` `new_connection.answered_ms` | When the try that was answered began, and when its answer was there. |
| `new_connection.tries` | How many there were, with that one. Each waits up to 0.3 s for the connection and 2 s for the answer, and 0.05 s lie between two. |
| `new_connection.boot` `new_connection.word_ok` | As in `open`. After a crash without a second Linux it is a new start of the guest, which does not know the word. |
| `stream` | How the two connections ended. |
| `stream.result` | `continuous` or a name from the list above. |
| `stream.count` | The last number that was answered. |
| `stream.verifier` | What everybody needs to work out all proofs again. It is written after both connections are closed and holds for this session only. |
| `stream.waited_ms` | Only with `missing_reply`: how long the open request had waited. |
| `stream.packets` | The caller kept the packets of both connections, see packets.pcap. Null: it has no right to read them. |
| `stream.packets.kept` `stream.packets.lost` `stream.packets.skipped` | How many are in the file, how many came too fast for the program that writes it, and how many were cut off or damaged and so were left out. |
| `stream.packets.failed` | It has the right, and there is still no whole file: `writer` (that program ended too soon) or `no_card` (no network card has the caller's address). The round is INCOMPLETE. |
| `stream.linux` | What the caller's Linux counted on all connections of its network namespace, those of ssh too (/proc/net/snmp and /proc/net/netstat). |
| `stream.linux.before` `stream.linux.after` | Just before both connections were opened, and just before they were closed. |
| `stream.linux.before.ActiveOpens` `stream.linux.after.ActiveOpens` `stream.linux.before.PassiveOpens` `stream.linux.after.PassiveOpens` | Connections opened by this computer and by others. |
| `stream.linux.before.EstabResets` `stream.linux.after.EstabResets` `stream.linux.before.OutRsts` `stream.linux.after.OutRsts` | Open connections that were reset, and resets sent. |
| `stream.linux.before.RetransSegs` `stream.linux.after.RetransSegs` `stream.linux.before.TCPSynRetrans` `stream.linux.after.TCPSynRetrans` `stream.linux.before.TCPTimeouts` `stream.linux.after.TCPTimeouts` | Segments sent again, those among them that open a connection, and how often a time for an answer ran out. |
| `inspection` | What a new connection found after the event. Only in `restart` and `panic`. |
| `inspection.boot` `inspection.pid` `inspection.start_ticks` `inspection.build` `inspection.disk` `inspection.shell_hash` `inspection.ram_hash` | As in `open`. |
| `inspection.cpus` `inspection.starts` `inspection.word_ok` | As in `open`. |
| `inspection.challenge` | The random number of this connection. |
| `inspection.printed` | The host's end of the serial port showed the line `inspection.devices.console`. Null: no one could listen. |
| `inspection.devices` | As `devices` in guest.jsonl, for `challenge` in place of a number. |
| `inspection.devices.cpus` `inspection.devices.timers` `inspection.devices.readback` `inspection.devices.kept` `inspection.devices.starts` `inspection.devices.console` `inspection.devices.kernel` | As there. |
| `no_inspection` | No new connection came through. |
| `no_inspection.reason` | The kind of error. |
| `close` | The same as verdict.json. |
| `close.about` `close.verdict` `close.reason` `close.first_count` `close.last_count` `close.chain` `close.console` | As there. |
| `close.boot` `close.pid` `close.start_ticks` `close.build` `close.disk` `close.shell_hash` `close.ram_hash` | As there. |

## caller.jsonl

One line for each number, written before it is sent.

| Field | Meaning |
|---|---|
| `count` | The number: 1, 2, 3 and so on. |
| `op` | `work`: a plain request. `arm`: speak by yourself after `wait_ms`. `pulse`: the guest speaks, nothing is asked. `challenge`: try all devices again. `finish`: the end. |
| `sender` | `caller`, and `guest` for a `pulse`. |
| `nonce` | 32 random bytes. For a `pulse` the hash of the nonce of its `arm`. They are sent on both connections. |
| `session` | As in `open`. |
| `expected_proof` | The signature that the reply has to carry. |
| `t_ms` | When it was asked. For a `pulse`: when the caller began to listen for it. |
| `wait_ms` | Only for `arm`: 200, and 20 while the server crashes. |

The chain: hash of the chain before, the number as 8 bytes, the nonce. It begins with `session`.

## guest.jsonl

One line for each answer that came. Every number is on the guest's disk before it is answered.

| Field | Meaning |
|---|---|
| `count` `op` | The number and the kind of request that is answered. |
| `chain` | The chain up to this number, worked out by the guest. |
| `reverse` | The same, as it came on the second connection. |
| `found` | Length and hash of the file with the numbers before this one, read past the memory just before this one was written. Rounds of form 5 do not have it. |
| `proof` | Hash of the verifier and the chain. |
| `clock` | The guest's own clock in ns (CLOCK_MONOTONIC). |
| `boot` `pid` `start_ticks` `build` `disk` `shell_hash` `ram_hash` | As in `open`, told again each time. |
| `t_ms` | When the answer was whole. |
| `proof_ok` | The caller compared the proof. |
| `word_ok` | As in `open`, proved again for this number. |
| `devices` | Only for number 1 and for `challenge`. |
| `devices.cpus` | For each processor how often a task ran that was bound to it. |
| `devices.timers` | For each processor when a sleep of 10 ms began and ended on it, by `clock`. |
| `devices.readback` | The hash of a new block that was written, synced and read again past the memory. |
| `devices.kept` | Length and hash of the file with all numbers of this session, read past the memory. On a new connection it is the file of the session before. |
| `devices.starts` | As in `open`, read from the disk again. |
| `devices.console` | The line that the guest wrote to its serial port: `witness-` and the chain. |
| `devices.kernel` | The guest's kernel, `uname -r`. |

## tcp.jsonl

What the Linux of the caller counted on the two connections: one line after the opening, one after each
answer but the last, and after a failure one or two more.

| Field | Meaning |
|---|---|
| `count` | How many numbers were answered by then. |
| `t_ms` | When Linux was asked. |
| `from_caller` `from_guest` | The connection that the caller opened, and the one that the guest opened. |
| `from_caller.state` `from_guest.state` | As Linux calls it: 1 is open, 7 closed (after a reset too), 8 closed by the other side. |
| `from_caller.socket` `from_guest.socket` | The number of the socket in the caller's Linux. |
| `from_caller.ends` `from_guest.ends` | A hash of both addresses and ports, with a random number in it that is thrown away: it shows only whether they are still the same. Null when the connection is gone. |
| `from_caller.sent` `from_guest.sent` `from_caller.read` `from_guest.read` | The bytes that the caller wrote and read since the opening, by its own count. |
| `from_caller.acked` `from_guest.acked` `from_caller.received` `from_guest.received` | The bytes that the other side acknowledged and that came in, as TCP counts them from the start of the connection. |
| `from_caller.resent` `from_guest.resent` | Segments that were sent again. |
| `from_caller.unread_ms` `from_guest.unread_ms` | How long ago the last bytes came in on this connection. So a caller that slept cannot take its own sleep for a wait. |
| `from_caller.segs_out` `from_guest.segs_out` `from_caller.segs_in` `from_guest.segs_in` | All segments that went out and came in. |

## packets.pcap

The head of every packet of the two connections, as the caller's Linux gave it to its network card or got
it from there. Any packet viewer opens it. The file is there only if the caller may read packets
(CAP_NET_RAW, so root has it). A program of its own writes it, so no question waits for it. Nothing in it
needs a secret, and nothing in it is one: the two addresses are replaced by 192.0.2.1 for the caller and
192.0.2.2 for the server, which are kept free for examples, and what the packets carried is left out. The
sum in the head of TCP covers the real addresses too and could give them away, so there is 0 in its place,
and a viewer that checks it calls it wrong. The times are those of the other files: 0 is the beginning of
the round.

`results/witness-packets` has two rounds of each kind with the file, on plain virtax, and
`results/witness-packets-no-right` one of each by a caller without the right. They are beside the counted ones.
Any packet viewer shows the crash: `tcpdump -nr results/witness-packets/1-panic/packets.pcap`.

If the caller had the right, both judges read the file (`every_packet`), up to the last question of the
caller, after which the guest closes. Each connection has one opening and no later one, no reset and no
closing. The bytes of both sides are there without a hole, as many as TCP counted. The caller's Linux sent
nothing more often than TCP says. It can be less: while the server is gone its card address gets lost, and
then Linux counts a segment that it cannot send. The judges say of the file, and of nothing else, under
`packets`:

- `kept`, `lost` and `skipped`: how many packets of the two connections, and the other two as the caller says.
  What is lost leaves a hole or is a packet without content. A reset among them is seen by TCP all the same.
- `silent_ms` and `silent_from_ms`: the longest time without a packet of the server on both, and when it began.
- `resent` and `resent_in_silence`: what the caller's Linux sent once more, and how much of it in that time.

These are only measured. A network can lose a packet without any crash.

## meta.json

One line about the server and the plan. In a run folder it is `server.json`.

| Field | Meaning |
|---|---|
| `schema` | The form of these files, 6 or 5, see "Two forms". |
| `case` `first` | As in the plan. |
| `trial` | One line of the plan. It follows from cases.json, the number of the round and its seed, and `judge.py` works it out again. The run writes the lines of all its rounds into a cases.json of its own before the first one. That file is packed with each round of form 6, and `recheck.go` wants this line in it, once. Each round gets a new seed, `run.py --seed` plays given ones again. The caller speaks first when the seed is odd, and a series has odd and even ones in turn. |
| `trial.case` `trial.round` `trial.seed` `trial.first` `trial.delay_ms` | What happens, the number of the round, its seed, who speaks next after the event, and the pause before it. |
| `trial.expected` `trial.reason` | What has to come out. |
| `trial.takeover` | The server holds a second Linux of ours. Then a crash has to be survived, and the version of virtax may be ours. |
| `event_id` | The round's own random name. |
| `server` | The number of the test server. |
| `start_ns` | `t_ms` 0 on the computer's clock. |
| `rig` | What kind of server it was: `qemu` for a virtual one, `metal` for a real one. Rounds of both are never one number. |
| `qemu_pid` `start_ticks` `end_ticks` | Only with `qemu`: the process of the test server and its start time, before and after. It has to be the same one. |
| `server_id_before` `server_id_after` | Only with `metal`: a hash of the server's address and host key, with a random number in it that is thrown away. It has to be the same one. |
| `listener_id_before` `listener_id_after` | Only with `metal`: the same of the other server, which heard the console. |
| `listener_boot_before` `listener_boot_after` | Only with `metal`: its boot ID. It has to live on. |
| `server_boot_before` `server_boot_after` | The server's boot IDs. |
| `post_notifiers` | false: `crash_kexec_post_notifiers` is off, a crash goes to the second kernel at once. |
| `before` `after` | virtax' own record of the machine, before and after. |
| `before.id` `before.phase` `before.on` `before.made` `before.cpus` | Its ID, `running`, its server, when it was made, and with how many processors. |
| `after.id` `after.phase` `after.on` `after.made` `after.cpus` | The same. Virtax is asked for up to 60 s until it says `running`, then its last word stands here: only `after.id` and `after.phase`, with `unknown` if it gave no answer. |
| `virtax` | The version line of `vx`. Its release has to be in the table of both judges (`VIRTAX`), with the commit that belongs to it. A build of ours has `+ayw.` and the beginning of our commit after the release and then our whole commit, which has to be `provenance.build`, and it is no control. New rounds are made with the release that `tests/qemu/virtax.txt` names. Rounds of two releases are never one number. |
| `stage` | How far the server came: `second_linux`, or `full_server` if it is a whole one again. |
| `by_hand` | What was done by hand to help, one line each. Empty for a round that counts. |
| `disk_survived` | The marker on the guest's disk was the same in the end. |
| `provenance` | What ran. |
| `provenance.commit` `provenance.clean` | The commit of these scripts, and whether they and all else in the tree are what it has. `results/` is left out. Null: there is no git here to say it. |
| `provenance.source_sha256` `provenance.driver` | The hash of each script here and of those that drive a server, and that of the driver that this round used. |
| `provenance.programs` | The hash of each program of virtax and of ours that lay on the server, and of the second Linux' image, by its path. |
| `provenance.running` | By name, the hash of each program of virtax that ran, and what the kernel's module `virtax_host` was made from. |
| `provenance.node` | The name that virtax has for this server, from its own file there. `before.on` has to be the same. |
| `provenance.release` | The list of what was made together, as it was installed. Null: no program of ours is there. |
| `provenance.second` | What the kernel held for a crash, as `raise arm` wrote it down. Null: nothing. |
| `provenance.second.boot` `provenance.second.kernel` `provenance.second.image` `provenance.second.loaded` | The boot ID of the Linux that loaded it, the hash of the second Linux' kernel, where its image lies, and the hash of what was loaded: a small archive for this very server, and the image after it. |
| `provenance.build` | The commit of our build of virtax, as the list says that was written when it was made. Null: virtax' own build ran. |
| `provenance.release_sha256` `provenance.guest_image` | The hash of virtax' release list, and the guest's image. |
| `provenance.kernel` `provenance.cpu` `provenance.nousershstk` `provenance.date_utc` | The server's kernel, its processor, that it runs without shadow stacks, and the date. |

`stage` and `by_hand` stand beside the verdict. No verdict becomes better by them.

## verdict.json

One line: what the caller itself could say. In a run folder it is `close.json`, and the verdict.json
there holds what the two judges say, see below.

| Field | Meaning |
|---|---|
| `about` | A sentence for whoever opens only this file: it is not the verdict of the round, that is in rounds.jsonl. The first rounds of form 5 lack it. |
| `verdict` `reason` | A crash round is INCOMPLETE with `recovery_checks_pending` here: the caller does not know the server. |
| `first_count` `last_count` | The numbers after the event. |
| `chain` | The chain at the end. |
| `console` | The lines that it heard at the serial port. |
| `boot` `pid` `start_ticks` `build` `disk` `shell_hash` `ram_hash` | As in `open`. |

## rounds.jsonl

One line for each round of a series, written by `run.py`. The verdict.json of a run folder has the
fields `reasons`, `confirmed`, `on_disk`, `waited_ms`, `silence_ms`, `met_by`, `next_wait_ms`,
`next_wait_at_ms`, `next_wait_by`, `new_connection_ms`, `resent` and `rig` too, in such a round `worker_restarted_ms`, and in place of `verdict` what each judge says:
`python` and `go`.

| Field | Meaning |
|---|---|
| `case` `round` `seed` `first` `delay_ms` `expected` `reason` `takeover` | The plan of the round, as in `trial`. |
| `verdict` | What came out. |
| `observed` | The foremost of `reasons`. |
| `reasons` | Everything that was wrong, or what was missing, or the name of the PASS. |
| `confirmed` | How many numbers were answered to the caller. |
| `on_disk` | How many of them the guest's disk kept: a new connection found them there, and in form 6 every look before it that came after them did too. Null: it did not come to that, or what lies there is not the beginning of them. |
| `hits` | 1: the event reached the guest, and the round counts. |
| `stream` | How the two old connections ended. |
| `waited_ms` | How long the request waited that met the crash, worked out by both judges from the times when it was sent and answered. Without an answer it waited until the connections were given up. Null: no crash, or nothing shows that one met it. |
| `met_by` | What it was. `request`: numbers of the caller were on their way. `guest_line`: a line that the guest had been asked for before and sent by itself, and nothing of the caller was under way. The two are never counted as one. |
| `silence_ms` | The same from the last answer before it: the whole time in which the caller heard nothing. The stop of the machine lies in it. |
| `next_wait_ms` `next_wait_at_ms` `next_wait_by` | The longest wait after the order to crash beside that one, when it began, counted from the order (less than 0: before it), and what waited, as in `met_by`. Only measured: it shows whether the machine ran on at once or stopped once more. Null where `met_by` is. |
| `new_connection_ms` | How long after the order to crash a new connection had its answer, worked out by both judges from `new_connection`. Only measured. Null: there was none, or the old Linux could have given it. |
| `rig` | As in meta.json. Null: the record does not fit that kind of server. |
| `worker_restarted_ms` | Only with `--new-worker`: how long before the order to crash the new worker had found the machine. Only measured. |
| `resent` | How many segments the caller's Linux sent again on the two connections. Only measured. |
| `stage` `by_hand` | As in meta.json. |
| `console_scan` | `checked`, or what the search for a server that died by itself said. |
| `key_scan` | `checked`: no file of the round holds a key of the server, not of its login, not its own and not the one of virtax. The search (tests/ci/keys.sh) found first what it had planted. It opens gzip, xz, bzip2 and tar, and any other packed file makes it `unchecked`. `FOUND` or `unchecked`: the round does not count, and nothing follows it. To search a folder where the keys are, so that none has to be copied: `python3 -I tests/rounds/look_for_keys.py <folder> <key file>...`, which only reads, opens what is packed, and says numbers alone. |

## files

| File | Meaning |
|---|---|
| `guest-console.log` | The guest's own word for each line, written once the caller had heard that line at the host's end of its serial port. What the port showed is not kept itself, so the judges see that the caller heard it and cannot look again. |
| `console-N.log` | From the console of server N: the line with the name of the round, the planted crash, each later start of a kernel with its crash record, and each later crash. Nothing else of the console is kept. |
| `console-scan.log` | Written after the round: `checked`, or the lines of a server that died by itself. |

Two more lie beside the folders of a run, and only if something of the caller's went wrong. `interrupted.json` says
why the run broke off: the kind of error, and `why` in words where the error is one of ours. `threads.jsonl` has a
line for each part of the caller that ended with an error while the round went on: in which round, which part, the
kind of error and the lines of the programs. No judge reads them, and no text is kept that could hold an address.

The names that the caller can write besides those above: `guest_error` `oversized_reply`
`malformed_reply` `original_connection_lost` `reconnected` `reconnect` `extra_reply`
`shell_challenge` `missing_reply` `missing_boundary` `missing_transcript` `missing_devices`.

## At which step a crash was played

`barriers` in `cases.json` is a list of the moments at which a crash can hit my way through it: right before and right after
each step that writes something down or hands it on. `state` says what became of each of them.

- `built`: a program in this folder crashes the server there, at a random time.
- `shown`: another test did it. `how` says which one and what died there: the server's Linux, or only the program that was
  at work. `by` names the file under `results/` and the lines in it that say so.
- `open`: no test aims at it. `left` says what is missing. A crash at a random time can have hit it, and no file would show that.

`test_rounds.py` counts the lines of each `by` again, so none of them can point at nothing.

## Rounds of the memory alone

`layers.sh` is a round of another kind. It has no caller and no connection, and no machine runs on. It
makes ten machines that share layers, crashes the server, and compares a SHA-256 of each machine's
whole memory before and after. Its files and its check (`layers/check.py`) are its own, and the two
judges here do not read them.

## Crash after crash

A server that went on can crash again. A row is several crashes of one server, with the same machine in it and no start
in between:

    tests/rounds/row.sh 7 <name> 5

`row.sh` makes a second machine on that server, and a caller asks it every 5 ms on one connection from before the first
crash until after the last. Meanwhile `run.py --row` plays the crashes, and at the end `row.py` judges the folder.

Each crash is a round like any other: the same files, and the same two judges. `row.py` says what they are together, and a
row counts once. It is PASS only if each crash is. The Linux after crash k has to be the one that crash k+1 ends, and the
guest and all programs of ours have to be the same from the first crash to the last.

Before each crash the server is asked whether it is protected (`raise loaded`), for at most three minutes. If it says no, it
is not crashed: the row ends there and is INCOMPLETE. If it says yes and the crash starts it anew, the row is FAIL with a
reason of its own, `said_protected`.

| File | Meaning |
|---|---|
| `row.json` | The one seed from which the pauses and first speakers of all rounds are worked out, and how many crashes were planned. Written before the first one. |
| `looks.jsonl` | What the server said of itself before each crash and after the last one: the boot ID, its processors and memory, what `raise loaded` said with its exit code, and some fields of `/run/raise/server.json` and `grow.json`. Every word that could be an address of the server is cut out (`<cut>`) before it is written or shown, and `row.py` says `uncut_words` when one is left. |
| `old-connection.jsonl` | Of a second caller that asks another machine of that server all the time, on one connection through all the crashes. A line for each long answer, and one with the counts. `row.sh` writes it, `run.py` does not. Without it a row is INCOMPLETE. |

## A machine that was made larger while it ran

`resize.py` makes two machines on one server and gives the first one more processors and memory with `vx machine resize`. Then the
server crashes:

    python3 tests/rounds/resize.py play 1 <new folder> before
    python3 tests/rounds/resize.py judge <folder>

`resize_guest.py` runs in both machines. It fills memory with pages that name themselves, says in which block of the machine's
memory each of them lies, and counts on each processor. With `during` instead of `before` the order for the new size is given
100 ms before the crash. It was played once. `results/resized/README.md` says what each file is.

## Three servers at once

`three.sh` makes three servers with virtax and a fourth one with the shared pool, starts eight machines
on two of the three and lets all three crash with one order (`cluster.py`). Each machine has a caller of
its own. It has a round before the crash (`live`) and one through it (`panic`), with the same files and
the same judges as any other round. What the rounds have in common lies beside their folders, and
`cluster_judge.py` decides about it. How to run it is in docs/CLUSTER-TEST.md.

| File | Meaning |
|---|---|
| `cases.json` `rounds.jsonl` `totals.json` | The plan of the sixteen rounds, a line for each as above, and how many had which verdict. |
| `N-live/` `N-panic/` | The files of machine N's two rounds. The `verdict.json` in `N-panic/` is the caller's own word from before the judges looked: `INCOMPLETE` with `recovery_checks_pending` is as it has to be there. What the judges say of each round is in `rounds.jsonl`. |
| `servers.jsonl` | One line for each server just before the crash: whether it is one of those that crash (`crash`), whether a second Linux was loaded there, how long its Linux had been running, after how many hundredths of a second it writes changed files out, how much memory its Linux has (`memory_kib`), and the line that it was started with (`line`). |
| `machines.jsonl` | One line for each machine: its worker, the worker that it was made on and moved away from before the crash (`made_on`), whether it began from a point of another machine (`from_point`), and when virtax said that it was there (`ready_ns`). |
| `looked-up.jsonl` | What a user sees who asks virtax for a machine: the whole answers of `vx machine get <id> --json` and `vx machine get <id>`, for each machine 10 s after the last server came back, and once more after 60 s when not all of them went on. |
| `spread.json` | Only when the servers crash one after the other (`--spread`): how many seconds after the first order each server is told to crash. An order may come a second beside its time. The caller of each machine asks on through all three. |
| `new.jsonl` | Only with `--new`: the worker on which one more machine is made after the last crash, what virtax has of that worker's memory then, and what came of it. When virtax has no room for the machine for a minute, that is written here. Its round has the number 17, it is planned in cases.json with the others, and without a PASS of it the run is none. |
| `crash.jsonl` | One line for each server: when the order went out, when its panic was seen, how it came back, and the line of the panic. All times are of the computer's clock (CLOCK_MONOTONIC_RAW). |
| `control.jsonl` | What each of the three control nodes said of members, machines, disks, networks and ports, before the crash and at least 40 s after it, and how many machine processes each worker had. |
| `times.json` | When the parts were there again, each as it was seen from outside: a leader, the login of each server, its worker or its ingress. `health` has one row for each change in what virtax said of its members. |
| `N-live.jsonl` | Only with `--only`: how a machine beside the crash answered on new connections meanwhile, one line for each look. |
| `programs.txt` | Only with our release: the SHA-256 of virtax's programs on each server, compared with the release's manifest.json. |
| `way.json` | Only of `three.sh ways`: how the one server died, and what became of its machines. |
| `alone.json` | Only of `died_alone.py`: how server 1 died, which keeps connections and no machine, whether my second Linux went on there, and what it said. `loader.txt` beside it is what the loader said when it did not find Linux's count of machine checks. |
| `key-scan.json` | Of every program that `three.sh` calls, and of `died_alone.py`, since 27 December 2026 (`key_search.py`): whether a key of the servers is in any file of the run. It is searched when all callers have ended, and from then on the program opens no file there to write. If something still has one open after 10 s, this says `unchecked`. With another word than `checked` the program ends with 3 however the run ended (4, if a machine moved in it), and the folder stays private. No judge takes a run without `checked`, and none is counted or packed, but for the ones of `searched-before.txt`, which were played before. `resize.py` and `behind.py` do the same. |
| `raise-status.txt` | Only with `--looks` (died.py), and of page.py with my build: what `raise status` said after all was over. |
| `wakes.jsonl` | Beside it: the server's own `/keep/raise/wakes.jsonl` (docs/RAISED.md), empty when that file is gone. |
| `last-words.txt` | Only of `three.sh ways` with a planted fault: what the server's console showed from the order on, up to the next Linux. |
| `next-words.txt` | Beside it: what the next Linux wrote there after that, mine or the server's own. Empty when there was none. |
| `first-words.txt` | Only with the way `twice`: the same as `last-words.txt`, for the first of its two crashes. |
| `mixed.jsonl` | Only of `three.sh mixed`, which has none of the other files and in which nothing crashes. A line for each of the four mixes of builds (`mixed.py` says which): what virtax and the servers say of their memory without machines (`empty`) and when there was room for no more (`full`), how many machines each worker got (`machines`), and what is not as it has to be (`wrong`). |
| `faults.json` | 0 for each server that did not die by itself, 3 for one that did. |

`three.sh protected` crashes nothing at first. It asks `vx node get` about one server the whole time while
machines are made, stopped and started there, then crashes that server's Linux, and a minute later
restarts it as usual (`protected.py`). The question is whether vx ever says "Protected: yes" when that is not
so. Its folder has files of its own:

| File | Meaning |
|---|---|
| `answers.jsonl` | One line for each question: which control node it went to (`control`), how long the answer took in seconds (`took`), and the part of the answer that says whether the server is protected (`protection`), or the `error`. An answer that vx called good and that does not read has its text there, and is a fault. |
| `status.jsonl` | What `raise status` said on the server itself, every two seconds: its lines (`said`), its exit code (`code`, 0 is ready) and the boot ID (`boot`) of the Linux it ran in. There have to be three of them. |
| `steps.jsonl` `stages.jsonl` | When each thing was ordered, with the load of the computer under the servers (`load`, the average of a minute). And after each step what `vx node get` showed a person (`vx`) beside what the server said. |
| `crash.json` | How the server crashed, and when that was seen. |
| `session.cast` | A terminal at the desk, as it looked. asciinema plays it. |
| `SHA256SUMS` | Of all files of the round. The check refuses a folder in which one is changed. |

virtax picks a worker for each machine that is started, also for one that ran before, and without help it may
pick the other one here. The round is about machines on the server that crashes. So it does what a person can do
too: `vx node exclude` for the other worker before that one start, and `vx node include` as soon as the machine
runs. A round of 26 December 2026 did not do so yet: the machine did not start on that server again, and the round
ended as INCOMPLETE before its crash.

`protected.py check <folder>` reads these files and says PASS, FAIL with the name of each fault, or
INCOMPLETE, and the numbers.

`three.sh protected <folder> <release> --cases` plays ten cases, one after the other (`protected_cases.py`): a
machine that never answers, a worker that is gone, a server whose owner switched `raise grow` off before it
crashed, and others. `protected_cases.json` is the plan, from before the round: for each case the whole
sentence that vx has to show at each of the three control nodes, whether there may be a yes at all, and what is
red. The folder has a copy of the plan, and the check refuses a round that was played by another one. The word
`off` is in a file of the server, and the round writes that file through to the disk (`sync`) before the crash:
what is not on the disk when Linux crashes is gone. `cases.jsonl` has each case with what the servers said of
themselves (`state`) and all that vx showed (`shown`).

Under results/ each run is packed (`1.tar.xz`), and a folder with several of them has a `summary.txt`,
written by `cluster_sum.py` from these files alone. `cluster_sum.py --check <folder>` reads them again
and compares. Where a run lies there unpacked too, its folder has to be the packed one, byte for byte.

## Away from a crashed server and home again

`three.sh away` lets one of the two workers crash. Its machine goes on there in the second Linux, is moved to the other
worker with virtax's own live move, waits there until the crashed server was restarted, and is moved home (`away.py`,
with `away_guest.py` in the machine). `away.py check <folder>` says from the files alone what became of it. That no time on the
connection goes back, and that each look at the machine lies between its two steps, is asked since 27 December 2026, after the
rounds that count. They say the same with and without these two rules. <!-- not a result: tests/rounds/test_away.py asks the three again -->

| File | Meaning |
|---|---|
| `meta.json` | Both servers with the sums of their programs, the seed, the times that were drawn from it, and when the round began to count. |
| `steps.jsonl` `moves.jsonl` | When each step came, and each answer of virtax to an order to move, also a refusal. |
| `old.jsonl` | The one connection from outside: each question and answer with its times. It is never opened again. |
| `new.jsonl` | The same machine asked on a new connection each time, about three times a second. |
| `far.jsonl` | What came on the connection that the machine opened itself, as the outside wrote it down. |
| `stages.jsonl` | At each station: the machine's own look at its memory, what virtax says of it, and what both servers say of themselves, with `raise status`. |
| `memory-a.jsonl` | The memory of the server that crashes, once a second. |
| `journal-a-*.txt` `journal-b-*.txt` | What virtax and raise wrote on the two servers until that station. |
| `lines-running.txt` `lines-started.txt` `blob.json` | The machine's disk: its lines as it runs, and after a start from the disk alone, and the sum of a file from the beginning. |
| `stopped.txt` `broke_off.txt` | Why the round did not come to its end: after the order to crash, where it counts, or before it. |

`away_sum.py` counts the rounds of a folder, as `elsewhere_sum.py` does.

Before anything was counted, the judge was tried on three practice rounds of an earlier form of `away.py`. Their files were
put into the form of today for that. The number of monitors was put in by hand there: the earlier form had counted all
processes of that name on a server, also those that virtax has ready without a machine, and not only the machine's own.

## A crash, with saved points or with our build

`three.sh points` asks what a person with virtax alone has who takes a point of a machine every few seconds, when the server
of that machine crashes (`points.py`, with `points_guest.py` in the machine and `points_keeper.py` where `vx` is). The program
at the desk takes the points, notices the crash and starts the machine again from the last point on the other worker. It goes
by virtax's own pages, and it is quicker than any hand. A point is made for copies of a machine and for going back to an earlier
state, not for a crash. So these rounds find no fault: they say what each way gives. With our release it is the same machine
with the same callers and the same crash, and no points are taken. `points.py check <folder>` counts both from the files alone,
and `points_sum.py` counts the rounds of a folder.

| File | Meaning |
|---|---|
| `meta.json` | Both servers with the sums of their programs, the release of virtax, how often a point was taken, and when between two of them the crash came. |
| `keeper.jsonl` | Only with points. Each step of the program at the desk: a point asked for, captured, ready, with a copy of its disk and pinned to the other worker, and after the crash when it noticed, when the new machine ran and when the port led to it. |
| `old.jsonl` | The one connection from outside, asked all the time. It is never opened again. |
| `new.jsonl` | The same machine asked on a new connection each time. A try begins every 0.1 s, also while others still wait. |
| `pulse.txt` | A connection on which the machine sends a number every 5 ms, and when each came. The longest pause shows how long a point held the machine still, with what the network did in it. |
| `looks.jsonl` | Before the crash and after it: the sum of the memory that never changes, and which questions of each caller the machine remembers. |
| `lines-old.txt` `lines-new.txt` | The machine's file, each line synced to the disk before anybody heard of it: as the first machine has it, which virtax starts again when its server is back, and as the one from the point has it. With our build there is one machine, and only the second file. |
| `begin.json` `end.json` | What virtax says of the machine and of its public port before the crash, and of the machine that went on and of the port at the end. |
| `crash.json` `steps.jsonl` `journal-*.txt` | As above. |
| `programs.txt` | Only with our release: laid there by `three.sh` after the round, so its sum is not in `SHA256SUMS`. It has to say the same of both servers as `meta.json`. |

A Linux that panics says so first and stops its processors after that. So a machine can still answer for some milliseconds, and
the judge says for how many at most. The silence is the pause in which the moment 1 s after the panic was seen lies. Where there
is none, or two that it could be, the round has no silence and says so. The pauses that a point makes are compared with those from
the step "it counts from here" on, when the machine has long started.

## A crash of the server that a machine left

A machine opens a connection to the outside on one worker and is moved to the other one. virtax goes on sending that
connection out by way of the first. Then the first one's Linux crashes. `three.sh away-crash` plays this (`away_crash.py`, with
`away_crash_guest.py` in the machine). Only the outside sends, numbered lines, and the machine sums what it gets, so
`away_crash.py check <folder>` can say whether each byte came. `away_crash_sum.py` counts the rounds of a folder.

| File | Meaning |
|---|---|
| `capture.pcap` | The connection's packets as the outside's computer had them, and when each server's address answers. One packet is there once for each card that it went over. |
| `far.jsonl` | The outside: when the machine opened the connection, how much was sent by then, and how it ended. |
| `old.jsonl` | A caller who asks the machine all the time how many bytes it has, and their SHA-256. This connection goes to the machine's public port, and not by way of the server that crashes. |
| `crash.json` `steps.jsonl` `moves.jsonl` `stages.jsonl` `journal-*.txt` | As above. |

## A Postgres and a Redis at work

`stock.py` starts the official container images of Postgres and Redis in two machines and opens psql, redis-cli and
curl on the computer that watches. psql has a transaction open with a row that is not committed. redis-cli counts, and
curl sends Redis one PING after another. All three go on asking while the server crashes, with the outside witness of
this page beside them. Afterwards the same psql commits its transaction, asks for a checkpoint and commits a second
transaction. After a comeback virtax then stops the machine of Postgres in the usual way and starts it with the same disk.

`stock.json` says what has to be shown, and `stock_judge.py` reads it from these files of a round:

- `clients.jsonl`: each question with its answer or with how the client ended, and when it was sent and answered, by the
  clock of the witness. `connection` is what Linux says of the client's own TCP connection: the number of its socket,
  both ports and its state.
- `1-live/` and `1-panic/`: the rounds of the outside witness, as above. Everything else here is in the folders beside
  them, `1-live-clients/` and `1-panic-clients/`.
- `postgres.log` and `redis.log`: what both programs wrote themselves, whatever it is. No verdict comes from them.
- `postgres-again.log`: what Postgres wrote after that stop. It has to say that its database was shut down, and nothing
  about a recovery.
- `psql.txt`: the session of psql as text, from BEGIN to COMMIT, made from `clients.jsonl`.
- `trial.json`: the case, its seed and the search for keys. `verdict.json`: what the judge said.
- An answer counts for "afterwards" only when its question was asked after each of the three clients had the answer for which it
  waited through the crash. A Linux that was told to crash still answers for some milliseconds. The judge asks for that since
  27 December 2026. In copies of the three counted rounds with my build it refuses each of 23 answers that are put 20 ms after the
  order, and before it refused one of them. The rounds themselves pass as before. <!-- not a result: tests/rounds/test_stock.py, test_an_answer_of_the_dying_linux_in_a_counted_round_is_refused -->
- `region.json`: read on the server before the order to crash: how much the kept region has for pages (`pages`), how much
  of it was free, and the memory of each machine there, in bytes. On virtax alone nothing is kept (`keeps`).

    python3 tests/rounds/stock_judge.py results/stock

asks the judge again about every round of a series and counts them. A series has rounds with our build and with virtax alone in
turns, each on a server made anew, and what stands under "Before a series" holds for it too:

    tests/rounds/next.sh play 1-ours -- python3 tests/rounds/stock.py --server 6 --run 1-ours --takeover
    tests/rounds/next.sh play 1-plain -- python3 tests/rounds/stock.py --server 5 --run 1-plain

`psql.sh` is for your own hands: a server with Postgres, an ordinary psql in your terminal, and a key that crashes the
server's Linux while you type. Nothing of it is judged or counted.

The server of our round is made with `REGION=4`. Three machines of 512 MiB run on it, and the region has to have twice as
much as they have together, because a point of a machine can hold a page twice. That is a limit of this test, and the product
asks for less. If the region is smaller, `stock.py` orders no crash and ends with 5. Then the other round of this pair does not
count either, also when it had its crash already: both stay in `again.txt` with the reason, and a new pair with another number is
played. An order to crash that was given all the same counts as one after which the sessions did not go on.

## A small Kubernetes

`k3s.py` runs K3s, as its makers publish it, in two machines of one virtual server. `one` is server and agent, `two` is an
agent. Postgres is a pod on `one` and Redis a pod on `two`, each with a Service in front, and the clients of `stock.py` reach
each by way of the other node. Then the server's Linux crashes, and Kubernetes itself is asked what it saw. Each round has the
files of `stock.py`, and these in its folder of the clients:

- `kube.jsonl`: all nodes, pods, events and leases as Kubernetes gives them, asked before the crash (`before`), as soon as
  the clients had their answers after it (`answered`), and 75 s later (`later`). A lease is what a node renews to say that it
  is there. Without that a node would be Ready only because Kubernetes still waits for it.
- `watch-nodes.jsonl`, `watch-pods.jsonl`: two requests that were open before the crash, in which Kubernetes tells of each
  change. Each line is kept as it came, with its time by the clock of the witness, also when the request breaks off.
- `said.json`: what is different at the end.
- `old.json`: whether a row is there at the end that Postgres had committed a minute before the clients began. Both machines
  write everything to their disks after it, and then nothing is asked for that minute, so that the server's Linux has it on
  its own disk too. A Kubernetes that has just been made would not start again from its disks otherwise.
- `settings.json`, in the folder of the run: the configuration of the Kubernetes that ran, asked of its own programs. How long
  it waits for a silent node stands there (`NodeMonitorGracePeriod`), and how long a lease holds (`nodeLeaseDurationSeconds`).

`k3s.json` says what has to be shown. `k3s_judge.py` reads it from these files and asks `stock_judge.py` about the open
sessions, so a round has two answers: did the sessions go on, and did Kubernetes see anything.

Two of its rules came on 27 December 2026, after the six rounds that count: the first look after the crash begins when the clients
had answers again, and both watches are open at the last look. I had put answers of the dying Linux into copies of the counted
rounds, and the judge took some of them ([`docs/PLANTED.md`](../../docs/PLANTED.md)). The six rounds say the same with and without
these rules. <!-- not a result: tests/rounds/test_k3s.py asks the six again -->

    python3 tests/rounds/k3s_judge.py results/k3s

It needs `kubectl` and the clients of `stock.py` on the computer that watches, and a server made with `REGION=6`.

## A machine with three disks

`disks.py` starts two machines on one server. The first one has its boot disk, a second disk that it was made with, and a
third one that `vx machine plug` gives it while it runs. The other one has only its boot disk, as in every other round. The
outside witness of this page has a round of its own with each of them, and both rounds are about the same crash.

Beside its usual program the first machine runs `disks_guest.py`: two writers on the boot disk, two on the second disk and
three on the third, with lines of 4, 8 and 32 KiB. Each line is flushed before its number is said to this computer, and the
next one is begun at once, so something is open on each disk when the server dies. The seven connections are opened once.
After the round the machine is stopped and removed, so its memory is gone and its disks are free. Another machine has the three
as blocks, mounts none of them, and all that is in them goes to the server, where `disks_look.py` puts them together and asks
e2fsprogs.

PASS needs, beside a PASS of `judge.py` for both machines: every connection has each number once and in order, at times that never
go back, and brought at least 20 new ones after the crash; on each disk a line was begun before the server died and confirmed after
it; each disk has exactly the lines that were confirmed, compared by their hash; no line of another disk is anywhere on it, also outside of every file; `e2fsck`
finds nothing to repair; and the machine's own Linux names no error of a disk. With virtax alone both machines are gone, and
what is on their disks then is not asked.

That the times never go back is asked since 27 December 2026, after the three rounds that count. In copies of them the judge took a
line that was put 20 ms after the order to crash. The three rounds say the same with and without this rule. <!-- not a result: tests/rounds/test_disks.py asks the three again -->

- `heard-<disk>-<writer>.txt`: first who answered, then each number with the time at which it came, in ms by the clock of the
  witness, and how many microseconds its line took in the machine.
- `machine-before.json` and `machine-after.json`: which disks virtax says that the machine has, and whether it waits for something.
- `disk-<disk>.json`: what was found on the disk. `tags` counts the beginnings of lines by the disk that they name.
- `dmesg.txt` and `mounts.txt`: what the machine's Linux says after the crash.
- `key-scan.json`: whether a key of the server is in any file of the run. With another word than `checked` there is no PASS, and
  `disks.py` ends with 3 however the run ended: the folder stays private.

The server's journal, its steps after the crash and the list of what it keeps go into `after-<run>/` beside the server's own keys,
which is outside of every repository. They name what lies on the server and are not for others.

    python3 tests/rounds/disks_judge.py results/disks-1

asks the judge again and prints a line for each disk.

The rounds that count are in `results/three-disks`, with their plan. `disks_page.py` makes the tables of their page from the raw
files, and `test_disks_played.py` judges the rounds again and holds the page against them.

## Dozens of machines on one server

`dozens.py` makes many small machines on one server (`--machines`, 32), each with one processor and little memory (`--memory`, 128
MiB). Each one has the outside witness of this page for itself. All of them have a round without a crash first. Then the request of
every caller is on its way, one order crashes the server's Linux, and all rounds are about that one crash.

`dozens_judge.py` asks `judge.py` about each machine by itself. PASS is said only when every one went on. FAIL names the rounds of
those that did not (`not_on`). A machine of which the files do not say it is in `unclear`, and whoever counts has to count it as one
that did not go on. The rounds have to tell of one crash and of as many machines and disks as there are rounds. With virtax alone no
machine may go on.

A minute after its round each machine is asked again on a new connection, and it has to answer as the same machine. One that does
not is counted as one that did not go on, and is in `stopped_later` too. The first run, `dozens-1`, did not ask that.

- `later.jsonl`: what each machine answered then, and what virtax says that it waits for. `plan.json` says that it is asked.
- `memory.jsonl`: before there is a machine (`empty`), before the crash, after it, and a minute later: what the server's Linux says
  (`MemTotal`, `MemAvailable`) and what the monitors of the machines take together, in KiB; what my module says of the kept region,
  in bytes; and what the server's QEMU has of the computer under it.
- `machines.json`: what virtax says of each machine before the crash. If one waits for something, no crash is ordered.
- `status.txt`, `status-later.txt`, `steps.txt`: what `raise status` says before the crash and a minute after it, and what the second
  Linux did.

All callers run on the computer under the server, in one program. So the silences are those of a virtual server that shares its
processors with its callers.

    python3 tests/rounds/dozens_judge.py results/dozens-1
    python3 tests/rounds/dozens_judge.py --count results/dozens

The second line reads all runs that lie packed in a folder and gives a line for each machine. `count.txt` there is what it says.

## Six more stock images

`images.py` starts nginx, MySQL, memcached, Vault in its dev mode, Node.js and Java from the images of their makers, unchanged and
named by their digest, each in a machine of its own. Node.js and Java are no services by themselves: they run a few lines of mine,
which stand in `images.py`. Each image has one client with one TCP connection that is never opened again, and it asks on through the
crash. The outside witness runs beside them and says whether the crash was one.

`images_judge.py` gives each image a verdict of its own, and its first lines say what a PASS needs. With virtax alone every
connection has to be gone.

- `clients.jsonl`: as in the round of Postgres and Redis. The answers are cut down to what is compared: `value` is what the program
  has in its memory alone (for nginx the hash of its page, which is no such thing), and `n` is what it counts.
- `processes.jsonl`: before and after, the boot ID of each machine and the processes of its program, each with its number and when it
  started in ticks of that machine's Linux.
- `images.json`: the images with their digests. `region.json` is the kept region, as in the round of Postgres and Redis.

    python3 tests/rounds/images_judge.py results/images-1
    python3 tests/rounds/images_judge.py --count results/images

## A crash after an ordinary restart

    bash tests/rounds/next.sh ready <n> <build>
    bash tests/rounds/restarted.sh <n> <folder> 3

The server is restarted in the usual way, three machines start again side by side from their disks, and then it
crashes, three times one after the other. Each machine has to be the same start after the crash as before it, and
virtax's worker has to have it again. The worker's record of their memory is read before and after each crash, and a piece
that it gives to two machines is a failure, also when this crash did no harm: the next one can end both. No caller
asks anything here, so how long the machines stood still, their connections and their disks are not looked at.
Right before each crash `region-<time>.json` gets what the kept region has and the memory of each machine. The region has
to have twice as much as the machines together, as for `stock.py`. Else no crash is ordered, and the call ends with 2:
make the server with `REGION=2`. A round of which nothing says what the region had is INCOMPLETE, unless something was
wrong in it.

## The network alone

These have their own form and no judge of the list above. Only `port.sh`, `opened.sh`, `asked.sh`, `late.sh`,
`signal.sh` and `next.sh left` have a machine that goes on after a crash.

| Program | What it does | What it shows, and what it does not |
|---|---|---|
| `network.sh` | A real crash, and `raise-net put` in the second Linux. | Every network object is there as before, and `put` calls no connection lost, broken, unfit, refused or without room: its answer stands in the line of the verdict. With `LATE` something of virtax changes between the last list and the crash. With `LATE_CARD` the server's card is found only after some seconds: meanwhile a caller of a machine's port is told nothing, and the packet programs are loaded. That such a caller can be heard at all is seen in the same round, where port 9, on which nothing listens, refuses, and in the one with `--leave-out silence`, where the machine's port does. When the card was not taken away the round ends with INCOMPLETE, whatever else it found (`--leave-out away` plants that). The network's program of the build `de53afe1b` waits for such a card before it loads anything: in the round `o-late-2` of 26 December, which was not counted, a caller of the machine's port heard nothing until the card was there and was not refused. So with it a late card makes the wait longer. With `EXPECTED` the lines that differ are compared with a file that was written before. Whether a connection goes on is not looked at. |
| `port.sh` `opened.sh` | A crash round of `run.py` with a second machine beside its own, which holds many connections with a caller outside: opened by the caller through a public port (`port.sh`), or by the machine (`opened.sh`). On each only one side speaks. | Each connection goes on with every number, whether the machine or the caller has to speak first after the crash, also those opened in the last 5 ms before it, and UDP answers that were under way arrive. A round without such a late one is INCOMPLETE. So that there is one, the crash happens on a processor that is drawn for it and that runs nothing else then: what the last milliseconds are like when a machine or the packets of the card were on it, these rounds do not show. `LEAVE_OUT` plants a missing table, and the round then has to fail. |
| `asked.sh` | A crash with one caller outside, who asks one thing, hears the answer, and then neither side says anything for 5 s. | The way to the machine is still open then, after udev of the server's own system has looked at the devices that the second Linux made, and also after it was told to look at them once more. In the rounds above some machine always speaks, and whatever it says opens a way again. Virtax's own start does so too: it is held up for 10 s here (PLANTED), as late as it comes on a real server. The machine answers with a word that it made up before the crash; how it goes on otherwise is not looked at. |
| `signal.sh` | A crash while the server's network thread stands at one of the five steps (`signal/places`) between a packet in a machine's memory and the machine's processor. The machine is silent before that, and for 30 s after the comeback nothing else is sent to it. | Whether the machine sees the packet by itself, although the word of it may be lost with the server's Linux: at the comeback the monitor raises the interrupt of each queue once. The control is a monitor that leaves this out. What becomes of a packet that the machine itself was sending is not looked at. One round for each step, with and without the repair, is in `results/signal`. |
| `next.sh left` | A crash with three machines that have connections to the outside: one with one network card, one with nine and a connection over each, and one of which a byte of what is kept is written over right before. | Whether the first two go on with the same connections, and whether the other end of the third one's is told by a reset that the machine is gone. The other ends say something all the time. Two rounds are in `results/left`. |
| `switch.sh` | The round of `port.sh` with a switch before the server that passes nothing for the first 300 ms after the server's card came up (`SWITCH`), as a real one does for a while. The caller is the server's router here and keeps its hardware address through the crash. | The first packet comes at most 200 ms after the switch opened, and the connections go on as `port.sh` asks for. How long a real switch stays closed it does not show. |
| `late.sh` | The last list of the network and the dead Linux' memory do not agree when the server crashes: a public port came after the list (`LATE=port`) or was led to another machine (`moved`), a machine came after it (`machine`), a machine's entry was changed in the moment of the crash (`damaged`), or the tables of virtax cannot be found in that memory (`unread`). With `gone` both agree, and one of two machines cannot go on. With `unfinished` both agree too, and `raise-net put` is ended with all that it has started, as soon as the server's card has its name (`ENDED_AT=card`), the way to the ingress node is there (`host`), a machine's tap is (`tap`), or all is but the cards are not up (`all`); then it is asked for once more. With `left` the server has lost another machine before: that could not go on after a crash of its own, and virtax still has it when the server is started again in the ordinary way. | Every machine goes on, as the same start of itself. Each one that is in doubt is named and has no network, no machine gets a packet of another, and callers hear nothing, and are neither refused nor led to another machine, until virtax itself leads them again. How long that takes is measured. An unfinished `put` is not begun again: the second one is refused and leaves devices, addresses, routes, rules and pins as they were. What stands in the tables of virtax is not compared. With `left` virtax has the machine that went on, and it goes on through the stop of the lost one too. With a `raise-net` that believes the list alone `moved` fails: the callers of that port reach the other machine. |
| `follow.sh` | Changes the network of a running server, and tries to disturb the program that keeps the list. | The list is kept, and `raise-net status` says so when it is not. No crash. |
| `anew.sh` | Puts the network of a running server back over itself, and then virtax starts anew. A caller and a real machine send all the time. | Whether that new start loses a packet or a connection. No crash, and what `put` itself costs is only shown, not judged: it finds no dead Linux to read. Only a `raise-net` from before `b77af1822` can be used: a later one puts back nothing that a dead Linux does not confirm, and the script then ends with 2. |

Whether connections go on through a crash is shown by the rounds with a caller above, which count what a real machine
answers. `raise-net put` ends with 0 also when it had to leave connections out, because machines without some of them are
better than none. So a round that looks at `put` alone has to read its answer, as `network.sh` does.

## Each processor and each queue

A caller on one connection does not see it when one processor of the machine stands still, or one queue of its card: the
others do the work. `deaf.py` asks each of them, so that this is seen. In the machine a program
(`deaf_guest.py`) counts on each processor with a sleep of 100 ms, so it needs that processor's own timer. From outside
come 16 new connections for each processor, all at once and each from another port. `plain.sh` has it in every round, and
what it finds is a verdict of its own there. It says:

- `WHOLE`: each processor went on counting, new connections are answered, and it is the same start of the machine (its boot id).
- `STARTED ANEW`: after the crash another start of the machine answers, or of the program in it. With virtax alone that has
  to be so, and `plain.sh` asks only whether the new one is whole.
- `SILENT`: at the last look no new connection was answered, for half a minute.
- `WAS SILENT`: it had answered again after the crash, and later nothing was answered for 10 s or more. Until its first answer
  the machine is on its way back, and `WHOLE` says how long that took at the most.
- `HALF DEAF`: a processor's count stood still for 5 s while the machine answered, or a processor of the machine is gone, or at
  two looks one after the other some of the new connections got no answer within 10 s and others did.
- `INCOMPLETE`: nothing was asked before or after the crash, or too little to say it, or the machine was not whole before, or
  the file was broken off in the middle of a line.

What stood still or was silent between two looks and went on before the second one is not seen: ask often.

The caller from before the crash goes on for some seconds after it only. With `AYW_ASK_SECONDS`, or `./try ours --ask <seconds>`,
`plain.sh` lets it ask until at least so long after the crash. `how_long.py <seconds> <folder>...` lists when its last answer came, and counts
the rounds that went on for so long, were lost, fell silent without a crash or have no verdict, all of them and by processor.

Beside a round of `run.py` it stands alone. It needs only Python, the address and the port, logs in nowhere while the round
runs, and changes nothing about that round's judges. **Give it a second machine on the same server.** The round starts its
own machine anew soon after the crash, as its last case, and there that would be found. So what `deaf.py` says is true of
that second machine, and not of the one that the judges of the round look at:

    vx machine exec <machine> --no-terminal -- python3 -I -c "$(python3 -I tests/rounds/deaf.py program)"
    vx port allocate ports tcp --to <machine>:eth0:8081 --from <your address>
    python3 -I tests/rounds/deaf.py ask <address> <port> deaf.jsonl each 10
    python3 -I tests/rounds/deaf.py check deaf.jsonl <when the server crashed, in ns of CLOCK_MONOTONIC_RAW>

Without `--from` virtax lets every address reach the port, whatever the server's own firewall says.
The program goes on by itself in the machine. The third command runs from before the crash until some looks after it, and
SIGTERM ends it. When the order to crash was given is `asked_ns` in the `events.jsonl` of the crash round, on the clock of
the computer that ran `run.py`, so `deaf.py` has to ask from that one. Each line of `deaf.jsonl` is one look: `said` is the
answer that came first, with the counts, what /proc/interrupts has for the timers and the queues, and to which processor
each queue belongs (`to`). `new` has each new connection with its own port, the ms until it was answered or null, and the
processor on which it came in, or the error.

## The traps of a hardware breakpoint

These have their own form too. In a machine with two processors `traps.py` writes a word that it watches, and counts after
each turn whether every write trapped.

| Program | What it does | What it shows, and what it does not |
|---|---|---|
| `traps.sh` | Counts on one server, without a crash. `traps.py sum` holds the runs of two builds against each other. | Whether a machine on our build misses more than one on plain virtax. |
| `below.sh` | Two servers with plain virtax at the same time. The threads of their processors run where Linux likes, each on a processor of its own, or are moved on purpose. | Whether traps are lost below a test server. A real server has no KVM below it. |
| `paused.sh` | One server that runs on one processor, with plain virtax. The monitor of a machine is stopped 120 times for 1.3 s, without a crash. With `PLANTED` it leaves out some writes on purpose. | Whether a pause alone makes a machine miss some soon after, as after a crash. The rule and the answer stand in [results/traps-below](../../results/traps-below/README.md). |
| `traps-crash.sh` | One machine, or several at once, on any server with my build, also a real one. Somebody else orders the crash, and it has to fall into the turn in which a machine stood still the longest. | Whether a machine misses a trap from the crash on. Each is judged by itself, but it is one crash: what they went through together says less than as many crashes. With `PLANTED` it has to name the last machine and the turn. That the standstill lasted a second or more is asked since 27 December 2026, after the counted crashes, and they say the same with and without it. |

## Tests

`stand.py` plays a server on Linux loopback. The guest's program, both connections and all files are
the real ones. `test_accept.py` holds one played case for each way in which a crash round must not
pass, and shows for both judges that the case gets another answer without its check. Played rounds are
made anew in each run and are never saved: a record under results/ comes from a real server only.

Until 24 December 2026 a round of `test_a_lost_number_that_was_written_again` could say PASS, which happened in 3 of 317
plays. That was a fault of the played server and not of the judges: its disk was to have the lost number back after two
more numbers of the guest, but it counted the lines of the guest's console too, and was whole again before the guest
looked. Now only numbers count, and the real guest writes each number once.

When played crashes say `no_request_met_the_crash`, look at two times in the files of the round. A pause of more
than 500 ms between an answer and the next request means that the caller did not get to run. It does not wait for
its own disk since form 5. A `kernel_changed` before the last request means that the played server came back
sooner than the caller could ask: `boots` in `stand.py` is that time. The guest has each number on its disk
before it answers, so a slow disk makes slow answers. That is why the files of these tests lie in memory.
