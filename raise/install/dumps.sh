#!/usr/bin/env bash
# Tools that save a crash dump load a second Linux of their own over ours. In a second Linux they also save the dead
# one's memory to a file and then restart the server, minutes after its machines went on.
#   dumps.sh check   says NOT PROTECTED with the name of each one that is on and ends with 1
#   dumps.sh off     switches them off, also those that somebody installs later
# Nothing of theirs is changed: links beside their files switch them off (systemctl mask, and the same for udev).
set -euo pipefail

# The names in Ubuntu's kdump-tools and in kdump-utils. Its udev rule loads again whatever is loaded when a processor
# or memory comes or goes, also when the service is off.
known=(kdump-tools.service kdump-tools-dump.service kdump.service)
rule=50-kdump-tools.rules

others() { # units of any other name that look at the dead Linux' memory
  local file
  for file in /etc/systemd/system/*.service /run/systemd/system/*.service /usr/lib/systemd/system/*.service; do
    if [ -f "$file" ] && grep -q '/proc/vmcore' "$file"; then basename "$file"; fi
  done | sort -u
}

check() {
  local unit bad=0
  for unit in $(printf '%s\n' "${known[@]}" "$(others)" | sort -u); do
    case $(systemctl show --property LoadState --value "$unit") in
      masked | not-found) ;;
      *) echo "NOT PROTECTED: $unit saves crash dumps and restarts the server after it"; bad=1 ;;
    esac
  done
  if [ -e "/usr/lib/udev/rules.d/$rule" ] && [ "$(readlink -f "/etc/udev/rules.d/$rule")" != /dev/null ]; then
    echo "NOT PROTECTED: the udev rule $rule loads another second Linux over ours"
    bad=1
  fi
  return "$bad"
}

off() {
  local unit
  for unit in $(printf '%s\n' "${known[@]}" "$(others)" | sort -u); do
    # Says so itself when it cannot, for example when the unit's own file lies where the link has to be.
    [ "$(readlink "/etc/systemd/system/$unit")" = /dev/null ] || systemctl mask --quiet "$unit" 2> /dev/null ||
      echo "$unit cannot be switched off"
  done
  if [ "$(readlink "/etc/udev/rules.d/$rule")" != /dev/null ]; then
    if [ -e "/etc/udev/rules.d/$rule" ]; then
      echo "/etc/udev/rules.d/$rule is somebody's own file and stays"
    else
      ln -s /dev/null "/etc/udev/rules.d/$rule"
      udevadm control --reload
    fi
  fi
  check
}

case ${1:-} in
  check) check ;;
  off) off ;;
  *) echo 'usage: dumps.sh check | off'; exit 2 ;;
esac
