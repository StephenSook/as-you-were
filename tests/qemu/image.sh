#!/usr/bin/env bash
# Makes what a test server starts from. Each part is loaded and has to match a hash in this file, or in packages.txt beside it.
#
#   image.sh base                      Ubuntu 24.04 with Linux 7.0 on a disk, without any key or name; prints its path
#   image.sh packages                  loads the packages of Ubuntu for that disk (packages.txt), and makes nothing yet
#   image.sh virtax release            virtax as its makers publish it, the release of virtax.txt; prints the folder to install from
#   image.sh virtax <folder>           the same with our own build in it; prints the folder to install from
#   image.sh virtax ours               the same with our build as release.txt names it, which is loaded once
#   image.sh ours                      that build alone; prints its folder, see release.sh for what is in it
#   image.sh there                     which of the two that a server with virtax as published needs are here: base <path>, virtax
#   image.sh module <folder>           makes virtax's package of the memory module out of virtax/worker/kernel as it lies
#                                      here now, and puts it into <folder>; needs zig 0.17.1, rpm and dpkg-deb
#   image.sh glibc <version> <file>    loads Ubuntu's source of this version of the C library, which is linked into a release of
#                                      ours (glibc.txt), and packs it into <file>
#
# What may lie in <folder>, as much of it as was changed (cargo's target/release fits as it is):
#   virtax-control virtax-console virtax-worker virtax-vmm virtax-ingress      programs; the storage server is virtax-worker
#   virtax-host-dkms_*_all.deb         the memory module, made by: image.sh module <folder>
#   virtax-*.service                   units
#   virtax-install vx                  the installer and the command line tool
# It becomes a release of its own, with a version that is made from its bytes (<theirs>+ayw.<hash>). virtax's installer goes by
# the version alone: a changed program under a version that is there already would be left out without a word.
#
# AYW_CACHE   where all of it is kept (default: ~/.cache/as-you-were). No keys are in it. It has to be ours alone.
#
# What lies there is checked each time before it is used: a download against the hash in this file, what was made here
# against the hash that was written down when it was made. The second only finds damage, so the folder has to be ours.
# For the finished disk of 2.9 GB this takes 1.4 s at each start on an AMD EPYC 4345P, 4.5 s without its SHA instructions.
set -euo pipefail

# From its makers, and from two that keep a copy of all that is there. It is taken by its hash, wherever it comes from.
image=releases/noble/release-20261213/ubuntu-24.04-server-cloudimg-amd64.img
ubuntu=("https://cloud-images.ubuntu.com/$image" "https://free.nchc.org.tw/ubuntu-cloud-images/$image"
  "https://mirror.nju.edu.cn/ubuntu-cloud-images/$image")
ubuntu_sha=ce8aacfc51dca2628edf87901336f21d0443bb9961d8523e727f33d76c2c77e2
packages_of=20261223T000000Z # what apt takes on a server later on: Ubuntu as it was at this moment (snapshot.ubuntu.com)
# Where the packages of packages.txt are looked for. The first has what is in use today, the others also what is not any more:
# all that Ubuntu ever built, and its archive as it was on that day, which was so slow at times that no disk was finished.
archives=(http://archive.ubuntu.com/ubuntu/ https://launchpad.net/ubuntu/+archive/primary/+files/ "https://snapshot.ubuntu.com/ubuntu/$packages_of/")
packages_sha=40f27b6c2b6fe5e5cecace62e49b113241267b42c803d22fd8f6783ea559ed0e
kernel=7.0.0-56-generic
virtax_from=https://storage.googleapis.com/virtax-releases

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cache=${AYW_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/as-you-were}
umask 022

say() { printf 'image: %s\n' "$*" >&2 || true; } # ignored: whoever reads this may be gone, and the work goes on
# shellcheck source=/dev/null
. "$here/common.sh"
cache=$(whole "$cache")
virtax=$(of_virtax version)
virtax_sums_sha=$(of_virtax sums)

web='' making=''
reap() { [ -z "$web" ] || kill "$web" 2> /dev/null || true; } # ignored: it may have ended by itself
trap reap EXIT
# What fails is kept to look at. What somebody stopped is not.
trap 'reap; [ -z "$making" ] || rm -r -- "$making"; exit 130' INT TERM

same() { # same <file> <sha256> <name>
  [ "$(sha256sum < "$1" | cut -d' ' -f1)" = "$2" ] || die "$3 has another hash than it has to have: look at it, delete it, start again ($1)"
}

load() { # load <seconds> <bytes> <address> <sha256> <file>: gives up when for so long less than that came in each second
  local code=0 rest=''
  [ ! -s "$5.part" ] || rest=1
  why=$(curl -fsSL --connect-timeout 10 --speed-time "$1" --speed-limit "$2" --max-time 3600 -C - -o "$5.part" "$3" 2>&1) || code=$?
  if [ "$code" = 0 ] && [ "$(sha256sum < "$5.part" | cut -d' ' -f1)" = "$4" ]; then
    mv "$5.part" "$5"
    return
  fi
  case $code:$why in
    0:*) why='it has another hash than it has to have' ;;
    22:*416* | 33:* | 36:*) ;; # it does not go on in the middle
    23:*) die "${5##*/} cannot be written: $why" ;;
    *) return 1 ;; # what did come in stays, and the next one goes on behind it
  esac
  rm -f -- "$5.part"
  # What was there before can be what is wrong, and it can have come from elsewhere.
  if [ -n "$rest" ]; then load "$@"; else return 1; fi
}

