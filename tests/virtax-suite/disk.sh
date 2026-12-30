#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Server <n> of tests/qemu/server.sh gets a disk with virtax's tests. Its id is in suite.disk there. A run gives its machine a copy of it.
#
#   disk.sh <n> <folder of build.sh> <folder with the packages of Ubuntu> <pebble> <programs.tsv>
#
# On the disk are Ubuntu's own image, those packages, virtax's source with its test programs, Rust and the crates at the same place as here,
# pebble (the certificate server that one test asks for), and inside.py with the list of the programs.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
usage() { sed -n '3,/^set -/s/^# \{0,1\}//p' "$here/disk.sh" >&2; exit 2; }
[ $# = 5 ] && [ -f "$2/built.json" ] && [ -d "$3" ] && [ -f "$4" ] && [ -f "$5" ] || usage
n=$1 at=$(cd "$2" && pwd) debs=$3 pebble=$4 programs=$5
image=docker.io/library/ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
rust=rustup/toolchains/1.100-x86_64-unknown-linux-gnu
on() { bash "$here/../qemu/server.sh" ssh "$n" "$@"; }
inside() { on "vx machine exec $machine --no-terminal --input -- $*"; }

disk=$(on "vx disk from-image $image --name suite --json" < /dev/null | jq -r .id)
on "vx disk wait $disk > /dev/null; vx disk grow $disk 20G > /dev/null" < /dev/null
machine=$(on "vx machine create $disk --name filling --cpus 4 --memory 2G --wait --json -- sleep infinity" < /dev/null | jq -r .id)
tar -C "$debs" -c . | inside "bash -c 'mkdir /debs && tar -x -C /debs'"
inside bash -s << 'IN'
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get -qq install --no-install-recommends /debs/*.deb > /debs/log 2>&1 || { tail -20 /debs/log; exit 1; }
useradd -m -u 1001 runner
ln -s /usr/bin/python3 /usr/local/bin/python
dpkg-query -W > /packages.txt
IN
# Without what only another build would need. The user of the tests has it all, as somebody has who made it.
tar -C "$at" -c --owner=1001 --group=1001 --exclude='*.rlib' --exclude='*.rmeta' --exclude='*.d' --exclude='*.o' --exclude=.fingerprint \
  --exclude=incremental --exclude=share --exclude=rustlib/src --exclude=aarch64-apple-darwin --exclude='rust-analyzer*' virtax "$rust" cargo |
  zstd -q -3 -T4 | inside "bash -c 'mkdir -p $at && zstd -q -d | tar -x -C $at'"
work=$(mktemp -d)
mkdir "$work/suite"
cp "$here/inside.py" "$here/../hundred/machine.py" "$work/suite/"
cp "$programs" "$work/suite/programs.tsv"
install -D -m 755 "$pebble" "$work/usr/local/bin/pebble"
tar -C "$work" -c --owner=0 --group=0 suite usr | inside tar -x -C /
inside "bash -c 'cat /packages.txt; sha256sum /suite/* >&2; df -h / >&2; sync'" < /dev/null
on "vx machine stop $machine --wait > /dev/null; vx machine remove $machine > /dev/null; echo $disk > suite.disk" < /dev/null
