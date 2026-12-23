#!/usr/bin/env bash
# Fetches the headers of the pinned kernel (kernel.txt), checks them and prints where they are.
# Nothing is installed: the packages are unpacked into a folder of their own. The downloaded packages
# are kept in a folder that only this user may write, and are checked against their hash at every use.
set -euo pipefail
list=$(dirname "${BASH_SOURCE[0]}")/kernel.txt
release=$(awk '$1 == "release" { print $2 }' "$list")
from=$(awk '$1 == "from" { print $2 }' "$list")
[ -n "$from" ] || { echo 'kernel.txt says no place to fetch from' >&2; exit 1; }
cache=${AYW_KERNEL_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/ayw-kernel}
mkdir -p "$(dirname "$cache")"
if [ ! -e "$cache" ] && [ ! -L "$cache" ]; then mkdir -m 0700 "$cache"; fi
if [ -L "$cache" ] || [ ! -d "$cache" ] || [ ! -O "$cache" ] || [ "$(stat -c %a "$cache")" != 700 ]; then
  echo "$cache is not private: it must be a folder of this user with mode 0700, not a link" >&2
  exit 1
fi
root=$(mktemp -d "$cache/root.XXXXXX")

seen=0
while read -r _ file sum; do
  seen=$((seen + 1))
  if ! echo "$sum  $cache/$file" | sha256sum --check --status 2> /dev/null; then
    # Into a new file, which takes the name only after its hash was found right.
    part=$(mktemp "$cache/part.XXXXXX")
    # No second try: a server that refuses is not asked again.
    if ! curl -fsSL -o "$part" "$from/$file" ||
      ! echo "$sum  $part" | sha256sum --check >&2; then
      rm -f "$part"
      exit 1
    fi
    mv -fT "$part" "$cache/$file"
  fi
  echo "$sum  $cache/$file" | sha256sum --check >&2
  dpkg-deb -x "$cache/$file" "$root"
done < <(grep '^package ' "$list")
if [ "$seen" -lt 1 ] || [ -z "$release" ]; then
  echo 'kernel.txt names no kernel' >&2
  exit 1
fi

headers=$root/usr/src/linux-headers-$release
[ -d "$headers" ] || { echo "the packages hold no $headers" >&2; exit 1; }
echo "$headers"
