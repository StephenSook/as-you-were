# S177: the server panics while a point of a machine is taken. Plan, written before the first round (time below)

`vx machine capture <machine>` takes a point: the machine's memory and disks at one instant. For that the machine stands still for a moment, and then its state is written out.
Question: what becomes of the machine, of the command and of the point when the server's Linux panics in the middle?

Virtual servers of the usual kind, build 969a6ec05, one machine (512 MiB) with two callers, judged as in every row (tests/chain/chain.py). First, without a crash, the
command is timed three times, and the callers' longest wait says how long the machine stood still. Then six rounds, each on a server started anew: the command is given on the
server itself, and in the same command the panic is ordered after a part of that time: 10, 30, 50, 70, 90 and 110 % of the middle one of the three times.
Written down: did the machine and both connections go on, for how long was nothing heard, what the list of points says after that (no point, a point that is ready, a point that
is not), and for a point that says it is ready, whether a new machine starts from it and has the memory of that instant (its program's count and start).
Expected: the machine goes on in six of six. A point is whole or it is not there. A point that says that it is ready and does not start, or a machine that is lost or stays paused, is a
fault, and the page says so first. The round with 110 % may come after the end of the command: it is told as it came.
Written 2026-12-29 03:53:00 UTC

After round 1 (10 %): it says NOT HELD, and that is the judge's word for a message that it did not know. raise had brought the machine back "and stands still as it did", because the
machine stood still for its point when the server's Linux ended. Both connections went on after that, for more than a minute, until the judge gave up. From now on the judge knows
that word too. What the callers waited is written down as before. 10 % is played again, with seed 1.
Added 2026-12-29 04:49:59 UTC

After the first pass (five rounds, the sixth with 110 % was not begun). In the first two the judge gave up as told above. In those after them the machine and both connections went on, and the crash left a point behind
that virtax did not call ready within 80 s; there my program stopped. So all are played again with a program that goes on, at the same moments, which are named in ms now: 20,
60, 100, 140, 175 and 215 ms after the command. (The times of the first pass had the login to the server in them, so the per cents said nothing. The command is timed on the server
now.) New in it: a point from before the crash is waited for and started too, so that it is known what a good one looks like. A point that is not ready is waited for 60 s, in the
round with 100 ms 600 s, and then it is removed. A new point is taken after that, and a machine is started from it. And one control, twice, 100 and 140 ms: no crash, but virtax's
worker is killed at that moment and started again. It says whether such a point is virtax's own way or comes from the second Linux.
Added 2026-12-29 04:56:57 UTC
After the round with 20 ms of the second pass (2026-12-29 04:59:08 UTC): the machine that was to start from a point was refused, also from the points from before the crash, because my order gave it no network device. Repaired; those starts are played in a round of their own at the end.

Added while the second pass ran, after its rounds with 20, 100, 60 and 140 ms and the control with 100 ms. A calm point was ready 0.26 to 0.52 s after its command, so the control with
100 ms, whose point was ready in the end, is one moment of several. After the second pass come three more controls (the worker killed after 20, 60 and 220 ms), the rounds with 20 and
100 ms again, because their points were not started, and one more with 140 ms in which a point that is not ready is waited for 600 s.
Added 2026-12-29 05:07:55 UTC

After the third pass: its round with 140 ms had a point that was ready, so nothing was waited for 600 s. So rounds with 60, 80 and 100 ms are played (seeds 15 to 19) until one has a
point that is not ready, and that one is waited for 600 s.
Added 2026-12-29 05:25:38 UTC