so_far='' # what is here already besides the file that is being loaded
fetch() { # fetch <sha256> <file> <address...>: the file is there afterwards, and it is the right one. came is the address that had it
  local sum=$1 file=$2 seconds bytes began=$SECONDS last
  shift 2
  if [ -f "$file" ]; then same "$file" "$sum" "${file##*/}"; return; fi
  # Each address has a short time first, so that one that hangs does not hold up the others. A slow line gets through later.
  while read -r seconds bytes; do
    last=''
    for came in "$@"; do
      if load "$seconds" "$bytes" "$came" "$sum" "$file"; then return; fi
      why="$(cut -d/ -f1-3 <<< "$came"): ${why#curl: }"
      last+=$'\n'"  $why"
      say "${file##*/} did not come from $why"
    done
    sleep 1
  done <<< $'10 200000\n20 50000\n60 5000'
  die "${file##*/} did not come in $((SECONDS - began)) s from any address that has it, each was asked three times. The last answers:$last
  Here are$so_far $(($(stat -c %s "$file.part" 2> /dev/null || echo 0) / 1000)) kB of this file. All of that stays: start again, and it goes on from there"
}

packages() { # packages [<list> [<what these are> [<version>]]]: all files of the list, packages.txt, in the folder of that name
  local list=${1:-packages} what=${2:-packages} to sum path at from=("${archives[@]}") addresses told='' count=0
  to=$cache/$list
  # In a list with more than one version it is the first word of each line.
  list=$(awk -v version="${3:-}" '/^#/ { next } version == "" { print } version != "" && $1 == version { print $2, $3, $4 }' "$here/$list.txt")
  mkdir -p "$to"
  while read -r sum _ path; do
    if [ ! -f "$to/${path##*/}" ] && [ -z "$told" ]; then
      told=1
      say "downloading $(wc -l <<< "$list") $what of Ubuntu, $(awk '{sum += $2} END {printf "%.0f", sum / 1e6}' <<< "$list") MB"
    fi
    addresses=()
    for at in "${from[@]}"; do
      case $at in */+files/) addresses+=("$at${path##*/}") ;; *) addresses+=("$at$path") ;; esac
    done
    came=''
    so_far=" $count of the $(wc -l <<< "$list") $what, and"
    fetch "$sum" "$to/${path##*/}" "${addresses[@]}"
    # The next one begins where this one came from, and not at an address that has just hung.
    while [[ -n $came && $came != "${from[0]}"* ]]; do from=("${from[@]:1}" "${from[0]}"); done
    count=$((count + 1))
  done <<< "$list"
  so_far=''
}

