#!/usr/bin/env bash
# Proves that each check goes green on a clean tree and red on a planted fault.
# selftest.sh <group> runs one group, and "selftest.sh site <fault>" one fault of that group; without a word those that need only git, python and shellcheck
# run side by side. The groups rust, zig, module and headers need tools that not every machine has, and
# are run by their jobs.
# Everything that a run makes, and everything that its steps make with mktemp, is in one folder below $TMPDIR or /tmp. It goes when the
# run ends, also when somebody stops the run.
set -euo pipefail
if [ "${1:-}" != --in ]; then
  # This process does nothing but wait and then put away, because a shell that runs a step hears a signal only after the step.
  work='' run=''
  # shellcheck disable=SC2329 # the trap calls it
  put_away() {
    trap '' INT TERM HUP
    if [ -n "$run" ]; then
      kill -TERM -- "-$run" 2> /dev/null || true # ignored: as a rule all of it is over
      for _ in $(seq 50); do
        kill -0 -- "-$run" 2> /dev/null || break
        sleep 0.1
      done
      kill -KILL -- "-$run" 2> /dev/null || true # ignored: the same
    fi
    [ -n "$work" ] || return 0
    rm -rf -- "$work" 2> /dev/null && return
    # Go keeps the modules that it loaded in folders where nothing can be removed.
    chmod -R u+rwx "$work" || true # ignored: rm says what stays
    rm -rf -- "$work"
  }
  trap put_away EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM HUP
  work=$(mktemp -d)
  # In a group of its own, so that it can be ended with all that it started.
  set -m
  bash "$0" --in "$work" "$@" < /dev/null &
  run=$!
  set +m
  rc=0
  wait "$run" || rc=$?
  exit "$rc"
