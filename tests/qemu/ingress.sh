#!/usr/bin/env bash
# A test server that is only an ingress node, made by the installer of virtax's makers. That one wants a worker too when
# all is on one server, so the control node gets a small server of its own.
# Usage: ingress.sh <number> <number for the control node> [<words of server.sh up for the first one>...]
# Both are started from scratch. VIRTAX is what virtax-install puts there, as for image.sh: release, ours or a folder (release).
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "${SERVER:-$here/server.sh}" "$@"; }
say() { printf 'ingress: %s\n' "$*" >&2; }
# shellcheck source=/dev/null
. "$here/common.sh"
[ $# -ge 2 ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/ingress.sh" >&2; exit 2; }
n=$1 control=$2
shift 2

scratch=$(mktemp -d) web='' port=''
tidy() {
  [ -z "$web" ] || kill "$web"
  rm -r -- "$scratch"
}
trap tidy EXIT

for one in "$n" "$control"; do server down "$one"; done
server up "$n" --fresh --virtax none "$@"
server up "$control" --fresh --virtax none --mem 2048 --cpus 2
address() { server show "$1" | sed -n 's/^address=//p'; }
release=$("$here/image.sh" virtax "${VIRTAX:-release}")
serve "$release" "$scratch/http.log" || die 'cannot serve the release'
# The installer runs in the first server and logs in to both.
server ssh "$n" 'cd /root/.ssh && ssh-keygen -q -t ed25519 -N "" -f id_ed25519 && tee -a authorized_keys < id_ed25519.pub' |
  server ssh "$control" 'cat >> /root/.ssh/authorized_keys'
server ssh "$n" "bash -s -- $(address "$n") $(address "$control") http://10.0.2.2:$port $(ls "$release/releases")" << 'INSIDE'
set -euo pipefail
address=$1 control=$2 from=$3 version=$4
card=$(ip -j address | jq -r --arg at "$address" '.[] | select(any(.addr_info[]; .local == $at)) | .ifname')
mkdir -m 700 /root/cluster
cd /root/cluster
ssh-keyscan -t ed25519 "$address" "$control" > /root/.ssh/known_hosts 2> /dev/null
for one in "$address" "$control"; do
  ssh -n "root@$one" "echo 'net.ipv4.conf.all.rp_filter = 2' > /etc/sysctl.d/90-virtax.conf && sysctl -q --system > /dev/null"
done
curl -fsS -o SHA256SUMS "$from/releases/$version/SHA256SUMS"
curl -fsS -o virtax-install-linux-x86_64 "$from/releases/$version/virtax-install-linux-x86_64"
grep ' virtax-install-linux-x86_64$' SHA256SUMS | sha256sum --check --quiet
chmod 755 virtax-install-linux-x86_64
cat > cluster.toml << TOML
[release]
url = "$from"
version = "$version"
[cluster]
name_servers = ["1.1.1.1"]
[[cluster.ranges]]
name = "ports"
use = "ports"
blocks = ["$address/32"]
only = [{ from = 10000, to = 32000 }]
[[control]]
name = "ctl-1"
ssh = "root@$control"
at = "$control"
[[ingress]]
name = "ingress-1"
ssh = "root@$address"
at = "$address"
addresses = ["$address"]
edge = ["$card"]
TOML
# Without an input of its own it would eat the rest of this text.
./virtax-install-linux-x86_64 up cluster.toml < /dev/null > install.txt 2>&1 || { tail -n 5 install.txt | cut -c1-300 >&2; exit 1; }
for _ in $(seq 30); do
  if systemctl is-active --quiet virtax-ingress; then sleep 2; else sleep 1; continue; fi
  if systemctl is-active --quiet virtax-ingress; then exit 0; fi
done
journalctl -u virtax-ingress --no-pager -n 3 | cut -c1-300 >&2
exit 1
INSIDE
say "server $n is an ingress node, its control node is server $control"
