#!/usr/bin/env bash
# How many MiB the second Linux needs. With less it brings the machines back, and then the kernel ends programs until the
# rest fits: the monitors of machines among them. tests/qemu/test_size.py holds this sum against what was measured.
# Usage: size.sh <GiB of the region> <GiB of the kept disk> [<machines> [<processors>]]
#          the number, then the sum in words. Without <machines>: as many as have 256 MiB each in the region.
#          Without <processors>: those of this server.
#        size.sh check
#          says NOT PROTECTED and ends with 1 when the machines that are here now need more than was asked for
set -euo pipefail

need() {
  local region=$1 keep=$2 machines=${3:-$(($1 * 4))} processors=${4:-} sum=0 words='' part
  # On a line of its own: in the one above nobody would see that it failed, and then there would be no processors.
  [ -n "$processors" ] || processors=$(nproc --all) || return 1
  # The tables have their full size however few machines there are. A page of 4 KiB costs 8 bytes in the page table of
  # its monitor and 8 in that of KVM, and one of the kept disk 64 in the kernel. What the drivers of a server's cards
  # take for each processor is not measured.
  for part in "576 for the tables of virtax's network" \
    "768 for Linux, its own programs and virtax's" \
    "$((processors * 16)) for $processors processors" \
    "$((keep * 16)) for a kept disk of $keep GiB" \
    "$((region * 4)) for a region of $region GiB" \
    "$((machines * 32)) for $machines machines" \
    "256 to spare"; do
    sum=$((sum + ${part%% *}))
    words+=" + $part"
  done
  # Linux sets it aside in steps of 16.
  echo "$(((sum + 15) / 16 * 16)) MiB:${words# +}"
}

if [ "$*" != check ]; then
  [[ $# -ge 2 && $# -le 4 && "$*" =~ ^(0|[1-9][0-9]*)( (0|[1-9][0-9]*))*$ ]] || { sed -n '4,6s/^# //p' "$0" >&2; exit 2; }
  need "$@"
  exit
fi
# shellcheck source=/dev/null
. /var/lib/raise/areas
# A machine that ended leaves its folder, without this file, and a name that begins with a dot is no machine. A server that
# keeps connections has no such folders. The worker takes some away while this looks, which ends find with an error.
[ ! -d /keep/machines ] || ls /keep/machines > /dev/null || { echo 'NOT PROTECTED: /keep/machines cannot be read'; exit 1; }
shopt -s nullglob
kept=(/keep/machines/*/order)
machines=${#kept[@]}
least=$(need $((REGION_SIZE >> 30)) $((KEEP_SIZE >> 30)) "$machines") ||
  { echo 'NOT PROTECTED: what the second Linux needs is not known, because nproc does not say how many processors there are'; exit 1; }
if [ "$SECOND_MIB" -lt "${least%% *}" ]; then
  echo "NOT PROTECTED: the second Linux has $SECOND_MIB MiB, and with $machines machines it needs $least: call install.sh with --machines $machines and restart this server. Until then it is loaded as it is, and after a crash some of these machines may end because it runs out of memory"
  exit 1
fi
# raise reads this last line: a file that is cut off would end with 0 too, and then it is not there.
[ -z "${RAISE_LOOKED:-}" ] || echo "$RAISE_LOOKED"
