#!/usr/bin/env bash
# Fetches the headers of the pinned kernel (kernel.txt), checks them and prints where they are.
# Nothing is installed: the packages are unpacked into a folder of their own.
set -euo pipefail
list=$(dirname "${BASH_SOURCE[0]}")/kernel.txt
release=$(awk '$1 == "release" { print $2 }' "$list")
cache=${AYW_KERNEL_CACHE:-${TMPDIR:-/tmp}/ayw-kernel}
mkdir -p "$cache"
root=$(mktemp -d "$cache/root.XXXXXX")

seen=0
while read -r _ file sum; do
  seen=$((seen + 1))
  if ! echo "$sum  $cache/$file" | sha256sum --check --status 2> /dev/null; then
    curl -fsSL --retry 3 -o "$cache/$file" "https://launchpad.net/ubuntu/+archive/primary/+files/$file"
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
