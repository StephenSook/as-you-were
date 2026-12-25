#!/usr/bin/env bash
# Only on this branch. What a server writes down by itself while somebody talks to its machine, before a crash and after it:
# each second what every thread of the monitor did, and each packet of that talk on each card that it crosses.
#
#   beside.sh lay <server> <public port>             two units that begin at once, and again in each Linux of this server
#   beside.sh take <server> <machine> <file prefix>  what they wrote in the Linux that runs there now, and the machine's ticks
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
word=${1:-} n=${2:-}
on() { timeout "$1" bash "$here/../qemu/server.sh" ssh "$n" "$2" < /dev/null; }

case $word:$# in
  lay:3)
    # shellcheck disable=SC2016 # for the server's own shell
    on 60 "port=$3"'
      set -e
      cat > /root/watch.sh << "END"
exec > "/root/watch-$(cat /proc/sys/kernel/random/boot_id).txt" 2>&1
while :; do
  read -r up _ < /proc/uptime
  for pid in $(pgrep -x virtax-vmm); do
    for task in /proc/$pid/task/*; do echo "T $up $(cat "$task/stat")"; done
  done
  echo "L $up $(date +%s.%N) $(cat /proc/loadavg) $(systemctl is-active virtax-worker.service virtax-storage.service virtax-ingress.service | xargs)"
  echo "S $up $(sed -n 1p /proc/stat)"
  for card in /sys/class/net/*; do echo "C $up ${card##*/} $(cat "$card"/statistics/{rx_packets,tx_packets,rx_dropped,tx_dropped} | xargs)"; done
  sleep 1
done
END
      cat > /root/packets.sh << END
exec tcpdump -Z root -ni any -s 96 -U -w "/root/net-\$(cat /proc/sys/kernel/random/boot_id).pcap" "tcp port 8080 or tcp port $port"
END
      for what in watch packets; do
        printf "[Unit]\nDefaultDependencies=no\nAfter=local-fs.target\n[Service]\nExecStart=/bin/bash /root/$what.sh\nRestart=on-failure\nRestartSec=1\n[Install]\nWantedBy=multi-user.target\n" > /etc/systemd/system/look-$what.service
      done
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
