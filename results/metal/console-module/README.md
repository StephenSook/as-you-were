# Why a rented server hung at an ordinary restart

In the night to 24 December 2026 one of the two servers did not come back from an ordinary restart. Its hardware watchdog had to end it. Neither virtax nor As You Were was installed on that server. What was loaded was a small kernel module of ours for the tests, which sends what the kernel says to another computer (`tests/metal/wire`). Later that day the same server was restarted three times, once in each way, with the watchdog set to 300 s before each. <!-- not a result: the setting -->

| The module | Back after | The server's own word for the reset |
|---|---|---|
| none | 77 s <!-- not a result: one restart, log.txt --> | software |
| the repaired one | 86 s <!-- not a result: one restart, log.txt --> | software |
| the old one | 368 s <!-- not a result: one restart, log.txt --> | the hardware watchdog |

**The cause.** With the old module the last lines on the console are "unregister_netdevice: waiting for enp1s0f0np0 to become free", again and again until the watchdog. The module held on to the network card while Linux wanted to take it down, and Linux waits for that without an end. The repaired module lets go of the card when its driver takes it away. Neither it nor no module at all gives this line.

**What it does not show.** One restart each. The module is not in a release, and no counted round used it: the console of the rounds comes from the server's serial port.

**The files.** `before.txt` the module that was loaded, and that the watchdog ran. `console.txt` what the old kernel said on the serial port after the order to restart, and the next kernel's word. `after.txt` the reason of the reset. `bash results/metal/check.sh` prints the table's lines again.