unfinished() { # unfinished <console> <exit code of its virtual computer> <seconds>: why there is no disk, for somebody who reads only this
  local took="$(($3 / 60)) min $(($3 % 60)) s" said
  if [ "$2" = 124 ]; then
    echo "the disk was not finished after $took, so its virtual computer was stopped. It loads nothing from the internet. Start again, what was loaded stays. Its last words ($1):"
  elif grep -qa AYW-IMAGE-FAILED "$1"; then
    echo "a step on the way to the disk failed after $took. Start again, what was loaded stays. Its last words ($1):"
  else
    echo "the virtual computer that makes the disk ended after $took with $2, before it was done. Start again, what was loaded stays. Its last words ($1):"
  fi
  # Without what Linux itself says there.
  said=$(tr -d '\r' < "$1" | grep -avE 'AYW-IMAGE-FAILED|^\[ *[0-9]+\.[0-9]+\]|^[[:space:]]*$' | tail -3 | cut -c1-200)
  printf '%s\n' "${said:-nothing}"
}

# What the disk becomes. It runs once, inside the server that is being made.
recipe() {
  cat << 'RECIPE'
#!/bin/bash
# Not ttyS0 itself: the login prompt that starts there hangs up on everybody who has it open.
exec > /dev/console 2>&1
trap 'echo AYW-IMAGE-FAILED; poweroff -f' ERR
set -eEuo pipefail
export DEBIAN_FRONTEND=noninteractive
echo 'APT::Snapshot "@PACKAGES_OF@";' > /etc/apt/apt.conf.d/50ayw-snapshot
apt-get -qq purge snapd unattended-upgrades > /dev/null
# A restart has to go through the firmware as on a real server, not through a second kernel.
echo 'kexec-tools kexec-tools/load_kexec boolean false' | debconf-set-selections
# They come from the computer that this one runs on, at the address that it was started with: nothing here waits for the
# internet. They lie in memory, so none of them is left on the disk.
from=$(sed 's/.*s=//' /sys/class/dmi/id/product_serial)
mkdir /dev/shm/ayw
cd /dev/shm/ayw
curl -fsS -o list "${from}packages.txt"
sed -i '/^#/d; s/ .*\// /' list
while read -r _ name; do curl -fsS -o "$name" "${from}packages/$name"; done < list
sed 's/ /  /' list | sha256sum --check --quiet
apt-get -qq install --no-install-recommends ./*.deb > /dev/null
cd /
[ -e /boot/vmlinuz-@KERNEL@ ]
if grep '^LOAD_KEXEC=true' /etc/default/kexec; then false; fi
systemctl -q disable apt-daily.timer apt-daily-upgrade.timer motd-news.timer man-db.timer

# The small second disk with the label AYW carries what belongs to one server: kernel arguments and files.
cat > /etc/grub.d/01_ayw << 'GRUB'
#!/bin/sh
cat << 'MENU'
search --no-floppy --label --set=ayw_disk AYW
if [ -n "$ayw_disk" ]; then source ($ayw_disk)/args.cfg; fi
MENU
GRUB
chmod 755 /etc/grub.d/01_ayw
# At the very end of the line, where Linux takes the last of two crashkernel=. The package kdump-tools adds one of its own.
echo 'GRUB_CMDLINE_LINUX_DEFAULT="$GRUB_CMDLINE_LINUX_DEFAULT \$ayw_args"' > /etc/default/grub.d/zz-ayw.cfg
cat > /etc/initramfs-tools/scripts/local-bottom/ayw << 'EARLY'
#!/bin/sh
[ "$1" != prereqs ] || exit 0
[ -e /dev/disk/by-label/AYW ] || exit 0
mount -o remount,rw "$rootmnt"
mount -t ext4 -o ro /dev/disk/by-label/AYW "$rootmnt/mnt"
chroot "$rootmnt" /usr/local/sbin/ayw-files
umount "$rootmnt/mnt"
mount -o remount,ro "$rootmnt"
EARLY
cat > /usr/local/sbin/ayw-files << 'FILES'
#!/bin/bash
# Lays the files of the disk AYW over this one before the system starts, once for each new set of files.
set -euo pipefail
kept=/var/lib/ayw-files
! cmp -s /mnt/files.sha256 "$kept" || exit 0
tar -xf /mnt/files.tar -C / --keep-directory-symlink --no-overwrite-dir
tar -tf /mnt/files.tar | sed -nE 's,^(\./)?(usr/)?lib/modules/([^/]+)/.+,\3,p' | sort -u | while read -r k; do depmod "$k"; done
cp /mnt/files.sha256 "$kept"
echo "ayw: $(tar -tf /mnt/files.tar | grep -vc '/$') files laid over the disk"
FILES
chmod 755 /etc/initramfs-tools/scripts/local-bottom/ayw /usr/local/sbin/ayw-files
update-initramfs -u -k @KERNEL@
update-grub

# Nothing on it says who made it or who runs it.
touch /etc/cloud/cloud-init.disabled
find /etc/netplan /root/.ssh /var/log/journal -mindepth 1 -delete
find /etc/ssh -name 'ssh_host_*' -delete
find /var/log -maxdepth 1 -name '*.log' -delete
find /var/lib/cloud -mindepth 1 -delete
rm -f /var/lib/dbus/machine-id /var/lib/systemd/random-seed
truncate -s 0 /etc/machine-id
apt-get clean
fstrim -a
sync
echo "AYW-IMAGE-OK $(dpkg-query -W -f '${Package}=${Version}\n' | LC_ALL=C sort | sha256sum | cut -d' ' -f1)"
poweroff
RECIPE
}

script() { recipe | sed "s/@PACKAGES_OF@/$packages_of/g; s/@KERNEL@/$kernel/g"; }
finished() {
  local id
  id=$(printf '%s %s %s' "$ubuntu_sha" "$(script)" "$(grep -v '^#' "$here/packages.txt")" | sha256sum | cut -c1-12)
  echo "$cache/base-$id.qcow2"
}

there() { # by their exact names: what an older version of this file left behind is of no use
  local out
  out=$(finished)
  [ ! -f "$out" ] || echo "base $out"
  [ ! -f "$cache/virtax-$virtax/releases/$virtax/vx-linux-x86_64.tar.gz" ] || echo virtax # the last one that is loaded
}

base() {
  local out work port log code=0 began most=900
  out=$(finished)
  if [ ! -f "$out" ]; then
    need qemu-system-x86_64 qemu-system-x86; need qemu-img qemu-utils; need python3 python3; need curl curl
    may_kvm
    [ -f "$cache/ubuntu-24.04-${ubuntu_sha:0:12}.img" ] || say 'downloading ubuntu-24.04-server-cloudimg-amd64.img, 608 MB'
    fetch "$ubuntu_sha" "$cache/ubuntu-24.04-${ubuntu_sha:0:12}.img" "${ubuntu[@]}"
    packages
    work=$(mktemp -d "$cache/making.XXXXXX")
    making=$work
    mkdir "$work/seed"
    script > "$work/seed/user-data"
    printf 'instance-id: ayw-image\n' > "$work/seed/meta-data"
    : > "$work/seed/vendor-data"
    cp "$here/packages.txt" "$work/seed/"
    ln -s "$cache/packages" "$work/seed/packages"
    qemu-img create -q -f qcow2 -F qcow2 -b "$cache/ubuntu-24.04-${ubuntu_sha:0:12}.img" "$work/disk.qcow2" 40G
    serve "$work/seed" "$work/web.txt" || die "the folder for the new server is not handed out, see $work/web.txt"
    # 10.0.2.2 is this computer's own loopback as the new server sees it, so nothing is open to a network.
    say "making the disk, a minute or two (log: $work/console.txt)"
    # In the foreground: else it has a process group of its own, and Ctrl+C does not reach it.
    began=$SECONDS
    timeout --foreground "$most" qemu-system-x86_64 -name ayw-image -machine q35,accel=kvm -cpu host -smp 4 -m 4096 -nodefaults -display none \
      -serial "file:$work/console.txt" -smbios "type=1,serial=ds=nocloud;s=http://10.0.2.2:$port/" \
      -drive "file=$work/disk.qcow2,if=virtio,discard=unmap" -nic user,model=virtio-net-pci || code=$?
    kill "$web"
    web=''
    log=$(tr -d '\r' < "$work/console.txt" | grep -aoE 'AYW-IMAGE-OK [0-9a-f]{64}' || true) # ignored: the next line says why when it is not there
    [ -n "$log" ] || die "$(unfinished "$work/console.txt" "$code" $((SECONDS - began)))"
    [ "${log#* }" = "$packages_sha" ] || die "the packages on the disk are ${log#* }, this file wants $packages_sha"
    qemu-img convert -O qcow2 "$work/disk.qcow2" "$out.part"
    sha256sum < "$out.part" | cut -d' ' -f1 > "$out.sha256"
    # On the disk before it gets its name, or a power cut leaves a finished name without what belongs to it.
    sync "$out.part" "$out.sha256"
    mv "$out.part" "$out"
    rm -r -- "$work"
  else
    [ -f "$out.sha256" ] || die "nothing says which hash $out has to have: delete it and start again"
    same "$out" "$(cat "$out.sha256")" "${out##*/}"
  fi
  echo "$out"
}

