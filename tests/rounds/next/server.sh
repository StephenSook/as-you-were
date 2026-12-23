#!/usr/bin/env bash
# Runs in the test server of tests/rounds/next.sh: makes virtax there keep its machines, and has the second Linux ready.
#   server.sh settings            before the restart that puts the kept areas in force
#   server.sh image               after it, with virtax at work: makes the second Linux' image and loads it
# Everything it makes is a setting of its own beside virtax's units, never a changed file of virtax.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

unit() { # unit <file under /etc/systemd/system>: from standard input
  install -D -m 644 /dev/stdin "/etc/systemd/system/$1"
}

settings() {
  # The module that keeps memory has to know where the crash path writes before the first machine starts. In a second
  # Linux the program that started there has told it.
  unit virtax-worker.service.d/raise-state.conf << UNIT
[Service]
ExecStartPre=/bin/sh -c '[ -e /proc/vmcore ] || exec $here/raise-state arm'
UNIT
  # The network of machines and ports changes while the server runs, and what is kept of it has to follow.
  unit raise-take.service << UNIT
[Unit]
Description=What the second Linux has to know of the network
After=virtax-worker.service virtax-ingress.service
ConditionKernelCommandLine=!elfcorehdr
[Service]
ExecStart=/bin/sh -c 'mkdir -p /keep/raise; while sleep 2; do $here/raise-net take /keep/raise/net.json; done'
[Install]
WantedBy=multi-user.target
UNIT
  # It is loaded anew at each start: what it needs to know of this Linux is another one then.
  unit raise-arm.service << UNIT
[Unit]
Description=The second Linux is ready
After=virtax-worker.service
ConditionKernelCommandLine=!elfcorehdr
ConditionPathExists=$here/second.img
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=$here/raise arm --image $here/second.img
[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
  systemctl enable --quiet raise-take.service raise-arm.service
}

image() {
  local work driver drivers=()
  work=$(mktemp -d)
  # virtax's cards and rules have to be there: the network's part is made of what is in use.
  bash "$here/net-image.sh" --program "$here/raise-net" --out "$work/net"
  "$here/raise-next" image "$work/next" > "$work/drivers"
  while read -r driver; do drivers+=(--driver "$driver"); done < "$work/drivers"
  bash "$here/tree/raise/image/build.sh" --first "$here/raise-first" --out "$here/second.img" "${drivers[@]}" \
    --add "$work/net" --add "$work/next"
  rm -r -- "$work"
  systemctl restart raise-arm.service
  "$here/raise" loaded
}

case ${1:-} in
  settings) settings ;;
  image) image ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/server.sh" >&2; exit 2 ;;
esac
