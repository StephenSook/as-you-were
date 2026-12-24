#!/usr/bin/env bash
# Shared by check.sh and twins.sh: the bounds of every search, and how a run of
# the model checker is read. Sourced, not run.
#
# TLA_JAR   the TLC jar: tla2tools.jar of release v1.7.4 of the TLA+ tools
#           (TLC 2.19), github.com/tlaplus/tlaplus/releases/tag/v1.7.4. Its hash
#           is pinned below. That file has not changed since August 2024; the
#           file of release 1.8.0 is replaced with every build of its makers.
# STATES    where TLC keeps its states and its output (default: a new temp folder)
# WORKERS   threads of one search (default 4)
# HEAP      Java heap of one search (default 8g)
# LIMIT     seconds one search may take (default 900). A search that is cut off
#           is INCOMPLETE. It is never a pass.
# BEFORE    a command that runs before every search, for a server that is
#           shared: it can hold a search back until the server is free
#
# LIST      when set, a script only prints the names of its searches
#
# Every search runs with the lowest priority, so that it yields to other work.

set -uo pipefail

JAR_SHA256=936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
WORKERS=${WORKERS:-4}
HEAP=${HEAP:-8g}
LIMIT=${LIMIT:-900}

# start <word given or empty> <result file>: opens a run of a script
start() {
  only=$1
  ran=0
  bad=0
  if [ -n "${LIST:-}" ]; then out=/dev/null; return; fi
  setup
  out=${RESULT:-$STATES/$2}
  : > "$out"
}
say() { [ -n "${LIST:-}" ] || echo "$*" | tee -a "$out"; }
# wanted <name>: is this search asked for? In a listing it is only named.
# The word given may be several words with commas between them: any of them.
wanted() {
  local word hit=
  while IFS= read -r -d , word; do
    [[ $1 != *"$word"* ]] || hit=1
  done <<< "${only:-},"
  [ -n "$hit" ] || return 1
  ran=$((ran + 1))
  [ -z "${LIST:-}" ] || { echo "$1"; return 1; }
}
# finish <good words> <bad words>: a word that names no search is a fault, not a pass
finish() {
  [ -z "${LIST:-}" ] || exit 0
  [ "$ran" -gt 0 ] || { say "# NOT GREEN: no search has the word $only in its name"; exit 2; }
  if [ "$bad" = 0 ]; then say "# $1"; else say "# NOT GREEN: $2"; fi
  exit "$bad"
}

setup() {
  [ -n "${TLA_JAR:-}" ] || { echo "set TLA_JAR to tla2tools.jar"; exit 2; }
  [ -s "$TLA_JAR" ] || { echo "TLA_JAR is not a file"; exit 2; }
  local sum
  sum=$(sha256sum "$TLA_JAR" | cut -d' ' -f1)
  [ "$sum" = "$JAR_SHA256" ] || { echo "the TLC jar is not the pinned one: $sum"; exit 2; }
  STATES=${STATES:-$(mktemp -d)}
  mkdir -p "$STATES"
  # A search runs inside this folder of the models. Paths that were given from
  # another place must still hold there.
  STATES=$(cd "$STATES" && pwd)
  TLA_JAR=$(cd "$(dirname "$TLA_JAR")" && pwd)/$(basename "$TLA_JAR")
}

# The bounds. One name, one set of numbers, used by both scripts, so that a
# broken version is always tried inside bounds that the right version passed.
#   Doors:   MaxEpoch MaxAns Raw MaxFail MaxLate Mode Who Back
#   OneWay2: MaxTerm MaxLog MaxFail Late Constraint
bounds() {
  local both='{"l2","nb"}'
  case $1 in
    doors-two)     echo "2 2 {2} 1 0 strict $both {}" ;;
    doors-three)   echo "3 1 {1} 0 0 strict $both {}" ;;
    doors-3loss)   echo "3 1 {1} 1 0 strict $both {}" ;;
    doors-ident)   echo "3 1 {} 0 0 strict $both {}" ;;
    doors-late)    echo "2 0 {} 0 1 strict $both {}" ;;
    doors-loss)    echo "2 1 {1} 2 0 strict $both {}" ;;
    doors-back)    echo '3 1 {1} 0 0 strict {"nb"} {"old"}' ;;
    doors-keep)    echo "2 2 {} 0 0 keep $both {}" ;;
    log-turns)     echo '3 2 0 TRUE Turns' ;;
    log-story)     echo '3 3 2 TRUE Story' ;;
    log-allback)   echo '2 2 4 TRUE AllBack' ;;
    log-alone)     echo '2 2 2 FALSE Alone' ;;
    # the three below do not end in a quarter of an hour: long.sh runs them
    doors-all3)    echo "3 1 {1} 0 0 strict $both {\"old\"}" ;;
    doors-deep)    echo "3 2 {2} 0 0 strict $both {}" ;;
    log-turns-fail) echo '3 2 1 FALSE Turns' ;;
    *) echo "no bounds named $1" >&2; exit 2 ;;
  esac
}

