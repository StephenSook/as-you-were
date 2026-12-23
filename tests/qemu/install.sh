#!/usr/bin/env bash
# The installer in a virtual server: the boot settings, the kept disk after a restart, a second
# call that changes nothing, and every case in which it must keep its hands off.
# Usage: install.sh [number of the virtual server]
# HOST_MODULE names the kernel module of this tree (virtax_host.ko, made in virtax/worker/kernel).
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 1
server=${SERVER:-tests/qemu/server.sh}
module=${HOST_MODULE:?names our virtax_host.ko}
n=${1:-1}
passed=0 failed=0

on() { bash "$server" ssh "$n" "$1"; }
check() { # check <what> <wanted> <got>: two empty answers are no agreement
  if [ -n "$2" ] && [ "$2" = "$3" ]; then passed=$((passed + 1)); echo "ok    $1"; else
    failed=$((failed + 1)); printf 'FAIL  %s\n  wanted: %s\n  got:    %s\n' "$1" "$2" "$3"; fi
}
reach() { # waits until the server answers with another boot id than $1
  local id
  for _ in $(seq 180); do
    id=$(on 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null) && [ -n "$id" ] && [ "$id" != "${1:-}" ] && return 0
    sleep 1
  done
  echo "the server does not answer"
  exit 1
}
restart() {
  local id
  id=$(on 'cat /proc/sys/kernel/random/boot_id')
  on 'sudo systemctl reboot' > /dev/null 2>&1
  reach "$id"
}
# Everything the installer may write: number of files and one sum. Times count too, a file written again is a change.
state() {
  # shellcheck disable=SC2016 # it runs over there
  on 'sudo find /etc/default/grub /etc/default/grub.d /etc/udev/rules.d /boot/grub/grub.cfg /etc/modprobe.d /etc/systemd/system /usr/lib/raise /var/lib/raise ! -type d -printf "%p %s %T@\n" 2> /dev/null | sort > state; echo "$(wc -l < state) files $(sha256sum < state)"'
}
put() { tar c -C raise/install . | bash "$server" ssh "$n" 'rm -rf raise-install && mkdir raise-install && tar x -C raise-install'; }
install() { on "sudo bash raise-install/install.sh $1 2>&1"; }
areas() { on "sudo sed -n 's/^$1=//p' /var/lib/raise/areas"; }

reach
put
# The server has a dump tool, as many have. It brings a place for its own second Linux and loads that one.
on 'sudo sh -c "apt-get update -q; DEBIAN_FRONTEND=noninteractive apt-get install -y -q kdump-tools"' > /dev/null 2>&1
restart
check 'the dump tool has its own second Linux loaded' '1 1' \
  "$(on 'cat /sys/kernel/kexec_crash_loaded; grep -c crashkernel= /proc/cmdline' | xargs)"
echo '== needs'
out=$(on 'sudo bash raise-install/preflight.sh --region 1 --keep 1 --second 512')
echo "$out"
check 'the server has what is needed' 'failures: 0' "$(tail -1 <<< "$out")"
check 'and the dump tool is named' 1 "$(grep -c '^note .*kdump-tools.service .*udev rule' <<< "$out")"
[ "$failed" = 0 ] || exit 1

echo '== refusals before anything is written'
before=$(state)
check 'the comparison sees the files' yes "$([ "${before%% *}" -ge 10 ] && echo yes || echo "$before")"
for script in preflight install; do
  out=$(on "sudo timeout 10 bash raise-install/$script.sh --region 1 --keep 1 --second 2>&1"); rc=$?
  check "$script: a size without its number is refused" "$([ $script = preflight ] && echo 2 || echo 1) 1" \
    "$rc $(grep -c '^usage: preflight.sh' <<< "$out")"
