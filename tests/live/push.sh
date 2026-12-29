#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Sends now.json to the repository from which the live page reads it, and nothing else.
#   push.sh <now.json>             one commit on the main branch there that changes this file alone. Without a change there is no commit
#   push.sh --dry-run <now.json>   all of that but the last step. It asks the repository, says what it would send, and sends nothing
#
#   LIVE_KEY          the file of the deploy key. It may write to that one repository. It never lies in this repository, and its place is not told
#   LIVE_KNOWN_HOSTS  the file with the host key of github.com. Another one is refused
#   LIVE_CLONE        a folder in which only this script works. It is made when it is not there, and has no files that are checked out
#   LIVE_REPO         where to send it (git@github.com:StephenSook/as-you-were-live.git)
#   PRIVATE_HASHES    the hashes of the words that may stand nowhere (private.py). The words themselves never lie on this server
#   LIVE              the folder of now.py. A private word in the file ends all later crashes, and that is written down there
#
# now.py looks at the file first, beside the one that is public: a round that was public stays as it was, and so does a stop.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
die() { echo "push.sh: $1" >&2; exit 1; }

dry=''
if [ "${1:-}" = --dry-run ]; then dry=yes; shift; fi
[ $# = 1 ] || die 'usage: push.sh [--dry-run] <now.json>'
file=$1
[ "${file##*/}" = now.json ] || die 'only now.json is sent'
[ -f "$file" ] && [ ! -L "$file" ] || die 'there is no such now.json'
for name in LIVE LIVE_KEY LIVE_KNOWN_HOSTS LIVE_CLONE PRIVATE_HASHES; do [ -n "${!name:-}" ] || die "$name is not set"; done
for name in LIVE_KEY LIVE_KNOWN_HOSTS; do [ -r "${!name}" ] || die "$name names no file that can be read"; done
case $(cd "$(dirname "$(readlink -f "$LIVE_KEY")")" && pwd -P)/ in "$(cd "$here/../.." && pwd -P)"/*) die 'LIVE_KEY lies in this repository' ;; esac
repo=${LIVE_REPO:-git@github.com:StephenSook/as-you-were-live.git}

printf -v GIT_SSH_COMMAND 'ssh -F /dev/null -i %q -o IdentitiesOnly=yes -o IdentityAgent=none -o BatchMode=yes -o ConnectTimeout=20 -o StrictHostKeyChecking=yes -o UserKnownHostsFile=%q -o GlobalKnownHostsFile=/dev/null' \
  "$LIVE_KEY" "$LIVE_KNOWN_HOSTS"
export GIT_SSH_COMMAND GIT_TERMINAL_PROMPT=0
work=$(mktemp -d)
trap 'rm -r "$work"' EXIT
its() { git --git-dir="$LIVE_CLONE" "$@"; }

[ -d "$LIVE_CLONE" ] || git init -q --bare "$LIVE_CLONE"
its fetch -q --no-tags "$repo" refs/heads/main 2> "$work/said" || die 'the repository does not answer'
public=$(its rev-parse --verify -q 'FETCH_HEAD^{commit}') || die 'the repository has no main branch'

old=()
blob=$(its ls-tree "$public" now.json | awk '{ print $3 }')
if [ -n "$blob" ]; then
  its cat-file blob "$blob" > "$work/old.json"
  old=("$work/old.json")
fi
# What is looked at is what is sent, also when the file changes in between.
cp "$file" "$work/now.json"
said=$("${PYTHON:-python3}" -I -B "$here/now.py" check "$work/now.json" "${old[@]}" 2>&1) || die "$said"

# The new state is the public one with this one file in it, so nothing else can come along.
export GIT_INDEX_FILE=$work/index
its read-tree "$public"
its update-index --add --cacheinfo "100644,$(its hash-object -w --stdin < "$work/now.json"),now.json"
tree=$(its write-tree)
if [ "$tree" = "$(its rev-parse "$public^{tree}")" ]; then
  echo "push.sh: now.json is public as it is: $said"
  exit 0
fi
commit=$(its -c user.name='As You Were, live' -c user.email=live@as-you-were.invalid commit-tree "$tree" -p "$public" -m "News of ${said%% *}")
[ "$(its diff --name-only "$public" "$commit")" = now.json ] || die 'something else than now.json would be sent'
if [ -n "$dry" ]; then
  its push -q --dry-run "$repo" "$commit:refs/heads/main" 2> "$work/said" || die 'the repository would not take it'
  echo "push.sh: nothing was sent. It would be now.json alone, $(wc -c < "$work/now.json" | tr -d ' ') bytes: $said"
  exit 0
fi
its push -q "$repo" "$commit:refs/heads/main" 2> "$work/said" || die 'the repository did not take it'
[ "$(its ls-remote "$repo" refs/heads/main | cut -f1)" = "$commit" ] || die 'the repository has another state than the one that was sent'
echo "push.sh: sent: $said"
