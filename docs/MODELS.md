# What the models check, and what they do not

Two small models stand before the code of the second door. A model is a list of steps that programs can take. A model checker (TLC) tries every order of these steps inside fixed bounds and stops at the first order that breaks a rule.

- `models/Doors.tla`: one machine, its owner, and the two ways to take it over.
- `models/OneWay2.tla`: the control log of three servers, carried through memories of crashed servers. <!-- not a result: how large the model is -->

**Read this first.** No recorded crash was checked against them: they model a takeover by another server, which the build that I hand in does not do. A search is complete only inside its bounds. The bounds are small. Nothing here says that the code is right: the code has tests of its own. The models say which rules the design needs, and they show a short story for each rule that is left out.

## How to run

```
TLA_JAR=/path/to/tla2tools.jar bash models/check.sh
TLA_JAR=/path/to/tla2tools.jar bash models/twins.sh
TLA_JAR=/path/to/tla2tools.jar bash models/loose.sh
```

The jar is `tla2tools.jar` of release v1.7.4 of the TLA+ tools (TLC 2.19): `https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar`. It needs Java 11 or newer. The scripts refuse a jar with another SHA-256 than the one in `models/lib.sh`. This release is the pinned one because its file has not changed since August 2024; the file of the newer release 1.8.0 is replaced with every build of its makers.

A word after the name of a script runs only the searches with that word in their name, for example `bash models/check.sh doors-back`. A word that names no search fails.

- `check.sh` searches the right version to the end and shows the states that must be reachable. It asks for the words `No error has been found`, an empty queue, and the bounds and the number of states that `models/pins.txt` holds for that search. A finished search finds the same number of states on every run and on every machine, so a search inside other bounds, or over a changed model, does not pass with the old words: it says `UNPINNED`. (For that the models use no view: what a refused or dead writer no longer needs is set back inside the model.) A search that is cut off after `LIMIT` seconds (default 900) is `INCOMPLETE`. Both fail the script.
- `twins.sh` runs the broken versions that TLC has to catch. It fails when one of them is NOT caught.
- `loose.sh` runs the broken versions that are NOT caught, to their end. It keeps this page honest about rules that the models do not show to be needed.
- All three refuse a TLC jar whose SHA-256 is not the pinned one (`models/lib.sh`).
- `models/lib.sh` holds the bounds under one name each. All scripts use the same names, so a broken version always runs inside bounds that the right version passed.
- `long.sh` runs three long searches. The model checker saves where it is every 15 minutes, and a later run goes on from that save. For each search it writes `COMPLETE`, `ERROR`, `INCOMPLETE` (the time was up, with the number of states so far) or `GAVE UP` (the disk was full). <!-- not a result: a setting of the script -->
- `parts.sh` holds the parts in which a build machine runs `check.sh`, `twins.sh` and `loose.sh`, and checks that every search is in exactly one part. `parts.sh page` checks that the numbers of states on this page are those of `pins.txt`.
- The workflow `models` runs these parts on the build machines when something under `models/` changes, and by hand. It is no required check. Started by hand with `long` set, it runs one of the two long searches for up to 5 hours 15 minutes and keeps the save; a second start with `resume` set to the number of that run goes on from there. <!-- not a result: a setting of the workflow -->
- The last results are in `models/results/`. Each line says how long its search took and with how many threads. They were made with the jar of release 1.8.0 as it was on 23 December 2026 (its hash is in their first lines). The searches with the pinned jar must find the same numbers of states, because `pins.txt` did not change: a search with another number does not pass.

## The two doors (`Doors.tla`)

### What is in the model

