# Sourced by the rounds that need a server whose Linux crashes and is followed by a second one, but no machine that runs
# on. The second Linux comes from the server's own disk through kexec, with every program of virtax and the server's own
# network service kept from starting, so nothing of the network is there but what a round puts back.
# shellcheck shell=bash
: "${n:?number of the server}" "${server:?tests/qemu/server.sh}"

on() { bash "$server" ssh "$n" "$@"; }
say() { printf '%s server %s: %s\n' "$(date -u +%T)" "$n" "$*" >&2; }

# The program that a round wants to run in the second Linux comes on standard input. CPUS is how many processors that one
# gets. ROOM is for a round with one more crash: what the second Linux sets aside, as words for its kernel line.
# SMALL names the program raise-net: the second Linux then starts from raise's own image, and `raise-net put` runs in it
# before anything of the server's own system does (small.sh). `bash /root/second.put` in the round says what came of that.
second_ready() {
  local repo=${BASH_SOURCE[0]%/*}/../.. image='' file
  on 'cat > /root/second.round && cat /sys/kernel/kexec_crash_size' | grep -qv '^0$' ||
    { say 'its Linux has no memory set aside: start it with --append "crashkernel=2G"'; return 1; }
  if [ -n "${SMALL:-}" ]; then
    image=/root/small/second.img
    on 'rm -rf /root/small; mkdir /root/small'
    for file in "$SMALL" "$repo"/raise/{net/image.sh,image/build.sh,image/devices,install/role.sh} "$repo/tests/rounds/small.sh"; do
      on "cat > '/root/small/${file##*/}'" < "$file"
    done
    on 'bash -s' << 'IMAGE' || return 1
set -euo pipefail
cd /root/small
bash image.sh --program raise-net --out net
for name in bash mount chroot switch_root mkdir cat sleep mv chmod; do
  install -m 755 "$(command -v "$name")" "net/bin/$name"
  ldd "net/bin/$name" | grep -o '/[^ ]*' | while read -r library; do
    [ -e "net$library" ] || install -D -m 755 "$library" "net$library"
  done
done
bash build.sh --first small.sh --add net --out second.img
IMAGE
  fi
  on "CPUS=${CPUS:-1} ROOM='${ROOM:-}' IMAGE='$image' bash -s" << 'SETUP'
set -euo pipefail
cat > /etc/systemd/system/ayw-second.service << 'UNIT'
[Unit]
ConditionKernelCommandLine=ayw_second
DefaultDependencies=no
After=local-fs.target systemd-udevd.service systemd-udev-settle.service
Wants=systemd-udev-settle.service
[Service]
Type=oneshot
ExecStart=/bin/bash -c 'bash /root/second.round > /root/second.txt 2>&1; echo "exit $?" >> /root/second.txt; bash /root/second.way-in >> /root/second.txt 2>&1; sync; touch /run/second.done'
[Install]
WantedBy=sysinit.target
UNIT
cat > /root/second.put << 'PUT'
if [ ! -e /run/put.exit ]; then exec raise-net put /root/known.json; fi
echo "in the image: $(grep MemAvailable /run/put.memory)"
[ ! -e /run/late-card.txt ] || sed 's/^/while the card was looked for: /' /run/late-card.txt
cat /run/put.txt
exit "$(cat /run/put.exit)"
PUT
# When the round did not bring the card up, this does, so that the results can be fetched. It says so.
address=$(ip -4 -j address show dev enp0s1 | jq -r '.[0].addr_info[0] | "\(.local)/\(.prefixlen)"')
cat > /root/second.way-in << WAY
ip -4 address show | grep -q ' $address .*' && ip route get ${address%.*}.1 > /dev/null 2>&1 && exit 0
card=\$(basename "\$(dirname "\$(grep -lx $(cat /sys/class/net/enp0s1/address) /sys/class/net/*/address)")")
echo "the round left the card down; it is brought up only to fetch the results"
ip address replace $address dev "\$card"; ip link set "\$card" up
WAY
systemctl daemon-reload
systemctl -q enable ayw-second
masked=''
for unit in $(systemctl list-unit-files --no-legend 'virtax-*' | cut -d' ' -f1) systemd-networkd.service systemd-networkd.socket; do
  masked+=" systemd.mask=$unit"
done
# net.ifnames=0: the cards come up under other names than before, as they can in a Linux without the server's own rules.
kexec -p "/boot/vmlinuz-$(uname -r)" --initrd="${IMAGE:-/boot/initrd.img-$(uname -r)}" --append="$(
  sed -E 's/^BOOT_IMAGE=[^ ]* //; s/crashkernel=[^ ]*//' /proc/cmdline) nr_cpus=$CPUS${ROOM:+ $ROOM} net.ifnames=0 ayw_second panic=10$masked"
[ "$(cat /sys/kernel/kexec_crash_loaded)" = 1 ]
sync
SETUP
}

# A real panic on processor 0; the second Linux is then waited for. Prints how long until the round in it was done.
second_crash() {
  local from i
  from=$(date +%s)
  say 'crash, planted through sysrq'
  timeout 5 bash "$server" ssh "$n" 'rm -f /root/second.txt; sync; taskset -c 0 bash -c "echo c > /proc/sysrq-trigger"' || true  # ignored: the login never ends in order; the loop below waits for the second Linux
  for i in $(seq 60); do
    if timeout 5 bash "$server" ssh "$n" 'grep -q ayw_second /proc/cmdline && [ -e /run/second.done ]' 2> /dev/null; then
      say "the second Linux has done its part, $(($(date +%s) - from)) s after the crash (try $i)"
      return 0
    fi
    sleep 1
  done
  say 'the second Linux did not come up'
  return 1
}
