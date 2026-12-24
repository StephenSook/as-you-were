# One round, and who decides about it

A caller outside the test server opens two TCP connections to a guest and numbers its requests. Then
something happens to the server: nothing (`live`), a restart of the guest (`restart`) or a crash of
the whole server (`panic`). Two more rounds have no crash and a guest that does not answer: all its
processors stand still (`stopped`), or its old connections bring nothing more (`cut`). The caller goes on with the numbers on the same two connections and
writes down everything it asked and heard.

Two judges read these files afterwards: `judge.py` and `recheck.go`. They hold the same checks under
the same names and were written one after the other in two languages, so that a mistake in one of them
shows as a disagreement. The verdict that the caller itself wrote down is no input for them.

The form below is schema 4. It is fixed: a later need gets a new field, never a new meaning of an old
one. A round in an older form is INCOMPLETE. `test_form.py` compares the tables here with real files,
in both directions.

## When a crash round passes

Every point has to be shown by files of the round. One point violated: FAIL with its name. One point
not measured, or its file missing or empty: INCOMPLETE with its name. No switch turns a point off.

| | What has to be shown | Checks | Names of a violation | Names of a gap |
|---|---|---|---|---|
| 1 | The planted crash is on this server's console. A second kernel started after it with the record of the crash, and the server has another boot ID. It is known which kernel that was. | `crash` `taken_over` | `server_crashed_again` `same_kernel` | `missing_crash` `missing_crash_record` `missing_second_linux` |
| 2 | Requests of the caller lay between the order to crash and the sight of it. | `requests` | | `no_request_in_crash` `missing_crash_times` |
| 3 | The old connections carry replies after the crash. No number is missing, doubled or wrong. Each reply is signed with a secret that lies only in the guest's memory. | `numbers` `replies` `proofs` `word` `stream` `carried` | `out_of_order` `chain_or_challenge` `reverse_sequence` `clock_not_advancing` `times_disagree` `guest_fields` `wrong_word` `guest_silent` `connection_silent` | `missing_numbers` `missing_replies` `missing_proofs` `missing_verifier` `missing_word` `missing_stream` `no_reply_after_crash` |
| 4 | The guest spoke by itself on the old connection, with a line made after the crash. | `spoke` | `wrong_pulse` | `unproven_pulse` |
| 5 | It is the same life of the guest: same boot ID, same secret, same count of starts. virtax has the same record of the machine. | `same_guest` `starts` | `guest_restarted` `identity_changed` `machine_started_again` `machine_changed` | `missing_same_guest` `missing_starts` `missing_machine` |
| 6 | A new connection finds the same guest, and the checks of 5, 7, 8 and 9 find it well there too. | `new_connection` | `guest_restarted` `identity_changed` | `missing_inspection` `missing_new_connection` |
| 7 | Every processor of the guest ran again, and a timer that was bound to it started and fired. There are as many as the machine was made with. | `processors` | `processor_stalled` `timer_stalled` `processors_changed` `guest_kernel` | `missing_processors` `missing_timers` `missing_kernel` `missing_devices` |
| 8 | Every write that was confirmed before is on the disk. A new one was taken, confirmed and read back. | `disk` | `disk_lost_writes` `disk_readback` `confirmed_twice` | `missing_disk` |
| 9 | The host's end of the guest's serial port showed a new line after the crash. | `console` | `console_stalled` | `missing_console` |
| 10 | The server did not die by itself, see docs/ASSUMPTIONS.md. | before all others | `server_fault`, and the verdict is INVALID | `unchecked_server` |

`files` `events` `server` `questions` `order` and `closing` look at the files themselves: are they
whole, of this form, from one server and one planned round, and in order? Their names: `step_twice`
`server_replaced` `server_restarted` `missing_meta` `missing_server` `missing_trial`
`missing_boundary` `missing_questions` `unexpected_step` `other_virtax` `event_not_observed` and
`missing_` with the name of a file or check. A folder whose checksums do not fit is `wrong_checksum`.

