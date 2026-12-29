# S503: hibernate, restart, wake after a comeback. Plan, written before the first crash (UTC time of writing below)

Question: after a crash the server runs in its second Linux (fewer processors, some memory away). An operator wants a clean server without
losing the machine. There is no other server to move it to. Does this work: `vx machine hibernate`, a usual restart, `vx machine wake`?
And is the machine then protected again, so that the next crash is held?

One round, on one virtual server (4 processors, 8448 MiB), one machine, a caller that asks and one that listens:
1. A crash and its comeback, as tests/chain/chain.py plays and counts it.
2. `vx machine hibernate --wait`. Then the server restarts with `systemctl reboot`. It has to have all 4 processors again and to say that it
   is protected.
3. `vx machine wake --wait`.
4. New connections to the same port. Same start of the machine and of its program, the count goes on, no wrong page: the memory was kept.
   The two old connections: it is written down whether they go on. virtax promises nothing of them that I know; whatever comes is told.
5. A second crash. It has to be held on the new connections, as any crash.
6. The machine's file: one start only, and every line that came to any caller is in it.

Rounds: 2 with 16489dd1d (join-113), 2 with 969a6ec05. Seeds 1 and 2 for both. All rounds are told, also one that is lost.
HELD: 1 to 6 as written (4 without the old connections). LOST: anything else. NOT BEGUN: before the first crash; it is played again, and told.
Uncounted, virtual, one kind of machine, the usual virtio drives of the test servers, nothing planted.
Written 2026-12-29 02:53:52 UTC

After the first round (969a6ec05, seed 1, 02:55 to 02:57 UTC). The machine kept its memory through hibernation, restart and wake. My program then said LOST, and
that was its own mistake: the machine counts everybody who asks in one row, and the old connection had begun to ask again by itself, so a number was missing on the
new one. The second crash was not played. The round is told as it is. Changed before the next crash: the program looks in the machine's file whether each number
came to one of the two that ask, waits up to 150 s for the old connections, and says after the second crash what became of them. Seed 1 is played again.
Added 2026-12-29 02:58:40 UTC
