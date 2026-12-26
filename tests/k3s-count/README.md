# What the two K3s nodes and their clients did

Use Python 3.12. The counter uses only the standard library.
Give it one or more folders. Keep the recordings out of Git.

```text
python count.py rounds/a rounds/b rounds/c rounds/e
python -m pytest -q test_count.py
```

Only the tests need pytest. On this PC the local test install is in
`.pytest_cache/runner`. In PowerShell, set `$env:PYTHONPATH = "$PWD/.pytest_cache/runner"`
before the test command to use it. Tests work on temporary copies.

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

## Where the description differs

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
