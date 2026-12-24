#!/usr/bin/env bash
# check.sh [word]: searches the right version of both models to the end, inside
# the bounds named in lib.sh, and shows the states that must be reachable.
# With a word, only the searches whose name holds it.
#
# A search passes only with "No error has been found", a positive number of
# states and an empty queue. A search that is cut off is INCOMPLETE and fails
# the script. Every line says what its search covers. Nothing outside those
# bounds was searched.
#
# Needs TLA_JAR. See lib.sh for STATES, WORKERS, HEAP and LIMIT. A search passes only
# with the bounds and the number of states that pins.txt holds for it.

# shellcheck source=models/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
start "${1:-}" check.txt

doors_rules='INVARIANTS OneOwner SafeAnswer Once AtMostTwice NoLateEffect Whole Kept NoReset PoolAgreed NotRefused'
keep_rules='INVARIANTS OneOwner KeepLocal AllTwice'
log_rules='INVARIANTS Safe CutKeeps'

# whole <bounds name> <module> <rules>: the right version, searched to the end
whole() {
  local b=$1 module=$2 rules=$3 v
  wanted "$b" || return 0
  cfg "$b" "$b" ours "$rules"
  run "$b" "$module"
  v=$(verdict_clean "$b" "$b")
  [ "$v" = PASS ] || bad=1
  if [ "$v" = INCOMPLETE ]; then
    say "$v $b | $module, right version, bounds $(bounds "$b") | cut off after ${secs}s, $WORKERS threads, no error up to there: $sofar"
  else
    say "$v $b | $module, right version, bounds $(bounds "$b") | ${distinct:-?} states, ${made:-?} made, ${left:-?} left on queue, depth ${depth:-?}, ${secs}s, $WORKERS threads | covers: $(covers "$b")"
  fi
}

# reach <bounds name> <module> <rule> <what the steps show>: the rule says that a
# state never comes. TLC must break it, and its steps are the way there.
reach() {
  local b=$1 module=$2 rule=$3 what=$4 v name
  name=reach-$b-$rule
  wanted "$name" || return 0
  cfg "$name" "$b" ours "${5:-INVARIANT} $rule"
  run "$name" "$module"
  v=$(verdict_broken "$name" "$rule")
  [ "${v%% *}" = CAUGHT ] || bad=1
  say "${v/CAUGHT/REACHED, states in the trace:} | $b, ${secs}s, $WORKERS threads | $what"
}

say "# right version, every search to its end (TLC jar $JAR_SHA256)"
whole doors-two Doors "$doors_rules"
whole doors-three Doors "$doors_rules"
whole doors-3loss Doors "$doors_rules"
whole doors-ident Doors "$doors_rules"
whole doors-late Doors "$doors_rules"
whole doors-loss Doors "$doors_rules"
whole doors-back Doors "$doors_rules"
whole doors-keep Doors "$keep_rules"
whole log-turns OneWay2 "$log_rules"
whole log-story OneWay2 "$log_rules"
whole log-allback OneWay2 "$log_rules"
whole log-alone OneWay2 "$log_rules"

say "# states that must be reachable, else the searches above would be empty"
reach doors-two Doors NeverDoor1 'door 1 wins: the second Linux runs the machine after its vote'
reach doors-two Doors NeverDoor2 'door 2 wins: the neighbour runs the machine after its vote'
reach doors-two Doors NeverDoor1Exact 'door 1 goes on from the crash instant'
reach doors-two Doors NeverDoor2Exact 'door 2 goes on from the crash instant, read out of the crashed server'
reach doors-two Doors NeverOldRefused 'the old owner is still at work, the neighbour runs the machine, and the old owner is refused'
reach doors-two Doors NeverTie 'both doors took the same number and both were refused: neither goes on with it'
reach doors-loss Doors NeverNoQuorum 'two memories are lost: each door claimed, one holds the single vote that is left, neither gets a second'
reach doors-loss Doors NeverAfterTwoLost 'a vote ends with a memory that was lost after it was read: the last save of an owner can lie in one memory' PROPERTY
reach doors-two Doors NeverStoppedHealthy 'a neighbour raised the floor against an owner that had not crashed, and stopped there: the machine stands still'
reach doors-back Doors NeverBackAgain 'the way out of that: the refused owner claims a higher number and runs the machine again from its own copy'
reach doors-all3 Doors NeverBackAgain 'the same with both doors there (the whole search of these bounds is one of the long ones)'
reach doors-three Doors NeverWentOn 'a writer stopped between its vote and the end of PutDisk, a later one took the same state, added to the pool and runs the machine'
reach doors-two Doors NeverSilent 'the old owner is shut out and no new one runs yet: a packet from outside meets silence, not a reset'
reach doors-two Doors NeverTwiceRaw 'an answer without identity does arrive twice'
reach doors-three Doors NeverBothInTurn 'both doors won, one after the other'
reach doors-keep Doors NeverLocal 'the keep machine goes on in its own second Linux without a vote'
reach doors-keep Doors NeverTwiceAny 'an answer of a keep machine does arrive twice'
reach log-turns OneWay2 Grows 'a leader stands before a lane of its own that it must cut'

finish 'all searches complete, no error' 'see the lines that do not start with PASS or REACHED'
