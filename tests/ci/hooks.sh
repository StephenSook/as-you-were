#!/usr/bin/env bash
# Proves that the local hooks let a clean push through and stop what they are for.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
work=$(mktemp -d)
ran=0
bad=0

git init -q --bare "$work/there"
git init -q -b main "$work/here"
cd "$work/here"
git config user.name T
git config user.email 1+t@users.noreply.github.com
git config core.autocrlf false
git remote add origin "$work/there"
printf 'plumbob\n' > "$work/words"
git config ayw.words "$work/words"
bash "$here/tools/hooks/install.sh" > /dev/null
printf 'a\n' > a.md

want() { # want <0|1> <text or -> <name> <command...>
  local code=$1 text=$2 name=$3 rc=0 out
  shift 3
  out=$("$@" 2>&1) || rc=$?
  [ "$rc" = 0 ] || rc=1
  ran=$((ran + 1))
  if [ "$rc" = "$code" ] && { [ "$text" = - ] || grep -aqF -- "$text" <<< "$out"; }; then
    echo "ok   $name"
  else
    bad=$((bad + 1))
    printf 'FAIL %s: exit %s\n%s\n' "$name" "$rc" "$out"
  fi
}

save() { git add a.md && git commit -qm "$1"; }
push() { env AYW_NOW=2026-12-30T10:00:00Z git push -q origin "${1:-main}"; }

want 0 - 'a clean commit' save 'Start'
want 0 - 'a clean push' env AYW_NOW=2027-01-02T22:58:59Z git push -q origin main
printf 'b\n' >> a.md
save 'More'
want 1 'closed' 'a push after the end' env AYW_NOW=2027-01-02T22:59:00Z git push -q origin main
want 0 - 'the same push before the end' push
printf 'x PlumBob x\n' >> a.md
save 'Word'
want 1 'private word' 'a private word in a file' push
git reset -q --hard HEAD~1
printf 'c\n' >> a.md
save 'About plumbob'
want 1 'private word' 'a private word in a message' push
git reset -q --hard HEAD~1
mkdir -p virtax
printf 'plumbob\n' > virtax/ours.rs
git add virtax/ours.rs
git commit -qm 'Change virtax'
want 1 'private word' 'a private word in our change to virtax' push
git reset -q --hard HEAD~1
printf '\xff\xfe plumbob\n' > odd.bin
git add odd.bin
git commit -qm 'Odd bytes'
want 1 'private word' 'a private word behind bytes that are no text' push
git reset -q --hard HEAD~1
printf 'x\n' > plumbob.md
git add plumbob.md
git commit -qm 'Name'
want 1 'private word' 'a private word in a file name' push
git reset -q --hard HEAD~1
want 1 'private word' 'a private word in a branch name' push main:refs/heads/plumbob
git tag -a v0 -m 'plumbob'
want 1 'private word' 'a private word in a tag' push v0
git tag -d v0 > /dev/null
git init -q --bare "$work/other"
mkdir -p virtax
printf 'plumbob\n' > virtax/ours.rs
git add virtax/ours.rs
git commit -qm 'Old word'
git update-ref refs/remotes/origin/known HEAD
want 1 'private word' 'another place that does not have our commits yet' \
  env AYW_NOW=2026-12-30T10:00:00Z git push -q "$work/other" main
git update-ref -d refs/remotes/origin/known
git reset -q --hard HEAD~1
git config ayw.words "$work"
printf 'f\n' >> a.md
save 'List is a folder'
want 1 'word list' 'a word list that cannot be read' push
git reset -q --hard HEAD~1
git config --unset ayw.words
printf 'd\n' >> a.md
save 'No list'
want 1 'word list' 'no word list' push
git reset -q --hard HEAD~1
printf 'key = "%s%s"\n' 'ghp_' 'R7kQ2mX9vB4nT6wY1zL8cJ5hF3sD0gA2pE7u' > a.md
want 1 'secret' 'a key in a commit' save 'Key'
git reset -q --hard
printf 'one \xe2\x80\x94 two\n' >> a.md
want 1 'plain ASCII' 'a long dash in a commit' save 'Dash'
git reset -q --hard
# git reads only the start of a file to decide that it is text, so a later zero byte reaches grep, which
# then took the whole of what was added for binary and printed none of it.
{ printf '\xff\n'; printf 'line of a recorded console\n%.0s' {1..400}; printf 'x\0y\n'; } > a-bytes.txt
printf 'one \xe2\x80\x94 two\n' > b.md
git add a-bytes.txt b.md
want 1 'plain ASCII' 'a long dash behind a file that is no text' git commit -qm 'Odd bytes and a dash'
git reset -q --hard
printf 'e\n' >> a.md
git add a.md
want 1 'trailer' 'a tool trailer' git commit -qm 'More' -m 'Co-Authored-By: A Tool <a@b.c>'

echo "hooks: $ran of 18 checks of the hooks ran, $bad wrong"
[ "$ran" = 18 ] && [ "$bad" = 0 ]
