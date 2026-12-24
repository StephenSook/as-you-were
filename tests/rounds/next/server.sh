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
  [ "$keeps" = connections ] || settings_of_machines
  # The network of machines and ports changes while the server runs. This program keeps the list of it, and the one that
  # puts it back after a crash has to be of the same build.
  install -D -m 755 "$here/raise-net" /usr/lib/raise/raise-net
  unit raise-net.service < "$here/tree/raise/net/raise-net.service"
  # It is loaded anew at each start: what it needs to know of this Linux is another one then. The list of the network
  # comes a moment after its service, so this tries again.
  unit raise-arm.service << UNIT
[Unit]
Description=The second Linux is ready
After=virtax-worker.service virtax-ingress.service raise-net.service
ConditionKernelCommandLine=!elfcorehdr
ConditionPathExists=$here/second.img
StartLimitIntervalSec=0
[Service]
Type=oneshot
RemainAfterExit=yes
Restart=on-failure
RestartSec=2
ExecStart=$here/raise arm --image $here/second.img
[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
  systemctl enable --quiet raise-net.service raise-arm.service
}

settings_of_machines() {
  # The module that keeps memory has to know where the crash path writes before the first machine starts. In a second
  # Linux the program that started there has told it.
  unit virtax-worker.service.d/raise-state.conf << UNIT
[Service]
ExecStartPre=/bin/sh -c '[ -e /proc/vmcore ] || exec $here/raise-state arm'
UNIT
}

image() {
  local work driver drivers=() unit=virtax-worker
  [ "$keeps" = machines ] || unit=virtax-ingress
  for _ in $(seq 120); do
    ! systemctl --quiet is-active "$unit" || break
    sleep 1
  done
  systemctl --quiet is-active "$unit" || { echo "$unit does not run" >&2; exit 1; }
  work=$(mktemp -d)
  # virtax's cards and rules have to be there: the network's part is made of what is in use.
  bash "$here/tree/raise/net/image.sh" --program /usr/lib/raise/raise-net --out "$work/net"
  "$here/raise-next" image "$work/next" > "$work/drivers"
  while read -r driver; do drivers+=(--driver "$driver"); done < "$work/drivers"
  bash "$here/tree/raise/image/build.sh" --first "$here/raise-first" --out "$here/second.img" "${drivers[@]}" \
    --add "$work/net" --add "$work/next"
  rm -r -- "$work"
  systemctl restart raise-arm.service || true
  for _ in $(seq 60); do
    ! "$here/raise" loaded > /dev/null || return 0
    sleep 1
  done
  "$here/raise" loaded
}

# Machines, or only the connections of callers.
keeps=$(bash "$here/tree/raise/install/role.sh")
case ${1:-} in
  settings) settings ;;
  image) image ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/server.sh" >&2; exit 2 ;;
esac