release() {
  local out=$cache/virtax-$virtax/releases/$virtax file sum
  mkdir -p "$out"
  [ -f "$out/vx-linux-x86_64.tar.gz" ] || say "downloading virtax $virtax, $(of_virtax megabytes) MB" # the last one
  fetch "$virtax_sums_sha" "$out/SHA256SUMS" "$virtax_from/releases/$virtax/SHA256SUMS"
  for file in manifest.json virtax-server-linux-x86_64.tar.gz virtax-guest-x86_64.tar.gz \
    "virtax-host-dkms_${virtax}_all.deb" virtax-install-linux-x86_64 vx-linux-x86_64.tar.gz; do
    sum=$(awk -v file="$file" '$2 == file { print $1 }' "$out/SHA256SUMS")
    fetch "$sum" "$out/$file" "$virtax_from/releases/$virtax/$file"
  done
  cp "$here/../../virtax/release/install-vx.sh" "$cache/virtax-$virtax/"
  echo "$cache/virtax-$virtax"
}

manifest() { # manifest <field> <value>: in the manifest of the present folder
  python3 -I - "$@" << 'PY'
import json, sys
manifest = json.load(open("manifest.json"))
if sys.argv[1] not in manifest:
    sys.exit(f"the manifest has no field {sys.argv[1]}")
manifest[sys.argv[1]] = sys.argv[2]
json.dump(manifest, open("manifest.json", "w"), indent=2)
PY
}

