#!/usr/bin/env bash
# Runs the gate of virtax's host module (virtax/worker/kernel/try/gate) on the module of one of our
# commits. The gate and the release scripts it calls ask git for their files from the root of the
# repository. In our folder virtax/ they are not there, and the gate would go on without them: a commit
# made while it runs would then go unseen. So the gate gets a repository of its own that begins at
# virtax/, with the very tree of the commit in it.
# It needs four processors that nothing else uses for as long as it runs. A call into the module that
# needs room waits 2 s for the thread that puts pages away (room_bound_ms in zig/Away.zig), then it is
# told NoRoom, and the tests count on that thread getting its turn. On a busy machine a test then fails
# with NoRoom, and tests after it with what that one left behind. Such a run is no verdict on the
# module: run it again with nothing beside it.
#   module-gate.sh KERNEL [COMMIT]       KERNEL such as 7.0.0-56-generic, COMMIT is HEAD if not given
#   module-gate.sh --in FOLDER KERNEL    in a repository that is there; refused unless it begins at virtax
set -euo pipefail
ours=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
stop() { echo "module-gate: $1" >&2; exit 1; }

begins_at_virtax() { # begins_at_virtax <folder>
  local inside
  inside=$(git -C "$1" rev-parse --show-prefix) || stop "$1 is in no repository"
  [ -z "$inside" ] ||
    stop "virtax is the folder $inside of a larger repository here, and its gate must not run in one: give this script the commit instead"
  git -C "$1" rev-parse --verify --quiet HEAD:worker/kernel/try/gate > /dev/null ||
    stop "$1 does not begin at virtax: it has no worker/kernel/try/gate"
}

if [ "${1:-}" = --in ]; then
  [ $# = 3 ] || stop 'usage: module-gate.sh --in FOLDER KERNEL'
  tree=$(cd "$2" && pwd)
  begins_at_virtax "$tree"
  exec "$tree/worker/kernel/try/gate" "$3"
fi

[ $# = 1 ] || [ $# = 2 ] || stop 'usage: module-gate.sh KERNEL [COMMIT]'
commit=$(git -C "$ours" rev-parse --verify --quiet "${2:-HEAD}^{commit}") || stop "no commit ${2:-HEAD}"
want=$(git -C "$ours" rev-parse --verify --quiet "$commit:virtax") || stop "$commit has no folder virtax"
[ -n "${2:-}" ] || [ -z "$(git -C "$ours" status --porcelain -- virtax)" ] ||
  stop 'virtax/ has changes that are in no commit: the gate would not test them'

tree=$(mktemp -d "${TMPDIR:-/tmp}/module-gate.XXXXXX")
trap 'rm -rf -- "$tree"' EXIT
git -C "$ours" archive "$commit:virtax" | tar -x -C "$tree"
git -C "$tree" init -q
git -C "$tree" -c core.autocrlf=false add -A -f
# The same commit gives the same id each time, so that anyone can make it again and compare.
date=$(git -C "$ours" log -1 --format=%cI "$commit")
GIT_AUTHOR_DATE=$date GIT_COMMITTER_DATE=$date git -C "$tree" -c user.name=as-you-were -c user.email=as-you-were@localhost \
  -c core.hooksPath=/dev/null -c commit.gpgsign=false commit -q -m "virtax/ of $commit"
[ "$(git -C "$tree" rev-parse 'HEAD^{tree}')" = "$want" ] || stop "the copy is not the folder virtax/ of $commit"
begins_at_virtax "$tree"

echo "module-gate: virtax/ of $commit, tree $want"
echo "module-gate: it needs four processors of its own (here: $(nproc), load $(cut -d' ' -f1 /proc/loadavg)); with NoRoom in a test on a busy machine the run is no verdict"
VIRTAX_TRY_CACHE=${VIRTAX_TRY_CACHE:-$ours/virtax/target/virtax-try} "$tree/worker/kernel/try/gate" "$1"
line=$(grep " commit=$(git -C "$tree" rev-parse HEAD) " "$tree/release/module-passed") || stop 'the gate wrote no line for this commit'
echo "module-gate: passed: $line"
