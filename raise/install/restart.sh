#!/bin/sh
# When a driver hangs while a second Linux restarts the server, the watchdog of the hardware has to end that. systemd runs
# this as the last thing before it asks Linux for the restart, from /usr/lib/systemd/system-shutdown, or out of the small
# system that finalrd makes for the end (watchdog.sh). It is needed because systemd 255 stops the watchdog just before.
# There is nothing here but the shell itself. A usual Linux restarts as it did without us.
case ${1:-} in reboot | kexec) ;; *) exit 0 ;; esac
[ -c /dev/watchdog0 ] || exit 0
read -r line < /proc/cmdline
case " $line " in *' raise.boot='*) ;; *) exit 0 ;; esac
# To open it starts it, with the time that systemd has set (watchdog.conf). It would stop only after a V.
echo > /dev/watchdog0
