#!/usr/bin/env bash
# Sets two areas of memory and the place of the second Linux aside at every start of this server.
# It writes nothing before all needs are met, and a further call with the same sizes changes nothing.
# The kept disk is made after the restart, by keep.sh. That first start is a try: when it does not come up, the next one
# is as before (menu.sh, and start.sh where GRUB cannot write). So is the first start with another size for the second
# Linux, and behind it are the last words that came up.
# Usage: install.sh [--region <GiB>] --keep <GiB> [--machines <number>] [--second <MiB>] [--programs <folder>] [--console]
# --region: the kept memory of machines. A server with only an ingress node has none (role.sh): it keeps connections.
# --machines: how many machines this server may have at most. Without the word it is what the region holds (size.sh).
# --second: what is set aside for the second Linux. Without the word it is as much as it needs for so many machines.
# It ends with 3 on a server that has nothing to keep, as one with only a control node, and changes nothing there.
# --programs: the folder with what this release was built to, and with `release`, a list of it (<sha256>  <name>, made by
# list.sh). From there come the programs that load the second Linux and those that go into its image. Then the server
# makes itself ready at every start (arm.sh). Without the word what is installed stays, and where nothing is, nothing is
# loaded: a crash ends every machine as before.
# --console: somebody can choose in this server's boot menu, so the first start is no try.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
state=/var/lib/raise lib=/usr/lib/raise generator=/usr/lib/systemd/system-generators/raise
# What virtax's storage server needs is beside its source. A release has it here (tests/qemu/release.sh).
storage=$here/../storage/keep.conf
[ -f "$storage" ] || storage=$here/../../virtax/worker/storage/systemd/keep.conf
network=$here/../net/raise-net.service
ours=(raise raise-first raise-next raise-net raise-state)
# The last one of its folder: a dump tool adds a place for its own second Linux there, and only one can count.
menu=/etc/default/grub.d/zz-raise.cfg grub=/boot/grub/grub.cfg
# Before the 99 that a person's own file has: raise names a word that somebody has switched off again.
panics=/etc/sysctl.d/90-raise.conf
hangs=/etc/systemd/system.conf.d/90-raise.conf
command=/usr/local/sbin/raise last=/usr/lib/systemd/system-shutdown/raise.shutdown

