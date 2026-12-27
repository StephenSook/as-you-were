#!/usr/bin/env bash
# Puts everything that `raise-net put` needs into a new folder, which raise/image/build.sh then lays over the image of the
# second Linux (--add). That Linux has nothing but its image, so these are the programs, the kernel modules and the
# firmware of this very server. It has to run on the server, when its cards and virtax are at work.
# usage: image.sh --program <raise-net> --out <new folder>
set -euo pipefail

usage() { sed -n '5s/^# //p' "$0" >&2; exit 2; }

program='' out=''
while [ $# -gt 0 ]; do
  [ $# -ge 2 ] || usage
  case $1 in
    --program) program=$2 ;;
    --out) out=$2 ;;
    *) usage ;;
  esac
  shift 2
done
if [ ! -f "$program" ] || [ -z "$out" ]; then usage; fi

# What is needed is read off a network of virtax that is there. An image that was made without one has not all of it, and
# after a crash the network would not come back.
pins=(/sys/fs/bpf/virtax-net)
[ ! -e /etc/systemd/system/virtax-single-node.service ] || pins+=(/sys/fs/bpf/virtax-single-node)
for folder in "${pins[@]}"; do
  [ -d "$folder" ] || { echo "virtax has no network on this server now: $folder is not there" >&2; exit 1; }
done

# What is put together here runs as root in the second Linux, so nobody else may write to it.
umask 022
# In the image nothing says where programs are, and then /bin is where they are looked for.
mkdir "$out" "$out/bin" "$out/modules"
install -m 755 "$program" "$out/bin/raise-net"
programs=(ip nft sysctl)
# A server by itself makes the ingress node's namespace with it.
[ ! -d /sys/fs/bpf/virtax-single-node ] || programs+=(virtax-ingress)
for name in "${programs[@]}"; do
  at=$(command -v "$name") || { echo "this server has no program $name" >&2; exit 1; }
  install -m 755 "$at" "$out/bin/$name"
  # Each library at the path where the program looks for it.
  ldd "$at" | grep -o '/[^ ]*' | while read -r library; do
    [ -e "$out$library" ] || install -D -m 755 "$library" "$out$library"
  done
done

# What virtax' network and its rules use, and what gives connections back to the kernel.
modules=(geneve dummy veth tun nf_tables)
# An ingress node of a cluster has no such connections.
[ ! -d /sys/module/nf_conntrack ] || modules+=(nf_conntrack nf_conntrack_netlink)
for holder in /sys/module/nf_tables/holders/*; do
  [ ! -e "$holder" ] || modules+=("$(basename "$holder")")
done
# The driver of each card. Some leave a part of the card to a driver of its own (phydev).
for card in /sys/class/net/*/device; do
  for driver in "$card/driver/module" "${card%/device}/phydev/driver/module"; do
    [ ! -e "$driver" ] || modules+=("$(basename "$(readlink -f "$driver")")")
  done
done
# How a card queues its packets.
queue=sch_$(cat /proc/sys/net/core/default_qdisc)
if modprobe --quiet --dry-run "$queue"; then modules+=("$queue"); fi
modprobe --all --show-depends --ignore-install "${modules[@]}" | while read -r kind path words; do
  [ "$kind" = insmod ] || continue
  name=$(basename "${path%%.ko*}").ko
  if [ ! -e "$out/modules/$name" ]; then
    case $path in
      *.zst) zstd -q -f -d -o "$out/modules/$name" "$path" ;;
      *.xz) xz -d -c "$path" > "$out/modules/$name" ;;
      *.gz) gzip -d -c "$path" > "$out/modules/$name" ;;
      *) cp "$path" "$out/modules/$name" ;;
    esac
    echo "$name${words:+ $words}" >> "$out/modules/raise-net"
  fi
  modinfo -F firmware "$path" | while read -r file; do
    for file in "/lib/firmware/$file"{,.zst,.xz}; do
      [ ! -e "$file" ] || install -D -m 644 "$file" "$out$file"
    done
  done
done
echo "$out: $(du -sb "$out" | cut -f1) bytes, modules $(tr '\n' ',' < "$out/modules/raise-net")"
