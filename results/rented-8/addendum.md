# What was done after the plan was public and before the first crash

All of this was on 28 December 2026. Times are UTC. No crash had been ordered yet. What happens at the end of the series is added below when it has happened.

- **The plan** was public at 13:05:14, by GitHub's list of activity of this branch.
- **The build** lay on the server already, as a copy of its release files. The SHA-256 of `release.txt` and of the program `raise` are those in `what.txt`. It was installed with its own scripts, `tests/metal/virtax.sh` and `tests/metal/raise.sh`, on a server from which the other cluster had been taken off. The kept areas have the sizes of rented-7: 8 GiB and 2 GiB, and 2,880 MiB for the second Linux.
- **Two steps of the installation were done by hand.** No file of the build was changed.
  - `virtax.sh` broke off at its last step, after virtax ran. It reads the name of the machines' image from `tests/qemu/server.sh`, and there are two lines with that beginning in this build. So the image name was a wrong one. That is a fault of this script for rented servers. I made the disk with the first of the two names and ran the script's step `keep`.
  - virtax's ingress node was not alive, because the server's firewall did not let virtax's own device `vx-ing` through. `docs/LIMITS.md` of the build names the lines that are needed. I added the three lines for that device, and no port. Two lines of the cluster test were still in the firewall, and stayed.
- **The trials without a crash** went through:
  - All readings were made once. The watchdog was set, counted down, and was stopped.
  - The look at 8 GiB of the server's memory found nothing wrong, and found the one byte that was changed on purpose.
  - The machine changed one byte of its own memory. The loop and the second counter both called both connections lost for it.
- **After the trials** the machine that was left was taken away, and the server got one usual restart.
- **The console.** The crashing server's text console is read by the server that asks the machine. The provider lets somebody in there only with a key. That key stays on my own computer and is not on either rented server. A small program there signs one login at a time, for that one console, and each login lasts about two hours. A new one is signed right before each part, and another when a login ends while a part runs. I allowed this program in these words: "Yes, I give you permission to do this". They answered the question whether it may sign logins for the server that asks, each about two hours long, only to the crashing server's text console, until this series ends. The provider's console can also stop sending while a login stays open. `real.py` orders no crash before it has heard a new mark, and waits up to 15 minutes for one. When it has noted twice that no mark came, the login that is open is ended and a new one is signed. The only thing that is written to the console is the mark that `real.py` and the recorder's check send through the server's own kernel log, to see that the console is heard. The first login was signed at 13:10:37, and three marks were heard, each within 0.02 seconds.
- **The key with which the panics are ordered.** The server that asks logs in to the one that crashes, as in rented-7. It made a key of its own for that, and that key never leaves it. The server that crashes takes it from that one address only, and gives it no terminal and no forwarding. Each order goes through a small program, `gate.py`. It lets through the 48 kinds of orders that the test program gives, and it runs a program that comes over the login only when its SHA-256 is one of five. Everything else is refused, and each refusal is written down. The notes of what was let through can miss the seconds before a crash. The key was put in at 13:10, and two forbidden orders were tried: both were refused.
  - `gate.py`: SHA-256 6ea875997b0771fac9b5b0fd059eb50f63edabfe01dd855681bcd8f30326360b
  - its list, `gate.json`: SHA-256 a3159bd4c127a573d31d74d234ba7c4c1d250602dbdc958e33f31bd71a71cfc1
- **The programs of the plan** were not changed. The 13 files on the server that asks have the sums in `what.txt`.
- **The order.** The round 35220492 was due at 13:34:00. `order.py` asked the beacon for it at 13:34:05 and printed `order.txt`: the row has the seed 365542409, the control the seed 881450462.

# What was done after the last crash

Added on 28 December 2026 after the series. Nothing above was changed.

- **The series was over at 14:47:54.** Ten crashes had been ordered, eight in the row and two in the control. The server had started anew by itself after the last one, and its watchdog was stopped.
- **The console.** Three logins were signed in all: at 13:10:37 for the trials, at 13:34:40 for the row and at 14:37:06 for the control. None ended while a part ran, and none stopped sending, so no other was needed. The signing ended at 14:48:22: the file with my permission was taken away, and the program, asked once more, refused to sign. The recorder on the server that asks was ended too.
- **The key with which the panics were ordered** was taken off both servers by 14:48:29, and both were read again after that. The list of keys on the server that crashed has no line of this series any more, and the files of the key are gone from the server that asked. The notes of `gate.py` have 601 orders that it let through and two that it refused, which are the two that I tried on purpose.
- **The firewall.** The three lines for `vx-ing` were taken out of the firewall of the server that crashed. It was read again at 14:48:30 and has no line for that device.
