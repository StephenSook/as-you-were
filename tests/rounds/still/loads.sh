#!/usr/bin/env bash
# When does the loader say that this server is protected? Runs inside the test server, in /root/still, without a crash.
# Every case is a real change to the running server, and the kernel's own word (kexec_crash_loaded) stands beside ours.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1
[ "$(systemd-detect-virt)" != none ] || { echo 'only inside a virtual computer' >&2; exit 2; }
release=$(uname -r)
passed=0 failed=0

check() { # check <what> <wanted> <got>: two empty answers are no agreement
  if [ -n "$2" ] && [ "$2" = "$3" ]; then passed=$((passed + 1)); echo "ok    $1"; else
    failed=$((failed + 1)); printf 'FAIL  %s\n  wanted: %s\n  got:    %s\n' "$1" "$2" "$3"; fi
}
kernel() { cat /sys/kernel/kexec_crash_loaded; }
# What the kernel holds, as `raise arm` wrote it down when it loaded that: a refusal may not touch it.
held() { sha256sum < /run/raise/load.json; }
arm=(./raise arm --image second.img)
good() { "${arm[@]}" > good || { echo 'the usual load failed:'; cat good; exit 1; }; }
refused() { # refused <what> <the kernel's own word> <text of the reason> <command...>
  local what=$1 word=$2 reason=$3 out rc
  shift 3
  out=$("$@"); rc=$?
  check "$what" "1 1 $word" "$rc $(grep -c "^NOT PROTECTED: .*$reason" <<< "$out") $(kernel)"
  [ "$rc" = 1 ] && grep -q "$reason" <<< "$out" || printf '  said:   %s\n' "$out"
}

refuses() { # refuses <what> <text of the reason> <words of raise arm...>: nothing is loaded, and what was there stays
  local what=$1 reason=$2 before
  shift 2
  before=$(held)
  refused "$what" 1 "$reason" "${arm[@]}" "$@"
  check '  and the one from before stays' "$before" "$(held)"
}

bash server.sh module
bash server.sh image raise-first

echo '== an image that is not made'
unmade() { # unmade <what> <text of the reason> <build.sh> <its words...>
  local what=$1 reason=$2 out rc
  shift 2
  out=$(bash "$@" --first raise-first --out none.img 2>&1); rc=$?
  check "$what" '1 yes no' "$((rc != 0)) $(grep -q "$reason" <<< "$out" && echo yes) $([ -e none.img ] && echo yes || echo no)"
}
mkdir other
cp build.sh other/
{ cat devices; echo 'nothing no_such_module'; } > other/devices
unmade 'a device of machines whose module this kernel does not have' no_such_module other/build.sh --module virtax_host.ko
LC_ALL=C sed s/vermagic=./vermagic=9/ virtax_host.ko > other/virtax_host.ko
unmade 'our kernel module for another kernel' "is built for Linux 9.*, not for $release" build.sh --module other/virtax_host.ko

