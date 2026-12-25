# shellcheck shell=bash
# Which monitor a round ran, written into the round: monitor.txt holds its SHA-256, its size and its name.
# A round that is the second side of a comparison of two monitors names the folder of the first side's round in
# OTHER_SIDE, and does not begin when both would run the same program. That happened once: two trees were built into
# one target folder, cargo took the older sources for built, and the "other" monitor was the first one again.
which_monitor() { # which_monitor <the monitor's file> <the round's folder>
  local sum
  sum=$(sha256sum "$1" | cut -d' ' -f1)
  [ -n "$sum" ] || { echo "the monitor $1 does not read" >&2; return 2; }
  echo "$sum $(stat -c %s "$1") virtax-vmm" > "$2/monitor.txt"
  [ -n "${OTHER_SIDE:-}" ] || return 0
  [ -s "$OTHER_SIDE/monitor.txt" ] || { echo "the other side has no monitor.txt: $OTHER_SIDE" >&2; return 2; }
  if [ "$(cut -d' ' -f1 "$OTHER_SIDE/monitor.txt")" = "$sum" ]; then
    echo "NOT  both sides of the comparison would run the same monitor, $sum: $OTHER_SIDE" >&2
    return 1
  fi
}