- Three writers: the first Linux of the server (the owner at the start), the second Linux of the same server (door 1, it exists only after the first one panicked), and a neighbour (door 2).
- Three memories. Each holds one lane per writer. A writer writes into its own lane and then reads every lane of that memory, also its own. Two of three memories are enough. No program answers for a memory.
- One receiver that stands before the outside and before the disk. It holds a floor: the lowest owner number that it lets through.
- The pool of the machine's disk: a log of numbered batches. It only gets batches added, each at its own place. Nothing is ever cut off it.
- The node where the callers come in. While no owner is attached there, it would answer a packet with a reset. A writer can put a rule there that drops such resets (`Hush`).
- A take-over is: `Claim` and the preparation vote (a number higher than all seen), then `Hush`, then `Fence` (the receiver raises its floor, the old owner is shut out), then reading the winning state (`Restore`), then the acceptance vote (the state under the new number), then adding to the pool what it lacks of that state (`PutDisk`, one batch in a step, through the receiver), then `Start`, which goes through the receiver once more. Each of these is a step of its own, so the search also holds a writer that stops between any two of them.
- The owner makes answers and batches. A batch stays in the kept memory of its server, as a part of the machine's state, until a save that holds it is agreed. Only then the owner pushes it to the pool (`Push`). `Publish` writes a save and reads the lanes. `Release` sends an answer only when its save was agreed. The receiver knows which places of the queue it passed on, across owner numbers.
- An owner that was refused keeps its stopped copy. It may claim a higher number like any other writer, and go on from that copy (`Restore(c, "own")`). Point 3 below has the rule.
- A keep machine has none of this: its own second Linux takes it at once, and the neighbour never does.

| In the design | In the model |
|---|---|
| `Claim(machine, owner, boot, epoch)` | `Claim(c, e)`, then `WritePrep` and `LookPrep`. There is one machine. Owner and boot are the writer `c`: a program that starts again is another writer. |
| the rule that drops resets | `Hush(c)`, before the fence |
| `Fence(epoch)` | `Fence(c)` |
| reading the winning state | `Restore(c, "save")`, `Restore(c, "exact")` (the crash instant) or `Restore(c, "own")` (the stopped copy of a refused owner), then `WriteAcc` and `LookAcc`, then `PutDisk(c)`, then `Start(c)` |
| `Publish(epoch, save, digest)` | `Publish(c)`, then `WritePub` and `LookPub`. The digest is the state itself. |
| `Release(epoch, save)` | `Release(c)`, one answer per step, and `Note(c)` when the sender writes down that it left |

A crash is a program that takes no more steps. A hang that ends is a program that goes on later. The search tries every order, so it holds a crash and a hang of every program at every point, also between any two steps. Lost power of a server is its programs stopping and its memory lost.

### The rules, and the broken version of each

| Rule | In plain words | Broken versions that TLC catches |
|---|---|---|
| `OneOwner` | At most one copy can have an effect outside. | second Linux starts a strict machine without a vote; one vote is enough; an empty memory votes; an old write lands in a lane that is used again; a refused owner goes on without a vote of its own |
| `SafeAnswer` | Every answer that left belongs to the agreed state. Nothing the outside saw is taken back. | an answer leaves after one memory; no acceptance vote; the second Linux trusts its own crash instant over a newer owner; a refused owner goes on from its copy although it saw a newer state |
| `Once` | An answer with an identity leaves once. | the receiver keeps its record per owner number only |
| `AtMostTwice` | An answer without identity (UDP, ping) leaves at most twice. | every new owner sends the held ones again |
| `NoLateEffect` | No effect of an owner number below the floor. | the receiver does not compare the number |
| `Whole` | A copy that starts has memory, processors and disk of one instant. | crash instant read before its record is complete; no check of the number at the start; a refused owner goes on with its disk as it is; a writer that takes a state agreed before it does not go on with `PutDisk` |
| `Kept` | A new owner goes on from the whole agreed state. | state taken from the first memory read, not the highest; owner does not read the lanes after writing its save |
| `PoolAgreed` | The pool holds nothing that is not agreed. | the pool is put before the vote; the head of the vote ends one batch before the state that is put |
| `NotRefused` | No writer that won its votes meets a pool that is not the start of its state. | the pool is put before the vote; a writer takes the crash instant although a newer state was agreed |
| `NoReset` | No caller gets a reset because the machine changes its owner. | the old owner is shut out before the rule stands; an owner that starts takes away the rule of a writer with a higher number |

