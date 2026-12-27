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

git config ayw.words "$work/words"
# A key that only a merge brings in: neither side has it, so no commit on its own shows it.
git reset -q --hard
printf 's\n' > side.md
git checkout -qb side
git add side.md && git commit -qm 'Side'
git checkout -q main
printf 'm\n' > main.md
git add main.md && git commit -qm 'Main'
git merge -q --no-ff --no-commit side
want 0 - 'a clean merge is pushed' bash -c 'git commit -qm Merge && AYW_NOW=2026-12-30T10:00:00Z git push -q origin main'
git reset -q --hard HEAD~1
git push -qf --no-verify origin main
git merge -q --no-ff --no-commit side
printf 'key = "%s%s"\n' 'ghp_' 'R7kQ2mX9vB4nT6wY1zL8cJ5hF3sD0gA2pE7u' > only-in-merge.md
git add only-in-merge.md
# A merge that is finished with "git merge --continue" or made with --no-verify meets no commit hook.
git commit -qm 'Merge' --no-verify
want 1 'secret' 'a key that only a merge brings in' push
want 1 'secret' 'and on a branch that the other side has never seen' push main:refs/heads/wip/x
git reset -q --hard HEAD~1
git push -qf --no-verify origin main
printf 'g\n' >> a.md
git add a.md && git commit -qm 'Clean again'
mkdir "$work/no-gitleaks"
printf '#!/bin/sh\nexit 127\n' > "$work/no-gitleaks/gitleaks"
chmod +x "$work/no-gitleaks/gitleaks"
want 1 'gitleaks' 'a push where gitleaks does not run' env "PATH=$work/no-gitleaks:$PATH" AYW_NOW=2026-12-30T10:00:00Z git push -q origin main

# The installed hooks against tools/hooks of the tree that is worked in: only an older one is named.
says() { # says: a new commit is pushed, and what the push said is printed
  printf 't\n' >> talk.md
  git add talk.md && git commit -qm 'Talk' && AYW_NOW=2026-12-30T10:00:00Z git push -q origin main 2>&1
}
silent() { local out; out=$(says) || { printf '%s\n' "$out"; return 1; }; ! grep -a 'older' <<< "$out"; }
mkdir -p tools/hooks
cp "$here/tools/hooks/"{pre-commit,commit-msg,pre-push} tools/hooks/
git add tools && git commit -qm 'The hooks of this tree'
want 0 - 'installed hooks as in the tree: no word of it' silent
printf '# changed later\n' >> tools/hooks/pre-commit
git commit -qam 'A later pre-commit'
want 0 'older than tools/hooks of this tree: pre-commit' 'an installed hook that is older is named' says
printf '# newer still\n' >> "$(git rev-parse --git-path hooks)/pre-commit"
printf 'h\n' >> a.md
git commit -qam 'More again'
want 0 - 'an installed hook that this tree has never held is not called older' silent

# The imports that the page names hold virtax's words, earlier ones too. Their messages are still ours.
brought() { # brought <message of the commit> <file text>: a commit that brings virtax in
  printf '%s\n' "$2" >> virtax/theirs.rs
  git add virtax/theirs.rs && git commit -qm "$1" && git rev-parse HEAD
}
mkdir -p virtax docs
named() { # named <current> <earlier>
  # shellcheck disable=SC2016 # the backticks are part of the page
  printf 'Import commit: `%s`\n\nEarlier import commits: `%s` (v1.0.0).\n' "$1" "$2" > docs/VIRTAX-IMPORT.md
  git add docs/VIRTAX-IMPORT.md && git commit -qm 'Name the imports'
}
first=$(brought 'Earlier release' 'plumbob one')
second=$(brought 'Next release' 'plumbob two')
named "$second" "$first"
want 0 - 'the words of an earlier import that the page names are left out' push main:refs/heads/fresh
third=$(brought 'About plumbob' 'three')
named "$second" "$third"
want 1 'private word' 'a private word in the message of a listed commit' push main:refs/heads/fresh2

# Git Bash on Windows: a here-string of 65,536 to about 65,600 bytes never comes back, since bash writes it
# into a pipe that holds a little less. So these two can be red only there. The text that the hook reads is
# the line "+++ b/big.md" and the added lines, 65,547 bytes. The output goes to a file: a hook that hangs
# keeps a pipe open for ever.
big() { # big <bytes of "a" in the first line> <second line or nothing>: a new file, committed within 60 s
  { head -c "$1" /dev/zero | tr '\0' a; printf '\n%s' "$2"; } > big.md
  git add big.md
  local rc=0
  timeout -k 5 60 git commit -qm 'Big' > "$work/big.out" 2>&1 || rc=$?
  cat "$work/big.out"
  echo "commit ended with $rc"
  return "$rc"
}
git reset -q --hard HEAD
want 0 - 'a commit that adds 65,547 bytes' big 65532 ''
git reset -q --hard HEAD~1
want 1 'not plain ASCII' 'the same with a long dash in its last line' big 65525 $'x\xe2\x80\x94y\n'
git reset -q --hard HEAD

echo "hooks: $ran of 29 checks of the hooks ran, $bad wrong"
[ "$ran" = 29 ] && [ "$bad" = 0 ]
