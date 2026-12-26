#!/usr/bin/env bash
# Looks whether virtax's storage server and its worker run with their folders in /keep. One that was started before the
# installation does not, and a crash takes what it has. And whether only root gets into /keep, and all our units are there,
# and what hangs them in.
# Usage: kept.sh check
#   says NOT PROTECTED with the reason and ends with 1 when there is one
set -euo pipefail
[ "$*" = check ] || { echo 'usage: kept.sh check'; exit 2; }

bad=0
while read -r unit word; do
  pid=$(systemctl show --property MainPID --value "$unit")
  # One that does not run has nothing to lose, and it gets the folders when it starts.
  if [ "$pid" != 0 ] && ! grep -qzxF "$word" "/proc/$pid/environ"; then
    echo "NOT PROTECTED: $unit was started without /keep: systemctl restart $unit"
    bad=1
  fi
done << 'UNITS'
virtax-storage.service VIRTAX_KEEP_STORAGE=/keep/storage
virtax-worker.service VIRTAX_KEEP_MACHINES=/keep/machines
UNITS
if [ "$(stat -c '%U %a' /keep)" != 'root 700' ]; then
  echo 'NOT PROTECTED: others than root get into /keep, where the state of machines is: chown root /keep && chmod 700 /keep'
  bad=1
fi
# Without the timer, as an example, nothing would look any more, and nothing would say so. These are all that install.sh
# writes: tests/qemu/test_kept.py compares them.
for unit in keep.mount raise-{keep,came-up,watchdog,remember,arm,watch,net}.service raise-watch.timer virtax-{storage,worker}.conf any-card.conf; do
  if [ ! -s "/usr/lib/raise/units/$unit" ]; then
    echo "NOT PROTECTED: /usr/lib/raise/units/$unit is not there: call install.sh once more"
    bad=1
  fi
done
# Without it systemd has none of them after its next look at the units, and starts virtax's services without our folders.
generator=/usr/lib/systemd/system-generators/raise
if [ -d "$generator" ]; then
  echo "NOT PROTECTED: $generator is a folder: remove it and call install.sh once more"
  bad=1
elif [ ! -s "$generator" ] || [ ! -x "$generator" ]; then
  echo "NOT PROTECTED: $generator is not there, or is no program: call install.sh once more"
  bad=1
elif ! cmp -s /usr/lib/raise/generator.sh "$generator"; then
  echo "NOT PROTECTED: $generator is not the one that install.sh wrote: call it once more"
  bad=1
fi
# In these folders systemd looks first. One of the same name there, or a link to nothing, takes the place of ours.
for folder in /run /etc /usr/local/lib; do
  other=$folder/systemd/system-generators/raise
  if [ -e "$other" ] || [ -L "$other" ]; then
    echo "NOT PROTECTED: systemd takes $other in the place of $generator: remove it"
    bad=1
  fi
done
[ "$bad" = 0 ] || exit 1
# raise reads this last line: a file that is cut off would end with 0 too, and then it is not there.
[ -z "${RAISE_LOOKED:-}" ] || echo "$RAISE_LOOKED"
