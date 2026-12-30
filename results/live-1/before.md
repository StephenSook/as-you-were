# Plan for the live page: a real server crashes every two hours, 33 times, from 1 to 4 January 2027

This page is a plan. It says nothing about what comes out. It is public before the first crash.

I crash the Linux of a rented server on a fixed schedule, and the live page shows what became of the machines on it. The first crash is on 1 January 2027 at 12:00 UTC and the last one on 4 January at 04:00 UTC. The page ends on 4 January at 06:00 UTC.

## What the page is, and what it is not

- **It is 33 separate crashes.** It is not one machine that lives for three days. Before each crash the server gets a usual start, and two new machines are made on it.
- **The page only reads.** It reads this schedule and one data file, `now.json`, from a public repository that has nothing else in it. It never talks to a server. There is no button that crashes anything.
- **News can be up to 10 minutes late.** The file is sent every 5 minutes, and GitHub can hand out the one before for 5 minutes more. The page shows the time of its last news.
- **Every crash of the schedule has a row from the start,** also before its time. A crash that was never played says "no result". So a loss cannot go away.

## One crash

1. Up to 20 minutes before its time the server gets a usual start. Then `raise status` has to say yes.
2. Two machines are made. A second server, which never crashes here, opens three connections to them. On one it asks, on one it only listens, and on the third one it has numbers confirmed that the machine writes to its disk.
3. At the time of the schedule the server's Linux is told to panic, by `echo c > /proc/sysrq-trigger`. The order comes some seconds after that time. When the machines are ready later, it comes later, but never more than 20 minutes.
4. The second Linux takes over. The same is read as after each crash of `results/rented-13`, and three counters count the raw files.

The programs of the round are those of `results/rented-13`, unchanged. [`frozen.txt`](../../tests/live/frozen.txt) has the SHA-256 of each. What I put around them for this page is in [`tests/live`](../../tests/live/README.md). The build is the same too: the public release `build-969a6ec05115`.

## The words

| Word | When |
|---|---|
| **HELD** | All three counters say so, and the server was whole again and protected within 240 seconds. All three connections are open, and every confirmed number is on the disk. |
| **LOST** | A machine did not go on: it started anew or gave no answer, one of the three connections ended, or a confirmed number is missing or wrong. |
| **NOT HELD** | The crash was ordered, no loss was seen, and something of HELD is missing. So also when a counter does not know, or when one of my programs broke. |
| **NOT BEGUN** | The round broke off before its crash was ordered. |

These rules are those of `results/rented-13`, with one crash in a round and not two. For each round `now.json` also has the longest time that any of the three connections waited for an answer. When a connection never spoke again, that is the time until its end was noticed.

A row without one of these words says:

- **planned:** its time is still to come.
- **being played:** its time has come, and the round has no word yet. `now.json` names that round itself, so the page does not guess it.
- **no news:** its time has come, and the last news are from before it, or too old to say what happens now. A round that has no word 30 minutes after its time says this too.
- **being judged:** the crashes were stopped, and the round that was played then has no word yet. `now.json` names this one too.
- **no result:** its time has come and no round was begun.
- **will not be played,** and after its time **not played:** the crashes were stopped before it.

The page itself says one of these:

- **Live:** the last news is less than 20 minutes old.
- **No news since:** it is older than that.
- **Paused:** my own computer does not answer. It signs the logins on the server's console. Without the console I could not see how the server dies, so then no crash is ordered.
- **Ended:** the schedule is over, or one of the rules below ended it.

## When it stops

- **After two losses in a row.** Only a round that is HELD ends a row of losses.
- **After three losses in all.**
- **When a safety check fails.** One failure is enough, and every doubt counts as one:
  - a program is not the one that is named here
  - the server does not say that it is protected before a crash
  - its hardware reports a fault
  - a port of a machine was open to others, or it is not known whether it was. A round that took too long and had to be ended counts here too
  - one of my programs broke off in a round
  - a word that may not go out was on the console or in the file for the page. It is not sent

