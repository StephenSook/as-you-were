#!/usr/bin/env bash
# What a server of the rented cluster has to let in when ufw is on, beside the login: prints the orders, and changes nothing.
#   ufw.sh <server, 1 to 4> <its card on the private network> [back]     back: the orders that take them away again
# No rule is for the card to the internet. docs/METAL-CLUSTER.md says for each one what was seen to stop without it.
set -euo pipefail
[[ ($# = 2 || $# = 3 && $3 = back) && $1 =~ ^[1-4]$ && $2 =~ ^[a-z0-9.]+$ ]] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
back=${3:+delete }
# The other servers, and on server 4 also the machines, which call their callers there, and the workers, which open the pool.
echo "ufw ${back}allow in on $2"
# ufw also drops what goes on from here to somebody else, as a machine's packets to its caller do. These are the addresses of
# machines. virtax names two more rules of this kind (ufw_lines in virtax/installer/src/firewall.rs), which let in what virtax
# carries past Linux' firewall on such servers: nothing stopped without them.
[ "$1" != 2 ] && [ "$1" != 3 ] || echo "ufw route ${back}allow from 10.64.0.0/10"
