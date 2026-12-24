#!/usr/bin/env bash
# The stand-ins for a saver while a machine starts, on the server of a round (there as /root/stand_ins.sh, beside
# the asker /root/save-cost). Until a machine is given nobody knows which monitor gets it, so every monitor gets a
# stand-in that opens its gate wherever frames wait.
#
# The worker makes its monitors one after the other after its start. Stand-ins that are started before all of them
# are there leave the monitor that gets the machine without one: its gate is never opened and the machine cannot
# be reached. A round then waited for a machine that could not answer, and one stand-in that was started for no
# monitor at all ended after a minute with "has not answered". So the start waits for the monitors first, and the
# count says whether a monitor that has a machine is without a stand-in. That a monitor comes later is usual: the
# worker makes a new one when it has given a machine to one.
#
#   stand_ins.sh start <microseconds> [rounds]   waits until monitors are there and their number has stood for 3
#                                                seconds, 60 seconds at most; then one stand-in for each, which opens
#                                                the gate so long after each instant. With "rounds" each one writes
#                                                its instants into /root/rounds.<name of the socket>.txt
#   stand_ins.sh count                           three lines: how many of them live, how many were started, how many
#                                                monitors have a machine and no stand-in. Then what the ended ones
#                                                said on their way out, and the kernel's lines about memory that ran
#                                                out: a stand-in that the kernel killed says nothing itself
#   stand_ins.sh end                             ends them
set -u
cd /root || exit 2
case ${1:-} in
  start)
    us=$2 rounds=${3:-} n=0 same=0
    for _ in $(seq 1 300); do
      now=$(find /run/virtax/vmm -maxdepth 1 -name '*.sock' 2> /dev/null | wc -l)
      if [ "$now" -gt 0 ] && [ "$now" = "$n" ]; then same=$((same + 1)); else same=0; fi
      n=$now
      [ "$same" -lt 15 ] || break
      sleep 0.2
    done
    [ "$n" -gt 0 ] || { echo 'stand_ins.sh: no monitor is there after a minute' >&2; exit 1; }
    : > pumps.pid
    for s in /run/virtax/vmm/*.sock; do
      name=$(basename "$s")
      if [ -n "$rounds" ]; then
        nohup ./save-cost pump "$s" 1 "$us" "/root/rounds.$name.txt" < /dev/null > /dev/null 2> "pump.$name.err" &
      else
        nohup ./save-cost pump "$s" 1 "$us" < /dev/null > /dev/null 2> "pump.$name.err" &
      fi
      echo $! >> pumps.pid
    done ;;
  count)
    alive=0
    while read -r pid; do if kill -0 "$pid" 2> /dev/null; then alive=$((alive + 1)); fi; done < pumps.pid
    echo "$alive"
    wc -l < pumps.pid
    without=0
    for s in $(./save-cost busy /run/virtax/vmm/*.sock 2> /dev/null | cut -d' ' -f1); do
      [ -e "pump.$(basename "$s").err" ] || without=$((without + 1))
    done
    echo "$without"
    grep -H . pump.*.err | tail -n 5 || true # ignored: no stand-in said anything
    dmesg | grep -i 'out of memory' | tail -n 2 || true ;; # ignored: the kernel killed nothing for lack of memory
  end)
    while read -r pid; do kill "$pid" 2> /dev/null || true; done < pumps.pid ;; # ignored: a stand-in may have ended by itself
  *)
    echo 'stand_ins.sh start <microseconds> [rounds] | count | end' >&2
    exit 2 ;;
esac
