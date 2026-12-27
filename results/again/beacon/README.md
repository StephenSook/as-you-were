# Crashes in a row whose moments a public beacon picks

**Neither of these two plans has been played yet.** They are public before the first crash of either. A trial of two crashes came before; the first plan says what it was.

| Plan | SHA-256 | What it is |
|---|---|---|
| [`third-ten-plan.txt`](third-ten-plan.txt) | 1c67f934aac2ea6c52398862a375faaf78732341e58c363aa4f86bde9826b97d | ten crashes in a row on one virtual server, the third such row |
| [`day-plan.txt`](day-plan.txt) | 6321dabdc57dd8e86007f8c69c6db8bd6227219c8d1840387365fb662ff29938 | crash after crash for 24 hours on one virtual server, or until the first fault |

- [`starts.txt`](starts.txt) has a line for each start, public before the virtual servers are made. So no start can be left out afterwards.
- [`programs.txt`](programs.txt) has the SHA-256 of the files that play and judge.
- [`../../../tests/chain/beacon.py`](../../../tests/chain/beacon.py) turns a number of the beacon into the pause and the processor of a crash. After a row it asks the beacon for each number again.

Both rows are about virtual servers. What a real server did with the build before stands on [the page of the second ten](../ten-joined/README.md).
