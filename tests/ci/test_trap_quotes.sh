#!/usr/bin/env bash
set -euo pipefail

here=$(dirname "$0")/../rounds
folder="a caller's round"
early() { printf '<%s>' early "$@"; }
end() { printf '<%s>' end "$@"; }

# Run only the line that sets the trap. Its local values go away before exit.
check() (
  # shellcheck disable=SC2034 # The trap line reads all three.
  local n=2 out=$folder start=37
  eval "$1"
  unset n out start
  exit 0
)

wanted=(early early end end end)
count=0
failed=0
for file in plain layers worker; do
  while read -r line; do
    [[ $line == 'trap '* && $line == *\$out* && $line == *' EXIT' ]] || continue
    want="<${wanted[count]}><2><$folder><37>"
    if ((count >= 3)); then want+='<up>'; fi
    if ! got=$(check "$line") || [[ $got != "$want" ]]; then
      echo "$file.sh: wanted $want, got $got" >&2
      failed=1
    fi
    count=$((count + 1))
  done < "$here/$file.sh"
done
[[ $failed == 0 && $count == 5 ]]
echo "All five traps passed the right arguments."
