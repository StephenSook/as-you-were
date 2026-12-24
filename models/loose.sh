#!/usr/bin/env bash
# loose.sh [word]: the honest rest. Rules that are in the models and whose
# broken version the model checker does NOT catch in any finished search. The
# models do not show that these rules are needed. Each broken version is
# searched to the end here. If one is caught after all, the script fails: then
# it belongs into twins.sh.
#
# It also shows that no lane needs a cut in the stories with failures, so the
# rule of a cut is searched only without a failure.
#
# Needs TLA_JAR. See lib.sh for STATES, WORKERS, HEAP and LIMIT.

# shellcheck source=models/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
start "${1:-}" loose.txt

# loose <module> <bounds name> <V> <rules> <the broken rule in plain words>
loose() {
  local module=$1 b=$2 v=$3 rules=$4 what=$5 name r
  name=loose-$b-$v
  wanted "$name" || return 0
  cfg "$name" "$b" "$v" "INVARIANTS $rules"
  run "$name" "$module"
  r=$(verdict_clean "$name" "$b")
  [ "$r" = PASS ] || bad=1
  say "${r/PASS/NOT-CAUGHT} $v | $b | ${distinct:-?} states, ${left:-?} left on queue, ${secs}s, $WORKERS threads | $what"
}

# nocut <bounds name>: Grows holds in a whole search, so no leader ever stood
# before a lane that it had to cut
nocut() {
  local b=$1 name r
  name=nocut-$b
  wanted "$name" || return 0
  cfg "$name" "$b" ours "INVARIANT Grows"
  run "$name" OneWay2
  r=$(verdict_clean "$name" "$b")
  [ "$r" = PASS ] || bad=1
  say "${r/PASS/NO-CUT} | $b | ${distinct:-?} states, ${left:-?} left on queue, ${secs}s, $WORKERS threads | no lane needs a cut in this story"
}

say "# broken versions that are NOT caught (TLC jar $JAR_SHA256)"
loose Doors doors-two read-first 'OneOwner SafeAnswer Once AtMostTwice NoLateEffect Whole Kept NoReset PoolAgreed NotRefused' 'the winning state is read before the receivers refuse the old owner'
loose OneWay2 log-turns anyone-cuts 'Safe CutKeeps' 'a writer that does not lead cuts its lane too'
loose OneWay2 log-turns cut-keeps-old-vote 'Safe CutKeeps' 'the head of a cut keeps the old vote'
loose OneWay2 log-turns own-memory-not-read 'Safe CutKeeps' 'a server does not take a newer log out of its own memory'
loose OneWay2 log-allback own-memory-not-read 'Safe CutKeeps' 'the same in the story where all three crash'
loose OneWay2 log-allback old-step-counts 'Safe CutKeeps' 'a step from before a memory was emptied still counts'

say "# where the rule of a cut is never used"
nocut log-story
nocut log-allback
nocut log-alone

finish 'as written above' 'a line does not start with NOT-CAUGHT or NO-CUT'