own() { # own <folder>: a release of our own, the makers' one with our programs in the place of theirs
  local from to work file name id deb version files=()
  from=$(cd "$1" && pwd)
  for name in virtax-control virtax-console virtax-worker virtax-vmm virtax-ingress virtax-install vx; do
    [ ! -f "$from/$name" ] || files+=("$name")
  done
  for file in "$from"/virtax-*.service "$from"/virtax-host-dkms_*_all.deb; do
    [ ! -f "$file" ] || files+=("${file##*/}")
  done
  [ "${#files[@]}" -gt 0 ] || die "nothing in $from belongs to virtax"
  work=$(mktemp -d "$cache/making.XXXXXX")
  (cd "$from" && sha256sum -- "${files[@]}") > "$work/ours.txt"
  # Also how it is put together, which is this file: or a release of an earlier way of doing it would be taken.
  id=$({ echo "$virtax_sums_sha"; cat "$work/ours.txt" "$here/../../virtax/release/install-vx.sh"; declare -f own manifest; } | sha256sum | cut -c1-12)
  to=$cache/virtax-ours-$id
  # virtax-install goes by the version alone: with the makers' number it says "already up to date" and leaves theirs there.
  version=$virtax+ayw.$id
  if [ ! -d "$to" ]; then
    release > /dev/null
    say "putting ${files[*]} into virtax $virtax"
    mkdir -p "$work/releases/$version" "$work/server" "$work/vx"
    cp "$cache/virtax-$virtax/releases/$virtax/"* "$work/releases/$version/"
    cd "$work/releases/$version"
    tar -xzf virtax-server-linux-x86_64.tar.gz -C "$work/server"
    tar -xzf vx-linux-x86_64.tar.gz -C "$work/vx"
    for name in "${files[@]}"; do
      case $name in
        vx) install -m 755 "$from/vx" "$work/vx/vx" ;;
        virtax-install) install -m 755 "$from/virtax-install" virtax-install-linux-x86_64 ;;
        *.service) install -m 644 "$from/$name" "$work/server/systemd/$name" ;;
        *.deb)
          need dpkg-deb dpkg
          # The version of the package decides too, whether the module is built and loaded.
          [ "$name" != "virtax-host-dkms_${virtax}_all.deb" ] || die "$name has the makers' version: make it with image.sh module"
          [ "$(printf '%s\n' "${files[@]}" | grep -c '\.deb$')" = 1 ] || die "more than one package of the module in $from"
          rm -- "virtax-host-dkms_${virtax}_all.deb"
          cp "$from/$name" "$name"
          # The installer looks up what the module was built from, and loads it only when that fits.
          deb=$(dpkg-deb --fsys-tarfile "$name" | tar -xO --wildcards --no-wildcards-match-slash './usr/src/virtax-host-*/source.sha256' | sha256sum | cut -d' ' -f1)
          manifest host_module_source "$deb"
          manifest host_module_deb "$name"
          ;;
        *) install -m 755 "$from/$name" "$work/server/bin/$name" ;;
      esac
    done
    manifest version "$version"
    tar -C "$work/server" -czf virtax-server-linux-x86_64.tar.gz .
    tar -C "$work/vx" -czf vx-linux-x86_64.tar.gz vx LICENSE LICENSES NOTICE
    sha256sum -- manifest.json virtax-* vx-* > SHA256SUMS
    rm -r -- "$work/server" "$work/vx"
    cp "$here/../../virtax/release/install-vx.sh" "$work/"
    cd "$work"
    find releases install-vx.sh -type f -exec sha256sum -- {} + > made.sha256
    cd "$cache"
    mv "$work" "$to"
  else
    rm -r -- "$work"
    (cd "$to" && sha256sum --check --quiet --strict made.sha256 >&2) ||
      die "a file in it has another hash than it has to have: delete it and start again ($to)"
  fi
  echo "$to"
}