`Once` speaks only about answers that the receiver can tell apart. For the others the rule is `AtMostTwice`.

One rule of this model is not shown to be needed any more: the receivers refuse the old owner before the winning state is read. Its broken version (`read-first`) is NOT caught in a finished search (`models/loose.sh`). The reason: the pool gets only agreed batches, and the old owner can agree nothing after the preparation vote of the new writer. So nothing that the old owner still does between the reading and the fence changes what was read. The rule stays in the design as the stricter choice.

### What the model found in the design

Six things. Points 1, 2, 3, 5 and 6 are rules that the design did not have, or not in this form, and that are in the model now. Point 4 is a line that must be worded with care.

**1. "At most twice" needs a rule.** The design said that an answer without identity may arrive twice. Without a rule it can arrive once per owner:

1. The owner agrees a save that holds the answer, sends it, and stops before it wrote that down.
2. The neighbour takes the machine from that save (number 2), sends the answer again, and stops.
3. The second Linux takes the machine (number 3) and sends it a third time.

TLC finds this story when every new owner sends the held answers again (`resend-all`). The smallest rule that repairs it: **a new owner sends an answer without identity again only if it was made under the owner that it took the machine from.** For this the hold keeps, with each held answer, the owner number under which it was made. With the rule the line holds in every search. The price: after two take-overs in a row such an answer can be dropped without ever having left. For UDP and ping that is a lost packet.

**2. The start of a copy must go through the receiver.** A vote can end late. The neighbour wins number 2, raises the floor, reads the state, and writes its acceptance into two memories. It read one of them back. Before it reads the second back, the second Linux wins number 3 without touching that second memory, starts the machine and writes to the disk. Now the neighbour reads its second memory back. That memory shows nothing of number 3, so the vote of number 2 ends well, and the neighbour starts a copy on a disk that is no more the state it read. The receivers refuse every effect of this copy, so the outside sees nothing wrong. But the copy runs on a disk that does not fit its memory. The rule: **the receiver compares the owner number once more when it opens the disk for the new owner. A lower number does not start.** The design already lets the receivers compare the number at every effect. The model shows that the start itself is such an effect. Without it `Whole` breaks (`no-recheck`).

For the same reason an old owner can still end the vote of a save after a newer owner runs. That is safe: the save is part of the agreed state, and its answers are refused at the receiver. The code must not read "my save was agreed" as "I am still the owner".

**3. A neighbour that raises the floor and then stops leaves the machine standing still. The refused owner must have a way back.** The owner did not crash, it was only slow. The neighbour wins its number, the receiver raises its floor, and the neighbour takes no more steps. The owner is refused and stops its machine. Without a rule the machine stands still until some other writer wins a higher number: a healthy machine is lost by one wrong guess and one crash. The rule that is in the model now:

- An owner that was refused keeps its stopped copy and may claim a higher number.
- It goes on from its own copy only if, in its preparation vote, it saw no state under a higher number than the one under which the copy ran. Then no other writer made the machine go on, and the copy holds all that was agreed.
- Its disk is put back to the state of the copy through the receiver, under the new number. A row that the receiver refused before is written again.
- The acceptance vote and the start through the receiver are the same as for every writer.
- The answers that the copy made and that were not agreed stay held. They leave after the acceptance vote, like the held answers of any state that a new owner starts from.
- If it did see a state under a higher number, the copy is thrown away with those answers. They never left, so nothing is taken back. It then starts from the highest state, like a neighbour.