All checks run, in the order of the list `CHECKS`, and every violation is named: after a crash of a
plain server `guest_restarted` and `disk_lost_writes` stand side by side. The one that is found
soonest stands in front. Only without any violation the gap that is found soonest is named.

A PASS has two names, so that one is not taken for the other. `crash_survived`: all ten points were
shown. `no_crash_continuous`: a `live` round, where nothing happened to the server and nothing is
shown about a crash. `restart`, `stopped` and `cut` can never be PASS.

Four things need a word more:

- **Memory does not vouch for the disk.** After a takeover the guest's memory lives, and with it the
  copy that Linux keeps of each file. So the guest reads its file of numbers and its count of starts
  with O_DIRECT, past that copy. Each number fills a block of 4096 bytes, because two numbers in one
  block would write each other again. Which numbers have to be there follows from what the caller
  asked and what was answered to it, not from what the guest says. A number that was on its way and
  not confirmed may be there or not, and after an `arm` also the word of the guest that follows it.
  What is there has to be whole and in order, with nothing after the last one.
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
| `open.boot` `open.pid` `open.start_ticks` `open.build` `open.disk` `open.shell_hash` `open.ram_hash` | The guest's identity: boot ID, its shell's number and start time, the hash of its program, of a marker on its disk, and of two secrets in its memory (one in the shell, one on a tmpfs). |
| `open.session` | A random number of the caller, the start of the chain. |
| `open.first` | Who speaks next after the event: `caller` or `guest`. |
| `open.streams` | 2: one connection from the caller to the guest and one back. |
| `open.cpus` | How many processors the guest has. |
| `open.starts` | How often the guest's program was started on this disk. virtax keeps no such count. |
| `open.word_ok` | The guest proved that it knows the word that it was told before the round. The word and its hash are in no file. Null: no word was chosen. |
| `boundary` | From here on the event happens. |
| `boundary.case` `boundary.seed` `boundary.event_id` | Which event, from which seed, and the round's own random name. |
| `dispatch` | Just before the server is told to crash. |
| `dispatch.server` `dispatch.event_id` | The server and the round. |
| `dispatch.offset` | The length of the server's console by then. Older lines count for nothing. |
| `panic` | The crash was seen on the console. |
| `panic.asked_ns` `panic.asked_ms` | When the order to crash went out, on the computer's clock and as `t_ms`. |
| `panic.seen_ms` | When the caller knew of the crash. The server died at some point between `asked_ms` and this, so answers can lie between the two. |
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
| `second_linux.server` `second_linux.event_id` | The server and the round. |
| `kernel_changed` | The server answers with another boot ID. |
| `kernel_changed.before` `kernel_changed.after` | Both boot IDs. |
| `kernel_changed.server` `kernel_changed.event_id` | The server and the round. |
| `traffic_stopped` | The numbered requests around the crash ended. |
| `traffic_stopped.reason` | `answered`, `new_start` if another start of the guest was found, or the kind of error. |
| `traffic_stopped.silence_ms` | The longest time in which the caller heard nothing. |
| `stream` | How the two connections ended. |
| `stream.result` | `continuous` or a name from the list above. |
| `stream.count` | The last number that was answered. |
| `stream.verifier` | What everybody needs to work out all proofs again. It is written after both connections are closed and holds for this session only. |
| `stream.waited_ms` | Only with `missing_reply`: how long the open request had waited. |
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
| `close.verdict` `close.reason` `close.first_count` `close.last_count` `close.chain` `close.console` | As there. |
| `close.boot` `close.pid` `close.start_ticks` `close.build` `close.disk` `close.shell_hash` `close.ram_hash` | As there. |

Two more steps are read and not yet written: `confirmed` (`txid`) and `read_back` (`txids`), for a
caller that uses a database. Every confirmed one has to be in the next list.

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

## meta.json

One line about the server and the plan. In a run folder it is `server.json`.