fi
work=$2
shift 2
mkdir "$work/tmp"
export TMPDIR=$work/tmp
if [ $# = 0 ]; then
  pids=()
  for g in text history secrets papers claims merge; do
    bash "$0" "$g" & pids+=("$!")
  done
  rc=0
  for pid in "${pids[@]}"; do wait "$pid" || rc=1; done
  exit "$rc"
fi
group=$1
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ran=0
bad=0

fresh() { # a small clean repository with this project's checks in it
  repo="$work/$1"
  mkdir -p "$repo/tests/ci" "$repo/docs"
  cp "$here"/*.sh "$here"/*.py "$here"/*.txt "$repo/tests/ci/"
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

want() { # want <exit code> <text that must be in the output, or -> <name> <command...>
  local code=$1 text=$2 name=$3 rc=0 out
  shift 3
  out=$("$@" 2>&1) || rc=$?
  ran=$((ran + 1))
  if [ "$code" = 0 ] && [ "$rc" = 0 ] && { [ "$text" = - ] || grep -qF -- "$text" <<< "$out"; }; then
    echo "ok   $name (control)"
  elif [ "$code" != 0 ] && [ "$rc" = "$code" ] && grep -qF -- "$text" <<< "$out"; then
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

  fresh first
  printf 'This is the first to do it.\n' >> "$repo/README.md"
  want 1 'README.md' 'text: a claim to have done it before all others' bash "$repo/tests/ci/text.sh" "$repo"

  fresh range
  printf 'It reads from the first to the last page.\n' >> "$repo/README.md"
  want 0 - 'text: from the first to the last of something is no such claim' bash "$repo/tests/ci/text.sh" "$repo"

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

  fresh emptied
  git -C "$repo" commit -q --allow-empty -m 'Lost its change'
  git -C "$repo" rev-parse HEAD >> "$repo/tests/ci/emptied.txt"
  git -C "$repo" commit -qam 'Name it'
  want 0 - 'history: an empty commit that tests/ci/emptied.txt names' bash "$repo/tests/ci/history.sh" "$repo"

  fresh listed
  printf 'y\n' >> "$repo/docs/LIMITS.md"
  git -C "$repo" commit -qam 'A change'
  git -C "$repo" rev-parse HEAD >> "$repo/tests/ci/emptied.txt"
  git -C "$repo" commit -qam 'Name it wrongly'
  want 1 'has a change' 'history: a commit in tests/ci/emptied.txt that is not empty' bash "$repo/tests/ci/history.sh" "$repo"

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
  unset GITHUB_REF # a run of GitHub names a branch here, and each case below says its own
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

  fresh no-text
  git -C "$repo" update-index --chmod=+x docs/LIMITS.md
  git -C "$repo" commit -qm 'New mode'
  git -C "$repo" mv docs/LIMITS.md docs/limits-2.md
  git -C "$repo" commit -qm 'New name'
  git -C "$repo" rm -qf docs/limits-2.md
  git -C "$repo" commit -qm 'File gone'
  want 0 'secrets: 1 commits read, 3 have no text' 'secrets: commits without a line of text' bash "$repo/tests/ci/secrets.sh" "$repo"

  # Keys where git shows no line of text: each must be found all the same.
  local key
  key=$(printf 'key = "%s%s"' 'ghp_' 'R7kQ2mX9vB4nT6wY1zL8cJ5hF3sD0gA2pE7u')
  fresh in-binary
  printf '\000\001\002\n%s\n' "$key" > "$repo/docs/key.bin"
  git -C "$repo" add docs/key.bin
  git -C "$repo" commit -qm 'Binary'
  want 1 'secret' 'secrets: a key in a file that git takes for binary' bash "$repo/tests/ci/secrets.sh" "$repo"
  # Two commits, and the second one has only that file. git counts no lines of it, and gitleaks does.
  played() { # played <what gitleaks says>...: a gitleaks that is content, and says this
    mkdir -p "$work/played"
    printf '#!/bin/sh\ncat << END\n%s\nEND\n' "$1" > "$work/played/gitleaks"
    chmod +x "$work/played/gitleaks"
    env PATH="$work/played:$PATH" bash "$repo/tests/ci/secrets.sh" "$repo"
  }
  want 1 'gitleaks saw 1 of 2 commits' 'secrets: a commit with a binary file that gitleaks did not look at' played '1 commits scanned.'
  want 1 'gitleaks met an error' 'secrets: a git that failed under gitleaks, which ends with 0 all the same' \
    played $'ERR [git] fatal: bad object\n2 commits scanned.'

  # What gitleaks does not read in the commits. Each of these is a repository with one planted key.
  by_hand() { bash "$repo/tests/ci/secrets.sh" "$repo"; }
  kept() { # kept <file> <message>: commits what is in the folder docs
    git -C "$repo" add docs
    git -C "$repo" commit -qm "$1"
  }
  fresh picture
  printf '<svg><!-- %s --></svg>\n' "$key" > "$repo/docs/picture.svg"
  kept 'A picture'
  want 1 'docs/picture.svg' 'secrets: a key in a file that gitleaks passes over for its name' by_hand
  fresh packages
  mkdir "$repo/docs/node_modules"
  printf '%s\n' "$key" > "$repo/docs/node_modules/a.js"
  kept 'Packages'
  want 1 'docs/node_modules/a.js' 'secrets: a key in a folder that gitleaks passes over for its name' by_hand
  # Without the NUL bytes this is one long word, and the rule wants a word of its own.
  fresh between
  printf 'usage\000%s%s\000next\n' 'AKIA' 'Q7RXZ2LMN5KPT3WV' > "$repo/docs/words.bin"
  kept 'Words'
  want 1 'docs/words.bin' 'secrets: a key between two NUL bytes' by_hand
  fresh two-commits
  printf -- '-----BEGIN %s-----\nq7Rk2mX9vB4nT6wY1zL8cJ5hF3sD0gA2pE7uq7Rk2mX9vB4n\n' 'PRIVATE KEY' > "$repo/docs/half.txt"
  kept 'The first half'
  printf -- 'T6wY1zL8cJ5hF3sD0gA2pE7uq7Rk2mX9vB4nT6wY1zL8cJ5h\n-----END %s-----\n' 'PRIVATE KEY' >> "$repo/docs/half.txt"
  kept 'The second half'
  want 1 'docs/half.txt' 'secrets: a key that two commits make together' by_hand
  fresh message
  git -C "$repo" commit -q --allow-empty -m 'Words' -m "$key"
  want 1 'github-pat: commit' 'secrets: a key in the message of a commit' by_hand
  fresh tag
  git -C "$repo" tag -a noted -m "$key"
  want 1 'github-pat: tag' 'secrets: a key in the message of a tag' by_hand
  fresh name
  printf 'a\n' > "$repo/docs/ghp_""R7kQ2mX9vB4nT6wY1zL8cJ5hF3sD0gA2pE7u.md"
  kept 'A name'
  want 1 'the names' 'secrets: a key in the name of a file' by_hand
  fresh branch
  git -C "$repo" branch "ghp_""R7kQ2mX9vB4nT6wY1zL8cJ5hF3sD0gA2pE7u"
  want 1 'the names' 'secrets: a key in the name of a branch' by_hand
  # A tag can stand on a file or a folder that no commit has.
  fresh on-a-file
  git -C "$repo" tag alone "$(printf '%s\n' "$key" | git -C "$repo" hash-object -w --stdin)"
  want 1 'github-pat: blob' 'secrets: a key in a file that only a tag holds' by_hand
  fresh on-a-folder
  git -C "$repo" tag alone "$(printf '100644 blob %s\tkey.md\n' "$(printf '%s\n' "$key" | git -C "$repo" hash-object -w --stdin)" | git -C "$repo" mktree)"
  want 1 'key.md' 'secrets: a key in a folder that only a tag holds' by_hand
  # A word in the same line silences gitleaks, and nobody has looked at that line.
  fresh silenced
  printf '%s # %s:allow\n' "$key" gitleaks > "$repo/docs/quiet.md"
  kept 'A quiet line'
  want 1 'docs/quiet.md' 'secrets: a key in a line that tells gitleaks to pass over it' by_hand
  # Git names a file once when it lists the objects of a folder, also when it is there under two names.
  fresh two-names
  n=$(printf 'a\n' | git -C "$repo" hash-object -w --stdin)
  git -C "$repo" tag alone "$(printf '100644 blob %s\ta.md\n100644 blob %s\t%s.md\n' "$n" "$n" 'ghp_''R7kQ2mX9vB4nT6wY1zL8cJ5hF3sD0gA2pE7u' | git -C "$repo" mktree)"
  want 1 'the names' 'secrets: a key in the second name of a file that only a tag holds' by_hand
  value=${key#*\"} value=${value%\"}
  # gitleaks reads a file in goes and sees no key across the end of one: after 125,000 bytes when no line is empty. Ours end after 90,000.
  across() { # across <bytes before it> <text>: lines of 50 bytes, the text in one of them, and more lines
    python3 -c 'import sys
before, text = int(sys.argv[1]), sys.argv[2]
lines = ("x" * 49 + "\n") * 9000
print(lines[:before // 50 * 50] + "x" * (before % 50 - 1) + "\n" + text + "\n" + lines[before:], end="")' "$1" "$2"
  }
  for n in 125000 90000; do
    fresh "across-$n"
    # This one begins 46 bytes before the end. It stands alone: behind the word "key" its
    # first half would look like a key too.
    across "$((n - 46))" "$value" > "$repo/docs/long.svg"
    kept 'A long picture'
    want 1 'docs/long.svg' "secrets: a key across byte $n of a file" by_hand
    fresh "allowed-across-$n"
    # The first half of this value looks like a key of its own.
    local long='7b2d9f04c6e18a35d0f7429be61c853f0a9d7e24b6c3158fe02a4d97631bc85e'
    printf '%s generic-api-key a sample\n' "$(printf '%s' "$long" | sha256sum | cut -c 1-64)" >> "$repo/tests/ci/not-keys.txt"
    across "$((n - 76))" "api_key = \"$long\"" > "$repo/docs/long.svg"
    kept 'A long picture'
    want 0 'read whole' "secrets: a value that was looked at, across byte $n of a file" by_hand
  done
  # 2: what is packed
  fresh packed
  printf 'one\n%s\n' "$key" | gzip > "$repo/docs/log.gz"
  kept 'A packed file'
  want 1 'docs/log.gz' 'secrets: a key in a file that gzip packed' by_hand
  fresh packed-xz
  printf 'one\n%s\n' "$key" > "$repo/docs/key.md"
  tar -C "$repo/docs" -cJf "$repo/docs/run.tar.xz" key.md
  rm "$repo/docs/key.md"
  kept 'A packed folder'
  want 1 'docs/run.tar.xz' 'secrets: a key in a folder that xz packed' by_hand
  fresh broken
  { seq 40000; printf '%s\n' "$key"; seq 40000; } | gzip | head -c -1000 > "$repo/docs/log.gz"
  kept 'A file that breaks off'
  want 1 'docs/log.gz' 'secrets: a key in a packed file that breaks off after it' by_hand
  # A packed file that breaks with an error hides what stands behind it, so it is a finding by itself. What came before the error is read.
  pack() { # pack <what is wrong> <text>: writes such a file
    python3 -c 'import bz2, gzip, lzma, sys
how, text = sys.argv[1], sys.argv[2].encode()
def flip(data, at):
    data = bytearray(data)
    data[at] ^= 1
    return bytes(data)
if how == "sum":
    data = flip(gzip.compress(text), -6)
elif how == "xz":
    data = lzma.compress(text)
    # The sum of a block stands before the index, and how long that is stands near the end.
    data = flip(data, len(data) - 12 - (int.from_bytes(data[-8:-4], "little") + 1) * 4 - 1)
elif how == "bzip2":
    data = flip(bz2.compress(text), 10)
elif how == "false":
    data = gzip.compress(b"BZh\n" + text)
elif how == "behind":
    data = gzip.compress(gzip.compress(b"clean\n") + text)
elif how == "deep":
    data = bytes(10_000_000)
    for _ in range(8):
        data = gzip.compress(data)
elif how == "large":
    data = gzip.compress(gzip.compress(bytes(300_000_000), 1))
sys.stdout.buffer.write(data)' "$1" "$2"
  }
  for n in sum xz bzip2 false behind; do
    fresh "pack-$n"
    pack "$n" "one"$'\n'"$key"$'\n'"two"$'\n' > "$repo/docs/log.bin"
    kept 'A packed file'
    want 1 'github-pat: blob' "secrets: a key in a packed file that is wrong, $n" by_hand
  done
  fresh pack-clean
  pack sum 'clean' > "$repo/docs/log.gz"
  kept 'A packed file with a wrong sum'
  want 1 'pack-broken: blob' 'secrets: a packed file that breaks with an error' by_hand
  printf '%s pack-broken a sample\n' "$(printf '%s' "$(git -C "$repo" rev-parse HEAD:docs/log.gz)" | sha256sum | cut -c 1-64)" >> "$repo/tests/ci/not-keys.txt"
  want 0 'read whole' 'secrets: a broken file that was looked at' by_hand
  for n in deep large; do
    fresh "pack-$n"
    pack "$n" '' > "$repo/docs/log.gz"
    kept 'A file that grows'
    want 1 "pack-too-$n: blob" "secrets: a packed file that is too $n" timeout 60 bash "$repo/tests/ci/secrets.sh" "$repo"
  done
  # 5: two rules go by the name of a file. The scan of the commits does not see a folder that only a tag holds.
  for n in nuget.config a.p12; do
    fresh "named-$n"
    git -C "$repo" tag alone "$(printf '100644 blob %s\t%s\n' "$(printf '<add key="%s" value="%s" />\n' 'ClearTextPassword' 'nine-Planted-7' |
      git -C "$repo" hash-object -w --stdin)" "$n" | git -C "$repo" mktree)"
    want 1 "$n" "secrets: a file that a rule knows by its name, $n" by_hand
  done
  # What a person has looked at is allowed by its value, wherever it stands. gitleaks itself goes by the place, in the commits.
  looked_at() { # looked_at <name of a file>: a repository where line 2 of it was looked at
    fresh "$1"
    printf '%s github-pat a sample\n' "$(printf '%s' "$value" | sha256sum | cut -c 1-64)" >> "$repo/tests/ci/not-keys.txt"
    printf 'docs/%s:github-pat:2\n' "$1" > "$repo/.gitleaksignore"
    printf 'one\n%s\n' "$key" > "$repo/docs/$1"
    git -C "$repo" add .gitleaksignore
    kept 'A sample'
  }
  looked_at go.sum
  want 0 'read whole' 'secrets: a value that was looked at' by_hand
  printf 'one\n%s\n' "${key/R7k/T8n}" > "$repo/docs/go.sum"
  kept 'Another value in the same line'
  want 1 'docs/go.sum' 'secrets: another value in a line that was looked at' by_hand
  # A link that becomes an empty file is a commit without a new line.
  fresh link
  git -C "$repo" update-index --add --cacheinfo "120000,$(printf 'LIMITS.md' | git -C "$repo" hash-object -w --stdin),docs/link"
  git -C "$repo" commit -qm 'A link'
  git -C "$repo" update-index --cacheinfo "100644,$(git -C "$repo" hash-object -w --stdin < /dev/null),docs/link"
  git -C "$repo" commit -qm 'An empty file in its place'
  want 0 'read whole' 'secrets: a link that becomes an empty file' by_hand
  # A git that is killed under gitleaks, before the last file of the last commit, and says nothing.
  fresh killed
  mkdir "$work/killed-git"
  # shellcheck disable=SC2016 # the dollar signs belong to the planted program
  printf '%s\n' '#!/bin/sh' '[ "$1 $3" = "-C log" ] || exec "$REAL" "$@"' '"$REAL" "$@" > "$CUT"' \
    'head -n "$(($(grep -an "^diff --git" "$CUT" | tail -n 1 | cut -d: -f1) - 1))" "$CUT"' 'exit 137' > "$work/killed-git/git"
  chmod +x "$work/killed-git/git"
  want 1 'bytes in the new lines' 'secrets: a file that got lost inside a commit' \
    env REAL="$(command -v git)" CUT="$work/cut-patch" PATH="$work/killed-git:$PATH" bash "$repo/tests/ci/secrets.sh" "$repo"

  # gitleaks loses this file. That is no key, and it has to be said all the same.
  fresh odd-name
  printf 'odd\n' > "$repo/docs/odd\\"
  printf 'another\n' > "$repo/docs/another.md"
  kept 'An odd name'
  want 1 'bytes in the new lines' 'secrets: a file that gitleaks loses for a backslash at the end of its name' by_hand

  # What begins like a program, a PDF or an archive is passed over by gitleaks, if nothing stands before it.
  fresh in-program
  { printf '\177ELF\002\001\001\000\n'; printf '%s\n' "$key" | iconv -f ASCII -t UTF-16LE; } > "$repo/docs/program"
  git -C "$repo" add docs/program
  git -C "$repo" commit -qm 'Program'
  want 1 'in an object of the history' 'secrets: a key in UTF-16 inside a program' bash "$repo/tests/ci/secrets.sh" "$repo"

  # A tar has its sign at byte 257 and not at its begin. With the 27 bytes that once stood before each piece, this one had it there.
  fresh like-a-tar
  { printf 'x%.0s' {1..230}; printf 'ustar\n%s\n' "$key"; } > "$repo/docs/like-a-tar.svg"
  kept 'No tar'
  want 1 'docs/like-a-tar.svg' 'secrets: a key in a picture that has the sign of a tar where a tar has it' by_hand

  fresh no-diff
  printf 'docs/key.md -diff\n' >> "$repo/.gitattributes"
  printf '%s\n' "$key" > "$repo/docs/key.md"
  git -C "$repo" add .gitattributes docs/key.md
  git -C "$repo" commit -qm 'No diff'
  want 1 'secret' 'secrets: a key in a file marked -diff' bash "$repo/tests/ci/secrets.sh" "$repo"

  fresh utf16
  { printf '\377\376'; printf '%s\n' "$key" | iconv -f ASCII -t UTF-16LE; } > "$repo/docs/key.txt"
  git -C "$repo" add docs/key.txt
  git -C "$repo" commit -qm 'UTF-16'
  git -C "$repo" rm -q docs/key.txt
  git -C "$repo" commit -qm 'Gone'
  want 1 'secret' 'secrets: a key in a UTF-16 file that was deleted again' bash "$repo/tests/ci/secrets.sh" "$repo"

  # A run of a branch reads that branch's history only; the run on main, and a run by hand, read all.
  fresh other-branch
  git -C "$repo" checkout -qb side
  printf '%s\n' "$key" > "$repo/docs/key.md"
  printf '\000%s\n' "$key" > "$repo/docs/key.bin"
  git -C "$repo" add docs/key.md docs/key.bin
  git -C "$repo" commit -qm 'Key on another branch'
  git -C "$repo" checkout -q main
  scan() { env "$@" bash "$repo/tests/ci/secrets.sh" "$repo"; }
  want 0 'read the history of this commit' 'secrets: a key on another branch is that branch'"'"'s own run'"'"'s' \
    scan GITHUB_REF=refs/heads/lane/x
  want 1 'secret' 'secrets: the run on main reads every branch' scan GITHUB_REF=refs/heads/main
  want 1 'secret' 'secrets: a run by hand reads every branch' scan AYW_BY_HAND=1
  git -C "$repo" checkout -q side
  want 1 'secret' 'secrets: the branch'"'"'s own run finds its key' scan GITHUB_REF=refs/heads/lane/x

  # A gitleaks that is content, but looked at nothing.
  mkdir "$repo/../blind"
  printf '#!/bin/sh\necho "0 commits scanned."\n' > "$repo/../blind/gitleaks"
  chmod +x "$repo/../blind/gitleaks"
  want 1 'gitleaks saw 0 of' 'secrets: commits that gitleaks did not look at' env PATH="$repo/../blind:$PATH" bash "$repo/tests/ci/secrets.sh" "$repo"

  # As GitHub does it: where the branches stand, the parts, and the last job. Each of them has the clone "here".
  fresh shared
  local origin="$repo" here_too="$work/shared-clone" ref=refs/heads/main n tips=''
  commit_there() { # commit_there <branch> <file> <text for printf>
    git -C "$origin" checkout -q "$1"
    # shellcheck disable=SC2059 # the text has bytes that only a format can say
    printf "$3" > "$origin/docs/$2"
    git -C "$origin" add docs
    git -C "$origin" commit -qm "A change of $2"
  }
  for n in $(seq 48); do commit_there main numbers.md "$n\n"; done
  git -C "$origin" branch lane
  for n in $(seq 4); do commit_there lane lane.md "$n\n"; done
  git -C "$origin" checkout -q main
  git clone -q "$origin" "$here_too"
  after='' # what GitHub says was pushed
  step_of() { env AFTER="$after" GITHUB_REF="$ref" GITHUB_OUTPUT="$work/shared-said" TIPS="$tips" bash "$here_too/tests/ci/secrets.sh" "$@"; }
  last() { # last <what the parts ended with> <filter for jq>
    RESULT=$1 SAID=$(said_in "$work/shared-said" | jq "$2") step_of whole
  }
  shared() { # shared [command...]: a whole run. The command is what happens to the branches between the parts and the last job
    : > "$work/shared-said"
    step_of tips || return
    tips=$(sed -n 's/^tips=//p' "$work/shared-said")
    for n in $(bash "$here_too/tests/ci/secrets.sh" parts); do step_of part "$n" || return; done
    "$@" || return 3
    last success .
  }
  n=$(git -C "$origin" rev-list --all --count)
  want 0 "$n of $n commits behind 2 tips" 'secrets: the parts read every commit of every branch' shared
  tips=$(sed -n 's/^tips=//p' "$work/shared-said")
  want 1 "ended with 'failure'" 'secrets: a part that went red' last failure .
  want 1 'the part part-3 did not say which commits' 'secrets: a part that is missing' last success 'del(.["part-3"])'
  want 1 'ran in part-1 and in part-2' 'secrets: a part that read what another one read' last success '.["part-2"] = .["part-1"]'
  tips=$(git -C "$origin" rev-parse main)
  want 1 'another list of commits' 'secrets: parts that did not go by the tips' last success .
  want 1 'gitleaks saw 0 of' 'secrets: a part whose commits gitleaks did not look at' env PATH="$work/blind:$PATH" TIPS="$tips" bash "$here_too/tests/ci/secrets.sh" part part-1
  # A loop that cannot read its list ends as one that has read all of it.
  broken_loop() { # broken_loop <command>...
    # shellcheck disable=SC2329 # the script calls it, in place of the word that bash has
    mapfile() { [[ " $* " != *' -u '* ]] || return 1; builtin mapfile "$@"; }
    export -f mapfile
    "$@"
  }
  tips=$(sed -n 's/^tips=//p' "$work/shared-said")
  want 1 'not every commit of part-1 was read' 'secrets: a part that came to none of its commits' broken_loop step_of part part-1

  want 0 '1 commits came since' 'secrets: a commit that came while the parts ran' shared commit_there lane later.md 'clean\n'
  shared true > /dev/null # so that what comes next is all that is new
  commit_there lane later.bin '\000\n'
  want 1 'not every commit that came since was read' 'secrets: a last job that came to none of the new commits' broken_loop last success .
  with() { # with <folder> <command>...: the programs in this folder come first
    local -x PATH="$1:$PATH"
    shift
    "$@"
  }
  mkdir "$work/silent" "$work/late" "$work/hasty"
  printf '#!/bin/sh\nexit 0\n' > "$work/silent/gitleaks"
  chmod +x "$work/silent/gitleaks"
  want 1 'did not say how many commits it saw' 'secrets: a gitleaks without a word about a new binary file' with "$work/silent" last success .
  # A gitleaks that is the real one, but for this.
  # shellcheck disable=SC2016 # the dollar signs belong to the planted program
  printf '#!/bin/sh\n[ "$1" != dir ] || { echo "scanned ~7 bytes"; exit 0; }\nexec "%s" "$@"\n' "$(command -v gitleaks)" > "$work/hasty/gitleaks"
  chmod +x "$work/hasty/gitleaks"
  want 1 'gitleaks read 7 of' 'secrets: files with NUL bytes that gitleaks did not read whole' with "$work/hasty" last success .

  # A git whose question to origin breaks off after the first branch.
  mkdir "$work/cut"
  # shellcheck disable=SC2016 # the dollar signs belong to the planted program
  printf '#!/bin/sh\n[ "$1" != ls-remote ] || { "%s" "$@" | tail -n 1; exit 128; }\nexec "%s" "$@"\n' "$(command -v git)" "$(command -v git)" > "$work/cut/git"
  chmod +x "$work/cut/git"
  want 1 'origin does not say where its branches stand' 'secrets: a last job that hears of some branches only' with "$work/cut" last success .

  # A git to which origin gives an answer without a branch, or without the branch main.
  mkdir "$work/empty" "$work/mainless"
  # shellcheck disable=SC2016 # the dollar signs belong to the planted program
  printf '#!/bin/sh\n[ "$1" != ls-remote ] || exit 0\nexec "%s" "$@"\n' "$(command -v git)" > "$work/empty/git"
  # shellcheck disable=SC2016 # the dollar signs belong to the planted program
  printf '#!/bin/sh\n[ "$1" != ls-remote ] || { "%s" "$@" | grep -v "refs/heads/main$"; exit 0; }\nexec "%s" "$@"\n' "$(command -v git)" "$(command -v git)" \
    > "$work/mainless/git"
  chmod +x "$work/empty/git" "$work/mainless/git"
  want 1 'origin does not name its branch main' 'secrets: a last job that hears of no branch' with "$work/empty" last success .
  want 1 'origin does not name its branch main' 'secrets: a last job that does not hear of main' with "$work/mainless" last success .

  # While the last job reads the files with NUL bytes, a branch comes.
  # shellcheck disable=SC2016 # the dollar signs belong to the planted program
  printf '#!/bin/sh\n[ "$1" != dir ] || git -C "%s" update-ref refs/heads/new "$(cat "%s")"\nexec "%s" "$@"\n' "$origin" "$work/new" "$(command -v gitleaks)" \
    > "$work/late/gitleaks"
  chmod +x "$work/late/gitleaks"
  put_away() { # put_away <name> <text for printf>: a commit that no ref names. Its id is in a file of that name
    git -C "$origin" branch -qf "$1" main
    commit_there "$1" new.md "$2"
    git -C "$origin" checkout -q main
    git -C "$origin" rev-parse "$1" > "$work/$1"
    git -C "$origin" branch -q -D "$1"
  }
  put_away new 'clean\n'
  want 0 'covers the 3 branches, tags and other refs that origin had at' 'secrets: a branch that came while the last job read' with "$work/late" shared
  git -C "$origin" branch -q -D new
  put_away new "$key\n"
  want 1 'a secret was found' 'secrets: a key on a branch that came while the last job read' with "$work/late" shared
  git -C "$origin" branch -q -D new

  # GitHub keeps more than branches and tags. The commits of pull requests are left out: each has a run of its own.
  noted() { git -C "$origin" notes --ref "$1" add -f -m "$2" main; }
  want 1 'a secret was found' 'secrets: a key in a note to a commit' shared noted commits "$key"
  git -C "$origin" update-ref -d refs/notes/commits
  noted commits "$key" > /dev/null 2>&1
  git -C "$origin" update-ref refs/pull/7/head refs/notes/commits
  git -C "$origin" update-ref -d refs/notes/commits
  want 0 'secrets: this covers' 'secrets: a pull request is not read by the run on main' shared
  git -C "$origin" update-ref -d refs/pull/7/head

  # A tag that comes meanwhile can stand on an old commit, and has words of its own. One with a message is in the list of origin twice.
  note() { git -C "$origin" tag -a "$1" -m "$2" main; }
  want 0 'covers the 3 branches, tags and other refs that origin had at' 'secrets: a tag that came while the parts ran' shared note clean 'clean'
  want 1 'a secret was found' 'secrets: a key in the message of a tag that came while the parts ran' shared note second "$key"
  git -C "$origin" tag -d clean second > /dev/null

  # A share of commits is read in several goes when it is long. One of them can have no line of text at all.
  git -C "$origin" checkout -q lane
  git -C "$origin" rm -q docs/later.md
  git -C "$origin" commit -qm 'A file gone'
  for n in $(seq 400); do
    [[ $(git -C "$origin" rev-parse HEAD) != [01cd]* ]] || break
    git -C "$origin" commit -q --amend -m "A file gone, $n"
  done
  git -C "$origin" checkout -q main
  tips=$(git -C "$origin" rev-parse lane)
  cp "$here_too/tests/ci/secrets.sh" "$work/secrets.sh"
  sed -i 's/-n 2500/-n 1/' "$here_too/tests/ci/secrets.sh"
  want 0 'secrets: 0 commits read, 1 have no text' 'secrets: a go with nothing but a deleted file' step_of part part-1
  cp "$work/secrets.sh" "$here_too/tests/ci/secrets.sh"
  gone() { # the branch lane goes, and the clone has never had its last commit
    commit_there lane gone.md 'clean\n'
    git -C "$origin" checkout -q main
    tips=$(git -C "$origin" rev-parse main lane | tr '\n' ' ')
    git -C "$origin" rev-parse lane > "$work/lane"
    git -C "$origin" branch -q -D lane
    : > "$work/shared-said"
    for n in $(bash "$here_too/tests/ci/secrets.sh" parts); do step_of part "$n" || return; done
    last success .
  }
  want 0 'behind 2 tips' 'secrets: a branch that was put away while the parts ran' gone
  git -C "$origin" branch -q lane "$(cat "$work/lane")"
  git -C "$origin" checkout -q lane
  printf '%s\n' "$key" | iconv -f ASCII -t UTF-16LE > "$origin/docs/key.txt"
  want 1 'in an object of the history' 'secrets: a key in a UTF-16 file of a branch that was put away' gone
  git -C "$origin" branch -q lane "$(cat "$work/lane")~1"

  want 1 'a secret was found' 'secrets: a key on a branch that came while the parts ran' shared commit_there lane key.md "$key\n"
  git -C "$origin" rm -q docs/key.md
  git -C "$origin" commit -qm 'Key gone'
  want 1 'a secret was found' 'secrets: a key that was on one branch, in its part' shared
  ref=refs/pull/7/merge
  want 0 'commits behind 1 tips' 'secrets: a pull request reads its own history in parts' shared
  ref=refs/heads/$value
  want 1 'the names' 'secrets: a key in the name of the branch that was pushed' shared
  # A tag that is pushed has a run of its own, and its message is in no commit.
  ref=refs/tags/v1
  git -C "$origin" tag -a v1 -m 'A release' main
  want 0 'secrets: this covers' 'secrets: a tag that was pushed' shared
  git -C "$origin" tag -f -a v1 -m "$key" main > /dev/null
  want 1 'a secret was found' 'secrets: a key in the message of a tag that was pushed' shared
  # The tag is replaced, or gone, before the search begins. What was pushed is read all the same.
  after=$(git -C "$origin" rev-parse refs/tags/v1)
  git -C "$origin" tag -f -a v1 -m 'A better release' main > /dev/null
  want 1 'a secret was found' 'secrets: a key in the message of a tag that was replaced since' shared
  git -C "$origin" tag -d v1 > /dev/null
  want 1 'a secret was found' 'secrets: a key in the message of a tag that is gone again' shared
  git -C "$origin" tag -a v1 -m 'A release' main
  after=$(git -C "$origin" rev-parse refs/tags/v1)
  git -C "$origin" tag -d v1 > /dev/null
  want 0 'secrets: this covers' 'secrets: a clean tag that is gone again' shared
  after=''
  ref=refs/heads/main
  git -C "$origin" checkout -q main
  git -C "$origin" branch -q -D lane
  git -C "$here_too" fetch -q --prune
  printf '%s\n' "$key" | iconv -f ASCII -t UTF-16LE > "$origin/docs/key.txt"
  git -C "$origin" add docs/key.txt
  git -C "$origin" commit -qm 'A file in UTF-16'
  git -C "$here_too" fetch -q
  want 1 'a secret was found in an object of the history' 'secrets: a key in a UTF-16 file, in the last job' shared

  # With one commit three of the four parts have none.
  fresh short
  origin=$repo here_too=$work/short-clone
  git clone -q "$origin" "$here_too"
  want 0 '1 of 1 commits behind 1 tips' 'secrets: a history of one commit' shared
}

base() { # a repository that stands for ours right after virtax came in
  fresh "$1"
  local v="$repo/virtax"
  mkdir -p "$v/worker/storage/src" "$v/worker/kernel/c" "$v/sdk"
  cp "$here/../../virtax/REUSE.toml" "$here/../../virtax/LICENSE" "$here/../../virtax/NOTICE" "$v/"
  cp "$here/../../LICENSE" "$here/../../NOTICE" "$here/../../REUSE.toml" "$repo/"
  printf '[workspace]\n' > "$v/Cargo.toml"
  printf 'version = 4\n' > "$v/Cargo.lock"
  printf 'pub fn a() {}\n' > "$v/worker/storage/src/a.rs"
  printf '// SPDX-License-%s: GPL-2.0-only\nint a;\n' Identifier > "$v/worker/kernel/c/main.c"
  printf 'pub fn b() {}\n' > "$v/sdk/b.rs"
  git -C "$repo" add virtax LICENSE NOTICE REUSE.toml
  git -C "$repo" commit -qm 'Import'
  # shellcheck disable=SC2016 # the backticks are part of the page
  printf 'Import commit: `%s`\n' "$(git -C "$repo" rev-parse HEAD)" > "$repo/docs/VIRTAX-IMPORT.md"
  git -C "$repo" add docs/VIRTAX-IMPORT.md
  git -C "$repo" commit -qm 'Note'
}

named_tree() { # named_tree <name>: a repository whose two papers name what is there, and one word more than that each
  local at
  fresh "$1"
  mkdir -p "$repo/code" "$repo/results/round-1" "$repo/results/built-1"
  printf 'raw\n' > "$repo/results/round-1/raw.txt"
  printf 'tree 0123456789abcdef0123456789abcdef01234567\n' > "$repo/results/built-1/where.txt"
  printf 'planted\tcode/a.rs\tby_hand\tnot run\tneeds a server\n' >> "$repo/tests/ci/virtax-ignored.txt"
  {
    printf '// fn only_in_a_comment() {}\n#[test]\nfn by_hand() {}\n'
    for at in $(seq 200); do printf '#[test]\nfn case_%s() {}\n' "$at"; done
  } > "$repo/code/a.rs"
  # shellcheck disable=SC2016 # the backticks are part of the papers
  for at in $(seq 200); do printf -- '- `code/a.rs::case_%s`\n' "$at"; done > "$repo/docs/DESIGN.md"
  # shellcheck disable=SC2016
  printf 'See `results/round-1`, `case_7` and [the limits](LIMITS.md).\n' >> "$repo/docs/DESIGN.md"
  cp "$repo/docs/DESIGN.md" "$repo/docs/SECURITY.md"
}

named() { # named <text of docs/DESIGN.md that is planted> <what has to be said of it> <name>
  named_tree "named-$ran"
  printf '%s\n' "$1" >> "$repo/docs/DESIGN.md"
  want 1 "$2" "named: $3" python3 "$repo/tests/ci/named.py" "$repo"
}

papers_group() {
  local lic="$here/../licences.sh"

  base clean
  want 0 - 'licences: clean tree' bash "$lic" "$repo"
  want 0 - 'papers: clean tree' bash "$repo/tests/ci/papers.sh" "$repo"

  base changed
  printf 'pub fn c() {}\n' >> "$repo/virtax/worker/storage/src/a.rs"
  want 0 - 'licences: a plain change to the core' bash "$lic" "$repo"

  base relicensed
  # The words are built from two parts so that this script claims no licence of its own.
  printf '// SPDX-License-%s: Apache-2.0\n' Identifier >> "$repo/virtax/worker/storage/src/a.rs"
  want 1 'worker/storage/src/a.rs' 'licences: a core file that says another licence' bash "$lic" "$repo"

  base newfile
  printf '// SPDX-License-%s: Apache-2.0\npub fn d() {}\n' Identifier > "$repo/virtax/worker/storage/src/d.rs"
  want 1 'worker/storage/src/d.rs' 'licences: a new core file under our licence' bash "$lic" "$repo"

  base table
  printf '\n[[annotations]]\npath = "**"\n' >> "$repo/virtax/REUSE.toml"
  want 1 'virtax/REUSE.toml' 'licences: a changed table of virtax' bash "$lic" "$repo"

  base notice
  grep -v 'Required Notice' "$repo/LICENSE" > "$repo/LICENSE.new"
  mv "$repo/LICENSE.new" "$repo/LICENSE"
  want 1 'Required Notice' 'licences: the notice line is gone' bash "$lic" "$repo"

  base words
  printf 'The core of virtax is open source.\n' >> "$repo/docs/LIMITS.md"
  want 1 'docs/LIMITS.md' 'licences: the wrong word for the core' bash "$lic" "$repo"

  base module
  mkdir -p "$repo/raise/kernel"
  printf '#include <linux/module.h>\nMODULE_LICENSE("GPL");\n' > "$repo/raise/kernel/m.c"
  want 1 'raise/kernel/m.c' 'licences: our kernel code without its licence line' bash "$lic" "$repo"

  base lock
  git -C "$repo" rm -q virtax/Cargo.lock
  want 1 'Cargo.toml has no lock file' 'papers: a lock file is missing' bash "$repo/tests/ci/papers.sh" "$repo"

  base limits
  sed -i 's/^## Limits/## Other/' "$repo/README.md"
  want 1 'Limits' 'papers: the front page names no limits' bash "$repo/tests/ci/papers.sh" "$repo"

  # A workspace of its own keeps its own lock file: the one of the workspace above does not stand for it.
  base inner
  mkdir -p "$repo/virtax/worker/ebpf"
  printf '[workspace]\n\n[package]\nname = "planted"\n' > "$repo/virtax/worker/ebpf/Cargo.toml"
  want 1 'virtax/worker/ebpf/Cargo.toml has no lock file' 'papers: the lock file of an inner workspace is missing' \
    bash "$repo/tests/ci/papers.sh" "$repo"

  base gomod
  mkdir -p "$repo/tool/inner"
  printf 'module a\n' > "$repo/tool/go.mod"
  : > "$repo/tool/go.sum"
  printf 'module b\n\nrequire x v1.0.0\n' > "$repo/tool/inner/go.mod"
  want 1 'tool/inner/go.mod has no lock file' 'papers: a Go module without its own checksum file' \
    bash "$repo/tests/ci/papers.sh" "$repo"

  # shellcheck disable=SC2016 # the backticks are part of the papers
  {
    named_tree named
    want 0 '0 wrong' 'named: papers that name what is there' python3 "$repo/tests/ci/named.py" "$repo"
    named 'Red without it: `code/a.rs::a_test_that_is_gone`' 'DESIGN.md:202: code/a.rs does not define a_test_that_is_gone' \
      'a test that is not there'
    named '`code/a.rs::only_in_a_comment`' 'does not define only_in_a_comment' 'a function that only a comment has'
    named '`code/gone.rs::case_1`' 'there is no code/gone.rs' 'a file that is not there'
    named 'Result: `results/round-2`' 'there is no results/round-2' 'a folder of results that is not there'
    # Made of parts, because this script is code in that repository too.
    named "\`case_$((200 + 1))\`" 'no file of code has the word case_2' 'a word that no code has'
    named 'See [this](GONE.md).' 'the link GONE.md leads to nothing' 'a link that leads to nothing'
    local idle='no job runs code/a.rs::by_hand, and no result'
    named 'Red without it: `code/a.rs::by_hand`' "DESIGN.md:202: $idle stands beside it" 'a test that no job runs, without a result'
    named 'Red without it: `code/a.rs::by_hand`, `results/round-1`' "$idle beside it says its build" 'one whose result says no build'
    named $'- `code/a.rs::by_hand`\n- `results/built-1`' "$idle stands beside it" 'one with the result of another line'
    # A test of ours has no list: its own mark says that no job runs it.
    named_tree named-marked
    printf '#[test]\n#[ignore = "needs root"]\nfn marked() {}\n' >> "$repo/code/a.rs"
    printf 'Red without it: `code/a.rs::marked`\n' >> "$repo/docs/DESIGN.md"
    want 1 'no job runs code/a.rs::marked, and no result stands beside it' 'named: a test of ours that is marked as ignored' \
      python3 "$repo/tests/ci/named.py" "$repo"
    named_tree named-idle
    printf 'See `code/a.rs::by_hand`, `results/built-1/where.txt`.\n' >> "$repo/docs/SECURITY.md"
    printf '\n**1. A point.**\n- Red without it: `code/a.rs::by_hand`\n- Also: `results/built-1`\n\n' >> "$repo/docs/DESIGN.md"
    want 0 '0 wrong' 'named: a test that no job runs, with a result of a named build' python3 "$repo/tests/ci/named.py" "$repo"
    sed -i 's/\tnot run\t/\tkvm\t/' "$repo/tests/ci/virtax-ignored.txt"
    want 1 'has no test that is not run' 'named: a list that no longer says which tests no job runs' \
      python3 "$repo/tests/ci/named.py" "$repo"
    named_tree named-few
    tail -50 "$repo/docs/DESIGN.md" > "$repo/docs/few"
    mv "$repo/docs/few" "$repo/docs/DESIGN.md"
    want 1 'names found, there were at least' 'named: a paper that has lost its names' \
      python3 "$repo/tests/ci/named.py" "$repo"
  }

  # The import test must see one changed byte of virtax.
  repo="$work/import"
  git -c advice.detachedHead=false clone -q --no-local "$here/../.." "$repo"
  git -C "$repo" config user.name T
  git -C "$repo" config user.email 1+t@users.noreply.github.com
  git -C "$repo" config core.autocrlf false
  # Our own changes to virtax do not count here: the planted one stands on the folder as it was imported.
  local start
  # shellcheck disable=SC2016 # the backticks are part of the page
  start=$(grep -oE '^Import commit: `[0-9a-f]{40}`' "$repo/docs/VIRTAX-IMPORT.md" | grep -oE '[0-9a-f]{40}')
  git -C "$repo" rm -rq virtax
  git -C "$repo" checkout -q "$start" -- virtax
  printf 'x\n' >> "$repo/virtax/NOTICE"
  git -C "$repo" add -A virtax
  git -C "$repo" commit -qm 'Planted change'
  # shellcheck disable=SC2016 # the backticks are part of the page
  printf 'Import commit: `%s`\n' "$(git -C "$repo" rev-parse HEAD)" > "$repo/docs/VIRTAX-IMPORT.md"
  want 1 '2478 files, 2 different' 'import: one changed file of virtax' bash "$repo/tests/import.sh"
  # A diff that breaks prints no difference, which is not the same as none.
  mkdir "$work/broken-diff"
  printf '#!/bin/sh\nexit 2\n' > "$work/broken-diff/diff"
  chmod +x "$work/broken-diff/diff"
  want 1 'diff could not compare' 'import: a comparison that failed' env PATH="$work/broken-diff:$PATH" bash "$repo/tests/import.sh"

  # The earlier imports: the search for private words leaves them out, so none may be anything but theirs.
  repo="$work/earlier"
  git -c advice.detachedHead=false clone -q --no-local "$here/../.." "$repo"
  git -C "$repo" config user.name T
  git -C "$repo" config user.email 1+t@users.noreply.github.com
  git -C "$repo" config core.autocrlf false
  want 0 'virtax v0.1.18: the earlier import 3974462ed is theirs' 'import: an earlier import is that release' \
    bash "$repo/tests/import.sh"
  local page="$repo/docs/VIRTAX-IMPORT.md" whole old=3974462ed632602324c0edc6299b44e45d29667e
  whole=$(cat "$page")
  listed() { # listed <text of the line>: the page with that line of earlier imports
    { grep -v '^Earlier import commits:' <<< "$whole"; printf 'Earlier import commits: %s\n' "$1"; } > "$page"
  }
  printf 'x\n' >> "$repo/virtax/NOTICE"
  git -C "$repo" commit -qam 'A commit of ours'
  # shellcheck disable=SC2016 # the backticks are part of the page
  listed "$(printf '`%s` (v0.1.18), `%s` (v0.1.18).' "$old" "$(git -C "$repo" rev-parse HEAD)")"
  want 1 'is not virtax v0.1.18' 'import: a commit of ours on the list of earlier imports' bash "$repo/tests/import.sh"
  git -C "$repo" rm -rq virtax
  git -C "$repo" checkout -q "$old" -- virtax
  printf 'x\n' >> "$repo/README.md"
  git -C "$repo" commit -qm 'Their tree, and a change of ours beside it' virtax README.md
  # shellcheck disable=SC2016 # the backticks are part of the page
  listed "$(printf '`%s` (v0.1.18).' "$(git -C "$repo" rev-parse HEAD)")"
  want 1 'changes files outside virtax/' 'import: a listed commit that changes more than virtax' bash "$repo/tests/import.sh"
  # shellcheck disable=SC2016 # the backticks are part of the page
  listed "$(printf '`%s` (v9.9.9).' "$old")"
  want 1 'virtax has no tag v9.9.9' 'import: a release that virtax does not have' bash "$repo/tests/import.sh"
  listed "$old"
  want 1 'the line of earlier import commits' 'import: a list that cannot be read' bash "$repo/tests/import.sh"
}

plant_ebpf() { # an eBPF program as virtax has them: a workspace of its own whose program has no tests
  local e="$repo/virtax/worker/ebpf"
  mkdir -p "$e/src"
  printf '[workspace]\n\n[package]\nname = "planted-ebpf"\nedition = "2024"\n\n[[bin]]\nname = "planted-ebpf"\npath = "src/main.rs"\ntest = false\n' > "$e/Cargo.toml"
  printf 'fn main() {}\n' > "$e/src/main.rs"
  (cd "$e" && cargo generate-lockfile --offline -q)
}

dep_commit() { # dep_commit <text>: one more commit in the planted library that comes through git
  printf '// %s\npub fn v() {}\n' "$1" > "$dep/src/lib.rs"
  git -C "$dep" add -A
  git -C "$dep" -c user.name=T -c user.email=t@users.noreply.github.com commit -qm "$1"
}

plant_dep() { # plant_dep <member>: that member gets a library from a git repository on this disk
  dep="$work/dep-$1-$ran"
  mkdir -p "$dep/src"
  printf '[package]\nname = "planted-dep"\nedition = "2024"\n' > "$dep/Cargo.toml"
  git -C "$dep" init -q
  dep_commit one
  printf 'planted-dep = { git = "file://%s" }\n' "$dep" >> "$repo/virtax/$1/Cargo.toml"
}

rust_base() { # rust_base <name> [plant...]: virtax with two crates, one of which has a lint fault, and ours
  fresh "$1"
  export CARGO_TARGET_DIR="$work/target-$1"
  local v="$repo/virtax" c
  mkdir -p "$v/a/src" "$v/b/src" "$repo/raise/src"
  cp "$here/../../virtax/rust-toolchain.toml" "$v/"
  printf '[workspace]\nresolver = "3"\nmembers = ["a", "b"]\nexclude = ["worker/ebpf"]\n' > "$v/Cargo.toml"
  for c in a b; do
    printf '[package]\nname = "planted-%s"\nedition = "2024"\n\n[dependencies]\n' "$c" > "$v/$c/Cargo.toml"
  done
  printf '#[test]\nfn works() {}\n' > "$v/a/src/lib.rs"
  printf 'pub fn x() {\n    let unused = 1;\n}\n\n#[test]\nfn broken() {\n    panic!("planted");\n}\n' > "$v/b/src/lib.rs"
  printf '[package]\nname = "planted-ours"\nedition = "2024"\n\n[dependencies]\n\n[workspace]\n' > "$repo/raise/Cargo.toml"
  printf '#[test]\nfn works() {}\n' > "$repo/raise/src/lib.rs"
  shift
  if [ $# -gt 0 ]; then "$@"; fi
  (cd "$v" && cargo generate-lockfile -q)
  (cd "$repo/raise" && RUSTUP_TOOLCHAIN=$(sed -n 's/^channel *= *"\(.*\)"/\1/p' "$v/rust-toolchain.toml") cargo generate-lockfile --offline -q)
  git -C "$repo" add virtax raise
  git -C "$repo" commit -qm 'Import'
  # shellcheck disable=SC2016 # the backticks are part of the page
  printf 'Import commit: `%s`\n' "$(git -C "$repo" rev-parse HEAD)" > "$repo/docs/VIRTAX-IMPORT.md"
}

rust_group() {
  local rust="$here/rust.sh"

  rust_base clean
  want 0 - 'rust: clean tree, the unchanged crate with the lint fault is left alone' bash "$rust" "$repo"

  rust_base format
  printf 'pub fn  a() {}\n' >> "$repo/raise/src/lib.rs"
  want 1 'Diff in' 'rust: our code is not formatted' bash "$rust" "$repo"

  rust_base lint
  printf '\npub fn a() {\n    let unused = 1;\n}\n' >> "$repo/raise/src/lib.rs"
  want 1 'unused variable' 'rust: a warning in our code' bash "$rust" "$repo"

  rust_base failing
  printf '\n#[test]\nfn broken() {\n    panic!("planted");\n}\n' >> "$repo/raise/src/lib.rs"
  want 1 'planted' 'rust: a failing test of ours' bash "$rust" "$repo"

  rust_base ignored
  printf '\n#[test]\n#[ignore]\nfn silent() {}\n' >> "$repo/raise/src/lib.rs"
  want 1 'without a reason' 'rust: a test of ours ignored in silence' bash "$rust" "$repo"

  rust_base changed
  printf '// changed\n' >> "$repo/virtax/b/src/lib.rs"
  want 1 'unused variable' 'rust: a changed crate of virtax is found and linted' bash "$rust" "$repo"

  rust_base ebpf plant_ebpf
  rm -r "$repo/raise" # no test of ours, so that none can stand in for the program
  printf '// changed\n' >> "$repo/virtax/worker/ebpf/src/main.rs"
  want 0 - 'rust: a change to an eBPF program only, which can have no tests' bash "$rust" "$repo"

  rust_base shared
  printf '\n[profile.dev]\ndebug = 0\n' >> "$repo/virtax/Cargo.toml"
  want 1 'unused variable' 'rust: a changed build file of the whole workspace selects every crate' bash "$rust" "$repo"

  local which
  for which in b a; do
    rust_base "library-$which" plant_dep "$which"
    dep_commit two
    (cd "$repo/virtax" && cargo update -q -p planted-dep)
    if [ "$which" = b ]; then
      want 1 'unused variable' 'rust: a new version of a library selects the crate that uses it' bash "$rust" "$repo"
    else
      want 0 - 'rust: a new version of a library leaves a crate alone that does not use it' bash "$rust" "$repo"
    fi
  done

  rust_base stray
  mkdir -p "$repo/door2"
  printf 'fn main() {}\n' > "$repo/door2/main.rs"
  want 1 'door2/main.rs' 'rust: a Rust file that no build knows' bash "$rust" "$repo"
}

claims_base() { # a repository with one proven claim, its code, its test, its result and its number
  fresh "$1"
  mkdir -p "$repo/results" "$repo/raise"
  echo 'Its own text: the numbers in the real one have their results elsewhere.' > "$repo/README.md"
  cp "$here/../claims.py" "$here/../facts.py" "$repo/tests/"
  printf 'fn keeps_the_count() {}\n' > "$repo/raise/count.rs"
  printf 'check the count\n' > "$repo/tests/count.sh"
  printf 'FACT {"id": "pause", "value": 1.5, "unit": "s", "n": 7, "worst": 2.5, "commit": "c", "run": "r"}\n' \
    > "$repo/results/pause.txt"
  (cd "$repo" && "$python" tests/facts.py)
  {
    echo '| id | sentence | file | marker | test | result file | state |'
    echo '|----|----------|------|--------|------|-------------|-------|'
    echo '| A | The count is kept. | raise/count.rs | keeps_the_count | tests/count.sh::count | results/pause.txt | PROVEN |'
    echo '| B | The disk comes back too. | - | - | - | raw files not published | SPIKE |'
  } > "$repo/CLAIMS.md"
}

claims_group() {
  python=$(command -v python3 || command -v python)
  # shellcheck disable=SC2016 # the inner shell expands these
  local claims=(bash -c 'cd "$1" && "$2" tests/claims.py' -)

  claims_base clean
  want 0 '1 PROVEN' 'claims: clean tree' "${claims[@]}" "$repo" "$python"

  claims_base marker
  printf 'fn other() {}\n' > "$repo/raise/count.rs"
  want 1 'is not in raise/count.rs' 'claims: a claim whose marker is gone' "${claims[@]}" "$repo" "$python"

  claims_base number
  printf 'The pause is 1.25 s.\n' >> "$repo/README.md"
  want 1 'the number 1.25' 'claims: a number that no result holds' "${claims[@]}" "$repo" "$python"

  claims_base known
  printf 'The pause is 1.5 s, at worst 2.5 s, over 7 rounds. <!-- fact: pause -->\n' >> "$repo/README.md"
  want 0 '1 PROVEN' 'claims: numbers that the results hold' "${claims[@]}" "$repo" "$python"

  # A number stands for a measurement only with the name of its fact, and in that fact's unit.
  claims_base unnamed
  printf 'The pause is 1.5 s.\n' >> "$repo/README.md"
  want 1 'the number 1.5 s names no fact' 'claims: a measured number without the name of its fact' "${claims[@]}" "$repo" "$python"

  claims_base count-as-time
  printf 'The pause was 7 ms. <!-- fact: pause -->\n' >> "$repo/README.md"
  want 1 'the number 7 ms is not in the fact pause' 'claims: the count of rounds given as a time' "${claims[@]}" "$repo" "$python"

  claims_base unit
  printf 'The pause was 1.5 ms. <!-- fact: pause -->\n' >> "$repo/README.md"
  want 1 'the number 1.5 ms is not in the fact pause' 'claims: a number in another unit than measured' "${claims[@]}" "$repo" "$python"

  claims_base small-unit
  printf 'The pause was 987654 microseconds. <!-- fact: pause -->\n' >> "$repo/README.md"
  want 1 'the number 987654 microseconds' 'claims: a unit that was not read before' "${claims[@]}" "$repo" "$python"

  # A count of successes: only "value of n" says it, and a word for "all" needs a fact in which all did.
  counted_base() { # counted_base <name> <line for the README>: with 5 of 6 and 6 of 6
    claims_base "$1"
    local f='FACT {"id": "%s", "value": %s, "unit": "rounds continued", "n": 6, "worst": %s, "commit": "c", "run": "r"}\n'
    # shellcheck disable=SC2059 # the format is in f
    { printf "$f" some 5 5; printf "$f" whole 6 6; } > "$repo/results/count.txt"
    (cd "$repo" && "$python" tests/facts.py)
    printf '%s\n' "$2" >> "$repo/README.md"
  }
  counted_base tries 'It went on after 6 crashes. <!-- fact: some -->'
  want 1 'the number 6 crashes is not in the fact some' 'claims: the number of tries given as the successes' "${claims[@]}" "$repo" "$python"
  counted_base beside 'It went on after 6 crashes. <!-- fact: some, pause -->'
  want 1 'the number 6 crashes' 'claims: nor beside another fact' "${claims[@]}" "$repo" "$python"
  counted_base bare 'It went on in 5 rounds. <!-- fact: some -->'
  want 1 'the number 5 rounds' 'claims: the successes without the tries' "${claims[@]}" "$repo" "$python"
  counted_base share 'It went on in 5 of 6 crashes. <!-- fact: some -->'
  want 0 '1 PROVEN' 'claims: value of n' "${claims[@]}" "$repo" "$python"
  local words i=0
  for words in 'after all six crashes' 'after every crash' 'in each round' 'with all of the servers' 'after six crashes' 'in each of six crashes' 'in six of its rounds'; do
    i=$((i + 1))
    counted_base "words$i" "It went on $words."
    want 1 'names no fact' "claims: \"$words\" without a fact" "${claims[@]}" "$repo" "$python"
    counted_base "some$i" "It went on $words. <!-- fact: some -->"
    want 1 'not in the fact some' "claims: \"$words\" where not all did" "${claims[@]}" "$repo" "$python"
    counted_base "whole$i" "It went on $words. <!-- fact: whole -->"
    want 0 '1 PROVEN' "claims: \"$words\" where all did" "${claims[@]}" "$repo" "$python"
  done
  counted_base other-number 'It went on after all seven crashes. <!-- fact: whole -->'
  want 1 '"all seven crashes" is not in the fact whole' 'claims: another number than the fact holds' "${claims[@]}" "$repo" "$python"

  # A rate is one unit: "2804 MB/s" is not 2804 MB.
  rate_base() { # rate_base <name> <line for the README>
    claims_base "$1"
    printf 'FACT {"id": "rate", "value": 1782.0, "unit": "MB/s", "n": 3, "worst": 2804.0, "commit": "c", "run": "r"}\n' \
      > "$repo/results/rate.txt"
    (cd "$repo" && "$python" tests/facts.py)
    printf '%s\n' "$2" >> "$repo/README.md"
  }
  rate_base rate 'It took 2804 MB/s. <!-- fact: rate -->'
  want 0 '1 PROVEN' 'claims: a rate with its fact' "${claims[@]}" "$repo" "$python"
  rate_base rate-size 'It took 2804 MB. <!-- fact: rate -->'
  want 1 'the number 2804 MB is not in the fact rate' 'claims: a size for a fact that is a rate' "${claims[@]}" "$repo" "$python"
  rate_base rate-other 'It took 2804 MiB/s. <!-- fact: rate -->'
  want 1 'the number 2804 MiB/s is not in the fact rate' 'claims: another rate than measured' "${claims[@]}" "$repo" "$python"

  rate_base two-marks 'It took 2804 MB/s <!-- fact: rate -->, and the pause was 1.5 s. <!-- fact: pause -->'
  want 0 '1 PROVEN' 'claims: two marks on one line' "${claims[@]}" "$repo" "$python"

  claims_base no-such
  printf 'The pause is 1.5 s. <!-- fact: paws -->\n' >> "$repo/README.md"
  want 1 'there is no fact paws' 'claims: a fact that does not exist' "${claims[@]}" "$repo" "$python"

  claims_base of
  printf 'It held in 7 of 9 rounds. <!-- fact: pause -->\n' >> "$repo/README.md"
  want 1 'the number 7 of 9 is not in the fact pause' 'claims: a share that no fact holds' "${claims[@]}" "$repo" "$python"

  claims_base reason
  printf 'The pause is 9 s. <!-- not a result: example -->\n' >> "$repo/README.md"
  want 1 'a reason of three words or more' 'claims: "not a result" without a real reason' "${claims[@]}" "$repo" "$python"

  claims_base kinds
  printf 'The pause is 1.5 s. <!-- fact: pause -->\nIt waits 9 s. <!-- not a result: a chosen limit -->\n' >> "$repo/README.md"
  want 0 '1 lines with a number name a fact, 1 are marked not a result' 'claims: the report counts both marks' "${claims[@]}" "$repo" "$python"

  # A mark covers the text before it, back to the mark before: beside one a number is still held against its fact.
  both_base() { # both_base <name> <line for the README>: with a fact of 320 MiB
    claims_base "$1"
    printf 'FACT {"id": "room", "value": 320, "unit": "MiB of new places", "n": 32, "worst": null, "commit": "c", "run": "r"}\n' \
      > "$repo/results/room.txt"
    (cd "$repo" && "$python" tests/facts.py)
    printf '%s\n' "$2" >> "$repo/README.md"
  }
  both_base both-right 'It waits 9 s. <!-- not a result: a chosen limit --> Each took 320 MiB. <!-- fact: room -->'
  want 0 '1 lines with a number name a fact, 1 are marked not a result' 'claims: a line with both marks' "${claims[@]}" "$repo" "$python"
  both_base both-before 'It waits 9 s. <!-- not a result: a chosen limit --> Each took 256 MiB. <!-- fact: room -->'
  want 1 'the number 256 MiB is not in the fact room' 'claims: a wrong number behind "not a result"' "${claims[@]}" "$repo" "$python"
  both_base both-after 'Each took 256 MiB. <!-- fact: room --> It waits 9 s. <!-- not a result: a chosen limit -->'
  want 1 'the number 256 MiB is not in the fact room' 'claims: a wrong number in front of "not a result"' "${claims[@]}" "$repo" "$python"
  both_base both-bare 'It waits 9 s. <!-- not a result: a chosen limit --> Each took 320 MiB.'
  want 1 'the number 320 MiB names no fact' 'claims: a number behind "not a result" without a mark' "${claims[@]}" "$repo" "$python"

  claims_base listed
  printf 'The pause is 1.5 s, at worst 3 s.\n' >> "$repo/README.md"
  cp "$repo/README.md" "$work/before.md"
  # shellcheck disable=SC2016 # the inner shell expands these
  local list=(bash -c 'cd "$1" && "$2" tests/claims.py --list "$3"' -)
  want 0 'the same number as 1.5: pause (s)' 'claims: the list names the fact with the same number' "${list[@]}" "$repo" "$python" .
  want 0 'no fact has 3' 'claims: and says so where none has it' "${list[@]}" "$repo" "$python" .
  want 0 - 'claims: the list writes nothing' cmp "$repo/README.md" "$work/before.md"
  git -C "$repo" add -A
  git -C "$repo" commit -qm 'A number'
  cp "$repo/docs/LIMITS.md" "$repo/README.md"
  want 0 'README.md:' 'claims: the list of a branch that is not checked out' "${list[@]}" "$repo" "$python" main

  # What a real run uses stands under tests/ too: ./try starts a program there.
  claims_base real-run
  mkdir -p "$repo/tests/qemu"
  printf 'start_server || true\n' > "$repo/tests/qemu/run.sh"
  want 1 'a result is thrown away' 'claims: an error swallowed in a program under tests/ that a run uses' "${claims[@]}" "$repo" "$python"

  claims_base real-test
  mkdir -p "$repo/tests/qemu" "$repo/raise/tests"
  printf 'start_server || true\n' > "$repo/tests/qemu/test_run.py"
  printf 'start_server || true\n' > "$repo/raise/tests/any.sh"
  want 0 '1 PROVEN' 'claims: a test may swallow one' "${claims[@]}" "$repo" "$python"

  claims_base result
  sed -i 's#| results/pause.txt | PROVEN#| raw files not published | PROVEN#' "$repo/CLAIMS.md"
  want 1 'PROVEN needs a result file' 'claims: proven without a result file' "${claims[@]}" "$repo" "$python"

  claims_base said
  printf 'The disk comes\nback too.\n' >> "$repo/README.md"
  want 1 'not PROVEN' 'claims: a public text says what is not proven' "${claims[@]}" "$repo" "$python"

  claims_base stand
  printf 'fn mock_disk() {}\n' >> "$repo/raise/count.rs"
  want 1 'a stand-in' 'claims: a stand-in in our code' "${claims[@]}" "$repo" "$python"

  claims_base tested
  printf 'mock_disk\n' >> "$repo/tests/count.sh"
  want 0 '1 PROVEN' 'claims: the same word in a test is fine' "${claims[@]}" "$repo" "$python"

  claims_base thrown
  printf 'fn f() {\n    let _ = keeps_the_count();\n}\n' >> "$repo/raise/count.rs"
  want 1 'thrown away' 'claims: a result thrown away' "${claims[@]}" "$repo" "$python"

  claims_base why
  printf 'fn f() {\n    // ignored: the count was read before\n    let _ = keeps_the_count();\n}\n' >> "$repo/raise/count.rs"
  want 0 '1 PROVEN' 'claims: thrown away with its reason' "${claims[@]}" "$repo" "$python"

  claims_base allowed
  printf '// the mock in the name of the old disk\n' >> "$repo/raise/count.rs"
  printf 'raise/count.rs\tthe mock in the name\tplanted reason\n' > "$repo/tests/claims-allowed.txt"
  want 0 '1 PROVEN' 'claims: a line that the list allows' "${claims[@]}" "$repo" "$python"
  printf 'raise/count.rs\tno such line\tplanted reason\n' >> "$repo/tests/claims-allowed.txt"
  want 1 'allows nothing' 'claims: an allowance that fits no line' "${claims[@]}" "$repo" "$python"

  claims_base table
  printf '<!-- made by tests/facts.py table -->\nold\n<!-- end of what facts.py made -->\n' > "$repo/docs/NUMBERS.md"
  facts_check() { (cd "$repo" && "$python" tests/facts.py check); }
  want 1 'is not what facts.py writes' 'claims: a table of facts that nothing wrote' facts_check
  (cd "$repo" && "$python" tests/facts.py table)
  want 0 - 'claims: the table as facts.py wrote it' facts_check
  sed -i '/^| pause /s/1.5 s/1.4 s/' "$repo/docs/NUMBERS.md"
  want 1 'is not what facts.py writes' 'claims: one digit of a table changed by hand' facts_check
  sed -i '/end of what facts.py made/d' "$repo/docs/NUMBERS.md"
  want 1 'needs its two marks' 'claims: a table without its end' facts_check

  claims_base stale
  sed -i 's/"value": 1.5/"value": 1.4/' "$repo/results/pause.txt"
  want 1 'differs from the result files' 'claims: a result file changed, the facts did not' \
    bash -c 'cd "$1" && "$2" tests/facts.py check' - "$repo" "$python"
  claims_base sample
  printf 'sample 9.9\n' >> "$repo/results/pause.txt"
  want 1 'differs from the result files' 'claims: a sample changed, its FACT line did not' \
    bash -c 'cd "$1" && "$2" tests/facts.py check' - "$repo" "$python"

  claims_base none
  sed -i '3,$d' "$repo/CLAIMS.md"
  want 1 'holds no claim' 'claims: an empty table' "${claims[@]}" "$repo" "$python"
}

merge_online() { # runs inside merge_group: merge-ok.sh asks "gh" for everything
  local ok="$here/../merge-ok.sh" sha=0123456789012345678901234567890123456789 at="$work/github" job sep=''
  mkdir -p "$at/bin"
  cat > "$at/bin/gh" <<'GH'
#!/usr/bin/env bash
at=$(dirname "$0")/..
where='' filter=''
shift
while [ $# -gt 0 ]; do
  case $1 in
    --jq) filter=$2; shift ;;
    -H | -f | -F) shift ;;
    --paginate) ;;
    *) where=$1 ;;
  esac
  shift
done
case $where in
  graphql) exit 0 ;;
  *contents/tests/ci/jobs.txt*) cat "$at/jobs.txt"; exit ;;
  *contents/tests/ci/left-out.txt*) exit 0 ;;
  *check-runs*) file=checks ;;
  */compare/*) file=compare ;;
  */pulls) file=pulls ;;
  *workflows/ci.yml/runs*) file=runs ;;
  */actions/runs/*/jobs*) file=jobs ;;
  */comments*) file=comments ;;
  */issues/*) file=issue ;;
  *) echo "no answer planted for $where" >&2; exit 1 ;;
esac
jq -r "$filter" "$at/$file.json"
GH
  chmod +x "$at/bin/gh"
  cp "$here/jobs.txt" "$at/jobs.txt"
  local checks='' jobs=''
  while IFS= read -r job; do
    case $job in '' | '#'*) continue ;; esac
    checks+="$sep{\"name\":\"$job\",\"status\":\"completed\",\"conclusion\":\"success\",\"app\":{\"slug\":\"github-actions\"}}"
    jobs+="$sep{\"name\":\"$job\",\"conclusion\":\"success\"}"
    sep=,
  done < "$here/jobs.txt"
  printf '{"check_runs":[%s]}' "$checks" > "$at/checks.json"
  printf '{"jobs":[%s]}' "$jobs" > "$at/jobs.json"
  cp "$at/jobs.json" "$at/jobs.green"
  printf '{"files":[{"filename":"docs/LIMITS.md"}]}' > "$at/compare.json"
  printf '[{"number":7}]' > "$at/pulls.json"
  printf '{"author_association":"OWNER","body":""}' > "$at/issue.json"
  printf '[]' > "$at/comments.json"
  on() { # on <branch>: the one run of the commit is on it
    jq -n --arg branch "$1" '{workflow_runs: [{id: 11, head_branch: $branch}]}' > "$at/runs.json"
  }
  ask() { env -u AYW_CHECK_RUNS -u AYW_PULLS "PATH=$at/bin:$PATH" bash "$ok" "$sha"; }

  on suite/a
  want 0 'run 11 on suite/a' 'merge: asked of GitHub, a whole run is found' ask
  on suite/v0.1.19_again/a-b
  want 0 'run 11 on suite/v0.1.19_again/a-b' 'merge: a name with more signs gives the same answer' ask
  sed 's/{"name":"zig","conclusion":"success"}/{"name":"zig","conclusion":"failure"}/' "$at/jobs.green" > "$at/jobs.json"
  on suite/a
  want 1 'lacks 1' 'merge: asked of GitHub, a red job of the run is seen' ask
  # git takes this name. In a program of jq it ends the list early and comments the rest out.
  on 'suite/a",.name,"success"]|@tsv#'
  want 1 'a name that this gate does not take' 'merge: a branch name that would turn a red job green' ask
  cp "$at/jobs.green" "$at/jobs.json"
  on 'suite/a"b'
  want 1 'a name that this gate does not take' 'merge: a branch name with a quote' ask
}

merge_group() {
  local ok="$here/../merge-ok.sh" sha=0123456789012345678901234567890123456789 job
  local all="$work/all.tsv" some="$work/some.tsv" changed="$work/changed" said="$work/said" n
  local main="$work/main-jobs"
  export AYW_CHANGED="$work/changed" AYW_RECORD="$work/said" AYW_MAIN_JOBS="$work/main-jobs"
  # The review threads come from a planted "gh": it prints the file "threads", or fails when "gh-fails" is there.
  mkdir -p "$work/bin"
  cat > "$work/bin/gh" <<GH
#!/bin/sh
[ ! -e "$work/gh-fails" ] || { echo 'HTTP 502' >&2; exit 1; }
cat "$work/threads"
GH
  chmod +x "$work/bin/gh"
  local path_before=$PATH
  export PATH="$work/bin:$PATH" AYW_PULLS=7 AYW_AFTER_SECONDS=0
  : > "$work/threads"
  cp "$here/jobs.txt" "$main"
  printf 'docs/LIMITS.md\n' > "$changed"
  : > "$said"
  n=$(grep -c -v -e '^#' -e '^$' "$here/left-out.txt")
  while IFS= read -r job; do
    case $job in '' | '#'*) continue ;; esac
    printf '%s\tcompleted\tsuccess\tgithub-actions\n' "$job"
  done < "$here/jobs.txt" > "$all"

  awk -F '\t' '{ print "11\tsuite/a\t" $1 "\tsuccess" }' "$all" > "$work/whole"
  export AYW_WHOLE="$work/whole"
  want 0 'none failed' 'merge: every job green' env "AYW_CHECK_RUNS=$all" bash "$ok" "$sha"
  want 0 'the whole suite ran on that commit: run 11 on suite/a' 'merge: and the whole run is named' \
    env "AYW_CHECK_RUNS=$all" bash "$ok" "$sha"
  : > "$work/no-whole"
  want 1 'no whole run on suite/' 'merge: no run on suite/... of the commit' \
    env "AYW_CHECK_RUNS=$all" "AYW_WHOLE=$work/no-whole" bash "$ok" "$sha"
  grep -v 'suite (net)' "$work/whole" > "$work/part-whole"
  want 1 'run 11 lacks 1' 'merge: a run on suite/... that lacks a job' \
    env "AYW_CHECK_RUNS=$all" "AYW_WHOLE=$work/part-whole" bash "$ok" "$sha"
  sed 's/suite (net)\tsuccess/suite (net)\tfailure/' "$work/whole" > "$work/part-whole"
  want 1 'lacks 1' 'merge: a run on suite/... with a red job' \
    env "AYW_CHECK_RUNS=$all" "AYW_WHOLE=$work/part-whole" bash "$ok" "$sha"
  { grep -v 'suite (net)' "$work/whole"; printf '12\tsuite/b\tsuite (net)\tsuccess\n'; } > "$work/part-whole"
  want 1 'no whole run' 'merge: two runs that only together hold every job' \
    env "AYW_CHECK_RUNS=$all" "AYW_WHOLE=$work/part-whole" bash "$ok" "$sha"
  grep -v '^virtax-suite' "$all" > "$some"
  want 1 'missing: virtax-suite' 'merge: a job that did not run' env "AYW_CHECK_RUNS=$some" bash "$ok" "$sha"
  sed 's/^zig\tcompleted\tsuccess/zig\tcompleted\tfailure/' "$all" > "$some"
  want 1 'not green: zig' 'merge: a red job' env "AYW_CHECK_RUNS=$some" bash "$ok" "$sha"
  sed 's/^zig\tcompleted\tsuccess/zig\tin_progress\tnone/' "$all" > "$some"
  want 1 'not green: zig' 'merge: a job still running' env "AYW_CHECK_RUNS=$some" bash "$ok" "$sha"
  sed 's/^zig\tcompleted\tsuccess/zig\tcompleted\tskipped/' "$all" > "$some"
  want 1 'not green: zig' 'merge: a skipped job' env "AYW_CHECK_RUNS=$some" bash "$ok" "$sha"
  { cat "$all"; printf 'scan\tcompleted\tfailure\tother\n'; } > "$some"
  want 1 'not green: scan' 'merge: a failed check of another service' env "AYW_CHECK_RUNS=$some" bash "$ok" "$sha"
  { cat "$all"; printf 'scan\tin_progress\tnone\tother\n'; } > "$some"
  want 0 'has not finished' 'merge: an unfinished check of another service is named' env "AYW_CHECK_RUNS=$some" bash "$ok" "$sha"
  : > "$some"
  want 1 'missing: text' 'merge: no checks at all' env "AYW_CHECK_RUNS=$some" bash "$ok" "$sha"
  want 1 '40 hex digits' 'merge: a short commit id' env "AYW_CHECK_RUNS=$all" bash "$ok" 0123456

  # A change under virtax/ needs the record of a run of the tests that were left out.
  printf 'virtax/worker/bin/src/main.rs\n' > "$changed"
  want 1 'no record' 'merge: a change of virtax without a run of the left-out tests' env "AYW_CHECK_RUNS=$all" bash "$ok" "$sha"
  printf 'left-out: 0 of %s passed, of 999999999\n' "$n" > "$said"
  want 1 'no record' 'merge: a run of another commit' env "AYW_CHECK_RUNS=$all" bash "$ok" "$sha"
  printf 'left-out: 0 of %s passed, of 012345678\n' "$((n - 1))" > "$said"
  want 1 'no record' 'merge: a run of fewer tests than are left out' env "AYW_CHECK_RUNS=$all" bash "$ok" "$sha"
  printf 'left-out: 0 of %s passed, of 012345678\n' "$n" > "$said"
  want 0 "left-out: 0 of $n passed" 'merge: the run is shown to whoever merges' env "AYW_CHECK_RUNS=$all" bash "$ok" "$sha"
  # 65,547 bytes of what the pull request says. A here-string of that length hangs for ever in Git Bash on
  # Windows, so this can be red only there. The output goes to a file, since what hangs keeps a pipe open.
  local end="left-out: 0 of $n passed, of 012345678"
  { head -c "$((65545 - ${#end}))" /dev/zero | tr '\0' a; printf '\n%s\n' "$end"; } > "$said"
  want 0 "none failed" 'merge: a pull request that says 65,547 bytes' \
    bash -c 'rc=0; env "AYW_CHECK_RUNS=$1" timeout -k 5 60 bash "$2" "$3" > "$4" 2>&1 || rc=$?; cat "$4"; exit "$rc"' \
    - "$all" "$ok" "$sha" "$work/long.out"

  # The list of jobs is main's as much as the commit's: here main has a job that the commit dropped.
  printf 'docs/LIMITS.md\n' > "$changed"
  { cat "$here/jobs.txt"; printf 'suite (dropped)\n'; } > "$main"
  want 1 'main asks for suite (dropped)' 'merge: a commit that dropped a job' env "AYW_CHECK_RUNS=$all" bash "$ok" "$sha"
  want 0 'none failed' 'merge: a dropped job that was named' env "AYW_CHECK_RUNS=$all" bash "$ok" "$sha" --dropped 'suite (dropped)'
  want 1 'main asks for suite (dropped)' 'merge: another name does not lift it' env "AYW_CHECK_RUNS=$all" bash "$ok" "$sha" --dropped 'zig'
  cp "$here/jobs.txt" "$main"
  grep -v '^zig' "$all" > "$some"
  want 1 'missing: zig' 'merge: a name on the command line does not lift a job that the commit still has' \
    env "AYW_CHECK_RUNS=$some" bash "$ok" "$sha" --dropped zig
  printf 'tests/ci/jobs.txt\n.github/workflows/ci.yml\n' > "$changed"
  want 0 'READ THE DIFF of .github/workflows/ci.yml tests/ci/jobs.txt' 'merge: a change of the list or the workflow is said' \
    env "AYW_CHECK_RUNS=$all" bash "$ok" "$sha"
  # A review comment that nobody answered.
  printf 'docs/LIMITS.md\n' > "$changed"
  printf 'tests/rounds/stock.py\t141\treviewer\n' > "$work/threads"
  want 1 'unresolved review thread: tests/rounds/stock.py:141 (reviewer), pull request 7' 'merge: an open review thread' \
    env "AYW_CHECK_RUNS=$all" bash "$ok" "$sha"
  want 1 'tests/rounds/stock.py:141' 'merge: the look after the merge finds it' bash "$ok" --after 7
  : > "$work/threads"
  want 0 'no unresolved review thread on pull request 7' 'merge: the look after the merge' bash "$ok" --after 7
  want 1 'give the number' 'merge: the look after the merge of nothing' bash "$ok" --after
  : > "$work/gh-fails"
  want 1 'did not answer about the review threads' 'merge: a question that fails is no zero' \
    env "AYW_CHECK_RUNS=$all" bash "$ok" "$sha"
  want 1 'did not answer about the review threads' 'merge: the same after the merge' bash "$ok" --after 7
  rm "$work/gh-fails"
  want 1 'no pull request holds' 'merge: a commit without a pull request' env "AYW_CHECK_RUNS=$all" AYW_PULLS= bash "$ok" "$sha"
  export PATH=$path_before
  merge_online
  unset AYW_CHANGED AYW_RECORD AYW_MAIN_JOBS AYW_PULLS AYW_AFTER_SECONDS AYW_WHOLE
}

site_base() { # a copy of the repository with the page as it is
  at="$work/site-$1"
  cp -a "$here/../.." "$at"
}

# One fault each, so that they can run side by side: a copy of the page and a browser take a minute. Of the tests only the
# files run that the fault is for. That none is left out of the parts is what site_count proves.
site_number() {
  site_base number
  sed -i 's|</main>|<p>It took 987654 ms.</p></main>|' "$at/site/index.html"
  want 1 'no run file holds' 'site: a number that no run holds' bash "$run" only 'tests/numbers\.spec' "$at"
}

site_types() {
  site_base types
  echo 'const planted: number = "x"' >> "$at/site/src/main.ts"
  want 1 'error TS' 'site: a type error' bash "$run" "$at"
}

site_skipped() {
  site_base skipped
  printf "import { test } from '@playwright/test'\ntest.skip('planted', () => {})\n" > "$at/site/tests/planted.test.ts"
  want 1 'was skipped' 'site: a test that is skipped' bash "$run" only 'tests/tokens\.test tests/planted\.test' "$at"
}

site_none() {
  site_base none
  find "$at/site/tests" -name '*.test.ts' -delete
  find "$at/site/tests" -name '*.spec.ts' -delete
  want 1 'there is no test' 'site: an empty list of tests' bash "$run" "$at"
}

# What parts wrote for GitHub, as it hands it on to the last job.
said_in() { jq -Rn '[inputs | capture("^(?<key>[^=]+)=(?<value>.*)")] | from_entries' "$1"; }

site_count() { # what the job says that waits for all parts. It needs no page and no browser
  local at="$work/site-count" list other said='' part n
  list=$(printf planted | sha256sum | cut -c1-64) other=$(printf other | sha256sum | cut -c1-64)
  for part in 'tests-1 1-2' 'tests-2 3-4' 'tests-3 5-6' 'tests-4 7,8' 'tests-5 9' 'tests-6 10'; do
    said+="${part% *}=$list 10 ${part#* }"$'\n'
  done
  said=$(said_in <(printf '%snumber=found\ntypes=found\nskipped=found\nnone=found\n' "$said"))
  whole() { env RESULT="$1" SAID="$(jq --arg list "$list" --arg other "$other" "$2" <<< "$said")" bash "$run" whole; }
  want 0 '10 parts, 10 of 10 tests' 'site: every part said what it did' whole success .
  want 1 "ended with 'failure'" 'site: a part that went red' whole failure .
  want 1 'the part tests-3 did not say' 'site: a part with tests that is missing' whole success 'del(.["tests-3"])'
  want 1 'the part skipped did not say' 'site: a planted fault that is missing' whole success 'del(.skipped)'
  # shellcheck disable=SC2016 # jq reads them
  {
    want 1 '9 of 10 tests ran' 'site: a test that is in no part' whole success '.["tests-1"] = $list + " 10 1"'
    want 1 'ran in tests-5 and in tests-6' 'site: as many tests as there are, but one of them twice' whole success '.["tests-6"] = $list + " 10 9"'
    want 1 'the part tests-6 did not say' 'site: a part that ran no test' whole success '.["tests-6"] = $list + " 10 "'
    want 1 'the part tests-6 did not say' 'site: a part that says it had no test to run' whole success '.["tests-6"] = $list + " 10 none"'
    want 1 'do not agree' 'site: parts of two lists of tests' whole success '.["tests-2"] = $other + " 10 3-4"'
  }
  want 1 'no part called tests-7' 'site: a part that is not in the list' bash "$run" part tests-7
  mkdir -p "$work/no-site/tests/ci"
  cp "$run" "$work/no-site/tests/ci/site.sh"
  want 1 'nothing was tested' 'site: a tree without the folder site' bash "$run" "$work/no-site"
  want 1 'nothing was counted' 'site: the last job in a tree without it' bash "$work/no-site/tests/ci/site.sh" whole

  # Which part has which test files. Only their names count here.
  mkdir -p "$at/site/tests"
  cp "$here"/../../site/tests/*.ts "$at/site/tests/"
  same() { diff <(bash "$run" shares "$at" | cut -d' ' -f2 | sort) <(cd "$at/site" && printf '%s\n' tests/*.spec.ts tests/*.test.ts | sort); }
  want 0 - 'site: each test file is in one part' same
  touch "$at/site/tests/planted.spec.ts"
  want 0 'tests-6 tests/planted.spec.ts' 'site: a new test file has a part without a word about it' bash "$run" shares "$at"

  # The whole way with a Playwright that is played: each file is one test. It takes its words as Playwright does.
  mkdir -p "$at/tests/ci" "$at/bin"
  cp "$run" "$at/tests/ci/site.sh"
  cp "$here/which.py" "$at/tests/ci/"
  touch "$at/site/package-lock.json" "$at/site/tests/folder+.spec.ts" "$at/site/tests/Folder.spec.ts"
  printf '#!/bin/sh\necho v22.0.0\n' > "$at/bin/node"
  cat > "$at/bin/npx" << 'EOF'
#!/usr/bin/env python3
import json, os, pathlib, re, sys, time
words, played = sys.argv[1:], os.environ.get("PLAYED", "")
if "test" not in words:
    sys.exit()
listing, words = "--list" in words, [w for w in words[words.index("test") + 1:] if not w.startswith("-")]
def takes(word, file):
    exact = re.fullmatch("/(.*)/", word)
    return re.search(exact[1] if exact else word, os.path.abspath(file), 0 if exact else re.I)
files = [str(p) for p in sorted(pathlib.Path("tests").glob("*.ts")) if re.search(r"\.(spec|test)\.ts$", p.name)]
files = [f for f in files if not words or any(takes(w, f) for w in words)]
def spec(file, project):
    how = "skipped" if played == "skipped" and project == "chromium" else "passed"
    test = dict(projectName=project, status="skipped" if listing or how == "skipped" else "expected", results=[] if listing else [dict(status=how)])
    return dict(title="planted", file=file, line=1, column=1, tests=[test])
if played == "endless" and not listing:
    print("what is wanted", flush=True)
    time.sleep(300)
specs = [spec(f[6:], "chromium") for f in files if listing or played != "none"]
told = json.dumps(dict(errors=[], suites=[dict(title="", specs=[spec("build.setup.ts", "build"), *specs])]))
if listing:
    print(told)
elif played != "silent":
    pathlib.Path(os.environ["PLAYWRIGHT_JSON_OUTPUT_FILE"]).write_text(told)
EOF
  cp "$at/bin/npx" "$at/bin/npm"
  chmod +x "$at/bin/node" "$at/bin/npx" "$at/bin/npm"
  play() { env -u AYW_ALOUD PATH="$at/bin:$PATH" PLAYED="$1" "${@:2}"; } # play <what goes wrong> <command>...
  each() { # each part of the tests, and then the last job
    : > "$at/said"
    for n in $(seq 6); do play '' env GITHUB_OUTPUT="$at/said" bash "$at/tests/ci/site.sh" part "tests-$n" || return; done
    printf 'number=found\ntypes=found\nskipped=found\nnone=found\n' >> "$at/said"
    env RESULT=success SAID="$(said_in "$at/said")" bash "$at/tests/ci/site.sh" whole
  }
  n=$(find "$at/site/tests" -name '*.spec.ts' -o -name '*.test.ts' | wc -l)
  want 0 "10 parts, $n of $n tests" 'site: names that mean more than one file to Playwright' each
  want 1 'a test was skipped' 'site: a part whose tests were all skipped' play skipped bash "$at/tests/ci/site.sh" part tests-1
  want 1 'a test did not run' 'site: a part that ran none of its tests' play none bash "$at/tests/ci/site.sh" part tests-1
  want 1 'without a word' 'site: tests that end well and do not say what ran' play silent bash "$at/tests/ci/site.sh" part tests-1
  # 124 and not 1: a planted fault that is found ends with 1, and this one is not found.
  want 124 'what is wanted' 'site: tests that say what is wanted, and then never end' play endless env AYW_MOST=5 bash "$at/tests/ci/site.sh" only corner

  rm "$at/site/tests/corner.spec.ts"
  want 1 'names tests/corner.spec.ts, and there is no such file' 'site: a part that names a file that is gone' bash "$run" shares "$at"
  touch "$at/site/tests/corner.spec.ts"
  while read -r part n; do [ "$part" != tests-6 ] || rm "$at/site/$n"; done <<< "$(bash "$run" shares "$at")"
  want 1 'the part tests-6 has no test file' 'site: a part without a file' bash "$run" shares "$at"

  # A step that never ends says so by itself, on the way that is not kept back.
  # shellcheck disable=SC2016 # the inner shell reads them
  aloud() { bash -c 'AYW_ALOUD=8 bash "$0" step "$@" 8>&1 > /dev/null 2>&1' "$run" "$@"; }
  want 124 'planted: NO END after 1 s' 'site: a step that never ends' aloud 1 planted sleep 300
  # Not in how many seconds: a second can end while it runs.
  want 0 ' s, exit 0' 'site: a step that ends' aloud 20 planted true
}

left_group() { # what a run of selftest.sh leaves behind
  fresh left
  # Its first step makes a folder that cannot be emptied, says where, and does not end.
  # shellcheck disable=SC2016 # the dollar signs belong to the planted step
  printf 'made=$(mktemp -d)\ntouch "$made/file"\nchmod a-w "$made"\necho "$$ $made" > "$BEGAN"\nexec sleep 60\n' > "$repo/tests/ci/text.sh"
  left() { # left <signal, or - for none> <run|shell>: who gets it, the run as a whole or the shell in it that does the steps
    local at="$work/left-$1-$2" began="$work/began-$1-$2" whole to step='' made='' found
    mkdir "$at"
    set -m
    env TMPDIR="$at" BEGAN="$began" bash "$repo/tests/ci/selftest.sh" "$([ "$1" = - ] && echo unknown || echo text)" > "$work/said" 2>&1 &
    whole=$!
    set +m
    if [ "$1" != - ]; then
      for _ in $(seq 300); do [ ! -s "$began" ] || break; sleep 0.1; done
      read -r step made < "$began"
      [[ $made = "$at"/* ]] || { echo "TMPDIR was not honoured: $made"; return 1; }
      to=$whole
      [ "$2" = run ] || to=$(pgrep -P "$whole" | head -1)
      kill -s "$1" "$to"
    fi
    for _ in $(seq 150); do kill -0 "$whole" 2> /dev/null || break; sleep 0.1; done
    found=$(find "$at" -mindepth 1 | head -3)
    [ -z "$step" ] || ! kill -0 "$step" 2> /dev/null || found+=" and the step, which still runs"
    kill -KILL -- "-$whole" 2> /dev/null || true # ignored: it is over, as it should be
    [ -z "$found" ] || { echo "left: $found"; return 1; }
    echo 'nothing is left'
  }
  want 0 'nothing is left' 'left: a run that ends by itself' left - run
  want 0 'nothing is left' 'left: a run that is told to end in the middle of a step' left TERM run
  want 0 'nothing is left' 'left: a run that a person stops at the keyboard' left INT run
  want 0 'nothing is left' 'left: a run whose terminal is gone' left HUP run
  want 0 'nothing is left' 'left: a run whose steps are killed' left KILL shell
}

witness_group() { # the parts of the witness, with tests that do nothing
  local at="$work/witness" file n
  mkdir -p "$at/tests/ci" "$at/bin" "$at/tests/rounds/test_archive"
  cp "$here/witness.sh" "$here/which.py" "$here/pytest_told.py" "$at/tests/ci/"
  for file in "$here"/../rounds/test_*.py; do printf 'def test_it():\n    pass\n' > "$at/tests/rounds/${file##*/}"; done
  # The pattern test_[a-d]*.py means this file too when pytest reads it, but not when bash does.
  printf 'def test_it():\n    pass\n' > "$at/tests/rounds/test_archive/test_extra.py"
  for file in pictures second-count k3s-count hundred commit qemu; do
    mkdir "$at/tests/$file"
    printf 'def test_it():\n    pass\n' > "$at/tests/$file/test_in_$file.py"
  done
  # shellcheck disable=SC2016 # the dollar signs belong to the planted program
  printf '#!/bin/sh\n[ "$1" = apt-get ] || exec "$@"\n' > "$at/bin/sudo"
  chmod +x "$at/bin/sudo"
  part() { env PATH="$at/bin:$PATH" GITHUB_OUTPUT="$at/said" bash "$at/tests/ci/witness.sh" part "$1"; }
  whole() { env RESULT="$1" SAID="$(said_in "$at/said" | jq "$2")" bash "$at/tests/ci/witness.sh" whole; }
  each() {
    : > "$at/said"
    for file in $(bash "$at/tests/ci/witness.sh" parts); do part "$file" || return; done
    whole success .
  }
  n=$(find "$at/tests" -name 'test_*.py' | wc -l)
  want 0 "5 parts, $n of $n tests" 'witness: each test is in one part, also one in a folder below' each
  want 1 "ended with 'failure'" 'witness: a part that went red' whole failure .
  want 1 'the part rest did not say' 'witness: a part that is missing' whole success 'del(.rest)'
  want 1 'ran in crash and in plain' 'witness: a part that ran the tests of another one' whole success '.plain = .crash'
  want 1 'no part called some' 'witness: a part that is not in the list' part some

  printf 'import pytest\npytestmark = pytest.mark.skip\ndef test_it():\n    pass\n' > "$at/tests/commit/test_in_commit.py"
  want 1 'a test was skipped: tests/commit/test_in_commit.py::test_it' 'witness: a folder whose tests were all skipped' part rest
  printf 'import pytest\ndef test_it():\n    pass\ndef test_other():\n    pytest.skip()\n' > "$at/tests/rounds/test_row.py"
  want 1 'a test was skipped: tests/rounds/test_row.py::test_other' 'witness: one skipped test among others that passed' part crash
  printf 'def test_it():\n    assert not "planted"\n' > "$at/tests/rounds/test_row.py"
  want 1 'pytest ended with 1' 'witness: a test that fails' part crash
  : > "$at/tests/hundred/test_in_hundred.py"
  want 1 'the tests of rest cannot be listed' 'witness: a folder without a test' part rest
  rm "$at/tests/rounds/test_row.py"
  want 1 'there is no tests/rounds/test_row.py' 'witness: a part that names a file that is gone' part plain
}

