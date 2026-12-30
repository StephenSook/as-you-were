#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# database.sh, on the server that has the machines: Postgres from its official image, by its sum, with checksums on.
#   database.sh one <image>    one machine without a port, for bench.py. Prints its id
#   database.sh two <image>    two machines, first the one that is not kept and then the one that is, each with a port that is open to one
#                              address alone, which comes over standard input. Prints "plain <id> <address> <port>" and "kept <id> <address> <port>"
# What makes the one machine another one: the worker that starts it has no VIRTAX_KEEP_MACHINES, as in results/rented-cost-2. Then the worker
# is started again with it. Nothing goes on before `raise status` says in its first line that exactly one machine is not protected.
set -euo pipefail; shopt -s inherit_errexit  # Without the second one a failure inside $(...) would pass in silence.
image=${2-}; [[ $image =~ ^docker\.io/library/postgres:16-alpine@sha256:[0-9a-f]{64}$ ]] || { echo "which image?" >&2; exit 2; }
off=/run/systemd/system/virtax-worker.service.d/zz-not-kept.conf

made() { # made <name>: prints the id of a machine that runs
  local disk net machine
  disk=$(vx disk from-image "$image" --json | jq -er .id); vx disk wait "$disk" > /dev/null
  net=$(vx network create --name "$1" --json | jq -er .id)
  machine=$(vx machine create "$disk" --name "$1" --cpus 2 --memory 1G --net "eth0=$net" --env POSTGRES_HOST_AUTH_METHOD=trust --env POSTGRES_INITDB_ARGS=--data-checksums --json | jq -er .id)
  [[ $machine == mch_* ]] || { echo "no machine: $machine" >&2; exit 6; }
  timeout 180 vx machine wait "$machine" running > /dev/null
  # The image writes its settings at the first start and does not sync them. A crash soon after that took the line in pg_hba.conf that lets
  # callers in, seen in practice, and then the machine that is not kept refuses everybody. So Postgres has to answer, and then all is written out
  # shellcheck disable=SC2016 # the machine puts these in
  vx machine exec "$machine" --no-terminal -- sh -c 'for _ in $(seq 120); do pg_isready -q -h 127.0.0.1 -U postgres && sync && exit 0; sleep 1; done; exit 1' > /dev/null
  echo "$machine"
}
port() { # port <machine> <address>: prints the address and the port
  local its; its=$(vx port allocate ports tcp --to "$1:eth0:5432" --from "$2/32" --json)
  jq -e .id <<< "$its" > /dev/null || { echo "no port for $1" >&2; exit 6; }
  [ "$(jq -c .from <<< "$its")" = "[\"$2/32\"]" ] || { vx port release "$(jq -r .id <<< "$its")" > /dev/null; echo "the port was open to others" >&2; exit 3; }
  jq -er '"\(.address) \(.port)"' <<< "$its"
}
worker() { # worker <0|1>: starts it again, and looks whether it has the setting
  local pid; systemctl daemon-reload; systemctl restart virtax-worker.service; sleep 5; pid=$(systemctl show -p MainPID --value virtax-worker.service)
  [ "$(tr '\0' '\n' < "/proc/$pid/environ" | grep -c '^VIRTAX_KEEP_MACHINES=' || true)" = "$1" ] || { echo "the worker's setting is not as asked" >&2; exit 4; }  # ignored: grep ends with 1 when it counts 0, and the count is what is looked at
}
case ${1-} in
  one) made database ;;
  two)
    read -r from; [[ $from =~ ^[0-9.]+$ ]] || { echo "whose address?" >&2; exit 2; }
    mkdir -p "${off%/*}"; printf '[Service]\nUnsetEnvironment=VIRTAX_KEEP_MACHINES\n' > "$off"; worker 0; plain=$(made plain)
    printf '[Service]\n' > "$off"; worker 1; kept=$(made kept)
    for _ in $(seq 30); do said=$(raise status | head -n 1 || true); [[ $said == *": yes, except 1 machine" ]] && break; sleep 2; done  # ignored: raise status ends with 1 as long as it says no, and its words are what counts
    echo "$said" >&2; [[ $said == *": yes, except 1 machine" ]] || exit 5
    at_plain=$(port "$plain" "$from"); at_kept=$(port "$kept" "$from"); echo "plain $plain $at_plain"; echo "kept $kept $at_kept" ;;
  *) echo "one or two?" >&2; exit 2 ;;
esac
