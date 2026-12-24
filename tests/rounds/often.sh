#!/usr/bin/env bash
# Only on this branch. A new connection to the machine every five seconds: often.sh <address> <port> <value>. One line each:
# when, by the clock of plain.py, and what the last line of that caller says.
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
file=$(mktemp)
for _ in $(seq 2000); do
  timeout 8 python3 -I "$here/plain.py" ask "$1" "$2" 4 "$file" "$3" --again
  echo "$(python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))') $(tail -n 2 "$file" | cut -c1-120 | tr '\n' ' ')"
  sleep 5
done