complete() { # complete <folder>: is each file there that the manifest of our build names, as it names it?
  python3 -I - "$1" << 'PY'
import hashlib, json, pathlib, sys
at = pathlib.Path(sys.argv[1])
files = json.loads((at / "manifest.json").read_text())["files"]
for name, wanted in files.items():
    if not (at / name).is_file() or hashlib.sha256((at / name).read_bytes()).hexdigest() != wanted["sha256"]:
        sys.exit(f"image: {name} is not there, or not as the manifest has it")
sys.exit(not files)
PY
}

as_listed() { # as_listed <tree> <tree>: they are both here, and no file differs but those of differs.txt, each with the sum that it has there
  local names name sum
  names=$(git -C "$here" diff --name-only --no-renames "$1" "$2" 2> /dev/null) || return
  while read -r name; do
    sum=$(git -C "$here" cat-file blob "$2:$name" 2> /dev/null | sha256sum | cut -d' ' -f1) || return
    grep -qxF "$sum virtax/$name" "$here/differs.txt" 2> /dev/null || return
  done <<< "$names"
}

ours() { # our build, as release.sh made it
  local list=$here/release.txt from='' sum='' name='' to work now
  [ -f "$list" ] || die 'no release of our build yet: make one with release.sh, or name a folder with your own'
  from=$(sed -n 's/^from //p' "$list")
  read -r sum name < <(sed -n 's/^file \([0-9a-f]\{64\}\) [0-9]* \(as-you-were-[0-9a-f]*-x86_64\.tar\.xz\)$/\1 \2/p' "$list") || die "$list names no build"
  # Somebody who changed virtax/ here and tries it does not want the build of before.
  now=$(git -C "$here" rev-parse --verify --quiet HEAD:virtax 2> /dev/null) || now=''
  [ -z "$now" ] || grep -qx "virtax $now" "$list" || as_listed "$(sed -n 's/^virtax //p' "$list")" "$now" ||
    say 'virtax/ here is not what our build was made from. It is taken all the same: name a folder with your own build to try that'
  to=$cache/ours-${sum:0:12}
  if [ ! -d "$to" ]; then
    [ -f "$cache/$name" ] || say "downloading $name"
    fetch "$sum" "$cache/$name" "$from/$name"
    work=$(mktemp -d "$cache/making.XXXXXX")
    tar -xJf "$cache/$name" -C "$work" --no-same-owner || die "$name could not be unpacked, see $work"
    complete "$work" || die "$name is not whole, see $work"
    (cd "$work" && find . -type f -exec sha256sum -- {} + > "$cache/ours-${sum:0:12}.sha256")
    mv "$work" "$to"
  fi
  (cd "$to" && sha256sum --check --quiet --strict "$to.sha256" >&2) ||
    die "a file in it has another hash than it has to have: delete it and start again ($to)"
  echo "$to"
}

