#!/usr/bin/env bash
# rounds-count.sh <folder> <how many> <name of a round folder> <program that counts a round...>
# What the fresh runners of .github/workflows/rounds.yml brought: red unless there are exactly so many
# round folders under <folder> and the program ends with 0 on each. A runner that brought nothing, or two
# rounds, is red: nothing is counted that did not happen.
set -euo pipefail
[ $# -ge 4 ] || { echo 'usage: rounds-count.sh <folder> <how many> <name of a round folder> <program...>'; exit 2; }
dir=$1 wanted=$2 name=$3
shift 3
[[ $wanted =~ ^[1-9][0-9]?$ ]] || { echo "rounds-count: how many is 1 to 99, not $wanted"; exit 2; }
folders=()
if [ -d "$dir" ]; then
  found=$(find "$dir" -type d -name "$name" -prune) || { echo "rounds-count: cannot read $dir"; exit 2; }
  [ -z "$found" ] || mapfile -t folders < <(sort <<< "$found")
fi
if [ ${#folders[@]} != "$wanted" ]; then
  echo "rounds-count: $wanted rounds were started, and ${#folders[@]} round folders came back"
  exit 1
fi
bad=()
for folder in "${folders[@]}"; do
  rc=0
  "$@" "$folder" || rc=$?
  [ "$rc" = 0 ] || bad+=("${folder#"$dir"/} ended with $rc")
done
echo "rounds-count: ${#folders[@]} rounds, $((${#folders[@]} - ${#bad[@]})) as they have to be, ${#bad[@]} not"
[ ${#bad[@]} = 0 ] || { printf 'rounds-count: %s\n' "${bad[@]}"; exit 1; }
