#!/usr/bin/env bash
# A psql of your own, and a server that crashes while you type in it. It is a look and no round: nothing is judged or counted.
#
#   psql.sh start <n> <build>   server n of tests/qemu/server.sh, new, and on it a machine of virtax with the official image of
#                               Postgres. <build> is what tests/qemu/release.sh packs, unpacked, or "plain" for virtax alone
#   psql.sh open <n>            an ordinary psql in this terminal, from outside of the server. \! crash there makes the server's
#                               Linux panic, for real, and F12 types that for you
#   psql.sh stop <n>            takes the server down. After a crash this comes before the next start: nothing would catch a
#                               second crash
#
# The key works where psql reads its lines with readline, as Ubuntu's does. The word works everywhere.
#
# What is typed in the first moment after the key can still be answered by the Linux that dies: its panic line stands there
# before it stops. A question typed about a second after the key shows the pause.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
say() { printf 'psql.sh: %s\n' "$*" >&2; }
# shellcheck source=/dev/null
. "$here/../qemu/common.sh"
server() { bash "$here/../qemu/server.sh" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/psql.sh" >&2; exit 2; }

start() { # start <n> <build>
  local image
  # The image is named in one place, with its hash.
  image=$(sed -n 's/^    "postgres": "\(docker\.io[^"]*\)",$/\1/p' "$here/stock.py")
  [ -n "$image" ] || die 'stock.py names no image of Postgres'
  if [ "$2" = plain ]; then
    server up "$1" --fresh --virtax release
  else
    [ -f "$2/manifest.json" ] || die "$2 has no manifest.json, so it is no build of release.sh"
    bash "$here/next.sh" ready "$1" "$2"
  fi
  say 'virtax starts a machine with Postgres'
  # shellcheck disable=SC2016 # the server puts these in
  server ssh "$1" "image='$image'"'
    set -e -o pipefail
    disk=$(vx disk from-image "$image" --json | jq -r .id)
    vx disk wait "$disk" > /dev/null
    net=$(vx network create --name postgres --json | jq -r .id)
    machine=$(vx machine create "$disk" --name postgres --cpus 1 --memory 512M --net "eth0=$net" --env POSTGRES_HOST_AUTH_METHOD=trust --json | jq -r .id)
    # Each wait here has an end.
    for try in 1 2 3; do
      timeout 60 vx machine wait "$machine" running > /dev/null && break
      echo "$try times 60 s waited for the machine" >&2
      [ "$try" -lt 3 ]
    done
    vx port allocate ports tcp --to "$machine:eth0:5432" --json | jq -r "\"\(.address) \(.port)\"" > /root/postgres.port'
  say "it is there. In the terminal of your choice: tests/rounds/psql.sh open $1"
}

open() { # open <n>
  local address port restart='' own
  need psql postgresql-client
  read -r address port < <(server ssh "$1" cat /root/postgres.port) || die "no Postgres was started on server $1: psql.sh start $1 <build>"
  # Virtax alone stays dead after a panic, unless its Linux is told to start again. With a second Linux nothing has to help.
  server ssh "$1" test -e /usr/lib/raise/raise || restart='--restart 2'
  own=$(mktemp -d)
  # shellcheck disable=SC2064 # these very files
  trap "rm -f -- '$own/crash' '$own/psqlrc' '$own/inputrc'; rmdir -- '$own'" EXIT
  # shellcheck disable=SC2016 # the script puts these in
  printf '#!/usr/bin/env bash\nsaid=$(bash %q crash %q %s) || exit\nsed -n "s/^panic=/The host: /p" <<< "$said"\n' \
    "$(cd "$here/../qemu" && pwd)/server.sh" "$1" "$restart" > "$own/crash"
  chmod +x "$own/crash"
  # In a pager the key would do nothing.
  printf '%s\n' '\timing on' '\pset pager off' > "$own/psqlrc"
  # ^U takes away what stands on the line already.
  # shellcheck disable=SC2016 # and readline knows this word
  printf '%s\n' '$include /etc/inputrc' '"\e[24~": "\C-u\\! crash\C-m"' > "$own/inputrc"
  until psql -Xqw -h "$address" -p "$port" -U postgres -c 'SELECT 1' > /dev/null 2>&1; do
    [ "$SECONDS" -lt 60 ] || die 'Postgres gives no answer'
    sleep 1
  done
  PATH=$own:$PATH PSQLRC=$own/psqlrc PSQL_HISTORY=/dev/null INPUTRC=$own/inputrc \
    psql -w -h "$address" -p "$port" -U postgres
}

case ${1:-}:$# in
  start:3) start "$2" "$3" ;;
  open:2) open "$2" ;;
  stop:2) server down "$2" --hard ;;
  *) usage ;;
esac