suite_crate() { # suite_crate <folder> <package> <text of lib.rs>
  local c="$repo/virtax/$1"
  mkdir -p "$c/src"
  printf '[package]\nname = "%s"\nedition = "2024"\n\n[dependencies]\n' "$2" > "$c/Cargo.toml"
  printf '%s' "$3" > "$c/src/lib.rs"
}

suite_base() { # virtax with three crates: one that runs in halves, one with a test for root, one in no known place
  fresh "$1"
  export CARGO_TARGET_DIR="$work/target-suite"
  local v="$repo/virtax" four='' n
  mkdir -p "$v"
  cp "$here/../../virtax/rust-toolchain.toml" "$v/"
  printf '[workspace]\nresolver = "3"\nmembers = ["worker/storage", "worker/network", "newplace"]\n' > "$v/Cargo.toml"
  for n in a b c d; do four+="#[test]"$'\n'"fn $n() {}"$'\n'; done
  suite_crate worker/storage virtax-storage "$four"
  suite_crate worker/network virtax-network $'#[test]\nfn plain() {}\n#[test]\n#[ignore = "needs CAP_BPF: ./check runs it with sudo"]\nfn rooted() {}\n'
  suite_crate newplace planted-new $'#[test]\nfn works() {}\n'
  (cd "$v" && cargo generate-lockfile --offline -q)
  git -C "$repo" add virtax
  git -C "$repo" commit -qm 'Import'
  # shellcheck disable=SC2016 # the backticks are part of the page
  printf 'Import commit: `%s`\n' "$(git -C "$repo" rev-parse HEAD)" > "$repo/docs/VIRTAX-IMPORT.md"
  (cd "$repo" && "$python" tests/ci/ignored.py > tests/ci/virtax-ignored.txt)
  : > "$repo/tests/ci/virtax-no-tests.txt"
  : > "$repo/tests/ci/virtax-skips.txt"
  : > "$repo/tests/ci/left-out.txt"
  echo 0 > "$repo/tests/ci/left-out-count.txt"
  : > "$repo/tests/ci/alone.txt"
  : > "$repo/tests/ci/alone-root.txt"
  : > "$repo/tests/ci/as-root.txt"
  : > "$repo/tests/ci/flushed.txt"
}

