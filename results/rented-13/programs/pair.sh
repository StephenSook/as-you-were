#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# usage, on the caller's server, in the folder of round.py: ORDER=<first>,0 pair.sh <new folder>
# pair.sh of results/rented-11 with four differences: it plays round.py, what the repaired third counter says stands beside the word of the
# third one and decides nothing, it has the two words NOT BEGUN and LOST, and it begins no round but the one that series.py names. It ends with
# 0 when the round was held, with 3 when it did not begin, and with 4 when no such round may begin.
# Added on 30 December 2026, before the first round, after an outside reading (changes.txt): it asks series.py, it wants two crashes in
# rounds.jsonl and a third counter that ended with 0, and it writes down who logged in to the server while the round ran
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 2
out=$1 rc=0 count=0 its=0
[ ! -e "$out" ] || { echo "$out is there"; exit 2; }
python3 -B "${PROGRAM:-round.py}" may-begin || exit 4
may=$(python3 -B series.py .) || { echo "$may"; exit 4; }; [ "$may" = "$out" ] || { echo "the next round is $may"; exit 4; }
began=$(date +%s) own=$(ssh-keygen -lf "$(bash tests/metal/server.sh show 2 | sed -n 's/^login_file=//p')" | cut -d' ' -f2); [[ $own == SHA256:* ]] || { echo 'which key does this server log in with?'; exit 2; }
console=${AYW_STATE:?}/metal-2/console.txt; [ -f "$console" ] || { echo 'no console'; exit 2; }
from=$(bash tests/metal/server.sh show 2 | sed -n 's/^listener_address=//p'); [ -n "$from" ] || { echo 'the server does not say from where it is asked'; exit 2; }
python3 -I tests/hundred/panics.py "$out.panics" A="$console" & looks=$!
mkdir "$out.beacon"  # real.py wants its folder. No moment is drawn here, so nothing is asked of the beacon.
trap 'kill "$looks" 2> /dev/null' EXIT
for _ in $(seq 50); do [ ! -e "$out.panics" ] || break; sleep 0.1; done
[ -e "$out.panics" ] || { echo 'the look at the console did not begin'; exit 2; }
python3 -B "${PROGRAM:-round.py}" row "$out" --server 2 --caller "$from" --last "${LAST:?}" --beacon "$out.beacon" --crashes 2 > "$out.said" 2>&1 || rc=$?
kill "$looks"; wait "$looks" 2> /dev/null; mv "$out.panics" "$out/panics.txt"; mv "$out.said" "$out/said.txt"; rmdir "$out.beacon"
[ "$rc" != 0 ] || [ "$(grep -c '"crash"' "$out/rounds.jsonl" 2> /dev/null)" = 2 ] || { rc=1; echo 'NOT WHOLE: the loop ended well, and rounds.jsonl does not have two crashes' >> "$out/said.txt"; }
python3 -I tests/hundred/count.py "$out" > "$out/second-count.txt" 2>&1 || count=$?
python3 -I tests/rounds/next/whole.py judge "$out/looks" "$(wc -l < "$out/panics.txt")" > "$out/whole.txt" 2>&1 || its=$?
code=0; python3 -I third.py "$out" > "$out/third-count.txt" 2>&1 || code=$?; third=$(tail -n 1 "$out/third-count.txt" | cut -c1-120); [ $code = 0 ] || third="it ended with $code"
python3 -I third-repaired.py "$out" > "$out/third-count-repaired.txt" 2>&1  # Printed beside it. It decides nothing.
load=$(cut -d' ' -f1 "$out/load/word.txt" 2> /dev/null)
bash word.sh "$out" "$rc" "$count" "$its" "${load:-without a word}" "${third:-no word}" > "$out/word.txt"
# Who logged in to the server while the round ran, as its own journal has it. A crash can take the lines of the seconds before it
logins="journalctl -q --no-pager -o short-unix -t sshd -t sshd-session -t login --since=@$began -g '^(Accepted |ROOT LOGIN|LOGIN ON)'"
for _ in $(seq 5); do bash tests/metal/server.sh ssh 2 "$logins" > "$out/logins.txt" 2> /dev/null && grep -qF "$own" "$out/logins.txt" && break; sleep 3; done
others=$(grep -c . <(grep -vF "$own" "$out/logins.txt"))
if ! grep -qF "$own" "$out/logins.txt"; then echo 'NOT KNOWN: the journal does not even have the logins of the server that asks' >> "$out/logins.txt"
elif [ "$others" != 0 ] && grep -qx HELD "$out/word.txt"; then echo "NOT HELD: $others logins that were not those of the server that asks. The counters say HELD" > "$out/word.txt"; fi
cat "$out/word.txt"
case $(cut -d: -f1 "$out/word.txt") in HELD) exit 0 ;; 'NOT BEGUN') exit 3 ;; *) exit 1 ;; esac
