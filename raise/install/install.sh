#!/usr/bin/env bash
# Sets two areas of memory and the place of the second Linux aside at every start of this server.
# It writes nothing before all needs are met, and a further call with the same sizes changes nothing.
# The kept disk is made after the restart, by keep.sh.
# Usage: install.sh --region <GiB> --keep <GiB> --second <MiB> [--programs <folder>]
# --programs: the folder with what this release was built to, and with `release`, a list of it (<sha256>  <name>). From
# there comes raise-net, which keeps the list of this server's network. Without the word what is installed stays, and
# where there is no raise-net, machines come back without their network.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
state=/var/lib/raise lib=/usr/lib/raise units=/etc/systemd/system
# What virtax's storage server needs is beside its source.
storage=$here/../../virtax/worker/storage/systemd/keep.conf
network=$here/../net/raise-net.service
# The last one of its folder: a dump tool adds a place for its own second Linux there, and only one can count.
menu=/etc/default/grub.d/zz-raise.cfg grub=/boot/grub/grub.cfg
# Before the 99 that a person's own file has: raise names a word that somebody has switched off again.
panics=/etc/sysctl.d/90-raise.conf
border=$((128 << 20))

region=0 keep=0 second=0 programs=''
while [ $# -gt 0 ]; do
  case $1 in
    # A size that is missing stays empty, and the preflight says what is wanted.
    --region) region=${2:-}; shift $(($# > 1 ? 2 : 1)) ;;
    --keep) keep=${2:-}; shift $(($# > 1 ? 2 : 1)) ;;
    --second) second=${2:-}; shift $(($# > 1 ? 2 : 1)) ;;
    --programs) programs=${2:?--programs needs a folder}; shift 2 ;;
    *) echo "unknown word $1"; exit 1 ;;
  esac
done
for file in "$storage" ${programs:+"$network" "$programs/raise-net" "$programs/release"}; do
  [ -f "$file" ] || { echo "$file is missing: call install.sh in a whole copy of this repository. Nothing was changed."; exit 1; }
done
# A list from another day would say that all is right, or that nothing is. It has the module too, which is no file here.
if [ -n "$programs" ] && ! (cd "$programs" && sha256sum --check --quiet --ignore-missing release > /dev/null 2>&1); then
  echo "$programs/release is not the list of what is in that folder (list.sh). Nothing was changed."
  exit 1
fi
bash "$here/preflight.sh" --region "$region" --keep "$keep" --second "$second" --install || { echo 'Nothing was changed.'; exit 1; }

# The start of the largest piece of memory above 4 GiB. What is below is short, and the second Linux
# and old devices need it.
place() { # place <bytes>
  local best=0 at='' range first last start
  while IFS=- read -r first last; do
    start=$(((0x$first + border - 1) / border * border)) range=$((0x$last + 1 - 0x$first))
    if [ $((0x$first)) -ge $((1 << 32)) ] && [ $((start + $1)) -le $((0x$last + 1)) ] && [ "$range" -gt "$best" ]; then
      best=$range at=$start
    fi
  done < <(sed -n 's/^\([0-9a-f]*-[0-9a-f]*\) : System RAM$/\1/p' /proc/iomem)
  [ -n "$at" ] && printf '0x%x\n' "$at"
}

if [ -f "$state/areas" ]; then
  # shellcheck source=/dev/null
  . "$state/areas"
  if [ "$((REGION_SIZE)) $((KEEP_SIZE)) $SECOND_MIB" != "$((region << 30)) $((keep << 30)) $second" ]; then
    echo "Installed are a region of $((REGION_SIZE >> 30)) GiB, a kept disk of $((KEEP_SIZE >> 30)) GiB and $SECOND_MIB MiB for the second Linux."
    echo 'Other sizes need a removal first. Nothing was changed.'
    exit 1
  fi
else
  at=$(place $(((region + keep) << 30))) || { echo "No single piece of memory above 4 GiB has $((region + keep)) GiB. Nothing was changed."; exit 1; }
  REGION_AT=$at
  REGION_SIZE=$(printf '0x%x' $((region << 30)))
  KEEP_AT=$(printf '0x%x' $((at + (region << 30))))
  KEEP_SIZE=$(printf '0x%x' $((keep << 30)))
  KEEP_ID=$(cat /proc/sys/kernel/random/uuid)
  SECOND_MIB=$second
fi
# A crashkernel= with an address of its own failed in some starts, because the kernel had put itself there.
line="memmap=$((REGION_SIZE >> 20))M\$$REGION_AT memmap=$((KEEP_SIZE >> 20))M!$KEEP_AT crashkernel=${SECOND_MIB}M"

mkdir -p "$state" "$lib"
install -d -o root -m 0700 /keep
if [ ! -d "$state/before" ]; then
  part=$(mktemp -d "$state/before.XXXXXX")
  cp -a /etc/default/grub /etc/default/grub.d "$grub" "$part/"
  cat /proc/cmdline > "$part/cmdline"
  findmnt -rno TARGET,SOURCE,FSTYPE | sort > "$part/mounts"
  systemctl list-unit-files --no-legend --no-pager | sort > "$part/units"
  cut -d' ' -f1 /proc/modules | sort > "$part/modules"
  sync -f "$part"
  mv -T "$part" "$state/before"
fi

changed=0
write() { # write <file> <mode>: from standard input, and only when it differs
  local new
  new=$(mktemp "$state/new.XXXXXX")
  cat > "$new"
  if cmp -s "$new" "$1"; then rm "$new"; else
    chmod "$2" "$new"
    sync "$new"
    mv "$new" "$1"
    changed=1
  fi
}
write "$state/areas" 644 <<< "REGION_AT=$REGION_AT
REGION_SIZE=$REGION_SIZE
KEEP_AT=$KEEP_AT
KEEP_SIZE=$KEEP_SIZE
KEEP_ID=$KEEP_ID
SECOND_MIB=$SECOND_MIB"
for script in apic dumps keep kept; do write "$lib/$script.sh" 755 < "$here/$script.sh"; done
write /etc/modprobe.d/raise.conf 644 <<< "options virtax_host keep_at=$REGION_AT keep_size=$REGION_SIZE"
write "$panics" 644 < "$here/panic.conf"
# At every start systemd does this.
sysctl -q -p "$panics"
write "$units/raise-keep.service" 644 < "$here/raise-keep.service"
write "$units/keep.mount" 644 < <(sed "s/@KEEP_ID@/$KEEP_ID/" "$here/keep.mount")
mkdir -p "$units/virtax-storage.service.d" "$units/virtax-worker.service.d"
write "$units/virtax-storage.service.d/keep.conf" 644 < "$storage"
write "$units/virtax-worker.service.d/raise.conf" 644 < "$here/virtax-worker.conf"
others=$changed changed=0
if [ -n "$programs" ]; then
  write "$lib/release" 644 < "$programs/release"
  others=$others$changed changed=0
  write "$lib/raise-net" 755 < "$programs/raise-net"
  write "$units/raise-net.service" 644 < "$network"
fi
if [[ $others$changed == *1* ]]; then
  systemctl daemon-reload
  systemctl enable --quiet keep.mount
fi
if [ "$changed" = 1 ]; then
  systemctl enable --quiet raise-net.service
  # One that runs is still the older program. Before the restart there is no place for its list, so it is not started.
  ! mountpoint -q /keep || systemctl restart raise-net.service
fi
[ -e "$lib/raise-net" ] || echo 'There is no raise-net here (--programs), so after a crash machines come back without their network.'

# A shell reads the menu file and GRUB reads what comes out of it. Both would eat a bare dollar sign.
in_grub=${line/\$/\\\$}
in_menu=${line/\$/\\\\\\\$}
write "$menu" 644 << MENU
GRUB_CMDLINE_LINUX_DEFAULT=\$(printf '%s' "\$GRUB_CMDLINE_LINUX_DEFAULT" | sed 's/crashkernel=[^ ]*//g')
GRUB_CMDLINE_LINUX="\$(printf '%s' "\$GRUB_CMDLINE_LINUX" | sed 's/crashkernel=[^ ]*//g') $in_menu"
MENU
if ! grep -qF -- "$in_grub" "$grub"; then
  update-grub > /dev/null 2>&1 || { echo 'update-grub failed'; exit 1; }
  grep -qF -- "$in_grub" "$grub" || { echo "the boot menu does not have our line: $line"; exit 1; }
fi

bash "$here/dumps.sh" off
bash "$here/apic.sh" off

if ! grep -qF -- "$line" /proc/cmdline; then
  echo "At the next start $((REGION_SIZE >> 30)) GiB at $REGION_AT and $((KEEP_SIZE >> 30)) GiB at $KEEP_AT are kept, and $SECOND_MIB MiB are set aside for the second Linux."
  echo "Restart this server now. The kept disk is made then, and before that virtax's services do not start again."
elif mountpoint -q /keep; then
  echo 'The kept areas are in force and /keep is mounted.'
  bash "$here/kept.sh" check
else
  echo 'The kept areas are in force, but /keep is not mounted: journalctl -u raise-keep.service -u keep.mount'
  exit 1
fi
