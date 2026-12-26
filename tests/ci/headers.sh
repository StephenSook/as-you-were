#!/usr/bin/env bash
# Fetches the headers of the pinned kernel (kernel.txt), checks them and prints where they are.
# Nothing is installed: the packages are unpacked into a folder of their own. The downloaded packages
# are kept in a folder that only this user may write, and are checked against their hash at every use.
# All calls for the same packages give the same folder. Each one unpacks them anew, compares that with
# what is there, file by file, and takes its own copy away again.
set -euo pipefail
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/fetch.sh"
list=$(dirname "${BASH_SOURCE[0]}")/kernel.txt
release=$(awk '$1 == "release" { print $2 }' "$list")
mapfile -t from < <(awk '$1 == "from" { print $2 }' "$list")
[ "${#from[@]}" -ge 1 ] || { echo 'kernel.txt says no place to fetch from' >&2; exit 1; }
cache=${AYW_KERNEL_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/ayw-kernel}
mkdir -p "$(dirname "$cache")"
if [ ! -e "$cache" ] && [ ! -L "$cache" ]; then mkdir -m 0700 "$cache"; fi
if [ -L "$cache" ] || [ ! -d "$cache" ] || [ ! -O "$cache" ] || [ "$(stat -c %a "$cache")" != 700 ]; then
  echo "$cache is not private: it must be a folder of this user with mode 0700, not a link" >&2
  exit 1
fi
new=$(mktemp -d "$cache/new.XXXXXX")
trap '[ ! -d "$new" ] || rm -r -- "$new"' EXIT

seen=0
while read -r _ file sum; do
  seen=$((seen + 1))
  if ! echo "$sum  $cache/$file" | sha256sum --check --status 2> /dev/null; then
    # Into a new file, which takes the name only after its hash was found right.
    part=$(mktemp "$cache/part.XXXXXX")
    fetch_any "$sum" "$part" "${from[@]/%//$file}" >&2 || exit 1
    mv -fT "$part" "$cache/$file"
  fi
  echo "$sum  $cache/$file" | sha256sum --check >&2
  dpkg-deb -x "$cache/$file" "$new"
done < <(grep '^package ' "$list")
if [ "$seen" -lt 1 ] || [ -z "$release" ]; then
  echo 'kernel.txt names no kernel' >&2
  exit 1
fi

headers=usr/src/linux-headers-$release
[ -d "$new/$headers" ] || { echo "the packages hold no $headers" >&2; exit 1; }
root=$cache/root-$(grep '^package ' "$list" | sha256sum | cut -c1-16)
# When two calls come at once, one of them gives the folder its name, and the other one finds it there.
if [ -e "$root" ] || ! mv -T "$new" "$root" 2> /dev/null; then
  if ! diff -r --no-dereference "$new" "$root" >&2; then
    echo "$root is not what the packages hold: a program wrote into it. Take that folder away and call this again" >&2
    exit 1
  fi
fi
echo "$root/$headers"
