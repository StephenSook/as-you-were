#!/usr/bin/env bash
# Writes down which programs were made together, as <folder>/release. `raise arm` holds what runs on a server against it.
# Usage: list.sh <folder> [<further folder>...]
# These folders have raise, raise-first, virtax-vmm, virtax-worker, whatever else of raise-* and virtax-* belongs to them, and
# virtax's module: its package (virtax-host-dkms_*_all.deb), or a built virtax_host.ko that names what it was made from.
set -euo pipefail
usage() { sed -n '3s/^# //p' "$0" >&2; exit 2; }
[ $# -gt 0 ] || usage
for folder in "$@"; do [ -d "$folder" ] || usage; done
shopt -s nullglob

declare -A at=()
packages=() module=''
for folder in "$@"; do
  packages+=("$folder"/virtax-host-dkms_*_all.deb)
  [ -n "$module" ] || [ ! -f "$folder/virtax_host.ko" ] || module=$folder/virtax_host.ko
  for file in "$folder"/raise "$folder"/raise-* "$folder"/virtax-*; do
    name=${file##*/}
    # Unit files and packages are no programs, nor is a folder.
    [[ $name != *.* ]] && [ -f "$file" ] || continue
    [ -z "${at[$name]:-}" ] || { echo "$name is there twice: ${at[$name]} and $file" >&2; exit 1; }
    at[$name]=$file
  done
done
for name in raise raise-first virtax-vmm virtax-worker; do
  [ -n "${at[$name]:-}" ] || { echo "there is no $name in $*" >&2; exit 1; }
done

# Every server builds the module for its own kernel. The same in all of them is what it was made from.
if [ "${#packages[@]}" = 1 ]; then
  # As virtax's own installer takes it.
  source=$(dpkg-deb --fsys-tarfile "${packages[0]}" |
    tar -xO --wildcards --no-wildcards-match-slash './usr/src/virtax-host-*/source.sha256' | sha256sum | cut -d' ' -f1)
elif [ "${#packages[@]}" = 0 ] && [ -n "$module" ]; then
  source=$(modinfo -F virtax_source "$(realpath "$module")")
else
  echo "${#packages[@]} packages of virtax's module and no virtax_host.ko beside them in $*" >&2
  exit 1
fi
[[ $source =~ ^[0-9a-f]{64}$ ]] || { echo "virtax's module in $* does not say what it was made from" >&2; exit 1; }

for name in "${!at[@]}"; do printf '%s  %s\n' "$(sha256sum < "${at[$name]}" | cut -d' ' -f1)" "$name"; done |
  LC_ALL=C sort -k 2 > "$1/release.new"
echo "$source  virtax_host" >> "$1/release.new"
mv "$1/release.new" "$1/release"
echo "$1/release: ${#at[@]} programs and the module"
