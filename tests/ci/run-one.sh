#!/usr/bin/env bash
# run-one.sh <test program> [arguments]: cargo runs every test program through this (suite.sh sets it as
# cargo's runner). A program counts only when the summary of all the tests it started stands at its end: a
# test that ends the program with 0 leaves none. A test may run its own program again, and that run prints
# a summary too, so the first line that starts and the last summary are the program's own. Their counts are
# added to the file named in AYW_TALLY as "passed ignored failed".
set -uo pipefail
program=$1
# A list of names runs no test, and rustdoc's programs for the examples in documentation print no summary
# of their own (cargo's words for them say whether they ran).
case " ${*:2} " in *' --list '*) exec "$@" ;; esac
case $program in *rustdoctest*) exec "$@" ;; esac
out=$(mktemp)
"$@" | tee "$out"
rc=${PIPESTATUS[0]}
# A program with a main of its own has no summary. It counts when it says ok for as many tests as the list says.
own=$(awk -F '\t' -v p="$(basename -- "$program")" '{ n = p; sub(/-[0-9a-f]+$/, "", n) } $1 == n { print $2 }' \
  "$(dirname -- "${BASH_SOURCE[0]}")/virtax-own-main.txt")
if [ -n "$own" ]; then
  said=$(grep -a -c -E '^test [^ ]+ \.\.\. ok$' "$out")
  rm -f -- "$out"
  if [ "$rc" = 0 ] && [ "$said" = "$own" ]; then
    printf '%s 0 0\n' "$own" >> "$AYW_TALLY" || rc=1
  else
    echo "run-one: $program said ok for $said of its $own tests, and ended with $rc"
    [ "$rc" != 0 ] || rc=1
  fi
  exit "$rc"
fi
started=$(grep -a -m 1 -E '^running [0-9]+ tests?$' "$out" | awk '{ print $2 }')
sum=$(grep -a -E '^test result: ' "$out" | tail -n 1 |
  sed -n 's/^test result: [a-zA-Z]*\. \([0-9]*\) passed; \([0-9]*\) failed; \([0-9]*\) ignored; \([0-9]*\) measured.*/\1 \2 \3 \4/p')
rm -f -- "$out"
read -r passed failed ignored measured <<< "$sum"
if [ -z "$started" ] || [ -z "$sum" ] || [ $((passed + failed + ignored + measured)) != "$started" ]; then
  echo "run-one: $program ended without its summary (${started:-no} tests started)"
  [ "$rc" != 0 ] || rc=1
else
  printf '%s %s %s\n' "$passed" "$ignored" "$failed" >> "$AYW_TALLY" || rc=1
fi
exit "$rc"
