#!/usr/bin/env bash
# Runs in the test server of tests/rounds/next.sh: makes virtax there keep its machines, and has the second Linux ready.
#   server.sh settings            before the restart that puts the kept areas in force
#   server.sh image               after it, with virtax at work: makes the second Linux' image and loads it
# Everything it makes is a setting of its own beside virtax's units, never a changed file of virtax.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
programs=$here/programs
# Where `raise` looks for it by itself: also right after a crash, when this Linux makes the next one ready.
second=/usr/lib/raise/second-$(uname -r).img

unit() { # unit <file under /etc/systemd/system>: from standard input
  install -D -m 644 /dev/stdin "/etc/systemd/system/$1"
}

settings() {
  # The module that keeps memory has to know where the crash path writes before the first machine starts. In a second
  # Linux the program that started there has told it. It refuses while machines are kept, so when only the worker starts
  # again: that is no reason for the worker to stay away (the dash).
  unit virtax-worker.service.d/raise-state.conf << UNIT
[Service]
ExecStartPre=-/bin/sh -c '[ -e /proc/vmcore ] || exec $programs/raise-state arm'
UNIT
  install -D -m 755 "$programs/raise" /usr/lib/raise/raise
  # It is loaded anew at each start: what it needs to know of this Linux is another one then.
  unit raise-arm.service << UNIT
[Unit]
Description=The second Linux is ready
After=virtax-worker.service
ConditionKernelCommandLine=!elfcorehdr
ConditionPathExists=$second
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/lib/raise/raise arm
[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
  systemctl enable --quiet raise-arm.service
}

image() {
  local work driver drivers=()
  work=$(mktemp -d)
  # virtax's cards and rules have to be there: the network's part is made of what is in use.
  bash "$here/tree/raise/net/image.sh" --program /usr/lib/raise/raise-net --out "$work/net"
  "$programs/raise-next" image "$work/next" > "$work/drivers"
  while read -r driver; do drivers+=(--driver "$driver"); done < "$work/drivers"
  bash "$here/tree/raise/image/build.sh" --first "$programs/raise-first" --out "$second" "${drivers[@]}" \
    --add "$work/net" --add "$work/next"
  rm -r -- "$work"
  systemctl restart raise-arm.service
  /usr/lib/raise/raise loaded
}

case ${1:-} in
  settings) settings ;;
  image) image ;;
  *) sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/server.sh" >&2; exit 2 ;;
esac
