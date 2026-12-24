#!/usr/bin/env bash
# Writes down which programs were made together, as <folder>/release. `raise arm` holds what runs on a server against it.
# Usage: list.sh <folder>
# The folder has raise, raise-first, virtax-vmm, virtax-worker, whatever else of raise-* and virtax-* belongs to them, and
# virtax's module: its package (virtax-host-dkms_*_all.deb), or a built virtax_host.ko that names what it was made from.
set -euo pipefail
if [ $# != 1 ] || [ ! -d "$1" ]; then sed -n '3s/^# //p' "$0" >&2; exit 2; fi
cd "$1"
for name in raise raise-first virtax-vmm virtax-worker; do
  [ -f "$name" ] || { echo "$1 has no $name" >&2; exit 1; }
done

# Every server builds the module for its own kernel. The same in all of them is what it was made from.
shopt -s nullglob
packages=(virtax-host-dkms_*_all.deb)
if [ "${#packages[@]}" = 1 ]; then
  # As virtax's own installer takes it.
  source=$(dpkg-deb --fsys-tarfile "${packages[0]}" |
    tar -xO --wildcards --no-wildcards-match-slash './usr/src/virtax-host-*/source.sha256' | sha256sum | cut -d' ' -f1)
elif [ "${#packages[@]}" = 0 ] && [ -f virtax_host.ko ]; then
  source=$(modinfo -F virtax_source ./virtax_host.ko)
else
  echo "$1 has ${#packages[@]} packages of virtax's module and no virtax_host.ko beside them" >&2
  exit 1
fi
[[ $source =~ ^[0-9a-f]{64}$ ]] || { echo "virtax's module in $1 does not say what it was made from" >&2; exit 1; }

programs=(raise)
for file in raise-* virtax-*; do
  # Its unit files and packages are no programs.
  [[ $file == *.* ]] || programs+=("$file")
done
{ sha256sum -- "${programs[@]}"; echo "$source  virtax_host"; } > release.new
mv release.new release
echo "$1/release: ${#programs[@]} programs and the module"
