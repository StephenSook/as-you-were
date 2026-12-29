#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# What virtax's worker does with its machines when it starts under another Linux than the one it ran in last. The worker is
# real, and so are its monitors and four machines made with vx.
#
# `run` IS NOT A CRASH. The server's Linux goes on. The worker is killed, some monitors are killed, and for the worker the
# boot id of the server is changed by laying a file over /proc/sys/kernel/random/boot_id. So a machine that "came back" here
# is one whose monitor never ended. Nothing in this round shows that a machine survives the end of a Linux.
#
# `crash` is one: a real panic of the server's Linux, and a second Linux brings the machines back. Of the four machines two
# are kept (one of them has the label recovery=strict), what is kept of the third is damaged right before, and the fourth
# was started while the kept disk had no room for it, so it was never kept. What is looked at is what the worker makes of each of them.
#
# `restarts` is no crash either. On a server that is ready for one, the worker of the same four machines is started again three
# times with `systemctl restart`, as an update or a person does it. All four machines have to run on as if nothing had been.
#
#   worker.sh run <n> <folder> <build>   one round on server n of tests/qemu/server.sh with our build (see image.sh), raw
#                                        output into the new folder. The server's disk starts from the installed state.
#   worker.sh restarts <n> <folder>      one round on server n, which next.sh made ready with REGION=2 SECOND=2560 and which has
#                                        no machine yet. It goes on running afterwards, with its machines.
#   worker.sh crash <n> <folder> [<folder of restarts>]
#                                        the same with a crash. With the folder of a round with restarts, which was the last
#                                        thing on this server, the crash comes to the machines of that round.
#   worker.sh check <folder>...          what the raw output of these rounds shows, counted again from the files
#
# AYW_RIG=metal   restarts and crash on a real server, ordered from the one that hears its console, see tests/metal/server.sh.
#                 NOT TRIED YET: no round of this kind has run there. `run` is not for it, since it needs a new disk.
#
# Exit code: 0 all is as it has to be, 1 it is not, 2 a round is not complete, 3 the server died of the computer under it.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
rig=${AYW_RIG:-qemu}
server() { bash "$here/../$rig/server.sh" "$@"; }
usage() { sed -n '3,/^set -/s/^# \{0,1\}//p' "$here/worker.sh" >&2; exit 2; }

case $rig:${1:-} in qemu:* | metal:restarts | metal:crash | metal:check) ;; *) usage ;; esac

callers=()
hang_up() { # the callers end, and their files are whole before they are counted
  local caller
  for caller in "${callers[@]}"; do
    # ignored: one that ended by itself is not there to be ended, and its file shows when it did
    kill "$caller" 2> /dev/null || true
    # ignored: a signal ended it, so its code is never 0, and `check` counts what it wrote
    wait "$caller" || true
  done
  callers=()
}

end() { # end <n> <folder> <from byte> [stays up]: whatever happened, what was seen is kept, and the server goes down
  local code=$? sums
  trap - EXIT
  hang_up
  # Not -b alone: it would ask for the boot id that was laid over the server's own.
  # shellcheck disable=SC2016 # the server has to work it out
  server ssh "$1" 'journalctl -b "$(journalctl -n 1 -o json | jq -r ._BOOT_ID)" -u virtax-worker -o short-monotonic --no-hostname' \
    > "$2/worker.txt" 2> /dev/null || echo "the worker's log could not be read" >> "$2/broke_off.txt"
  [ -n "${4:-}" ] || server down "$1" --hard || echo "server $1 is up still: it could not be taken down" >&2
  server faults "$1" --from "$3" > "$2/faults.txt" || echo "the server's faults could not be read" >> "$2/broke_off.txt"
  [ "$code" = 0 ] || echo "the round broke off with $code" >> "$2/broke_off.txt"
  sums=$(cd "$2" && find . -type f -print0 | sort -z | xargs -0 sha256sum --)
  printf '%s\n' "$sums" > "$2/SHA256SUMS"
  code=0
  check "$2" || code=$?
  exit "$code"
}

