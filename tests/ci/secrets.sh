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
#                            came to a branch since, and the files with NUL bytes of all commits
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

if [ "$job" = tips ]; then
  now=$(git rev-parse HEAD)
  if [ "$revisions" = --all ]; then
    there=$(git ls-remote --heads --tags origin)
    now+=$'\n'$(cut -f 1 <<< "$there")
  fi
  now=$(sort -u <<< "$now")
  echo "tips=$(tr '\n' ' ' <<< "$now")" >> "${GITHUB_OUTPUT:-/dev/null}"
  echo "secrets: $(wc -l <<< "$now") commits where a branch stands"
  exit 0
fi
[ "$(git rev-parse --is-shallow-repository)" = false ] || { echo 'a shallow clone hides commits'; exit 1; }

folder=$(mktemp -d)
trap 'rm -rf "$folder"' EXIT
python=$(command -v python3 || command -v python)

look() { # look <so many commits have text, at least> <revisions of git log>...
  local least=$1 rc=0 out seen text
  shift
  out=$(gitleaks git . --no-banner --no-color --redact --log-opts="$* -m --text" 2>&1) || rc=$?
  echo "$out"
  [ "$rc" = 0 ] || { echo 'a secret was found, or gitleaks broke'; exit 1; }

  seen=$(grep -oE '[0-9]+ commits scanned' <<< "$out" | grep -oE '^[0-9]+' || echo 0)
  # It counts only commits with a line of text that it can read, so not a new file mode, a new name, a deleted file or a picture.
  text=$(git log "$@" -m --diff-filter=d --numstat --format='commit %H' |
    awk '$1 == "commit" { commit = $2; next } $1 + $2 > 0 { print commit }' | sort -u | wc -l)
  [ "$text" -ge "$least" ] && [ "$seen" -ge "$text" ] || { echo "gitleaks saw $seen of $text commits with text"; exit 1; }
  echo "secrets: $seen commits read, $(($(git rev-list "$@" --count) - text)) have no text"
}

look_at() { # look_at <least> <file with commits>: these and no others. So many at a time, because Linux limits how long one word is
  local some
  while mapfile -t -n 2500 -u 3 some && [ "${#some[@]}" -gt 0 ]; do
    look "$1" --no-walk=unsorted "${some[@]}"
  done 3< "$2"
}

nul_files() { # nul_files <revisions>...: what holds NUL bytes is read a second time, file by file, without them
  local list count rc=0 out
  mkdir "$folder/blobs"
  list=$("$python" "$lib/blobs.py" "$folder/blobs" "$@") || { echo 'the files with NUL bytes could not be read'; exit 1; }
  count=$(grep -c . <<< "$list" || true)
  out=$(gitleaks dir "$folder/blobs" --no-banner --no-color --redact --verbose \
    --gitleaks-ignore-path "$folder" 2>&1) || rc=$?
  if [ "$rc" != 0 ]; then
    echo "$out"
    grep -oE '[0-9a-f]{40}' <<< "$out" | sort -u | while read -r blob; do grep "^$blob" <<< "$list" || true; done
    echo 'a secret was found in a file with NUL bytes, or gitleaks broke'
    exit 1
  fi
  [ "$(find "$folder/blobs" -type f | wc -l)" = "$count" ] || { echo 'not every file with NUL bytes was written'; exit 1; }
  echo "secrets: $count files with NUL bytes read without them"
}

if [ "$job" = all ]; then
  look 1 "$revisions"
  nul_files "$revisions"
  exit 0
fi

# Every commit behind the tips, to $folder/all. A branch can be gone since, and its commit is asked for by its id then.
read -r -a tips <<< "${TIPS:-}"
[ "${#tips[@]}" -gt 0 ] || stop 'nothing says where the branches stand'
printf '%s\n' "${tips[@]}" | git cat-file --batch-check > "$folder/there"
while read -r tip what _; do
  [ "$what" != missing ] || git fetch -q origin "$tip" || stop "a branch stood at $tip, and this commit cannot be had any more"
done < "$folder/there"
git rev-list "${tips[@]}" | LC_ALL=C sort > "$folder/all"

if [ "$job" = part ]; then
  part=${2:-} share=''
  for n in "${!parts[@]}"; do [ "${parts[n]}" != "$part" ] || share=${shares[n]}; done
  [ -n "$share" ] || stop "no part called $part"
  grep "^$share" "$folder/all" > "$folder/own" || stop "no commit is for $part"
  look_at 1 "$folder/own"
  for file in all own; do sed 's/^/listed\t/' "$folder/$file" > "$folder/$file.listed"; done
  sed 's/^/passed\t/' "$folder/own" > "$folder/own.read"
  said=$(AYW_WHAT=commit "$python" "$lib/which.py" share "$folder/all.listed" "$folder/own.listed" "$folder/own.read" 2>&1) || stop "$said"
  echo "$part=$said" >> "${GITHUB_OUTPUT:-/dev/null}"
  exit 0
fi

[ "${RESULT:-}" = success ] || stop "the parts together ended with '${RESULT:-nothing}'"
all=$(AYW_WHAT=commit "$python" "$lib/which.py" whole "${SAID:-}" "${parts[@]}" 2>&1) || stop "$all"
[ "$(jq -r '.["part-1"][:64]' <<< "$SAID")" = "$(head -c -1 "$folder/all" | sha256sum | cut -c 1-64)" ] ||
  stop 'the parts read another list of commits than the one behind the tips'
echo "secrets: $all behind ${#tips[@]} tips, each read in one of ${#parts[@]} parts"
git rev-list "$revisions" --not "${tips[@]}" > "$folder/new"
echo "secrets: $(wc -l < "$folder/new") commits came since, and are read here"
look_at 0 "$folder/new"
nul_files "$revisions" "${tips[@]}"