workflow_group() {
  python=$(command -v python3 || command -v python)
  wf() { # wf <name>: the real workflow and list in a place of their own
    repo="$work/$1"
    mkdir -p "$repo/.github/workflows" "$repo/tests/ci"
    cp "$here/../../.github/workflows/ci.yml" "$here/../../.github/workflows/secrets.yml" "$repo/.github/workflows/"
    cp "$here/jobs.txt" "$here/workflow.py" "$repo/tests/ci/"
  }
  check() { (cd "$repo" && "$python" tests/ci/workflow.py); }

  wf clean
  want 0 'all in tests/ci/jobs.txt' 'workflow: as it is' check
  printf '\n  integration:\n    runs-on: ubuntu-24.04\n' >> "$repo/.github/workflows/ci.yml"
  want 1 'does not name the job integration' 'workflow: a new job that the list does not have' check
  wf part
  sed -i 's/part: \[/part: [newpart, /' "$repo/.github/workflows/ci.yml"
  want 1 'does not name the job suite (newpart)' 'workflow: a new part that the list does not have' check
  wf gone
  printf 'suite (no-such)\n' >> "$repo/tests/ci/jobs.txt"
  want 1 'which is no job' 'workflow: a name in the list that is no job' check
  wf head
  # shellcheck disable=SC2016 # the dollar sign belongs to the planted workflow
  sed -i '/^  rust:/,/^  suite:/ s/persist-credentials: false/&\n          ref: ${{ env.COMMIT }}/' "$repo/.github/workflows/ci.yml"
  want 1 'job rust takes the tip' 'workflow: a build job that leaves main out' check
  wf facts
  sed -i 's|^      - run: bash tests/ci/history.sh$|&\n      - run: jq -r .planted.commit results/facts.json|' "$repo/.github/workflows/ci.yml"
  want 1 'job history reads facts.json of the tip' 'workflow: a check of the facts that leaves main out' check
  wf other
  printf 'on:\n  pull_request:\n' > "$repo/.github/workflows/more.yml"
  want 1 'runs on every pull request' 'workflow: a second workflow that the list cannot cover' check
  wf beside
  printf 'on:\n  push:\n    branches: ['"'"'try/**'"'"']\n  schedule:\n    - cron: x\n' > "$repo/.github/workflows/try.yml"
  printf 'on:\n  pull_request:\n    paths: [a]\n  push:\n    branches: [main]\n    paths: [a]\n' > "$repo/.github/workflows/models.yml"
  want 0 'beside ci.yml: models.yml, secrets.yml, try.yml' 'workflow: one that no merge waits for, and one for its own paths' check
  wf main-push
  printf 'on:\n  push:\n    branches: [main]\n' > "$repo/.github/workflows/more.yml"
  want 1 'runs on every push to main' 'workflow: a second workflow on main' check
  wf every-push
  printf "on:\n  push:\n    branches: ['**']\n" > "$repo/.github/workflows/more.yml"
  want 1 'runs on every push to main' 'workflow: a second workflow on every branch, main too' check
  # The search for keys stands in two files.
  wf no-secrets
  rm "$repo/.github/workflows/secrets.yml"
  want 1 'secrets.yml is gone' 'workflow: no search for keys on a push to a branch' check
  wf some-branches
  sed -i "s/^    branches: .*/    branches: ['wip\/**']/" "$repo/.github/workflows/secrets.yml"
  want 1 'secrets.yml begins otherwise' 'workflow: a search for keys on some branches only' check
  wf some-files
  sed -i "s|^    branches: .*|&\n    paths: ['docs/**']|" "$repo/.github/workflows/secrets.yml"
  want 1 'secrets.yml begins otherwise' 'workflow: a search for keys only when some files change' check
  wf no-day
  sed -i '/^  schedule:/,/cron/d' "$repo/.github/workflows/secrets.yml"
  want 1 'secrets.yml begins otherwise' 'workflow: no search for keys on each day' check
  wf cancelled
  sed -i 's/^  cancel-in-progress: false/  cancel-in-progress: true/' "$repo/.github/workflows/secrets.yml"
  want 1 'secrets.yml begins otherwise' 'workflow: a push that ends the search of the one before it' check
  wf main-cancelled
  # shellcheck disable=SC2016 # the dollar signs belong to the workflow
  sed -i 's/^  group: ci-.*/  group: ci-${{ github.sha }}/' "$repo/.github/workflows/ci.yml"
  want 1 'ci.yml begins otherwise' 'workflow: a run of another branch that ends the one of main' check
  wf of-main
  # shellcheck disable=SC2016 # the dollar signs belong to the workflow
  sed -i 's/ref: ${{ env.COMMIT }}/ref: main/' "$repo/.github/workflows/ci.yml" "$repo/.github/workflows/secrets.yml"
  want 1 'secrets-part does not read the commit of its run' 'workflow: a search that reads main in place of the branch' check
  wf sometimes
  sed -i 's/^    needs: \[secrets-tips\]$/&\n    if: github.actor != '"'x'"'/' "$repo/.github/workflows/ci.yml" "$repo/.github/workflows/secrets.yml"
  want 1 'secrets-part has a condition' 'workflow: a search that does not always run' check
  wf in-spite
  sed -i 's/^    needs: \[secrets-tips\]$/&\n    continue-on-error: true/' "$repo/.github/workflows/ci.yml" "$repo/.github/workflows/secrets.yml"
  want 1 'secrets-part has a condition' 'workflow: a search that may fail' check
  wf other-search
  sed -i 's/secrets.sh part/secrets.sh parts/' "$repo/.github/workflows/secrets.yml"
  want 1 'secrets-part in secrets.yml is not the one of ci.yml' 'workflow: a search for keys that is not the one of main' check
}