| Field | Meaning |
|---|---|
| `schema` | 4 |
| `case` `first` | As in the plan. |
| `trial` | One line of the plan, from cases.json and seeds.json. |
| `trial.case` `trial.round` `trial.seed` `trial.first` `trial.delay_ms` | What happens, the number of the round, its seed, who speaks next after the event, and the pause before it. |
| `trial.expected` `trial.reason` | What has to come out. |
| `trial.takeover` | The server holds a second Linux of ours. Then a crash has to be survived, and the version of virtax may be ours. |
| `event_id` | The round's own random name. |
| `server` | The number of the test server. |
| `start_ns` | `t_ms` 0 on the computer's clock. |
| `qemu_pid` `start_ticks` `end_ticks` | The process of the test server and its start time, before and after. It has to be the same one. |
| `server_boot_before` `server_boot_after` | The server's boot IDs. |
| `post_notifiers` | false: `crash_kexec_post_notifiers` is off, a crash goes to the second kernel at once. |
| `before` `after` | virtax' own record of the machine, before and after. |
| `before.id` `before.phase` `before.on` `before.made` `before.cpus` | Its ID, `running`, its server, when it was made, and with how many processors. |
| `after.id` `after.phase` `after.on` `after.made` `after.cpus` | The same. Only `after.phase` with `unknown` if virtax gave no answer. |
| `virtax` | The version line of `vx`. Of a plain server the one of the makers' release. A build of ours says 0.1.18 or 0.1.18+ayw.(hash), and its commit. |
| `stage` | How far the server came: `second_linux`, or `full_server` if it is a whole one again. |
| `by_hand` | What was done by hand to help, one line each. Empty for a round that counts. |
| `silence_ms` | As in `traffic_stopped`, null without a crash. |
| `disk_survived` | The marker on the guest's disk was the same in the end. |
| `provenance` | What ran. |
| `provenance.commit` `provenance.source_sha256` | The commit, and the hash of each program here. |
| `provenance.release_sha256` `provenance.guest_image` | The hash of virtax' release list, and the guest's image. |
| `provenance.kernel` `provenance.cpu` `provenance.nousershstk` `provenance.date_utc` | The server's kernel, its processor, that it runs without shadow stacks, and the date. |

`stage`, `by_hand` and `silence_ms` stand beside the verdict. No verdict becomes better by them.

## verdict.json

One line: what the caller itself could say. In a run folder it is `close.json`, and the verdict.json
there holds what the two judges say, see below.

| Field | Meaning |
|---|---|
| `verdict` `reason` | A crash round is INCOMPLETE with `recovery_checks_pending` here: the caller does not know the server. |
| `first_count` `last_count` | The numbers after the event. |
| `chain` | The chain at the end. |
| `console` | The lines that it heard at the serial port. |
| `boot` `pid` `start_ticks` `build` `disk` `shell_hash` `ram_hash` | As in `open`. |

## rounds.jsonl

One line for each round of a series, written by `run.py`. The verdict.json of a run folder has the
fields `reasons`, `confirmed` and `on_disk` too, and in place of `verdict` what each judge says:
`python` and `go`.

| Field | Meaning |
|---|---|
| `case` `round` `seed` `first` `delay_ms` `expected` `reason` `takeover` | The plan of the round, as in `trial`. |
| `verdict` | What came out. |
| `observed` | The foremost of `reasons`. |
| `reasons` | Everything that was wrong, or what was missing, or the name of the PASS. |
| `confirmed` | How many numbers were answered to the caller. |
| `on_disk` | How many of them a new connection found on the guest's disk. Null: it did not come to that, or what lies there is not the beginning of them. |
| `hits` | 1: the event reached the guest, and the round counts. |
| `stream` | How the two old connections ended. |
| `silence_ms` `stage` `by_hand` | As in meta.json. |
| `console_scan` | `checked`, or what the search for a server that died by itself said. |

## files

| File | Meaning |
|---|---|
| `guest-console.log` | The lines of the guest that the host's end of its serial port showed, written when they were heard. |
| `console-N.log` | From the console of server N: the planted crash, each later start of a kernel with its crash record, and each later crash. Nothing else of the console is kept. |
| `console-scan.log` | Written after the round: `checked`, or the lines of a server that died by itself. |

