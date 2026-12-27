# A machine whose monitor alone is killed, while the server's Linux runs

27 December 2026, one virtual server on a computer with an AMD EPYC 4345P: 6,144 MiB, 4 processors, SeaBIOS, a kept region of
1 GiB and a kept disk of 1 GiB. It was installed from the release archive of de53afe1b by its own installer
(`as-you-were-de53afe1b208-x86_64.tar.xz`, SHA-256 `f1dc561f2458f20e2c8d360658f55022b8c23e2cf29eb7823fe22c04c988716a`).
`programs.txt` has the hashes of the programs on the server. Played once, and no part of a series.

**The machine ended and stayed stopped, as with virtax alone. Nothing started it again by itself, and it did not go on in its
memory. `vx machine start` started it from its disk, where the word that it had written before was still there.**

## What was done

`expected.txt` was written before the play and says the same steps, and what we expected of each.

1. A machine of 512 MiB, named `dead`, was made from the guest's disk. `raise status` said yes, with 1 machine.
2. In the machine: its boot id, its uptime, and a word written to `/root/dead-word` with fsync.
3. Three monitors (`virtax-vmm`) ran on the server. The one that held the machine's folder in `/keep/machines` open was ended with
   `kill -9`, and nothing else.
4. For 60 s, every 2 to 3 s: what `vx machine get` said of the machine, and whether a monitor held its folder.
5. Then the worker's lines about the machine, `ls /keep/machines` and `raise status`.
6. `vx machine start`, and then in the machine its boot id, its uptime and the word, and `raise status`.

## What came of it

| UTC, cut after the millisecond | What |
|---|---|
| 03:28:31.813 | the worker: "the machine runs" |
| 03:28:35.847 | `kill -9` of the monitor that held the machine (`killed.txt`) |
| 03:28:36 and 03:28:38 | `vx machine get`: running |
| 03:28:38.682 | the worker: "the machine's vmm is gone: nothing listens on its socket" |
| 03:28:38.684 | the worker: "a region is given up" |
| 03:28:38.788 | the worker: "the machine is no longer on this worker" |
| 03:28:38.800 | the worker: "what was kept of the machine, which is over, was taken away" |
| 03:28:40 to 03:29:34 | `vx machine get`: stopped, and wanted stopped, at each of 25 looks. No monitor held the machine's folder at any look |
| after the 60 s | `/keep/machines` has no folder of the machine. `raise status`: yes, 0 machines |
| after `vx machine start` | the machine runs, with another boot id and 1.51 s of uptime. The word is there. `raise status`: yes, 1 machine |

Against what we had written down before:

- a. The worker said that the monitor was gone 2.8 s after the kill, and `vx machine get` said stopped from its look at 03:28:40,
  about 4 s after the kill. Expected: within 10 s.
- b. It stayed stopped for the whole 60 s, and no monitor took it up. As expected.
- c. Whether the machine's folder in `/keep/machines` was there right after the kill was not looked at. The worker took it away
  3.0 s after the kill, by its own log, and it was gone at the end of the 60 s.
- d. After `vx machine start`: another boot id (`inside-before.txt`, `inside-after.txt`), an uptime below 60 s, and the same word.
  As expected.
- e. `raise status` said yes before the kill and after the start, with 1 machine. As expected.

virtax alone does the same by its code: when a worker reports a running machine as stopped, the cluster sets what is wanted of it
to stopped as well, so nothing starts it again (`transitioned` in `virtax/cluster/src/apply.rs`, which is virtax's own file in our
tree). With virtax v0.1.18 alone a caller of such a machine heard silence, and virtax said stopped
([`silence-1`](../silence-1), case `killed`).

## What this does not show

- One play, on a virtual server. No crash of the server was in it.
- Only `kill -9` of the monitor. A monitor that ends in another way, or that hangs, was not tried.
- The machine had one processor and did nothing but wait. What it had in its memory was not looked at after the kill: its new
  start had another boot id.

## Files

| File | What is in it |
|---|---|
| `expected.txt` | what we expected, written before the play |
| `ready.txt` | the installation and the start of the server. Two lines with the server's address are taken out |
| `programs.txt` | the hashes of our programs and of virtax's on the server, and the line that its Linux was started with |
| `scripts.txt` | the tree whose test scripts made the server |
| `machine.txt`, `status-before.txt`, `inside-before.txt`, `word.txt` | steps 1 and 2 |
| `vmms-before.txt`, `killed.txt` | the monitors that ran, the one that held the machine, and when it was killed |
| `sixty.txt` | step 4 |
| `after-sixty.txt` | step 5: the worker's lines about the machine, `ls /keep/machines`, `raise status` |
| `start.txt`, `inside-after.txt`, `status-after.txt` | step 6 |
| `end.txt` | `vx machine get` at the end, `ls /keep/machines`, and the last 300 lines of the worker's log. One variable of the machine's image, `GPG_KEY`, is taken out |
| `console.txt.xz` | the server's console. One word, the name of an application in Ubuntu's own list of AppArmor profiles, stands as `(name)` |
| `faults.txt` | what `tests/qemu/server.sh faults` found in the console: nothing |

`tests/rounds/test_monitor_killed.py` holds this page against the files.
