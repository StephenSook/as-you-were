# The live page: 12 of the first 12 crashes held

This is what came of the first 12 of the 33 crashes of [the plan](before.md), from the page's own data file as it was public at 10:06 UTC on 2 January 2027. I write it down here because the organizers judge the last commit before 22:59 UTC on 2 January. **Crashes 13 to 33 are on the [live page](https://stephensook.github.io/as-you-were/live/) and in its data file only.** Crash 18 comes 59 minutes before that moment, and that is too short for the tests that each change goes through here, so from crash 18 on none comes into this folder ([why](changes.txt)).

**12 of 12 are HELD.** One crash is one round: a usual start of the server, two new machines, three connections to them, and then the server's Linux is told to panic. In the held ones the longest silence of any connection was 14.3 to 14.8 seconds.

| Crash | Time, UTC | Word | The longest silence of any connection | Connections open | Confirmed numbers missing |
|---|---|---|---|---|---|
| 1 | 2027-01-01 12:00 | HELD | 14.6 s | 3 of 3 | 0 |
| 2 | 2027-01-01 14:00 | HELD | 14.7 s | 3 of 3 | 0 |
| 3 | 2027-01-01 16:00 | HELD | 14.4 s | 3 of 3 | 0 |
| 4 | 2027-01-01 18:00 | HELD | 14.8 s | 3 of 3 | 0 |
| 5 | 2027-01-01 20:00 | HELD | 14.6 s | 3 of 3 | 0 |
| 6 | 2027-01-01 22:00 | HELD | 14.8 s | 3 of 3 | 0 |
| 7 | 2027-01-02 00:00 | HELD | 14.6 s | 3 of 3 | 0 |
| 8 | 2027-01-02 02:00 | HELD | 14.6 s | 3 of 3 | 0 |
| 9 | 2027-01-02 04:00 | HELD | 14.6 s | 3 of 3 | 0 |
| 10 | 2027-01-02 06:00 | HELD | 14.6 s | 3 of 3 | 0 |
| 11 | 2027-01-02 08:00 | HELD | 14.3 s | 3 of 3 | 0 |
| 12 | 2027-01-02 10:00 | HELD | 14.4 s | 3 of 3 | 0 |

- **The words are those of [the plan](before.md#the-words).** HELD needs all three counters, all three connections and every confirmed number.
- **The raw files of these rounds are not here yet.** They come into this folder when the judging is over, also those of a loss. Until then these words rest on my programs' own report, and the counting cannot be repeated from what is here.
- [`now.json`](now.json) is the data file from which this table is made. Its history is in [the repository of the live page's data](https://github.com/StephenSook/as-you-were-live), with one commit every five minutes.
- [`changes.txt`](changes.txt) has what was changed after the plan was public, and the trial round before the first crash. [`trial/`](trial/) has that round's raw files.
- With 12 of 12 held the page shows that it works on this server, and not how often it fails. The [50 rounds of `rented-13`](../rented-13/README.md) were played on the same hardware.
