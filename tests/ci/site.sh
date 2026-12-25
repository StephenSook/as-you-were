#!/usr/bin/env bash
# The tests of the page (site/): installed from its lock file, type-checked, then every test, none left out.
#   site.sh [root of the repository]           all of it, here
#   site.sh only <names> [root]                the test files that these words name, for a planted fault
#   site.sh part <name>                        one of the parts that run side by side on GitHub: tests-<n>, or one fault
#                                              that selftest.sh plants. The part says what it did in $GITHUB_OUTPUT
#   site.sh whole                              reads what the parts said ($SAID, and $RESULT of them all): each has to
#                                              be there, and their tests have to be as many as there are
#   site.sh parts                              names the parts
# AYW_PREPARE=1 installs the browser's system packages too (it uses sudo).
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
stop() { echo "$1"; exit 1; }
of=4 # so many parts share the tests
parts=() only=() shard=()
for n in $(seq "$of"); do parts+=("tests-$n"); done
parts+=(number types skipped none)

whole() {
  local part said sum=0 all=''
  [ "${RESULT:-}" = success ] || stop "site: the parts together ended with '${RESULT:-nothing}'"
  for part in "${parts[@]}"; do
    said=$(jq -r --arg part "$part" '.[$part] // ""' <<< "${SAID:-}")
    case $part in
      tests-*)
        [[ $said =~ ^([0-9]+)\ of\ ([0-9]+)$ ]] || stop "site: the part $part did not say how many tests it ran: '$said'"
        sum=$((sum + BASH_REMATCH[1]))
        [ "${all:=${BASH_REMATCH[2]}}" = "${BASH_REMATCH[2]}" ] || stop "site: the parts do not agree how many tests there are"
        ;;
      *) [ "$said" = 'found' ] || stop "site: the part $part did not say that its fault was found: '$said'" ;;
    esac
  done
  [ "$sum" -gt 0 ] && [ "$sum" = "$all" ] || stop "site: the parts ran $sum tests of $all"
  echo "site: ${#parts[@]} parts, $sum of $all tests, each planted fault found"
}

root=$here/../..
case ${1:-} in
  parts) printf '%s\n' "${parts[@]}"; exit 0 ;;
  whole)
    [ -d "$root/site" ] || { echo 'site: no site/ folder here yet, so there is nothing to count'; exit 0; }
    whole
    exit 0
    ;;
  only) read -r -a only <<< "$2"; root=${3:-$root} ;;
  part)
    case " ${parts[*]} " in *" ${2:-} "*) ;; *) stop "site: no part called ${2:-}" ;; esac
    if [[ $2 != tests-* ]]; then
      bash "$here/selftest.sh" site "$2"
      echo "$2=found" >> "${GITHUB_OUTPUT:-/dev/null}"
      exit 0
    fi
    shard=("--shard=${2#tests-}/$of")
    ;;
  *) root=${1:-$root} ;;
esac
cd "$root"

if [ ! -d site ]; then
  echo 'site: no site/ folder here yet, so there is nothing to test'
  exit 0
fi
[[ $(node --version) == v22.* ]] || stop "site: Node 22 is needed, this is $(node --version)"
cd site
[ -f package-lock.json ] || stop 'site: no package-lock.json'
npm ci --no-audit --no-fund
if [ "${AYW_PREPARE:-}" = 1 ]; then
  npx --no-install playwright install --with-deps chromium
else
  npx --no-install playwright install chromium
fi
npx --no-install tsc --noEmit || stop 'site: the types do not check'

log=$(mktemp)
list() { # list [what narrows it]: how many tests that are, without the step that builds the page: it alone proves nothing
  npx --no-install playwright test --list "$@" > "$log" || { cat "$log"; stop 'site: the tests cannot be listed'; } >&2
  grep -cE '\.(test|spec)\.ts:[0-9]+' "$log" || true
}
every=$(list)
listed=$(list "${only[@]}" "${shard[@]}")
all=$(sed -n 's/^Total: \([0-9]*\) tests\{0,1\} in .*/\1/p' "$log")
[ "$listed" -gt 0 ] || stop 'site: there is no test'

npm test -- "${only[@]}" "${shard[@]}" 2>&1 | tee "$log" || stop 'site: tests failed'
passed=$(sed -n 's/^ *\([0-9]*\) passed.*/\1/p' "$log")
if grep -qE '^ *[0-9]+ (skipped|flaky|did not run)' "$log"; then stop 'site: a test was skipped, was flaky or did not run'; fi
[ "$passed" = "$all" ] || stop "site: $passed tests passed of $all listed"
[ "${#shard[@]}" = 0 ] || echo "$2=$listed of $every" >> "${GITHUB_OUTPUT:-/dev/null}"
echo "site: $listed tests of $every and the build of the page, all passed"
