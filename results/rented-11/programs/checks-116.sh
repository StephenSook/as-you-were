#!/bin/bash
# checks-116.sh: for the build with the look at every processor. On the server, after each comeback, as root. It changes nothing.
# It ends with 0 when all of this is so, and names what is not:
#   1. the first program of this Linux, and each monitor of a machine, may run on every processor that this server can have
#   2. the look at the local APIC was made on each processor that ran then, and it is in the kernel's log and in wakes.jsonl
#   3. what was ended was on processor 0 only: the dead Linux ends on the processor on which the next one starts, and that is its first
set -u; bad=0; no() { echo "NOT SO: $*"; bad=1; }
possible=$(cat /sys/devices/system/cpu/possible); grep -q '\belfcorehdr=' /proc/cmdline || { echo 'NOT ASKED: this Linux did not start after a crash'; exit 2; }
may() { sed -n 's/^Cpus_allowed_list:[[:space:]]*//p' "/proc/$1/status"; }
echo "possible $possible, online $(cat /sys/devices/system/cpu/online), first program: $(may 1)"
[ "$(may 1)" = "$possible" ] || no "the first program may run on $(may 1) only"
monitors=$(pgrep -x virtax-vmm); [ -n "$monitors" ] || echo 'note: no monitor runs'
for pid in $monitors; do one=$(may "$pid"); echo "monitor $pid: $one"; [ "$one" = "$possible" ] || no "monitor $pid may run on $one only"; done
line=$(journalctl -b -k -o short --no-pager | grep -oE 'raise-first: (the local APIC|no local APIC).*' | tail -1); echo "${line:-no line}"; [ -n "$line" ] || no 'the look is not in the log of the kernel'
last=$(tail -n 1 /keep/raise/wakes.jsonl); jq -c .interrupts <<< "$last"
jq -e '.interrupts | type == "array" and length > 0' <<< "$last" > /dev/null || no 'wakes.jsonl has no list of processors'
jq -e '[.interrupts[] | select((.ended | length) > 0) | .processor] | all(. == 0)' <<< "$last" > /dev/null || no 'something was ended on another processor than 0'
jq -e '[.interrupts[] | select(.wrong != null or .stuck != null)] | length == 0' <<< "$last" > /dev/null || no 'a look failed, or an interrupt stayed'
[ $bad = 0 ] && echo 'ALL SO'; exit $bad
