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
# The units as they were before the installation (install.sh).
before=/var/lib/raise/before/units

runs() { # runs <unit>: whether it is there and nobody has switched it off. Without an answer it counts as one that runs
  case $(timeout -k 2 20 systemctl show --property LoadState --value "$1") in masked | not-found) return 1 ;; esac
}

readers() { # the files of units that read the dead Linux' memory. It fails when it could not look into all of them
  local folder folders=() list files rc=0
  for folder in {/etc,/run,/usr/lib}/systemd/system; do [ ! -e "$folder" ] || folders+=("$folder"); done
  # A link that leads nowhere, or to /dev/null, is no file with words in it.
  list=$(find -L "${folders[@]}" -type f) || return 1
  mapfile -t files <<< "$list"
  # A line with "!" before the path keeps its unit away from a second Linux: it is there for every other start.
  grep -lE '^[^#;].*[^!]/proc/vmcore\b' -- "${files[@]}" || rc=$?
  [ "$rc" -lt 2 ]
}

others() {
  local list units unit bad=0
  list=$(readers) || {
    echo 'NOT PROTECTED: not every file under /etc, /run and /usr/lib/systemd/system can be read, so a unit that saves crash dumps would not be found'
    bad=1
  }
  # A file in <unit>.d belongs to that unit.
  units=$(sed -E 's#\.d/[^/]*$##; s#.*/##' <<< "$list" | sort -u) || {
    echo 'NOT PROTECTED: the units that read /proc/vmcore are not known, because sed or sort failed'
    bad=1
  }
  while read -r unit; do
    if [ -n "$unit" ] && [[ " ${known[*]} " != *" $unit "* ]] && runs "$unit"; then
      echo "NOT PROTECTED: $unit reads /proc/vmcore, so it may save a crash dump and then restart the server. If it does, switch it off: systemctl mask $unit"
      bad=1
    fi
  done <<< "$units"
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

# The name of a link on the drive before the link itself: a crash between the two then leaves a name without its link, and
# `on` passes over that.
note() { echo "$1" >> "$made" && sync "$made"; }
was_on() { awk -v unit="$1" '$1 == unit && $2 != "masked" { on = 1 } END { exit !on }' "$before" 2> /dev/null; }

off() {
  local unit link
  mkdir -p "${made%/*}"
  for unit in "${known[@]}"; do
    link=/etc/systemd/system/$unit
    if [ "$(readlink "$link")" = /dev/null ]; then
      # Switched off and not named, where it was on before the installation: an earlier call that a crash cut short
      # between the link and its name.
      if ! grep -qxF -- "$link" "$made" 2> /dev/null && was_on "$unit"; then note "$link"; fi
      continue
    fi
    note "$link"
    # Says so itself when it cannot, for example when the unit's own file lies where the link has to be.
    systemctl mask --quiet "$unit" 2> /dev/null || echo "$unit cannot be switched off"
  done
  if [ "$(readlink "/etc/udev/rules.d/$rule")" != /dev/null ]; then
    if [ -e "/etc/udev/rules.d/$rule" ]; then
      echo "/etc/udev/rules.d/$rule is somebody's own file and stays"
    else
      note "/etc/udev/rules.d/$rule"
      ln -s /dev/null "/etc/udev/rules.d/$rule"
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
# raise reads this last line: a file that is cut off would end with 0 too, and then it is not there.
[ "$1" != check ] || [ -z "${RAISE_LOOKED:-}" ] || echo "$RAISE_LOOKED"