region=0 keep=0 machines='' second=least programs='' console=''
while [ $# -gt 0 ]; do
  case $1 in
    # A size that is missing stays empty, and the preflight says what is wanted.
    --region) region=${2:-}; shift $(($# > 1 ? 2 : 1)) ;;
    --keep) keep=${2:-}; shift $(($# > 1 ? 2 : 1)) ;;
    --machines) machines=${2:-none}; shift $(($# > 1 ? 2 : 1)) ;;
    --second) second=${2:-}; shift $(($# > 1 ? 2 : 1)) ;;
    --programs) programs=${2:?--programs needs a folder}; shift 2 ;;
    --console) console=--console; shift ;;
    *) echo "unknown word $1"; exit 1 ;;
  esac
done
files=("$storage" "$here/../image/build.sh" "$here/../image/devices" "$here/../net/image.sh" "$network")
[ -z "$programs" ] || files+=("${ours[@]/#/$programs/}" "$programs/release")
for file in "${files[@]}"; do
  [ -f "$file" ] || { echo "$file is missing: call install.sh in a whole copy of this repository. Nothing was changed."; exit 1; }
done
# A list from another day would say that all is right, or that nothing is. It has the module too, which is no file here.
# And one without a program of ours could not say that it is gone from the drive.
listed() {
  local program
  (cd "$programs" && sha256sum --check --quiet --ignore-missing release > /dev/null 2>&1) || return 1
  for program in "${ours[@]}"; do grep -q "  $program\$" "$programs/release" || return 1; done
}
if [ -n "$programs" ] && ! listed; then
  echo "$programs/release is not the list of what is in that folder (list.sh). Nothing was changed."
  exit 1
fi
if grep -q 'raise\.boot=' /proc/cmdline; then
  echo 'This Linux woke up after a crash. Restart the server first. Nothing was changed.'
  exit 1
fi
keeps=$(bash "$here/role.sh") || { rc=$?; echo 'Nothing was changed.'; exit "$rc"; }
# came-up.sh and remove.sh have the same lock. No start is called a good one while its words change here.
install -d -m 0700 /run/raise
exec 7> /run/raise/install.lock
flock -w 60 7 || { echo 'Another call of the installer runs, or a removal. Nothing was changed.'; exit 1; }
sizes=(--region "$region" --keep "$keep" ${machines:+--machines "$machines"})
[ "$second" = least ] || sizes+=(--second "$second")
bash "$here/preflight.sh" "${sizes[@]}" ${programs:+--programs "$programs"} --install $console || { echo 'Nothing was changed.'; exit 1; }

asked=$second
if [ "$asked" = least ]; then
  second=$(bash "$here/size.sh" "$region" "$keep" ${machines:+"$machines"})
  second=${second%% *}
fi
if [ -f "$state/areas" ]; then
  # shellcheck source=/dev/null
  . "$state/areas"
  # What it has is never made less without being told so.
  before=$SECOND_MIB
  if [ "$asked" != least ] || [ "$SECOND_MIB" -lt "$second" ]; then SECOND_MIB=$second; fi
  [ "$SECOND_MIB" = "$before" ] || SECOND_WORDS=''
  if [ "$((REGION_SIZE)) $((KEEP_SIZE))" != "$((region << 30)) $((keep << 30))" ]; then
    echo "Installed are a region of $((REGION_SIZE >> 30)) GiB and a kept disk of $((KEEP_SIZE >> 30)) GiB."
    echo 'Other sizes need a removal first. Nothing was changed.'
    exit 1
  fi
else
  at=$(bash "$here/place.sh" areas $((region + keep))) || { echo "No single piece of memory above 4 GiB has $((region + keep)) GiB. Nothing was changed."; exit 1; }
  REGION_AT=$at
  [ "$region" != 0 ] || REGION_AT=0x0
  REGION_SIZE=$(printf '0x%x' $((region << 30)))
  KEEP_AT=$(printf '0x%x' $((at + (region << 30))))
  KEEP_SIZE=$(printf '0x%x' $((keep << 30)))
  # Always the same on one server: what an earlier installation has left in this memory is ours too.
  KEEP_ID=$(systemd-id128 machine-id --app-specific=5b1f0c5e2d8e4b6f9a53c7d1e0f2a846 --uuid)
  SECOND_MIB=$second
fi
# Asked only when the size is another one: the map of a later start can differ a little, and other words need a restart.
if [ -z "${SECOND_WORDS:-}" ]; then
  at=$REGION_AT
  [ "$keeps" = machines ] || at=$KEEP_AT
  said=$(bash "$here/place.sh" second "$SECOND_MIB" "$at" $((REGION_SIZE + KEEP_SIZE)))
  SECOND_WORDS=${said%%$'\n'*}
fi
# A crashkernel= with an address of its own failed in some starts, because the kernel had put itself there. And a start
# that ends in a panic has to go on to the next one, not stand still. For an orderly change of kernels this one would set
# aside twice what is reserved at the start, and the place of the second Linux counts there: then its own programs ran out
# of memory. That is kho.
line="memmap=$((KEEP_SIZE >> 20))M!$KEEP_AT $SECOND_WORDS panic=10 kho=off"
[ "$keeps" != machines ] || line="memmap=$((REGION_SIZE >> 20))M\$$REGION_AT $line"

# shellcheck source=/dev/null
. "$here/packages.sh"
mkdir -p "$state" "$lib/units"
# For remove.sh, which takes away only what was made here.
[ -d /keep ] || : > "$state/keep-made"
install -d -o root -m 0700 /keep
if [ ! -d "$state/before" ]; then
  part=$(mktemp -d "$state/before.XXXXXX")
  cp -a /etc/default/grub /etc/default/grub.d "$grub" "$part/"
  cat /proc/cmdline > "$part/cmdline"
  findmnt -rno TARGET,SOURCE,FSTYPE | sort > "$part/mounts"
  systemctl list-unit-files --no-legend --no-pager | sort > "$part/units"
  cut -d' ' -f1 /proc/modules | sort > "$part/modules"
  systemctl list-units --failed --plain --no-legend --no-pager | cut -d' ' -f1 > "$part/failed"
  # What the running kernel does on its own errors without us, for remove.sh. A server may have no counter for hangs.
  sysctl -e kernel.panic_on_oops kernel.hardlockup_panic kernel.panic > "$part/panics"
  sync -f "$part"
  mv -T "$part" "$state/before"
fi

changed=0
write() { # write <file> <mode>: from standard input, and only when it or its mode differs
  local new
  new=$(mktemp "$state/new.XXXXXX")
  cat > "$new"
  # The program before the pipe can have failed, and nobody hears of that.
  [ -s "$new" ] || { rm "$new"; echo "nothing was made for $1, so it stays as it is"; exit 1; }
  if cmp -s "$new" "$1" && [ "$(stat -c %a "$1")" = "$2" ]; then rm "$new"; else
    chmod "$2" "$new"
    sync "$new"
    mv -T "$new" "$1" # not into it, when somebody has made a folder there
    changed=1
  fi
}
write "$state/areas" 644 <<< "REGION_AT=$REGION_AT
REGION_SIZE=$REGION_SIZE
KEEP_AT=$KEEP_AT
KEEP_SIZE=$KEEP_SIZE
KEEP_ID=$KEEP_ID
SECOND_MIB=$SECOND_MIB
SECOND_WORDS='$SECOND_WORDS'"
# The last words that came up. An older installer left this file empty, and then they are those of before.
if [ -e "$lib/came-up" ] && [ ! -s "$lib/came-up" ]; then write "$lib/came-up" 644 < "$lib/line"; fi
good=''
[ ! -e "$lib/came-up" ] || good=$(cat "$lib/came-up")
write "$lib/line" 644 <<< "$line"
for script in apic arm boot came-up dumps generator keep kept names processor restart role size start watchdog; do write "$lib/$script.sh" 755 < "$here/$script.sh"; done
mkdir -p /etc/udev/rules.d
write /etc/udev/rules.d/61-raise-names.rules 644 < "$here/names.rules"
# The Linux that runs has taken the memory of the kept disk for itself when it does not know of it.
[ -e "$state/used" ] || bash "$lib/keep.sh" used
[ "$keeps" != machines ] ||
  write /etc/modprobe.d/raise.conf 644 <<< "options virtax_host keep_at=$REGION_AT keep_size=$REGION_SIZE"
# What the running kernel did without us, for remove.sh: from `before`, which is whole on the drive before anything here
# changed. A copy of its own, written beside our file and not synced, was empty after a crash in the second after it, and a
# further run took our file for proof that it was there.
if [ ! -s "$state/panics" ]; then
  if [ -s "$state/before/panics" ]; then
    write "$state/panics" 644 < "$state/before/panics"
  elif [ ! -e "$panics" ]; then
    write "$state/panics" 644 < <(sysctl -e kernel.panic_on_oops kernel.hardlockup_panic kernel.panic)
  else
    echo "note: what this kernel did on its own errors before the installation is not written down here, so a removal leaves that as it is now"
  fi
fi
write "$panics" 644 < "$here/panic.conf"
# At every start systemd does this.
sysctl -q -p "$panics"
mkdir -p "${hangs%/*}"
write "$hangs" 644 < "$here/watchdog.conf"
mkdir -p "${last%/*}"
[ -L "$last" ] || ln -s "$lib/restart.sh" "$last"
for unit in keep.mount raise-{keep,came-up,watchdog,remember,arm,watch}.service raise-watch.timer; do
  text=$(sed "s/@KEEP_SIZE@/$((KEEP_SIZE))/" "$here/$unit") || { echo "$unit could not be made, so the old one stays"; exit 1; }
  write "$lib/units/$unit" 644 <<< "$text"
done
write "$lib/units/virtax-storage.conf" 644 < "$storage"
write "$lib/units/virtax-worker.conf" 644 < "$here/virtax-worker.conf"
write "$lib/units/any-card.conf" 644 < "$here/any-card.conf"
mkdir -p "${generator%/*}"
write "$generator" 755 < "$here/generator.sh"
write "$lib/build.sh" 755 < "$here/../image/build.sh"
write "$lib/devices" 644 < "$here/../image/devices"
write "$lib/net-image.sh" 755 < "$here/../net/image.sh"
write "$lib/units/raise-net.service" 644 < "$network"
if [ -n "$programs" ]; then
  write "$lib/release" 644 < "$programs/release"
  # raise is the last one: where it is, arm.sh works.
  for program in raise-first raise-next raise-net raise-state raise; do write "$lib/$program" 755 < "$programs/$program"; done
fi
[ "$changed" = 0 ] || systemctl daemon-reload
[ -e "$lib/raise" ] || echo "The programs are not here (--programs), so nothing is loaded and a crash ends every machine as before."
if [ -e "$lib/raise" ] && [ ! -e "$command" ]; then ln -s "$lib/raise" "$command"; fi

# Of two crashkernel= only one counts. That of a dump tool comes back in a start without ours.
write "$menu" 644 << 'MENU'
RAISE_USUAL=$(printf '%s\n' $GRUB_CMDLINE_LINUX $GRUB_CMDLINE_LINUX_DEFAULT | sed -n '/^crashkernel=/p' | xargs)
export RAISE_USUAL
GRUB_CMDLINE_LINUX_DEFAULT=$(printf '%s' "$GRUB_CMDLINE_LINUX_DEFAULT" | sed 's/crashkernel=[^ ]*//g')
GRUB_CMDLINE_LINUX="$(printf '%s' "$GRUB_CMDLINE_LINUX" | sed 's/crashkernel=[^ ]*//g') \${raise}"
MENU
write /etc/grub.d/01_raise 755 < "$here/menu.sh"
write /etc/grub.d/42_raise 755 < "$here/menu-without.sh"
sum=$(sha256sum <<< "$line" | cut -c1-12)
# What GRUB would start with when it does not know that these words came up.
behind=$good
[ "$(grub-editenv - list | sed -n 's/^raise_good=//p')" != "$sum" ] || behind=''
has_ours() { # has_ours <boot menu>
  local words
  # These words can be in it as the last good ones, behind a try of others.
  grep -qF -- "\"$sum\" ]" "$1" || return 1
  for words in "$line" ${behind:+"$behind"}; do grep -qxF -- "  set raise=\"${words/\$/\\\$}\"" "$1" || return 1; done
  grep -qE '^\s*linux\s.* \$\{raise\}( |$)' "$1"
}
lacks() { # lacks <boot menu>: the files that its Linuxes start from and that are not there. Those of other systems lie elsewhere
  awk '$1 == "linux" { ours = / \$\{raise\}( |$)/; if (ours) print $2 } $1 == "initrd" && ours { for (i = 2; i <= NF; i++) print $i }' "$1" |
    sort -u | while read -r file; do [ -f "/boot/${file##*/}" ] || echo "$file"; done
}
if ! has_ours "$grub"; then
  # update-grub writes over the menu that is there. A power cut in the middle of that would leave half of one.
  new=$(realpath "$grub").raise
  grub-mkconfig -o "$new" > /dev/null 2>&1 || { rm -f "$new"; echo 'grub-mkconfig failed, the boot menu is the old one'; exit 1; }
  has_ours "$new" || { echo "the new boot menu $new does not have our line, so it stays the old one: $line"; exit 1; }
  missing=$(lacks "$new" | xargs)
  [ -z "$missing" ] || { echo "the new boot menu $new names files that are not there, so it stays the old one: $missing"; exit 1; }
  sync "$new"
  mv "$new" "$(realpath "$grub")"
fi
# From here on packages may change again.
exec 8>&-

# These words came up, and GRUB may have lost its note of that.
[ "$good" != "$line" ] || [ -z "$behind" ] || grub-editenv - set raise_state=ok "raise_good=$sum"
bash "$here/dumps.sh" off
[ "$keeps" != machines ] || bash "$here/apic.sh" off
[ "$keeps" = machines ] || echo 'This server keeps connections, no machines.'

tried=$(grub-editenv - list | sed -n 's/^raise_state=//p')
if ! grep -qF -- "$line" /proc/cmdline; then
  if [ "$good" = "$line" ]; then
    echo 'This start is without kept memory. After a restart it is there again.'
    exit 0
  fi
  before='without it' after='as before the installation' again='Restart this server now'
  if [ -n "$good" ]; then
    before='with the words from before' after='with the words from before'
  fi
  case $tried in again | failed | started) echo "The start with kept memory did not come up, and this one is $before. The next one tries once more." ;; esac
  next=try
  bash "$here/writes.sh" > /dev/null || next=start
  if [ -n "$console" ]; then
    next=ok
    grub-editenv - set "raise_good=$sum"
  fi
  [ "$tried" = "$next" ] || grub-editenv - set "raise_state=$next"
  kept="$((KEEP_SIZE >> 30)) GiB at $KEEP_AT"
  [ "$keeps" != machines ] || kept="$((REGION_SIZE >> 30)) GiB at $REGION_AT and $kept"
  echo "At the next start $kept are kept, and $SECOND_MIB MiB are set aside for the second Linux."
  [ "$next" != start ] || again+=" with $lib/start.sh, because GRUB cannot note here that a start failed: it gets the new line after a good one"
  if [ -z "$good" ]; then echo "$again. The kept disk is made then."
  else echo "$again: the words for the next start are others, with $SECOND_MIB MiB for the second Linux, and this server is not protected before that."; fi
  [ -n "$console" ] || echo "If that start does not come up, press reset once: the start after it is $after."
elif findmnt -n -t ext4 --mountpoint /keep > /dev/null; then
  # What is started below waits for this start to be called a good one, and that waits for this lock.
  exec 7>&-
  echo 'The kept areas are in force and /keep is mounted.'
  if [ ! -e "$lib/raise" ]; then
    echo 'NOT PROTECTED: no second Linux is loaded, because this installer was never called with the programs (--programs)'
    exit 1
  else
    # What runs is still the older program, and the image has older ones too.
    # ignored: the last line asks for every reason.
    [ "$changed" = 0 ] || systemctl restart raise-net.service raise-arm.service || true
    systemctl start raise-watch.timer
    "$lib/raise" status
  fi
else
  echo 'The kept areas are in force, but the kept disk is not mounted, so a crash ends every machine here:'
  cat /run/raise/refused 2> /dev/null || echo 'journalctl -b -u raise-keep.service -u keep.mount'
  exit 1
fi
