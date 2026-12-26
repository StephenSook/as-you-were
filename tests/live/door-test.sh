#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# door-test.sh: door.sh in networks that are made for this alone, as root. Nothing of the computer's own network is touched.
# A visitor, a computer, the servers' network and a server in it, each one a network of its own, with a cable between two.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
if [ "${1:-}" != inside ]; then exec unshare --net --mount --pid --fork --propagation private --mount-proc bash "${BASH_SOURCE[0]}" inside; fi
[ "$(ip -o link show | wc -l)" -le 3 ] || { echo 'this is not a network of its own' >&2; exit 2; }
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
declare -A of
for name in visitor computer rig server; do
  unshare --net sleep 600 & of[$name]=$!
done
at() { local name=$1; shift; nsenter --net="/proc/${of[$name]}/ns/net" "$@"; }
for name in visitor computer rig server; do
  until [ "$(readlink "/proc/${of[$name]}/ns/net")" != "$(readlink /proc/self/ns/net)" ]; do sleep 0.05; done
  at "$name" ip link set lo up
done
cable() { # cable <one> <its address> <other> <its address>
  at "$1" ip link add name "to-$3" type veth peer name "to-$1" netns "/proc/${of[$3]}/ns/net"
  at "$1" ip addr add "$2" dev "to-$3"; at "$3" ip addr add "$4" dev "to-$1"
  at "$1" ip link set "to-$3" up; at "$3" ip link set "to-$1" up
}
cable visitor 203.0.113.2/24 computer 203.0.113.1/24
at visitor ip addr add 203.0.113.3/24 dev to-computer
cable rig 192.168.200.1/24 server 192.168.200.60/24
at server ip route add default via 192.168.200.1
cat > "$work/server.py" << 'END'
import socket, sys, threading
s = socket.create_server(("0.0.0.0", int(sys.argv[1])))
def one(c, who):
    with c:
        while c.recv(100):
            c.sendall((who[0] + "\n").encode())
while True:
    threading.Thread(target=one, args=s.accept(), daemon=True).start()
END
cat > "$work/ask.py" << 'END'
import socket, sys
try:
    with socket.create_connection((sys.argv[1], int(sys.argv[2])), 2, (sys.argv[3], 0) if sys.argv[3:] else None) as s:
        s.sendall(b"?")
        print(s.recv(100).decode().strip() or "closed")
except OSError as error:
    print(type(error).__name__)
END
at server python3 -I "$work/server.py" 8123 &
at visitor python3 -I "$work/server.py" 9000 &
sleep 0.5
bad=0
want() { # want <what it has to say> <what this is> <command...>
  local has
  has=$("${@:3}")
  if [ "$has" = "$1" ]; then echo "ok: $2: $has"; else echo "BAD: $2: $has, and not $1"; bad=1; fi
}
# shellcheck disable=SC2317,SC2329  # It is called through want.
ask() { at "$1" python3 -I "$work/ask.py" "${@:2}"; }
outside=/proc/${of[computer]}/ns/net
# As Docker leaves it: what is forwarded is dropped, but for its own chain.
at computer iptables -P FORWARD DROP
at computer iptables -N DOCKER-USER
at computer iptables -A FORWARD -j DOCKER-USER
at computer iptables -I DOCKER-USER -o ayw-door -j ACCEPT
# And as a run leaves it that was killed: its rules, that lead to a port nobody is behind.
at computer nft 'table ip ayw-door { chain in { type nat hook prerouting priority -100; tcp dport 7000 dnat to 192.0.2.9:1; }; }'
at rig bash "$here/door.sh" open 7000 "$outside" 203.0.113.2
want 192.168.200.1 'the server hears its own network' ask rig 192.168.200.60 8123
at rig bash "$here/door.sh" to 192.168.200.60 8123
want 192.168.200.1 'a visitor gets to the server, which sees one address for all' ask visitor 203.0.113.1 7000
want ConnectionRefusedError 'whoever comes past the proxy gets nothing' ask visitor 203.0.113.1 7000 203.0.113.3
want ConnectionRefusedError 'no other port is open' ask visitor 203.0.113.1 7001
at visitor ip route add 192.168.200.0/24 via 203.0.113.1
# From here on the computer itself lets everything through, so that what stops them is ours.
at computer iptables -I DOCKER-USER -j ACCEPT
at computer ip route add 192.168.200.0/24 via 169.254.200.2
want TimeoutError 'nobody gets to a server past the door' ask visitor 192.168.200.60 8123
at rig ip route add default via 169.254.200.1
want 192.168.200.1 'the server has a way to its own network still' ask rig 192.168.200.60 8123
want TimeoutError 'the server cannot open a connection to the outside' ask server 203.0.113.2 9000
at rig bash "$here/door.sh" close "$outside"
want ConnectionRefusedError 'after the door is closed' ask visitor 203.0.113.1 7000
want '-N DOCKER-USER -A DOCKER-USER -j ACCEPT' 'nothing of it is left in the computer' eval 'at computer iptables -S DOCKER-USER | xargs; at computer nft list tables | sed -n /ayw/p'
at rig ip link del ayw-in
at rig bash "$here/door.sh" open 7000 "$outside" all
at rig bash "$here/door.sh" to 192.168.200.60 8123
want 192.168.200.1 'a door for all lets another visitor in' ask visitor 203.0.113.1 7000 203.0.113.3
for who in '' 0.0.0.0/0 'all accept' 203.0.113.2/8; do
  # shellcheck disable=SC2016 # read by eval
  want 2 "a door is not opened for '$who'" eval 'at rig bash "$here/door.sh" open 7000 "$outside" "$who" 2> /dev/null; echo $?'
done
exit "$bad"