glibc() { # glibc <version> <file>
  local to files
  to=$(whole "$2")
  files=$(awk -v version="$1" '$1 == version { sub(".*/", "", $4); print $2, $4 }' "$here/glibc.txt")
  [ -n "$files" ] ||
    die "the C library here is glibc $1, and glibc.txt has the source of $(awk '!/^#/ && !seen[$1]++ { printf "%s%s", between, $1; between = " and " }' "$here/glibc.txt"): a release needs that of its own"
  packages glibc files "$1"
  # The source is whole when it has the files that Ubuntu's own list of it names, the .dsc. That one is signed by who made it.
  [ "$(grep -v '\.dsc$' <<< "$files" | sort)" = "$(awk '/^[^ ]/ { on = $1 == "Checksums-Sha256:"; next } on { print $1, $3 }' "$cache/glibc/glibc_$1.dsc" | sort)" ] ||
    die "glibc.txt has other files for glibc $1 than glibc_$1.dsc names"
  # Its files are packed already, and stay as Ubuntu signed them. Of one version it is the same archive each time.
  cut -d' ' -f2 <<< "$files" | tar --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$cache/glibc" --files-from=- -cf "$to"
}

module() { # module <folder>
  local to repo source version
  mkdir -p "$1"
  to=$(cd "$1" && pwd)
  need zig 'zig 0.17.1 from ziglang.org'; need rpmbuild rpm; need dpkg-deb dpkg; need git git
  # virtax's own script asks git for files by their place in virtax's repository, so it gets one that begins there.
  repo=$(mktemp -d "$cache/making.XXXXXX")
  cp -R "$here/../../virtax/." "$repo/"
  git -C "$repo" init -q
  git -C "$repo" add -A
  GIT_AUTHOR_DATE='2026-12-01T00:00:00Z' GIT_COMMITTER_DATE='2026-12-01T00:00:00Z' \
    git -C "$repo" -c user.name=ayw -c user.email=ayw@localhost -c core.hooksPath=/dev/null commit -q -m virtax
  source=$("$repo/release/build-host-dkms" "$virtax" "$repo/once")
  say "the module's source is $source"
  # Another source is another version, or the installer would keep the module that is there.
  version=$virtax+ayw.${source:0:12}
  "$repo/release/build-host-dkms" "$version" "$repo/made" > /dev/null
  find "$to" -maxdepth 1 -name 'virtax-host-dkms_*_all.deb' -delete
  cp "$repo/made/virtax-host-dkms_${version}_all.deb" "$to/"
  rm -rf -- "$repo"
  echo "$to/virtax-host-dkms_${version}_all.deb"
}

virtax() {
  local folder
  case $1 in
    release) release ;;
    ours)
      folder=$(ours) # by itself: as a word of own it could fail, and own would go on with no folder
      own "$folder"
      ;;
    *) [ -d "$1" ] || die "$1 is not a folder"; own "$1" ;;
  esac
}

if [ "${1:-}:$#" = there:1 ]; then
  there
  exit
fi
own_folder "$cache"
exec 9> "$cache/lock"
flock -n 9 || {
  say 'somebody else is making or checking something in there, waiting for that'
  flock -w 1800 9 || die 'after half an hour still not'
}
case "${1:-}:$#" in
  base:1) base ;;
  packages:1) packages ;;
  virtax:2) virtax "$2" ;;
  module:2) module "$2" ;;
  ours:1) ours ;;
  glibc:3) glibc "$2" "$3" ;;
  *)
    sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/image.sh" >&2
    exit 2
    ;;
esac
