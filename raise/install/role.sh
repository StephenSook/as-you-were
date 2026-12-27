#!/usr/bin/env bash
# Says what has to live on when the Linux of this server crashes. It looks at what virtax's installer has written down,
# and at the services that are there: both have to say the same.
# Usage: role.sh
#   machines      it has a worker
#   connections   it has none, but an ingress node, and the connections of all callers go through that
# It ends with 3 when nothing here has to be kept (only a control node), and with 1 when that cannot be told. Both say why.
set -euo pipefail
[ $# = 0 ] || { echo 'usage: role.sh' >&2; exit 2; }

roles=''
for role in worker ingress control; do
  record=/var/lib/virtax/installed-server-version-$role
  unit=$(systemctl show --property LoadState --value "virtax-$role.service")
  case "$([ -s "$record" ] && echo installed) $unit" in
    'installed loaded') roles+=" $role" ;;
    ' not-found') ;;
    installed\ *) echo "virtax's $role is installed here ($record), and its service is $unit" >&2; exit 1 ;;
    *) echo "virtax-$role.service is $unit here, and there is no $record" >&2; exit 1 ;;
  esac
done

case $roles in
  *worker*) echo machines ;;
  *ingress*) echo connections ;;
  *control*) echo 'this server has only a control node: no machine and no connection of a caller ends with it, so nothing is kept' >&2; exit 3 ;;
  *) echo 'virtax is not installed here, so nothing says what this server has to keep' >&2; exit 1 ;;
esac
