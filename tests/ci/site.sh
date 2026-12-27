#!/usr/bin/env bash
# The tests of the page (site/): installed from its lock file, type-checked, then every test, none left out.
#   site.sh [root of the repository]           all of it, here
#   site.sh only <names> [root]                the test files that these words name, for a planted fault
#   site.sh part <name>                        one of the parts that run side by side on GitHub: tests-<n>, or one fault
#                                              that selftest.sh plants. The part says what it did in $GITHUB_OUTPUT
#   site.sh whole                              reads what the parts said ($SAID, and $RESULT of them all): each has to
#                                              be there, and their tests have to be as many as there are
#   site.sh parts                              names the parts
#   site.sh shares [root]                      each test file, and the part that runs it
#   site.sh step <seconds> <name> <command...> runs one command as a step with a limit, for selftest.sh
# AYW_PREPARE=1 installs the browser's system packages too (it uses sudo). GitHub's computers have them. All that this added there were
#              fonts for other alphabets, and when the mirror of the packages was slow it took four minutes, without a word.
# AYW_ALOUD    the number of an open file that is told of each step too. selftest.sh keeps back what this prints, and there a step
#              that never ends would say nothing.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
stop() { echo "$1"; exit 1; }
# Playwright can share out tests by their number alone. A few of these take a hundred times as long as the others, so two parts of four
# took 6 to 8 minutes, and one of them once met the end of its job. So a part is a list of files, by the time that all tests of a file
# take together on GitHub, in seconds, as measured on 27 December 2026. The last part has each file that is not named here (306),
# so a new one needs no word. `whole` counts whether a test is left out.
shares=(
  'corner kernel'               # 279 + 52
  'ways folder moving recovery' # 264 + 23 + 15 + 15
  'recorded'                    # 362
  'zoom road'                   # 142 + 142
  'stage tilt tape'             # 125 + 106 + 70
)
of=$((${#shares[@]} + 1))
parts=() only=() share=()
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

files_of() { # files_of <n>: the test files of this part, as their paths in site/
  local name files=() words=() own=() named=()
  shopt -s nullglob
  cd "$root/site"
  files=(tests/*.spec.ts tests/*.test.ts)
  read -r -a words <<< "${shares[*]}"
  for name in "${words[@]}"; do
    [ -f "tests/$name.spec.ts" ] || stop "site: a part names tests/$name.spec.ts, and there is no such file"
    named+=("tests/$name.spec.ts")
  done
  if [ "$1" -lt "$of" ]; then
    read -r -a own <<< "${shares[$1 - 1]}"
    for name in "${own[@]}"; do echo "tests/$name.spec.ts"; done
  else
    for name in "${files[@]}"; do case " ${named[*]} " in *" $name "*) ;; *) echo "$name" ;; esac; done
  fi
}

# No step may wait for ever without a word. Playwright has no limit for a browser that does not end, and on 27 December 2026 a part of
# this was silent for ten minutes, until GitHub ended its job. So each step says that it begins and that it is over, and has a limit. One
# that passes it is ended here, and what still ran then is named.
exec 3>&1
say() { echo "site: $1" >&3; [ -z "${AYW_ALOUD:-}" ] || echo "site: $1" >&"$AYW_ALOUD"; }
group=''
trap '[ -z "$group" ] || kill -KILL -- "-$group" 2> /dev/null || true' EXIT
trap 'exit 130' INT TERM HUP
step() { # step <seconds> <what it is> <command...>
  local most=$1 what=$2 from=$SECONDS rc=0
  shift 2
  # Whatever came before, the job of GitHub is not to end first: it would not say in which step.
  [ "$most" -le $((last - SECONDS)) ] || most=$((last > SECONDS ? last - SECONDS : 0))
  say "$what: begins, at most $most s"
  # In a group of its own, so that it can be ended with all that it started.
  set -m
  "$@" < /dev/null &
  group=$!
  set +m
  while kill -0 "$group" 2> /dev/null; do
    if [ $((SECONDS - from)) -ge "$most" ]; then
      say "$what: NO END after $most s. What still ran, with its age in seconds:"
      say "$(ps -eo pid,ppid,etimes,stat,args 2> /dev/null | awk '/npm|node|chrom|apt|dpkg|sleep/ && !/awk/' | cut -c1-180 | tail -40)"
      kill -TERM -- "-$group" 2> /dev/null || true # ignored: it can have ended just now
      sleep 2
      kill -KILL -- "-$group" 2> /dev/null || true # ignored: as a rule all of it is gone by then
      wait "$group" 2> /dev/null || true # ignored: it did not end well, and that is said
      group=''
      return 124
    fi
    sleep 0.2
  done
  wait "$group" || rc=$?
  group=''
  say "$what: over after $((SECONDS - from)) s, exit $rc"
  return "$rc"
}

root=$here/../..
# In seconds: for the tests, when all of them run here, and until the end of the last step. A job of GitHub has 600, and needs up to 30 before this.
most=2400 last=4000
case ${1:-} in
  parts) printf '%s\n' "${parts[@]}"; exit 0 ;;
  whole)
    [ -d "$root/site" ] || { echo 'site: no site/ folder here yet, so there is nothing to count'; exit 0; }
    whole
    exit 0
    ;;
  shares)
    root=${2:-$root}
    for n in $(seq "$of"); do
      its=$(files_of "$n") || stop "$its"
      while read -r name; do [ -z "$name" ] || echo "tests-$n $name"; done <<< "$its"
    done
    exit 0
    ;;
  step) shift; step "$@" || stop "site: $2 did not end well"; exit 0 ;;
  only) read -r -a only <<< "$2"; root=${3:-$root} most=240 last=550 ;;
  part)
    case " ${parts[*]} " in *" ${2:-} "*) ;; *) stop "site: no part called ${2:-}" ;; esac
    if [[ $2 != tests-* ]]; then
      bash "$here/selftest.sh" site "$2"
      echo "$2=found" >> "${GITHUB_OUTPUT:-/dev/null}"
      exit 0
    fi
    its=$(files_of "${2#tests-}") || stop "$its"
    mapfile -t share < <(sed 's/\./\\./g; s/$/$/' <<< "$its")
    most=420 last=550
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
step 120 'the pinned tools' npm ci --no-audit --no-fund || stop 'site: the tools cannot be installed'
step 60 'the types' npx --no-install tsc --noEmit || stop 'site: the types do not check'

log=$(mktemp)
list() { # list [what narrows it]: how many tests that are, without the step that builds the page: it alone proves nothing
  step 60 'the list of the tests' npx --no-install playwright test --list "$@" > "$log" || { cat "$log"; stop 'site: the tests cannot be listed'; } >&2
  grep -cE '\.(test|spec)\.ts:[0-9]+' "$log" || true
}
every=$(list)
listed=$(list "${only[@]}" "${share[@]}")
all=$(sed -n 's/^Total: \([0-9]*\) tests\{0,1\} in .*/\1/p' "$log")
[ "$listed" -gt 0 ] || stop 'site: there is no test'

# Only now, so that a fault which is found before needs no download.
prepare=()
[ "${AYW_PREPARE:-}" != 1 ] || prepare=(--with-deps)
step 180 'the browser' npx --no-install playwright install "${prepare[@]}" chromium || stop 'site: the browser cannot be installed'

# shellcheck disable=SC2016 # the inner shell reads them
step "$most" 'the tests' bash -o pipefail -c 'npm test -- "$@" 2>&1 | tee "$0"' "$log" "${only[@]}" "${share[@]}" || {
  [ $? != 124 ] || say "the last test that ended:$(grep -aE '^ +[^ ]+ +[0-9]+ \[' "$log" | tail -1)"
  stop 'site: tests failed'
}
passed=$(sed -n 's/^ *\([0-9]*\) passed.*/\1/p' "$log")
if grep -qE '^ *[0-9]+ (skipped|flaky|did not run)' "$log"; then stop 'site: a test was skipped, was flaky or did not run'; fi
[ "$passed" = "$all" ] || stop "site: $passed tests passed of $all listed"
[ "${#share[@]}" = 0 ] || echo "$2=$listed of $every" >> "${GITHUB_OUTPUT:-/dev/null}"
echo "site: $listed tests of $every and the build of the page, all passed"
