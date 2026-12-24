#!/usr/bin/env bash
# Tools that save a crash dump load a second Linux of their own over ours. In a second Linux they also save the dead
# one's memory to a file and then restart the server, minutes after its machines went on.
#   dumps.sh check    says NOT PROTECTED with the name of each one that is on and ends with 1
#   dumps.sh others   the same, only for units that we do not know and that read the dead Linux' memory. One of them may
#                     as well be something that this server needs, so a person has to look
#   dumps.sh off      switches those that we know off, also when somebody installs them later
#   dumps.sh on       takes back what `off` did, and nothing that was off before
# Nothing of theirs is changed: links beside their files switch them off (systemctl mask, and the same for udev).
set -euo pipefail

# The names in Ubuntu's kdump-tools and in kdump-utils. Its udev rule loads again whatever is loaded when a processor
# or memory comes or goes, also when the service is off.
known=(kdump-tools.service kdump-tools-dump.service kdump.service)
rule=50-kdump-tools.rules
# Each link that `off` made.
made=/var/lib/raise/links

runs() { # runs <unit>: whether it is there and nobody has switched it off
  case $(systemctl show --property LoadState --value "$1") in masked | not-found) return 1 ;; esac
}

others() {
  local unit bad=0
  # A line with "!" before the path keeps its unit away from a second Linux: it is there for every other start. A file in
  # <unit>.d belongs to that unit.
  # ignored: grep ends with 1 when there is none.
  for unit in $({ grep -RElsD skip '^[^#;].*[^!]/proc/vmcore\b' {/etc,/run,/usr/lib}/systemd/system || true; } |
    sed -E 's#\.d/[^/]*$##; s#.*/##' | sort -u); do
    if [[ " ${known[*]} " != *" $unit "* ]] && runs "$unit"; then
      echo "NOT PROTECTED: $unit reads /proc/vmcore, so it may save a crash dump and then restart the server. If it does, switch it off: systemctl mask $unit"
      bad=1
    fi
  done
  return "$bad"
}

check() {
  local unit bad=0
  for unit in "${known[@]}"; do
    if runs "$unit"; then echo "NOT PROTECTED: $unit saves crash dumps and restarts the server after it"; bad=1; fi
  done
  if [ -e "/usr/lib/udev/rules.d/$rule" ] && [ "$(readlink -f "/etc/udev/rules.d/$rule")" != /dev/null ]; then
    echo "NOT PROTECTED: the udev rule $rule loads another second Linux over ours"
    bad=1
  fi
  others || bad=1
  return "$bad"
}

off() {
  local unit link
  mkdir -p "${made%/*}"
  for unit in "${known[@]}"; do
    # Says so itself when it cannot, for example when the unit's own file lies where the link has to be.
    link=/etc/systemd/system/$unit
    [ "$(readlink "$link")" != /dev/null ] || continue
    if systemctl mask --quiet "$unit" 2> /dev/null; then echo "$link" >> "$made"; else echo "$unit cannot be switched off"; fi
  done
  if [ "$(readlink "/etc/udev/rules.d/$rule")" != /dev/null ]; then
    if [ -e "/etc/udev/rules.d/$rule" ]; then
      echo "/etc/udev/rules.d/$rule is somebody's own file and stays"
    else
      ln -s /dev/null "/etc/udev/rules.d/$rule"
      echo "/etc/udev/rules.d/$rule" >> "$made"
      udevadm control --reload
    fi
  fi
  check
}

on() {
  local link
  [ -f "$made" ] || return 0
  while read -r link; do
    [ "$(readlink "$link")" != /dev/null ] || rm "$link"
  done < "$made"
  systemctl daemon-reload
  udevadm control --reload
  rm "$made"
}

case ${1:-} in
  check | others | off | on) "$1" ;;
  *) echo 'usage: dumps.sh check | others | off | on'; exit 2 ;;
esac
