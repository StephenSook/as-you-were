#!/usr/bin/env bash
# which-tree.sh            which state of this repository lies here, in one line: the tree, as git rev-parse <commit>^{tree} says it
# which-tree.sh --commit   the commit, or nothing if there is none here
# It always ends with 0: a round is not worth less because its state is not known, and then the line says so.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
root=$(cd "$here/../.." && pwd -P)
# git refuses a folder that belongs to somebody else, for example one that a container was given, because the settings in it can
# name programs. Whoever starts this runs our scripts out of that very folder already, so git is let into this one alone.
ask() { GIT_CEILING_DIRECTORIES=$(dirname "$root") git -c safe.directory="$root" -c core.fsmonitor=false --no-optional-locks -C "$root" "$@"; }
code=0
said=$(ask rev-parse --show-toplevel HEAD 'HEAD^{tree}' 2>&1) || code=$?
if [ "$code" = 0 ] && [ "$(sed -n 1p <<< "$said")" = "$root" ]; then
  if [ "${1:-}" = --commit ]; then sed -n 2p <<< "$said"; exit; fi
  changes=$(ask status --porcelain 2>&1) || changes=unknown
  printf '%s%s\n' "$(sed -n 3p <<< "$said")" "${changes:+ with changes}"
elif [ "${1:-}" = --commit ]; then
  exit
elif [ -e "$root/.git" ]; then
  printf 'unknown: %s\n' "$(sed -n 1p <<< "$said")"
else
  # Downloaded as an archive. git, and GitHub with it, writes the tree into that file when it packs one (.gitattributes here).
  packed=$(sed -n '/^[0-9a-f]\{40\}$/p' "$here/packed-tree.txt")
  printf '%s\n' "${packed:-unknown: this is no git checkout}${packed:+ as packed, without git: whether something was changed since is not known}"
fi