After a stop no crash is ordered any more, and `now.json` says why. The rows of the schedule after it say that they are not played. After a single loss the files are saved, the server gets a usual start, and the next crash comes at its time. A round that was missed is not made up for, and no round is played twice.

**A loss stays where it is.** The program that sends the file refuses one in which a round that was public is missing or has another word. A round that was public as being played or judged cannot go away without a word either.

## What I expect

33 of 33. A loss would not be a surprise. If one crash in 100 is lost, at least one of 33 is lost in 28 of 100 such weekends. <!-- calculated: 1 - 0.99^33 = 0.282 -->

If the 50 rounds of `results/rented-13` end in a loss, this page begins only when I have decided so after I saw that loss, and then it says it at its top.

## What is judged

**The organizers judge the last commit of this repository on 2 January 2027, 23:59 CET, which is 22:59 UTC.** After that moment I change nothing here until the judging is over.

- Crashes 1 to 18 are due before it. What came out of them by then is in this folder.
- Crashes 19 to 33 come after it. They are on the live page and in its data file only, and the page says so.
- The raw files of all rounds come into this folder when the judging is over, also those of a loss. Addresses, keys and the provider's ids are taken out, and a word in brackets stands in their place.

## What it cannot show

- **That this always works.** With 33 of 33 held the true share could still be 89 of 100. <!-- calculated: Clopper-Pearson, two-sided, 95%, 0.025^(1/33) = 0.894 -->
- **A crash that is not ordered.** All of these are ordered in the same way.
- It is one server, one kernel and two machines at a time.

## The logins

The second server has a key of its own for the one that crashes, and it may give only the orders of the test. My own computer signs the logins on the console. Both end on 4 January 2027 at 06:00 UTC. While a round runs I do not log in to the server by hand. If I do, that round is not held.

## The schedule

All times are UTC. The processor on which each crash comes is drawn, out of all but processor 0. The number comes from the public beacon drand: from the round in the last column, which is due 10 minutes before the crash. `order.py` of `results/rented-13` makes the processor out of it, and the first number that it prints counts.

| Crash | Time | Round of the beacon |
|---|---|---|
| 1 | 2027-01-01 12:00 | 35333612 |
| 2 | 2027-01-01 14:00 | 35336012 |
| 3 | 2027-01-01 16:00 | 35338412 |
| 4 | 2027-01-01 18:00 | 35340812 |
| 5 | 2027-01-01 20:00 | 35343212 |
| 6 | 2027-01-01 22:00 | 35345612 |
| 7 | 2027-01-02 00:00 | 35348012 |
| 8 | 2027-01-02 02:00 | 35350412 |
| 9 | 2027-01-02 04:00 | 35352812 |
| 10 | 2027-01-02 06:00 | 35355212 |
| 11 | 2027-01-02 08:00 | 35357612 |
| 12 | 2027-01-02 10:00 | 35360012 |
| 13 | 2027-01-02 12:00 | 35362412 |
| 14 | 2027-01-02 14:00 | 35364812 |
| 15 | 2027-01-02 16:00 | 35367212 |
| 16 | 2027-01-02 18:00 | 35369612 |
| 17 | 2027-01-02 20:00 | 35372012 |
| 18 | 2027-01-02 22:00 | 35374412 |
| 19 | 2027-01-03 00:00 | 35376812 |
| 20 | 2027-01-03 02:00 | 35379212 |
| 21 | 2027-01-03 04:00 | 35381612 |
| 22 | 2027-01-03 06:00 | 35384012 |
| 23 | 2027-01-03 08:00 | 35386412 |
| 24 | 2027-01-03 10:00 | 35388812 |
| 25 | 2027-01-03 12:00 | 35391212 |
| 26 | 2027-01-03 14:00 | 35393612 |
| 27 | 2027-01-03 16:00 | 35396012 |
| 28 | 2027-01-03 18:00 | 35398412 |
| 29 | 2027-01-03 20:00 | 35400812 |
| 30 | 2027-01-03 22:00 | 35403212 |
| 31 | 2027-01-04 00:00 | 35405612 |
| 32 | 2027-01-04 02:00 | 35408012 |
| 33 | 2027-01-04 04:00 | 35410412 |