green_group() {
  python=$(command -v python3 || command -v python)
  gr() { # gr <name> [line of a run step...]: the real workflows and list, with one more step
    repo="$work/$1"
    shift
    mkdir -p "$repo/.github/workflows" "$repo/tests/ci"
    cp "$here/../../.github/workflows/"*.yml "$repo/.github/workflows/"
    cp "$here/green.py" "$here/green-allowed.txt" "$repo/tests/ci/"
    [ $# -gt 0 ] || return 0
    printf '  planted:\n    runs-on: ubuntu-24.04\n    steps:\n      - run: |\n' >> "$repo/.github/workflows/ci.yml"
    printf '          %s\n' "$@" >> "$repo/.github/workflows/ci.yml"
  }
  check() { (cd "$repo" && "$python" tests/ci/green.py); }

  gr clean
  want 0 'allowed lines' 'green: the workflows as they are' check
  gr or-true './check || true'
  want 1 'a failure becomes a success' 'green: || true' check
  gr or-echo './check || echo "it did not work"'
  want 1 'a failure becomes a success' 'green: || echo' check
  # shellcheck disable=SC2016 # the dollar sign belongs to the planted step
  gr codes 'case $code in 0 | 2 | 3) ;; *) exit 1 ;; esac'
  want 1 'several exit codes' 'green: a case that lets several codes pass' check
  gr errexit 'set +e' './check'
  want 1 'no longer end the step' 'green: set +e' check
  gr zero './check; exit 0'
  want 1 'whatever came before' 'green: exit 0 at the end' check
  gr pipe './check 2>&1 | tee log'
  want 1 'before the pipe is lost' 'green: a pipe without pipefail' check
  gr pipefail 'set -o pipefail' './check 2>&1 | tee log'
  want 0 - 'green: the same pipe with pipefail' check
  gr job-shell
  printf '  planted:\n    defaults:\n      run:\n        shell: bash\n    steps:\n      - run: ./check | tee log\n' >> "$repo/.github/workflows/ci.yml"
  want 0 - 'green: a job whose steps all run in bash has pipefail' check
  printf '  second:\n    steps:\n      - run: ./other | tee log\n' >> "$repo/.github/workflows/ci.yml"
  want 1 './other | tee log' 'green: and that holds for that job alone' check
  gr step-shell
  printf '  planted:\n    defaults:\n      run:\n        shell: bash\n    steps:\n      - shell: sh\n        run: ./check | tee log\n' >> "$repo/.github/workflows/ci.yml"
  want 1 'before the pipe is lost' "green: a step's own shell wins over the job's" check
  gr quoted 'echo "a || true | b"'
  want 0 - 'green: words in quotes are words' check
  # shellcheck disable=SC2016 # the dollar sign belongs to the planted step
  gr matched '[[ $n =~ ^(1|2)$ ]]'
  want 0 - 'green: a | in a pattern is no pipe' check
  gr goes-on
  printf '  planted:\n    continue-on-error: true\n    runs-on: ubuntu-24.04\n' >> "$repo/.github/workflows/ci.yml"
  want 1 'counts as passed' 'green: continue-on-error' check
  gr other
  printf 'on:\n  schedule:\njobs:\n  x:\n    steps:\n      - run: ./try || true\n' > "$repo/.github/workflows/try.yml"
  want 1 'try.yml:6' 'green: every workflow is read' check
  gr stale
  printf 'ci.yml\tno such line\tthis allows nothing at all\n' >> "$repo/tests/ci/green-allowed.txt"
  want 1 'allows nothing' 'green: an allowed line that is gone' check
  gr short
  printf 'ci.yml\tgcc\tfine\n' >> "$repo/tests/ci/green-allowed.txt"
  want 1 'three words or more' 'green: a line allowed without a reason' check
}

upstream_group() {
  up() { # up <name>: virtax with three files, its release v0.1.0, and ours with that imported
    theirs="$work/$1-theirs"
    git init -q -b main "$theirs"
    git -C "$theirs" config user.name T
    git -C "$theirs" config user.email 1+t@users.noreply.github.com
    printf 'one\ntwo\nthree\n' > "$theirs/a.txt"
    printf 'b\n' > "$theirs/b.txt"
    git -C "$theirs" add -A
    git -C "$theirs" commit -qm 'Release'
    git -C "$theirs" tag v0.1.0
    fresh "$1"
    mkdir -p "$repo/virtax"
    cp "$theirs/a.txt" "$theirs/b.txt" "$repo/virtax/"
    git -C "$repo" add virtax
    git -C "$repo" commit -qm 'Import'
    # shellcheck disable=SC2016 # the backticks are part of the page
    printf 'Import commit: `%s`\n' "$(git -C "$repo" rev-parse HEAD)" > "$repo/docs/VIRTAX-IMPORT.md"
  }
  ours() { git -C "$repo" add -A virtax && git -C "$repo" commit -qm 'Ours'; }
  release() { git -C "$theirs" add -A && git -C "$theirs" commit -qm 'Next' && git -C "$theirs" tag "$1"; }
  run() { AYW_UPSTREAM="$theirs" bash "$repo/tests/ci/upstream.sh" "$repo"; }

  up none
  want 0 'changed no file of virtax' 'upstream: nothing of ours' run
  up fits
  sed -i 's/one/ONE/' "$repo/virtax/a.txt"
  ours
  printf 'more\n' >> "$theirs/b.txt"
  release v0.1.1
  want 0 '0 do not fit v0.1.1' 'upstream: a change that goes on by itself' run
  up clash
  sed -i 's/two/TWO/' "$repo/virtax/a.txt"
  ours
  sed -i 's/two/2/' "$theirs/a.txt"
  release v0.1.10
  git -C "$theirs" tag v0.1.9 v0.1.0
  want 1 'virtax/a.txt: 1 places do not fit' 'upstream: a change that does not, in the newest by number' run
  up gone
  printf 'ours\n' >> "$repo/virtax/b.txt"
  ours
  rm "$theirs/b.txt"
  release v0.2.0
  want 1 'no longer has this file' 'upstream: a file that they removed' run
  up same-name
  printf 'ours\n' > "$repo/virtax/c.txt"
  ours
  printf 'theirs\n' > "$theirs/c.txt"
  release v0.2.0
  want 1 'a file of its own by this name' 'upstream: a new file of ours that they have too' run
  up nowhere
  theirs="$work/no-such-place"
  want 1 'cannot read the releases' 'upstream: a repository that cannot be read' bash -c 'AYW_UPSTREAM="$1" bash "$2/tests/ci/upstream.sh" "$2"; [ $? = 2 ] && exit 1' - "$theirs" "$repo"
}

faults_group() {
  python=$(command -v python3 || command -v python)
  table() { "$python" "$here/faults.py" 'a test' < "$work/$1"; }
  printf '%s\n' 'ok   text: a long dash' 'ok   text: a clean tree (control)' 'text: 2 of 2 checks of the check ran, 0 wrong' > "$work/good"
  want 0 '1 planted faults and 1 controls' 'faults: a fault and a control' table good
  printf 'job\tstep\t2026-01-01T00:00:00Z %s\n' 'ok   green: || true' 'green: 1 of 1 checks of the check ran, 0 wrong' > "$work/log"
  want 0 '| green | \|\| true | planted fault | yes |' 'faults: a line of a log, with the sign of a table in it' table log
  printf '%s\n' 'FAIL text: a long dash: exit 0' 'text: 1 of 1 checks of the check ran, 1 wrong' > "$work/missed"
  want 1 '| text | a long dash | planted fault | NO |' 'faults: a fault that was not caught' table missed
  printf '%s\n' 'ok   text: a long dash' 'text: 1 of 2 checks of the check ran, 0 wrong' > "$work/short"
  want 1 '1 of 2 checks ran' 'faults: a group that stopped early' table short
  : > "$work/nothing"
  want 1 'no output of a self-test' 'faults: nothing to count' table nothing
}

chance_group() {
  python=$(command -v python3 || command -v python)
  repo="$work/repo"
  mkdir -p "$repo/tests/ci"
  cp "$here/chance.py" "$repo/tests/ci/"
  printf 'p\t-\tm::one\tuser\np\t-\tm::two\tuser\np\t-\tm::three\tuser\n' > "$repo/tests/ci/chance.txt"
  chance() { "$python" "$repo/tests/ci/chance.py" "$@"; }
  res() { # res <folder> <ours passed of ten, unchanged passed of ten>..., one pair per test
    local dir="$work/$1" t=0 name side n i
    mkdir -p "$dir"
    shift
    for name in one two three; do
      t=$((t + 1))
      for side in ours unchanged; do
        n=$1
        shift
        for i in $(seq 1 10); do
          printf 'p\tm::%s\t%s\t%s\n' "$name" "$side" "$([ "$i" -le "$n" ] && echo passed || echo failed)"
        done >> "$dir/$t.tsv"
      done
    done
  }

  res same 8 8 7 7 9 9
  want 0 '| all of them | 24 of 30 | 24 of 30 |' 'chance: as often as unchanged' chance judge "$work/same"
  res one 1 8 7 7 9 9
  want 1 'p one: ours passed 1 of 10, unchanged virtax 8 of 10' 'chance: one test far worse' chance judge "$work/one"
  res little 6 8 6 7 8 9
  want 0 '| p one | 8 of 10 | 6 of 10 |' 'chance: a little worse is chance' chance judge "$work/little"
  res sum 4 8 4 8 5 9
  want 1 'all tests together: ours passed 13 of 30, unchanged virtax 25 of 30' 'chance: each a little, all of them far worse' \
    chance judge "$work/sum"
  res short 8 8 7 7 9 9
  sed -i '1d' "$work/short/2.tsv"
  want 1 'p two: ran 9 times on ours' 'chance: a run that is missing is no pass' chance judge "$work/short"
  mkdir "$work/none"
  want 1 'p one: ran 0 times' 'chance: nothing ran' chance judge "$work/none"

  # A planted "cargo": the test passes in the tree that holds the file "good".
  mkdir -p "$work/bin" "$work/good-tree" "$work/bad-tree"
  : > "$work/good-tree/good"
  cat > "$work/bin/cargo" <<'CARGO'
#!/bin/sh
for a; do [ "$a" != --no-run ] || exit 0; t=$a; done
if [ -e good ]; then echo "test $t ... ok"; else echo "test $t ... FAILED"; exit 101; fi
CARGO
  chmod +x "$work/bin/cargo"
  want 0 'ours run 10: failed' 'chance: both trees run in turns' \
    env "PATH=$work/bin:$PATH" "$python" "$repo/tests/ci/chance.py" run 0 "$work/bad-tree" "$work/good-tree" "$work/run.tsv"
  # A test that needs root is one that virtax leaves out of a plain run ("ignored").
  cat > "$work/bin/cargo" <<'CARGO'
#!/bin/sh
asked=no
for a; do [ "$a" != --no-run ] || exit 0; [ "$a" != --include-ignored ] || asked=yes; t=$a; done
if [ $asked = yes ]; then echo "test $t ... ok"; else echo "test $t ... ignored, needs root"; fi
CARGO
  printf 'p\t-\tm::root\troot\n' > "$repo/tests/ci/chance.txt"
  want 0 'ours run 10: passed' 'chance: a test that needs root is run although it is marked as ignored' \
    env "PATH=$work/bin:$PATH" AYW_TIMES=10 "$python" "$repo/tests/ci/chance.py" run 0 "$work/bad-tree" "$work/good-tree" "$work/root.tsv"
  want 0 - 'chance: ten lines for each tree' bash -c \
    '[ "$(grep -c "ours	failed" "$1")" = 10 ] && [ "$(grep -c "unchanged	passed" "$1")" = 10 ]' - "$work/run.tsv"
}

controls_group() {
  local of="$here/../../results/crash-controls-1" at
  controls_base() { # the judge of cpu.sh and the controls that it has to refuse
    fresh "$1"
    at="$repo/results/crash-controls-1"
    mkdir -p "$at" "$repo/tests/rounds/cpu"
    cp "$here/../rounds/cpu/count.py" "$repo/tests/rounds/cpu/"
    cp -R "$of"/CONTROL-* "$at/"
  }

  controls_base clean
  want 0 'controls: 3 judged' 'controls: the kept ones are wrong for their own reasons' bash "$here/controls.sh" "$repo"

  controls_base fewer
  rm -r "$at/CONTROL-clock-1"
  want 1 'only 2 were judged' 'controls: one of them is gone' bash "$here/controls.sh" "$repo"

  # A round whose timers went on and that is wrong for another reason, as if a timer had been taken away in it.
  controls_base another
  rm -r "$at/CONTROL-timer-1"
  cp -R "$of/2-busy-1" "$at/CONTROL-timer-1"
  sed -i 's/"kind":"[^"]*"/"kind":"CONTROL-timer"/' "$at/CONTROL-timer-1/round.json"
  printf '\nround: planted by this test: Timer\n' >> "$at/CONTROL-timer-1/console.txt"
  want 1 'CONTROL-timer: 1 rounds, 0 as it has to be' 'controls: one that is wrong, and not for its own reason' \
    bash "$here/controls.sh" "$repo"

  controls_base blind
  : > "$repo/tests/rounds/cpu/count.py"
  want 1 'only 0 were judged' 'controls: a judge that judges nothing and ends with 0' bash "$here/controls.sh" "$repo"
}

keys_group() {
  local key="$work/key" body=QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVowMTIzNDU2
  # A planted key, made here: its marks are put together so that no scanner takes this file for one.
  printf '%s\n' "-----BEGIN OPENSSH PRIVATE ""KEY-----" b3BlbnNzaC1rZXktdjEAAAAABG5vbmU "$body" abc== \
    "-----END OPENSSH PRIVATE ""KEY-----" > "$key"
  : > "$work/short-key"
  run() { bash "$here/keys.sh" "$key" "$work/$1"; }
  code() { # code <key file> <folder>: prints what it ended with in front of what it said
    local rc=0 said
    said=$(bash "$here/keys.sh" "$1" "$2") || rc=$?
    echo "$rc: $said"
    return 1
  }
  mkdir -p "$work/clean/sub" "$work/text" "$work/packed" "$work/empty"
  printf 'b3BlbnNzaC1rZXktdjEAAAAABG5vbmU\nabc==\n' > "$work/clean/console.txt"
  printf 'nothing\n' > "$work/clean/sub/journal"
  want 0 'files: 2, links: 0' 'keys: marks and short ends of a key are not the key' run clean
  printf 'x %s y\n' "$body" > "$work/text/console-1.txt"
  want 1 'console-1.txt' 'keys: a line of the key in a log' run text
  printf '\0\0%s\0' "$body" | gzip > "$work/packed/journal.gz"
  want 1 'journal.gz' 'keys: a line of the key in a compressed file' run packed
  mkdir "$work/deeper" "$work/closed"
  tar -C "$work" -cJf "$work/deeper/raw.tar.xz" packed
  want 1 'in raw.tar.xz' 'keys: a line of the key in a packed folder with a packed file' run deeper
  printf 'PK\3\4 and more\n' > "$work/closed/one.zip"
  want 1 '2: key files: 1' 'keys: a file that cannot be opened is not a clean one' code "$key" "$work/closed"
  want 1 '2: key files: 1' 'keys: an empty folder is not a clean one' code "$key" "$work/empty"
  want 1 'NOT SEARCHED: each key file has to have a line' 'keys: a key file that holds nothing' code "$work/short-key" "$work/clean"
}

trees_group() {
  local import repair other
  # virtax as imported (v1), then the next release imported on top (v2), then ours.
  mk() { # mk <name>: sets repo, import
    fresh "$1"
    mkdir -p "$repo/virtax/tests" "$work/$1-tmp"
    printf 'one\n' > "$repo/virtax/a.rs"
    printf 'old\n' > "$repo/virtax/tests/bench.rs"
    git -C "$repo" add virtax
    git -C "$repo" commit -qm 'Import'
    import=$(git -C "$repo" rev-parse HEAD)
    # shellcheck disable=SC2016 # the backticks are part of the page
    printf 'Import commit: `%s`\n' "$import" > "$repo/docs/VIRTAX-IMPORT.md"
    printf 'ours\n' > "$repo/virtax/a.rs"
    git -C "$repo" add virtax docs
    git -C "$repo" commit -qm 'Ours'
  }
  trees() { (cd "$repo" && AYW_TREES_ONLY=1 RUNNER_TEMP="$work/$1-tmp" AYW_OURS="${2:-}" bash tests/ci/chance.sh 0); }
  has() { grep -qx -- "$2" "$work/$1-tmp/$3"; }

  mk plain
  want 0 "unchanged virtax is ${import:0:7}" 'trees: unchanged is the import that ours names' trees plain
  want 0 - 'trees: ours is ours' has plain ours ours/virtax/a.rs
  want 0 - 'trees: unchanged is theirs' has plain one unchanged/virtax/a.rs

  # The import line is read from the commit that is compared, not from the tree the script stands in.
  mk next
  git -C "$repo" checkout -qb next "$import"
  printf 'two\n' > "$repo/virtax/a.rs"
  git -C "$repo" commit -qam 'Import the next release'
  other=$(git -C "$repo" rev-parse HEAD)
  # shellcheck disable=SC2016 # the backticks are part of the page
  printf 'Import commit: `%s`\n' "$other" > "$repo/docs/VIRTAX-IMPORT.md"
  git -C "$repo" add docs
  git -C "$repo" commit -qm 'Name it'
  git -C "$repo" checkout -q main
  want 0 "unchanged virtax is ${other:0:7}" 'trees: a branch on a newer release is held against that release' trees next next

  mk repaired
  printf 'new\n' > "$repo/virtax/tests/bench.rs"
  git -C "$repo" commit -qam 'Repair a test'
  repair=$(git -C "$repo" rev-parse HEAD)
  printf '%s\n' "$repair" >> "$repo/tests/ci/chance-repairs.txt"
  want 0 "same repair in both: ${repair:0:7}" 'trees: a repair of a test that ours has' trees repaired
  want 0 - 'trees: and unchanged has it too' has repaired new unchanged/virtax/tests/bench.rs

  mk without
  git -C "$repo" checkout -qb side
  printf 'new\n' > "$repo/virtax/tests/bench.rs"
  git -C "$repo" commit -qam 'Repair a test'
  git -C "$repo" rev-parse HEAD > "$work/side"
  git -C "$repo" checkout -q main
  cat "$work/side" >> "$repo/tests/ci/chance-repairs.txt"
  want 0 - 'trees: a repair that ours lacks is in neither' \
    bash -c 'cd "$1" && AYW_TREES_ONLY=1 RUNNER_TEMP="$2" bash tests/ci/chance.sh 0 && grep -qx old "$2/unchanged/virtax/tests/bench.rs"' - "$repo" "$work/without-tmp"

  # A repair beside a line of ours: unchanged virtax lacks that line, so the diff does not go on as it is.
  beside() { # beside <name>: sets repo, import, repair
    mk "$1"
    printf 'mine\nold\n' > "$repo/virtax/tests/bench.rs"
    git -C "$repo" commit -qam 'A line of ours in the bench'
    printf 'mine\nnew\n' > "$repo/virtax/tests/bench.rs"
    git -C "$repo" commit -qam 'Repair a test'
    repair=$(git -C "$repo" rev-parse HEAD)
    printf '%s\n' "$repair" >> "$repo/tests/ci/chance-repairs.txt"
    fitted="$repo/tests/ci/chance-repairs/${import:0:9}/${repair:0:9}.diff"
    mkdir -p "${fitted%/*}"
    printf '%s\n' 'diff --git a/virtax/tests/bench.rs b/virtax/tests/bench.rs' '--- a/virtax/tests/bench.rs' \
      '+++ b/virtax/tests/bench.rs' '@@ -1 +1 @@' '-old' '+new' > "$work/$1.diff"
  }
  beside unfitted
  want 1 'does not go onto unchanged virtax' 'trees: a repair that does not go on stops the comparison' \
    bash -c 'cd "$1" && AYW_TREES_ONLY=1 RUNNER_TEMP="$2" bash tests/ci/chance.sh 0; [ $? = 2 ] && exit 1' - "$repo" "$work/unfitted-tmp"
  beside fitted
  cp "$work/fitted.diff" "$fitted"
  want 0 "fitted to ${import:0:7}: ${repair:0:7}" 'trees: a fitted copy of it is put on instead' trees fitted
  want 0 - 'trees: and unchanged has the repair' has fitted new unchanged/virtax/tests/bench.rs
  beside more
  { cat "$work/more.diff"; printf '+one more\n'; } | sed 's/^@@ -1 +1 @@$/@@ -1 +1,2 @@/' > "$fitted"
  want 1 'changes other lines than the repair' 'trees: a fitted copy may not change more than the repair' trees more

  mk code
  printf 'patched\n' > "$repo/virtax/a.rs"
  git -C "$repo" commit -qam 'Not a repair of a test'
  git -C "$repo" rev-parse HEAD >> "$repo/tests/ci/chance-repairs.txt"
  want 1 'changes more than tests' 'trees: a change of the program is no repair of a test' trees code

  mk gone
  want 1 'there is no branch or commit nowhere' 'trees: a branch that is not there' \
    bash -c 'cd "$1" && AYW_TREES_ONLY=1 RUNNER_TEMP="$2" AYW_OURS=nowhere bash tests/ci/chance.sh 0; [ $? = 2 ] && exit 1' - "$repo" "$work/gone-tmp"
}

on_main() { # on_main <name>: main holds our changes to three crates; planted-new depends on virtax-storage,
  # and virtax-network reads a file of docs/. Sets repo and main.
  suite_base "$1"
  local v="$repo/virtax" f
  printf 'virtax-storage = { path = "../worker/storage" }\n' >> "$v/newplace/Cargo.toml"
  for f in worker/storage newplace; do printf '// ours\n' >> "$v/$f/src/lib.rs"; done
  printf 'const NOTE: &str = include_str!("../../../../docs/note.txt");\n#[test]\nfn reads() { assert!(!NOTE.is_empty()); }\n' \
    >> "$v/worker/network/src/lib.rs"
  printf 'a note\n' > "$repo/docs/note.txt"
  (cd "$v" && cargo generate-lockfile --offline -q)
  git -C "$repo" add -A
  git -C "$repo" commit -qm 'Main'
  main=$(git -C "$repo" rev-parse HEAD)
  printf 'completed success\n' > "$work/answer"
  rm -f "$work/asked" "$work/gh-down"
}

branch_group() { # runs inside suite_group
  local main
  mkdir -p "$work/bin-suite"
  cat > "$work/bin-suite/gh" <<GH
#!/bin/sh
echo "\$*" >> "$work/asked"
[ ! -e "$work/gh-down" ] || { echo 'HTTP 502' >&2; exit 1; }
cat "$work/answer"
GH
  chmod +x "$work/bin-suite/gh"
  part_run() { # part_run <part>
    env "PATH=$work/bin-suite:$PATH" "AYW_BASE=$main" GITHUB_REPOSITORY=o/r bash "$suite" part "$1" "$repo"
  }
  again() { git -C "$repo" checkout -q -- . && git -C "$repo" clean -qfd && printf 'completed success\n' > "$work/answer"; }

  on_main branch
  want 0 "suite rest-3: not touched, green on main ${main:0:9}" 'branch: a part that nothing changed is not run again' \
    part_run rest-3
  want 0 - 'branch: and it asked about that part on that commit' \
    grep -q -- "repos/o/r/commits/$main/check-runs -f check_name=suite (rest-3) " "$work/asked"
  printf '// branch\n' >> "$repo/virtax/worker/storage/src/lib.rs"
  want 0 'runs, because: planted-new is touched' 'branch: a crate that is touched only through its dependency runs' \
    part_run rest-3
  want 0 'not touched, green on main' 'branch: and a crate beside it does not' part_run net
  again
  printf '# changed\n' >> "$repo/tests/ci/run-one.sh"
  want 0 'runs, because: tests/ci/run-one.sh changed' 'branch: a changed script of the tests, so every part runs' part_run net
  again
  mkdir -p "$repo/.github/workflows"
  printf 'on: push\n' > "$repo/.github/workflows/ci.yml"
  want 0 'runs, because: .github/workflows/ci.yml changed' 'branch: a changed workflow, so every part runs' part_run net
  again
  printf 'x\n' > "$repo/virtax/loose.txt"
  want 0 'belongs to no crate' 'branch: a file of virtax that no crate holds, so every part runs' part_run net
  again
  printf 'another note\n' > "$repo/docs/note.txt"
  want 0 'runs, because: virtax-network is touched' 'branch: a file that a crate reads from outside virtax' part_run net
  want 0 'not touched, green on main' 'branch: which touches no other crate' part_run rest-3
  again
  printf 'words\n' > "$repo/docs/other.md"
  want 0 'not touched, green on main' 'branch: a page that no crate reads touches none' part_run net
  printf 'completed failure\n' > "$work/answer"
  want 0 'runs, because: not touched, but not green on main' 'branch: a part that is red on main runs' part_run net
  printf 'completed success\ncompleted failure\n' > "$work/answer"
  want 0 'but not green on main' 'branch: one red run among green ones is red' part_run net
  printf 'in_progress none\n' > "$work/answer"
  want 0 'but not green on main' 'branch: a part still running on main runs' part_run net
  : > "$work/answer"
  want 0 'no run of it there' 'branch: a part that never ran on main runs' part_run net
  : > "$work/gh-down"
  want 0 'GitHub did not answer' 'branch: a question that fails is no green' part_run net
  again
  rm -f "$work/asked" "$work/gh-down"
  want 0 '1 changed crates' 'branch: a run of everything ignores the base' env AYW_SUITE_ALL=1 "AYW_BASE=$main" \
    "PATH=$work/bin-suite:$PATH" bash "$suite" part net "$repo"
  want 0 - 'branch: and asks nothing' bash -c '[ ! -e "$1" ]' - "$work/asked"
  want 1 'HEAD is no merge' 'branch: HEAD^1 where no merge is checked out' \
    env 'AYW_BASE=HEAD^1' GITHUB_REPOSITORY=o/r bash "$suite" part net "$repo"
}

suite_group() {
  python=$(command -v python3 || command -v python)
  local suite="$here/suite.sh" root=(env AYW_ROOT_TESTS=1 AYW_SUDO=env)
  export AYW_PREPARE='' AYW_SUITE_ALL=''

  suite_base clean
  want 0 '0 changed crates' 'suite: nothing changed' bash "$suite" part storage-1 "$repo"
  want 0 - 'suite: the list of ignored tests holds' bash -c 'cd "$1" && "$2" tests/ci/ignored.py check' - "$repo" "$python"

  suite_base half
  sed -i 's/^fn b() {}/fn b() { panic!("planted"); }/' "$repo/virtax/worker/storage/src/lib.rs"
  want 1 'planted' 'suite: a failing test is in one half' bash "$suite" part storage-2 "$repo"
  want 0 '2 of 4 tests' 'suite: and the other half runs its own two' bash "$suite" part storage-1 "$repo"

  suite_base largest
  mkdir -p "$repo/virtax/worker/storage/tests"
  printf '#[test]\nfn a() {}\n#[test]\nfn b() { panic!("planted"); }\n' > "$repo/virtax/worker/storage/tests/engine.rs"
  want 1 'planted' 'suite: a failing test in the large program is in one half of it' \
    bash "$suite" part storage-engine-2 "$repo"
  want 0 ' 0 tests in this part' 'suite: and storage-rest does not run that program' bash "$suite" part storage-rest "$repo"

  suite_base library
  printf '\n[lib]\ncrate-type = ["cdylib", "rlib"]\n' >> "$repo/virtax/newplace/Cargo.toml"
  mkdir -p "$repo/virtax/newplace/tests"
  printf '#[test]\nfn finds() {\n    let at = std::path::PathBuf::from(std::env::var("CARGO_TARGET_DIR").unwrap());\n    assert!(at.join("debug/libplanted_new.so").is_file(), "no library was built");\n}\n' \
    > "$repo/virtax/newplace/tests/loads.rs"
  want 0 'tests of planted-new in this part' 'suite: a library that a test loads is built before' bash "$suite" part rest-3 "$repo"

  suite_base two
  suite_crate second planted-two $'#[test]\nfn broken() { panic!("planted"); }\n'
  sed -i 's/"newplace"]/"newplace", "second"]/' "$repo/virtax/Cargo.toml"
  (cd "$repo/virtax" && cargo generate-lockfile --offline -q)
  printf '#[test]\nfn broken_too() { panic!("planted"); }\n' >> "$repo/virtax/newplace/src/lib.rs"
  want 1 'tests failed in planted-new planted-two' 'suite: a failure does not hide the crates after it' \
    bash "$suite" part rest-3 "$repo"

  suite_base halves
  mkdir -p "$repo/virtax/worker/bin/src"
  printf '[package]\nname = "virtax-worker"\nedition = "2024"\n' > "$repo/virtax/worker/bin/Cargo.toml"
  printf 'fn main() {}\n#[test]\nfn a() {}\n#[test]\nfn as_b() { panic!("planted"); }\n#[test]\n#[ignore = "needs root: ./check runs it with sudo"]\nfn as_root_c() {}\n' \
    > "$repo/virtax/worker/bin/src/main.rs"
  sed -i 's/"newplace"]/"newplace", "worker\/bin"]/' "$repo/virtax/Cargo.toml"
  (cd "$repo/virtax" && cargo generate-lockfile --offline -q)
  (cd "$repo" && "$python" tests/ci/ignored.py > tests/ci/virtax-ignored.txt)
  want 1 'planted' 'suite: a failing test of the worker is in one quarter' bash "$suite" part worker-2 "$repo"
  want 0 '1 tests in this part' 'suite: and another quarter runs its own' bash "$suite" part worker-1 "$repo"
  # Sorted by name, the fourth test is the fourth part's.
  printf '#[test]\nfn z_fourth() { panic!("planted in the fourth"); }\n' >> "$repo/virtax/worker/bin/src/main.rs"
  want 1 'planted in the fourth' "suite: the fourth quarter of the worker's tests is run" bash "$suite" part worker-4 "$repo"
  want 0 '1 tests in this part' 'suite: and the first quarter does not run it' bash "$suite" part worker-1 "$repo"
  head -n -2 "$repo/virtax/worker/bin/src/main.rs" > "$work/main.rs" && cp "$work/main.rs" "$repo/virtax/worker/bin/src/main.rs"
  want 0 '0 listed ignored tests not run' 'suite: the worker tests for root have a part of their own' \
    "${root[@]}" bash "$suite" part worker-root "$repo"
  sed -i 's/fn as_root_c() {}/fn as_root_c() { panic!("planted"); }/' "$repo/virtax/worker/bin/src/main.rs"
  want 1 'planted' 'suite: a failing test of the worker for root' "${root[@]}" bash "$suite" part worker-root "$repo"
  # A test for root that must not run beside the others: it fails unless it was asked for by its own name.
  sed -i 's/fn as_root_c() { panic!("planted"); }/fn as_root_c() {}/' "$repo/virtax/worker/bin/src/main.rs"
  printf '#[test]\n#[ignore = "needs root: ./check runs it with sudo"]\nfn as_root_d() { assert!(std::env::args().any(|a| a == "--exact"), "planted: beside others"); }\n' \
    >> "$repo/virtax/worker/bin/src/main.rs"
  (cd "$repo" && "$python" tests/ci/ignored.py > tests/ci/virtax-ignored.txt)
  printf 'virtax-worker\t--bin virtax-worker\tas_root_d\n' > "$repo/tests/ci/alone-root.txt"
  want 0 'run alone as root: virtax-worker as_root_d: ok' 'suite: a test for root that runs alone' \
    "${root[@]}" bash "$suite" part worker-root "$repo"
  sed -i 's/a == "--exact"/a == "--never"/' "$repo/virtax/worker/bin/src/main.rs"
  want 1 'run alone as root: virtax-worker as_root_d: FAILED' 'suite: and its failure is red' \
    "${root[@]}" bash "$suite" part worker-root "$repo"

  suite_base tmp
  mkdir -p "$repo/virtax/worker/vmm/src"
  printf '[package]\nname = "virtax-vmm"\nedition = "2024"\n' > "$repo/virtax/worker/vmm/Cargo.toml"
  printf '#[test]\nfn temporary_files_are_in_memory() {\n    assert!(std::env::temp_dir().starts_with("/dev/shm"), "planted: {:?}", std::env::temp_dir());\n}\n' \
    > "$repo/virtax/worker/vmm/src/lib.rs"
  sed -i 's/"newplace"]/"newplace", "worker\/vmm"]/' "$repo/virtax/Cargo.toml"
  (cd "$repo/virtax" && cargo generate-lockfile --offline -q)
  want 0 '1 tests in this part' 'suite: virtax-vmm is tested with temporary files in memory' \
    bash "$suite" part vm "$repo"

  suite_base leftout
  out() { printf '%s\t%s\t%s\t1/1\t2026-01-01\there\tplanted\n' "$@" >> "$repo/tests/ci/left-out.txt"; }
  printf '#[test]\nfn unsteady() { panic!("planted"); }\n' >> "$repo/virtax/newplace/src/lib.rs"
  sed -i 's/fn d() {}/fn d() { panic!("planted"); }/' "$repo/virtax/worker/storage/src/lib.rs"
  out planted-new --lib unsteady
  out virtax-storage --lib d
  echo 2 > "$repo/tests/ci/left-out-count.txt"
  want 0 '1 tests left out by name' 'suite: a test left out by name is not run, and is counted' \
    bash "$suite" part rest-3 "$repo"
  want 0 '1 tests left out by name' 'suite: nor in a half' bash "$suite" part storage-2 "$repo"
  want 1 'planted' 'suite: the command for them runs them' bash "$suite" left-out planted-new "$repo"
  sed -i 's/fn unsteady() { panic!("planted"); }/fn unsteady() { panic!("INCOMPLETE, neither passed nor failed: planted"); }/' \
    "$repo/virtax/newplace/src/lib.rs"
  want 1 'left-out: 1 incomplete' 'suite: and one that was incomplete is neither passed nor failed' \
    bash "$suite" left-out planted-new "$repo"
  out planted-new --lib gone
  echo 3 > "$repo/tests/ci/left-out-count.txt"
  want 1 'is not the name of one test' 'suite: a name in the list that is no test' bash "$suite" part net "$repo"
  sed -i '/\tgone\t/d' "$repo/tests/ci/left-out.txt"
  echo 2 > "$repo/tests/ci/left-out-count.txt"
  printf '#[test]\nfn unsteady_too() {}\n' >> "$repo/virtax/newplace/src/lib.rs"
  want 1 'is not the name of one test' 'suite: a name that would leave out two tests' bash "$suite" part net "$repo"

  suite_base alone
  printf '#[test]\nfn slow() {}\n' >> "$repo/virtax/newplace/src/lib.rs"
  printf 'planted-new\t--lib\tslow\n' >> "$repo/tests/ci/alone.txt"
  want 0 'run alone: planted-new slow: ok' 'suite: a test that runs alone says so' \
    bash "$suite" part rest-3 "$repo"
  want 0 '2 tests in this part' 'suite: and it is counted with its crate' bash "$suite" part rest-3 "$repo"
  sed -i 's/fn slow() {}/fn slow() { panic!("planted"); }/' "$repo/virtax/newplace/src/lib.rs"
  want 1 'run alone: planted-new slow: FAILED' 'suite: a test that runs alone and fails' \
    bash "$suite" part rest-3 "$repo"
  printf 'planted-new\t--lib\tgone\n' >> "$repo/tests/ci/alone.txt"
  want 1 'is not the name of one test' 'suite: a name in the list of tests that run alone' bash "$suite" part net "$repo"

  # A test that does not end. When somebody ends the part, its log has to name where it stood.
  stood() { # stood: the log of the part rest-3, ended as soon as its test has begun
    local of
    rm -f "$work/begun"
    BEGUN="$work/begun" timeout 300 bash "$suite" part rest-3 "$repo" > "$work/stood" 2>&1 &
    of=$!
    for _ in $(seq 1 1200); do
      [ ! -e "$work/begun" ] || break
      sleep 0.25
    done
    kill "$of"
    wait "$of" || true
    cat "$work/stood"
    # Where the end of the part did not reach the test, it ends when this file is gone.
    rm "$work/begun"
  }
  suite_base stands
  printf '#[test]\nfn stands() {\n    let begun = std::env::var("BEGUN").unwrap();\n    std::fs::write(&begun, "").unwrap();\n    while std::path::Path::new(&begun).exists() {\n        std::thread::sleep(std::time::Duration::from_millis(50));\n    }\n}\n' \
    >> "$repo/virtax/newplace/src/lib.rs"
  want 0 'run-one: planted_new-' 'suite: the log names the test program that does not end' stood
  printf 'planted-new\t--lib\tstands\n' >> "$repo/tests/ci/alone.txt"
  want 0 's: runs alone: planted-new stands' 'suite: and the test, when it runs alone' stood

  # What a part does before its first test, with stand-ins for all that loads or needs root.
  suite_base before
  mkdir -p "$work/bin-before" "$repo/virtax/worker/ebpf" "$repo/virtax/worker/images"
  printf '#!/bin/sh\necho "$*" >> "%s"\n' "$work/sudo-asked" > "$work/bin-before/sudo"
  printf '#!/bin/sh\nexit 0\n' | tee "$work/bin-before/rustup" "$work/bin-before/go" "$repo/tests/ci/tools.sh" > "$repo/tests/ci/headers.sh"
  chmod +x "$work"/bin-before/*
  printf '// changed\n' >> "$repo/virtax/newplace/src/lib.rs"
  want 0 "s: installs Ubuntu's packages" 'suite: the log names what is done before the first test' \
    env AYW_PREPARE=1 "PATH=$work/bin-before:$PATH" bash "$repo/tests/ci/suite.sh" part rest-3 "$repo"
  want 0 'timeout -k 10 60 apt-get install -y -qq --no-install-recommends erofs-utils bpftrace strace' \
    'suite: and what it installs has a time limit' cat "$work/sudo-asked"

  suite_base flushed
  printf '#[test]\nfn kept() { assert!(std::process::Command::new("python3").args(["-c", include_str!("kept.py")]).status().unwrap().success()); }\n' \
    >> "$repo/virtax/newplace/src/lib.rs"
  printf 'planted-new\t--lib\tkept\n' >> "$repo/tests/ci/flushed.txt"
  # Writes as storage does, at two places of a file in a folder "layers".
  printf 'import os, tempfile\nat = tempfile.mkdtemp() + "/layers"\nos.mkdir(at)\nlog = os.open(at + "/0", os.O_RDWR | os.O_CREAT)\n' \
    > "$work/kept.py"
  cp "$work/kept.py" "$repo/virtax/newplace/src/"
  printf 'os.pwritev(log, [b"a"], %s, os.RWF_DSYNC)\n' 0 1 >> "$repo/virtax/newplace/src/kept.py"
  want 0 'on the drive before its answer: planted-new kept: ok' 'suite: a test whose writes are on the drive' \
    bash "$suite" part rest-3 "$repo"
  want 0 '2 tests in this part' 'suite: and it is counted once' bash "$suite" part rest-3 "$repo"
  sed -i '$s/os.RWF_DSYNC/0/' "$repo/virtax/newplace/src/kept.py"
  want 1 'flushed: 2 writes into the log, 1 of them answered before' 'suite: a write that is only in memory' \
    bash "$suite" part rest-3 "$repo"
  sed -i '$s/.*/os.pwrite(log, b"a", 1)/' "$repo/virtax/newplace/src/kept.py"
  want 1 'on the drive before its answer: planted-new kept: FAILED' 'suite: and one by another call' \
    bash "$suite" part rest-3 "$repo"
  cp "$work/kept.py" "$repo/virtax/newplace/src/"
  want 1 'flushed: 0 writes into the log' 'suite: a test that no longer writes' bash "$suite" part rest-3 "$repo"
  printf 'planted-new\t--lib\tgone\n' >> "$repo/tests/ci/flushed.txt"
  want 1 'is not the name of one test' 'suite: a name in the list of tests whose writes are watched' \
    bash "$suite" part net "$repo"
  want 0 'virtax-storage' 'suite: the real list has a test of storage' grep '^virtax-storage' "$here/flushed.txt"

  suite_base order
  mkdir -p "$repo/virtax/cluster/src" "$repo/virtax/cluster/examples"
  printf '[package]\nname = "virtax-cluster"\nedition = "2024"\n\n[[example]]\nname = "order"\ntest = true\n' > "$repo/virtax/cluster/Cargo.toml"
  printf '#[test]\nfn a() {}\n' > "$repo/virtax/cluster/src/lib.rs"
  printf 'fn main() {}\n#[test]\nfn long() { panic!("planted"); }\n' > "$repo/virtax/cluster/examples/order.rs"
  sed -i 's/"newplace"]/"newplace", "cluster"]/' "$repo/virtax/Cargo.toml"
  (cd "$repo/virtax" && cargo generate-lockfile --offline -q)
  want 1 'planted' 'suite: the long example of the cluster has a part of its own' \
    bash "$suite" part cluster-order "$repo"
  want 0 '0 tests of virtax-cluster in this part' 'suite: and no other part runs it' \
    bash "$suite" part cluster-rest-1 "$repo"

  suite_base grown
  printf '#[test]\nfn unsteady() {}\n' >> "$repo/virtax/newplace/src/lib.rs"
  printf 'planted-new\t--lib\tunsteady\t1/1\t2026-01-01\there\tplanted\n' >> "$repo/tests/ci/left-out.txt"
  want 1 '1 tests are left out, and left-out-count.txt says 0' 'suite: a test added to the left-out list, without its count' \
    bash "$suite" part net "$repo"
  want 1 'no test of no-such is left out' 'suite: the command for them, given a crate that has none' \
    bash -c 'echo 1 > "$2/tests/ci/left-out-count.txt" && bash "$1" left-out no-such "$2"' - "$suite" "$repo"

  suite_base samename
  printf '#[test]\nfn a() {}\n' >> "$repo/virtax/newplace/src/lib.rs"
  printf 'planted-new\t--lib\ta\n' >> "$repo/tests/ci/alone.txt"
  sed -i 's/fn a() {}/fn a() { panic!("planted"); }/' "$repo/virtax/worker/storage/src/lib.rs"
  want 1 'planted' 'suite: a test of another crate with the same name is still run' bash "$suite" part storage-1 "$repo"

  suite_base slowpart
  mkdir -p "$repo/virtax/worker/bin/src"
  printf '[package]\nname = "virtax-worker"\nedition = "2024"\n' > "$repo/virtax/worker/bin/Cargo.toml"
  printf 'fn main() {}\n#[test]\nfn a() {}\n#[test]\nfn heavy() { panic!("planted"); }\n#[test]\nfn second() {}\n' > "$repo/virtax/worker/bin/src/main.rs"
  sed -i 's/"newplace"]/"newplace", "worker\/bin"]/' "$repo/virtax/Cargo.toml"
  (cd "$repo/virtax" && cargo generate-lockfile --offline -q)
  printf 'virtax-worker\t--bin virtax-worker\theavy\n' >> "$repo/tests/ci/alone.txt"
  want 1 'run alone: virtax-worker heavy: FAILED' 'suite: the worker tests that run alone have a part of their own' \
    bash "$suite" part worker-alone-1 "$repo"
  want 0 '1 tests in this part' 'suite: and the quarters do not run them' bash "$suite" part worker-1 "$repo"
  printf 'virtax-worker\t--bin virtax-worker\tsecond\n' >> "$repo/tests/ci/alone.txt"
  want 0 'run alone: virtax-worker second: ok' 'suite: the second part of them runs the second test' \
    bash "$suite" part worker-alone-2 "$repo"
  # shellcheck disable=SC2016 # the backticks belong to the planted documentation
  printf '/// ```\n/// panic!("planted in the documentation");\n/// ```\npub fn shown() {}\n' > "$repo/virtax/worker/bin/src/lib.rs"
  want 1 'planted in the documentation' "suite: an example in the documentation of the worker is run" \
    bash "$suite" part worker-1 "$repo"
  printf '#[test]\nfn in_the_library() { panic!("planted in the library"); }\n' > "$repo/virtax/worker/bin/src/lib.rs"
  want 1 'planted in the library' "suite: a test of the worker's library is run" bash "$suite" part worker-1 "$repo"

  # One build for all test programs of the worker: a cargo that writes down what it is asked.
  suite_base once
  mkdir -p "$repo/virtax/worker/bin/src" "$work/bin-cargo"
  printf '[package]\nname = "virtax-worker"\nedition = "2024"\n' > "$repo/virtax/worker/bin/Cargo.toml"
  # As cargo starts it: in the crate's folder, and told which that is.
  printf 'fn main() {}\n#[test]\nfn folder() {\n    assert_eq!(std::env::var("CARGO_MANIFEST_DIR").unwrap(), env!("CARGO_MANIFEST_DIR"));\n    assert!(std::path::Path::new("Cargo.toml").exists());\n}\n' \
    > "$repo/virtax/worker/bin/src/main.rs"
  printf '#[test]\nfn in_the_library() {}\n' > "$repo/virtax/worker/bin/src/lib.rs"
  sed -i 's/"newplace"]/"newplace", "worker\/bin"]/' "$repo/virtax/Cargo.toml"
  (cd "$repo/virtax" && cargo generate-lockfile --offline -q)
  printf '#!/bin/sh\necho "$*" >> "%s"\nexec "%s" "$@"\n' "$work/cargo-asked" "$(command -v cargo)" > "$work/bin-cargo/cargo"
  chmod +x "$work/bin-cargo/cargo"
  rm -f "$work/cargo-asked"
  want 0 '2 tests of virtax-worker in this part' 'suite: a program started here runs where and as cargo starts it' \
    env "PATH=$work/bin-cargo:$PATH" bash "$suite" part worker-1 "$repo"
  want 0 'one call' 'suite: and the worker was built by one call' \
    bash -c 'n=$(grep "^test " "$1" | grep -vc -- " --doc"); [ "$n" = 1 ] && echo "one call" || { cat "$1"; exit 1; }' - "$work/cargo-asked"

  suite_base early
  printf 'fn is_root() -> bool { std::env::var_os("PLANT").is_some() }\n#[test]\nfn quiet() {\n    if !is_root() {\n        return;\n    }\n    panic!("planted");\n}\n' \
    >> "$repo/virtax/newplace/src/lib.rs"
  local py=("$python" tests/ci/ignored.py check)
  want 1 'returns early unless it is root' 'suite: a test that checks nothing unless root, and no list names it' \
    bash -c 'cd "$1" && shift && "$@"' - "$repo" "${py[@]}"
  printf 'planted-new\t--lib\tquiet\n' >> "$repo/tests/ci/as-root.txt"
  want 0 - 'suite: the list names it' bash -c 'cd "$1" && shift && "$@"' - "$repo" "${py[@]}"
  want 1 'planted' 'suite: a test named there runs as root' \
    env AYW_ROOT_TESTS=1 AYW_SUDO='env PLANT=1' bash "$suite" part rest-3 "$repo"
  want 0 '1 listed ignored tests not run' 'suite: without root it is counted as not run' \
    bash "$suite" part rest-3 "$repo"
  want 1 's: runs as root: planted-new quiet' 'suite: and as root it is named before it runs' \
    env AYW_ROOT_TESTS=1 AYW_SUDO='env PLANT=1' bash "$suite" part rest-3 "$repo"

  suite_base tools
  mkdir -p "$repo/virtax/fabric/src"
  printf '[package]\nname = "virtax-fabric"\nedition = "2024"\n' > "$repo/virtax/fabric/Cargo.toml"
  printf '#[test]\nfn a() {}\n' > "$repo/virtax/fabric/src/lib.rs"
  sed -i 's/"newplace"]/"newplace", "fabric"]/' "$repo/virtax/Cargo.toml"
  (cd "$repo/virtax" && cargo generate-lockfile --offline -q)
  want 1 'no-such-tool is not here' 'suite: a tool without which tests of fabric return at once' \
    env AYW_FABRIC_TOOLS=no-such-tool bash "$suite" part net "$repo"

  suite_base outside
  mkdir -p "$repo/virtax/release"
  printf 'planted\n' > "$repo/virtax/release/manifest"
  want 0 '1 tests in this part' 'suite: a changed file that belongs to no crate runs every crate' \
    bash "$suite" part rest-3 "$repo"

  suite_base nested
  printf '#[test]\nfn one() {}\n#[test]\nfn again() {\n    if std::env::var_os("INSIDE").is_none() {\n        let me = std::env::current_exe().unwrap();\n        std::process::Command::new(me).args(["--exact", "one", "--nocapture"]).env("INSIDE", "1").status().unwrap();\n    }\n}\n' \
    > "$repo/virtax/newplace/src/lib.rs"
  want 0 ' 2 tests in this part' 'suite: a test that runs its own program again is counted once' \
    bash "$suite" part rest-3 "$repo"

  suite_base quits
  mkdir -p "$repo/virtax/newplace/tests"
  printf '#[test]\nfn quits() {\n    std::process::exit(0);\n}\n' > "$repo/virtax/newplace/tests/quits.rs"
  want 1 'ended without its summary' 'suite: a test program that ends with 0 before its summary' \
    bash "$suite" part rest-3 "$repo"

  suite_base elsewhere
  printf '#[test]\nfn broken() { panic!("planted"); }\n' >> "$repo/virtax/newplace/src/lib.rs"
  want 1 'planted' 'suite: a changed crate in no known place is still tested' bash "$suite" part rest-3 "$repo"
  want 0 '0 changed crates' 'suite: and only in one part' bash "$suite" part net "$repo"

  suite_base rooted
  printf '// changed\n' >> "$repo/virtax/worker/network/src/lib.rs"
  want 0 '0 listed ignored tests not run' 'suite: the tests for root run' "${root[@]}" bash "$suite" part net "$repo"
  want 0 '1 listed ignored tests not run' 'suite: without root they are counted as not run' bash "$suite" part net "$repo"
  sed -i 's/fn rooted() {}/fn rooted() { panic!("planted"); }/' "$repo/virtax/worker/network/src/lib.rs"
  want 1 'planted' 'suite: a failing test for root' "${root[@]}" bash "$suite" part net "$repo"

  suite_base absent
  printf '// changed\n' >> "$repo/virtax/worker/network/src/lib.rs"
  printf 'virtax-network\tvirtax/worker/network/src/lib.rs\tgone\troot\tplanted\n' >> "$repo/tests/ci/virtax-ignored.txt"
  want 1 'did not run: gone' 'suite: a listed test that did not run' "${root[@]}" bash "$suite" part net "$repo"

  suite_base rootonly
  printf '#[test]\n#[ignore = "later"]\nfn quiet() {}\n' >> "$repo/virtax/newplace/src/lib.rs"
  want 1 'out of date' 'suite: a new ignored test that the list does not name' \
    bash -c 'cd "$1" && "$2" tests/ci/ignored.py check' - "$repo" "$python"

  suite_base empty
  : > "$repo/virtax/newplace/src/lib.rs"
  want 1 'has no test' 'suite: a crate without tests that the list does not name' bash "$suite" part rest-3 "$repo"
  echo planted-new >> "$repo/tests/ci/virtax-no-tests.txt"
  want 0 ' 0 tests in this part' 'suite: and one that it names' bash "$suite" part rest-3 "$repo"
  printf '#[test]\nfn appeared() {}\n' > "$repo/virtax/newplace/src/lib.rs"
  want 1 'but has tests' 'suite: a crate on that list that has tests' bash "$suite" part rest-3 "$repo"

  suite_base skip
  sed -i 's|fn rooted() {}|fn rooted() { let f = std::env::var("VIRTAX_CHECK_SKIPPED").unwrap(); std::fs::write(f, "SKIPPED rooted: planted\\n").unwrap(); }|' \
    "$repo/virtax/worker/network/src/lib.rs"
  want 1 'SKIPPED rooted: planted' 'suite: a test that skips itself' "${root[@]}" bash "$suite" part net "$repo"
  printf 'rooted\tplanted\n' >> "$repo/tests/ci/virtax-skips.txt"
  want 0 '1 skipped themselves' 'suite: a skip that the list allows is counted' "${root[@]}" bash "$suite" part net "$repo"

  suite_base document
  # shellcheck disable=SC2016 # the backticks are part of the file
  printf '//! ```\n//! panic!("planted");\n//! ```\n' | cat - "$repo/virtax/worker/storage/src/lib.rs" > "$work/doc.rs"
  cp "$work/doc.rs" "$repo/virtax/worker/storage/src/lib.rs"
  want 1 'planted' 'suite: a failing example in the documentation of storage' bash "$suite" part storage-rest "$repo"

  want 0 - "order: the workflow runs every part" test \
    "$(sed -n '/^  suite-order-part:$/,/^  [a-z]/s/^ *part: \[\(.*\)\]/\1/p' "$here/../../.github/workflows/ci.yml" | tr -d ' ' | tr ',' ' ')" \
    = "$(bash "$here/order.sh" parts | tr '\n' ' ' | sed 's/ $//')"
  # Each job has a list of its own, and each is held against the script that the job runs.
  local job
  for job in suite witness site secrets; do
    want 0 - "$job: the workflow runs every part" test \
      "$(sed -n "/^  $job\(-part\)\{0,1\}:\$/,/^  [a-z]/s/^ *part: \[\(.*\)\]/\1/p" "$here/../../.github/workflows/ci.yml" | tr -d ' ' | tr ',' ' ')" \
      = "$(bash "$here/$job.sh" parts | tr '\n' ' ' | sed 's/ $//')"
  done

  branch_group
}

order_group() { # the slowest program of the cluster, shared out between jobs. A small one stands for it, with the same words in it
  local order="tests/ci/order.sh" file=virtax/cluster/examples/order.rs part n at changed=1
  python=$(command -v python3 || command -v python)
  suite_base order-shared
  mkdir -p "$repo/virtax/cluster/src" "$repo/virtax/cluster/examples"
  printf '[package]\nname = "virtax-cluster"\nedition = "2024"\n\n[[example]]\nname = "order"\ntest = true\n' > "$repo/virtax/cluster/Cargo.toml"
  printf '#[test]\nfn a() {}\n' > "$repo/virtax/cluster/src/lib.rs"
  cat > "$repo/$file" << 'EOF'
use std::collections::BTreeMap;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum How {
    Reversed,
    Shuffled,
    MapsAnew,
}

type Tally = BTreeMap<(String, &'static str, How), (usize, usize, usize, Option<String>)>;

fn lists() -> Vec<&'static str> {
    vec!["one", "two"]
}

fn tallied(seeds: &[u64], rules: &[u32], steps: usize) -> Tally {
    let mut all = Tally::new();
    for seed in seeds {
        let list = lists()[usize::from(*seed == 74)];
        for how in [How::Reversed, How::Shuffled, How::MapsAnew] {
            let entry = all.entry((format!("a kind of {}", rules[0]), list, how)).or_default();
            entry.0 += steps;
            entry.2 += 1;
            entry.3.get_or_insert(format!("seed {seed}"));
        }
    }
    all
}

fn main() {}

#[cfg(test)]
mod tests {
    #[test]
    fn a_long_one() {
        let all = super::tallied(&[5, 7, 29, 74], &[5], 300);
        // Only one of the seeds has this, and all of them together this many.
        assert!(all.keys().any(|(_, list, _)| *list == "two"), "no seed has the list two");
        assert_eq!(all.values().map(|(tried, ..)| tried).sum::<usize>(), 3600);
        assert_eq!(all.values().next().unwrap().3.as_deref(), Some("seed 5"));
    }

    #[test]
    fn a_short_one() {
        assert_eq!(super::tallied(&[7], &[5], 120).len(), 3);
    }
}
EOF
  sed -i 's/"newplace"]/"newplace", "cluster"]/' "$repo/virtax/Cargo.toml"
  (cd "$repo/virtax" && cargo generate-lockfile --offline -q)
  git -C "$repo" add virtax
  git -C "$repo" commit -qm 'The cluster'
  cp "$repo/$file" "$work/order.rs"
  one() { env AYW_SUITE_ALL="$changed" GITHUB_OUTPUT="$work/order-said" bash "$repo/$order" "$@" "$work/$at"; } # one <job> [name of a part]
  last() { # last <how the build ended> <how the parts ended> <filter for jq>
    env BUILT="$1" RESULT="$2" RUN="$(sed -n 's/^run=//p' "$work/order-said")" SAID="$(said_in "$work/order-said" | jq "$3")" \
      bash "$repo/$order" whole "$work/$at"
  }
  each() { # each [command]: the whole way. The command is what goes wrong between the parts and the last job
    : > "$work/order-said"
    one build || return
    if grep -q '^run=1$' "$work/order-said"; then
      for part in $(bash "$repo/$order" parts); do one part "$part" || return; done
    fi
    "$@" || return 3
    last success success .
  }
  other() { # other <expression for sed>: another version of the file, in a folder of its own
    n=$((n + 1)) at=order-$n
    sed "$1" "$work/order.rs" > "$repo/$file"
  }
  n=0
  other ''
  want 0 '2 of 2 tests of virtax-cluster' 'order: every test passes in one place' each
  want 0 - 'order: the tree has its file back' git -C "$repo" diff --exit-code -- "$file"
  want 1 "the parts together ended with 'failure'" 'order: a part that went red' last success failure .
  want 1 "the build ended with 'cancelled'" 'order: a build that was cut off' last cancelled skipped .
  want 1 'the part short did not say' 'order: a part that is missing' last success success 'del(.short)'
  want 1 'did not run these seeds' 'order: a seed that no part ran' each mv "$work/$at/found/seed-29.txt" "$work/$at/gone"
  want 1 'an entry that breaks off' 'order: a seed whose file is cut' each sed -i -e 21d -e 's/^3 entries/2 entries/' "$work/$at/found/seed-29.txt"
  other 's/len(), 3)/len(), 4)/'
  want 1 'test tests::a_short_one ... FAILED' 'order: a test that fails in its part' each
  other 's/, 3600)/, 3601)/'
  want 1 'test tests::a_long_one ... FAILED' 'order: the shared test fails in the last job' each
  other 's/== 74/== 75/'
  want 1 'no seed has the list two' 'order: a check of the shared test over all seeds' each
  other 's/^    fn a_short_one() {/    fn a_new_one() {}\n\n    #[test]\n&/'
  want 0 '3 of 3 tests of virtax-cluster' 'order: a new test has a place without a word about it' each
  other 's/super::tallied(&\[5, 7, 29, 74\]/super::tallied(\&super::SEEDS/'
  want 1 'its work cannot be shared out' 'order: a shared test with other words' each
  other ''
  printf 'virtax-cluster\t--example order\ttests::a_short_one\n' >> "$repo/tests/ci/alone.txt"
  want 1 'alone.txt has a test of this program' 'order: a test on a list that order.sh does not go by' each
  : > "$repo/tests/ci/alone.txt"
  changed=0
  git -C "$repo" commit -qam 'Nothing of virtax' || true # ignored: as a rule there is nothing to commit
  # shellcheck disable=SC2016 # the backticks are part of the page
  printf 'Import commit: `%s`\n' "$(git -C "$repo" rev-parse HEAD)" > "$repo/docs/VIRTAX-IMPORT.md"
  want 0 'needs no test of it' 'order: a commit that changes no crate of virtax' each
}

zig_base() {
  fresh "$1"
  mkdir -p "$repo/virtax/worker/kernel/zig"
  cp "$here/../../virtax/setup" "$repo/virtax/"
  cp "$here/../../virtax/worker/kernel/build.rs" "$repo/virtax/worker/kernel/"
  printf 'test "works" {}\n' > "$repo/virtax/worker/kernel/zig/a.zig"
}

zig_group() {
  local zig="$here/zig.sh"

  zig_base clean
  want 0 - 'zig: clean tree' bash "$zig" "$repo"

  zig_base format
  printf 'const  a = 1;\n' >> "$repo/virtax/worker/kernel/zig/a.zig"
  want 1 'zig fmt' 'zig: a file that is not formatted' bash "$zig" "$repo"

  zig_base failing
  printf '\ntest "broken" {\n    return error.Planted;\n}\n' >> "$repo/virtax/worker/kernel/zig/a.zig"
  want 1 'Planted' 'zig: a failing test' bash "$zig" "$repo"

  zig_base empty
  printf 'const a = 1;\n' > "$repo/virtax/worker/kernel/zig/a.zig"
  want 1 'no Zig test ran' 'zig: nothing to test' bash "$zig" "$repo"

  zig_base version
  sed -i 's/^zig_version=.*/zig_version=0.0.1/' "$repo/virtax/setup"
  want 1 'pins Zig 0.0.1' 'zig: another version than the pinned one' bash "$zig" "$repo"
}

module_group() {
  local module="$here/module.sh"

  local other="$work/other-headers"
  mkdir -p "$other/include/config"
  echo '6.17.0-1-planted' > "$other/include/config/kernel.release"
  want 1 'not the pinned kernel' 'module: headers of another kernel' env "AYW_HEADERS=$other" bash "$module" "$here/../.."

  # One headers tree for the builds that follow.
  local headers
  headers=${AYW_HEADERS:-$(bash "$here/headers.sh")}
  want 1 'parameters for tests' 'module: a module built with test hooks, which the installer refuses' \
    env "AYW_HEADERS=$headers" VIRTAX_MODULE_TEST_HOOKS=1 bash "$module" "$here/../.."
  repo="$work/broken"
  mkdir -p "$repo"
  cp -R "$here/../../virtax" "$repo/virtax"
  git -C "$repo" init -q
  printf '#error planted\n' >> "$repo/virtax/worker/kernel/c/heap.c"
  want 1 'planted' 'module: a fault in the C of the module' env "AYW_HEADERS=$headers" bash "$module" "$repo"

  repo="$work/own"
  mkdir -p "$repo/kept"
  cp -R "$here/../../virtax" "$repo/virtax"
  git -C "$repo" init -q
  printf 'obj-m := planted.o\n' > "$repo/kept/Kbuild"
  printf '#include <linux/module.h>\nstatic int __init planted_init(void) { return 0; }\nmodule_init(planted_init);\nMODULE_LICENSE("GPL");\n' > "$repo/kept/planted.c"
  want 0 - 'module: a module of our own is found and built' env "AYW_HEADERS=$headers" bash "$module" "$repo"
}

headers_base() { # a copy of headers.sh with a planted package in a folder of this disk in place of Ubuntu's
  local h="$work/headers-$1"
  mkdir -p "$h/from" "$h/package/DEBIAN" "$h/package/usr/src/linux-headers-planted-1"
  printf 'Package: planted\nVersion: 1\nArchitecture: all\nMaintainer: T\nDescription: planted\n' > "$h/package/DEBIAN/control"
  : > "$h/package/usr/src/linux-headers-planted-1/Makefile"
  dpkg-deb --root-owner-group --build "$h/package" "$h/from/planted.deb" > /dev/null
  printf 'release planted-1\nfrom file://%s\npackage planted.deb %s\n' "$h/from" "$(sha256sum "$h/from/planted.deb" | cut -d' ' -f1)" > "$h/kernel.txt"
  cp "$here/headers.sh" "$here/fetch.sh" "$h/"
  get=(env "AYW_KERNEL_CACHE=$h/cache" bash "$h/headers.sh")
  at=$h
}

headers_group() {
  local at get

  headers_base clean
  want 0 - 'headers: a new private folder' "${get[@]}"
  want 0 - 'headers: the cached package again' "${get[@]}"
  # shellcheck disable=SC2016 # the inner shell expands these
  want 0 '1 folder' 'headers: eight calls at once and one more give the same folder, and nothing else is left' \
    bash -c 'for i in $(seq 8); do "${@:2}" > "$1/said-$i" 2> /dev/null & done; wait
      "${@:2}" > "$1/said-9" 2> /dev/null; [ "$(cat "$1"/said-? | wc -l)" = 9 ] || exit 1
      [ -d "$(sort -u "$1"/said-?)" ] && echo "$(find "$1/cache" -mindepth 1 -maxdepth 1 -type d | wc -l) folder"' - "$at" "${get[@]}"
  echo changed >> "$(find "$at/cache" -name Makefile)"
  want 1 'is not what the packages hold' 'headers: a file that was changed since' "${get[@]}"
  want 0 - 'headers: and its own copy is gone then too' test "$(find "$at/cache" -mindepth 1 -maxdepth 1 -type d | wc -l)" = 1

  headers_base open
  mkdir -m 0777 "$at/cache"
  chmod 0777 "$at/cache"
  want 1 'not private' 'headers: a folder that others may write' "${get[@]}"

  headers_base link
  mkdir -m 0700 "$at/real"
  ln -s real "$at/cache"
  want 1 'not private' 'headers: a folder that is a link' "${get[@]}"

  headers_base planted
  mkdir -m 0700 "$at/cache"
  echo keep > "$at/victim"
  ln -s ../victim "$at/cache/planted.deb"
  # shellcheck disable=SC2016 # the inner shell expands these
  want 0 - 'headers: a link at the name of a package is replaced, not written through' \
    bash -c '"${@:2}" > /dev/null && [ "$(cat "$1")" = keep ]' - "$at/victim" "${get[@]}"

  headers_base wrong
  echo 'not the package' > "$at/from/planted.deb"
  want 1 'FAILED' 'headers: a package with another checksum' "${get[@]}"
  want 0 - 'headers: and it is not left in the folder' test ! -e "$at/cache/planted.deb"

  headers_base second
  sed -i "s|^from .*|from file://$at/nowhere\n&|" "$at/kernel.txt"
  want 0 'not from file://' 'headers: the next place when the first gives nothing' "${get[@]}"

  headers_base nowhere
  sed -i "s|^from .*|from file://$at/nowhere\nfrom file://$at/nor-here|" "$at/kernel.txt"
  want 1 'nor-here' 'headers: no place gives the file' "${get[@]}"

  mkdir -p "$work/types/ci" "$work/types/qemu"
  cp "$here/types.sh" "$here/fetch.sh" "$here/kernel.txt" "$work/types/ci/"
  grep -v '/linux-image-' "$here/../qemu/packages.txt" > "$work/types/qemu/packages.txt"
  want 1 'has no linux-image of' 'types: a kernel that the list of packages lacks' bash "$work/types/ci/types.sh"
}

tools_group() { # a download from one of several places, without the network
  local d="$work/from" sum port server
  mkdir -p "$d"
  echo 'the file' > "$d/right"
  echo 'another file' > "$d/wrong"
  sum=$(sha256sum "$d/right" | cut -d' ' -f1)
  # shellcheck disable=SC2016 # the inner shell expands these
  local any=(bash -c '. "$1"; shift; fetch_any "$@"' - "$here/fetch.sh" "$sum" "$d/got")
  want 0 "not from file://$d/wrong" 'tools: a missing place and a wrong file are passed over' \
    "${any[@]}" "file://$d/none" "file://$d/wrong" "file://$d/right"
  want 0 - 'tools: and the file taken is the right one' cmp "$d/got" "$d/right"
  rm "$d/got"
  want 1 'FAILED' 'tools: a wrong file is refused' "${any[@]}" "file://$d/wrong"
  want 0 - 'tools: and it is not left behind' test ! -e "$d/got"

  # A server that sends its first bytes and then nothing: the download ends and the next place is asked.
  python3 - "$work/port" <<'PY' &
import socket, sys, time
s = socket.socket()
s.bind(('127.0.0.1', 0))
s.listen()
open(sys.argv[1], 'w').write(str(s.getsockname()[1]))
held = []
while True:
    c, _ = s.accept()
    c.recv(4096)
    open(sys.argv[1] + '.asked', 'w').write('asked')
    c.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 1000000\r\n\r\nstart')
    held.append(c)
PY
  server=$!
  for _ in $(seq 1 100); do
    [ -s "$work/port" ] && break
    sleep 0.1
  done
  port=$(cat "$work/port")
  want 0 "not from http://127.0.0.1:$port/file" 'tools: a stalled transfer is given up and the next place asked' \
    env AYW_STALL_SECONDS=2 timeout 60 "${any[@]}" "http://127.0.0.1:$port/file" "file://$d/right"
  want 0 - 'tools: and that place was really asked' test -s "$work/port.asked"
  kill "$server"

  # An apt-get that loads without an end the first so many times, and one that installs without an end.
  mkdir -p "$work/bin-apt"
  printf '#!/bin/sh\nexec "$@"\n' > "$work/bin-apt/sudo"
  cat > "$work/bin-apt/apt-get" <<'SH'
#!/bin/sh
echo "$*" >> "$ASKED"
case "$*" in
  update*) [ "$(grep -c '^update' "$ASKED")" -gt "$STALLS" ] || exec sleep 100 ;;
  *--download-only*) ;;
  *) [ -z "${STUCK:-}" ] || exec sleep 100 ;;