run() {
  local n=$1 out=$2 build=$3 files start address value machines port tree
  mkdir "$out"
  # What this server has beyond virtax's own settings. It stays with the output.
  files=$out/laid-over
  mkdir -p "$files/etc/systemd/system/virtax-worker.service.d" "$files/etc/tmpfiles.d"
  cat > "$files/etc/systemd/system/virtax-worker.service.d/90-machines.conf" << 'UNIT'
[Service]
Environment=VIRTAX_RAISED_MACHINES=/run/raised/worker VIRTAX_RAISED_ENDED=/var/lib/virtax/raised/last.json VIRTAX_KEEP_MACHINES=/run/raised/kept
UNIT
  printf 'd %s 0700 root root\n' /run/raised /run/raised/worker /run/raised/kept /var/lib/virtax/raised > "$files/etc/tmpfiles.d/raised.conf"
  server down "$n"
  start=$(server console "$n" --size 2> /dev/null || echo 0)
  # shellcheck disable=SC2064 # these very values
  trap "$(printf '%q ' end "$n" "$out" "$start")" EXIT
  tree=$(git -C "$here" rev-parse 'HEAD^{tree}')
  [ -z "$(git -C "$here" status --porcelain)" ] || tree="$tree with changes"
  (cd "$build" && find . -maxdepth 1 -type f \( -name 'virtax-*' -o -name vx \) -print0 | sort -z | xargs -0 sha256sum --) > "$out/build.txt"
  server up "$n" --fresh --virtax "$build" --files "$files"
  address=$(server show "$n" | sed -n 's/^address=//p')

  server ssh "$n" 'cat > /run/plain_guest.py' < "$here/plain_guest.py"
  machines=$(inside make)
  port=$(port_of "${machines%%,*}")
  value=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  python3 -I "$here/plain.py" ask "$address" "$port" 30 "$out/start.jsonl" "$value" --again
  python3 -I "$here/plain.py" ask "$address" "$port" 900 "$out/caller.jsonl" "$value" &
  callers=($!)
  look before
  step end   # the worker, three monitors, and the boot id for whoever reads it from now on
  look after
  step again # the worker and the control start once more
  look after-again
  step use   # a point of the one that went on; what a person does with two of the others
  look at-the-end
  hang_up
  jq -n --arg utc "$(date -u +%FT%TZ)" --arg tree "$tree" --arg value "$value" --arg machines "$machines" \
    '{utc: $utc, tree: $tree, value: $value, machines: ($machines | split(","))}' > "$out/meta.json"
}

# What both kinds of a round do in the server is in worker.py. It is not left there. They run inside run and crash.
inside() { server ssh "$n" "python3 -I - $*" < "$here/worker.py"; }
look() { inside look "$machines" > "$out/$1.json"; }
now() { python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))'; }
step() { # step <name> [<part of worker.py>]: its output, and when it began and was over by the clock of the caller
  local began
  began=$(now)
  inside "${2:-$1}" "$machines" > "$out/$1.json"
  echo "$1 $began $(now)" >> "$out/steps.txt"
}

# The machines ask nobody for a password. A real server stands in the open internet, and virtax takes a public port off the
# network card before the server's own filter sees the packet. So virtax lets in only the computer that asks, which is the
# one that listens to the console, or no port is made. A virtual server has a network of its own and names no listener.
port_of() { # port_of <machine>: a public port that leads to it
  local shown caller made port
  # It runs inside $( ), where a command that fails does not end the script by itself.
  shown=$(server show "$n") || exit 2
  caller=$(python3 -I - "$address" "$(sed -n 's/^listener_address=//p' <<< "$shown")" << 'PY'
import ipaddress, sys
server, caller = sys.argv[1:]
if caller:
    caller = ipaddress.ip_address(caller)
    if caller.is_unspecified:
        sys.exit("the one who asks has no address")
    print(ipaddress.ip_network(caller))
elif ipaddress.ip_address(server).is_global:
    sys.exit("the server stands in the open internet, and nothing says who asks")
PY
  ) || exit 2
  made=$(server ssh "$n" "vx port allocate ports tcp --to '$1:eth0:8080' ${caller:+--from $caller }--json") || exit 2
  port=$(jq -r --arg at "$address" --arg from "$caller" \
    'select(.address == $at and (.from // []) == ($from | if . == "" then [] else [.] end)) | .port' <<< "$made")
  if [ -z "$port" ]; then
    server ssh "$n" "vx port release $(jq -r '.id | @sh' <<< "$made")" > /dev/null
    echo 'the public port is open to others or at another address than the server, and was given back' >&2
    exit 2
  fi
  echo "$port"
}

