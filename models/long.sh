#!/usr/bin/env bash
# long.sh: the two searches of the right version that do not end in a quarter
# of an hour. Made to run detached for a night, one search after the other:
#
#   nohup bash models/long.sh > /dev/null 2>&1 < /dev/null &
#
# For each search it writes one line into $STATES/long.txt, and when all are
# over one word per search into $STATES/END:
#   COMPLETE  no error, empty queue: the search covers its bounds
#   ERROR     the model checker broke a rule, or broke itself: read the output
#   GAVE UP   cut off after LIMIT seconds (default 8 hours), or because less
#             than MIN_FREE_GB (default 40) of disk were free. Not a result.
#
# Needs TLA_JAR and STATES (a folder on a disk with room). See lib.sh for
# WORKERS, HEAP and BEFORE. BEFORE runs once, before the first search.

# shellcheck source=models/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
LIMIT=${LIMIT_LONG:-28800}
MIN_FREE_GB=${MIN_FREE_GB:-40}
[ -n "${STATES:-}" ] || { echo "set STATES to a folder on a disk with room"; exit 2; }
setup
out=$STATES/long.txt
: > "$out"
rm -f "$STATES/END"
[ -z "${BEFORE:-}" ] || $BEFORE

free_gb() { df -BG --output=avail "$STATES" | tail -1 | tr -dc '0-9'; }

# long <bounds name> <module> <rules>
long() {
  local b=$1 module=$2 rules=$3 pid t0 rc=0 why='' word last secs
  cfg "$b" "$b" ours "$rules"
  t0=$(date +%s)
  (cd "$here" && exec timeout "$LIMIT" nice -n 19 java -XX:+UseParallelGC "-Xmx$HEAP" -cp "$TLA_JAR" tlc2.TLC \
    -noGenerateSpecTE -workers "$WORKERS" -metadir "$STATES/$b/meta" \
    -config "$STATES/$b/run.cfg" "$module.tla" > "$STATES/$b/out.txt" 2>&1) &
  pid=$!
  # one look a minute, for as long as the search may take
  for _ in $(seq 1 $((LIMIT / 60 + 10))); do
    kill -0 "$pid" 2> /dev/null || break
    if [ "$(free_gb)" -lt "$MIN_FREE_GB" ]; then
      why="less than $MIN_FREE_GB GB of disk free"
      kill "$pid"
      break
    fi
    sleep 60
  done
  wait "$pid" || rc=$?
  secs=$(( $(date +%s) - t0 ))
  rm -rf "$STATES/$b/meta"
  last=$(grep 'distinct states found' "$STATES/$b/out.txt" | tail -1 | sed 's/^Progress([0-9]*) at [^:]*:[0-9]*:[0-9]*: //')
  if [ -n "$why" ]; then word='GAVE UP'
  elif [ "$rc" = 124 ] || [ "$rc" = 137 ]; then word='GAVE UP'; why="cut off after $LIMIT s"
  elif [ "$rc" = 0 ] && grep -q '^Model checking completed. No error has been found.$' "$STATES/$b/out.txt" \
       && grep -qE '^[0-9]+ states generated, [1-9][0-9]* distinct states found, 0 states left on queue\.$' "$STATES/$b/out.txt"; then
    word=COMPLETE; why='no error, empty queue'
  else
    word=ERROR; why="exit $rc: $(grep -m1 '^Error: ' "$STATES/$b/out.txt" || echo 'see the output')"
  fi
  echo "$word $b | $module, right version, bounds $(bounds "$b") | $why | ${secs}s | $last" >> "$out"
  echo "$word $b" >> "$STATES/END.part"
}

rm -f "$STATES/END.part"
long log-turns-fail OneWay2 'INVARIANTS Safe CutKeeps'
long doors-deep Doors 'INVARIANTS OneOwner SafeAnswer Once AtMostTwice NoLateEffect Whole Kept'
mv "$STATES/END.part" "$STATES/END"
