#!/usr/bin/env bash
# chance.sh <row of chance.txt>: on a runner of GitHub. Puts two trees side by side, ours and virtax as it
# was imported, makes the computer ready once for both and runs that row's test in turns (chance.py).
# Ours is the commit named by AYW_OURS (a branch or a commit id), or else the one checked out.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$here/../.."
row=$1
# shellcheck disable=SC2016 # the backticks are part of the page
import=$(sed -n 's/^Import commit: `\([0-9a-f]\{40\}\)`.*/\1/p' docs/VIRTAX-IMPORT.md)
[ -n "$import" ] || { echo 'chance: docs/VIRTAX-IMPORT.md names no import commit'; exit 2; }
ours=HEAD
if [ -n "${AYW_OURS:-}" ]; then
  if git rev-parse -q --verify "origin/$AYW_OURS^{commit}" > /dev/null; then
    ours=origin/$AYW_OURS
  elif git rev-parse -q --verify "$AYW_OURS^{commit}" > /dev/null; then
    ours=$AYW_OURS
  else
    echo "chance: there is no branch or commit $AYW_OURS"
    exit 2
  fi
fi
trees=${RUNNER_TEMP:?}
git worktree add -q --detach "$trees/ours" "$ours"
git worktree add -q --detach "$trees/unchanged" "$import"
echo "chance: ours is $(git rev-parse --short "$ours"), unchanged virtax is ${import:0:7}"

bash "$here/tools.sh" zig bpf-linker pebble
sudo apt-get update -qq
sudo apt-get install -y -qq --no-install-recommends erofs-utils > /dev/null
sudo sysctl -qw net.ipv4.ip_unprivileged_port_start=0 net.core.devconf_inherit_init_net=1 net.ipv6.conf.default.accept_dad=0
if [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]; then
  sudo sysctl -qw kernel.apparmor_restrict_unprivileged_userns=0
fi
for tree in "$trees/ours/virtax" "$trees/unchanged/virtax"; do
  (cd "$tree" && rustup toolchain install && cargo fetch --locked)
  (cd "$tree/worker/ebpf" && rustup toolchain install)
  (cd "$tree/worker/images" && GOTOOLCHAIN=local go mod download)
done
VIRTAX_KERNEL_HEADERS=$(bash "$here/headers.sh")
export VIRTAX_KERNEL_HEADERS CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
python3 "$here/chance.py" run "$row" "$trees/ours/virtax" "$trees/unchanged/virtax" "$trees/chance-$row.tsv"
df -h /
