#!/usr/bin/env bash
# What is asked on server 4 after a round, while the cluster still runs. Is ufw on everywhere, with the lines of ufw.sh and the
# login and nothing else that it lets in, also in the second Linux? Does a full packet of a machine arrive on the other server
# (tests/rounds/across.py)? This changes nothing on the servers but a few machines of virtax, which it takes away again.
#   after.sh <how the round ended>       the THEN of tests/rounds/three.sh, with its AYW_RIG, AYW_STATE and AYW_NET
#   after.sh back                        takes the lines of ufw.sh away on all four, and looks whether only the login is left
# With RED=yes, which only practice.sh says and no real server takes, it then breaks two things one after the other, and each
# has to be seen: server 3 drops the parts of packets, and server 4 loses its line of ufw. Then no new connection to the pool
# opens, and a worker that is started again stays away from the cluster until the line is back. At the end it does `back`.
# Ends with 0 when all was as it should be, and with 1 when not.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
bad=0
on() { local n=$1; shift; timeout 90 "$here/server.sh" ssh "$n" "$@"; }
at() { awk -v n="$1" '$1 == n {print $2}' "$AYW_STATE/cluster.txt"; }
card() { on "$1" "ip -o -4 address show to $(at "$1")/32" | awk '{print $2}'; }
say() { printf '%s after: %s\n' "$(date -u +%T)" "$*"; }
want() { # want <what it is> <what should be> <what is>
  if [ "$2" = "$3" ]; then say "$1: $3"; else say "$1: $3, AND NOT $2"; bad=1; fi
}
across() { # across <how it should end> <when>
  local code=0
  timeout 300 python3 -I "$here/../rounds/across.py" || code=$?
  want "across.py $2, ended with" "$1" "$code"
}
rules() { # rules <when> [none]: the lines that ufw has now, and what Linux does with all else
  local n has should
  for n in 60 61 62 63; do
    has=$(on "$n" "ufw show added | grep '^ufw ' | sort; iptables -S | grep -E '^-P (INPUT|FORWARD) '" | paste -sd,)
    should=$( ({ echo 'ufw allow 22/tcp'; [ "${2:-}" = none ] || bash "$here/ufw.sh" "$((n - 59))" "$(card "$n")"; } | sort; echo '-P INPUT DROP'; echo '-P FORWARD DROP') | paste -sd,)
    want "server $((n - 59)) $1, $(on "$n" 'if [ -e /proc/vmcore ]; then echo second Linux; else echo usual Linux; fi')" "$should" "$has"
  done
}
knock() { on 62 "if timeout 5 bash -c 'exec 3<> /dev/tcp/$(at 63)/4420' 2> /dev/null; then echo open; else echo shut; fi"; }
worker() { # worker <word>: is worker-3 so in the end? A server is called dead after 30 s
  local word=$1 now _
  for _ in $(seq 24); do
    # ignored: check ends with 1 when anything is red, and here that is what is looked for
    now=$("$here/../qemu/cluster.sh" check 2> /dev/null) || true
    if grep -qx "$word server 3 worker-3 alive" <<< "$now"; then echo yes; return; fi
    sleep 5
  done
  echo no
}

back() {
  local n
  for n in 60 61 62 63; do bash "$here/ufw.sh" "$((n - 59))" "$(card "$n")" back | on "$n" 'bash -e' > /dev/null; done
  rules 'with the lines taken away' none
}

[ $# = 1 ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
if [ "$1" = back ]; then
  back
  exit "$bad"
fi
say "the round ended with $1"
rules 'after the round'
across 0 'after the round'
if [ "${RED:-}" = yes ]; then
  # ignored: it ends with 1 on a real server, and says none
  [ "$(on 62 'systemd-detect-virt --vm || true')" != none ] || { say 'RED=yes is not for real servers'; exit 1; }
  on 62 "nft add table netdev parts; nft add chain netdev parts in '{ type filter hook ingress device $(card 62) priority 0; }'; nft add rule netdev parts in ip frag-off '&' 0x3fff != 0 drop"
  across 1 'while server 3 drops the parts of packets'
  on 62 'nft delete table netdev parts'
  across 0 'after that'

  # Server 4's line, taken away and given back through its login: this program may run on another computer, whose firewall
  # it must not touch.
  mine=$(card 63)
  [[ $mine =~ ^[a-z0-9.]+$ ]] || { say "server 4 has no card that can be named here: $mine"; exit 1; }
  want 'a new connection to the pool' open "$(knock)"
  on 63 "ufw delete allow in on $mine" > /dev/null
  want 'a new connection to the pool without the line of server 4' shut "$(knock)"
  on 62 'systemctl restart virtax-worker.service'
  want 'the worker of server 3, started again without that line, is away' yes "$(worker 'RED ')"
  across 2 'without that line'
  on 63 "ufw allow in on $mine" > /dev/null
  want 'a new connection to the pool with the line back' open "$(knock)"
  want 'the worker of server 3 is there again' yes "$(worker 'OK  ')"
  across 0 'with the line back'

  back
fi
if [ "$bad" = 0 ]; then say 'all as it should be'; else say 'NOT ALL AS IT SHOULD BE'; fi
exit "$bad"
