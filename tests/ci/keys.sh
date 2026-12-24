#!/usr/bin/env bash
# keys.sh <key file> <folder of a round>: is a line of the server's key in any file that the round left?
# It first plants a line of the key, as text and compressed, and sees the search find both: a search that
# found nothing before it was proved says nothing. It never prints the key.
#   exit 0   no line of the key is in the folder
#   exit 1   it is, and the files are named
#   exit 2   the search could not be done or did not find what was planted
set -uo pipefail
[ $# = 2 ] || { echo 'usage: keys.sh <key file> <folder>'; exit 2; }
key=$1 folder=$2
stop() { echo "keys: $1"; exit 2; }
[ -r "$key" ] || stop 'cannot read the key file'
[ -d "$folder" ] || stop "there is no folder $folder"
work=$(mktemp -d) || stop 'no folder to work in'
trap 'rm -rf "$work"' EXIT
# The lines of a key that belong to this key only: not the marks, not short ends, and not the first line
# of an OpenSSH key, which every such key begins with. A key of one line is that line.
tr -d '\r' < "$key" | awk '!/^-----/ && length($0) >= 20 && !/^b3BlbnNzaC1rZXktdjEA/' > "$work/lines"
[ -s "$work/lines" ] || stop 'the key file holds no line that could be searched for'

search() { # search <folder>: names each file that holds one of the lines, plain or compressed
  local file rc
  find "$1" -type f -print0 > "$work/files" || return 2
  [ -s "$work/files" ] || return 2
  while IFS= read -r -d '' file; do
    zcat -f -- "$file" > "$work/content" 2> /dev/null || return 2
    rc=0
    grep -aqF -f "$work/lines" "$work/content" || rc=$?
    case $rc in
      0) printf '%s\n' "${file#"$1"/}" ;;
      1) ;;
      *) return 2 ;;
    esac
  done < "$work/files"
}

mkdir "$work/planted"
{ echo 'a log line'; printf 'sshd: %s end\n' "$(head -n 1 "$work/lines")"; } > "$work/planted/console.txt"
gzip -c "$work/planted/console.txt" > "$work/planted/journal.gz"
planted=$(search "$work/planted") || stop 'the search does not run'
[ "$(grep -c -x -e console.txt -e journal.gz <<< "$planted")" = 2 ] || stop 'the search did not find the planted line'

found=$(search "$folder") || stop "$folder: it holds no file, or one that cannot be read"
if [ -n "$found" ]; then
  echo "keys: a line of the key is in: $(tr '\n' ' ' <<< "$found")"
  exit 1
fi
echo "keys: the planted line was found, and no line of the key is in $(tr -cd '\0' < "$work/files" | wc -c) files of $folder"