esac
SH
  chmod +x "$work/bin-apt/sudo" "$work/bin-apt/apt-get"
  # shellcheck disable=SC2016 # the inner shell expands these
  local apt=(env "PATH=$work/bin-apt:$PATH" "ASKED=$work/apt" AYW_APT_SECONDS=2 timeout 60 bash -c '. "$1"; packages strace' - "$here/fetch.sh")
  want 0 'try 1 of 3' 'tools: an apt-get that loads without an end is ended and asked again' env STALLS=1 "${apt[@]}"
  want 0 - 'tools: and what it loaded then is installed' \
    test "$(tail -n 1 "$work/apt")" = 'install -y -qq --no-install-recommends strace'
  rm "$work/apt"
  want 1 'try 3 of 3' 'tools: after three tries without an end it gives up' env STALLS=3 "${apt[@]}"
  want 1 'did not install strace' 'tools: one that installs without an end is ended too' env STALLS=0 STUCK=1 "${apt[@]}"
}

case $group in
  site)
    if [ ! -d "$here/../../site" ]; then
      echo 'site: no site/ folder here, and nothing was planted'
      exit 1
    fi
    # What is under test is kept back until its end. A step of it that begins or never ends is told at once, by this way.
    exec 9>&2
    export AYW_ALOUD=9
    at='' run="$here/site.sh"
    case ${2:-} in
      '') planned=27; for fault in number types skipped none count; do "site_$fault"; done ;;
      number | types | skipped | none) planned=1; "site_$2" ;;
      count) planned=23; site_count ;;
      *) echo "the group site has no fault called $2"; exit 1 ;;
    esac
    ;;
  merge)
    planned=36
    merge_group
    ;;
  claims)
    planned=67
    claims_group
    ;;
  suite)
    planned=95
    suite_group
    ;;
  order)
    planned=14
    order_group
    ;;
  left)
    planned=5
    left_group
    ;;
  witness)
    planned=10
    witness_group
    ;;
  workflow)
    planned=20
    workflow_group
    ;;
  chance)
    planned=9
    chance_group
    ;;
  trees)
    planned=13
    trees_group
    ;;
  controls)
    planned=4
    controls_group
    ;;
  keys)
    planned=7
    keys_group
    ;;
  faults)
    planned=5
    faults_group
    ;;
  upstream)
    planned=6
    upstream_group
    ;;
  green)
    planned=17
    green_group
    ;;
  tools)
    planned=10
    tools_group
    ;;
  headers)
    planned=13
    headers_group
    ;;
  rust)
    planned=11
    rust_group
    ;;
  zig)
    planned=5
    zig_group
    ;;
  module)
    planned=4
    module_group
    ;;
  papers)
    planned=34
    papers_group
    ;;
  text)
    planned=9
    text_group
    ;;
  history)
    planned=7
    history_group
    ;;
  secrets)
    planned=85
    secrets_group
    ;;
  *)
    echo "no group called $group"
    exit 1
    ;;
esac

echo "$group: $ran of $planned checks of the check ran, $bad wrong"
[ "$ran" = "$planned" ] && [ "$bad" = 0 ]
