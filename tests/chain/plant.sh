#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# In the server, from second-panic.sh: the next `raise grow` is one that crashes the server after the step <$1>. Only that one.
# All other calls go to the installed program, which stays beside it as raise.installed.
set -euo pipefail
cd /usr/lib/raise
[ ! -e raise.installed ] && [ -x raise.crash-at ]
mv raise raise.installed
cat > raise.new <<'WRAP'
#!/bin/sh
# Only in a test: see tests/chain/second-panic.sh of As You Were.
plant=/keep/raise/plant said=/keep/raise/planted.txt
if [ "$1" = grow ] && [ -s "$plant" ]; then
  step=$(cat "$plant")
  # Used up before anything else: when that cannot be written down, nothing is planted.
  if mv "$plant" "$plant.used" && sync -f /keep; then
    { echo "grow is asked for, and after \"$step\" this Linux panics"; echo "loaded then: $(cat /sys/kernel/kexec_crash_loaded)"; } > "$said"
    # What the server says of itself until then goes on the console, which outlives the panic.
    while :; do
      if /usr/lib/raise/raise.installed loaded > /dev/null 2>&1; then yes=yes; else yes=no; fi
      echo "<2>planted: protected: $yes, loaded: $(cat /sys/kernel/kexec_crash_loaded)" > /dev/kmsg
      sleep 0.05
    done &
    sync -f /keep
    RAISE_CRASH_AT=$step exec /usr/lib/raise/raise.crash-at "$@"
  fi
fi
exec /usr/lib/raise/raise.installed "$@"
WRAP
chmod 755 raise.new
mv raise.new raise
echo "$1" > /keep/raise/plant
sync -f /keep
# The image of the second Linux as it would be made now, with this program there.
# This script itself comes over the standard input, and nobody else may read it.
bash arm.sh now < /dev/null
./raise loaded < /dev/null