done
out=$(install '--region 900 --keep 1 --second 512'); rc=$?
check 'too little memory is refused' 1 $rc
check 'the refusal names both numbers' 1 "$(grep -c 'wants 901 GiB .* has [0-9]* GiB' <<< "$out")"
out=$(install '--region 1 --keep 1 --second 64'); rc=$?
check 'too small a second Linux is refused' '1 1' "$rc $(grep -c '^FAIL  second Linux' <<< "$out")"
out=$(install '--region 1 --keep x --second 512'); rc=$?
check 'a size that is no number is refused' '1 1' "$rc $(grep -c '^usage' <<< "$out")"
check 'the refusals wrote nothing' "$before" "$(state)"

echo '== first call'
cmdline=$(on 'cat /proc/cmdline')
grub=$(on 'sudo cat /boot/grub/grub.cfg' | sha256sum)
out=$(install '--region 1 --keep 1 --second 512'); rc=$?
echo "$out"
check 'install' 0 $rc
check 'it asks for a restart' 1 "$(grep -c 'Restart this server' <<< "$out")"
check 'the old boot menu is saved' "$grub" "$(on 'sudo cat /var/lib/raise/before/grub.cfg' | sha256sum)"
check 'the old kernel line is saved' "$cmdline" "$(on 'sudo cat /var/lib/raise/before/cmdline')"
one=$(state)
out=$(install '--region 1 --keep 1 --second 512'); rc=$?
check 'a second call before the restart' 0 $rc
check 'it still asks for the restart' 1 "$(grep -c 'Restart this server' <<< "$out")"
check 'and changes nothing' "$one" "$(state)"

echo '== after the restart'
restart
region=$(areas REGION_AT) keep=$(areas KEEP_AT) id=$(areas KEEP_ID)
[ -n "$region" ] && [ -n "$keep" ] && [ -n "$id" ] || { echo 'the installer has written no areas'; exit 1; }
echo "region at $region, kept disk at $keep"
check 'region and kept disk start on 128 MiB borders' '0 0' "$((region % 0x8000000)) $((keep % 0x8000000))"
check 'the kernel line has both areas and the second Linux' 1 \
  "$(on 'cat /proc/cmdline' | grep -cF "memmap=1024M\$$region memmap=1024M!$keep crashkernel=512M")"
check 'the place for the second Linux is set aside' $((512 << 20)) "$(on 'cat /sys/kernel/kexec_crash_size')"
check 'the kept disk is mounted by its id' "/keep ext4 $id" "$(on 'findmnt -no TARGET,FSTYPE,UUID /keep' | tr -s ' ')"
check 'every write goes to it at once' 'dax=always sync' \
  "$(on 'findmnt -no OPTIONS /keep' | tr , '\n' | grep -xE 'dax=always|sync' | sort | xargs)"
check 'no service failed' 0 "$(on 'systemctl --failed --no-legend' | wc -l)"
# systemd leaves out one part of a circle, and not always the same one. So the circle counts, not what was left out.
check 'no unit waits for itself in a circle' '0 1' \
  "$(on 'sudo journalctl -b -o cat | grep -c "ordering cycle"; sudo journalctl -b -o cat | grep -c "Finished raise-keep"' | xargs)"
on 'echo here | sudo tee /keep/mark > /dev/null'
two=$(state)
out=$(install '--region 1 --keep 1 --second 512'); rc=$?
check 'a call after the restart' 0 $rc
check 'it says that all is in force' 1 "$(grep -c 'in force' <<< "$out")"
check 'and changes nothing' "$two" "$(state)"
check 'the kept disk is untouched' here "$(on 'cat /keep/mark')"
out=$(install '--region 1 --keep 2 --second 512'); rc=$?
check 'other sizes are refused' '1 1' "$rc $(grep -c 'Other sizes need a removal first' <<< "$out")"
check 'and nothing is changed' "$two" "$(state)"