covers() {
  case $1 in
    doors-two)   echo 'one machine, the first Linux, both doors racing for ONE new owner number; 2 answers (the second without identity); one memory may be lost at any time; every order of every step, a crash or hang at every point' ;;
    doors-three) echo 'the same with TWO new owner numbers, so one door after the other, and a door that was refused tries again; 1 answer, without identity, so Once has nothing to look at here; no memory lost' ;;
    doors-3loss) echo 'the same, and one memory may be lost at any time' ;;
    doors-ident) echo 'two new owner numbers with 1 answer that HAS an identity, so here Once is at work and AtMostTwice has nothing to look at; no memory lost' ;;
    doors-late)  echo 'the votes alone (no answer, no save) with one write that lands late after its writer went on over a new connection; no memory lost' ;;
    doors-loss)  echo 'both doors racing for one new owner number while up to TWO memories are lost at any time; 1 answer, without identity' ;;
    doors-back)  echo 'the owner that was refused may come back: it claims a higher number and goes on from its own stopped copy. Only the neighbour and that owner claim, the second Linux does not; two new owner numbers, 1 answer, without identity; no memory lost' ;;
    doors-all3)  echo 'all three writers: both doors, and the refused owner that may come back; two new owner numbers, 1 answer, without identity; no memory lost' ;;
    doors-keep)  echo 'a keep machine: its own second Linux takes it without a vote, the neighbour never does; 2 answers' ;;
    log-turns)   echo 'control log, 3 terms, leaders propose while a log holds fewer than 2 entries (each won term adds one entry on top), NO failure, servers a and c lead in turn, b only lends its memory; here a lane must be cut' ;;
    log-story)   echo 'control log, 3 terms, leaders propose while a log holds fewer than 3 entries (each won term adds one on top), 2 failures, ONE story: a leads, crashes with a write on its way, comes back, leads again, loses power, then c leads' ;;
    log-allback) echo 'control log, 2 terms, leaders propose while a log holds fewer than 2 entries (each won term adds one on top), 4 failures, ONE story: a leads, all three crash, only b comes back with an empty memory, c may lose its power' ;;
    doors-deep)  echo 'two new owner numbers together with 2 answers (the second without identity); no memory lost' ;;
    log-turns-fail) echo 'control log, 3 terms, leaders propose while a log holds fewer than 2 entries (each won term adds one on top), ONE failure of any kind at any time (no late write), servers a and c lead in turn: a cut together with a crash' ;;
    log-alone)   echo 'control log, 2 terms, leaders propose while a log holds fewer than 2 entries (each won term adds one on top), 2 failures, ONE story: a leads, a and b crash, c goes on alone' ;;
  esac
}

# cfg <name> <bounds name> <V> <lines to check...>: writes $STATES/<name>/run.cfg
cfg() {
  local name=$1 b=$2 v=$3
  shift 3
  mkdir -p "$STATES/$name"
  # shellcheck disable=SC2046 # the bounds are words
  set -- $(bounds "$b") -- "$@"
  {
    echo 'SPECIFICATION Spec'
    echo 'CONSTANTS'
    case $b in
      doors-*)
        printf ' m1 = m1\n m2 = m2\n m3 = m3\n Mem = {m1, m2, m3}\n'
        printf ' MaxEpoch = %s\n MaxAns = %s\n Raw = %s\n MaxFail = %s\n MaxLate = %s\n Mode = "%s"\n Who = %s\n Back = %s\n' "$1" "$2" "$3" "$4" "$5" "$6" "$7" "$8"
        printf ' V = "%s"\nSYMMETRY Symm\n' "$v"
        shift 9 ;;
      log-*)
        printf ' None = None\n Server = {"a", "b", "c"}\n'
        printf ' MaxTerm = %s\n MaxLog = %s\n MaxFail = %s\n Late = %s\n V = "%s"\nCONSTRAINT %s\n' "$1" "$2" "$3" "$4" "$v" "$5"
        shift 6 ;;
    esac
    echo 'CHECK_DEADLOCK FALSE'
    printf '%s\n' "$@"
  } > "$STATES/$name/run.cfg"
}

