# The same crash of the same rented server, with something missing

Three controls for `results/rented-1`, played right after it on 24 December 2026, once each, in the order of `order.txt`. `before.md` was public before. In each of them the machine must not go on, and it did not.

| Control | What was missing | Both judges | The caller heard nothing for | Confirmed before the crash and on the disk after it |
|---|---|---|---|---|
| c-makers | all of As You Were: virtax 0.1.19 as its makers publish it | FAIL, the machine started anew <!-- fact: rented-controls-1-went-on-metal-plain-35828c8b --> | 68 s <!-- not a result: from judged/rounds.jsonl, one control --> | 0 of 155 <!-- fact: rented-controls-1-confirmed-before-on-disk-metal-plain-35828c8b --> |
| c-no-disk | the kept disk | FAIL, the machine started anew <!-- fact: rented-controls-1-went-on-metal-35828c8b-35828c8b --> | 80 s <!-- not a result: from judged/rounds.jsonl, one control --> | 0 of 617 <!-- fact: rented-controls-1-confirmed-before-on-disk-metal-35828c8b-35828c8b --> |
| c-no-capture | what the processors were doing | FAIL, the machine started anew <!-- fact: rented-controls-1-went-on-metal-35828c8b-35828c8b --> | 82 s <!-- not a result: from judged/rounds.jsonl, one control --> | 152 of 152 <!-- fact: rented-controls-1-confirmed-before-on-disk-metal-35828c8b-35828c8b --> |

**Why two rows have about 150 writes and one has 617.** The seed of a round says who speaks first. In c-no-disk it was the caller, as in the three rounds of `results/rented-1`, and in the other two it was the machine. Where the caller speaks first there are about four times as many writes. That is a difference between the seeds, and not between virtax and As You Were. <!-- not a result: `first` and the counts of judged/rounds.jsonl -->

The last two controls are one line in `again.txt`: together 152 of 769. Without a crash each of the three setups said PASS.

**How the two of ours failed.** Not by letting a broken machine go on. In both the second Linux came up, looked, refused, wrote down why, and started the server again through its firmware (`console.txt`):

- c-no-disk: "the machine is not protected: block boot: its storage server keeps no table of its requests in flight beside what is kept of the machine".
- c-no-capture: "nothing in kept memory says what the machines' processors were doing".

`raise status` had said no before the crash in both, with the part that was missing (`raise-status.txt`).

**The writes.** virtax alone tells a machine that a write is done before it is on the server's drive, which is its documented design and no fault. As You Were without its kept disk behaves the same. In c-no-capture the kept disk was there, and it kept every confirmed write although the machine itself was gone.

**The makers' build.** `turn-1-plain.txt` has the steps: our own `remove.sh`, a restart, the makers' installer, one more restart. The makers' own list of sums was checked, and `before.txt` says of all five programs that they are the makers' own, byte for byte.

**What it does not show.** One crash for each control, on one server. The times are those of one try. They hold the time that this server's firmware takes for a restart, so another server will be quicker or slower.

**The files** are as in `results/rented-1`. Curly quotes of a program's message are plain ones in `c-makers/kept.txt`. `turn-*.txt` is how the server was changed before each control and changed back after it.
