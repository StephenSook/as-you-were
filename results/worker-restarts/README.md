# The worker is started again, and then the server crashes. UNCOUNTED

These rounds are not counted, and no number of a text may come from them. They were played to try the scripts and one
repair, once each, with a build from before the named one. Their judge is `tests/rounds/worker.py check` and not one of the
two judges of the counted rounds.

One virtual server with four machines: `stays`, `lost` and `strict` (label `recovery=strict`) were kept, `plain` was
started while the kept disk had no room for it. A caller asked them all the time, over connections that stayed open.

| Folder | What was done | What the judge says |
|---|---|---|
| `restarts` | virtax's worker started again three times with `systemctl restart`, no crash | all as it has to be: each machine kept its monitor, its Linux and its connection |
| `crash-after` | a real crash of the same server, with the same machines, right after that | all as it has to be |
| `crash` | a real crash of a new server | all as it has to be |

In both crashes the record of `lost` was damaged on purpose right before. It was not started and said why, and ran again
from its disks once a person had stopped and started it. `plain` was started again from its disks and said so. `stays` and
`strict` went on.

What this does not show: how often it goes well (one round each), more than one server, a move, a real server. The longest
time without an answer is what the caller saw on a computer that others used (load 16 to 37), and no measure of the way back.

All files are as they were captured, but `console.txt` of both crashes is not here: a line that the server's own system wrote
into it does not go through this repository's check before a push, and a capture is not changed for that. `SHA256SUMS` has
its sum. So `sha256sum --check` names it as missing, and `worker.sh check` too, which looks at these sums. `worker.py check`
does not read that file.

Played on 24 December 2026 from 12:21 to 12:26 UTC with the release and the scripts of
b4b3af32e3fdd8ecc9796fd0554e7d3635ac2b4b (`turn.txt`).

The judge has to be the one of that time, for example the one at ccd0b000f. Since then a machine that did not come back is
`stopped` for the cluster, and the judge of today asks for that. The build of these rounds still called it `running`, so
both crashes are wrong for the judge of today in that one point.

    git show ccd0b000f:tests/rounds/worker.py > worker-then.py
    python3 worker-then.py check results/worker-restarts/restarts
    python3 worker-then.py check results/worker-restarts/crash-after
    python3 worker-then.py check results/worker-restarts/crash
