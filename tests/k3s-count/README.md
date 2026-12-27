# A third count of the rounds with K3s

What the rounds with a small Kubernetes ask, and what counts there, is in `results/k3s/orders.txt`. Two programs of
[tests/rounds](../rounds/README.md) decide it: `k3s_judge.py` for Kubernetes and `stock_judge.py` for the open sessions.
This is a third program. It was written without sight of those two, of their words, or of what the four recordings below were.
It was finished before the first counted round, and it is not changed once those have begun. Its word is shown as it comes out,
also where it differs from that of the judges.

The SHA-256 of `count.py` is `98b7cf93b077e40a0446af62188498f4e54c284518baca91f8354fac326df1b4`.

The four recordings are from trials, with letters in place of their names:

* `a` is the crash of trial-3, with our build 59704e324. It has no leases, settings or old row, because they were not asked for yet.
* `b` is the crash of trial-6 and `c` that of trial-7, both with virtax v0.1.19 alone.
* `e` is the case of trial-7 in which nothing crashes.

They lie packed in `rounds.tar.xz`, as the writer of `count.py` got them. The tests unpack them into a folder of their own.

Below, its writer notes that `b` and `c` lost their recent tables. With virtax alone, rows of the last seconds before a crash
are not safe yet when they are answered. This is how virtax is meant to work, not a defect: its page on
[writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says so of a flush.

This program says WENT ON, STARTED AGAIN, STARTED AGAIN and CALM of them. That is right for all four.

Its writer missed a download by curl. None is meant: the client is the program curl, and it holds one connection to Redis
open (`telnet://`), over which it sends a numbered PING and gets the number back.

It reads a folder for each case. `given.py`, which is not from its writer, lays such folders out from a round and
changes nothing in the files:

```text
python tests/k3s-count/given.py results/k3s/[0-9]* <new folder>
python tests/k3s-count/count.py <new folder>/*
```

All below is by the writer of `count.py`. The commits came here from a folder of their own. On the way two sentences of
[RULES.md](RULES.md) were put in other words, with the same meaning. The writer kept the recordings out of Git. They are here
now, so what is said below about where they lie was changed. `count.py` is byte for byte as it was.

## What the two nodes and their clients did

Use Python 3.12. The counter uses only the standard library.
Give it one or more folders. The recordings are in `rounds.tar.xz`.

```text
tar -xJf rounds.tar.xz
python count.py rounds/a rounds/b rounds/c rounds/e
python -m pytest -q test_count.py
```

Only the tests need pytest. They unpack `rounds.tar.xz` by themselves and work on temporary copies.

I committed RULES.md before opening the recordings. I did not seek or use
the other program's results. I documented the changes after inspection
before writing the counter. Folder and host names do not select outcomes.

The report checks bootID, Ready, events, pod UIDs, container IDs, restarts,
node leases and both watches. It compares full IDs and prints short prefixes.
It checks socket numbers, ports, state and session IDs against actual replies.
It separates recent inserts, the open transaction and the old.json probe.
The logs show guest startup messages. A server can still be starting while
Kubernetes shows Ready. Both boot IDs changed in b and c despite Ready.
Both lost the recent tables, even with a hostPath at the data mount in c.
These four rounds have no old.json, so the older commit remains unknown.

### Where the description differs

* psql.txt has rounded seconds since BEGIN, added prompts and console notes.
  The program checks it against clients.jsonl. It is a second view of that data.
* The client named curl sends Redis CLIENT ID and PING. No download is shown.
  The tests add a synthetic download with expected bytes and SHA-256.
* The files include benchmark clients. New probes carry the label "another".
  They have no separate socket samples. The answered batch can contain errors.
* Only observer times use nanoseconds. Logs and object fields use guest clocks.
  The order and the recorded panic differ. Gaps use successful replies only.
  Sparse probes and quiet watches cannot measure exact downtime.

Read counted.txt for the four reports and RULES.md for the decision limits.
