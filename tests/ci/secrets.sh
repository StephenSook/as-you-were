#!/usr/bin/env bash
# Looks for keys in the whole history, in two ways. gitleaks reads the new lines of every commit, against each of its parents (-m). And
# it reads every object whole: each version of each file whatever its name, unpacked too when gzip, xz or bzip2 packed it, the messages of
# commits and tags, and all names. scan.py says why.
# The run on main, the one of each day and a run by hand read every branch, every tag, and what else has a name (refs/notes). A run for a
# branch, a tag or a pull request reads its own history, so that one branch's finding does not turn all others red. What stays unread:
#   - Files that are packed in another way (zip, zstd), or packed inside an archive, and what only an eye can read in a picture.
#   - The commits of pull requests (refs/pull/*), for the run on main. The run of the pull request reads them, but GitHub starts none while
#     the pull request has a conflict, or waits for a person to approve the run of somebody new.
#   - The first push to a branch that began before .github/workflows/secrets.yml: GitHub takes that file from the branch. And a push of
#     more than three tags at once, for which GitHub starts nothing. The run of each day reads both.
# And the run on main goes by the .gitleaksignore and the not-keys.txt of main. What a line on a branch allows there has to reach main first,
# or main turns red.
#   secrets.sh [folder]      reads everything by itself
# With each branch there is more to read, and one job of GitHub came to its limit with it. So there it is shared out:
#   secrets.sh tips          the commits where the branches stand now. The parts begin at different times, and all have to go by one list
#   secrets.sh part <name>   reads the commits and objects of one part, of all that are behind the tips ($TIPS), and says which commits
#   secrets.sh whole         each of these commits has to be read in exactly one part ($SAID, and $RESULT of them all). It reads what
#                            came to a branch or a tag since, and their names, until none has moved while it read. Its last line says
#                            which state of them that is
#   secrets.sh parts         names the parts
set -euo pipefail
lib=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
stop() { echo "secrets: $1"; exit 1; }
# A commit or an object belongs to a part by the first digit of its id, so it stays there whatever else comes. These four had 2.8 to 3.0 GB
# each to read on 28 December 2026.
shares=('[01cd]' '[68bf]' '[235a]' '[479e]')
parts=()
for n in "${!shares[@]}"; do parts+=("part-$((n + 1))"); done

job=${1:-}
case $job in
  parts) printf '%s\n' "${parts[@]}"; exit 0 ;;
  tips | part | whole) cd "$lib/../.." ;;
  *) cd "${1:-$lib/../..}"; job=all ;;
esac

revisions=--all
if [ -n "${GITHUB_REF:-}" ] && [ "$GITHUB_REF" != refs/heads/main ]; then
  revisions=HEAD
  echo 'secrets: read the history of this commit; the run on main reads every branch'
fi