Three broken versions are caught: the refused owner goes on at once under the number of the floor, without a vote of its own (`back-no-vote`, two owners); it goes on from its copy although it saw a newer state (`own-first`, an answer that left is taken back); it goes on with its disk as it is, as if a refused row had landed (`own-disk-as-is`, memory and disk of two instants). `check.sh` shows the state where the machine runs again after the neighbour raised the floor and stopped.

**4. The two memories are counted when they are read, not when the answer leaves.** A vote counts a memory that it read before that memory was lost. With one memory lost this is safe, and it is searched. With two lost, an owner can still end one vote and send the answers of a save that now lies in one memory. Then no door can win anyway, so no copy ever goes back behind that save. The true line is: an answer leaves after its save was read back in two memories.

**5. The rule that drops resets belongs to a writer, not to the node.** Between the moment the old owner is shut out and the start of the new one, no one answers for the address of the machine. The node where the callers come in would answer a packet with a reset then, and the caller's connection would be gone for good. So a writer puts a rule on that node that drops such resets, before it shuts the old owner out, and the owner that starts takes the rule away. With one rule for all, this breaks: the second Linux puts the rule there, the neighbour (lower number, just starting) takes "the" rule away, the second Linux shuts the neighbour out, and the next packet is answered with a reset. In the model the rule carries the number of its writer, and an owner that starts takes away its own rule and those of lower numbers only. A rule of a writer that stopped stays until a higher owner starts. It only drops resets, so it does not harm an owner that is attached.

**6. The vote comes before the pool, not after.** A pool only gets batches added. A writer that takes the machine may choose a state that is newer than the newest agreed save: the crash instant, or its own stopped copy. The order was: read the state, put the disk there, vote, start. With a pool that only grows this breaks. The shortest story that the search finds:

1. The owner writes one batch. No save that holds it is agreed. The server panics, and the crash instant holds the batch.
2. One writer wins a number, shuts the owner out, takes the crash instant and adds the batch to the pool. It stops before its vote.
3. The other writer wins a higher number and takes the newest agreed save. The batch is not in it. Its `PutDisk` meets a pool that holds more than its state.

It cannot cut the batch off, and it must not start a machine on a disk that its memory does not know. So it is refused, with two of three memories in good order. The order in the model now is: read the state, vote, `PutDisk`, start. Then:

- The pool never holds a batch that is not agreed (`PoolAgreed`).
- Whoever claims after a vote finds the voted state in a memory and takes it, by the rule that was there already: the crash instant or an own copy only if no state under a higher number was seen. It adds what the pool still lacks. A writer that stopped in the middle of `PutDisk` does no harm.
- The vote of a writer that took the crash instant or its own copy is a whole save: the batches that the pool lacks lie in two memories before the pool gets the first of them. In the model the head of a vote is the whole state, so this is taken as given there. A vote that names the state without holding its batches would leave the next writer with nothing to add.
- In no search a writer is refused at the pool (`NotRefused`). The refusal stays in the model and in the design, as the answer to a pool that is damaged or that does not belong to the save. It is an outcome of its own: this writer does not start the machine and does not take an older state in its place.

Four broken versions are caught: the old order (`put-first`, by both new rules); a writer that takes the crash instant although a newer state was agreed (`image-first`); a writer that thinks the pool was put by the one before it (`put-once`); a vote whose head ends one batch before the state (`short-head`). `check.sh` shows the state where one writer stopped between its vote and the end of `PutDisk`, and a later one runs the machine from the same state.

A fault of the kind "the end of the pool goes back" cannot be planted alone in the new order: no writer ever meets a pool that holds more than its state. In the old order it is step 3 above.

### What the searches cover

Every line is one search that ended with an empty queue and no error. The numbers are in `models/results/check.txt` and pinned in `models/pins.txt`.

