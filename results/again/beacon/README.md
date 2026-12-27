# Crashes in a row whose moments a public beacon picks

**Nothing here has been played yet.** There are two plans, each public before its first crash. A trial of two crashes came before; the plan of the ten says what it was.

| Plan | SHA-256 | What it is |
|---|---|---|
| [`third-ten-plan-2.txt`](third-ten-plan-2.txt) | c43fbd08dbd568657693b09ef4b74a8f32dcef9368a738bc7819ecdee71535a5 | ten crashes in a row on one virtual server, the third such row |
| [`day-plan-2.txt`](day-plan-2.txt) | 05b15b5290227448caa5426e4210ef11ba235b3c1ca36d91113fffe8a340ae35 | crash after crash for 24 hours on one virtual server, or until the first fault |

**Two earlier texts are not played.** They were public on 27 December 2026, 21:12:18 UTC, and named the build 592c7376d606. After that a real server showed a fault of that build: a graphics unit that has to stay off after a crash could get its driver again after a later
one. The files of that are not public yet. We do not want to show rows of a build with a fault that we know. By the first texts no row could begin before 04:00 UTC on 28 December 2026, and the new ones were public before that. Nothing had been started by the first ones.
Other tests with that build were played on the same evening, among them a second panic right after the first one. They are no rows of these plans, and their page is not public yet. What the new texts change stands in each of them.

| Not played | SHA-256 |
|---|---|
| [`third-ten-plan.txt`](third-ten-plan.txt) | 1c67f934aac2ea6c52398862a375faaf78732341e58c363aa4f86bde9826b97d |
| [`day-plan.txt`](day-plan.txt) | 6321dabdc57dd8e86007f8c69c6db8bd6227219c8d1840387365fb662ff29938 |

- [`starts.txt`](starts.txt) has a line for each start, public before the virtual servers are made. A start that has a line there cannot be left out afterwards. That there is none without a line is our own word.
- [`programs.txt`](programs.txt) has the SHA-256 of the files that play and judge. It is the same for all four texts.
- [`../../../tests/chain/beacon.py`](../../../tests/chain/beacon.py) turns a number of the beacon into the pause and the processor of a crash. After a row it asks the beacon for each number again.

Both rows are about virtual servers. What a real server did with an earlier build stands on [the page of the second ten](../ten-joined/README.md).
