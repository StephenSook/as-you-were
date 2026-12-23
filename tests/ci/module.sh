#!/usr/bin/env bash
# Builds the host module against the pinned kernel's headers, never against the kernel of the
# machine that builds it, and says which kernel, compiler and Zig it was. A module of our own
# (a folder with a Kbuild outside virtax/) is built the same way, without a change here.
# AYW_HEADERS names headers that are there already; they are checked in the same way.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "${1:-$here/../..}"
stop() { echo "$1"; exit 1; }
value() { awk -v name="$1" '$1 == name { print $2 }' "$here/kernel.txt"; }

release=$(value release)
[ -n "$release" ] || stop 'kernel.txt names no kernel'
headers=${AYW_HEADERS:-$(bash "$here/headers.sh")}

said=$(cat "$headers/include/config/kernel.release" 2> /dev/null || true)
[ "$said" = "$release" ] || stop "$headers is not the pinned kernel $release: it says '$said'"
config=$(sha256sum < "$headers/.config" | cut -d' ' -f1)
[ "$config" = "$(value config)" ] || stop "the kernel configuration is $config, not the pinned one"
built_by=$(sed -n 's/^CONFIG_CC_VERSION_TEXT=//p' "$headers/include/config/auto.conf" | tr -d '"')
compiler=${built_by%% *}
command -v "$compiler" > /dev/null || stop "the kernel was built by $compiler, which is not here"
gcc=$("$compiler" -dumpfullversion)
[ "$gcc" = "$(value gcc)" ] || stop "$compiler is version $gcc, pinned is $(value gcc)"

echo "kernel:           $release (this machine runs $(uname -r))"
echo "kernel config:    sha256 $config"
echo "kernel built by:  $built_by"
echo "module compiler:  $("$compiler" --version | head -n 1)"
echo "zig:              $(zig version), pinned archive sha256 $(sed -n 's/^ *zig_sha256=//p' virtax/setup | head -n 1)"

# virtax's installer does not load a module that has a parameter marked "for tests", and nor do we ship one.
check() { # check <module file>: built for the pinned kernel, with no parameter for tests
  local magic parameters
  parameters=$(modinfo -F parm "$1") || stop "modinfo cannot read $1"
  if grep -q ':for tests:' <<< "$parameters"; then
    stop "$(basename "$1") has parameters for tests: $(grep ':for tests:' <<< "$parameters" | cut -d: -f1 | tr '\n' ' ')"
  fi
  magic=$(modinfo -F vermagic "$1")
  [ "${magic%% *}" = "$release" ] || stop "$1 is built for '$magic', not for $release"
  echo "built:            $(basename "$1"), vermagic $magic, sha256 $(sha256sum < "$1" | cut -d' ' -f1)"
}

target=$(mktemp -d)
(cd virtax && VIRTAX_KERNEL_HEADERS=$headers CARGO_TARGET_DIR=$target cargo build --release --locked --package virtax-host-module) ||
  stop 'the host module did not build'
mapfile -t modules < <(find "$target" -name virtax_host.ko)
[ "${#modules[@]}" = 1 ] || stop "${#modules[@]} files virtax_host.ko after the build, expected one"
check "${modules[0]}"
# What virtax's own build checked while it built: the calls between its Zig and C, and the stack frames.
cat "$(dirname "${modules[0]}")/externs"
head -n 1 "$(dirname "${modules[0]}")/frames"

count=1
while read -r kbuild; do
  [ -n "$kbuild" ] || continue
  copy=$(mktemp -d)
  cp -R "$(dirname "$kbuild")/." "$copy/"
  make -C "$headers" M="$copy" CC="$compiler" modules || stop "$kbuild did not build"
  mapfile -t ours < <(find "$copy" -name '*.ko')
  [ "${#ours[@]}" -ge 1 ] || stop "$kbuild built no module"
  for module in "${ours[@]}"; do
    check "$module"
    count=$((count + 1))
  done
done < <(git ls-files --cached --others --exclude-standard -- '*Kbuild' ':!virtax')
echo "module: $count built against $release"
