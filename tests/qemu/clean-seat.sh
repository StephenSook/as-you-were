#!/usr/bin/env bash
# Types what README.md says, word for word, as somebody who has nothing of ours yet: in a new home folder, once in a clone
# with only the last commit and once in a whole one. Each command has to end with 0. About 7 minutes.
#
#   clean-seat.sh [<repository>]     a folder or an address to clone from, in the place of the one that README.md names
#
# The computer has to be fit already (./try doctor): what ./try asks and installs is not tried here.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=/dev/null
. "$here/common.sh"
readme=$here/../../README.md
say() { printf '\nclean seat: %s\n' "$*"; }

# shellcheck disable=SC2016 # the backticks are part of the page
forget='`./try forget`'
# The blocks of the page as they are, then each other command that a sentence names. What takes the server away comes last.
blocks=$(awk '/^```/ {inside = !inside; next} inside' "$readme")
# shellcheck disable=SC2016
named=$(grep -o '`\./try [^`]*`' "$readme" | tr -d '`' | awk '!seen[$0]++' | grep -vx './try forget')
address=$(grep -o 'https://github.com/[^ ]*\.git' <<< "$blocks" | head -n 1)
if [ -z "$address" ] || [ -z "$named" ] || ! grep -qF "$forget" "$readme"; then
  echo 'clean seat: README.md does not say any more how to clone, count and take away' >&2
  exit 1
fi
from=${1:-$address}
[ ! -d "$from" ] || from=file://$(cd "$from" && pwd)

home=$(mktemp -d)
seat() { # seat <folder> <script>: a login that knows nothing of this one
  (cd "$1" && env -i HOME="$home" PATH="$PATH" USER="$(id -un)" TERM=dumb LANG=C.UTF-8 GIT_CONFIG_COUNT=1 \
    GIT_CONFIG_KEY_0="url.$from.insteadOf" GIT_CONFIG_VALUE_0="$address" bash -euo pipefail -c "$2" < /dev/null)
}
for clone in shallow whole; do
  mkdir "$home/$clone"
  typed=$blocks
  [ "$clone" = whole ] || typed=${blocks/git clone /git clone --depth 1 }
  say "a $clone clone: $typed"
  began=$SECONDS
  seat "$home/$clone" "$typed"
  say "a $clone clone: that took $((SECONDS - began)) s"
  at=$(echo "$home/$clone"/*/)
  cmp "$readme" "$at/README.md" || { say 'the clone has another README.md than the one whose commands these are'; exit 1; }
  while read -r command; do
    say "a $clone clone: $command"
    seat "$at" "$command"
  done <<< "$named"$'\n./try forget'
  [ -z "$(git -C "$at" status --porcelain)" ] || { say 'and it left something in the clone:'; git -C "$at" status --short; exit 1; }
done
rm -r -- "$home"
say "$(($(wc -l <<< "$named") + 2)) commands of README.md, in 2 clones, all ended with 0"