echo '== a place that is smaller than asked'
on "sudo sh -c 'echo $((256 << 20)) > /sys/kernel/kexec_crash_size'"
out=$(install '--region 1 --keep 1 --second 512'); rc=$?
check 'the installer names both sizes' '1 1' "$rc $(grep -c '^FAIL  its place .*512 MiB .* 256 MiB (crashkernel=512M)' <<< "$out")"
out=$(on 'sudo bash raise-install/preflight.sh --region 1 --keep 1 --second 512')
check 'and so does the list of needs' '1 failures: 1' "$(grep -c '^FAIL  its place .*512 MiB .* 256 MiB' <<< "$out") $(tail -1 <<< "$out")"
restart
check 'the next start has the whole place again' $((512 << 20)) "$(on 'cat /sys/kernel/kexec_crash_size')"

echo '== nobody else loads a second Linux'
check 'no place of the dump tool is on the kernel line' crashkernel=512M "$(on "grep -o 'crashkernel=[^ ]*' /proc/cmdline" | xargs)"
check 'nothing is loaded' 0 "$(on 'cat /sys/kernel/kexec_crash_loaded')"
check 'its services are off' masked "$(on 'systemctl is-enabled kdump-tools.service')"
out=$(on 'sudo bash /usr/lib/raise/dumps.sh check'); rc=$?
check 'and the check agrees' '0 0' "$rc ${#out}"
on 'sudo systemctl unmask --quiet kdump-tools.service'
out=$(on 'sudo bash /usr/lib/raise/dumps.sh check'); rc=$?
check 'one that is switched on again is named' '1 NOT PROTECTED: kdump-tools.service' "$rc $(cut -d' ' -f1-3 <<< "$out")"
out=$(on 'sudo bash raise-install/preflight.sh --region 1 --keep 1 --second 512')
check 'the list of needs has it too' '1 failures: 1' "$(grep -c '^FAIL  crash dumps' <<< "$out") $(tail -1 <<< "$out")"
install '--region 1 --keep 1 --second 512' > /dev/null
check 'a further installation switches it off again' masked "$(on 'systemctl is-enabled kdump-tools.service')"

echo '== the kernel module that starts with the server'
# In the place of the one that virtax has installed. Nothing here loads it or gives it a word: that is up to the
# start of the server and to the file that the installer wrote.
file=$(on 'modinfo -n virtax_host')
bash "$server" ssh "$n" "cat > /root/ours.ko; case $file in *.zst) zstd -qf /root/ours.ko -o $file ;; *.ko) cp /root/ours.ko $file ;; esac; depmod" < "$module"
ours=$(modinfo -F srcversion "$module")
running() { on "cd /sys/module/virtax_host && cat srcversion parameters/keep_state parameters/still_watched && grep -q . parameters/still && printf '%#x %#x\n' \$(cat parameters/keep_at parameters/keep_size)" 2>&1 | xargs; }
restart
check 'it has the region and watches every processor' \
  "$ours armed $(on nproc) $region $(areas REGION_SIZE)" "$(running)"
on "sudo sed -i 's/keep_at=/keep_ot=/' /etc/modprobe.d/raise.conf"
restart
check 'with a wrong word in the file it has none, and says so' 1 "$(running | grep -c "^$ours .*are not used: .* 0")"
install '--region 1 --keep 1 --second 512' > /dev/null
check 'a further installation puts the word right' 1 "$(on "grep -c ' keep_at=$region ' /etc/modprobe.d/raise.conf")"

echo '== a warm restart keeps the file system'
restart
check 'the same file system' "/keep ext4 $id" "$(on 'findmnt -no TARGET,FSTYPE,UUID /keep' | tr -s ' ')"
check 'the mark is still there' here "$(on 'cat /keep/mark')"