restarts() {
  local n=$1 out=$2 start address value machines tree name port machine names=(stays lost strict plain) ports=()
  mkdir "$out"
  start=$(server console "$n" --size)
  # shellcheck disable=SC2064 # these very values
  trap "$(printf '%q ' end "$n" "$out" "$start" up)" EXIT
  tree=$(git -C "$here" rev-parse 'HEAD^{tree}')
  [ -z "$(git -C "$here" status --porcelain)" ] || tree="$tree with changes"
  server ssh "$n" 'cd /usr/local/bin && sha256sum virtax-* vx' > "$out/build.txt"
  address=$(server show "$n" | sed -n 's/^address=//p')
  server ssh "$n" 'cat > /run/plain_guest.py' < "$here/plain_guest.py"
  machines=$(inside make-kept)
  value=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  for machine in ${machines//,/ }; do
    name=${names[${#ports[@]}]}
    port=$(port_of "$machine")
    ports+=("$port")
    python3 -I "$here/plain.py" ask "$address" "$port" 30 "$out/start-$name.jsonl" "$value" --again
    python3 -I "$here/plain.py" ask "$address" "$port" 900 "$out/caller-$name.jsonl" "$value" &
    callers+=($!)
  done
  inside protected "$machines" > "$out/protected.json"
  look before
  for name in 1 2 3; do
    step "restart-$name" restart
    look "after-$name"
  done
  hang_up
  jq -n --arg utc "$(date -u +%FT%TZ)" --arg tree "$tree" --arg value "$value" --arg machines "$machines" --arg port "${ports[0]}" \
    --arg load "$(cut -d' ' -f1-3 /proc/loadavg)" \
    '{utc: $utc, tree: $tree, value: $value, load: $load, restarts: 3, port: $port, machines: ($machines | split(","))}' > "$out/meta.json"
}

crash() {
  local n=$1 out=$2 earlier=${3:-} start address value machines port tree boot
  mkdir "$out"
  start=$(server console "$n" --size)
  # shellcheck disable=SC2064 # these very values
  trap "$(printf '%q ' end "$n" "$out" "$start" up)" EXIT
  tree=$(git -C "$here" rev-parse 'HEAD^{tree}')
  [ -z "$(git -C "$here" status --porcelain)" ] || tree="$tree with changes"
  server ssh "$n" 'cd /usr/local/bin && sha256sum virtax-* vx' > "$out/build.txt"
  address=$(server show "$n" | sed -n 's/^address=//p')
  server ssh "$n" 'cat > /run/plain_guest.py' < "$here/plain_guest.py"
  if [ -n "$earlier" ]; then
    machines=$(jq -r '.machines | join(",")' "$earlier/meta.json")
    port=$(jq -r .port "$earlier/meta.json")
    cp "$earlier/after-3.json" "$out/restarted.json"
  else
    machines=$(inside make-kept)
    port=$(port_of "${machines%%,*}")
  fi
  value=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  python3 -I "$here/plain.py" ask "$address" "$port" 30 "$out/start.jsonl" "$value" --again
  inside protected "$machines" > "$out/protected.json"
  python3 -I "$here/plain.py" ask "$address" "$port" 900 "$out/caller.jsonl" "$value" &
  callers=($!)
  look before
  inside damage "$machines" > "$out/damage.json"
  if [ "$rig" = metal ]; then
    # Its driver starts the hardware watchdog, which `wait` stops. Left alone it would start the server anew later on.
    # After a panic without a second Linux the server starts anew by itself.
    server crash "$n" --restart 10 > "$out/crash.txt"
    server wait "$n"
  else
    server crash "$n" > "$out/crash.txt"
  fi
  boot=$(sed -n 's/^boot_before=//p' "$out/crash.txt")
  for _ in $(seq 240); do
    [ "$(server ssh "$n" cat /proc/sys/kernel/random/boot_id 2> /dev/null || echo "$boot")" = "$boot" ] || break
    sleep 0.5
  done
  inside back "$machines" > "$out/back.json"
  look after
  step again # the worker and the control start once more
  look after-again
  step use use-kept # a point of the one that went on; what a person does with the damaged one
  look at-the-end
  hang_up
  server console "$n" --from "$start" > "$out/console.txt"
  jq -n --arg utc "$(date -u +%FT%TZ)" --arg tree "$tree" --arg value "$value" --arg machines "$machines" --arg load "$(cut -d' ' -f1-3 /proc/loadavg)" \
    --arg earlier "${earlier##*/}" \
    '{utc: $utc, tree: $tree, value: $value, load: $load, crash: true, after_restarts: $earlier, machines: ($machines | split(","))}' > "$out/meta.json"
}

check() {
  local folder worst=0 code
  for folder in "$@"; do
    code=0
    if (cd "$folder" && sha256sum --check --quiet SHA256SUMS); then
      python3 -I "$here/worker.py" check "$folder" || code=$?
    else
      echo "INCOMPLETE ${folder##*/}: a file was changed"
      code=2
    fi
    [ "$code" -le "$worst" ] || worst=$code
  done
  return "$worst"
}

case ${1:-}:$# in
  run:4) shift; run "$@" ;;
  restarts:3) shift; restarts "$@" ;;
  crash:3 | crash:4) shift; crash "$@" ;;
  check:1) usage ;;
  check:*) shift; check "$@" ;;
  *) usage ;;
esac
