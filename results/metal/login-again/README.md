# When a person can log in to the server again after a crash

Three planted panics of a rented server with As You Were itself (build 35828c8be) and one small machine on it, 24 December 2026. They are trials and no counted rounds. Another server beside it asked port 22 ten times a second for the name that ssh says first, with a ping beside it.

**What came of it.** The longest time in which ssh said no name was 6.61 s in the middle one of the three <!-- fact: login-again-ssh --> and 7.00 s at the longest. <!-- not a result: the worst of the same fact --> The ping was silent for 2.10 s <!-- fact: login-again-ping --> in the middle. The machine on the server went on after about two seconds as well: it does not wait for the server's own system.

**Before a repair it was longer.** In one trial of an older build ssh said no name for 11.42 s, asked in the same way (`results/metal/cloud-init`). <!-- fact: cloud-init-off-ssh-silent --> Since then the second Linux waits for the kept disk alone and not for every device of the server.

**What is left of it.** About 3.1 s are the server's SATA card. It has no drive, and Linux looks at its ten ports one after the other. <!-- not a result: from second-linux.txt, seen in each of the three --> The server's own system waits for that, the machines do not.

**What it does not show.** One server, one kind of start. A server with more services, or with a slower card, needs its own time.

**The files.** `reach.txt` each connection with its answer, and below it the ping. `second-linux.txt` the steps of the second Linux and what took its own system the longest. `status.txt` what `raise status` said before the crash. `log.txt` the trial's steps. The programs are `rig/login.py.txt` and `rig/login-ask.py.txt`.
