# A crash after an ordinary restart

Does virtax's worker still know which memory is whose, after the server was restarted in the usual way with several
machines on it? `tests/rounds/restarted.sh` restarts a server, lets three machines start again side by side from their
disks, and then crashes it. `tests/rounds/next/restarted.py` judges it from the files here.

| Folder | Build | Rounds | As it has to be |
|---|---|---|---|
| `named` | 35828c8be2ca0dca2aee1b3dc7f6003c5fa35fec | 3, counted | 3 of 3 |
| `control` | 365fe78ab60efa87008adcf102c3ac0320e88da1, from before the repair | 3, one call | 0 of 3 |

How many there would be was said before the first one: three rounds with the named build, and at most three calls of the
control, until one is wrong. The first call was.

In `control` the worker's record gives `region-1` to two machines right after the first restart, before any crash
(`before-1.json`). In the crash all three machines ran on, and the worker took back one of them: of the other two it says
that their memory is another machine's (`worker-1.txt`). After the next restarts machines did not start again.

What this does not show:

- Connections, how long the machines stood still, and their disks. No caller asks anything in these rounds.
- That the repair alone makes the difference. The control is an older build in other parts too. But what the judge finds
  wrong there stands in the record before the crash.
- More than one server and one order of events. It was one virtual server on a shared computer, on 24 December 2026.
- There is one judge. `recheck.go` does not know these rounds.

Both builds were packed by `tests/qemu/release.sh` and checked against their `release.txt`. The rounds came from a clone of
406fa80d1b62feb38ef93bacebb43cca5a83ffa7. The kept region of the server had 2 GiB, for three machines of
256 MiB (`region-1.json` to `region-3.json`, read right before each crash).

The server of the control was made by the scripts of its own commit. It got two links as a second name for one program,
because that build keeps `raise` in another folder than the scripts of today ask for: `/root/raise/programs/raise` and
`/usr/lib/raise/raise`, both to `/root/raise/raise`. Nothing else was changed.

Before these, calls ended without a crash, so they say nothing about either build: one of the named build, when the kernel
was busy loading the second Linux as it was asked for its room (repaired in 406fa80d1); and two of the control, whose
server was made by the scripts of the wrong commit at first, and lacked the two links after that. One restart of the named
build was played before the count to try the scripts. It went as it has to, and it is not counted.

In the third round of `named` 1 minute 59 passed between the order to restart and the order to crash, and 13 or 14 seconds
in the other two (`orders.txt`). It passed before the machines were asked. The likely reason is the way down of the server:
in later restarts of the same kind, which were not counted, most were through after 12 to 16 seconds and a few after 113
to 119. The server's journal of one of those shows that virtax's storage server took 100 seconds to stop, which is what
virtax gives it to bring its writes to the pool (`push_before_stop_seconds`). Every step after that took as long as in the
others. Of the third round itself no journal is left, so for that one it is not proven.

Files: `before-<n>.json` and `after-<n>.json` are what the server said right before the crash and after it: this Linux, the
one that died, the start of each machine, and the memory that the worker's record gives to it. `crash-<n>.txt` is the order,
`worker-<n>.txt` what the worker wrote as it took machines back, `placed.txt` how many starts had no room for a second
Linux.

    python3 -I tests/rounds/next/restarted.py results/restarted/named
    python3 -I tests/rounds/next/restarted.py results/restarted/control
