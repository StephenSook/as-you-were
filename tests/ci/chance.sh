#!/usr/bin/env bash
# chance.sh <row of chance.txt>: on a runner of GitHub. Puts two trees side by side, ours and virtax as it
# was imported, makes the computer ready once for both and runs that row's test in turns (chance.py).
# Ours is the commit named by AYW_OURS (a branch or a commit id), or else the one checked out. Unchanged
# virtax is the one that commit imported, with the repairs of tests in chance-repairs.txt that it holds.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$here/../.."
row=$1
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
# "Unchanged" is the virtax that the compared commit itself imported: its page names that commit.
note=$(git show "$ours:docs/VIRTAX-IMPORT.md")
# shellcheck disable=SC2016 # the backticks are part of the page
import=$(sed -n 's/^Import commit: `\([0-9a-f]\{40\}\)`.*/\1/p' <<< "$note")
[ -n "$import" ] || { echo "chance: docs/VIRTAX-IMPORT.md of $ours names no import commit"; exit 2; }
trees=${RUNNER_TEMP:?}
git worktree add -q --detach "$trees/ours" "$ours"
git worktree add -q --detach "$trees/unchanged" "$import"
echo "chance: ours is $(git rev-parse --short "$ours"), unchanged virtax is ${import:0:7}"

changed() { # changed: the added and removed lines of a diff, each with the file it is in
  awk '/^diff --git / { file = $3 } /^@@/ { body = 1; next } /^diff --git / { body = 0 } body && /^[+-]/ { print file " " $0 }'
}

# A test of ours that was repaired must run repaired on both sides, or ours looks better than it is.
while read -r repair only _; do
  case $repair in '' | '#'*) continue ;; esac
  # A repair that a later release of virtax has itself names the import that lacked it.
  [ -z "${only:-}" ] || [ "$only" = "${import:0:9}" ] || continue
  git merge-base --is-ancestor "$repair" "$ours" 2> /dev/null || continue
  files=$(git diff --name-only "$repair~1" "$repair")
  if grep -qvE '^virtax/(.*/)?(tests/.+|tests\.rs|[^/]*_tests\.rs)$' <<< "$files"; then
    echo "chance: $repair changes more than tests of virtax, so it cannot be put on unchanged virtax"
    exit 1
  fi
  # A repair that stands beside lines of ours does not go on as it is. A copy of it fitted to that import
  # may lie here, and has to add and remove exactly the lines that the repair does.
  fitted=$here/chance-repairs/${import:0:9}/${repair:0:9}.diff
  if [ -f "$fitted" ]; then
    [ "$(changed < "$fitted")" = "$(git diff "$repair~1" "$repair" | changed)" ] ||
      { echo "chance: ${fitted##*/tests/ci/} changes other lines than the repair $repair"; exit 1; }
    git -C "$trees/unchanged" apply --index "$fitted" ||
      { echo "chance: ${fitted##*/tests/ci/} does not go onto unchanged virtax"; exit 2; }
    echo "chance: same repair in both, fitted to ${import:0:7}: ${repair:0:7}"
  else
    git diff --binary "$repair~1" "$repair" | git -C "$trees/unchanged" apply --3way --index ||
      { echo "chance: the repair $repair does not go onto unchanged virtax"; exit 2; }
    echo "chance: same repair in both: ${repair:0:7}"
  fi
done < "$here/chance-repairs.txt"
if [ "${AYW_TREES_ONLY:-}" = 1 ]; then exit 0; fi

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
