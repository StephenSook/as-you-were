#!/usr/bin/env bash
# A row of crashes with one old connection through all of them: run.py --row plays the row, and beside its machine there is
# another one on that server, which a caller asks every 5 ms on the same connection from before the first crash until after
# the last (next/often.py). Server <n> is one of next.sh, ready.
#
#   row.sh <n> <name> <crashes>   the files are in results/<name>, and row.py says what they are together: 0 for PASS, 1 for
#                                 FAIL, 2 for INCOMPLETE. 75 is that of run.py: the computer under the server had no memory
#                                 left (next.sh play)
#
# AYW_SERVER   the server's driver (tests/qemu/server.sh)
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server=${AYW_SERVER:-$here/../qemu/server.sh}
[ $# = 3 ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/row.sh" >&2; exit 2; }
n=$1 name=$2 crashes=$3 id='' caller='' code=0
not() { echo "NOT A ROW: $*" >&2; exit 2; }
on() { timeout 300 bash "$server" ssh "$n" "$@"; }
cd "$here/../.."
[ ! -e "results/$name" ] || not "results/$name is there already"
address=$(bash "$server" show "$n" | sed -n 's/^address=//p')
heard=$(mktemp -d)
away() { # the machine beside the judged one
  on "vx machine stop $id --force --wait; vx machine remove $id --disks all; vx network remove $net" > /dev/null 2>&1 < /dev/null ||
    echo "machine $id is still on the server" >&2
  id=''
}
# ignored: the caller may have ended already.
trap '[ -z "$caller" ] || kill "$caller" 2> /dev/null || true; [ -z "$id" ] || away' EXIT

# shellcheck disable=SC2016 # this shell is on the server
made=$(on 'set -eo pipefail
  net=$(vx network create --name beside --json | jq -r .id)
  disk=$(vx disk copy "$(cat /root/python.disk)" --json | jq -r .id); vx disk wait "$disk" >&2
  id=$(vx machine create "$disk" --name beside --cpus 1 --memory 256M --net "eth0=$net" --wait --json \
    -- python -I -c "$(cat)" | jq -r .id)
  echo "$id $net $(vx port allocate ports tcp --to "$id:eth0:8080" --json | jq -r .port)"; sync' \
  < "$here/next/talk.py") || not 'there is no machine beside the judged one'
[[ $made =~ ^(mch_[a-zA-Z0-9]+)\ ([a-z]+_[a-zA-Z0-9]+)\ ([0-9]+)$ ]] || not 'there is no machine with a port beside the judged one'
id=${BASH_REMATCH[1]} net=${BASH_REMATCH[2]} port=${BASH_REMATCH[3]}

answers() { # one question on a connection of its own
  # shellcheck disable=SC2016 # the other bash has the two words
  timeout 5 bash -c 'exec 3<> "/dev/tcp/$0/$1"; printf "ask\nhello\n" >&3; read -r said <&3; [[ $said == *" hello" ]]' \
    "$address" "$port" 2> /dev/null
}
for try in $(seq 60); do
  ! answers || break
  [ "$try" != 60 ] || not 'the machine beside the judged one does not answer'
  sleep 0.5
done
python3 -I "$here/next/often.py" "$address" "$port" "$heard/old-connection.jsonl" & caller=$!
# It makes its file as soon as the connection is there.
for try in $(seq 60); do
  [ ! -e "$heard/old-connection.jsonl" ] || break
  [ "$try" != 60 ] || not 'the old connection did not open'
  sleep 0.2
done

python3 "$here/run.py" --rig qemu --suite A --server "$n" --row --rounds "$crashes" --takeover --run "$name" || code=$?
# ignored: it writes down what it heard and ends by this signal. Without the file the row is INCOMPLETE.
kill -TERM "$caller" || true
wait "$caller" || true # ignored: the last line of its file says how the connection ended
caller=''
[ -f "results/$name/cases.json" ] || not "run.py ended with $code before the first crash"
mv "$heard/old-connection.jsonl" "results/$name/"
rmdir "$heard"
away
[ "$code" != 75 ] || exit 75
python3 "$here/row.py" "results/$name"
