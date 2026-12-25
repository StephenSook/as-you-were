#!/usr/bin/env bash
# The root of a server on two drives with the same content (RAID1 of md): can the second Linux bring it back? A virtual
# server with two NVMe drives, a real panic, and the image of the second Linux as raise/image/build.sh makes it.
# usage: run.sh <raise-next> [<case>...]      ends with the number of checks that failed
# It needs a computer with KVM that runs the Linux whose drivers go into the image (Ubuntu's 7.0.0), and from Ubuntu
# qemu-system-x86, mdadm, kexec-tools, busybox-static, cpio, zstd. No root, and nothing of this computer is changed.
# What it does not do: no machine runs there, and raise-first is not in it. So of the two ways through raise-next only
# the one of a server without machines goes to its end here, and the bus was not taken from the drives before.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
[ $# -ge 1 ] || { sed -n '2,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
program=$(readlink -f "$1")
shift
release=$(uname -r)
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
passed=0 failed=0
check() { # check <what> <text that has to be in it> <text>
  if [[ $3 == *"$2"* ]]; then passed=$((passed + 1)); echo "ok    $1: $2"; else
    failed=$((failed + 1)); printf 'FAIL  %s\n  wanted: %s\n  got:    %s\n' "$1" "$2" "${3:-nothing}"; fi
}

# What runs in the virtual server: this computer's own tools with their libraries, and its drivers.
tree=$work/tree
mkdir -p "$tree"/{bin,modules}
install -m 755 "$(command -v busybox)" "$tree/bin/busybox"
install -m 755 "$here/guest.sh" "$tree/init"
install -m 755 "$program" "$tree/raise-next"
for tool in mdadm mke2fs sfdisk dmsetup kexec; do
  path=$(PATH=$PATH:/usr/sbin:/sbin command -v $tool)
  install -m 755 "$(readlink -f "$path")" "$tree/bin/$tool"
  ldd "$path" | grep -o '/[^ ]*' | while read -r library; do
    [ -e "$tree$library" ] || install -D -m 755 "$library" "$tree$library"
  done
done
# The kernel may be read only by root on this computer.
kernel=${KERNEL:-/boot/vmlinuz-$release}
[ -r "$kernel" ] || { echo "$kernel cannot be read: name a copy with KERNEL" >&2; exit 2; }
install -m 644 "$kernel" "$tree/vmlinuz"
for module in nvme raid0 raid1 raid10 raid456; do
  /sbin/modprobe --set-version "$release" --show-depends --ignore-install $module
done | while read -r kind path _; do
  name=$(basename "${path%%.ko*}").ko
  if [ "$kind" != insmod ] || [ -e "$tree/modules/$name" ]; then continue; fi
  zstd -q -d -o "$tree/modules/$name" "$path"
  echo "$name" >> "$tree/modules/list"
done
(cd "$tree" && find . | cpio -o -H newc --quiet) > "$work/first.img"
# build.sh asks for virtax's module, which has no part in this: a module of Ubuntu that needs no other stands for it.
zstd -q -d -o "$work/stands-in.ko" "$(/sbin/modinfo -k "$release" -n dummy)"

boot() { # boot <image> <words for the kernel's line> [<drive>...]: a virtual server until it ends, what it says
  # With $late the drives are plugged in that many seconds after it was switched on.
  local image=$1 words=$2 drive number=0 with=() plug=''
  shift 2
  for drive in "$@"; do
    number=$((number + 1))
    with+=(-drive "file=$drive,if=none,id=d$number,format=raw,cache=unsafe" -device "pcie-root-port,id=p$number,slot=$number")
    [ -n "${late:-}" ] || with+=(-device "nvme,serial=d$number,drive=d$number,bus=p$number")
  done
  if [ -n "${late:-}" ]; then
    with+=(-qmp "unix:$work/qmp,server=on,wait=off")
    (sleep "$late"; exec python3 -I "$here/plug.py" "$work/qmp" "$number") > "$work/plugged" 2>&1 &
    plug=$!
  fi
  timeout 120 qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -smp 2 -m 2048 -display none -no-reboot -nic none \
    -serial stdio -kernel "$tree/vmlinuz" -initrd "$image" -append "console=ttyS0 panic=-1 $words" "${with[@]}" \
    -drive "file=$work/out,if=virtio,format=raw,cache=unsafe" -drive "file=$work/in,if=virtio,format=raw,cache=unsafe" \
    < /dev/null 2>&1 | tr -d '\r' | tee -a "$work/$layout.log" > "$work/said" || true  # ignored: this Linux ends by itself or at the time limit; the callers check what it said
  [ -z "$plug" ] || wait "$plug" || echo "the drives were not plugged in: $(tail -1 "$work/plugged")"
}
said() { grep -a "^SAYS $1" "$work/said" | tail -1 | cut -c6-; }

mounted() { # how /mount ended, and what it said. It says that on every console and not to who started it.
  local words
  words=$(grep -a '^raise-next: ' "$work/said" | tr '\n' ' ' || true) # ignored: it says nothing when all is well
  said mount | sed "s|nothing *\$|${words:-nothing}|"
}

server() { # server: a new server with this layout, and what raise-next says about it
  truncate -s 0 "$work/a" "$work/b" "$work/out" "$work/in"
  truncate -s 700M "$work/a" "$work/b"
  truncate -s 64M "$work/out" "$work/in"
  boot "$work/first.img" "ayw=make layout=$layout" "$work/a" "$work/b"
  [ -n "$(said made)" ] || { tail -30 "$work/said"; echo "no server with the layout $layout" >&2; exit 2; }
  boot "$work/first.img" "ayw=describe layout=$layout" "$work/a" "$work/b"
}
image() { # image: the second Linux for it
  local driver drivers=() add=$work/add
  if [[ $(said image) != 'image 0:'* ]]; then
    check "$layout" 'image 0:' "$(said image)"
    return 1
  fi
  rm -rf -- "$add"
  mkdir -p "$add/bin"
  tar x -C "$add" -f "$work/out"
  cp "$tree/bin/busybox" "$add/bin/"
  while read -r driver; do drivers+=(--driver "$driver"); done < <(said image | cut -d: -f2 | xargs -n1)
  bash "$repo/raise/image/build.sh" --first "$here/guest.sh" --module "$work/stands-in.ko" --add "$add" "${drivers[@]}" \
    --out "$work/second.img" > "$work/built" 2>&1 || { cat "$work/built"; exit 2; }
  cat "$work/second.img" > "$work/in"
  truncate -s 128M "$work/in"
}
crash() { # crash [with]: writes until it panics, with the second Linux loaded or without
  local size=0
  [ $# = 0 ] || size=$(stat -c %s "$work/second.img")
  boot "$work/first.img" "crashkernel=512M ayw=crash layout=$layout size=$size" "$work/a" "$work/b"
  marker=$(grep -a '^SAYS marker' "$work/said" | head -1 | cut -c6-)
}
is_back() { # is_back <case>: what has to be right in each second Linux
  check "$1" "${marker/marker/found}" "$(said found)"
  check "$1" 'read back right' "$(said 'read back')"
}

whole() { # a crash and the second Linux after it, with both drives
  server
  check "$layout" 'check 0: {"mounts":[{' "$(said check)"
  image || return 0
  crash with
  check "$layout" 'mount 0: nothing' "$(mounted)"
  check "$layout, not written yet" 'state clean, action frozen, without 0' "$(said 'after the mount' | sed 's/active/clean/; s/read-auto/clean/')"
  is_back "$layout"
  check "$layout, still not made equal" 'action frozen, without 0' "$(said 'after a write')"
  boot "$work/second.img" 'ayw=next' "$work/a" "$work/b"
  check "$layout, the whole way" 'next 0:' "$(said next)"
  check "$layout, made equal after it" 'action resync, without 0' "$(said 'let go')"
}
marked() { # marked <the least> <the most>: MiB that are made equal after a crash of two drives that were equal before it
  local over
  server
  check "$layout" 'action idle, without 0' "$(said 'the server runs')"
  image || return 0
  crash with
  check "$layout, not written yet" 'action frozen, without 0' "$(said 'after the mount')"
  is_back "$layout"
  check "$layout, still not made equal" 'action frozen, without 0' "$(said 'after a write')"
  python3 -I "$here/legs.py" plant "$work/a" "$work/b"
  over=$(python3 -I "$here/legs.py" differ "$work/a" "$work/b")
  echo "      $over blocks differ after the crash, with the one that was changed for this"
  [ "$over" -gt 0 ] || check "$layout, a block that differs" 'one or more' "$over"
  boot "$work/second.img" 'ayw=next until=equal' "$work/a" "$work/b"
  check "$layout, the whole way" 'next 0:' "$(said next)"
  check "$layout, made equal after it" 'action idle, without 0' "$(said 'made equal')"
  over=$(said 'went over')
  echo "      $over"
  over=$(echo "$over" | cut -d' ' -f3)
  check "$layout, went over $1 to $2 MiB" yes "$([ "${over:-0}" -lt "$1" ] || [ "$over" -gt "$2" ] || echo yes)"
  check "$layout, blocks that differ at the end" '0.' "$(python3 -I "$here/legs.py" differ "$work/a" "$work/b")."
}
refused() { # refused <reason>
  server
  check "$layout" "check 1: raise-next: $1" "$(said check)"
}

cases=("$@")
[ $# -gt 0 ] || cases=(plain raid1-1.0 raid1-1.1 raid1-1.2 raid1-bitmap raid1-bitmap-equal raid1-1.2-equal one-comes late-plain late-raid1-1.2 raid1-0.90 raid0 raid10 raid5 alone lvm crypt)
for layout in "${cases[@]}"; do
  echo "== $layout"
  case $layout in
    plain)
      server
      check plain 'check 0: {"mounts":[{' "$(said check)"
      image || continue
      crash with
      check plain 'mount 0: nothing' "$(mounted)"
      is_back plain
      ;;
    # As behind a controller that starts slowly, or with disks that have to spin up.
    late-*)
      layout=${layout#late-}
      server
      image || continue
      crash
      late=20 boot "$work/second.img" 'ayw=second' "$work/a" "$work/b"
      check "$layout, drives that come after 20 s" 'mount 0: nothing' "$(mounted)"
      is_back "$layout, drives that come after 20 s"
      ;;
    # With a bitmap md goes over what was marked at the crash, and without one over everything.
    raid1-bitmap-equal) marked 1 100 ;;
    raid1-1.2-equal) marked 600 700 ;;
    raid1-1.* | raid1-bitmap) whole ;;
    raid1-0.90) refused 'md0 has its record in the form 0.90' ;;
    raid0 | raid10 | raid5) refused "md0 is a $layout" ;;
    alone) refused 'md0 runs on 1 of its 2 drives' ;;
    lvm) refused 'dm-0 is LVM' ;;
    crypt) refused 'dm-0 is CRYPT' ;;
    one-comes)
      layout=raid1-1.2
      server
      image || continue
      crash
      cp --sparse=always "$work/a" "$work/a.crashed"
      cp --sparse=always "$work/b" "$work/b.crashed"
      for with in a b; do
        cp --sparse=always "$work/$with.crashed" "$work/$with"
        boot "$work/second.img" 'ayw=second' "$work/$with"
        check "only drive $with comes" 'mount 0: raise-next: md0 RUNS WITHOUT 1 OF ITS 2 DRIVES' "$(mounted)"
        is_back "only drive $with comes"
      done
      # b went on alone and has more than a. Both are there again, and the older one must not count.
      cp --sparse=always "$work/a.crashed" "$work/a"
      newer=$(said wrote)
      boot "$work/second.img" 'ayw=second' "$work/a" "$work/b"
      check 'one is older' 'mount 0: raise-next: md0 RUNS WITHOUT 1 OF ITS 2 DRIVES' "$(mounted)"
      check 'one is older' "${newer/wrote/has}" "$(said has)"
      is_back 'one is older'
      # A drive that answers and has lost everything.
      cp --sparse=always "$work/b.crashed" "$work/b"
      truncate -s 0 "$work/a"
      truncate -s 700M "$work/a"
      boot "$work/second.img" 'ayw=second' "$work/a" "$work/b"
      check 'one is empty' 'mount 0: raise-next: md0 RUNS WITHOUT 1 OF ITS 2 DRIVES' "$(mounted)"
      is_back 'one is empty'
      # A drive of another server, of the same kind. It is not even offered to md: nothing but the one drive is said.
      ours=$marker
      cp --sparse=always "$work/second.img" "$work/ours.img"
      server
      crash
      marker=$ours
      cp --sparse=always "$work/b.crashed" "$work/b"
      boot "$work/ours.img" 'ayw=second' "$work/a" "$work/b"
      check 'one is of another server' 'mount 0: raise-next: md0 RUNS WITHOUT 1 OF ITS 2 DRIVES .' "$(mounted)."
      is_back 'one is of another server'
      # Neither is there: an error in time, and not a server that waits for ever.
      boot "$work/second.img" 'ayw=second'
      check 'none comes' 'mount 1: raise-next: none of the 2 drives of md0 came up' "$(mounted)"
      ;;
    *) echo "no case $layout" >&2; exit 2 ;;
  esac
done
[ -z "${KEEP:-}" ] || cp "$work"/*.log "$KEEP/"
echo "$passed right, $failed wrong"
[ "$failed" = 0 ]