echo '== devices that are not ours'
on 'sudo umount /keep; sudo mke2fs -q -F -t ext4 -b 4096 -U 11111111-2222-3333-4444-555555555555 /dev/pmem0; sync'
other=$(on 'sudo sha256sum /dev/pmem0')
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'a file system with another id is refused' 1 $rc
check 'the refusal names it' 1 "$(grep -c '11111111-2222-3333-4444-555555555555' <<< "$out")"
check 'and it is untouched' "$other" "$(on 'sudo sha256sum /dev/pmem0')"
on 'sudo wipefs -qa /dev/pmem0; echo swap | sudo mkswap -q /dev/pmem0 > /dev/null 2>&1 || sudo mkswap /dev/pmem0 > /dev/null'
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'a device with any other content is refused' '1 1' "$rc $(grep -c 'not ours: swap' <<< "$out")"
on 'sudo dd if=/dev/zero of=/dev/pmem0 bs=1M count=1024 status=none; sudo sed -i "s/^KEEP_SIZE=.*/KEEP_SIZE=0x20000000/" /var/lib/raise/areas'
empty=$(on 'sudo sha256sum /dev/pmem0')
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'a device of another size is refused' 1 $rc
check 'the refusal names the size that is there' 1 "$(grep -c 'pmem0 at .* 1073741824 bytes' <<< "$out")"
on "sudo sed -i 's/^KEEP_SIZE=.*/KEEP_SIZE=0x40000000/; s/^KEEP_AT=.*/KEEP_AT=0x7000000000/' /var/lib/raise/areas"
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'a device in another place is refused' '1 1' "$rc $(grep -c 'no kept disk at 0x7000000000' <<< "$out")"
check 'the empty device was not touched' "$empty" "$(on 'sudo sha256sum /dev/pmem0')"
on "sudo sed -i 's/^KEEP_AT=.*/KEEP_AT=$keep/' /var/lib/raise/areas"

echo '== lost memory'
restart
check 'an empty kept disk is made again with the same id' "/keep ext4 $id" "$(on 'findmnt -no TARGET,FSTYPE,UUID /keep' | tr -s ' ')"
check 'and it is empty' 'lost+found' "$(on 'sudo ls -A /keep')"

echo '== a kept disk of ours that is damaged'
sums() { on 'sudo sha256sum /dev/pmem0'; }
on 'echo here | sudo tee /keep/mark > /dev/null; sudo umount /keep; sudo dd if=/dev/urandom of=/dev/pmem0 bs=4096 seek=1 count=20000 conv=notrunc status=none'
on 'sudo cp --sparse=always /dev/pmem0 /var/tmp/before'
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'it is refused, with the reason and the way out' '1 1 1' \
  "$rc $(grep -c 'our kept disk and it is damaged: e2fsck ended with' <<< "$out") $(grep -c 'keep.sh new' <<< "$out")"
# The check of the file system writes into its own record that it found damage: in page 0 and its copies, which lie in
# the first two pages of a group of 32768.
# shellcheck disable=SC2016 # awk's words
touched=$(on 'sudo cmp -l /var/tmp/before /dev/pmem0' | awk '{ print int(($1 - 1) / 4096) }' | sort -nu)
check 'and only the own record of the file system is touched' '0 none' \
  "$(head -1 <<< "$touched") $(awk '$1 % 32768 > 1 { print; more = 1 } END { if (!more) print "none" }' <<< "$touched" | xargs)"
on 'sudo rm /var/tmp/before'
on 'sudo dd if=/dev/zero of=/dev/pmem0 bs=4096 count=1 conv=notrunc status=none'
bad=$(sums)
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'one whose start is gone does not count as empty' '1 1' "$rc $(grep -c 'damaged: its start is gone' <<< "$out")"
check 'and it is untouched' "$bad" "$(sums)"
restart
check 'the server starts all the same, without /keep' '0 1' "$(on 'mountpoint -q /keep && echo 1 || echo 0; systemctl is-failed --quiet raise-keep && echo 1' | xargs)"
check 'and it is still untouched' "$bad" "$(sums)"
on 'sudo bash /usr/lib/raise/keep.sh new && sudo systemctl restart raise-keep.service keep.mount' > /dev/null
check 'a person may throw it away' "/keep ext4 $id" "$(on 'findmnt -no TARGET,FSTYPE,UUID /keep' | tr -s ' ')"
out=$(on 'sudo bash /usr/lib/raise/keep.sh new 2>&1'); rc=$?
check 'but not while it is in use' '1 1' "$rc $(grep -c 'umount /keep first' <<< "$out")"

echo "install: $passed ok, $failed failed"
[ "$failed" = 0 ]
