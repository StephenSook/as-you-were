#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# record.sh <folder with where> crash|dry <file of the console>: on the server that asks. The two views of one take, each recorded by script(1), as in results/rented-11.
# PSQL_AT says where psql is, when it is not on the path
set -u
folder=$1 kind=$2 console=$3
here=$(cd "$(dirname "$0")" && pwd)
export TERM=dumb LC_ALL=C.UTF-8 PATH="${PSQL_AT:+$PSQL_AT:}$PATH"
cd "$folder" || exit 2
from=$(stat -c %s "$console")
script -q -f -e -O console.out -T console.tm -c "stty cols 83 rows 12; date -u +%FT%T.%N; exec python3 -B '$here/take.py' console '$folder' '$console'" < /dev/null > /dev/null 2>&1 &
one=$!
sleep 1
code=0
script -q -f -e -O psql.out -T psql.tm -c "stty cols 83 rows 10; date -u +%FT%T.%N; exec python3 -B '$here/take.py' session '$folder' '$kind'" < /dev/null > /dev/null 2>&1 || code=$?
[ "$code" = 0 ] || echo '{"what": "over", "text": ""}' >> events.jsonl
wait "$one"
tail -c +$((from + 1)) "$console" > console-whole.txt
same=0
python3 -B "$here/take.py" check "$folder" > check.txt 2>&1 || same=$?
sha256sum console.out console.tm psql.out psql.tm events.jsonl console-whole.txt > sums.txt
echo "the session ended with $code, the check with $same: $(cat check.txt)" | tee word.txt
