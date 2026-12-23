#!/usr/bin/env bash
# Makes the image of the second Linux: its first program and the few kernel modules that it loads itself.
# usage: build.sh --first <raise-first> --out <file> [--kernel <release>] [--add <folder>]...
# The same input gives the same bytes. --add lays a folder over the image; the last one counts.
set -euo pipefail

usage() { sed -n '3,4s/^# //p' "$0" >&2; exit 2; }

first='' out='' release=$(uname -r) add=()
while [ $# -gt 0 ]; do
  [ $# -ge 2 ] || usage
  case $1 in
    --first) first=$2 ;;
    --out) out=$2 ;;
    --kernel) release=$2 ;;
    --add) add+=("$2") ;;
    *) usage ;;
  esac
  shift 2
done
[ -n "$first" ] && [ -n "$out" ] || usage

tree=$(mktemp -d)
trap 'rm -r -- "$tree"' EXIT
install -D -m 755 "$first" "$tree/init"
if grep -q INTERP <<< "$(readelf -l "$tree/init")"; then
  echo "$first needs libraries, and there are none in the image" >&2
  exit 1
fi

# The kept disk's driver with everything it needs, in the order in which it loads.
mkdir "$tree/modules"
modprobe --set-version "$release" --show-depends --ignore-install nd_pmem | while read -r kind path _; do
  [ "$kind" = insmod ] || continue
  name=$(basename "${path%%.ko*}").ko
  case $path in
    *.zst) zstd -q -d -o "$tree/modules/$name" "$path" ;;
    *.xz) xz -d -c "$path" > "$tree/modules/$name" ;;
    *.gz) gzip -d -c "$path" > "$tree/modules/$name" ;;
    *) cp "$path" "$tree/modules/$name" ;;
  esac
  echo "$name" >> "$tree/modules/order"
done
[ -s "$tree/modules/order" ] || { echo "Linux $release has no module nd_pmem" >&2; exit 1; }

for folder in "${add[@]}"; do cp -a -- "$folder/." "$tree/"; done
find "$tree" -exec touch -h -d @0 {} +
(cd "$tree" && find . -mindepth 1 -printf '%P\0' | LC_ALL=C sort -z |
  cpio -o -0 -H newc --quiet --owner 0:0 --reproducible) > "$out.new"
mv -- "$out.new" "$out"
echo "$out: $(stat -c %s "$out") bytes for Linux $release, sha256 $(sha256sum < "$out" | cut -c1-64)"
