#!/usr/bin/env bash
# Asks the type information of the pinned kernel for every name that raise looks up in it (raise/state/src/names.rs).
# The computer that runs the checks has another kernel, so there that test leaves itself out, and nobody would see it.
# Nothing is installed: three files come out of Ubuntu's packages, which are checked by the sums that the test servers use.
# Usage: types.sh, or on a server that runs this very kernel: types.sh compare
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=/dev/null
. "$here/fetch.sh"
# One of the packages has 167 MB. The last limit counts.
curl_limits+=(--max-time 300)
list=$here/../qemu/packages.txt
release=$(awk '$1 == "release" { print $2 }' "$here/kernel.txt")
[ -n "$release" ] || { echo 'kernel.txt names no kernel'; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/types"

package() { # package <image or modules>
  local sum path
  read -r sum _ path < <(grep "/linux-$1-${release}_" "$list") || { echo "packages.txt has no linux-$1 of $release"; exit 1; }
  fetch_any "$sum" "$work/$1.deb" "https://archive.ubuntu.com/ubuntu/$path" \
    "https://snapshot.ubuntu.com/ubuntu/20261223T000000Z/$path"
}
part() { # part <image or modules> <a file in that package>
  dpkg-deb --fsys-tarfile "$work/$1.deb" | tar -xO --wildcards "$2"
}
types() { # types <a program or module of the kernel> <name>
  objcopy --dump-section ".BTF=$work/types/$2" "$1" "$work/rest"
}

package image
part image "*/boot/vmlinuz-$release" > "$work/vmlinuz"
# What the kernel's own start unpacks (Documentation/arch/x86/boot.rst): where it is stands in the header, and its last
# four bytes are the length of what comes out.
python3 -I - "$work/vmlinuz" "$work/packed" <<'P'
import struct, sys

image = open(sys.argv[1], "rb").read()
assert image[0x202:0x206] == b"HdrS", "not a kernel"
at, size = struct.unpack_from("<II", image, 0x248)
at += (image[0x1F1] + 1) * 512
open(sys.argv[2], "wb").write(image[at : at + size - 4])
P
zstd -dqc "$work/packed" > "$work/kernel"
types "$work/kernel" vmlinux
package modules
for module in kvm kvm-amd; do
  part modules "*/kernel/arch/x86/kvm/$module.ko.zst" | zstd -dqc > "$work/module.ko"
  types "$work/module.ko" "${module/-/_}"
done
if [ "${1:-}" = compare ]; then
  [ "$(uname -r)" = "$release" ] || { echo "this is $(uname -r) and not $release"; exit 1; }
  for name in vmlinux kvm kvm_amd; do cmp "$work/types/$name" "/sys/kernel/btf/$name"; done
  echo "the types are those that $release shows itself"
  exit
fi

cd "$here/../../raise"
said=$(RAISE_BTF=$work/types cargo test --locked -p raise-state a_real_kernel_is_read -- --nocapture 2>&1) || { echo "$said"; exit 1; }
echo "$said"
# Without the types it says so and passes.
if ! grep -q '^test result: ok. 1 passed' <<< "$said" || grep -q 'NOT RUN' <<< "$said"; then
  echo "the names were not looked up in the types of $release"
  exit 1
fi
echo "types: every name that raise looks up is in $release"
