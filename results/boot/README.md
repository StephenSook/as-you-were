# Ubuntu loses /boot at some starts after a crash

24 December 2026, AMD EPYC 4345P, QEMU 8.2.2, a virtual server with 12 processors. Ubuntu 24.04.5 as it comes, Linux 7.0.0-56-generic, systemd 255.4, util-linux 2.39.3.

## Without anything of ours

`tests/qemu/boot.sh <server> 60 <folder> 12`: 60 times the server's Linux died of a planted panic and started anew in the usual way. There is no virtax on that server and nothing of ours.

| Starts | With `/boot` | Without `/boot` | Ended in emergency mode |
|---|---|---|---|
| 60 | 50 | 9 | 1 |

`without-ours/` has, for each start that went wrong, the lines of its console about `/boot`, the check of file systems and emergency mode. In emergency mode there is no login over the network, and somebody has to go to the console.

`server.txt` counts 3 files whose names look like virtax's or ours. They are Ubuntu's: the manual page `raise(3)` and a file `raises.py` of a Python package with its compiled form.

What happens, as systemd's lines show: it finds the drive by the name that `/etc/fstab` has, checks its file system, and the check ends well. Then udev has no such name any more. systemd takes that for a drive that was pulled out, and takes `/boot` away with it, or cannot mount it and stops.

## Beside ours

The same was seen in the rounds of `results/stop-check/`, on a server with virtax and our installation. `with-ours.txt` has the lines of each of those starts. The number before them counts the starts of that virtual server.

- 582 and 604: an installation that does nothing about it. The server stays without `/boot`.
- 628, 630, 652 and 662: with `raise/install/boot.sh`, which has udev read the drives once more and then mounts `/boot`. It was repaired in each of the four.
- 682: the server stopped in emergency mode. Nothing of ours runs then, so nothing of ours can help.

## What this does not show

All of it is on virtual servers with one kind of drive, 12 processors and a file system of 1 GiB for `/boot`. It was not seen on a real server. How often it happens elsewhere is not known.
