#!/usr/bin/env bash
# Makes the image of the second Linux: its first program and the few kernel modules that it loads itself. Those are the
# ones that the kernel's package put into /lib/modules here, so the image is put together on the server that it is for.
# usage: build.sh --first <raise-first> --out <file> [--kernel <release>] [--module <virtax_host.ko>] [--driver <name>]...
#                 [--add <folder>]...
# The same input gives the same bytes. --add lays a folder over the image; the last one counts. --driver is for one that
# a program of such a folder loads, for a drive that no driver built into the kernel knows. Without --module the
# image gets the virtax_host that this release would load. It has to be the build that runs when the image is loaded.
# On a server that keeps no machines (../install/role.sh) there is no such module, and the image has none for machines.
set -euo pipefail

usage() { sed -n '4,8s/^# //p' "$0" >&2; exit 2; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

first='' out='' release=$(uname -r) host='' add=() drivers=()
while [ $# -gt 0 ]; do
  [ $# -ge 2 ] || usage
  case $1 in
    --first) first=$2 ;;
    --out) out=$2 ;;
    --kernel) release=$2 ;;
    --module) host=$2 ;;
    --driver) drivers+=("$2") ;;
    --add) add+=("$2") ;;
    *) usage ;;
  esac
  shift 2
done
if [ -z "$first" ] || [ -z "$out" ]; then usage; fi

# Who names virtax's module has machines to keep.
keeps=machines
role=$here/../install/role.sh
# Installed, all of it lies in one folder.
[ -f "$role" ] || role=$here/role.sh
[ -n "$host" ] || keeps=$(bash "$role")

# Who calls it makes no difference in the bytes.
umask 022
tree=$(mktemp -d)
trap 'rm -r -- "$tree"' EXIT
install -D -m 755 "$first" "$tree/init"
echo "$keeps" > "$tree/keeps"
if grep -q INTERP <<< "$(readelf -l "$tree/init")"; then
  echo "$first needs libraries, and there are none in the image" >&2
  exit 1
fi

# A list for each driver, and the driver itself with everything it needs, in the order in which it loads.
mkdir "$tree/modules"
pack() { # pack <driver> [<module that has to be there before it>...]
  local list=$tree/modules/$1 module kind path name
  for module in "${@:2}" "$1"; do
    modprobe --set-version "$release" --show-depends --ignore-install "$module"
  done | while read -r kind path _; do
    [ "$kind" = insmod ] || continue
    name=$(basename "${path%%.ko*}").ko
    if [ ! -e "$tree/modules/$name" ]; then
      case $path in
        *.zst) zstd -q -d -o "$tree/modules/$name" "$path" ;;
        *.xz) xz -d -c "$path" > "$tree/modules/$name" ;;
        *.gz) gzip -d -c "$path" > "$tree/modules/$name" ;;
        *) cp "$path" "$tree/modules/$name" ;;
      esac
    fi
    echo "$name" >> "$list"
  done
  [ -s "$list" ] || { echo "Linux $release has no module $1" >&2; exit 1; }
}
pack nd_pmem
pack hpwdt
pack i6300esb
pack iTCO_wdt lpc_ich
pack sp5100_tco
# For the registers of the local APIC, on a server where they are reached by numbers. Not where it is a part of the kernel,
# and a kernel without it does for every other server.
# ignored: that is what modprobe says of such a kernel, and then nothing is packed.
msr=$(modprobe --set-version "$release" --show-depends --ignore-install msr 2> /dev/null || true)
if grep -q '^insmod ' <<< "$msr"; then pack msr; fi
for driver in "${drivers[@]}"; do
  [ -e "$tree/modules/$driver" ] || pack "$driver"
done
if [ "$keeps" = machines ]; then
  pack kvm_amd
  pack kvm_intel
  if [ -n "$host" ]; then
    made_for=$(modinfo -F vermagic "$host")
    [ "${made_for%% *}" = "$release" ] || { echo "$host is built for Linux ${made_for%% *}, not for $release" >&2; exit 1; }
    [ -z "$(modinfo -F depends "$host")" ] || { echo "$host needs other modules, and this script does not know them" >&2; exit 1; }
    cp "$host" "$tree/modules/virtax_host.ko"
    echo virtax_host.ko > "$tree/modules/virtax_host"
  else
    pack virtax_host
  fi
  # Every device that machines need is in the kernel or in the image.
  while read -r device module; do
    [ "$device" != '#' ] || continue
    grep -q "/${module//_/[-_]}\.ko$" "/lib/modules/$release/modules.builtin" || [ -e "$tree/modules/$module" ] || pack "$module"
  done < "$here/devices"
fi

for folder in "${add[@]}"; do cp -a -- "$folder/." "$tree/"; done
find "$tree" -exec touch -h -d @0 {} +
(cd "$tree" && find . -mindepth 1 -printf '%P\0' | LC_ALL=C sort -z |
  cpio -o -0 -H newc --quiet --owner 0:0 --reproducible) > "$out.new"
mv -- "$out.new" "$out"
echo "$out: $(stat -c %s "$out") bytes for Linux $release and a server that keeps $keeps, sha256 $(sha256sum < "$out" | cut -c1-64)"
