#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# A way for visitors from this computer's network to the one of the servers. Both Linuxes on it only forward packets: no program
# takes a connection and opens another one, so a connection to the port ends in the machine.
#
#   door.sh open <port> <network> <who>
#                                      run in the servers' own network. <network> is the file of the computer's one, under /proc.
#                                      Who comes to <port> of this computer gets to the door: `all`, or one address alone, that
#                                      of a proxy. For anybody else the port is as closed as before
#   door.sh to <address> <port>        from the door on to a port that virtax gave the machine
#   door.sh close <network>            takes away what it put into the computer's network. That Linux goes on to forward
#
# It changes the network of the computer: only for one that is ours alone. The servers cannot open a connection to the outside
# through it. The machine sees one address for all visitors: that of its servers' network on this computer.
set -euo pipefail
usage() { sed -n '3,/^set -/s/^# \{0,1\}//p' "${BASH_SOURCE[0]}" >&2; exit 2; }
outside() { nsenter --net="$network" "$@"; }
# Docker drops what is forwarded, unless its own chain for others lets it through.
docker() { # docker in|out
  if ! outside iptables -S DOCKER-USER > /dev/null 2>&1; then return 0; fi
  local rule
  for rule in '-o ayw-door' '-i ayw-door -m conntrack --ctstate ESTABLISHED'; do
    # shellcheck disable=SC2086 # the words of a rule
    while outside iptables -C DOCKER-USER $rule -j ACCEPT 2> /dev/null; do outside iptables -D DOCKER-USER $rule -j ACCEPT; done
    # shellcheck disable=SC2086
    if [ "$1" = in ]; then outside iptables -I DOCKER-USER $rule -j ACCEPT; fi
  done
}
mine=169.254.200.2 theirs=169.254.200.1
kind=${1:-}
case $kind in
  open)
    [ $# = 4 ] || usage
    port=$2 network=$3
    if [ "$4" = all ]; then who=''; elif [[ $4 =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; then who="ip saddr $4"; else usage; fi
    ip link add name ayw-in type veth peer name ayw-door
    ip link set ayw-door netns "$network"
    ip addr add $mine/30 dev ayw-in
    ip link set ayw-in up
    echo 1 > /proc/sys/net/ipv4/ip_forward
    nft -f - << END
table ip ayw-in
delete table ip ayw-in
table ip ayw-in {
  chain forward {
    type filter hook forward priority 0; policy accept;
    iifname "ayw-in" ct status dnat accept
    iifname "ayw-in" ct state new drop
    oifname "ayw-in" ct state new drop
  }
}
END
    outside ip addr add $theirs/30 dev ayw-door
    outside ip link set ayw-door up
    outside sh -c 'echo 1 > /proc/sys/net/ipv4/ip_forward'
    # What a run that was killed left there goes away first.
    outside nft -f - << END
table ip ayw-door
delete table ip ayw-door
table ip ayw-door {
  chain in {
    type nat hook prerouting priority -100;
    iifname != "ayw-door" fib daddr type local $who tcp dport $port dnat to $mine:8080
  }
  chain out {
    type nat hook postrouting priority 100;
    oifname "ayw-door" masquerade
  }
}
END
    docker in ;;
  to)
    [ $# = 3 ] || usage
    nft -f - << END
table ip ayw-to
delete table ip ayw-to
table ip ayw-to {
  chain in {
    type nat hook prerouting priority -100;
    iifname "ayw-in" tcp dport 8080 dnat to $2:$3
  }
  chain out {
    type nat hook postrouting priority 100;
    oifname != "ayw-in" ct status dnat masquerade
  }
}
END
    ;;
  close)
    [ $# = 2 ] || usage
    network=$2
    docker out
    outside nft -f - << END ;;
table ip ayw-door
delete table ip ayw-door
END
  *) usage ;;
esac
