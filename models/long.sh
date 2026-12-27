#!/usr/bin/env bash
# long.sh [name...]: the searches of the right version that do not end in a
# quarter of an hour (default: all three). One after the other, each for at most
# LIMIT_LONG seconds (default 8 hours). The model checker saves where it is
# every CHECKPOINT minutes (default 15). A run that finds such a save under
# $STATES/<name>/meta goes on from there, so a search can take several runs.
#
# For each search one line goes into $STATES/long.txt:
#   COMPLETE    no error, empty queue: the search covers its bounds
#   ERROR       the model checker broke a rule, or broke itself: read the output
#   INCOMPLETE  the time was up. The line has the number of states so far. Not
#               a result. The save is kept: run again to go on.
#   GAVE UP     less than MIN_FREE_GB (default 40) of disk were free. Not a result.
# The script ends with 0 only when every search is COMPLETE.
#
# Needs TLA_JAR and STATES (a folder on a disk with room). See lib.sh for
# WORKERS, HEAP and BEFORE. BEFORE runs once, before the first search.

# shellcheck source=models/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
LIMIT=${LIMIT_LONG:-28800}
MIN_FREE_GB=${MIN_FREE_GB:-40}
CHECKPOINT=${CHECKPOINT:-15}
[ -n "${STATES:-}" ] || { echo "set STATES to a folder on a disk with room"; exit 2; }
setup
out=$STATES/long.txt
: > "$out"
bad=0
[ -z "${BEFORE:-}" ] || $BEFORE

free_gb() { df -BG --output=avail "$STATES" | tail -1 | tr -dc '0-9'; }

rules() {
  case $1 in
    doors-*) echo 'INVARIANTS OneOwner SafeAnswer Once AtMostTwice NoLateEffect Whole Kept NoReset PoolAgreed NotRefused' ;;
    log-*)   echo 'INVARIANTS Safe CutKeeps' ;;
  esac
}
module() { case $1 in doors-*) echo Doors ;; log-*) echo OneWay2 ;; esac; }

long() {
  local b=$1 pid t0 rc=0 why='' word last secs from=() saved mark
  # a save of an earlier run, if there is one
  saved=$(find "$STATES/$b/meta" -mindepth 1 -maxdepth 1 -type d 2> /dev/null | sort | tail -1)
  cfg "$b" "$b" ours "$(rules "$b")"
  # A save holds the states of the model and the bounds that made it. Going on
  # from it over another model would end with COMPLETE for a search that was
  # never made. So the save carries the hash of both, and another hash is refused.
  mark=$(cat "$here/$(module "$b").tla" "$STATES/$b/run.cfg" | sha256sum | cut -d' ' -f1)
  if [ -n "$saved" ]; then
    if [ "$(cat "$STATES/$b/meta/model.sha256" 2> /dev/null)" != "$mark" ]; then
      bad=1
      echo "ERROR $b | $(module "$b"), right version, bounds $(bounds "$b") | the save is of another model or of other bounds, it is not used: start without it | nothing ran" | tee -a "$out"
      return
    fi
    from=(-recover "$saved")
  else
    mkdir -p "$STATES/$b/meta"
    echo "$mark" > "$STATES/$b/meta/model.sha256"
  fi
  t0=$(date +%s)
  # A run that goes on from a save must use the same hash function and seed
  # as the run that made it, so both are fixed here.
  (cd "$here" && exec timeout "$LIMIT" nice -n 19 java -XX:+UseParallelGC "-Xmx$HEAP" -cp "$TLA_JAR" tlc2.TLC \
    -workers "$WORKERS" -fp 0 -seed 0 -checkpoint "$CHECKPOINT" "${from[@]}" \
    -metadir "$STATES/$b/meta" -config "$STATES/$b/run.cfg" "$(module "$b").tla" >> "$STATES/$b/out.txt" 2>&1) &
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
  last=$(grep 'distinct states found' "$STATES/$b/out.txt" | tail -1 | sed 's/^Progress([0-9]*) at [^:]*:[0-9]*:[0-9]*: //')
  if [ -n "$why" ]; then word='GAVE UP'
  elif [ "$rc" = 124 ] || [ "$rc" = 137 ]; then word=INCOMPLETE; why="the time of $LIMIT s was up, no error up to there"
  elif [ "$rc" = 0 ] && grep -q '^Model checking completed. No error has been found.$' "$STATES/$b/out.txt" \
       && grep -qE '^[0-9]+ states generated, [1-9][0-9]* distinct states found, 0 states left on queue\.$' "$STATES/$b/out.txt"; then
    word=COMPLETE; why='no error, empty queue'
    rm -rf "$STATES/$b/meta"
  else
    word=ERROR; why="exit $rc: $(grep -m1 '^Error: ' "$STATES/$b/out.txt" || echo 'see the output')"
  fi
  [ "$word" = COMPLETE ] || bad=1
  echo "$word $b | $(module "$b"), right version, bounds $(bounds "$b") | $why | this run ${secs}s, $WORKERS threads${saved:+, went on from a save} | $last" | tee -a "$out"
}

[ $# -gt 0 ] || set -- log-turns-fail doors-deep doors-all3
for name in "$@"; do
  long "$name"
done
exit "$bad"
