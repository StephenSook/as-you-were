#!/usr/bin/env bash
# Is each new public port and each new net of a machine in the list for the second Linux, and is it said when not?
#
#   follow.sh <n> [<how many ports>]
#
# Server n runs (tests/qemu/server.sh up <n>) and has at least one machine with a net. No crash here: network.sh has that.
# There is no kept disk in this server, so /keep is a folder of its drive.
# RAISE_NET   the program (default: raise/net/target/x86_64-unknown-linux-gnu/release/raise-net)
# SERVER      tests/qemu/server.sh
# COMMIT      the commit of this tree. With it the result has the lines from which results/facts.json is made
# OUT         folder for the results
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
n=${1:?the number of the server}
server=${SERVER:-$here/../qemu/server.sh}
program=${RAISE_NET:-$here/../../raise/net/target/x86_64-unknown-linux-gnu/release/raise-net}
for file in "$server" "$program"; do
  [ -f "$file" ] || { echo "$file is not there"; exit 2; }
done
out=${OUT:-$(mktemp -d)}
mkdir -p "$out"
on() { bash "$server" ssh "$n" "$@"; }
on 'mkdir -p /usr/lib/raise /keep; systemctl stop raise-net 2> /dev/null; cat > /usr/lib/raise/raise-net && chmod 755 /usr/lib/raise/raise-net' < "$program"
on 'cat > /etc/systemd/system/raise-net.service && systemctl daemon-reload' < "$here/../../raise/net/raise-net.service"
on 'cat > /root/follow.py' < "$here/follow.py"
rc=0
on "python3 -I /root/follow.py ${2:-20} '${COMMIT:-}'" > "$out/follow.txt" || rc=$?
cat "$out/follow.txt"
on 'journalctl -u raise-net -o short-precise --no-pager --since "-10min"' > "$out/journal.txt"
echo "results in $out"
exit "$rc"
