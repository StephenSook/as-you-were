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
  if [ "$rc" = "$code" ] && { [ "$text" = - ] || grep -qF -- "$text" <<< "$out"; }; then
    echo "ok   $name"
  else
    bad=$((bad + 1))
    printf 'FAIL %s: exit %s\n%s\n' "$name" "$rc" "$out"
  fi
}

save() { git add a.md && git commit -qm "$1"; }

want 0 - 'a clean commit' save 'Start'
want 0 - 'a clean push' env AYW_NOW=2027-01-02T22:58:59Z git push -q origin main
printf 'b\n' >> a.md
save 'More'
want 1 'closed' 'a push after the end' env AYW_NOW=2027-01-02T22:59:00Z git push -q origin main
want 0 - 'the same push before the end' env AYW_NOW=2026-12-30T10:00:00Z git push -q origin main
printf 'x PlumBob x\n' >> a.md
save 'Word'
want 1 'private word' 'a private word in a file' env AYW_NOW=2026-12-30T10:00:00Z git push -q origin main
git reset -q --hard HEAD~1
printf 'c\n' >> a.md
save 'About plumbob'
want 1 'private word' 'a private word in a message' env AYW_NOW=2026-12-30T10:00:00Z git push -q origin main
git reset -q --hard HEAD~1
git config --unset ayw.words
printf 'd\n' >> a.md
save 'No list'
want 1 'word list' 'no word list' env AYW_NOW=2026-12-30T10:00:00Z git push -q origin main
git reset -q --hard HEAD~1
printf 'key = "%s%s"\n' 'ghp_' 'R7kQ2mX9vB4nT6wY1zL8cJ5hF3sD0gA2pE7u' > a.md
want 1 'secret' 'a key in a commit' save 'Key'
git reset -q --hard
printf 'one \xe2\x80\x94 two\n' >> a.md
want 1 'plain ASCII' 'a long dash in a commit' save 'Dash'
git reset -q --hard
printf 'e\n' >> a.md
git add a.md
want 1 'trailer' 'a tool trailer' git commit -qm 'More' -m 'Co-Authored-By: A Tool <a@b.c>'

echo "hooks: $ran of 10 checks of the hooks ran, $bad wrong"
[ "$ran" = 10 ] && [ "$bad" = 0 ]
