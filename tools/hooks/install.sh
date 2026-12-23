#!/usr/bin/env bash
# Puts the hooks into the repository we stand in; all its worktrees share them.
set -euo pipefail
from=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
to=$(git rev-parse --path-format=absolute --git-path hooks)
mkdir -p "$to"
for hook in pre-commit commit-msg pre-push; do
  install -m 0755 "$from/$hook" "$to/$hook"
done
echo "hooks are in $to"
