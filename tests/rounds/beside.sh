#!/usr/bin/env bash
# Only on this branch. What a server writes down by itself while somebody talks to its machine, before a crash and after it:
# each second what every thread of the monitor did, and each packet of that talk on each card that it crosses.
#
#   beside.sh lay <server>                           two units that begin at once, and again in each Linux of this server
#   beside.sh take <server> <machine> <file prefix>  what they wrote in the Linux that runs there now, and the machine's ticks
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
word=${1:-} n=${2:-}
on() { timeout "$1" bash "$here/../qemu/server.sh" ssh "$n" "$2" < /dev/null; }

case $word:$# in
  lay:2)
    # shellcheck disable=SC2016 # for the server's own shell
    on 400 '{ timeout 180 apt-get update -qq; command -v tcpdump || timeout 90 apt-get install -y -qq tcpdump; timeout 200 apt-get install -y -qq "linux-tools-$(uname -r)"; } > /root/tools.txt 2>&1; tail -1 /root/tools.txt; ls /usr/lib/linux-tools/*/bpftool' || true # ignored: the look goes without them
    # One program that starts no other: on a slow computer a watch of many small ones would be what is watched.
    # shellcheck disable=SC2016
    on 60 '
      set -e
      cat > /root/watch.py << "END"
import glob, os, time
boot = open("/proc/sys/kernel/random/boot_id").read().strip()
out = open(f"/root/watch-{boot}.txt", "a", buffering=1 << 16)
def read(path):
    try:
        with open(path) as f: return f.read().strip()
    except OSError: return ""
turn = 0
monitors = []
while True:
    up = read("/proc/uptime").split()[0]
    if turn % 5 == 0:
        monitors = [p for p in glob.glob("/proc/[0-9]*") if read(p + "/comm") == "virtax-vmm"]
    for p in monitors:
        for task in glob.glob(p + "/task/*"): print("T", up, read(task + "/stat"), "|", read(task + "/wchan"), file=out)
    print("L", up, f"{time.time():.3f}", read("/proc/loadavg"), file=out)
    print("S", up, read("/proc/stat").split("\n")[0], file=out)
    for line in read("/proc/net/dev").split("\n")[2:]: print("C", up, " ".join(line.split()), file=out)
    if turn % 5 == 0:
        for name in ("cpu", "memory", "io"): print("W", up, name, " ".join(read("/proc/pressure/" + name).split()), file=out)
        for line in read("/proc/diskstats").split("\n"):
            if " vd" in line and "loop" not in line: print("D", up, " ".join(line.split()[2:]), file=out)
    out.flush()
    turn += 1
    time.sleep(1)
END
      cat > /root/packets.sh << "END"
exec tcpdump -Z root -ni any -s 96 -U -w "/root/net-$(cat /proc/sys/kernel/random/boot_id).pcap" "tcp port 8080 or tcp portrange 30000-32767"
END
      printf "[Unit]\nDefaultDependencies=no\nAfter=local-fs.target\n[Service]\nExecStart=/usr/bin/python3 -I /root/watch.py\nRestart=on-failure\nRestartSec=1\n[Install]\nWantedBy=multi-user.target\n" > /etc/systemd/system/look-watch.service
      printf "[Unit]\nDefaultDependencies=no\nAfter=local-fs.target\n[Service]\nExecStart=/bin/bash /root/packets.sh\nRestart=on-failure\nRestartSec=1\n[Install]\nWantedBy=multi-user.target\n" > /etc/systemd/system/look-packets.service
      systemctl daemon-reload
      systemctl enable --now look-watch.service look-packets.service
      sleep 2
      systemctl is-active look-watch.service look-packets.service
      sync' ;;
  take:4)
    # shellcheck disable=SC2016 # for the server's own shell
    on 120 'gzip -c "/root/watch-$(cat /proc/sys/kernel/random/boot_id).txt"' > "$4-watch.txt.gz" || echo "no watch for $4"
    # shellcheck disable=SC2016
    on 120 'gzip -c "/root/net-$(cat /proc/sys/kernel/random/boot_id).pcap"' > "$4-net.pcap.gz" || echo "no packets for $4"
    on 60 "timeout 50 vx machine exec $3 -- cat /root/ticks.txt" > "$4-ticks.txt" || echo "no ticks for $4" ;;
  *) sed -n 2,7p "$0"; exit 2 ;;
esac
