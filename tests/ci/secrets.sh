#!/usr/bin/env bash
# Looks for keys in every commit. gitleaks leaves merge commits out unless it is told to look (-m).
# A run of GitHub for a branch or a pull request reads the history of its own commit: every branch has its
# own run, and one branch's finding must not turn all others red. The run on main, and a run by hand, read
# every branch.
#   secrets.sh [folder]      reads everything by itself
# With each branch there is more to read, and one job of GitHub came to its limit with it. So there it is shared out:
#   secrets.sh tips          the commits where the branches stand now. The parts begin at different times, and all have to go by one list
#   secrets.sh part <name>   reads the commits of one part, of all that are behind the tips ($TIPS), and says which ones it read
#   secrets.sh whole         each of these commits has to be read in exactly one part ($SAID, and $RESULT of them all). It reads what
#                            came to a branch since, and the files with NUL bytes of all commits, until no branch has moved while it
#                            read. Its last line says which state of the branches that is
#   secrets.sh parts         names the parts
set -euo pipefail
lib=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
stop() { echo "secrets: $1"; exit 1; }
# A commit belongs to a part by the first digit of its id, so it stays there whatever else comes. These four had 2.8 to 3.0 GB each to read
# on 28 December 2026.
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

standing() { # where all branches stand now, as origin has them. The run of one branch has its own commit alone
  if [ "$revisions" = HEAD ]; then
    printf '%s\tHEAD\n' "$(git rev-parse HEAD)"
  else
    git ls-remote --heads --tags origin
  fi
}

if [ "$job" = tips ]; then
  now=$(standing)
  now=$({ git rev-parse HEAD; cut -f 1 <<< "$now"; } | sort -u)
  echo "tips=$(tr '\n' ' ' <<< "$now")" >> "${GITHUB_OUTPUT:-/dev/null}"
  echo "secrets: $(wc -l <<< "$now") commits where a branch stands"
  exit 0
fi
[ "$(git rev-parse --is-shallow-repository)" = false ] || { echo 'a shallow clone hides commits'; exit 1; }

folder=$(mktemp -d)
trap 'rm -rf "$folder"' EXIT
python=$(command -v python3 || command -v python)

with_text=0
look() { # look <revisions of git log>...: gitleaks reads these commits, and has to see each one with text. $with_text counts those
  local rc=0 out seen text
  out=$(gitleaks git . --no-banner --no-color --redact --log-opts="$* -m --text" 2>&1) || rc=$?
  echo "$out"
  [ "$rc" = 0 ] || { echo 'a secret was found, or gitleaks broke'; exit 1; }

  # It ends with 0 also when the git that it started could not read a commit.
  if grep -qwE 'ERR|FTL' <<< "$out"; then echo 'gitleaks met an error'; exit 1; fi

  seen=$(grep -oE '[0-9]+ commits scanned' <<< "$out" | grep -oE '^[0-9]+' || true)
  [[ $seen =~ ^[0-9]+$ ]] || { echo 'gitleaks did not say how many commits it saw'; exit 1; }
  # It counts a commit when a file in it has a changed line, and with --text a file that git takes for binary has lines too. A new file
  # mode, a new name, an empty file and a deleted file have none. (The numbers of --numstat do not do: they leave binary files out.)
  text=$(git log "$@" -m --text -p -U0 --diff-filter=d --format='commit %H' |
    { LC_ALL=C grep -aE '^(commit [0-9a-f]{40}$|@@ )' || [ $? = 1 ]; } |
    awk '$1 == "commit" { commit = $2; next } !(commit in had) { had[commit]; n++ } END { print n + 0 }')
  [ "$seen" = "$text" ] || { echo "gitleaks saw $seen of $text commits with text"; exit 1; }
  with_text=$((with_text + text))
  echo "secrets: $seen commits read, $(($(git rev-list "$@" --count) - text)) have no text"
}

look_at() { # look_at <file with commits>: these and no others. Each one that was read is added to $folder/read
  local some
  # So many at a time, because Linux limits how long one word is.
  while mapfile -t -n 2500 -u 3 some && [ "${#some[@]}" -gt 0 ]; do
    look --no-walk=unsorted "${some[@]}"
    printf '%s\n' "${some[@]}" >> "$folder/read"
  done 3< "$1"
}

