#!/usr/bin/env bash
# Text rules for everything we wrote ourselves. The virtax/ folder keeps virtax's own style.
set -euo pipefail
cd "${1:-$(dirname "${BASH_SOURCE[0]}")/../..}"
bad=0

# Also files that git does not know yet: a check that skips them passes on a fresh fault.
mapfile -t files < <(git ls-files --cached --others --exclude-standard -- ':!virtax' ':!LICENSES')
[ "${#files[@]}" -ge 5 ] || { echo "only ${#files[@]} files seen, the check would prove nothing"; exit 1; }

search() { # search <what it means> <pattern> <files...>: any hit is a fault
  local what=$1 pattern=$2 rc=0
  shift 2
  LC_ALL=C.UTF-8 grep -nIPi -- "$pattern" "$@" /dev/null || rc=$?
  case $rc in
    0) echo "^ $what"; bad=1 ;;
    1) ;;
    *) echo "the search for '$what' broke"; exit 2 ;;
  esac
}

search 'a dash or a curly quote that is not plain ASCII' '[\x{2013}\x{2014}\x{2018}\x{2019}\x{201C}\x{201D}]' "${files[@]}"

# A text file of a round holds what programs said. That stays as it was said, so only the texts that we wrote beside it count.
mapfile -t prose < <(printf '%s\n' "${files[@]}" | grep -E '\.(md|html|txt)$' | grep -v '^tests/ci/' |
  grep -vP '^results/(?!(.*/)?(orders|left-out|summary|import)\.txt$).*\.txt$')
[ "${#prose[@]}" -ge 2 ] || { echo "only ${#prose[@]} text files seen"; exit 1; }
search 'a claim that no test can prove' \
  '\bnobody\b|\bno one else\b|\bnovel\b|\bimpossible\b|no data loss|world.?s first|first ever|first-ever|the first (system|project|tool|entry)\b|the first to\b(?! the last\b)|never been done|seamless|revolutionary' "${prose[@]}"
search "virtax's core is source-available, not open source" 'open[ -]source' "${prose[@]}"

crlf=$(git ls-files --cached --others --exclude-standard --eol -- ':!virtax' ':!LICENSES' | grep -E '^i/[^ ]* +w/(crlf|mixed)' || true)
if [ -n "$crlf" ]; then
  printf '%s\n^ Windows line endings\n' "$crlf"
  bad=1
fi

mapfile -t scripts < <(printf '%s\n' "${files[@]}" | while read -r f; do
  [ -f "$f" ] || continue
  line=''
  IFS= read -r -n 64 line < <(tr -d '\0' < "$f") || true
  # A script that others read in has no "#!". Its first line names the shell for shellcheck instead.
  if [[ $line =~ ^#!.*(/|[[:space:]])(ba)?sh([[:space:]]|$) || $line =~ ^#\ shellcheck\ shell=(ba)?sh$ ]]; then echo "$f"; fi
done)
[ "${#scripts[@]}" -ge 3 ] || { echo "only ${#scripts[@]} shell scripts seen"; exit 1; }
# Another version finds other faults, so only the pinned one may say "clean".
pinned=$(sed -n 's/^shellcheck_version=//p' tests/ci/tools.sh)
have=$(shellcheck --version | sed -n 's/^version: //p')
[ "$have" = "$pinned" ] || { echo "shellcheck here is '$have', pinned is '$pinned' (tests/ci/tools.sh)"; exit 1; }
shellcheck "${scripts[@]}" || bad=1

flows=0
if [ -d .github/workflows ]; then
  actionlint || bad=1
  flows=$(find .github/workflows -name '*.yml' | wc -l)
fi

echo "text: ${#files[@]} files, ${#prose[@]} texts, ${#scripts[@]} scripts, $((flows)) workflows"
exit "$bad"
