#!/usr/bin/env bash
# Makes what a test server starts from. Each part comes from its maker's own address and has to match a hash in this file.
#
#   image.sh base                      Ubuntu 24.04 with Linux 7.0 on a disk, without any key or name; prints its path
#   image.sh virtax release            virtax as its makers publish it; prints the folder to install from
#   image.sh virtax <folder>           the same with our own build in it; prints the folder to install from
#   image.sh module <folder>           makes virtax's package of the memory module out of virtax/worker/kernel as it lies
#                                      here now, and puts it into <folder>; needs zig 0.17.1, rpm and dpkg-deb
#
# What may lie in <folder>, as much of it as was changed (cargo's target/release fits as it is):
#   virtax-control virtax-console virtax-worker virtax-vmm virtax-ingress      programs; the storage server is virtax-worker
#   virtax-host-dkms_*_all.deb         the memory module, made by: image.sh module <folder>
#   virtax-*.service                   units
#   virtax-install vx                  the installer and the command line tool
# It becomes a release of its own, with a version that is made from its bytes (<release>+ayw.<hash>). virtax's installer goes by
# the version alone: a changed program under a version that is there already would be left out without a word.
#
# AYW_VIRTAX  which release of virtax: 0.1.18 (as here if nothing is said) or 0.1.19
# AYW_CACHE   where all of it is kept (default: ~/.cache/as-you-were). No keys are in it. It has to be ours alone.
#
# What lies there is checked each time before it is used: a download against the hash in this file, what was made here
# against the hash that was written down when it was made. The second only finds damage, so the folder has to be ours.
# For the finished disk of 2.9 GB this takes 1.4 s at each start on an AMD EPYC 4345P, 4.5 s without its SHA instructions.
set -euo pipefail

ubuntu=https://cloud-images.ubuntu.com/releases/noble/release-20261213/ubuntu-24.04-server-cloudimg-amd64.img
ubuntu_sha=ce8aacfc51dca2628edf87901336f21d0443bb9961d8523e727f33d76c2c77e2
packages_of=20261223T000000Z # all Ubuntu packages as they were at this moment (snapshot.ubuntu.com)
packages_sha=40f27b6c2b6fe5e5cecace62e49b113241267b42c803d22fd8f6783ea559ed0e
kernel=7.0.0-56-generic
virtax=${AYW_VIRTAX:-0.1.18}
virtax_from=https://storage.googleapis.com/virtax-releases
declare -A virtax_sums=(
  [0.1.18]=3ad2b516eaa32556e7787b1bed29a3c2bec85940b0f56f31a5312abf27cd2f87
  [0.1.19]=107a480f20d6419d92b19dff1610f4ad83d62f43308c7b8445af76417337d389
)

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cache=${AYW_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/as-you-were}
umask 022

say() { printf 'image: %s\n' "$*" >&2; }
# shellcheck source=/dev/null
. "$here/common.sh"
cache=$(whole "$cache")
own_folder "$cache"

same() { # same <file> <sha256> <name>
  [ "$(sha256sum < "$1" | cut -d' ' -f1)" = "$2" ] || die "$3 has another hash than it has to have: look at it, delete it, start again ($1)"
}

fetch() { # fetch <address> <sha256> <file>: the file is there afterwards, and it is the right one
  if [ ! -f "$3" ]; then
    say "downloading ${1##*/}"
    curl -fsSL --retry 3 -o "$3.part" "$1"
    same "$3.part" "$2" "${1##*/}"
    mv "$3.part" "$3"
  else
    same "$3" "$2" "${1##*/}"
  fi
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
apt-get -qq update
apt-get -qq install --no-install-recommends linux-image-@KERNEL@ linux-headers-@KERNEL@ \
  dkms kexec-tools nftables iptables jq binutils zstd > /dev/null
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

base() {
  local text id out work web port log
  text=$(recipe | sed "s/@PACKAGES_OF@/$packages_of/g; s/@KERNEL@/$kernel/g")
  id=$(printf '%s %s' "$ubuntu_sha" "$text" | sha256sum | cut -c1-12)
  out=$cache/base-$id.qcow2
  if [ ! -f "$out" ]; then
    need qemu-system-x86_64 qemu-system-x86; need qemu-img qemu-utils; need python3 python3; need curl curl
    may_kvm
    fetch "$ubuntu" "$ubuntu_sha" "$cache/ubuntu-24.04-${ubuntu_sha:0:12}.img"
    work=$(mktemp -d "$cache/making.XXXXXX")
    mkdir "$work/seed"
    printf '%s\n' "$text" > "$work/seed/user-data"
    printf 'instance-id: ayw-image\n' > "$work/seed/meta-data"
    : > "$work/seed/vendor-data"
    qemu-img create -q -f qcow2 -F qcow2 -b "$cache/ubuntu-24.04-${ubuntu_sha:0:12}.img" "$work/disk.qcow2" 40G
    serve "$work/seed" "$work/web.txt" || die "the folder for the new server is not handed out, see $work/web.txt"
    # 10.0.2.2 is this computer's own loopback as the new server sees it, so nothing is open to a network.
    say "making the disk, a few minutes (log: $work/console.txt)"
    timeout 1200 qemu-system-x86_64 -name ayw-image -machine q35,accel=kvm -cpu host -smp 4 -m 4096 -nodefaults -display none \
      -serial "file:$work/console.txt" -smbios "type=1,serial=ds=nocloud;s=http://10.0.2.2:$port/" \
      -drive "file=$work/disk.qcow2,if=virtio,discard=unmap" -nic user,model=virtio-net-pci || true
    kill "$web"
    log=$(tr -d '\r' < "$work/console.txt" | grep -aoE 'AYW-IMAGE-OK [0-9a-f]{64}' || true)
    [ -n "$log" ] || die "the disk was not finished, see $work/console.txt"
    [ "${log#* }" = "$packages_sha" ] || die "the packages on the disk are ${log#* }, this file wants $packages_sha"
    qemu-img convert -O qcow2 "$work/disk.qcow2" "$out.part"
    sha256sum < "$out.part" | cut -d' ' -f1 > "$out.sha256"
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
  [ -n "${virtax_sums[$virtax]:-}" ] || die "no hash is known here for virtax $virtax"
  mkdir -p "$out"
  fetch "$virtax_from/releases/$virtax/SHA256SUMS" "${virtax_sums[$virtax]}" "$out/SHA256SUMS"
  for file in manifest.json virtax-server-linux-x86_64.tar.gz virtax-guest-x86_64.tar.gz \
    "virtax-host-dkms_${virtax}_all.deb" virtax-install-linux-x86_64 vx-linux-x86_64.tar.gz; do
    sum=$(awk -v file="$file" '$2 == file { print $1 }' "$out/SHA256SUMS")
    fetch "$virtax_from/releases/$virtax/$file" "$sum" "$out/$file"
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
  id=$({ cat "$work/ours.txt" "$here/../../virtax/release/install-vx.sh"; declare -f own manifest; echo "$virtax"; } | sha256sum | cut -c1-12)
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
  case $1 in
    release) release ;;
    *) [ -d "$1" ] || die "$1 is not a folder"; own "$1" ;;
  esac
}

exec 9> "$cache/lock"
flock 9
case "${1:-}:$#" in
  base:1) base ;;
  virtax:2) virtax "$2" ;;
  module:2) module "$2" ;;
  *)
    sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/image.sh" >&2
    exit 2
    ;;
esac
