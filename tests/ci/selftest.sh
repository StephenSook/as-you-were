#!/usr/bin/env bash
# Proves that each check goes green on a clean tree and red on a planted fault.
# selftest.sh text | history | secrets runs one group; without a word all three run side by side.
set -euo pipefail
if [ $# = 0 ]; then
  bash "$0" text & a=$!
  bash "$0" history & b=$!
  bash "$0" secrets & c=$!
  rc=0
  wait "$a" || rc=1
  wait "$b" || rc=1
  wait "$c" || rc=1
  exit "$rc"
fi
group=$1
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
work=$(mktemp -d)
ran=0
bad=0

fresh() { # a small clean repository with this project's checks in it
  repo="$work/$1"
  mkdir -p "$repo/tests/ci" "$repo/docs"
  cp "$here"/*.sh "$here"/*.txt "$repo/tests/ci/"
  cp "$here/../../README.md" "$repo/README.md"
  cp "$here/../../.gitattributes" "$repo/.gitattributes"
  printf 'A limit.\n' > "$repo/docs/LIMITS.md"
  git -C "$repo" init -q -b main
  git -C "$repo" config user.name T
  git -C "$repo" config user.email 1+t@users.noreply.github.com
  git -C "$repo" config core.autocrlf false
  git -C "$repo" add README.md .gitattributes docs tests
  git -C "$repo" commit -qm 'Start'
}

want() { # want <0|1> <text that must be in the output, or -> <name> <command...>
  local code=$1 text=$2 name=$3 rc=0 out
  shift 3
  out=$("$@" 2>&1) || rc=$?
  ran=$((ran + 1))
  if [ "$code" = 0 ] && [ "$rc" = 0 ]; then
    echo "ok   $name"
  elif [ "$code" = 1 ] && [ "$rc" = 1 ] && grep -qF -- "$text" <<< "$out"; then
    echo "ok   $name"
  else
    bad=$((bad + 1))
    printf 'FAIL %s: exit %s\n%s\n' "$name" "$rc" "$out"
  fi
}

text_group() {
  fresh clean
  want 0 - 'text: clean tree' bash "$repo/tests/ci/text.sh" "$repo"

  fresh dash
  printf 'one \xe2\x80\x94 two\n' >> "$repo/README.md"
  want 1 'README.md' 'text: long dash in a tracked file' bash "$repo/tests/ci/text.sh" "$repo"

  fresh untracked
  printf 'a \xe2\x80\x9cquote\xe2\x80\x9d\n' > "$repo/docs/NEW.md"
  want 1 'docs/NEW.md' 'text: curly quote in a file git does not know yet' bash "$repo/tests/ci/text.sh" "$repo"

  fresh ending
  printf 'a\r\nb\r\n' > "$repo/docs/WIN.md"
  want 1 'docs/WIN.md' 'text: Windows line ending' bash "$repo/tests/ci/text.sh" "$repo"

  fresh boast
  printf 'Nobody has done this before.\n' >> "$repo/README.md"
  want 1 'README.md' 'text: a boast' bash "$repo/tests/ci/text.sh" "$repo"

  fresh core
  printf 'The core of virtax is open source.\n' >> "$repo/README.md"
  want 1 'README.md' 'text: wrong word for the licence of the core' bash "$repo/tests/ci/text.sh" "$repo"

  fresh script
  # shellcheck disable=SC2016 # the dollar sign belongs to the planted script
  printf '#!/usr/bin/env bash\nrm $1/x\n' > "$repo/tests/ci/planted.sh"
  want 1 'planted.sh' 'text: a script that shellcheck refuses' bash "$repo/tests/ci/text.sh" "$repo"
}

history_group() {
  fresh clean
  want 0 - 'history: clean tree' bash "$repo/tests/ci/history.sh" "$repo"

  fresh trailer
  git -C "$repo" commit -q --allow-empty -m 'More' -m 'Co-Authored-By: A Tool <a@b.c>'
  want 1 'trailer' 'history: a co-author line' bash "$repo/tests/ci/history.sh" "$repo"

  fresh empty
  git -C "$repo" commit -q --allow-empty -m 'Nothing'
  want 1 'empty commit' 'history: a commit without a change' bash "$repo/tests/ci/history.sh" "$repo"

  fresh address
  printf 'x\n' >> "$repo/docs/LIMITS.md"
  git -C "$repo" -c user.email=someone@example.org commit -qam 'Other address'
  want 1 'address' 'history: another author address' bash "$repo/tests/ci/history.sh" "$repo"

  fresh subject
  printf 'x\n' >> "$repo/docs/LIMITS.md"
  git -C "$repo" commit -qam "$(printf 'x%.0s' $(seq 1 101))"
  want 1 'subject' 'history: a subject over 100 characters' bash "$repo/tests/ci/history.sh" "$repo"
}

secrets_group() {
  fresh clean
  want 0 - 'secrets: clean tree' bash "$repo/tests/ci/secrets.sh" "$repo"

  fresh secret
  # Built from two parts so that this file itself holds no key.
  printf 'key = "%s%s"\n' 'ghp_' 'R7kQ2mX9vB4nT6wY1zL8cJ5hF3sD0gA2pE7u' > "$repo/docs/key.md"
  git -C "$repo" add docs/key.md
  git -C "$repo" commit -qm 'Key'
  git -C "$repo" rm -q docs/key.md
  git -C "$repo" commit -qm 'Key gone'
  want 1 'secret' 'secrets: a key that was deleted again' bash "$repo/tests/ci/secrets.sh" "$repo"

  fresh merge
  git -C "$repo" checkout -qb side
  printf 'side\n' > "$repo/docs/side.md"
  git -C "$repo" add docs/side.md
  git -C "$repo" commit -qm 'Side'
  git -C "$repo" checkout -q main
  printf 'main\n' > "$repo/docs/main.md"
  git -C "$repo" add docs/main.md
  git -C "$repo" commit -qm 'Main'
  git -C "$repo" merge -q --no-commit --no-ff side
  printf 'key = "%s%s"\n' 'ghp_' 'R7kQ2mX9vB4nT6wY1zL8cJ5hF3sD0gA2pE7u' > "$repo/docs/key.md"
  git -C "$repo" add docs/key.md
  git -C "$repo" commit -qm 'Merge side'
  want 1 'secret' 'secrets: a key that came in with a merge commit' bash "$repo/tests/ci/secrets.sh" "$repo"
}

case $group in
  text)
    planned=7
    text_group
    ;;
  history)
    planned=5
    history_group
    ;;
  secrets)
    planned=3
    secrets_group
    ;;
  *)
    echo "no group called $group"
    exit 1
    ;;
esac

echo "$group: $ran of $planned checks of the check ran, $bad wrong"
[ "$ran" = "$planned" ] && [ "$bad" = 0 ]