echo '== a load that is as it has to be'
good
./raise loaded > /dev/null
check 'it says so, and so does the kernel' '0 1' "$? $(kernel)"
record=/run/raise/load.json
field() { python3 -I -c 'import json, sys; print(eval(sys.argv[1], {"r": json.load(open("/run/raise/load.json"))}))' "$1"; }
check 'the record has the hash of the kernel' "$(sha256sum < "/boot/vmlinuz-$release" | cut -c1-64)" "$(field 'r["kernel"]["sha256"]')"
check 'and this start of Linux' "$(cat /proc/sys/kernel/random/boot_id)" "$(field 'r["boot"]')"
settings=$(cd /sys/module && grep -H . kvm/parameters/* kvm_*/parameters/* 2> /dev/null | sed 's#/parameters/#.#; s/:/=/' | grep -v '[ (]' | LC_ALL=C sort)
check 'and every setting of KVM' "$settings" "$(field '"\n".join(r["kvm"])' | LC_ALL=C sort)"
check 'and the words of our kernel module' "$(cd /sys/module/virtax_host/parameters && printf 'virtax_host.keep_at=%s virtax_host.keep_size=%s virtax_host.keep_room=%s' "$(cat keep_at)" "$(cat keep_size)" "$(cat keep_room)")" "$(field '" ".join(r["module"])')"
one=$(cat /sys/devices/system/cpu/online)
echo 0 > /sys/devices/system/cpu/cpu1/online
check 'the processor is off' 1 "$([ "$(cat /sys/devices/system/cpu/online)" != "$one" ] && echo 1)"
./raise loaded > /dev/null
check 'it stays so when a processor goes' 0 $?
echo 1 > /sys/devices/system/cpu/cpu1/online
./raise loaded > /dev/null
check 'and when it comes back' 0 $?
lists=$(for number in $(seq 0 $(($(nproc) - 1))); do taskset -c "$number" ./raise processor | sha256sum; done | sort | uniq -c | xargs)
check 'each processor offers the same' "$(nproc) $(./raise processor | sha256sum | xargs)" "$lists"

echo '== a processor that offers something else than at the load'
offers=$(./raise processor | grep -E '^(cpuid|register|ability) ' | head -c -1 | sha256sum | cut -c1-64)
check 'the record has the hash of what it offers' "$offers" "$(field 'r["abilities"]')"
# Planted in the record: new microcode in a running server cannot be had here.
cp "$record" kept.json
offered() { python3 -I -c 'import json, sys; r = json.load(open("kept.json")); r["abilities"] = json.loads(sys.argv[1]); json.dump(r, open("/run/raise/load.json", "w"))' "$1"; }
offered '"0000"'
refused 'another list than now is a reason' 1 'offer something else to machines than when the second Linux was loaded' ./raise loaded
offered null
refused 'and so is a record without one' 1 'an older raise loaded the second Linux and did not write down what the processor and KVM offered' ./raise loaded
cp kept.json "$record"
./raise loaded > /dev/null
check 'with the right one all is as before' 0 $?

echo '== a module that does not know where KVM keeps a machine'
where="virtax's module was not told where this KVM keeps a machine's state"
lacks() { # what the file for others says: whether it is of this start, how many reasons it has, and how many are that one
  python3 -I -c 'import json, sys
told = json.load(open("/run/raise/server.json"))
print(told["boot"] == open("/proc/sys/kernel/random/boot_id").read().strip(), len(told["lacks"]), sum(sys.argv[1] in lack for lack in told["lacks"]))' "$where"
}
./raise loaded > /dev/null
check 'the file for others says that nothing is missing' 'True 0 0' "$(lacks)"
modprobe -r kvm_amd
modprobe kvm_amd
refused 'KVM was loaded anew' 1 "$where" ./raise loaded
check 'the file for others has it too' 'True 1 1' "$(lacks)"
./raise-state arm
./raise loaded > /dev/null
check 'told anew, all is as before' '0 True 0 0' "$? $(lacks)"
rmmod virtax_host
refused 'without the module' 1 'no machine could go on: /dev/virtax-crash: No such file' ./raise loaded
bash server.sh module
good

echo '== an image that can put the network back, and one that cannot'
check 'without the program a note says so' 1 "$(./raise loaded | grep -c '^note: the image has no bin/raise-net')"
mkdir -p with/bin
echo '#!/bin/sh' > with/bin/raise-net
# A program that may not run is none, and raise arm says so.
chmod 755 with/bin/raise-net
{ cat second.img; (cd with && find . -mindepth 1 | cpio -o -H newc --quiet); } > with.img
./raise arm --image with.img > said
check 'with it there is no such note' '0 0' "$? $(grep -c raise-net said)"
good

echo '== programs that were not made together'
check 'without a list a note says so' 1 "$(./raise loaded | grep -c '^note: /usr/lib/raise/release is not there')"
# Programs of these names that only sleep.
mkdir older
cp /bin/sleep older/virtax-worker
cp /bin/sleep older/virtax-vmm
older() { older/virtax-worker 1000 & older/virtax-vmm 1000 & sleep 0.2; out=$(./raise loaded); }
younger() {
  # shellcheck disable=SC2046 # these are numbers
  kill $(jobs -p)
  wait 2> /dev/null
  ./raise loaded > /dev/null
  check 'when they have ended all is as before' 0 $?
}
older
check 'but a worker that knows nothing of a crash is named' 1 "$(grep -c '^NOT PROTECTED: the worker, process [0-9]*, .* does not know VIRTAX_' <<< "$out")"
check 'and so is a monitor' 1 "$(grep -c '^NOT PROTECTED: the monitor, process [0-9]*, .* does not know VIRTAX_KEEP_MACHINES' <<< "$out")"
younger
mkdir made
cp raise raise-first virtax_host.ko /usr/local/bin/virtax-vmm /usr/local/bin/virtax-worker made/
check 'the list is written' 'made/release: 4 programs and the module' "$(bash tree/raise/install/list.sh made)"
cp made/release /usr/lib/raise/release
# With a list, the program from which the next image is made has to be on the drive.
cp raise-first /usr/lib/raise/raise-first
good
check 'with the programs of the list there is no note and no reason' '0 0' "$(./raise loaded > said; echo $?) $(grep -c release said)"
for name in worker vmm; do
  # A byte behind its end changes nothing in what it does.
  cp -p "/usr/local/bin/virtax-$name" "made/virtax-$name"
  echo >> "/usr/local/bin/virtax-$name"
  refused "another virtax-$name on the drive" 1 "virtax-$name on the drive is of another build" ./raise loaded
  refuses 'and nothing is loaded then' "virtax-$name on the drive is of another build"
  cp -p "made/virtax-$name" "/usr/local/bin/virtax-$name"
  good
done
cp raise-first /usr/lib/raise/raise-first
good
: > /usr/lib/raise/raise-first
refused 'an empty program from which the next image would be made' 1 'raise-first on the drive is of another build' ./raise loaded
refuses 'and nothing is loaded then' 'raise-first on the drive is of another build'
rm /usr/lib/raise/raise-first
refuses 'and one that is not there' '/usr/lib/raise/raise-first: No such file or directory'
cp raise-first /usr/lib/raise/raise-first
good
older
check 'an older worker that runs is named' 1 "$(grep -c '^NOT PROTECTED: the worker, process [0-9]*, is of another build' <<< "$out")"
check 'and so is an older monitor' 1 "$(grep -c '^NOT PROTECTED: the monitor, process [0-9]*, is of another build' <<< "$out")"
younger
# An archive behind the image brings another first program. Linux unpacks it over the first one, so that one would run.
# The one on the drive stays the right one, so only the image can be the reason.
mkdir -p planted && printf '#!/bin/sh\n' > planted/init && chmod 755 planted/init
{ cat second.img; (cd planted && echo init | cpio -o -H newc --quiet); } > planted.img
arm=(./raise arm --image planted.img)
refuses 'another first program in the image' 'raise-first in the image is of another build'
arm=(./raise arm --image second.img)
cp made/release /usr/lib/raise/release
sed -i "s/^.*  virtax_host$/$(printf '%064d' 0)  virtax_host/" /usr/lib/raise/release
refuses 'another kernel module' 'the kernel module is of another build'
sed -i '/virtax-vmm$/d' /usr/lib/raise/release
refuses 'a list that leaves one out' 'does not have virtax-vmm'
rm /usr/lib/raise/release
good
rm /usr/lib/raise/raise-first

echo '== a load that is no longer ours, although the kernel says that one is there'
another() { kexec -p -s "/boot/vmlinuz-$release" --initrd="/boot/initrd.img-$release" --reuse-cmdline; }
strange='the kernel holds a second Linux that raise has not loaded, and it stays until a person says: kexec -p -u'
for of in 'over ours' 'beside no record of ours'; do
  another
  [ "$of" = 'over ours' ] || rm "$record"
  refused "somebody loaded another one $of" 1 "$strange" ./raise loaded
  refused 'it is not taken out to load ours' 1 "$strange" "${arm[@]}"
  refused 'and not by disarm' 1 "$strange" ./raise disarm
  kexec -p -u
  check 'what the reason names takes it out' 0 "$(kernel)"
  good
done
kexec -p -s -u
refused 'somebody took it out' 0 'holds no second Linux' ./raise loaded
good
# As a raise arm leaves it that was ended between the kernel's yes and the last line of the record.
begun() { python3 -I -c 'import json; to = "/run/raise/load.json"; r = json.load(open(to)); r["ranges"] = []; json.dump(r, open(to, "w"))'; }
begun
refused 'the one that loaded it was ended in the middle' 1 'not loaded as it was written down: raise arm' ./raise loaded
good
begun
./raise disarm > /dev/null
check 'it is ours all the same, and disarm takes it out' '0 0' "$? $(kernel)"
good
bash server.sh module
refused 'our kernel module was loaded again' 1 'was loaded again' ./raise loaded
good
sed -i "s/$(cat /proc/sys/kernel/random/boot_id)/00000000-0000-0000-0000-000000000000/" "$record"
refused 'the record is of another start of Linux' 1 'before this server started' ./raise loaded
good
old=$(cat /sys/module/kvm/parameters/halt_poll_ns)
echo $((old + 1)) > /sys/module/kvm/parameters/halt_poll_ns
refused 'a setting of KVM was changed' 1 "only now: kvm.halt_poll_ns=\|only when the second Linux was loaded: kvm.halt_poll_ns=" ./raise loaded
echo "$old" > /sys/module/kvm/parameters/halt_poll_ns
./raise loaded > /dev/null
check 'and is as before' 0 $?

echo '== a server that is no longer as the installer left it'
systemctl unmask --quiet kdump-tools.service
refused 'a dump tool is on again' 1 'kdump-tools.service' ./raise loaded
refuses 'and nothing is loaded beside it' 'kdump-tools.service'
bash /usr/lib/raise/dumps.sh off
good
echo Y > /sys/module/kernel/parameters/crash_kexec_post_notifiers
refused 'other parts of the kernel run first after a crash' 1 'crash_kexec_post_notifiers' ./raise loaded
refuses 'and nothing is loaded then' 'crash_kexec_post_notifiers'
echo N > /sys/module/kernel/parameters/crash_kexec_post_notifiers
good
watched=$(sysctl -n kernel.nmi_watchdog)
sysctl -q kernel.nmi_watchdog=0
check 'nothing sees that a processor hangs, and a note says so' 1 "$(./raise loaded | grep -c '^note: kernel.nmi_watchdog is off')"
words=(panic_on_oops)
# A processor can give its virtual machines no counters, and then there is no such watchdog. Without it the second switch
# says nothing.
if sysctl -q kernel.nmi_watchdog=1; then
  words+=(hardlockup_panic)
  check 'with the watchdog on there is no note' '0 0' "$(./raise loaded > said; echo $?) $(grep -c nmi_watchdog said)"
else
  echo 'NOT TRIED: the watchdog on, and hardlockup_panic: this server has no counters for it'
fi
for word in "${words[@]}"; do
  sysctl -q "kernel.$word=0"
  refused "$word is off" 1 "kernel.$word is off" ./raise loaded
  refuses 'and nothing is loaded then' "kernel.$word is off"
  sysctl -q "kernel.$word=1"
  good
done
[ "$(sysctl -n kernel.nmi_watchdog)" = "$watched" ] || sysctl -q "kernel.nmi_watchdog=$watched"
check 'root alone reads what is loaded' '700 600' "$(stat -c %a /run/raise "$record" | xargs)"
mv /usr/lib/raise/apic.sh /root/apic.sh
refused 'a check of the installer is gone' 1 'apic.sh check failed' ./raise loaded
mv /root/apic.sh /usr/lib/raise/apic.sh
sed 's/\bsvm\b/vmx/' /proc/cpuinfo > intel
refused 'a processor whose machines cannot be kept' 1 'only machines on AMD processors are kept' \
  unshare -m sh -c 'mount --bind intel /proc/cpuinfo && exec ./raise loaded'
systemctl stop keep.mount
refused 'the kept disk is not mounted' 1 'no kept disk is mounted' ./raise loaded
systemctl start keep.mount
./raise loaded > /dev/null
check 'and is again' 0 $?

echo '== something that came only after the load'
good
bash server.sh stranger
refused 'a card that nothing knows' 1 '1234:11e8' ./raise loaded
"${arm[@]}" > said
check 'a new load takes it off the bus and says so' '1 0' "$(grep -c '(1234:11e8) has no driver and was on the bus: off now$' said) $(./raise loaded > /dev/null; echo $?)"
insmod plant/channel.ko
refused 'somebody who uses old-style DMA' 1 'old-style DMA is in use (channel 1: planted)' ./raise loaded
refuses 'and nothing is loaded then' 'old-style DMA is in use'
rmmod channel
good
modprobe i6300esb
refused 'a watchdog' 1 'the watchdog of i6300esb came only after' ./raise loaded
good
./raise loaded > /dev/null
check 'a new load knows it' '0 i6300esb' "$? $(field '"\n".join(r["watchdogs"])' | grep i6300esb)"

echo '== what is not loaded at all'
sed "s/$release/${release/-*/-1-generic}/g" "/boot/vmlinuz-$release" > /root/other-kernel
refuses 'the kernel file of another build' 'and this server runs' --kernel /root/other-kernel
note=$(od -An -v -tx1 /sys/module/virtax_host/notes/.note.gnu.build-id | tr -d ' \n')
python3 -I - "$note" << 'PY'
import sys
note, image = bytes.fromhex(sys.argv[1]), open("second.img", "rb").read()
assert image.count(note) == 1
open("/root/other.img", "wb").write(image.replace(note, note[:-1] + bytes([note[-1] ^ 1])))
# The same with another name for the program that goes on after the checks.
assert b"next\0" in image
open("/root/ends.img", "wb").write(image.replace(b"next\0", b"nexx\0"))
# The same with the list of the server's drives, and one that would lie over what is said at the load.
assert image.count(b"raise/next.json\0") == 1
open("/root/lost.img", "wb").write(image.replace(b"raise/next.json\0", b"raisf/next.json\0"))
open("/root/older.img", "wb").write(image.replace(b"raise/next.json\0", b"raise/next.jsom\0"))
PY
refuses 'an image with another build of our kernel module' 'does not have the build of virtax_host' --image /root/other.img
: > /root/empty.img
head -c 3000000 second.img > /root/cut.img
refuses 'an image that is empty' 'empty.img is empty, cut off, or not made by' --image /root/empty.img
refuses 'an image of which only the beginning is there' 'cut.img is empty, cut off, or not made by' --image /root/cut.img
refuses 'an image that has nothing to go on with' 'has no next, so nothing would go on after the checks' --image /root/ends.img
refuses 'an image that does not know the drives' "has no raise/next.json that can be read, so the server's own drives" --image /root/lost.img
refuses 'an image with an older word of this server' 'has a raise/next.jsom of its own, which would count' --image /root/older.img
./raise loaded > /dev/null
check 'after all these it is still the usual one' 0 $?
./raise disarm > said
check 'disarm takes it out' '0 0 0' "$? $(kernel) $(wc -l < said)"
refused 'and then there is none' 0 'no second Linux is loaded: raise arm' ./raise loaded
rmmod virtax_host
refused 'without our kernel module' 0 'the module has no kept region' "${arm[@]}"
insmod virtax_host.ko
refused 'with a module that was given no region' 0 'the module has no kept region: off' "${arm[@]}"
rmmod virtax_host
# shellcheck source=/dev/null
. /var/lib/raise/areas
insmod virtax_host.ko keep_at="$KEEP_AT" keep_size="$KEEP_SIZE" 2> /dev/null
refused 'with a module that was given a region that others have' 0 'the module has no kept region: .* are not used' "${arm[@]}"
rmmod virtax_host
sysctl -q kernel.ftrace_enabled=0
bash server.sh module
refused 'with a module that cannot watch the stop' 0 'does not watch the stop' "${arm[@]}"
rmmod virtax_host
sysctl -q kernel.ftrace_enabled=1
bash server.sh module
good
./raise loaded > /dev/null
check 'and all is well again' '0 1' "$? $(kernel)"
# Why that switch counts: without it the same error that starts the second Linux in a round (program) does not.
boot=$(cat /proc/sys/kernel/random/boot_id)
sysctl -q kernel.panic_on_oops=0
bash server.sh crash 1 -1 0 oops=2 > /dev/null 2>&1
check 'with the switch off this Linux runs on, broken' '1 1 yes' \
  "$(kernel) $(dmesg | grep -c 'BUG: kernel NULL pointer') $([ "$(cat /proc/sys/kernel/random/boot_id)" = "$boot" ] && echo yes)"
sysctl -q kernel.panic_on_oops=1
# The last case: only a restart gives the kernel the place back.
./raise disarm
echo $((256 << 20)) > /sys/kernel/kexec_crash_size
refused 'with a smaller place than was asked for' 0 "256 MiB, and $SECOND_MIB MiB were asked for" "${arm[@]}"

echo '== what raise status says'
status() { # status <what> <its end> <what to look for in its answer> <the value>
  local out rc
  out=$(./raise status --json); rc=$?
  check "$1" "$2 $4" "$rc $(python3 -I -c 'import json, sys; r = json.loads(sys.argv[1]); print(eval(sys.argv[2]))' "$out" "$3")"
}
status 'the reason is in it' 1 'r["protected"], [why for why in r["why"] if "were asked for" not in why]' "(False, ['no second Linux is loaded: raise arm'])"

echo "loads: $passed ok, $failed failed"
[ "$failed" = 0 ]