| Name | Bounds | States |
|---|---|---|
| `doors-two` | both doors race for ONE new owner number; 2 answers, the second without identity; one memory may be lost at any time | 11,008,656 |
| `doors-three` | TWO new owner numbers, so one door after the other, and a door that was refused tries again; 1 answer, without identity; no memory lost | 17,133,651 |
| `doors-3loss` | the same, and one memory may be lost at any time | 30,749,521 |
| `doors-ident` | two new owner numbers; 1 answer that has an identity; no memory lost | 17,001,340 |
| `doors-loss` | one new owner number; 1 answer; up to TWO memories may be lost | 588,389 |
| `doors-late` | the votes alone, with one write that lands late after its writer went on over a new connection | 50,970 |
| `doors-back` | the refused owner may come back. Only the neighbour and that owner claim, the second Linux does not; two new owner numbers; 1 answer, without identity; no memory lost | 4,594,078 |
| `doors-keep` | a keep machine: no vote, the neighbour never takes it; 2 answers | 616 |

Inside these bounds the search tries every order of the steps that the model has, for every program. A step of the model is one read or one write of the real system, or a few of them that the model takes as one: the list of steps is the list of actions in `Doors.tla`.

`Once` has nothing to look at where the only answer has no identity (`doors-three`, `doors-3loss`, `doors-back`), and `AtMostTwice` has nothing to look at in `doors-ident`. `doors-two` has one answer of each kind.

`check.sh` also asks for states that must be reachable, so that the searches are not empty: door 1 wins; door 2 wins; each of them goes on from the crash instant; both win one after the other; the old owner is refused while the neighbour runs the machine; both doors take the same number and both are refused; two memories are lost, each door claimed and neither gets a second vote; an answer without identity does arrive twice; the old owner is shut out and no new one runs yet, so a packet from outside meets silence and not a reset; the two stories of points 3 and 4 above, and the way out of the first, with the second Linux absent and with both doors there; a writer that stopped between its vote and the end of `PutDisk`, and a later one that runs the machine.

**Two searches of this model did NOT end.** They are not in `check.sh` and they are not results. `long.sh` and the workflow run them by hand:

- `doors-deep`, two new owner numbers together with two answers. The model as it was before the take-over was split into steps was cut off after 900 s with 59,105,828 states found and 9,662,115 still waiting, no error up to there (`models/results/incomplete.txt`). <!-- not a result: the search was cut off -->
- `doors-all3`, both doors together with the refused owner that comes back, one answer. It was cut off after 1500 s on a build machine, no error up to there. So the way back is searched to the end only with the second Linux absent (`doors-back`). <!-- not a result: the search was cut off -->

### What they do not cover

- More than one machine. Disk segments that two machines share.
- More than two new owner numbers. More than two answers. More than three memories.
- A neighbour or a second Linux that was refused and comes back: inside the bounds no number is left for it. Only the owner of the start comes back.
- A receiver that loses its floor or its record. The model has one receiver and it never forgets.
- A save that is torn or has changed bits. In the model a save is one value.
- A pool that is damaged, or a batch in it that no writer of the model put there. More than one disk of a machine. Segments of a pool, and a pool without a free one.
- A writer that stops in the middle of `PutDisk` with more than one batch to add, together with a second new owner number: the searches with two new numbers have one batch.
- A controller that starts again and keeps its owner number. In the model every program that starts is a new writer and needs a new number.
- A memory that comes back and is taken into the group again.
- A copy of the crash instant that is read while the second Linux already runs the machine in that memory. The model reads it in one step.
- A write that lands late is harmless in the right version by the way the model is written (a new connection has a lane of its own), not by search. Only the broken version is searched.
- For a keep machine: a disk write of the dead first Linux that lands after the second Linux went on.
- Time. No rule here says that something happens in the end. The model only says what never happens.

## The control log (`OneWay2.tla`)

This model came from the tests before the build. Three control servers keep one log. A writer writes into its own lane in a memory and then reads all lanes there. A crash keeps the memory, lost power empties it.

