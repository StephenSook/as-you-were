#!/usr/bin/env bash
# What is made for one kernel, for the one that runs here: virtax's module, the modules of this test and the second Linux.
# cpu.sh calls it on the computer that it runs on itself, or with LINUX in the test server.
# usage: kernel.sh <folder that cpu.sh has filled> [<module of this test>...]
set -euo pipefail

to=$1
build=/lib/modules/$(uname -r)/build
shift
quietly() { # quietly <file> <command>...: its output goes into the file, and the end of that is shown when it fails
  local file=$1
  shift
  "$@" > "$file" 2>&1 || { tail -5 "$file" >&2; exit 2; }
}

if [ ! -e "$to/virtax_host.ko" ]; then
  quietly "$to/module.txt" make -C "$to/kernel"
  cp "$to/kernel/virtax_host.ko" "$to/"
fi
for name; do
  # shellcheck disable=SC2046 # the words are a list
  quietly "$to/$name.txt" make -C "$build" "M=$to/$name" $(sh "$to/kernel/compiler" "$build") modules
  cp "$to/$name/$name.ko" "$to/"
done

# The drivers of the server's disk, and what the machine's network card needs of the kernel.
image=$to/image
modprobe --show-depends --ignore-install --all nvme vhost_net | while read -r kind path _; do
  [ "$kind" = insmod ] || continue
  name=$(basename "${path%%.ko*}").ko
  zstd -q -d -o "$image/cpu/$name" "$path"
  echo "$name" >> "$image/cpu/modules"
done
quietly "$to/image.txt" bash "$to/install/raise/image/build.sh" --first "$to/raise-first" --out "$to/second.img" \
  --module "$to/virtax_host.ko" --add "$image"