pushed=${AFTER:-} # what GitHub says was pushed. Zeros when it was taken away
[[ $pushed =~ [1-9a-f] ]] || pushed=''
standing() { # where all branches, tags and other refs stand now, as origin has them. The run of one branch has its own commit, and its name
  if [ "$revisions" = --all ]; then
    git ls-remote origin | awk -F '\t' '$2 != "HEAD" && $2 !~ "^refs/pull/"'
  elif [[ $GITHUB_REF = refs/tags/* ]]; then
    # The tag that was pushed, whose message is in no commit. It can stand elsewhere by now, or be gone.
    [ -z "$pushed" ] || printf '%s\t%s\n' "$pushed" "$GITHUB_REF"
    git ls-remote origin "$GITHUB_REF" "$GITHUB_REF^{}"
  else
    printf '%s\t%s\n' "$(git rev-parse HEAD)" "$GITHUB_REF ${GITHUB_HEAD_REF:-}"
  fi
}
ask() { # sets $now to that. An answer that lacks what has to be there is none
  now=$(standing) || stop 'origin does not say where its branches stand'
  if [ "$revisions" = --all ]; then
    grep -qE $'^[0-9a-f]{40}\trefs/heads/main$' <<< "$now" || stop 'origin does not name its branch main'
  else
    grep -qE $'^[0-9a-f]{40}\trefs/' <<< "$now" || stop "origin does not name $GITHUB_REF"
  fi
}

if [ "$job" = tips ]; then
  ask
  now=$({ git rev-parse HEAD; [ -z "$pushed" ] || echo "$pushed"; cut -f 1 <<< "$now"; } | sort -u)
  echo "tips=$(tr '\n' ' ' <<< "$now")" >> "${GITHUB_OUTPUT:-/dev/null}"
  echo "secrets: $(wc -l <<< "$now") commits where a branch stands"
  exit 0
fi
[ "$(git rev-parse --is-shallow-repository)" = false ] || { echo 'a shallow clone hides commits'; exit 1; }

folder=$(mktemp -d)
trap 'rm -rf "$folder"' EXIT
python=$(command -v python3 || command -v python)

read_bytes() { grep -oE 'scanned ~[0-9]+ bytes' | grep -oE '[0-9]+' || true; } # what gitleaks says at its end
with_text=0
look() { # look <revisions of git log>...: gitleaks reads these commits, and has to see each one with text. $with_text counts those
  local rc=0 out seen text bytes
  out=$(gitleaks git . --no-banner --no-color --redact --log-opts="$* -m --text" 2>&1) || rc=$?
  echo "$out"
  [ "$rc" = 0 ] || { echo 'a secret was found, or gitleaks broke'; exit 1; }

  # It ends with 0 also when the git that it started could not read a commit.
  if grep -qwE 'ERR|FTL' <<< "$out"; then echo 'gitleaks met an error'; exit 1; fi

  seen=$(grep -oE '[0-9]+ commits scanned' <<< "$out" | grep -oE '^[0-9]+' || true)
  [[ $seen =~ ^[0-9]+$ ]] || { echo 'gitleaks did not say how many commits it saw'; exit 1; }
  # It counts a commit when a file in it has a changed line, and the bytes of the new lines. scan.py takes both from the same patch.
  text=$("$python" "$lib/scan.py" count "$@") || { echo 'the lines of the commits could not be counted'; exit 1; }
  bytes=${text#* } text=${text% *}
  [ "$seen" = "$text" ] || { echo "gitleaks saw $seen of $text commits with text"; exit 1; }
  seen=$(read_bytes <<< "$out")
  [ "$seen" = "$bytes" ] || { echo "gitleaks read ${seen:-nothing} of $bytes bytes in the new lines of these commits"; exit 1; }
  with_text=$((with_text + text))
  echo "secrets: $text commits read, $(($(git rev-list "$@" --count) - text)) have no text"
}

look_at() { # look_at <file with commits>: these and no others. Each one that was read is added to $folder/read
  local some
  # So many at a time, because Linux limits how long one word is.
  while mapfile -t -n 2500 -u 3 some && [ "${#some[@]}" -gt 0 ]; do
    look --no-walk=unsorted "${some[@]}"
    printf '%s\n' "${some[@]}" >> "$folder/read"
  done 3< "$1"
}

objects() { # objects <digits> <revisions>...: each object behind them, whole, whose id begins with one of the digits, and all names.
  # What comes on the standard input is read too
  local digits=$1 into wrote rc=0 out seen left there files bytes packed broken own
  shift
  into=$(mktemp -d "$folder/objects.XXXXXX")
  wrote=$("$python" "$lib/scan.py" write "$into" "$into.list" "$digits" "$@") || { echo 'the objects of the history could not be written'; exit 1; }
  # Counted once more, by git alone.
  there=$(git rev-list --objects "$@" | cut -d ' ' -f 1 | git cat-file --batch-check='%(objecttype) %(objectname)' |
    { grep -v '^tree ' || [ $? = 1 ]; } | { grep -c " [$digits]" || [ $? = 1 ]; })
  read -r files bytes packed broken own <<< "$wrote"
  [ "$own" = "$there" ] || { echo "$own of $there objects of the history were written"; exit 1; }
  # The report has the values themselves. It stays in a folder that no other account may open, and goes at the end.
  out=$(gitleaks dir "$into" --no-banner --no-color --ignore-gitleaks-allow --exit-code 0 --report-format json --report-path "$into.json" \
    --gitleaks-ignore-path "$folder" 2>&1) || rc=$?
  if [ "$rc" != 0 ] || grep -qwE 'ERR|FTL' <<< "$out"; then echo "$out"; echo 'gitleaks met an error'; exit 1; fi
  # It passes over some files without a word. So it has to have read as much as was written.
  seen=$(read_bytes <<< "$out")
  [ "$seen" = "$bytes" ] || { echo "gitleaks read ${seen:-nothing} of $bytes bytes in the objects of the history"; exit 1; }
  left=$("$python" "$lib/scan.py" hits "$into.json" "$into.list" "$lib/not-keys.txt") || {
    echo "$left"
    echo 'a secret was found in an object of the history. If a person looked at it and it is none, tests/ci/not-keys.txt takes its SHA-256'
    exit 1
  }
  echo "secrets: $there objects read whole, in $files pieces with $bytes bytes. $packed were packed, and $broken of these break off"
}
every=0123456789abcdef

if [ "$job" = all ]; then
  look "$revisions"
  [ "$with_text" -gt 0 ] || stop 'no commit has text'
  objects "$every" "$revisions" <<< "$(git for-each-ref)"
  if [ "$revisions" = HEAD ]; then
    echo "secrets: this covers the commit $(git rev-parse HEAD) and all before it"
  else
    echo "secrets: this covers the $(git for-each-ref | wc -l) branches, tags and other refs of this clone, as they stand in it"
  fi
  exit 0
fi

have() { # have <commit>...: a commit that this clone lacks is asked for by its id. So its branch can be gone, or be new
  local tip what missing=()
  printf '%s\n' "$@" | git cat-file --batch-check > "$folder/there"
  while read -r tip what _; do [ "$what" != missing ] || missing+=("$tip"); done < "$folder/there"
  [ "${#missing[@]}" = 0 ] || git fetch -q origin "${missing[@]}" || stop "a branch stood at ${missing[*]}, and this cannot be had"
}

# Every commit behind the tips, to $folder/all.
read -r -a tips <<< "${TIPS:-}"
[ "${#tips[@]}" -gt 0 ] || stop 'nothing says where the branches stand'
have "${tips[@]}"
: > "$folder/read"
git rev-list "${tips[@]}" | LC_ALL=C sort > "$folder/all"

if [ "$job" = part ]; then
  part=${2:-} share=''
  for n in "${!parts[@]}"; do [ "${parts[n]}" != "$part" ] || share=${shares[n]}; done
  [ -n "$share" ] || stop "no part called $part"
  # In a short history a part can have none. The last job sees whether the parts have all of them together.
  { grep "^$share" "$folder/all" || [ $? = 1 ]; } > "$folder/own"
  look_at "$folder/own"
  for file in all own; do sed 's/^/listed\t/' "$folder/$file" > "$folder/$file.listed"; done
  # What was read is held against what is to be read, so a commit that no scan came to is missed here.
  sed 's/^/passed\t/' "$folder/read" > "$folder/passed"
  said=$(AYW_WHAT=commit AYW_NONE=1 "$python" "$lib/which.py" share "$folder/all.listed" "$folder/own.listed" "$folder/passed" 2>&1) ||
    stop "not every commit of $part was read: $said"
  objects "${share//[^0-9a-f]/}" "${tips[@]}" < /dev/null
  echo "secrets: $part has $(wc -l < "$folder/own") of $(wc -l < "$folder/all") commits, $with_text of them with text"
  echo "$part=$said" >> "${GITHUB_OUTPUT:-/dev/null}"
  exit 0
fi

[ "${RESULT:-}" = success ] || stop "the parts together ended with '${RESULT:-nothing}'"
all=$(AYW_WHAT=commit AYW_NONE=1 "$python" "$lib/which.py" whole "${SAID:-}" "${parts[@]}" 2>&1) || stop "$all"
[ "$(jq -r '.["part-1"][:64]' <<< "$SAID")" = "$(head -c -1 "$folder/all" | sha256sum | cut -c 1-64)" ] ||
  stop 'the parts read another list of commits than the one behind the tips'
echo "secrets: $all behind ${#tips[@]} tips, each read in one of ${#parts[@]} parts"

# A branch or a tag can move, or come, while this reads. So it asks origin again after each time, until the answer is the one it has read.
came=0 known=''
for round in $(seq 0 10); do
  ask
  moment=$(date -u '+%H:%M:%S UTC on %Y-%m-%d')
  if [ "$now" = "$known" ]; then break; fi
  [ "$round" -lt 10 ] || stop 'the branches moved ten times while this job read, and what came last is not read'
  mapfile -t ids < <(cut -f 1 <<< "$now")
  [ "${#ids[@]}" = "$(wc -l <<< "$now")" ] || stop 'origin does not say where its branches stand'
  have "${ids[@]}"
  git rev-list "${ids[@]}" --not "${tips[@]}" > "$folder/new"
  : > "$folder/read"
  look_at "$folder/new"
  cmp -s "$folder/new" "$folder/read" || stop 'not every commit that came since was read'
  came=$((came + $(wc -l < "$folder/new")))
  objects "$every" "${ids[@]}" --not "${tips[@]}" <<< "$now"
  tips+=("${ids[@]}") known=$now
done
echo "secrets: $came commits came since the parts began, and were read here"
if [ "$revisions" = HEAD ]; then
  echo "secrets: this covers the commit $(git rev-parse HEAD) and all before it, and the name of what was pushed"
else
  # A tag with a message is there twice: itself, and with ^{} the commit that it stands on.
  echo "secrets: this covers the $(grep -vc '\^{}$' <<< "$now") branches, tags and other refs that origin had at $moment, and nothing that came later." \
    "The sha256 of their list (git ls-remote, without HEAD and refs/pull) is $(sha256sum <<< "$now" | cut -c 1-64)"
fi