The names that the caller can write besides those above: `guest_error` `oversized_reply`
`malformed_reply` `original_connection_lost` `reconnected` `reconnect` `extra_reply`
`shell_challenge` `missing_reply` `missing_boundary` `missing_transcript` `missing_devices`.

## The network alone

These have their own form and no judge of the list above. Only `port.sh`, `opened.sh`, `asked.sh` and `late.sh` have a
machine that goes on after a crash.

| Program | What it does | What it shows, and what it does not |
|---|---|---|
| `network.sh` | A real crash, and `raise-net put` in the second Linux. | Every network object is there as before, and `put` calls no connection lost, broken, unfit, refused or without room: its answer stands in the line of the verdict. With `LATE` something of virtax changes between the last list and the crash. Whether a connection goes on is not looked at. |
| `port.sh` `opened.sh` | A crash round of `run.py` with a second machine beside its own, which holds many connections with a caller outside: opened by the caller through a public port (`port.sh`), or by the machine (`opened.sh`). On each only one side speaks. | Each connection goes on with every number, whether the machine or the caller has to speak first after the crash, also those opened in the last 5 ms before it, and UDP answers that were under way arrive. A round without such a late one is INCOMPLETE. So that there is one, the crash happens on a processor that is drawn for it and that runs nothing else then: what the last milliseconds are like when a machine or the packets of the card were on it, these rounds do not show. `LEAVE_OUT` plants a missing table, and the round then has to fail. |
| `asked.sh` | A crash with one caller outside, who asks one thing, hears the answer, and then neither side says anything for 5 s. | The way to the machine is still open then, after udev of the server's own system has looked at the devices that the second Linux made, and also after it was told to look at them once more. In the rounds above some machine always speaks, and whatever it says opens a way again. Virtax's own start does so too: it is held up for 10 s here (PLANTED), as late as it comes on a real server. The machine answers with a word that it made up before the crash; how it goes on otherwise is not looked at. |
| `switch.sh` | The round of `port.sh` with a switch before the server that passes nothing for the first 300 ms after the server's card came up (`SWITCH`), as a real one does for a while. The caller is the server's router here and keeps its hardware address through the crash. | The first packet comes at most 200 ms after the switch opened, and the connections go on as `port.sh` asks for. How long a real switch stays closed it does not show. |
| `late.sh` | The last list of the network and the dead Linux' memory do not agree when the server crashes: a public port came after the list (`LATE=port`) or was led to another machine (`moved`), a machine came after it (`machine`), a machine's entry was changed in the moment of the crash (`damaged`), or the tables of virtax cannot be found in that memory (`unread`). With `gone` both agree, and one of two machines cannot go on. | Every machine goes on, as the same start of itself. Each one that is in doubt is named and has no network, no machine gets a packet of another, and callers hear nothing, and are neither refused nor led to another machine, until virtax itself leads them again. How long that takes is measured. With a `raise-net` that believes the list alone `moved` fails: the callers of that port reach the other machine. |
| `follow.sh` | Changes the network of a running server, and tries to disturb the program that keeps the list. | The list is kept, and `raise-net status` says so when it is not. No crash. |
| `anew.sh` | Puts the network of a running server back over itself, and then virtax starts anew. A caller and a real machine send all the time. | Whether that new start loses a packet or a connection. No crash, and what `put` itself costs is only shown, not judged: it finds no dead Linux to read. Only a `raise-net` from before `b77af1822` can be used: a later one puts back nothing that a dead Linux does not confirm, and the script then ends with 2. |

Whether connections go on through a crash is shown by the rounds with a caller above, which count what a real machine
answers. `raise-net put` ends with 0 also when it had to leave connections out, because machines without some of them are
better than none. So a round that looks at `put` alone has to read its answer, as `network.sh` does.

## Tests

`stand.py` plays a server on Linux loopback. The guest's program, both connections and all files are
the real ones. `test_accept.py` holds one played case for each way in which a crash round must not
pass, and shows for both judges that the case gets another answer without its check. Played rounds are
made anew in each run and are never saved: a record under results/ comes from a real server only.
