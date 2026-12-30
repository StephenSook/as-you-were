#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# word.sh <folder of a round> <the loop's code> <the second counter's> <the server's> <the load's word> <the third counter's last line>
# The word of a round of two crashes: HELD, NOT BEGUN, LOST or NOT HELD, as before.md says. The first that fits, from above
set -uo pipefail
out=$1 rc=$2 count=$3 its=$4 load=$5 third=$6
each="the loop $rc, the second counter $count, the third counter: $third, the server $its, the load $load"
ordered=$(grep -c . "$out/panics.txt" 2> /dev/null) ended=$(head -n 1 "$out/stopped.txt" 2> /dev/null)
if [ "$rc $count $its $load $third" = '0 0 0 HELD HELD through 2' ]; then echo HELD
elif [ "${ordered:-0}" = 0 ] && [[ $ended == 'NOT BEGUN '* ]]; then echo "NOT BEGUN: ${ended#NOT BEGUN }"
elif [[ $third == LOST* || $load == LOST ]] || grep -q '^LOST' "$out/second-count.txt" 2> /dev/null; then echo "LOST: $each"
else echo "NOT HELD: $each"; fi
