# A server that crashes three times because of one machine

A server that goes on after each crash could also go on crashing, again and again, for the same reason. So the crash itself leaves a note for which machine the
crashed processor was at work, and the second Linux keeps a list of them. The third such crash within ten minutes keeps that one machine down, and the others go on.
[How it works](../../../docs/DESIGN.md) stands in the design. **It helps only where a machine is known to be the cause.** If a machine makes the server crash from an interrupt, no cause is
known, and nothing stops it from doing that again and again. That stands in [LIMITS](../../../docs/LIMITS.md).

Three rounds on 27 December 2026, each on a virtual server that was made anew, with the joined build 376e6b61b, a lab commit, not public under this id ([its id here](../../../docs/COMMITS.md)). They are trials and no counted series. No real server
is among them.

**What was played.** The server has three machines. A test module in its kernel makes the server die when one of them, `asks`, asks for it, and that machine
asks once a minute. After each crash `raise grow` makes the server safe again, and the module is loaded once more. A program outside holds two connections to each
machine: on one it sends numbers and gets answers (`ask`), on the other it only listens (`tell`).

| Round | What the server died of | Who is to blame | What had to come |
|---|---|---|---|
| [`machine`](machine), 02:08 UTC | in a call of the machine `asks` | `asks` | after the third crash `asks` stays down, and the other two go on |
| [`interrupt`](interrupt), 02:03 UTC | in an interrupt that only came while that machine was at work | no machine | all three go on each time. After the third crash the test takes its module away, or the server would go on crashing |
| [`machine-one-unheard`](machine-one-unheard), 00:58 UTC | as in `machine` | `asks` | as in `machine` |

**What came.** `machine` and `interrupt` ended as they had to. **`machine-one-unheard` came before them, and its judge says WRONG:** nothing was heard of `other-2`.
The program that listens to that machine began before the machine's own program did. It was refused, and ended. That it was refused is my word: the public file is empty. So nothing outside saw how that machine went through the crashes. I
repaired the listener (commit 1df93a78e) and played the round again. That is `machine`. Of the other two machines the judge had nothing to say against.

Each server had 4 processors, a BIOS and no IOMMU, and 2 GiB were kept for its machines, which had 2 processors and 512 MiB each. After the third crash I listened
for 105 to 106 s more.

How long each connection was silent at each of the three crashes, in s:

| Round | Machine | `ask` | `tell` | After the third crash |
|---|---|---|---|---|
| `machine` | `asks` | 4.10, 1.75 | 4.09, 1.77 | down |
| `machine` | `other-1` | 4.07, 1.76, 1.68 | 4.01, 1.74, 1.68 | goes on |
| `machine` | `other-2` | 4.09, 1.75, 1.68 | 4.07, 1.75, 1.68 | goes on |
| `interrupt` | `asks` | 4.00, 1.16, 1.45 | 4.00, 1.06, 1.40 | goes on |
| `interrupt` | `other-1` | 3.99, 1.12, 1.38 | 3.89, 1.07, 1.36 | goes on |
| `interrupt` | `other-2` | 4.00, 1.71, 1.41 | 3.92, 1.09, 1.40 | goes on |
| `machine-one-unheard` | `asks` | 3.79, 1.38 | 3.73, 1.34 | down |
| `machine-one-unheard` | `other-1` | 3.82, 1.32, 1.36 | 3.74, 1.37, 1.34 | goes on |
| `machine-one-unheard` | `other-2` | not heard | not heard | not heard |

Each machine that went on and was heard was the same start as before, and no number came out of order. It answered every number it was sent.

What `vx machine get` says of the machine that stays down:

> it ran when this server's Linux ended and did not come back: this server crashed 3 times in 10 minutes while it was at work for this machine. It stays down until
> somebody stops it and starts it again. It is not started from its disks by itself; to give up what it had in its memory, stop it: after that it can be started
> from its disks

Its `phase` in `asks.json` is still `running`. That is what virtax heard last, and [LIMITS](../../../docs/LIMITS.md) says so. The text above stands in `waiting`.

At the end of each round `raise status` said "protected against a crash of this server's Linux: yes". 3 of 4 processors ran, and 254 MiB of the server's memory stayed away.

## What this does not show

- One round of each kind that was heard in full. Two more were begun at 00:33 and 00:34 UTC and ended before any crash: the kept region was too small for three
  machines, and the second one was not made. Their files are not here.
- The crash is a planted one, in a module that only this test has. A real fault can die somewhere else, and then no machine is known to
  be the cause.
- That `asks` can be stopped and started again afterwards was not tried in this round.
- The first crash took about 4 s in all three rounds, and the later ones 1.1 to 1.8 s. Why the first crash of a new virtual server can take longer was asked on its [own page](../first-crash).
- Which build it was is my word. `programs.txt` has the hashes of the programs on the server. They are the ones of the joined build on that page.

## Count it again

    python3 tests/rounds/next/guilty/judge.py machine results/again/guilty/machine
    python3 tests/rounds/next/guilty/judge.py interrupt results/again/guilty/interrupt

Each prints `as it has to be`, or every reason against it. With `machine` and `results/again/guilty/machine-one-unheard` it prints the two reasons. `tests/rounds/test_again_guilty.py` does both and holds the tables against the files.
`tests/rounds/guilty.sh` plays such a round.

| File | What it is |
|---|---|
| `asks`, `other-1`, `other-2` | each machine's id and the port that was asked |
| `asks.json`, `other-1.json`, `other-2.json` | what `vx machine get` said of it at the end |
| `heard-*.jsonl` | each silence of a connection, and at the end what was heard in all |
| `crashes.jsonl` | the server's own list of its crashes, with the machine that is to blame |
| `console.txt.xz` | the server's console, with the three panics |
| `steps.txt`, `status.txt` | the times of the last comeback, and what `raise status` said at the end |
| `begun`, `ended` | when the round began and ended, in s since 1970 |

Taken out of the consoles: one word, the name of an application in Ubuntu's own list of AppArmor profiles, `(name)`, because my check of what goes
into this repository refuses it. Taken out of the nine `.json` files: the value of `GPG_KEY`, `(fingerprint)`. It is a variable of the Python image in which the machines run, and
my check for secrets takes it for one. The judge reads `console.txt`, so unpack it before: `xz -dk console.txt.xz`.