nul_files() { # nul_files <revisions>...: what holds NUL bytes in any commit behind them is read a second time, without these bytes
  local into list count bytes seen rc=0 out
  into=$(mktemp -d "$folder/blobs.XXXXXX")
  list=$("$python" "$lib/blobs.py" "$into" "$@") || { echo 'the files with NUL bytes could not be read'; exit 1; }
  count=$(grep -c . <<< "$list" || true)
  out=$(gitleaks dir "$into" --no-banner --no-color --redact --verbose \
    --gitleaks-ignore-path "$folder" 2>&1) || rc=$?
  if [ "$rc" != 0 ]; then
    echo "$out"
    grep -oE '[0-9a-f]{40}' <<< "$out" | sort -u | while read -r blob; do grep "^$blob" <<< "$list" || true; done
    echo 'a secret was found in a file with NUL bytes, or gitleaks broke'
    exit 1
  fi
  if grep -qwE 'ERR|FTL' <<< "$out"; then echo "$out"; echo 'gitleaks met an error'; exit 1; fi
  [ "$(find "$into" -type f | wc -l)" = "$count" ] || { echo 'not every file with NUL bytes was written'; exit 1; }
  # It passes over a file that it takes for a program or an archive, without a word. So it has to have read as much as was written.
  bytes=$(find "$into" -type f -exec cat {} + | wc -c)
  seen=$(grep -oE 'scanned ~[0-9]+ bytes' <<< "$out" | grep -oE '[0-9]+' || true)
  [ "$seen" = "$((bytes))" ] || { echo "gitleaks read ${seen:-nothing} of $((bytes)) bytes in the files with NUL bytes"; exit 1; }
  echo "secrets: $count files with NUL bytes read without them"
}

if [ "$job" = all ]; then
  look "$revisions"
  [ "$with_text" -gt 0 ] || stop 'no commit has text'
  nul_files "$revisions"
  if [ "$revisions" = HEAD ]; then
    echo "secrets: this covers the commit $(git rev-parse HEAD) and all before it"
  else
    echo "secrets: this covers the $(git for-each-ref | wc -l) branches and tags of this clone, as they stand in it"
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
  grep "^$share" "$folder/all" > "$folder/own" || stop "no commit is for $part"
  look_at "$folder/own"
  for file in all own; do sed 's/^/listed\t/' "$folder/$file" > "$folder/$file.listed"; done
  # What was read is held against what is to be read, so a commit that no scan came to is missed here.
  sed 's/^/passed\t/' "$folder/read" > "$folder/passed"
  said=$(AYW_WHAT=commit "$python" "$lib/which.py" share "$folder/all.listed" "$folder/own.listed" "$folder/passed" 2>&1) ||
    stop "not every commit of $part was read: $said"
  [ "$with_text" -gt 0 ] || stop "no commit of $part has text"
  echo "$part=$said" >> "${GITHUB_OUTPUT:-/dev/null}"
  exit 0
fi

[ "${RESULT:-}" = success ] || stop "the parts together ended with '${RESULT:-nothing}'"
all=$(AYW_WHAT=commit "$python" "$lib/which.py" whole "${SAID:-}" "${parts[@]}" 2>&1) || stop "$all"
[ "$(jq -r '.["part-1"][:64]' <<< "$SAID")" = "$(head -c -1 "$folder/all" | sha256sum | cut -c 1-64)" ] ||
  stop 'the parts read another list of commits than the one behind the tips'
echo "secrets: $all behind ${#tips[@]} tips, each read in one of ${#parts[@]} parts"

# A branch can move while this reads what came to another one. So it asks origin again after each time, until there is nothing new.
came=0
for round in $(seq 0 10); do
  now=$(standing) || stop 'origin does not say where its branches stand'
  moment=$(date -u '+%H:%M:%S UTC on %Y-%m-%d')
  mapfile -t ids < <(cut -f 1 <<< "$now")
  [ -n "$now" ] && [ "${#ids[@]}" = "$(wc -l <<< "$now")" ] || stop 'origin does not say where its branches stand'
  have "${ids[@]}"
  git rev-list "${ids[@]}" --not "${tips[@]}" > "$folder/new"
  if [ "$round" -gt 0 ] && [ ! -s "$folder/new" ]; then break; fi
  [ "$round" -lt 10 ] || stop 'the branches moved ten times while this job read, and what came last is not read'
  : > "$folder/read"
  look_at "$folder/new"
  cmp -s "$folder/new" "$folder/read" || stop 'not every commit that came since was read'
  came=$((came + $(wc -l < "$folder/new")))
  tips+=("${ids[@]}")
  nul_files "${tips[@]}"
done
echo "secrets: $came commits came since the parts began, and were read here"
if [ "$revisions" = HEAD ]; then
  echo "secrets: this covers the commit ${ids[0]} and all before it"
else
  echo "secrets: this covers the ${#ids[@]} branches and tags that origin had at $moment, and nothing that came later. The sha256 of their list" \
    "(git ls-remote --heads --tags) is $(sha256sum <<< "$now" | cut -c 1-64)"
fi