**The rule of a cut, as the model has it:** only a leader cuts its lane, only back to the part that its lane and its log share, with its new vote in the same head, and never from nothing. A lane is written on only after the part that is there. The flag `cb` says that a cut removed an agreed entry (`CutKeeps`).

| Rule | Broken versions that TLC catches |
|---|---|
| `Safe`: one leader per term, no agreed change lost | lane started again from nothing (two stories); restarted server with empty memory votes at once; it hears only one other; no read after the write; the lanes in the own memory not read at a vote; late write into a field that newer data uses |
| `CutKeeps`: a cut never removes an agreed entry | a leader cuts one entry more than the shared part |

**Four rules are in the model, and their broken version is NOT caught in any finished search.** The model does not show that they are needed. `models/loose.sh` searches each of them to the end and fails if one is caught after all (`models/results/loose.txt`):

- only a leader cuts (`anyone-cuts`);
- the new vote in the head of a cut (`cut-keeps-old-vote`);
- a server takes a newer log also out of its own memory (`own-memory-not-read`);
- a step from before a memory was emptied does not count any more (`old-step-counts`).

They stay in the design as the stricter choice.

**The rule of a cut is searched only without a failure.** In the three stories with failures no lane ever needs a cut (`loose.sh` shows it). A cut happens only in the search where two servers lead in turn through three terms, and that search has no crash in it. <!-- not a result: how large the model is -->

### What the searches cover

| Name | Bounds | States |
|---|---|---|
| `log-turns` | 3 terms, proposals up to 2 entries, NO failure; servers a and c lead in turn, b only lends its memory. A lane must be cut here. | 15,012,221 |
| `log-story` | 3 terms, proposals up to 3 entries, 2 failures, ONE story: a leads, crashes with a write on its way, comes back, leads again, loses power, then c leads | 1,327,368 |
| `log-allback` | 2 terms, proposals up to 2 entries, 4 failures, ONE story: a leads, all three crash, only b comes back with an empty memory, c may lose its power <!-- not a result: how large the model is --> | 602,211 |
| `log-alone` | 2 terms, proposals up to 2 entries, 2 failures, ONE story: a leads, a and b crash, c goes on alone | 28,697 |

**The number of entries is no hard limit.** A leader proposes only while its log holds fewer entries than the number in the table. But every server that wins a term adds one entry of its own, whatever the length. So with 3 terms and proposals up to 2 entries a log can hold 4. <!-- not a result: how large the model is -->

A story is a narrow search: it allows one course of failures and every order of steps inside it. The full search with three terms has no failure in it. With failures only these narrow stories are complete.

The same search of the earlier model, before the rule of a cut was made exact, had 14,997,929 states. The number here is higher because a cut now also writes the vote.

**One search of this model did NOT end**: `log-turns-fail`, two servers in turn through three terms with ONE failure (no late write). It was cut off after 900 s with 36,015,426 states found and 8,981,284 still waiting, no error up to there. It is not in `check.sh` and it is not a result. `long.sh` and the workflow run it by hand. Until it ends, a cut together with a crash is not searched to the end anywhere. <!-- not a result: the search was cut off -->

### What they do not cover

- A writer that reads its own lane back. In this model a writer reads the lanes of the others after it wrote, in `Doors.tla` it reads its own too.
- All three servers leading with failures at any time. That search has never ended. Do not write "three terms with crashes, full search". <!-- not a result: how large the model is -->
- Snapshots and a log that is shortened. Members that change. More than three servers. <!-- not a result: how large the model is -->
- A disk that holds less than the server's own lane. The model keeps a server's own log over lost power.
- A head and a body that are written in two steps. In the model a lane changes in one step.

## Beliefs the models rest on

They are in `docs/ASSUMPTIONS.md`, each line starting with "The models take as given". If one of them is false, the searches say nothing about that case. What each rule would not see is in `docs/LIMITS.md`.
