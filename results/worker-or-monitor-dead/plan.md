# S464: the worker or a monitor is dead before the panic. Plan, written before the first round (time below)

Question: raise relies on virtax's worker and on each machine's monitor. What does the server say when one of them is dead, and what does a crash do then? The least that has to
come is: it is told, nothing hangs, and what was alive goes on.

Virtual servers of the usual kind, build 969a6ec05, one machine with two callers that is judged as in every row (tests/chain/chain.py). Three kinds, two rounds each, seeds 1 and 2:
1. `worker`: virtax-worker is killed (SIGKILL) and kept stopped. 5 s later `raise status` is written down, and then the server's Linux crashes.
2. `monitor`: a second machine is there. Its monitor is killed (SIGKILL), and the panic is ordered in the same command, so that the worker has no time to answer.
3. `monitor-first`: the same, but the panic comes 20 s after the monitor's end.
Written down for each: what `raise status` said before, whether the judged machine and its two connections went on, how long that took, what the second Linux's steps and
`raise status` say of the machine without a monitor, what phase virtax gives it, and whether a new machine can be made after that.
Expected: the judged machine goes on in all six. In 2 and 3 the machine without a monitor does not go on by itself; it is named, and virtax starts it again from its disk or
says that it stopped. If the judged machine is lost, or something waits without an end (more than 180 s), the page says so first.
Written 2026-12-29 03:52:39 UTC

After the first round (`worker`, seed 1): no crash was played in it. My order ended everything in the worker's unit, and the machines' monitors are in it too, so the judged machine was
gone. `raise status` said so at once: "NOT PROTECTED: 1 machines run, and nothing would write their processors down in a crash". From now on only the worker's own process is
killed. And the crash is ordered also when the server says that it is not protected; what it says is written down. Seed 1 is played again.
Added 2026-12-29 03:58:08 UTC

After the rounds `monitor` 1 and 2: in both the other machine went on with its memory, as if nothing had been done to it. So the panic was faster than the end of the monitor, and
these two rounds do not show a dead monitor. A fourth kind is added, `monitor-100ms`: at least 0.1 s lies between the SIGKILL and the panic, and it is written down how many monitors are
left then. Two rounds, seeds 1 and 2. In three rounds before this (`monitor` 1, `monitor-first` 1, `worker` 2) my program also stumbled after the crash, at the new machine; it was repaired, and the judged machine's result in
them stands. The new machine is made in the rounds that follow.
Added 2026-12-29 04:18:03 UTC
