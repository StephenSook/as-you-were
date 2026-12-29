# S244, reports 2199 and 2164 on real programs. Plan, written before the first run (time below)

Two new virtual servers with virtax as published: v0.1.19 (has both faults) and v0.1.25. The same script on both.
- 2199: 150 times the worker is stopped, its device virtax-net0 is taken away, and the worker is started. Then the address is read. Right is 02:00:0a:40:00:01.
  Expected: some wrong on v0.1.19 (our report: 8 of 200 with a small program on v0.1.21), none on v0.1.25. If v0.1.19 has none wrong, this shows nothing.
- 2164: one running machine. Its monitor is held still (SIGSTOP), the worker is started again, 6 s later the monitor goes on. 15 s later: who holds the disk
  (`virtax-control layers`)? 3 times, and 2 times without holding the monitor still as the control. After each time the machine is stopped and started, so that a holder is named.
  Expected: no holder in 3 of 3 on v0.1.19, a holder in 3 of 3 on v0.1.25, and a holder in the controls.
Written 2026-12-29 03:15:35 UTC
The part on 2164 did not start in the first run: my script asked too early and without --config. Changed 2026-12-29 03:18:41 UTC, the test itself as planned.
