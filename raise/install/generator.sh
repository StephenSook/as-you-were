#!/bin/sh
# /usr/lib/systemd/system-generators/raise: systemd runs this at every start before it reads its units.
# The kept disk and what virtax's services need for it are there in a start that has the kept memory, and in every start
# after one that had it: then the files that say which machines must not be started again are missed. When the very first
# start with it does not come up, the next one is as if we were not there.
lib=/usr/lib/raise
words=$(sed 's/ crashkernel=.*//' "$lib/line")
# Without any words grep would find them on every line.
[ -e "$lib/came-up" ] || { [ -n "$words" ] && grep -qF -- "$words" /proc/cmdline; } || exit 0
cd "$1" || exit 1
mkdir -p multi-user.target.wants virtax-storage.service.d virtax-worker.service.d
for unit in keep.mount raise-keep.service; do ln -s "$lib/units/$unit" "$unit"; done
ln -s ../keep.mount multi-user.target.wants/
if [ -e "$lib/raise-net" ]; then
  ln -s "$lib/units/raise-net.service" raise-net.service
  ln -s ../raise-net.service multi-user.target.wants/
fi
if [ -e "$lib/raise" ]; then
  mkdir -p timers.target.wants
  for unit in raise-arm.service raise-watch.service raise-watch.timer; do ln -s "$lib/units/$unit" "$unit"; done
  ln -s ../raise-arm.service multi-user.target.wants/
  ln -s ../raise-watch.timer timers.target.wants/
fi
if grep -q 'raise\.boot=' /proc/cmdline; then
  for unit in raise-watchdog.service raise-remember.service; do
    ln -s "$lib/units/$unit" "$unit"
    ln -s "../$unit" multi-user.target.wants/
  done
  # Behind the one of netplan, which has another name for the same.
  mkdir -p systemd-networkd-wait-online.service.d
  ln -s "$lib/units/any-card.conf" systemd-networkd-wait-online.service.d/raise.conf
else
  # That a second Linux came up says nothing about a usual start.
  ln -s "$lib/units/raise-came-up.service" raise-came-up.service
  ln -s ../raise-came-up.service multi-user.target.wants/
fi
ln -s "$lib/units/virtax-storage.conf" virtax-storage.service.d/keep.conf
ln -s "$lib/units/virtax-worker.conf" virtax-worker.service.d/raise.conf
