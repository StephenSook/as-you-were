#!/usr/bin/env bash
# twins.sh [word]: every rule of the models has a broken version, a twin. Each
# twin runs inside bounds in which check.sh finds the right version clean, and
# the model checker must break the named rule and give the steps. A twin that
# is NOT caught fails the script: then the rule, or the model, proves nothing.
#
# Needs TLA_JAR. See lib.sh for STATES, WORKERS, HEAP and LIMIT.

# shellcheck source=models/lib.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
start "${1:-}" twins.txt

# twin <module> <bounds name> <V> <rule that must break> <the broken rule in plain words>
twin() {
  local module=$1 b=$2 v=$3 rule=$4 what=$5 name r
  name=twin-$b-$v-$rule
  wanted "$name" || return 0
  cfg "$name" "$b" "$v" "INVARIANT $rule"
  run "$name" "$module"
  r=$(verdict_broken "$name" "$rule")
  if [ "${r%% *}" = CAUGHT ]; then
    say "CAUGHT $v | breaks $rule after ${r##* } states of the trace, ${secs}s, $WORKERS threads | $b | $what"
  else
    bad=1
    say "${r%% *} $v | $rule did not break, ${secs}s | $b | $what"
  fi
}

say "# broken versions of the two doors (TLC jar $JAR_SHA256)"
twin Doors doors-two local-start OneOwner 'the second Linux starts a strict machine at once, as it may for a keep machine: no vote'
twin Doors doors-two one-vote OneOwner 'one memory of three is enough'
twin Doors doors-two empty-votes OneOwner 'a memory that lost its power counts again, empty'
twin Doors doors-late reused-lane OneOwner 'a writer goes on in the same lane over a new connection, and its old write lands there late'
twin Doors doors-two early SafeAnswer 'an answer leaves when its save lies in one memory'
twin Doors doors-three no-accept SafeAnswer 'no second vote: a writer runs the machine right after its number won'
twin Doors doors-three image-first SafeAnswer 'the second Linux trusts the crash instant in its own memory, whatever a newer owner agreed since'
twin Doors doors-two no-floor NoLateEffect 'the receivers do not compare the owner number'
twin Doors doors-two forgets Once 'the receiver keeps what it passed on per owner number only'
twin Doors doors-ident forgets Once 'the same with two new owner numbers'
twin Doors doors-three resend-all AtMostTwice 'every new owner sends the held answers without identity again'
twin Doors doors-two read-first Whole 'the winning state is read before the receivers refuse the old owner'
twin Doors doors-three no-recheck Whole 'a writer whose second vote ends late starts its copy without asking the receiver again'
twin Doors doors-back back-no-vote OneOwner 'the refused owner goes on at once under the number of the floor, without a vote of its own'
twin Doors doors-back own-first SafeAnswer 'the refused owner goes on from its own copy although it saw a state under a higher number'
twin Doors doors-back own-disk-as-is Whole 'the refused owner goes on with its disk as it is, as if a row that the receiver refused had landed'
twin Doors doors-two no-record Whole 'the crash instant is read before its record says that it is complete'
twin Doors doors-two fence-first NoReset 'the old owner is shut out before the rule that drops resets stands'
twin Doors doors-three one-rule NoReset 'an owner that starts takes away the rule of a writer with a higher number too'
twin Doors doors-three put-first NotRefused 'the pool is put to the chosen state BEFORE the vote: a writer stops there, and the next one finds a pool that holds more than its state'
twin Doors doors-three put-first PoolAgreed 'the same: the pool holds a batch that no vote agreed'
twin Doors doors-three image-first NotRefused 'a writer takes the crash instant although a newer state was agreed: its PutDisk meets a pool of another state'
twin Doors doors-three put-once Whole 'a writer that takes a state agreed before it thinks that the pool was put then, and does not go on with PutDisk'
twin Doors doors-three short-head PoolAgreed 'the head of the vote ends one batch before the state that PutDisk then puts'
twin Doors doors-two no-carry Kept 'a new owner takes the state of the first memory it reads, not the highest'
twin Doors doors-two no-look Kept 'the owner does not read the lanes after it wrote its save'

say "# broken versions of the control log"
twin OneWay2 log-story writes-anew Safe 'a writer starts its lane again from nothing'
twin OneWay2 log-allback writes-anew Safe 'the same in the story where all three crash'
twin OneWay2 log-turns cuts-one-more CutKeeps 'a leader cuts one entry more than its lane and its log share'
twin OneWay2 log-allback votes-at-once Safe 'a restarted server with an empty memory votes at once'
twin OneWay2 log-allback hears-one Safe 'a restarted server hears only one of the others before it votes'
twin OneWay2 log-turns no-second-look Safe 'a writer does not read the lanes after it wrote'
twin OneWay2 log-turns does-not-look-at-own Safe 'a writer does not read the lanes in its own memory'
twin OneWay2 log-story same-field-again Safe 'a late write of a crashed leader lands in the field that newer data uses'

finish "all $ran twins caught" 'a twin was not caught'