# run <name> <module>: one search. Sets rc, secs, made, distinct, left, depth, sofar.
# shellcheck disable=SC2034 # read by the scripts that source this file
run() {
  local name=$1 module=$2 t0 line
  [ -z "${BEFORE:-}" ] || $BEFORE
  t0=$(date +%s)
  rc=0
  (cd "$here" && timeout "$LIMIT" nice -n 19 java -XX:+UseParallelGC "-Xmx$HEAP" -cp "$TLA_JAR" tlc2.TLC \
    -workers "$WORKERS" -metadir "$STATES/$name/meta" \
    -config "$STATES/$name/run.cfg" "$module.tla" > "$STATES/$name/out.txt" 2>&1) || rc=$?
  secs=$(( $(date +%s) - t0 ))
  rm -rf "$STATES/$name/meta"
  # TLC prints this line once, at the end of a search that it was not cut off in.
  line=$(grep -E '^[0-9]+ states generated, [0-9]+ distinct states found, [0-9]+ states left on queue\.$' "$STATES/$name/out.txt" | tail -1)
  made=$(cut -d' ' -f1 <<< "$line")
  distinct=$(cut -d' ' -f4 <<< "$line")
  left=$(cut -d' ' -f8 <<< "$line")
  # ignored: a search that was cut off has no such line, and the depth then stays empty
  depth=$(grep -oE 'depth of the complete state graph search is [0-9]+' "$STATES/$name/out.txt" | grep -oE '[0-9]+$' || true)
  # where a search stood when it was cut off
  sofar=$(grep 'distinct states found' "$STATES/$name/out.txt" | tail -1 | sed 's/^Progress([0-9]*) at [^:]*:[0-9]*:[0-9]*: //')
}

# A search to the end: no error, an empty queue, and the bounds and the number
# of states that pins.txt holds under this name. A finished search finds the
# same number of states on every run. So a search that ran inside other bounds,
# or over another model, does not pass with the old words.
#   verdict_clean <name of the run> <bounds name>
verdict_clean() {
  local name=$1 b=$2 want
  if [ "$rc" = 124 ] || [ "$rc" = 137 ]; then echo INCOMPLETE; return; fi
  if [ "$rc" = 0 ] && grep -q '^Model checking completed. No error has been found.$' "$STATES/$name/out.txt" \
     && [ "${distinct:-0}" -gt 0 ] && [ "${left:-1}" = 0 ]; then
    # ignored: no such line in pins.txt is an answer of its own, UNPINNED
    want=$(grep -F -x "$name | $(bounds "$b") | $distinct" "$here/pins.txt" || true)
    if [ -n "$want" ]; then echo PASS; else echo UNPINNED; fi
    return
  fi
  echo FAIL
}

# A broken version, or a state that must be reachable: TLC names the rule and
# gives the steps that break it.
verdict_broken() {
  local name=$1 rule=$2 steps
  if [ "$rc" = 124 ] || [ "$rc" = 137 ]; then echo INCOMPLETE; return; fi
  # ignored: grep ends with 1 when it counts no line, and 0 lines is NOT-CAUGHT below
  steps=$(grep -c '^State [0-9]*: ' "$STATES/$name/out.txt" || true)
  if { [ "$rc" = 12 ] || [ "$rc" = 13 ]; } && grep -qE "^Error: (Invariant|Action property) $rule is violated\.$" "$STATES/$name/out.txt" && [ "$steps" -ge 2 ]; then
    echo "CAUGHT $steps"; return
  fi
  echo 'NOT-CAUGHT 0'
}
