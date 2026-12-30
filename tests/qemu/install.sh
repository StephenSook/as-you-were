#!/usr/bin/env bash
# The installer in a virtual server: the boot settings, the kept disk after a restart, virtax's services with their
# folders on it, a second Linux that is loaded by itself and again when something changes, a second call that changes
# nothing, every case in which it must keep its hands off, and the way back.
# Usage: install.sh [number of the virtual server]
# SERVER_WORDS are those with which server.sh made it: one start hangs, and then the power goes off and on. The published
# virtax is not enough, it has no part for a crash: --virtax <folder with our build> --mem 8192 --cpus 4
# PROGRAMS names the folder with the programs of the second Linux that were made with that build, and with their list
# (raise/install/list.sh).
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 1
server=${SERVER:-tests/qemu/server.sh}
programs=${PROGRAMS:?names the folder with the programs of the second Linux}
program=$programs/raise-net
n=${1:-1} made=${SERVER_WORDS:?are those with which server.sh made this server}
# What the rule says for the four machines that a region of 1 GiB holds, on the four processors of this server.
second=$(bash raise/install/size.sh 1 1 4 4)
second=${second%% *}
sizes="--region 1 --keep 1"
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
  on 'sudo find /etc/default/grub /etc/default/grub.d /etc/grub.d /etc/udev/rules.d /boot/grub/grub.cfg /boot/grub/grubenv /etc/modprobe.d /etc/sysctl.d /etc/systemd/system /etc/systemd/system.conf.d /usr/lib/systemd/system-generators /usr/lib/systemd/system-shutdown /usr/local/sbin /usr/lib/raise /var/lib/raise ! -name "second-*.img" ! -name "new.*" ! -type d -printf "%p %s %T@\n" 2> /dev/null | sort > state; echo "$(wc -l < state) files $(sha256sum < state)"'
}
put() {
  tar c raise/install raise/image raise/net/image.sh raise/net/raise-net.service virtax/worker/storage/systemd |
    bash "$server" ssh "$n" 'rm -rf tree && mkdir -p tree/programs tree/none && tar x -C tree' &&
    tar c -C "$programs" . | bash "$server" ssh "$n" 'tar x -C tree/programs'
}
install() { on "sudo bash tree/raise/install/install.sh $1 2>&1"; }
remove() { on 'sudo bash tree/raise/install/remove.sh 2>&1'; }
areas() { on "sudo sed -n 's/^$1=//p' /var/lib/raise/areas"; }
# The words with which a service of virtax runs that have to do with what is kept.
words() { on "echo \$(tr '\\0' '\\n' < /proc/\$(systemctl show --property MainPID --value virtax-$1)/environ | grep -E '^VIRTAX_(KEEP|RAISED|STORAGE|PROTECTED)' | sort) ."; }
# The cluster counts a server as alive for a while after its services have gone, so these are asked too.
alive() {
  # shellcheck disable=SC2016 # it runs over there
  on 'for _ in $(seq 120); do [ "$(systemctl is-active virtax-storage virtax-worker | xargs)" != "active active" ] || exit 0; sleep 0.5; done; exit 1' &&
    bash "$server" wait "$n" > /dev/null 2>&1 && echo yes || echo no
}
# Whether a second Linux waits, once this start has had its time to load one: how raise loaded ends, and the kernel's word.
armed() {
  # shellcheck disable=SC2016 # it runs over there
  on 'for _ in $(seq 180); do systemctl list-jobs --no-legend | grep -q raise-arm || break; sleep 1; done
    raise loaded > said; echo "$? $(cat /sys/kernel/kexec_crash_loaded)"; grep "^NOT PROTECTED" said' | xargs
}
# shellcheck disable=SC2016 # it runs over there
image() { on 'sha256sum < /usr/lib/raise/second-$(uname -r).img'; }
# What lies on /keep in a start without the kept disk.
# shellcheck disable=SC2016 # it runs over there
ordinary() { on 'echo $(findmnt -bno TARGET,SOURCE,FSTYPE,SIZE /keep) $(stat -c "%U %a" /keep) $(findmnt -no OPTIONS /keep | tr , "\n" | grep -xE "nosuid|nodev|noexec" | sort | xargs)'; }
tight='root 700 nodev noexec nosuid'
tried() { on 'grub-editenv - list | sed -n s/^raise_state=//p'; }
# Whether the kernel has set so much aside: at times 256 MiB more, below 4 GiB for old devices. It does not say it while a
# second Linux is being loaded.
# shellcheck disable=SC2016 # it runs over there
place() { on 'for _ in $(seq 60); do cat /sys/kernel/kexec_crash_size 2> /dev/null && break; sleep 1; done'; }
placed() { [[ $(($(place) >> 20)) =~ ^($1|$(($1 + 256)))$ ]] && echo yes; }
# What a server is after a start, for the comparison of before and after us.
whole() {
  # shellcheck disable=SC2016 # it runs over there
  on 'cat /proc/cmdline; findmnt -rno TARGET,SOURCE,FSTYPE | sed "s/net:.[0-9]*.//" | sort; systemctl list-unit-files --no-legend --no-pager | grep -vw transient | sort
    cut -d" " -f1 /proc/modules | sort; cd /proc/sys/kernel; grep . panic panic_on_oops hardlockup_panic; cd /etc; find default modprobe.d sysctl.d udev/rules.d systemd ! -type d -printf "%p %l\n" | sort
    find /usr/lib/systemd/system-generators /usr/lib/systemd/system-shutdown /usr/local/sbin /boot/grub -maxdepth 1 -printf "%p %l\n" | sort; grub-editenv - list
    find default grub.d modprobe.d sysctl.d udev/rules.d systemd /boot/grub/grub.cfg -type f -print0 | sort -z | xargs -0 sha256sum'
}

reach
put
# The server has a dump tool, as many have. It brings a place for its own second Linux and loads that one.
on 'sudo sh -c "apt-get update -q; DEBIAN_FRONTEND=noninteractive apt-get install -y -q kdump-tools"' > /dev/null 2>&1
# And a service that every start needs but a second one.
on 'cd /etc/systemd/system; printf "[Unit]\\nConditionPathExists=!/proc/vmcore\\n[Service]\\nType=oneshot\\nRemainAfterExit=yes\\nExecStart=true\\n[Install]\\nWantedBy=multi-user.target\\n" > planted-needed.service
  systemctl enable --quiet planted-needed'
restart
check 'the dump tool has its own second Linux loaded' '1 1' \
  "$(on 'cat /sys/kernel/kexec_crash_loaded; grep -c crashkernel= /proc/cmdline' | xargs)"
usual=$(whole)
# What the kernel does on its own errors before us: a removal gives that back at once, not only at the next start.
owners() { on 'cd /proc/sys/kernel; grep . panic panic_on_oops hardlockup_panic | sort' | xargs; }
owned=$(owners)
echo '== needs'
out=$(on "sudo bash tree/raise/install/preflight.sh $sizes")
echo "$out"
check 'the server has what is needed' 'failures: 0' "$(tail -1 <<< "$out")"
check 'what is left for its own Linux is enough for these machines' 0 "$(grep -c '^note  own memory' <<< "$out")"
check 'with a region of 4 GiB it is not, and that is said' 1 \
  "$(on 'sudo bash tree/raise/install/preflight.sh --region 4 --keep 1' | grep -c '^note  own memory .* are left for this server')"
check 'nothing is said of an overcommit that nobody has written' 0 "$(grep -c '^note  overcommit' <<< "$out")"
for times in 2.2 1.0 '\"disabled\"'; do
  check "with overcommit = $times it is said, unless it is 1.0" "$([ "$times" = 1.0 ] && echo 0 || echo 1)" \
    "$(on "sudo unshare -m sh -c 'mkdir -p /etc/virtax && mount -t tmpfs none /etc/virtax && printf \"[own]\\novercommit = %s\\n[common]\\n\" $times > /etc/virtax/worker.toml &&
      bash tree/raise/install/preflight.sh $sizes'" | grep -c '^note  overcommit')"
done
check 'and the dump tool is named' 1 "$(grep -c '^note .*kdump-tools.service .*udev rule' <<< "$out")"
out=$(on "sed 's/\\bsvm\\b/vmx/' /proc/cpuinfo > intel; sudo unshare -m sh -c 'mount --bind intel /proc/cpuinfo && bash tree/raise/install/preflight.sh $sizes'")
check 'one by Intel is refused, with the reason' '1 failures: 1' \
  "$(grep -c '^FAIL  processor .*only machines on AMD processors are kept' <<< "$out") $(tail -1 <<< "$out")"
check 'a driver with RDMA is named, when there is one' '0 1' \
  "$(grep -c '^note  rdma' <<< "$out") $(on "sudo modprobe siw && sudo bash tree/raise/install/preflight.sh $sizes; sudo modprobe -r siw; sudo modprobe -r ib_core" | grep -c '^note  rdma  *siw lets other computers')"
out=$(on "sed 's/\\bsvm\\b/vmx/' /proc/cpuinfo > intel; sudo unshare -m sh -c 'mount --bind intel /proc/cpuinfo && bash tree/raise/install/preflight.sh $sizes'")
check 'one by Intel is refused, with the reason' '1 failures: 1' \
  "$(grep -c '^FAIL  processor .*only machines on AMD processors are kept' <<< "$out") $(tail -1 <<< "$out")"
check 'without the programs it does not say whether the own drive comes back' 1 "$(grep -c '^note  own system' <<< "$out")"
out=$(on "sudo bash tree/raise/install/preflight.sh $sizes --programs tree/programs")
check 'with them it does' '1 failures: 0' "$(grep -c '^ok    own system' <<< "$out") $(tail -1 <<< "$out")"
check 'and they say that this kernel is one on which machines are kept' 1 \
  "$(grep -c '^ok    kernel  *7.0.0-56-generic (machines are kept on: .*)$' <<< "$out")"
out=$(on "echo 7.0.0-43-generic > older; sudo unshare -m sh -c 'mount --bind older /proc/sys/kernel/osrelease && bash tree/raise/install/preflight.sh $sizes --programs tree/programs'")
check 'on another build of that Linux nothing is installed, with the reason' '1 failures: 1' \
  "$(grep -c '^FAIL  kernel  *the state of a machine was never read on Linux 7.0.0-43-generic (machines are kept on: .*)$' <<< "$out") $(tail -1 <<< "$out")"
other=$(on "cp -r tree/programs tree/other; sed -i 's/^[0-9a-f]*  virtax-worker$/$(printf '0%.0s' {1..64})  virtax-worker/' tree/other/release
  sudo bash tree/raise/install/preflight.sh $sizes --programs tree/other; rm -r tree/other")
check 'a virtax of another build is named before the restart, and it can come later' '1 1 failures: 0' \
  "$(grep -c '^ok    one build' <<< "$out") $(grep -c '^note  one build  *virtax-worker: of another build' <<< "$other") $(tail -1 <<< "$other")"
# shellcheck disable=SC2016 # it runs over there
out=$(on 'mkdir probes; printf "#!/bin/sh\\n[ \"\$1\" != --target=abstraction ] || exit 1\\nexec %s \"\$@\"\\n" "$(command -v grub-probe)" > probes/grub-probe; chmod 755 probes/grub-probe
  bash tree/raise/install/writes.sh; echo "ended with $?"; PATH=$PWD/probes:$PATH bash tree/raise/install/writes.sh; echo "ended with $?"; rm -r probes')
check 'where GRUB can write is known, and where one question about it has no answer nobody says so' 'ext2 ended with 0 1 ended with 1' \
  "$(sed -n '1,2p' <<< "$out" | xargs) $(grep -c '^something unknown' <<< "$out") $(tail -n 1 <<< "$out")"
[ "$failed" = 0 ] || [ -n "${GO_ON:-}" ] || exit 1

echo '== refusals before anything is written'
before=$(state)
check 'the comparison sees the files' yes "$([ "${before%% *}" -ge 10 ] && echo yes || echo "$before")"
for script in preflight install; do
  out=$(on "sudo timeout 10 bash tree/raise/install/$script.sh --region 1 --keep 1 --second 2>&1"); rc=$?
  check "$script: a size without its number is refused" "$([ $script = preflight ] && echo 2 || echo 1) 1" \
    "$rc $(grep -c '^usage: preflight.sh' <<< "$out")"
done
out=$(install "--region 900 --keep 1"); rc=$?
check 'too little memory is refused' 1 $rc
check 'the refusal names both numbers' 1 "$(grep -c 'wants 901 GiB .* has [0-9]* GiB' <<< "$out")"
out=$(install "$sizes --second 64"); rc=$?
check 'too small a second Linux is refused' '1 1' "$rc $(grep -c '^FAIL  second Linux' <<< "$out")"
out=$(install "$sizes --second $((second - 1))"); rc=$?
check 'also by one MiB, and the sum is said' '1 1' \
  "$rc $(grep -c "^FAIL  second Linux .*at least $second MiB: 576 for the tables of virtax's network + .* for 4 machines + " <<< "$out")"
on 'cp tree/raise/install/preflight.sh right; sed -i s/^wanted=0[^\ ]*/wanted=0.1.1/ tree/raise/install/preflight.sh'
out=$(install "$sizes"); rc=$?
check 'another release of virtax is refused' '1 1' "$rc $(grep -c '^FAIL  virtax .*wanted: 0\.1\.1, ' <<< "$out")"
on 'mv right tree/raise/install/preflight.sh'
out=$(install "$sizes --programs tree/none"); rc=$?
check 'a folder without the programs is refused' '1 1' "$rc $(grep -c '^tree/none/raise is missing' <<< "$out")"
on 'cp -r tree/programs tree/newer; echo >> tree/newer/raise-net'
out=$(install "$sizes --programs tree/newer"); rc=$?
check 'and so is one with a list of other programs' '1 1' "$rc $(grep -c '^tree/newer/release is not the list' <<< "$out")"
out=$(install "--region 1 --keep x"); rc=$?
check 'a size that is no number is refused' '1 1' "$rc $(grep -c '^usage' <<< "$out")"
on 'mkdir -p away; mount --bind away /usr/share/virtax'
out=$(install "$sizes --programs tree/programs"); rc=$?
on 'umount /usr/share/virtax; rmdir away'
check 'a system on a drive that would not come back is refused' '1 1' "$rc $(grep -c '^FAIL  own system .*/usr/share/virtax' <<< "$out")"
on 'printf "[Unit]\\n# As dump tools have it.\\nConditionPathExists=/proc/vmcore\\n[Service]\\nExecStart=true\\n" > /etc/systemd/system/planted-dumps.service; systemctl daemon-reload'
out=$(install "$sizes"); rc=$?
check 'a unit that we do not know and that reads the dead memory is named, and nothing is installed beside it' '1 1' \
  "$rc $(grep -c '^FAIL  crash dumps .*planted-dumps.service reads /proc/vmcore' <<< "$out")"
check 'one that keeps away from a second Linux is not' 0 "$(grep -c planted-needed <<< "$out")"
on 'rm /etc/systemd/system/planted-dumps.service; systemctl daemon-reload'
check 'the refusals wrote nothing' "$before" "$(state)"
on 'mkdir /var/lib/raise /var/lib/raise.removed; echo theirs > /var/lib/raise.removed/backup'
out=$(on 'sudo bash tree/raise/install/remove.sh 2>&1'); rc=$?
check 'an installation that ended before it wrote anything down can be taken back, and the dump tool keeps its second Linux' '0 1' \
  "$rc $(on 'cat /sys/kernel/kexec_crash_loaded')"
beside() { on 'cat /var/lib/raise.removed/backup; ls -d /var/lib/raise* | wc -l' | xargs; }
check 'and a folder of somebody else beside it stays, and is the only one' 'theirs 1' "$(beside)"

echo '== a kernel that comes or goes while the boot menu is made'
grub=$(on 'sudo cat /boot/grub/grub.cfg' | sha256sum)
# shellcheck disable=SC2016 # it runs over there
on 'cp "/boot/vmlinuz-$(uname -r)" /boot/vmlinuz-7.0.0-1-planted
  printf "#!/bin/sh\\n{ dpkg --configure -a; echo \"ended with \$?\"; } > /run/planted.said 2>&1\\nrm /boot/vmlinuz-7.0.0-1-planted\\n" > /etc/grub.d/43_planted; chmod 755 /etc/grub.d/43_planted'
out=$(install "$sizes"); rc=$?
check 'the packages are locked meanwhile' '1 ended with 2' "$(on 'grep -c "frontend lock was locked" /run/planted.said; tail -n 1 /run/planted.said' | xargs)"
check 'a menu that names a kernel that went all the same is not taken' '1 1' "$rc $(grep -c 'names files that are not there, .*/vmlinuz-7.0.0-1-planted' <<< "$out")"
check 'the old one is still there' "$grub" "$(on 'sudo cat /boot/grub/grub.cfg' | sha256sum)"
on 'rm /etc/grub.d/43_planted; rm -f /boot/vmlinuz-7.0.0-1-planted'
# shellcheck disable=SC2016 # it runs over there
out=$(on 'python3 -I -c "import fcntl, time; lock = open(\"/var/lib/dpkg/lock-frontend\", \"w\"); fcntl.lockf(lock, fcntl.LOCK_EX); time.sleep(30)" & sleep 1
  bash tree/raise/install/install.sh '"$sizes"' > /dev/null; echo "$?"; kill -0 $! 2> /dev/null && echo early || echo after')
check 'while packages change the installer waits' '0 after' "$(xargs <<< "$out")"
# A file of ours that stays ends the removal while it cleans up. One of somebody else does not matter to it.
on 'chattr +i /var/lib/raise/before/cmdline /var/lib/raise.removed/backup'
out=$(on 'sudo bash tree/raise/install/remove.sh 2>&1'); rc=$?
check 'that one is taken back too, up to a file that does not go away, and what is left is named' '1 1 1' \
  "$rc $(grep -c '^Removed\.' <<< "$out") $(on "test -s $(sed -n 's/^Something of what .* needs it: //p' <<< "$out")/state/before/cmdline && echo 1")"
out=$(on 'sudo bash tree/raise/install/remove.sh 2>&1'); rc=$?
check 'and a second call has nothing to do' '0 1' "$rc $(grep -c '^Nothing of ours is installed' <<< "$out")"

echo '== first call'
cmdline=$(on 'cat /proc/cmdline')
grub=$(on 'sudo cat /boot/grub/grub.cfg' | sha256sum)
out=$(install "$sizes"); rc=$?
echo "$out"
check 'install' 0 $rc
check 'without the programs it says that nothing is loaded' 1 "$(grep -c '^The programs are not here' <<< "$out")"
# A folder of the same drive, one of ours itself, and a drive.
for mounted in '/usr/lib/raise/theirs --bind theirs' '/var/lib/raise --bind /var/lib/raise' '/var/lib/raise/theirs -t tmpfs none'; do
  at=${mounted%% *}
  on "mkdir -p $at theirs; mount ${mounted#* } $at; echo theirs > $at/file"
  before=$(state)
  out=$(remove); rc=$?
  check "what somebody mounted at $at stays, and nothing is taken back" \
    "1 Something is mounted at $at, and what is on it is not ours: umount it first. Nothing was changed. $before" "$rc $(tail -n 1 <<< "$out") $(state)"
  on "rm -f $at/file; umount $at; [ $at = /var/lib/raise ] || rmdir $at"
done
out=$(on 'sudo bash tree/raise/install/remove.sh 2>&1'); rc=$?
check 'before the restart it can be taken back, and neither what the removal before it left nor the folder of somebody else is touched' \
  '0 theirs 2' "$rc $(beside)"
# What is loaded is the dump tool's own again.
check 'and the server is as it was' 'none 1' \
  "$(diff <(cat <<< "$usual") <(whole) || true; echo none) $(on 'cat /sys/kernel/kexec_crash_loaded')" # ignored: the check shows what differs.
out=$(install "$sizes --programs tree/programs"); rc=$?
check 'a call with the programs' '0 0' "$rc $(grep -c 'are not here' <<< "$out")"
check 'brings the list of what was made together' 1 "$(on 'cmp tree/programs/release /usr/lib/raise/release && grep -c "  raise-net$" /usr/lib/raise/release')"
check 'and raise is found by its name, and names the one of the dump tool' 1 \
  "$(on 'raise loaded | grep -c "^NOT PROTECTED: the kernel holds a second Linux that raise has not loaded"')"
check 'raise status names only the way out that works now' '1 1 1' \
  "$(on 'raise status > said; grep -c "^NOT PROTECTED: " said; grep -cx "NOT PROTECTED: the server was not restarted since the installation: restart it" said; grep -c "^note: raise loaded names .* more, which may go with that start$" said' | xargs)"
check 'nothing of it runs before there is a place for its list' 'inactive inactive' "$(on 'systemctl is-active raise-net raise-arm' | xargs)"
check 'it asks for a restart' 1 "$(grep -c 'Restart this server' <<< "$out")"
check 'the old boot menu is saved' "$grub" "$(on 'sudo cat /var/lib/raise/before/grub.cfg' | sha256sum)"
check 'the first start with it is only a try' try "$(tried)"
check 'the old kernel line is saved' "$cmdline" "$(on 'sudo cat /var/lib/raise/before/cmdline')"
one=$(state)
out=$(install "$sizes"); rc=$?
check 'a second call before the restart' 0 $rc
check 'it still asks for the restart' 1 "$(grep -c 'Restart this server' <<< "$out")"
check 'and changes nothing' "$one" "$(state)"

# One that runs already goes on, and the next start of it needs the kept disk.
check 'virtax runs on until the restart' yes "$(alive)"
out=$(on 'bash /usr/lib/raise/kept.sh check'); rc=$?
on 'systemctl restart virtax-storage virtax-worker'
check 'and they can be restarted' yes "$(alive)"
check 'as services without the folders, which are named' '1 2' "$rc $(grep -cE '^NOT PROTECTED: virtax-(storage|worker).service was started without /keep' <<< "$out")"
out=$(on "mv tree/virtax virtax-away; sudo bash tree/raise/install/install.sh $sizes 2>&1; echo \"ended with \$?\"; mv virtax-away tree/virtax")
check 'half a copy of the repository is refused' '1 1' "$(grep -c 'keep.conf is missing' <<< "$out") $(grep -cx 'ended with 1' <<< "$out")"
check 'and nothing is changed' "$one" "$(state)"
# A release has nothing of virtax's source, and that file beside the installer.
out=$(on "mkdir tree/raise/storage; mv tree/virtax virtax-away; cp virtax-away/worker/storage/systemd/keep.conf tree/raise/storage/
  sudo bash tree/raise/install/install.sh $sizes 2>&1; echo \"ended with \$?\"; mv virtax-away tree/virtax; rm -r tree/raise/storage")
check 'a release has it beside the installer' 'ended with 0' "$(tail -n 1 <<< "$out")"
check 'and nothing is changed there' "$one" "$(state)"

echo '== a first start that does not come up'
# The last words of ours are those of the try. Before them can be the last good ones.
plant() { on "sed -i '/raise_now}\" = 1 /,/^fi/s#^  set raise=\"memmap=.*#  set raise=\"$1\"#' /boot/grub/grub.cfg; grep -cxF '  set raise=\"$1\"' /boot/grub/grub.cfg"; }
line_now() { on 'cat /proc/cmdline' | tr ' ' '\n' | grep . | sort | xargs; }
usual_line=$(tr ' ' '\n' <<< "$cmdline" | grep . | sort | xargs)
# How many starts of Linux since then had this on their line.
begun() { bash "$server" console "$n" --from "$from" | grep -a 'Command line: ' | grep -cF "$1"; }
as_before() { # as_before <what> [<reason>]: nothing of ours is there, and nothing misses it
  local out rc
  check "$1" "$usual_line" "$(line_now)"
  check 'virtax runs, and no service failed' 'yes 0' "$(alive) $(on 'systemctl --failed --no-legend' | wc -l)"
  out=$(on 'bash /usr/lib/raise/came-up.sh check'); rc=$?
  check 'the check knows why there is no kept memory' '1 1' "$rc $(grep -c "^NOT PROTECTED: .* ${2:-did not come up}" <<< "$out")"
}
from=$(bash "$server" console "$n" --size)
check 'planted: a line with which Linux ends in a panic' 1 "$(plant 'init=/bin/false panic=10')"
restart
check 'Linux has begun with it' 1 "$(begun 'init=/bin/false')"
as_before 'the server came back by itself, with the line from before'
restart
check 'the next start is like this too' "$usual_line" "$(line_now)"
out=$(install "$sizes"); rc=$?
check 'a further installation says so and tries once more' '0 1 try' "$rc $(grep -c 'did not come up' <<< "$out") $(tried)"
from=$(bash "$server" console "$n" --size)
check 'planted: a line after which nothing happens' 1 "$(plant 'init=/usr/bin/sleep infinity')"
on 'systemctl reboot' > /dev/null 2>&1
for _ in $(seq 120); do [ "$(begun 'init=/usr/bin/sleep infinity')" = 0 ] || break; sleep 1; done
sleep 60
check 'Linux has begun with it, and the server does not answer' '1 no' \
  "$(begun 'init=/usr/bin/sleep infinity') $(on true 2> /dev/null && echo yes || echo no)"
bash "$server" down "$n" --hard > /dev/null 2>&1
# shellcheck disable=SC2086 # these are words
bash "$server" up "$n" $made > /dev/null 2>&1
as_before 'after the power was off and on it has the line from before'
install "$sizes" > /dev/null
# The network of this one is there in truth, or nobody could look.
on 'cd /etc/systemd/system; mkdir -p network-online.target.wants
  printf "[Service]\\nType=oneshot\\nExecStart=sh -c \"! grep -q memmap= /proc/cmdline\"\\n" > planted.service; ln -s ../planted.service network-online.target.wants/'
restart
armed > /dev/null
out=$(on 'journalctl -b -o cat -u raise-came-up; mountpoint /keep; raise status')
check 'planted: a start whose network does not come up is there, and does not stay' '1 1 1 again' \
  "$(grep -c '^planted.service failed: the next start is as before the installation' <<< "$out") $(grep -c '^/keep is a mountpoint' <<< "$out") $(grep -c '^note: the start with kept memory is still on trial' <<< "$out") $(tried)"
on 'rm -r /etc/systemd/system/planted.service /etc/systemd/system/network-online.target.wants/planted.service; systemctl daemon-reload'
restart
as_before 'the start after it has the line from before'
install "$sizes" > /dev/null

echo '== after the restart'
restart
region=$(areas REGION_AT) keep=$(areas KEEP_AT) id=$(areas KEEP_ID)
[ -n "$region" ] && [ -n "$keep" ] && [ -n "$id" ] || { echo 'the installer has written no areas'; exit 1; }
echo "region at $region, kept disk at $keep"
check 'region and kept disk start on 128 MiB borders' '0 0' "$((region % 0x8000000)) $((keep % 0x8000000))"
check 'the kernel line has both areas and the second Linux' 1 \
  "$(on 'cat /proc/cmdline' | grep -cF "memmap=1024M\$$region memmap=1024M!$keep crashkernel=${second}M")"
check 'the place for the second Linux is set aside' yes "$(placed "$second")"
check 'the kept disk is mounted by its id' "/keep ext4 $id" "$(on 'findmnt -no TARGET,FSTYPE,UUID /keep' | tr -s ' ')"
check 'every write goes to it at once' 'dax=always sync' \
  "$(on 'findmnt -no OPTIONS /keep' | tr , '\n' | grep -xE 'dax=always|sync' | sort | xargs)"
check 'the kernel ends after an error of its own' '1 1 10' "$(on 'cd /proc/sys/kernel; cat panic_on_oops hardlockup_panic panic' | xargs)"
check 'a restart that hangs has two minutes' RebootWatchdogUSec=2min "$(on 'systemctl show --property RebootWatchdogUSec')"
check 'from now on every start is with it' 'ok 0' "$(tried) $(on 'bash /usr/lib/raise/came-up.sh check' > /dev/null; echo $?)"
# Nothing says any more that it came up. This login goes on without the service.
# shellcheck disable=SC2016 # it runs over there
out=$(on 'mv /usr/lib/raise/came-up good; grub-editenv - set raise_state=again; grub-editenv - unset raise_good
  look() { "$@" bash /usr/lib/raise/came-up.sh look; echo "$? $(grub-editenv - list | sed -n s/^raise_state=//p)"; }
  systemctl stop ssh.socket ssh.service; look
  systemctl start ssh.socket; mkdir -p /run/systemd/system/ssh.service.d; printf "[Service]\\nExecStartPre=false\\n" > /run/systemd/system/ssh.service.d/planted.conf
  systemctl daemon-reload; look
  rm -r /run/systemd/system/ssh.service.d; systemctl daemon-reload; systemctl reset-failed ssh.service; systemctl restart ssh.socket
  sed "s/$/ raise.boot=x/" /proc/cmdline > second.line; look unshare -m sh -c "mount --bind second.line /proc/cmdline; exec \"\$@\"" -
  look; cmp good /usr/lib/raise/came-up && echo same; rm second.line good')
echo "$out"
check 'one where nobody can log in would not count as good' '1 1' "$(grep -A 1 '^ssh.socket does not run: ' <<< "$out" | grep -cx '1 again') $(grep -c '^ssh.socket does not run' <<< "$out")"
check 'nor one whose login has a socket and no service behind it' 1 "$(grep -A 1 '^ssh.service does not start: ' <<< "$out" | grep -cx '1 again')"
check 'nor one that woke up after a crash' 1 "$(grep -A 1 '^this Linux woke up after a crash' <<< "$out" | grep -cx '1 again')"
check 'the one that is here does' '0 ok same' "$(tail -n 2 <<< "$out" | xargs)"
# shellcheck disable=SC2016 # it runs over there
out=$(on 'mv /usr/lib/raise/came-up good; grub-editenv - set raise_state=again; grub-editenv - unset raise_good
  mkdir broken; printf "#!/bin/sh\\necho planted >&2; exit 1\\n" > broken/systemctl; chmod 755 broken/systemctl
  PATH=$PWD/broken:$PATH bash /usr/lib/raise/came-up.sh look; echo "$? $(grub-editenv - list | sed -n s/^raise_state=//p)"
  rm -r broken; mv good /usr/lib/raise/came-up; bash /usr/lib/raise/came-up.sh look; echo "$? $(grub-editenv - list | sed -n s/^raise_state=//p)"')
check 'one where systemd does not answer is not called good' '1 again 0 ok' "$(grep -x '[01] .*' <<< "$out" | xargs)"
# The installer changes the words while a start is being called a good one: the sum of its words is asked for in between.
# shellcheck disable=SC2016 # it runs over there
out=$(on 'mkdir between; cp /usr/lib/raise/line now; sed "s/crashkernel=/crashkernel=1/" now > next
  printf "#!/bin/sh\\ncp /root/next /usr/lib/raise/line\\nexec /usr/bin/sha256sum\\n" > between/sha256sum; chmod 755 between/sha256sum
  grub-editenv - unset raise_good; PATH=$PWD/between:$PATH bash /usr/lib/raise/came-up.sh done > /dev/null
  [ "$(grub-editenv - list | sed -n s/^raise_good=//p)" = "$(sha256sum < now | cut -c1-12)" ] && echo runs; cmp now /usr/lib/raise/came-up && echo runs
  cp now /usr/lib/raise/line; cp now /usr/lib/raise/came-up; grub-editenv - set "raise_good=$(sha256sum < now | cut -c1-12)"; rm -r between now next')
check 'what is called good is what this Linux runs with, also when the next words are written meanwhile' 'runs runs' "$(xargs <<< "$out")"
# shellcheck disable=SC2016 # it runs over there
check 'and no start is called a good one while the installer is at work, or a removal' '0 yes 1 1' "$(on 'mkdir -p /run/raise; flock /run/raise/install.lock sleep 8 & sleep 1; from=$(date +%s)
  bash /usr/lib/raise/came-up.sh done > /dev/null; echo $?; [ $(($(date +%s) - from)) -ge 5 ] && echo yes; wait
  flock -o /run/raise/install.lock sleep 90 & lock=$!; sleep 1
  bash tree/raise/install/install.sh '"$sizes"' > one & bash tree/raise/install/remove.sh > two; wait $!
  grep -c "^Another call of the installer runs" one; grep -c "^The installer runs, or another removal" two; kill $lock; rm one two' | xargs)"
check 'a service that every start but a second one needs still runs' active "$(on 'systemctl is-active planted-needed')"
out=$(on 'cd /run; cp -r /usr/lib/raise empty; : > empty/line; sed -i s#^lib=.*#lib=/run/empty# empty/came-up.sh; bash empty/came-up.sh check; echo "ended with $?"; rm -r empty')
check 'without any words for the kernel nothing is as it has to be' '1 1' \
  "$(grep -c '^NOT PROTECTED: .*/line has no words' <<< "$out") $(grep -cx 'ended with 1' <<< "$out")"
check 'a second Linux waits for a crash, and nobody had to say so' '0 1' "$(armed)"
# shellcheck disable=SC2016 # it runs over there
check 'raise status says so' "0 protected against a crash of this server's Linux: yes" "$(on 'raise status > said; echo $? $(head -1 said)')"
on 'cat said'
check 'no service failed' 0 "$(on 'systemctl --failed --no-legend' | wc -l)"
# systemd leaves out one part of a circle, and not always the same one. So the circle counts, not what was left out.
check 'no unit waits for itself in a circle' '0 1' \
  "$(on 'sudo journalctl -b -o cat | grep -c "ordering cycle"; sudo journalctl -b -o cat | grep -c "Finished raise-keep"' | xargs)"
# The generator with the line of a second Linux, and with that of this one.
# shellcheck disable=SC2016 # it runs over there
check 'only the second Linux waits for any card, and not for long, has a watchdog for its restart and copies what is known of the crash, and only a usual one says that it came up' '1 0 0 0 1 2 0' "$(on 'cd /run; mkdir gen-second gen-now; sed "s/$/ raise.boot=x/" /proc/cmdline > second.line
  unshare -m sh -c "mount --bind second.line /proc/cmdline; /usr/lib/systemd/system-generators/raise /run/gen-second"; /usr/lib/systemd/system-generators/raise /run/gen-now
  for made in gen-second gen-now; do grep -hc -- "--any .*--timeout=15" $made/systemd-networkd-wait-online.service.d/raise.conf 2> /dev/null || echo 0; done
  ls gen-now/systemd-networkd-wait-online.service.d 2> /dev/null | wc -l; for made in gen-second gen-now; do find $made -name raise-came-up.service -path "*wants*" | wc -l; done
  for made in gen-second gen-now; do find $made -path "*wants*" \( -name raise-watchdog.service -o -name raise-remember.service \) | wc -l; done; rm -r gen-second gen-now second.line' | xargs)"
# In a second Linux raise grow makes the place for the next one. Until then nothing can be loaded, and after that it is a
# server like any other. A program stands here for raise and finds a reason each time, and one for the part that loads.
# shellcheck disable=SC2016 # it runs over there
minute() { # minute <command>: the look of each minute in a second Linux after that command: how it ends, its reasons, its loads
  on 'mkdir look; sed "s#^lib=[^ ]*#lib=$PWD/look#" /usr/lib/raise/arm.sh > look/timer; sed "s/$/ raise.boot=x/" /proc/cmdline > look/line; echo 0 > look/none
    printf "#!/bin/sh\\necho NOT PROTECTED: planted\\nexit 1\\n" > look/raise; chmod 755 look/raise; echo "echo now >> $PWD/look/loads" > look/arm.sh; : > look/loads
    unshare -m sh -c "cd look; mount --bind line /proc/cmdline; mount -t tmpfs none /run/raise; '"$1"'; bash timer watch" > said; echo $?
    grep -cx "NOT PROTECTED: planted" said; wc -l < look/loads; rm -r look said' | xargs
}
none='mount --bind none /sys/kernel/kexec_crash_size' growing=': > /run/raise/growing'
check 'in a second Linux without a place for the next one the minute timer says why, loads nothing, and its service does not fail' '0 1 0' "$(minute "$none")"
check 'nor does it load one while raise grow is at work, although the place is there already' '0 1 0' "$(minute "$growing")"
check 'when that is done and nothing is loaded it loads one, and fails like that of a usual start' '1 1 1' "$(minute :)"
# shellcheck disable=SC2016 # it runs over there
says() { # says <command> <reason>: how often raise itself says that there
  on 'mkdir look; sed "s/$/ raise.boot=x/" /proc/cmdline > look/line; echo 0 > look/none
    unshare -m sh -c "cd look; mount --bind line /proc/cmdline; mount -t tmpfs none /run/raise; '"$1"'; /usr/lib/raise/raise loaded" > said; echo $?; rm -r look
    grep -c "^NOT PROTECTED: '"$2"'" said; rm said' | xargs
}
check 'raise says there that none waits behind it, or that the work is not done' '1 1 1 1' \
  "$(says "$none" 'this Linux is the second one, awake since a crash, and none waits behind it') $(says "$growing" 'this Linux has not got all of ')"
# shellcheck disable=SC2016 # it runs over there
out=$(on 'sed "s/$/ raise.boot=x/" /proc/cmdline > second.line; second() { unshare -m sh -c "mount --bind second.line /proc/cmdline; exec \"\$@\"" - "$@"; echo "$?"; }
  second bash tree/raise/install/install.sh '"$sizes"'; second bash /usr/lib/raise/start.sh; rm second.line')
check 'and nobody installs there, or starts from it' '2 1 1' "$(grep -c '^This Linux woke up after a crash. Restart the server first.' <<< "$out") $(grep -x '[0-9]*' <<< "$out" | xargs)"
check "virtax's storage server has its folder there" 'VIRTAX_KEEP_STORAGE=/keep/storage VIRTAX_STORAGE_TAKES_OVER=1 .' "$(words storage)"
check 'and so has its worker, which hands them on to each monitor' \
  'VIRTAX_KEEP_MACHINES=/keep/machines VIRTAX_PROTECTED=/run/raise/server.json VIRTAX_RAISED_ENDED=/var/lib/virtax/raised/last.json VIRTAX_RAISED_MACHINES=/keep/worker .' "$(words worker)"
check 'nobody but root gets into them' '700 700 700' "$(on 'stat -c %a /keep/storage /keep/machines /keep/worker' | xargs)"
check 'virtax runs' yes "$(alive)"
# The control is a copy of the same file outside.
closed() {
  # shellcheck disable=SC2016 # it runs over there
  on 'cd /; as() { setpriv --reuid=daemon --regid=daemon --clear-groups "$@" 2> /dev/null; }
    install -m 0644 /keep/mark /var/tmp/mark; as ls /keep; echo "$?"; as cat /keep/mark; echo "$?"; as cat /var/tmp/mark; stat -c %a /keep' | xargs
}
listed() { # waits until the list of the network is there and nothing is missing in it
  # shellcheck disable=SC2016 # it runs over there
  on 'for _ in $(seq 60); do out=$(/usr/lib/raise/raise-net status /keep/raise/net.json 2>&1) && break; sleep 0.5; done
    [ -z "$out" ] || echo "$out"; echo "$(systemctl is-active raise-net) $(stat -c "%U %a" /keep/raise/net.json) $(sha256sum < /proc/$(systemctl show -p MainPID --value raise-net)/exe)"'
}
check 'the list of the network is kept' "active root 600 $(sha256sum < "$program")" "$(listed)"
on 'echo here | sudo tee /keep/mark > /dev/null; chmod 644 /keep/mark'
check 'a user without rights sees nothing of it, and reads the same file elsewhere' '2 1 here 700' "$(closed)"
one=$(image)
on 'rm /usr/lib/raise/second-*.img; bash /usr/lib/raise/arm.sh now' > /dev/null
check 'an image that is made by hand later is the same as that of the start' "$one 0 1" "$(image) $(armed)"
two=$(state)
out=$(install "$sizes"); rc=$?
echo "$out"
check 'a call after the restart' 0 $rc
check 'it says that all is in force' 1 "$(grep -c 'in force' <<< "$out")"
check 'and changes nothing' "$two" "$(state)"
on 'mv /usr/lib/raise/raise away'
out=$(install "$sizes"); rc=$?
on 'mv away /usr/lib/raise/raise'
check 'without the programs its last word is that nothing is loaded' '1 1' \
  "$rc $(tail -n 1 <<< "$out" | grep -c '^NOT PROTECTED: no second Linux is loaded, .*(--programs)$')"
check 'the kept disk is untouched' here "$(on 'cat /keep/mark')"
out=$(install "--region 1 --keep 2"); rc=$?
check 'other sizes are refused' '1 1' "$rc $(grep -c 'Other sizes need a removal first' <<< "$out")"
check 'and nothing is changed' "$two" "$(state)"

check 'the kernel keeps no memory for a change of kernels' 'CmaFree: 0 kB' "$(on 'grep ^CmaFree /proc/meminfo' | xargs)"

echo '== more machines than the second Linux has memory for'
in_menu() { # in_menu <MiB>: whether the boot menu asks for so much, in one piece or in two
  local words
  words=$(areas SECOND_WORDS | tr -d "'")
  [ $(($(grep -oE '[0-9]+M' <<< "$words" | tr -d M | paste -sd+))) = "$1" ] && on "sed -n '/raise_now}\" = 1 /,/^fi/p' /boot/grub/grub.cfg | grep -c 'set raise=.* $words '"
}
check 'these machines are few enough' '. 0' "$(on 'bash /usr/lib/raise/size.sh check'). $?"
# The worker takes away what is kept of machines that it does not know.
on 'systemctl stop virtax-worker; mkdir /keep/machines/many-{1..20} /keep/machines/.none; touch /keep/machines/.none/order'
check 'folders of machines that ended do not count' '. 0' "$(on 'bash /usr/lib/raise/size.sh check'). $?"
on 'touch /keep/machines/many-{1..20}/order'
out=$(on 'bash /usr/lib/raise/size.sh check'); rc=$?
echo "$out"
check 'with twenty more the reason is said, with the sum' '1 1' \
  "$rc $(grep -c "^NOT PROTECTED: the second Linux has $second MiB, and with 2[0-9] machines it needs [0-9]* MiB: 576 for" <<< "$out")"
check 'a small one is better than none, so it is loaded all the same, and raise status says what that means' '0 1 1 1' \
  "$(on 'raise arm > /dev/null; echo $?; cat /sys/kernel/kexec_crash_loaded; raise status > said; echo $?; grep -c "^NOT PROTECTED: .*some of these machines may end because it runs out of memory$" said' | xargs)"
on 'rm -r /keep/machines/many-{1..20} /keep/machines/.none; systemctl start virtax-worker'
more=$(bash raise/install/size.sh 1 1 24 4)
more=${more%% *}
out=$(install "$sizes --machines 24"); rc=$?
check 'the installer gives it more, after a restart' "0 1 $more 1" \
  "$rc $(grep -c "^Restart this server now: .* $more MiB" <<< "$out") $(areas SECOND_MIB) $(in_menu "$more")"
install "$sizes" > /dev/null
check 'and less only when told so' "$more 1" "$(areas SECOND_MIB) $(in_menu "$more")"
out=$(install "$sizes --second $second"); rc=$?
check 'as here' "0 0 $second 1" "$rc $(grep -c 'Restart this server' <<< "$out") $(areas SECOND_MIB) $(in_menu "$second")"
two=$(state)
out=$(install "$sizes --second 5888"); rc=$?
check 'more than this server has beside the kept areas is refused' '1 1' "$rc $(grep -c '^FAIL  memory  *wants 2 GiB .* 5888 MiB .* has 7 GiB' <<< "$out")"
check 'and nothing is changed' "$two" "$(state)"

echo '== a start with another size that does not come up'
out=$(install "$sizes --machines 24"); rc=$?
check 'it is a try again' '0 try 1' "$rc $(tried) $(grep -c 'the start after it is with the words from before' <<< "$out")"
from=$(bash "$server" console "$n" --size)
check 'planted: a line with which Linux ends in a panic' 1 "$(plant 'init=/bin/false panic=10')"
restart
check 'Linux has begun with it' 1 "$(begun 'init=/bin/false')"
check 'the start after it has the words from before, and all that was kept' "1 /keep ext4 $id here" \
  "$(on "grep -c 'crashkernel=${second}M panic=10' /proc/cmdline; findmnt -no TARGET,FSTYPE,UUID /keep; cat /keep/mark" | xargs)"
check 'virtax runs, and no service failed' 'yes 0' "$(alive) $(on 'systemctl --failed --no-legend' | wc -l)"
armed > /dev/null
check 'raise status names both' '1 1' \
  "$(on 'raise status > said; grep -c "^NOT PROTECTED: .*'"$more"' MiB" said; grep -c "^note: this start does not have the words of the last installation" said' | xargs)"
out=$(install "$sizes"); rc=$?
check 'a further installation says so and tries once more' '0 1 try' "$rc $(grep -c 'did not come up' <<< "$out") $(tried)"
# Before this start is called a good one, somebody installs newer programs.
on 'mkdir -p /etc/systemd/system/raise-came-up.service.d
  printf "[Service]\\nExecStartPre=/bin/sh -c \"until [ -e /run/planted ]; do sleep 0.5; done\"\\n" > /etc/systemd/system/raise-came-up.service.d/planted.conf; sync'
restart
on "echo >> /usr/lib/raise/raise-first
  setsid sh -c 'bash tree/raise/install/install.sh $sizes --programs tree/programs; echo ended with \$?' > installs 2>&1 < /dev/null &
  for _ in \$(seq 100); do ! grep -q '^The kept areas are in force' installs || break; sleep 1; done; sleep 5; touch /run/planted"
for _ in $(seq 60); do [ "$(tried)" != ok ] || break; sleep 1; done
check 'planted: the start is looked at only after a call of the installer has begun, which does not hold that up' '1 ok' \
  "$(on 'grep -c "^The kept areas are in force" installs') $(tried)"
# shellcheck disable=SC2016 # it runs over there
on 'rm -r /etc/systemd/system/raise-came-up.service.d; systemctl daemon-reload
  for _ in $(seq 300); do ! grep -q "^ended with" installs || break; sleep 1; done; cat installs'
check 'and it comes to its end' 1 "$(on 'grep -c "^ended with 0" installs')"
check 'this one comes up, and a second Linux waits' '0 1' "$(armed)"
check 'from now on it is the good one' 'ok yes' "$(tried) $(placed "$more")"
install "$sizes --second $second" > /dev/null
restart
check 'less is a try too, and comes up' '0 1 ok yes' "$(armed) $(tried) $(placed "$second")"
two=$(state)

echo '== a kernel from the other menu'
on 'grub-reboot "1>0"'
restart
on 'grub-editenv - unset next_entry'
check 'it has the words too' 1 "$(on "grep -c 'crashkernel=${second}M panic=10' /proc/cmdline")"

echo '== a newer program for the network'
# The same one with a byte behind its end, which changes nothing in what it does.
# shellcheck disable=SC2016 # it runs over there
on 'cd tree/programs; echo >> raise-net; sed -i "s/^.*  raise-net$/$(sha256sum < raise-net | cut -c1-64)  raise-net/" release'
newer=$(on 'sha256sum < tree/programs/raise-net')
check 'it is another file' yes "$([ "$newer" != "$(sha256sum < "$program")" ] && echo yes)"
out=$(install "$sizes --programs tree/programs"); rc=$?
check 'it is the one that runs after an installation' "0 active root 600 $newer" "$rc $(listed)"
check 'and the one in the second Linux' '0 1 yes' "$(armed) $([ "$(image)" != "$one" ] && echo yes)"

echo '== a second Linux that no longer fits'
watched() { # watched <what>: how the service of the timer ends then, and what it says
  # shellcheck disable=SC2016 # it runs over there
  on 'from=$(date +%s.%6N); systemctl start raise-watch.service > /dev/null 2>&1; echo "$? $(raise loaded > /dev/null; echo $?)" \
    "$(journalctl -b -o cat -u raise-watch.service --since "@$from" | grep -c "^NOT PROTECTED")"'
}
reasons() { # the same, with the lines themselves in place of their number
  # shellcheck disable=SC2016 # it runs over there
  on 'from=$(date +%s.%6N); systemctl start raise-watch.service > /dev/null 2>&1; echo "$? $(raise loaded > /dev/null; echo $?)"
    journalctl -b -o cat -u raise-watch.service --since "@$from" | grep "^NOT PROTECTED"'
}
check 'the service of the timer ends well, and says nothing' '0 0 0' "$(watched)"
lacks() { on 'python3 -I -c "import json; print(len(json.load(open(\"/run/raise/server.json\"))[\"lacks\"]))"'; }
check 'KVM that is loaded anew has forgotten what the module was told' '1 1' \
  "$(on 'modprobe -r kvm_amd; modprobe kvm_amd; raise loaded | grep -c "^NOT PROTECTED: after a crash no machine could go on"') $(lacks)"
check 'it is told again, and the file for the worker says so' '0 0 0 0' "$(watched) $(lacks)"
# shellcheck disable=SC2016 # it runs over there
on 'systemctl stop raise-watch.timer; kexec -p -s --reuse-cmdline "--initrd=/boot/initrd.img-$(uname -r)" "/boot/vmlinuz-$(uname -r)"'
strange='the kernel holds a second Linux that raise has not loaded, and it stays until a person says: kexec -p -u'
stays() { # stays <command>: how it ends, whether it says that, and whether the kernel holds one after it
  on "$1 > said; echo \$?; grep -cxF 'NOT PROTECTED: $strange' said; cat /sys/kernel/kexec_crash_loaded" | xargs
}
check 'one that somebody else has loaded over ours is not taken out as ours' '1 1 1' "$(stays 'raise disarm')"
check 'and not to load ours' '1 1 1' "$(stays 'raise arm')"
check 'by the service of the timer neither' '1 1 1' "$(stays 'systemctl start raise-watch.service; raise loaded')"
units() { on 'systemctl show --property Id,ActiveState,InvocationID raise-watch.timer raise-arm.service raise-net.service' | xargs; }
for timer in stop start; do
  on "systemctl $timer raise-watch.timer"
  before=$(units) files=$(state)
  out=$(remove); rc=$?
  check "the removal refuses then, with the timer after systemctl $timer" "1 The second Linux that is loaded stays loaded: $strange. Nothing was changed." "$rc $(tail -n 1 <<< "$out")"
  check '  and all is as before' "$before $files" "$(units) $(state)"
done
on 'python3 -I -c "import fcntl, time; lock = open(\"/var/lib/dpkg/lock-frontend\", \"w\"); fcntl.lockf(lock, fcntl.LOCK_EX); time.sleep(130)" > /dev/null 2>&1 &'
out=$(remove); rc=$?
check 'and so it is while packages are changed' "1 1 $before $files" "$rc $(grep -c 'changes this server.s packages' <<< "$out") $(units) $(state)"
on 'kexec -p -u'
check 'what the reason names takes it out, and then one of ours is loaded' '0 0 0' "$(watched)"
on 'raise disarm > said'
check 'one that a person takes out is back, and the person is told so' '1 0 0 0' "$(on 'grep -c "systemctl stop raise-watch.timer" said') $(watched)"
making() { # making <first command>: one is made while the list of the network is not there. What raise says, and its end
  # shellcheck disable=SC2016 # it runs over there
  on 'systemctl stop raise-watch.timer raise-net; mv /keep/raise/net.json list; raise disarm > /dev/null; '"$1"'
    systemd-run --quiet --unit by-hand bash /usr/lib/raise/arm.sh now
    for _ in $(seq 100); do ! grep -q "network yet" /run/raise/making || break; sleep 0.1; done
    raise loaded | grep -v "raise-net\|net.json" | sed "s/ [0-9]* s / some /"; cat /sys/kernel/kexec_crash_loaded
    mv list /keep/raise/net.json; systemctl start raise-net
    for _ in $(seq 300); do systemctl -q is-active by-hand || break; sleep 0.2; done
    systemctl start raise-watch.timer; raise loaded > /dev/null; echo $?'
}
how='for some now: virtax has not made all of its network yet'
check 'after a start the image from before is loaded at once, and called protected only when it still fits' \
  "NOT PROTECTED: the second Linux that is loaded is of an earlier time, and whether it still fits this server is being looked at $how 1 0" "$(making : | xargs)"
check 'without one it says that the second Linux is being made ready' \
  "NOT PROTECTED: no second Linux is loaded yet. One is being made ready $how 0 0" "$(making 'rm /usr/lib/raise/second-*.img' | xargs)"
# shellcheck disable=SC2016 # it runs over there
on 'echo $(($(cat /sys/module/kvm/parameters/halt_poll_ns) + 1)) > /sys/module/kvm/parameters/halt_poll_ns'
check 'another setting of KVM' 1 "$(on 'raise loaded | grep -c "^NOT PROTECTED: .*kvm.halt_poll_ns"')"
check 'is in the next one' '0 0 0' "$(watched)"
# The first program of the second Linux goes on only when each card of its list is there. The image is the same without this one.
on 'echo 1 > /sys/bus/pci/devices/0000:00:1f.2/remove'
check 'a card that is gone' 1 "$(on 'raise loaded | grep -c "^NOT PROTECTED: card 0000:00:1f.2 (.*) was there when the second Linux was loaded"')"
listed_card() { on 'jq "[.cards[] | select(startswith(\"0000:00:1f.2 \"))] | length" /run/raise/load.json'; }
check 'is not in the next list' '0 0 0 0' "$(watched) $(listed_card)"
on 'echo 1 > /sys/bus/pci/rescan'
check 'and when it is back it is in it again' '0 0 0 1' "$(watched) $(listed_card)"
on 'mkdir away; mount --bind away /usr/share/virtax'
check 'a system on a drive that would not come back' 1 "$(on 'raise loaded | grep -c "^NOT PROTECTED: raise-next: .*/usr/share/virtax"')"
on 'umount /usr/share/virtax; rmdir away'
on 'systemctl restart virtax-worker'
check 'a worker that is restarted changes nothing' 'yes 0 1' "$(alive) $(armed)"
# To its end, because a call beside it would only wait for the one that runs.
# shellcheck disable=SC2016 # it runs over there
on 'raise disarm > /dev/null
  for _ in $(seq 150); do [ "$(cat /sys/kernel/kexec_crash_loaded) $(systemctl is-active raise-watch.service)" != "1 inactive" ] || break; sleep 1; done'
check 'the timer does it by itself' '0 1' "$(armed)"
# The timer's first look is due ten seconds after a start, and raise-arm.service can still be at work then.
# shellcheck disable=SC2016 # it runs over there
check 'a look that is due while one is loaded begins after that, and loads none itself' '0 yes 1 0' "$(on '
  at() { systemctl show --property "$2" --value "$1"; }
  loads() { journalctl -b -o cat -u "$1" --since "@$from" | grep -c "^loaded: Linux"; }
  systemctl stop raise-watch.timer raise-arm.service; raise disarm > /dev/null; from=$(date +%s.%6N)
  systemctl start --no-block raise-arm.service; systemctl start raise-watch.service; code=$?; journalctl --sync
  first=no; [ "$(at raise-arm.service ExecMainExitTimestampMonotonic)" -gt "$(at raise-watch.service ExecMainStartTimestampMonotonic)" ] || first=yes
  systemctl start raise-watch.timer; echo "$code $first $(loads raise-arm.service) $(loads raise-watch.service)"')"
on 'printf "[Service]\nExecStart=/bin/true\n" > /etc/systemd/system/raise-arm.service; systemctl daemon-reload; raise disarm > /dev/null'
check 'beside a unit of a person that takes its place it only looks' '1 1 1' "$(watched)"
on 'rm /etc/systemd/system/raise-arm.service; systemctl daemon-reload'
check 'and without that one it loads again' '0 0 0' "$(watched)"
on 'systemctl stop raise-watch.timer; mv /usr/lib/raise/raise-first first; sysctl -q kernel.panic_on_oops=0'
# The program that is gone is named, and that no image can be made without it. A number here would hide a wrong reason.
these="1 1
NOT PROTECTED: kernel.panic_on_oops is off: after an error in the kernel only one program ends, and this Linux runs on
NOT PROTECTED: /usr/lib/raise/raise-first: No such file or directory (os error 2)
NOT PROTECTED: the second Linux' image cannot be made: install: cannot stat '/usr/lib/raise/raise-first': No such file or directory"
check 'what does not go away stays the reason, and so does what is missing' "$these" "$(reasons)"
check 'it is said once' '1 1 0' "$(watched)"
on 'touch -d "61 minutes ago" /run/raise/told'
check 'and after an hour once more' "$these" "$(reasons)"
on 'mv first /usr/lib/raise/raise-first; sysctl -q kernel.panic_on_oops=1; rm /run/raise/tried; systemctl start raise-watch.timer'
check 'until it is right again' '0 0 0' "$(watched)"
on 'systemctl stop raise-watch.timer; : > /run/raise/unready/state'
check 'a reason that was never written to its end is one' '1 1 1' "$(on 'raise loaded > said; echo $?; grep -c "^NOT PROTECTED: /run/raise/unready/state is empty" said' | xargs) $(lacks)"
on 'rm /run/raise/unready/state; modprobe -r kvm_amd; modprobe kvm_amd; echo "it is all right" > /run/raise/unready/image; : > /run/raise/unready/state'
check 'and what the module says counts beside it' 1 "$(on 'raise loaded | grep -c "^NOT PROTECTED: after a crash no machine could go on"')"
# What was loaded is for the KVM that was there before.
on 'rm /run/raise/unready/*; bash /usr/lib/raise/arm.sh state; raise arm > /dev/null'
check 'without them all is well' 0 "$(on 'raise loaded > said; echo $?')"
# shellcheck disable=SC2016 # it runs over there
on 'cp /usr/lib/raise/raise-next next; printf "#!/bin/sh\n[ \"\$1\" != unprotected ] || exit 1\nexec %s \"\$@\"\n" "$PWD/next" > other; chmod 755 other; mount --bind other /usr/lib/raise/raise-next
  sed "s/^.*  raise-next$/$(sha256sum < other | cut -c1-64)  raise-next/" /usr/lib/raise/release > listed; mount --bind listed /usr/lib/raise/release'
# shellcheck disable=SC2016 # it runs over there
check 'when the monitors cannot be asked the first line is no plain yes, and the server is protected as before' \
  "0 protected against a crash of this server's Linux: yes, but whether each machine is protected is not known 0" \
  "$(on 'raise status > said; echo $? $(head -1 said); raise loaded > said; echo $?' | xargs -d '\n')"
on 'umount /usr/lib/raise/release'
# shellcheck disable=SC2016 # it runs over there
check 'without its sum in the list that program is one of another build' '1 1' \
  "$(on 'raise loaded > said; echo $?; grep -c "^NOT PROTECTED: /usr/lib/raise/raise-next on the drive is of another build" said' | xargs)"
on 'umount /usr/lib/raise/raise-next; rm other next listed'
# Its clock is 1000 seconds ahead there, and nothing else is.
check 'when nobody has looked for long, that is one too' '1 1' \
  "$(on 'unshare --time --boottime 1000 --fork raise loaded > said; echo $?; grep -c "^NOT PROTECTED: nobody looks any more whether a second Linux waits, not for 1[0-9] minutes: " said' | xargs)"
# As if systemd had ended every look since the first second.
# shellcheck disable=SC2016 # it runs over there
check 'when no look comes to its end, that is one, and the next that does takes it back' '1 1 0 no' \
  "$(on 'echo 1000 > /run/raise/looking; unshare --time --boottime 1000 --fork raise loaded > said; echo $?; grep -c "^NOT PROTECTED: no look of raise-watch has come to its end for [0-9]* minutes" said
    raise watch > /dev/null; raise loaded > /dev/null; echo $?; [ -e /run/raise/looking ] && echo yes || echo no' | xargs)"
on 'printf "sleep 100\\n" > slow; mount --bind slow /usr/lib/raise/kept.sh'
# shellcheck disable=SC2016 # it runs over there
check 'a check that hangs is named, and holds up nobody for long' '1 1 yes' \
  "$(on 'from=$(date +%s); raise loaded > said; echo $?; grep -cx "NOT PROTECTED: /usr/lib/raise/kept.sh check failed: no answer in 20 s" said; [ $(($(date +%s) - from)) -lt 40 ] && echo yes' | xargs)"
on 'umount /usr/lib/raise/kept.sh; rm slow'
# As when arm.sh is ended between its new image and the load: loaded is another one than what the file has.
# shellcheck disable=SC2016 # it runs over there
out=$(on 'cd /usr/lib/raise; image=second-$(uname -r).img; cp -p "$image" right; head -c 4096 /dev/zero >> "$image"; raise arm > /dev/null; mv right "$image"; : > /run/raise/early
  has() { python3 -I -c "import json; print(json.load(open(\"/run/raise/load.json\"))[\"initramfs\"][\"bytes\"])"; }
  before=$(has); rm /run/raise/early; raise loaded > said; echo $?; grep -c "^NOT PROTECTED: the second Linux was loaded from another image than .*/$image$" said
  : > /run/raise/early; bash arm.sh now > /dev/null; echo $((before - $(has))); raise loaded > /dev/null; echo $?; rm said')
check 'an image that was made and never loaded is named, and then it is loaded' '1 1 4096 0' "$(xargs <<< "$out")"
# shellcheck disable=SC2016 # it runs over there
out=$(on 'mkdir broken; printf "#!/bin/sh\\n[ \"\${1#s/@KEEP}\" != \"\$1\" ] || exec %s \"\$@\"\\nexit 1\\n" "$(command -v sed)" > broken/sed; chmod 755 broken/sed
  sums() { sha256sum /usr/lib/raise/units/*; }; before=$(sums); PATH=$PWD/broken:$PATH bash tree/raise/install/install.sh '"$sizes"'; echo "ended with $?"; [ "$before" = "$(sums)" ] && echo same; rm -r broken')
check 'a unit that could not be made is not installed as an empty one' '1 ended with 1 same' \
  "$(grep -c '^keep.mount could not be made' <<< "$out") $(tail -n 2 <<< "$out" | xargs)"
# shellcheck disable=SC2016 # it runs over there
out=$(on 'mkdir broken; printf "#!/bin/sh\n[ \"\${1#s/@KEEP}\" != \"\$1\" ] || exec %s \"\$@\"\necho \"[Unit]\"\nexit 1\n" "$(command -v sed)" > broken/sed; chmod 755 broken/sed
  sums() { sha256sum /usr/lib/raise/units/*; }; before=$(sums); PATH=$PWD/broken:$PATH bash tree/raise/install/install.sh '"$sizes"' > /dev/null; echo "ended with $?"; [ "$before" = "$(sums)" ] && echo same; rm -r broken')
check 'nor one of which only the beginning was made' 'ended with 1 same' "$(xargs <<< "$out")"
out=$(on 'mv /usr/lib/raise/units/raise-watch.timer timer; systemctl daemon-reload; raise loaded > said; echo $?; grep -c "^NOT PROTECTED: /usr/lib/raise/units/raise-watch.timer is not there: call install.sh once more" said
  mv timer /usr/lib/raise/units/raise-watch.timer; systemctl daemon-reload; raise loaded > /dev/null; echo $?')
check 'without the timer nothing would look any more, and that is a reason' '1 1 0' "$(xargs <<< "$out")"
# The clock is 1000 seconds ahead for the second look, as above.
# shellcheck disable=SC2016 # it runs over there
out=$(on 'at=/usr/lib/systemd/system-generators/raise; mv $at hangs; raise loaded > said; echo $?; grep -c "^NOT PROTECTED: $at is not there, or is no program: call install.sh once more" said
  systemctl daemon-reload; ls /run/systemd/generator | grep -c raise; unshare --time --boottime 1000 --fork raise loaded | grep -c "^NOT PROTECTED: nobody looks any more whether a second Linux waits, not for "
  mv hangs $at; systemctl daemon-reload; raise loaded > /dev/null; echo $?')
check 'without what hangs our units in systemd forgets them at its next look, and both are reasons' '1 1 0 1 0' "$(xargs <<< "$out")"
on 'printf "sleep 100\\n" > slow; mount --bind slow /usr/lib/raise/role.sh'
# shellcheck disable=SC2016 # it runs over there
check 'when nothing says what this server keeps, that is a reason, and holds up nobody for long' '1 1 yes' \
  "$(on 'from=$(date +%s); raise loaded > said; echo $?; grep -cx "NOT PROTECTED: /usr/lib/raise/role.sh failed: no answer in 20 s" said; [ $(($(date +%s) - from)) -lt 60 ] && echo yes' | xargs)"
on 'umount /usr/lib/raise/role.sh; rm slow'
# shellcheck disable=SC2016 # it runs over there
out=$(on 'note() { grub-editenv - list | grep ^raise_ | sort | xargs; }; before=$(note); grub-editenv - unset raise_state raise_good; bash tree/raise/install/install.sh '"$sizes"' > /dev/null; echo $?; [ -n "$before" ] && [ "$(note)" = "$before" ] && echo same')
check 'when GRUB has lost its note of the start that runs, a further installation writes it again' '0 same' "$(xargs <<< "$out")"
on 'systemctl start raise-watch.timer'
echo "journal: $(on 'journalctl -b -o cat -u raise-watch.service -u raise-watch.timer | wc -l; cut -d. -f1 /proc/uptime' | xargs) lines and seconds since the start"

echo '== services that lost our files'
on 'rm /usr/lib/raise/units/virtax-storage.conf; systemctl daemon-reload; systemctl restart virtax-storage'
check 'virtax runs without them, as if we were not there' '. yes' "$(words storage) $(alive)"
out=$(on 'bash /usr/lib/raise/kept.sh check'); rc=$?
check 'and the one without its folder is named' '1 1' "$rc $(grep -c '^NOT PROTECTED: virtax-storage.service was started without /keep' <<< "$out")"
check 'and so is the file, and nothing else' '1 2' "$(grep -c '^NOT PROTECTED: .*/virtax-storage.conf is not there' <<< "$out") $(wc -l <<< "$out")"
out=$(install "$sizes"); rc=$?
check 'a further installation says so too' '1 1' "$rc $(grep -c '^NOT PROTECTED: virtax-storage.service' <<< "$out")"
check 'and puts the file back' "$(sha256sum < virtax/worker/storage/systemd/keep.conf)" \
  "$(on 'sha256sum < /run/systemd/generator/virtax-storage.service.d/keep.conf')"
# Another image than the one that is loaded, so that arm.sh has to load it, and cannot.
on 'echo more | tee -a /usr/lib/raise/second-*.img > /dev/null'
out=$(on 'bash /usr/lib/raise/arm.sh now'); rc=$?
check 'nothing is loaded while it is so' '1 1' "$rc $(grep -c '^NOT PROTECTED: virtax-storage.service' <<< "$out")"
on 'systemctl restart virtax-storage'
check 'after a restart of it all is as it was' '0 yes' "$(on 'bash /usr/lib/raise/kept.sh check' > /dev/null; echo $?) $(alive)"
check 'and what is loaded is no longer refused because of it' 0 "$(on 'raise loaded' | grep -c virtax-storage)"
on 'bash /usr/lib/raise/arm.sh now' > /dev/null

on 'chmod 755 /keep'
out=$(on 'bash /usr/lib/raise/kept.sh check'); rc=$?
check 'a /keep that others get into is named' '1 1' "$rc $(grep -c '^NOT PROTECTED: others than root get into /keep' <<< "$out")"
on 'chmod 700 /keep'

echo '== a start that left /boot without its drive'
# Planted. It was seen once: the name of that drive was gone for a moment, and systemd ended its check and did not mount it.
left() { on 'systemctl stop raise-watch.timer; umount -R /boot; ls /boot | wc -l'; }
check 'planted: nothing is in /boot' 0 "$(left)"
check 'that this start came up can be written down all the same' '0 ok' \
  "$(on 'bash /usr/lib/raise/came-up.sh done' > /dev/null; echo $?) $(tried)"
left > /dev/null
on 'raise disarm; bash /usr/lib/raise/arm.sh now' > /dev/null
check 'and a second Linux is loaded, whose kernel comes from there' '0 1' "$(armed)"
# And so it was after 3 of some 60 starts behind a crash: udev does not know the name of that drive any more, while the drive
# has it. Planted by another name that udev sees, and the right one that it does not see.
away() {
  # shellcheck disable=SC2016 # it runs over there
  on 'drive=$(findmnt -n -o SOURCE /boot); label=$(e2label "$drive"); umount -R /boot
    deaf() { systemctl stop systemd-udevd.service systemd-udevd-control.socket systemd-udevd-kernel.socket 2> /dev/null; }
    deaf; e2label "$drive" AWAY; systemctl start systemd-udevd.service; udevadm trigger --action=change "$drive"; udevadm settle
    deaf; e2label "$drive" "$label"; systemctl start systemd-udevd.service; udevadm settle
    ls "/dev/disk/by-label/$label" 2> /dev/null | wc -l; ls /boot | wc -l' | xargs
}
check 'planted: udev has no name for the drive of /boot' '0 0' "$(away)"
check 'that this start came up can be written down then too' '0 ok' \
  "$(on 'bash /usr/lib/raise/came-up.sh done' > /dev/null; echo $?) $(tried)"
away > /dev/null
on 'raise disarm; bash /usr/lib/raise/arm.sh now' > /dev/null
check 'and a second Linux is loaded from it' '0 1' "$(armed)"
check 'when /boot has its drive nothing is said or done' '0 0' "$(on 'bash /usr/lib/raise/boot.sh > said; echo $?; wc -l < said' | xargs)"
# And this one does not come back.
on 'umount -R /boot; systemctl mask --runtime --quiet boot.mount'
before=$(units) files=$(state)
out=$(remove); rc=$?
check 'nothing is taken back while the boot menu is out of reach' '1 /boot has no drive: systemctl status boot.mount. Nothing was changed.' "$rc $(tail -n 1 <<< "$out")"
check '  and all is as before' "$before $files" "$(units) $(state)"
on 'systemctl unmask --runtime --quiet boot.mount; systemctl start boot.mount'
# Without its line in /etc/fstab systemd does not know that there is such a drive, as on a server that never had one.
on 'umount -R /boot; cp -p /etc/fstab fstab; sed -i "\|[[:space:]]/boot[[:space:]]|d" /etc/fstab; systemctl daemon-reload'
check 'planted: systemd knows no drive of /boot' not-found "$(on 'systemctl show --property LoadState --value boot.mount')"
before=$(units) files=$(state)
out=$(remove); rc=$?
check 'and nothing is taken back then either' '1 /boot is not mounted, and it was before the installation: mount /boot. Nothing was changed.' "$rc $(tail -n 1 <<< "$out")"
check '  and all is as before' "$before $files" "$(units) $(state)"
on 'cp -p fstab /etc/fstab; systemctl daemon-reload; systemctl start boot.mount raise-watch.timer'

echo '== a drive that udev cannot read for a moment'
# So it is after a crash, while the check of that file system still writes. Planted by the switch with which udev leaves out
# this read.
unread() { # unread: how many names the drive of /boot has then, of its label and its UUID, and whether /boot is still there
  # shellcheck disable=SC2016 # it runs over there
  on 'drive=$(findmnt -n -o SOURCE /boot); mkdir -p /run/udev/rules.d
    label=$(e2label "$drive") uuid=$(blkid -s UUID -o value "$drive")
    echo "KERNEL==\"${drive##*/}\", ENV{UDEV_DISABLE_PERSISTENT_STORAGE_BLKID_FLAG}=\"1\"" > /run/udev/rules.d/59-planted.rules
    udevadm control --reload; udevadm trigger --action=change "$drive"; udevadm settle; sleep 1
    rm /run/udev/rules.d/59-planted.rules; udevadm control --reload
    ls "/dev/disk/by-label/$label" "/dev/disk/by-uuid/$uuid" 2> /dev/null | wc -l; findmnt -n /boot | wc -l' | xargs
}
on 'mv /etc/udev/rules.d/61-raise-names.rules /root/'
check 'planted: without our rules its names are gone, and /boot with them' '0 0' "$(unread)"
on 'mv /root/61-raise-names.rules /etc/udev/rules.d/; udevadm control --reload; bash /usr/lib/raise/boot.sh' > /dev/null
check 'with them it keeps both, and /boot stays' '2 1' "$(unread)"

echo '== nobody reads, and an answer that is not whole'
on 'systemctl stop raise-watch.timer'
check 'raise arm comes to its end when the one who read has gone' '0 1 0' \
  "$(on '{ sleep 0.5; raise arm; echo $? > ended; } 2> /dev/null | true
    cat ended /sys/kernel/kexec_crash_loaded; jq ".lacks | length" /run/raise/server.json' | xargs)"
on 'raise disarm > /dev/null; mkdir /keep/raise/wakes.jsonl'
check 'raise status names each reason also when it cannot say the rest' '1 1 1' \
  "$(on 'raise status > said; echo $?; grep -c "^NOT PROTECTED: no second Linux is loaded" said
    grep -c "^NOT PROTECTED: /keep/raise/wakes.jsonl: " said' | xargs)"
check 'and so for programs' '1 false 2' \
  "$(on 'raise status --json > said; echo $?; jq ".protected, (.why | length)" said' | xargs)"
on 'rmdir /keep/raise/wakes.jsonl; bash /usr/lib/raise/arm.sh now > /dev/null; systemctl start raise-watch.timer'

echo '== a comeback that only the drive still knows'
# Planted: no crash was here. The lines are as the first program of the second Linux writes them.
planted='{"boot":"planted","utc":1700000000,"keeps":"machines","asleep":null,"went_on":true,"reasons":[]}'
went='{"boot":"planted","ended":null,"machines":["web"],"refused":{},"network":true}'
on "systemctl stop raise-watch.timer; echo '$planted' > /keep/raise/wakes.jsonl; echo '$went' > /keep/raise/went.json
  systemctl start raise-watch.service; systemctl start raise-watch.service; rm /keep/raise/wakes.jsonl /keep/raise/went.json"
check 'raise status knows it when /keep does not any more, and counts it as one' '1 it went on in a second Linux with 1 of 1 machines' \
  "$(on 'raise status --json' | python3 -I -c 'import json, sys; s = json.load(sys.stdin); print(s["crashes"], (s["last_crash"] or {}).get("text"))')"
on 'rm /var/lib/raise/wakes.jsonl /var/lib/raise/went.json; systemctl start raise-watch.timer'

echo '== a place that is smaller than asked'
# Nobody can make it smaller while something is loaded.
on 'systemctl stop raise-watch.timer; raise disarm'
on "sudo sh -c 'echo $((256 << 20)) > /sys/kernel/kexec_crash_size'"
out=$(install "$sizes"); rc=$?
check 'the installer names both sizes' '1 1' "$rc $(grep -c "^FAIL  its place .*$second MiB .* 256 MiB (crashkernel=${second}M)" <<< "$out")"
out=$(on "sudo bash tree/raise/install/preflight.sh $sizes")
check 'and so does the list of needs' '1 failures: 1' "$(grep -c "^FAIL  its place .*$second MiB .* 256 MiB" <<< "$out") $(tail -1 <<< "$out")"
restart
check 'the next start closes /keep' '2 1 here 700' "$(closed)"
check 'and has the whole place again' yes "$([ "$(place)" -ge $((second << 20)) ] && echo yes)"

echo '== a start that finds no place for the second Linux'
# At each start Linux puts itself somewhere else, on a small server at times into the only piece that is large enough.
# Planted: pages that are taken out, one in each GiB of what is free.
holes=$(on 'sudo grep ": System RAM$" /proc/iomem' | while IFS=' -' read -r first last _; do
  for ((at = 0x$first + (1 << 30); at < 0x$last; at += 1 << 30)); do printf ' memmap=4K\\\\$%#x' $((at & ~4095)); done
done)
on "sudo sed -i 's/ crashkernel=${second}M/&$holes/' /boot/grub/grub.cfg"
restart
check 'planted: no free piece is as large' '0 0' "$(on 'cat /sys/kernel/kexec_crash_size /sys/kernel/kexec_crash_loaded' | xargs)"
check 'virtax runs' yes "$(alive)"
wanted="this start found no single free piece of $second MiB in the memory for the second Linux: restart this server"
check 'no second Linux waits, and the one reason says what to do' "1 0 NOT PROTECTED: $wanted" "$(armed)"
check 'raise status says no with it, and nothing else' '1 1 1' \
  "$(on 'raise status > said; echo $?; grep -c "^protected against a crash of this .*: no$" said; grep -c "^NOT PROTECTED: " said' | xargs)"
check 'and it is in the log' 1 "$(on "journalctl -b -u raise-arm.service | grep -c '$wanted'")"
on 'sudo update-grub' > /dev/null 2>&1
restart
check 'the next start has a place, and one is loaded' '0 1' "$(armed)"

echo '== nobody else loads a second Linux'
check 'no place of the dump tool is on the kernel line' crashkernel="${second}"M "$(on "grep -o 'crashkernel=[^ ]*' /proc/cmdline" | xargs)"
check 'what is loaded is ours' '0 1' "$(armed)"
check 'its services are off' masked "$(on 'systemctl is-enabled kdump-tools.service')"
out=$(on 'sudo bash /usr/lib/raise/dumps.sh check'); rc=$?
check 'and the check agrees' '0 0' "$rc ${#out}"
on 'printf "[Service]\\nExecStart=cp /proc/vmcore /var/tmp\\n" > /etc/systemd/system/planted-dumps.service; systemctl daemon-reload'
check 'one that nobody here knows is named by raise status' 1 "$(on 'raise status | grep -c "^NOT PROTECTED: planted-dumps.service reads /proc/vmcore"')"
# The installer ends before it switches anything off, so the part that does it is called alone too.
install "$sizes" > /dev/null
on 'bash /usr/lib/raise/dumps.sh off' > /dev/null
check 'and nothing of ours switches it off' static "$(on 'systemctl is-enabled planted-dumps.service')"
on 'rm /etc/systemd/system/planted-dumps.service; systemctl daemon-reload'
# shellcheck disable=SC2016 # it runs over there
check 'a search for such units that does not end well is a reason of its own' '1 1' \
  "$(on 'mkdir broken; printf "#!/bin/sh\\necho planted >&2; exit 2\\n" > broken/grep; chmod 755 broken/grep; PATH=$PWD/broken:$PATH bash /usr/lib/raise/dumps.sh check > said; echo $?
    grep -c "^NOT PROTECTED: not every file under" said; rm -r broken said' | xargs)"
on 'sudo systemctl unmask --quiet kdump-tools.service'
out=$(on 'sudo bash /usr/lib/raise/dumps.sh check'); rc=$?
check 'one that is switched on again is named' '1 NOT PROTECTED: kdump-tools.service' "$rc $(cut -d' ' -f1-3 <<< "$out")"
out=$(on "sudo bash tree/raise/install/preflight.sh $sizes")
check 'the list of needs has it too' '1 failures: 1' "$(grep -c '^FAIL  crash dumps' <<< "$out") $(tail -1 <<< "$out")"
install "$sizes" > /dev/null
check 'a further installation switches it off again' masked "$(on 'systemctl is-enabled kdump-tools.service')"

echo '== the kernel module that starts with the server'
# Nothing here loads it or gives it a word: that is up to the start of the server and to the file that the installer wrote.
running() { on "cd /sys/module/virtax_host && cat parameters/keep_state parameters/still_watched && grep -q . parameters/still && printf '%#x %#x\n' \$(cat parameters/keep_at parameters/keep_size)" 2>&1 | xargs; }
check 'it has the region and watches every processor' \
  "armed $(on nproc) $region $(areas REGION_SIZE)" "$(running)"
on "sudo sed -i 's/keep_at=/keep_ot=/' /etc/modprobe.d/raise.conf"
restart
check 'with a wrong word in the file it has none, and says so' 1 "$(running | grep -c '^.*are not used: .* 0')"
check 'and so does raise status' '1 0 1 1' "$(armed | grep -o '^[01] [01]') $(on 'raise status > said; echo $?; grep -c "^NOT PROTECTED: the module has no kept region" said' | xargs)"
install "$sizes" > /dev/null
check 'a further installation puts the word right' 1 "$(on "grep -c ' keep_at=$region ' /etc/modprobe.d/raise.conf")"

echo '== a warm restart keeps the file system'
on 'echo "SUBSYSTEM==\"mem\", KERNEL==\"zero\", RUN+=\"/usr/bin/sleep 60\"" > /etc/udev/rules.d/99-planted.rules'
restart
check 'planted: a device that needs long is not there yet, and the kept disk is' 'waits active' \
  "$(on 'udevadm settle --timeout=0 && echo there || echo waits; systemctl is-active keep.mount' | xargs)"
on 'rm /etc/udev/rules.d/99-planted.rules'
check 'the same file system' "/keep ext4 $id" "$(on 'findmnt -no TARGET,FSTYPE,UUID /keep' | tr -s ' ')"
check 'the mark is still there' here "$(on 'cat /keep/mark')"

echo '== a drive that hangs while the second Linux starts'
# Planted: what is copied goes to a drive of its own, and that one is held. This is a usual start, so the units are not there.
# shellcheck disable=SC2016 # it runs over there
check 'the watchdog is ready without it, and the copy is given up' '0 active timeout' "$(on 'systemctl stop raise-watch.timer raise-watch.service
  truncate -s 64M held; mkfs.ext4 -q held; mount -o loop held /var/lib/raise; echo planted > /keep/raise/wakes.jsonl
  cp /usr/lib/raise/units/raise-watchdog.service /usr/lib/raise/units/raise-remember.service /run/systemd/system; systemctl daemon-reload
  fsfreeze --freeze /var/lib/raise; systemctl start --no-block raise-remember; timeout 20 systemctl start raise-watchdog; echo $?
  systemctl show --property ActiveState --value raise-watchdog
  for _ in $(seq 90); do [ "$(systemctl show --property ActiveState --value raise-remember)" = activating ] || break; sleep 1; done
  systemctl show --property Result --value raise-remember; fsfreeze --unfreeze /var/lib/raise' | xargs)"
# The watchdog is in use from now on, so a restart comes next.
# shellcheck disable=SC2016 # it runs over there
on 'systemctl stop raise-watchdog raise-remember; systemctl reset-failed raise-remember; rm -f /run/finalrd/raise.finalrd /keep/raise/wakes.jsonl
  rm /run/systemd/system/raise-watchdog.service /run/systemd/system/raise-remember.service; systemctl daemon-reload
  for _ in $(seq 10); do umount /var/lib/raise && break; sleep 1; done; rm held'

echo '== a start without kept memory, chosen in the boot menu'
on 'grub-reboot raise-without'
restart
# GRUB leaves the empty word of our choice behind, and that is no trace of the installer.
on 'grub-editenv - unset next_entry'
check 'it has the line from before' "$usual_line" "$(line_now)"
out=$(on 'bash /usr/lib/raise/came-up.sh check'); rc=$?
check 'the check says what to do' '1 1' "$rc $(grep -c '^NOT PROTECTED: .* restart the server' <<< "$out")"
check 'virtax runs all the same, with ordinary memory in the place of the kept disk' "yes /keep ordinary-memory tmpfs $((1 << 30)) $tight" \
  "$(alive) $(ordinary)"
check 'raise status says why, and what to do' '1 1' \
  "$(on 'raise status > said; echo $?; grep -c "^NOT PROTECTED: the kept disk was refused because this start has no kept memory at .*: systemctl reboot$" said' | xargs)"
check 'and no second Linux is loaded' 0 "$(on 'cat /sys/kernel/kexec_crash_loaded')"
covers() { # whether usual memory of the Linux that runs begins no later than there and ends no earlier
  on 'cat /proc/iomem' | sed -n 's/^\([0-9a-f]*\)-\([0-9a-f]*\) : System RAM$/0x\1 0x\2/p' | while read -r first last; do
    [ $((first)) -gt $(($1)) ] || [ $((last + 1)) -lt $(($1 + (1 << 30))) ] || echo yes
  done
}
on 'grub-editenv - unset raise_state raise_good'
check 'GRUB has lost its note too, and the check says what to do' 1 "$(on 'bash /usr/lib/raise/came-up.sh check' | grep -c '^NOT PROTECTED: .*: call install.sh once more, then restart the server')"
out=$(install "$sizes"); rc=$?
check 'the installer brings it back, and it is no try' '0 1 ok' "$rc $(grep -c 'After a restart it is there again' <<< "$out") $(tried)"
check 'this start itself has lost what was there: the memory of the machines and of the kept disk is usual memory now' \
  'yes yes 1' "$(covers "$region") $(covers "$keep") $(on 'find /var/lib/raise/used | wc -l')"
restart
check 'the start after it says that the kept disk was used and is made anew: nothing on it is trusted, no machine is lost by that' \
  "/keep ext4 $id 1 gone 0" \
  "$(on 'findmnt -no TARGET,FSTYPE,UUID /keep; journalctl -b -o cat -u raise-keep | grep -c "^a start without kept memory has used it: a new file system"; [ -e /keep/mark ] || echo gone; find /var/lib/raise/used 2> /dev/null | wc -l' | xargs)"
check 'it has the kept memory again, and virtax runs' '1 yes' \
  "$(on 'cat /proc/cmdline' | grep -cF "memmap=1024M\$$region memmap=1024M!$keep crashkernel=${second}M") $(alive)"

echo '== devices that are not ours'
unused='systemctl stop keep.mount; ! mountpoint -q /keep'
on "$unused"; rc=$?
check 'what uses the kept disk ends with it' '0 inactive inactive inactive' "$rc $(on 'systemctl is-active virtax-storage virtax-worker raise-net' | xargs)"
# As after a start without our words, which must not make anything of somebody else's ours.
on ': > /var/lib/raise/used; sudo mke2fs -q -F -t ext4 -b 4096 -U 11111111-2222-3333-4444-555555555555 /dev/pmem0; sync'
other=$(on 'sudo sha256sum /dev/pmem0')
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'a file system with another id is refused' 1 $rc
check 'the refusal names it' 1 "$(grep -c '11111111-2222-3333-4444-555555555555' <<< "$out")"
check 'and it is untouched' "$other" "$(on 'sudo sha256sum /dev/pmem0')"
# As the bytes of a table of partitions over an older kept disk of ours, whose copies further in are still there.
on "sudo wipefs -qa /dev/pmem0; mke2fs -q -F -t ext4 -b 4096 -L keep -U $id /dev/pmem0; dd if=/dev/zero of=/dev/pmem0 bs=1M count=1 conv=notrunc status=none; echo 'label: gpt' | sfdisk -q /dev/pmem0; udevadm settle"
other=$(on 'sudo sha256sum /dev/pmem0')
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'a table of partitions over an old kept disk is refused too, and untouched' "1 1 $other" "$rc $(grep -c 'not ours is on it: .*gpt' <<< "$out") $(on 'sudo sha256sum /dev/pmem0')"
on 'sudo wipefs -qa /dev/pmem0; echo swap | sudo mkswap -q /dev/pmem0 > /dev/null 2>&1 || sudo mkswap /dev/pmem0 > /dev/null'
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'a device with any other content is refused' '1 1' "$rc $(grep -c 'not ours is on it: swap' <<< "$out")"
on 'sudo wipefs -qa /dev/pmem0; echo "label: gpt" | sfdisk -q /dev/pmem0; udevadm settle'
other=$(on 'sudo sha256sum /dev/pmem0')
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'so is one that is divided, and it is untouched' "1 1 $other" "$rc $(grep -c 'not ours is on it: .*gpt' <<< "$out") $(on 'sudo sha256sum /dev/pmem0')"
on 'sudo dd if=/dev/zero of=/dev/pmem0 bs=1M count=1024 status=none'
# Each time one thing that keep.sh asks is planted, for that one call: a program, or a file of the kernel's.
said=$(bash "$server" ssh "$n" 'bash -s' << 'THERE'
used=/var/lib/raise/used here=$(mktemp -d) sum=$(sha256sum /dev/pmem0)
cd "$here"
. /var/lib/raise/areas
call() { # call <name> <word of keep.sh> [<file>=<what is shown in its place>...]
  local name=$1 word=$2 plant mounts='' out rc
  shift 2
  for plant in "$@"; do mounts+="mount --bind ${plant#*=} ${plant%%=*} && "; done
  out=$(unshare -m bash -c "$mounts exec bash /usr/lib/raise/keep.sh $word" 2>&1); rc=$?
  echo "$name: $rc $([ -e "$used" ] && echo used || echo free) $([ "$sum" = "$(sha256sum /dev/pmem0)" ] && echo same || echo changed) $(xargs <<< "${out//\'/}")"
}
printf '#!/bin/sh\ncase "$*" in *skip=1023*) echo planted >&2; exit 1 ;; esac\nexec %s/dd "$@"\n' "$PWD" > no-end
printf '#!/bin/sh\ncase "$*" in *export*) exit 0 ;; esac\nexec %s/blkid "$@"\n' "$PWD" > no-name
cp /usr/bin/dd /usr/sbin/blkid .
chmod 755 no-end no-name
call unread '' /usr/bin/dd=no-end
call unnamed '' /usr/sbin/blkid=no-name
for ram in /sys/firmware/memmap/*; do [ $(($(cat "$ram/start"))) != $((0x100000000)) ] || break; done
for other in /sys/firmware/memmap/*; do [ "$(cat "$other/type")" = 'System RAM' ] || break; done
echo 'Persistent Memory' > battery
echo "$KEEP_AT" > from
printf '0x%x\n' $((KEEP_AT + 4095)) > to
for word in '' new; do
  call "battery-used$word" "$word" "$ram/type=battery"
  call "touched-used$word" "$word" "$other/start=from" "$other/end=to"
done
rm "$used"
call battery-empty '' "$ram/type=battery"
call touched-empty '' "$other/start=from" "$other/end=to"
sed 's/memmap=[^ ]*//g' /proc/cmdline > none
: > empty
sed "s/ : Persistent Memory (legacy)/ : System RAM/" /proc/iomem > taken
call other-battery used /proc/cmdline=none
call other-unread used /proc/cmdline=empty /proc/iomem=taken
call other-ours used /proc/iomem=taken
call other-taken used /proc/cmdline=none /proc/iomem=taken
THERE
)
echo "$said"
told() { # told <name> <what it says>
  sed -n "s/^$1: //p" <<< "$said" | grep -F -- "$2" | cut -d' ' -f1-3
}
check 'one that cannot be read is refused by name' '1 used same' "$(told unread 'the kept disk /dev/pmem0 was refused because it cannot be read')"
check 'and one of which blkid does not say what it found' '1 used same' "$(told unnamed 'refused because blkid found something and does not name it')"
for how in used usednew; do
  check "no file system is made in memory that the firmware calls something else ($how)" '1 used same' "$(told "battery-$how" 'the firmware does not call it usual memory of this server')"
  check "nor where it calls one page of it something else besides ($how)" '1 used same' "$(told "touched-$how" 'the firmware does not call it usual memory of this server')"
done
check 'also when nothing says that it was used' '1 free same 1 free same' \
  "$(told battery-empty 'the firmware does not call it usual memory of this server') $(told touched-empty 'the firmware does not call it usual memory of this server')"
check 'a start without it says that it was used only when Linux had it as usual memory, and knows its own words' \
  '0 free same 1 free same 0 free same 0 used same' "$(told other-battery '') $(told other-unread 'is empty') $(told other-ours '') $(told other-taken '')"
other=$(on 'sudo sha256sum /dev/pmem0')
# shellcheck disable=SC2016 # it runs over there
out=$(on 'sed "s/$/ raise.boot=x/" /proc/cmdline > second.line; second() { unshare -m sh -c "mount --bind second.line /proc/cmdline; exec \"\$@\"" - "$@"; echo "$?"; }
  second bash /usr/lib/raise/keep.sh; rm /var/lib/raise/used; second bash /usr/lib/raise/keep.sh; second bash /usr/lib/raise/keep.sh new; rm second.line; : > /var/lib/raise/used')
check 'in a second Linux nothing is made anew, not even an empty one, whoever asks' "1 1 1 $other" "$(grep -x '[0-9]*' <<< "$out" | xargs) $(on 'sudo sha256sum /dev/pmem0')"
check 'and each time it is said why' 3 "$(grep -c 'may hold the only copy of its machines' <<< "$out")"
on 'sudo sed -i "s/^KEEP_SIZE=.*/KEEP_SIZE=0x20000000/" /var/lib/raise/areas'
empty=$(on 'sudo sha256sum /dev/pmem0')
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'a device of another size is refused' 1 $rc
check 'the refusal names the size that is there' 1 "$(grep -c 'pmem0 at .* 1073741824 bytes' <<< "$out")"
on "sudo sed -i 's/^KEEP_SIZE=.*/KEEP_SIZE=0x40000000/; s/^KEEP_AT=.*/KEEP_AT=0x7000000000/' /var/lib/raise/areas"
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'a device in another place is refused' '1 1' "$rc $(grep -cE '(there is none|no kept memory) at 0x7000000000' <<< "$out")"
on 'rm /var/lib/raise/used'
check 'the empty device was not touched' "$empty" "$(on 'sudo sha256sum /dev/pmem0')"
on "sudo sed -i 's/^KEEP_AT=.*/KEEP_AT=$keep/' /var/lib/raise/areas"

echo '== lost memory'
restart
check 'an empty kept disk is made again with the same id' "/keep ext4 $id" "$(on 'findmnt -no TARGET,FSTYPE,UUID /keep' | tr -s ' ')"
# The storage server writes down at its start which one it is and what its pools are, and raise arm sets room aside.
check 'nothing is in it but what this start wrote' 'none yes' \
  "$(on 'find /keep -type f ! -path "/keep/raise/net.*" ! -path /keep/raise/spare ! -path /keep/storage/life ! -path /keep/storage/pools; echo none' | xargs) $(alive)"
check 'and a new list of the network' "active root 600 $newer" "$(listed)"

echo '== a kept disk of ours that is damaged'
sums() { on 'sudo sha256sum /dev/pmem0'; }
on "echo here > /keep/mark; $unused"
on 'sudo dd if=/dev/urandom of=/dev/pmem0 bs=4096 seek=1 count=20000 conv=notrunc status=none'
on 'sudo cp --sparse=always /dev/pmem0 /var/tmp/before'
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'it is refused, with the reason and the way out' '1 1 1' \
  "$rc $(grep -c 'was refused because it is damaged: e2fsck ended with' <<< "$out") $(grep -c 'keep.sh new' <<< "$out")"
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
on 'sudo dd if=/dev/zero of=/dev/pmem0 bs=4096 seek=32768 count=1 conv=notrunc status=none'
bad=$(sums)
out=$(on 'sudo /usr/lib/raise/keep.sh 2>&1'); rc=$?
check 'nor one that has lost the first copy of its record too' "1 1 $bad" "$rc $(grep -c 'damaged: its start is gone' <<< "$out") $(sums)"
restart
check 'virtax runs all the same, with ordinary memory in the place of the kept disk' "yes /keep ordinary-memory tmpfs $((1 << 30)) $tight" \
  "$(alive) $(ordinary)"
check 'and the disk is still untouched' "$bad" "$(sums)"
check 'raise status says why, and the way out' '1 1' \
  "$(on 'raise status > said; echo $?; grep -c "^NOT PROTECTED: the kept disk /dev/pmem0 was refused because it is damaged: its start is gone.*/keep.sh new" said' | xargs)"
one=$(state)
out=$(remove); rc=$?
check 'the removal refuses then: whether machines wait for a person is written on that disk' '1 1 1' \
  "$rc $(grep -c '^Whether machines wait .* the kept disk is not mounted: the kept disk /dev/pmem0 was refused because .*its start is gone' <<< "$out") $(grep -c 'grub-reboot raise-without .* Nothing was changed\.$' <<< "$out")"
check '  and all is as before' "$one" "$(state)"
wake=$(on 'bash /usr/lib/raise/arm.sh now > /dev/null; echo $?; cat /sys/kernel/kexec_crash_loaded /proc/sys/kernel/random/boot_id' | xargs)
check 'no second Linux can be loaded, so none finds what lies on that disk from before' '1 0' "${wake% *}"
on '(sleep 1; echo c > /proc/sysrq-trigger) > /dev/null 2>&1 &'
reach "${wake##* }"
check 'a crash ends in a usual start' '0 yes' "$(on 'grep -c raise.boot= /proc/cmdline') $(alive)"
check 'and the disk is untouched after it as well' "$bad" "$(sums)"
check 'a person may throw it away, also while virtax runs' '0 1' \
  "$(on 'bash /usr/lib/raise/keep.sh new > said; echo $?; raise status | grep -c "^NOT PROTECTED: the kept disk was refused at this start and is in order now.*systemctl reboot"' | xargs)"
restart
check 'the next start has it, without another step' "/keep ext4 $id" "$(on 'findmnt -no TARGET,FSTYPE,UUID /keep' | tr -s ' ')"
check 'with it virtax runs' yes "$(alive)"
check 'and a second Linux waits' '0 1' "$(armed)"
check 'and the list is kept' "active root 600 $newer" "$(listed)"
out=$(on 'sudo bash /usr/lib/raise/keep.sh new 2>&1'); rc=$?
check 'but not while it is in use' '1 1' "$rc $(grep -c 'systemctl stop keep.mount first' <<< "$out")"

echo '== the server ends right after a second Linux is loaded'
# Nothing gets the time to write what is still in memory alone. This is written just before, as by an installation.
id=$(on 'cat /proc/sys/kernel/random/boot_id')
timeout 180 bash "$server" ssh "$n" 'rm /usr/lib/raise/second-*.img; echo planted > /usr/local/lib/planted; bash /usr/lib/raise/arm.sh now > said 2>&1
  raise loaded > /dev/null && echo b > /proc/sysrq-trigger' < /dev/null > /dev/null 2>&1
reach "$id"
check 'the image and what was installed before it are whole on the drive' 'planted 0' \
  "$(on 'cat /usr/local/lib/planted; find /usr/lib/raise /usr/local /lib/modules -type f -size 0 -newer /var/lib/raise/areas | wc -l' | xargs)"
on 'rm -f /usr/local/lib/planted'

echo '== a kept disk that does not come'
disk=$(on 'findmnt -no UUID /keep')
# keep.sh is ours in all of these. What it calls is not, so that it breaks, waits, or finds no device.
broken() { # broken <program> <what it does>
  on "mkdir -p planted /etc/systemd/system/raise-keep.service.d; printf '#!/bin/sh\\n%s\\n' '$2' > planted/$1; chmod 755 planted/$1
    printf '[Service]\\nEnvironment=PATH=%s:/usr/sbin:/usr/bin:/sbin:/bin\\n' \"\$PWD/planted\" > /etc/systemd/system/raise-keep.service.d/planted.conf; sync"
}
whole_again() { on 'rm -rf planted /etc/systemd/system/raise-keep.service.d; sync'; }
runs_without() { # runs_without <what> <what raise status says> <seconds that raise-keep may take>
  local took
  restart
  check "$1: virtax runs all the same, with ordinary memory in its place" "yes /keep ordinary-memory tmpfs $((1 << 30)) $tight" "$(alive) $(ordinary)"
  check '  raise status says why' '1 1' "$(on "raise status > said; echo \$?; grep -c '^NOT PROTECTED: the kept disk was refused because $2' said" | xargs)"
  took=$(on "systemctl show --property InactiveExitTimestampMonotonic,InactiveEnterTimestampMonotonic raise-keep.service | cut -d= -f2 | sort -n | xargs" | awk '{ print int(($2 - $1) / 1000000) }')
  echo "  the start waited $took s"
  check "  and no start waits longer than $3 s for it" yes "$([ "$took" -le "$3" ] && echo yes)"
}
broken mount 'exit 32'
runs_without 'planted: it cannot be mounted' 'keep.sh ended with 32: ' 15
whole_again
broken blkid 'exec sleep infinity'
runs_without 'planted: keep.sh hangs' 'keep.sh did not come to its end in time: ' 40
whole_again
# Its driver is there before, from the first files of Linux.
broken modprobe 'echo namespace0.0 > /sys/bus/nd/drivers/nd_pmem/unbind'
runs_without 'planted: the device never appears' "there is none at $keep with $((1 << 30)) bytes, only: none" 20
check '  it is not there in truth' none "$(on 'ls /dev/pmem0 2> /dev/null || echo none')"
whole_again
restart
check 'the start after these has the kept disk again' "/keep ext4 $disk 0" "$(on 'findmnt -no TARGET,FSTYPE,UUID /keep; find /run/virtax/storage/unprotected /run/raise/refused 2> /dev/null | wc -l' | xargs)"
check 'and a second Linux waits' '0 1' "$(armed)"

echo '== a crash in the second after a step'
# A crash takes what is not on the drive yet. Planted as one would have left it after the step of an earlier installer that
# wrote the kernel's own answers to its errors beside our file: the copy for the way back is empty, our file is whole.
on 'sudo sh -c ": > /var/lib/raise/panics"'
# And the dump tool switched off and not named, as an earlier installer that masked it before it noted that left it.
on 'sudo sed -i "\#/kdump-tools.service\$#d" /var/lib/raise/links'
check 'planted: the dump tool is off, and nothing of ours names it' 'masked 0' \
  "$(on 'systemctl is-enabled kdump-tools.service; grep -c kdump-tools.service /var/lib/raise/links' | xargs)"
out=$(install "$sizes"); rc=$?
check 'a further installation writes the copy again, from what it noted before it changed anything' "0 $owned" \
  "$rc $(on 'sed "s/ = /:/; s/^kernel\.//" /var/lib/raise/panics | sort' | xargs)"
check '  and names the dump tool again, which was on before us' 1 "$(on 'grep -cx /etc/systemd/system/kdump-tools.service /var/lib/raise/links')"

echo '== the way back'
on 'mkdir /var/lib/raise/theirs; mount -t tmpfs none /var/lib/raise/theirs; echo theirs > /var/lib/raise/theirs/file; raise status | head -n 1 > was'
before=$(units) files=$(state)
out=$(remove); rc=$?
check 'not while a drive of somebody is mounted there, and the second Linux stays loaded' "1 1 $before $files 0 1 none" \
  "$rc $(grep -c '^Something is mounted at /var/lib/raise/theirs, .* Nothing was changed\.$' <<< "$out") $(units) $(state) $(armed) $(on 'raise status | head -n 1 | diff was - && echo none')"
on 'umount /var/lib/raise/theirs; rmdir /var/lib/raise/theirs'
one=$(state)
# A worker that runs takes the file of a machine away that the cluster does not have.
on 'systemctl stop virtax-worker && touch /keep/worker/m-1.json'
out=$(remove); rc=$?
check 'not while a machine waits for a person' '1 1' "$rc $(grep -c 'wait for a person: m-1 ' <<< "$out")"
check 'and nothing is changed' "$one" "$(state)"
# A folder that is there and does not read says nothing of who waits in it.
# shellcheck disable=SC2016 # it runs over there
out=$(on 'mkdir broken; printf "#!/bin/sh\\necho \"find: planted: Input/output error\" >&2; exit 1\\n" > broken/find; chmod 755 broken/find
  PATH=$PWD/broken:$PATH bash tree/raise/install/remove.sh 2>&1; echo $?; rm -r broken')
check 'not when that cannot be read' 'Whether machines wait for a person after a crash cannot be seen: find: planted: Input/output error. Nothing was changed. 1' "$(xargs <<< "$out")"
check '  and nothing is changed' "$one" "$(state)"
on 'rm /keep/worker/m-1.json && systemctl start virtax-worker; echo {} > /var/lib/virtax/raised/last.json; umount -R /boot'
out=$(remove); rc=$?
echo "$out"
check 'removal, which gives /boot its drive first and names what it cannot take away yet' '0 1 1 1' "$rc $(grep -c '^/boot had no drive .* has it again$' <<< "$out") $(grep -c 'Restart this server now' <<< "$out") $(grep -c 'rmdir /keep$' <<< "$out")"
check '  and the kernel answers its own errors as before us, before the next start too' "$owned" "$(owners)"
restart
check 'only the empty folder is left' 'yes gone' "$(on 'rmdir /keep && echo yes; [ -e /var/lib/virtax/raised/last.json ] || echo gone' | xargs)"
check 'the server is alive' yes "$(alive)"
on 'timeout 120 systemctl is-system-running --wait' > /dev/null
check 'settings, mounts, units and drivers are those from before' none "$(diff <(cat <<< "$usual") <(whole) && echo none)"
check 'the dump tool has its own second Linux again' '1 1' \
  "$(on 'cat /sys/kernel/kexec_crash_loaded; grep -c crashkernel= /proc/cmdline' | xargs)"
out=$(remove); rc=$?
check 'a further call finds nothing' '0 1' "$rc $(grep -c 'Nothing of ours is installed' <<< "$out")"

echo '== a boot menu on a RAID, where GRUB cannot note that a start failed'
bash "$server" ssh "$n" 'cat > raid.sh && sudo bash raid.sh' < tests/qemu/raid.sh > /dev/null 2>&1
restart
check 'GRUB starts the server from there' '/dev/md0 diskfilter mdraid1x' \
  "$(on 'findmnt -no SOURCE /boot; sudo grub-probe --target=abstraction /boot/grub 2> /dev/null' | xargs)"
usual_line=$(line_now)
out=$(on "sudo bash tree/raise/install/preflight.sh $sizes")
check 'the preflight says so and how the first start is made' '1 failures: 0' \
  "$(grep -c '^ok    way back .*cannot write to diskfilter mdraid1x' <<< "$out") $(tail -1 <<< "$out")"
out=$(install "$sizes --programs tree/programs"); rc=$?
check 'install, which names the way to the first start' '0 1 start' "$rc $(grep -c 'now with /usr/lib/raise/start.sh' <<< "$out") $(tried)"
restart
as_before 'a usual restart is with the line from before' 'was not made: /usr/lib/raise/start.sh'
on 'grub-editenv - set raise_state=try'
restart
as_before 'planted: the note says try. GRUB cannot write down that it tries, so it does not' 'was not restarted since the installation'
on 'grub-editenv - set raise_state=start'
first() { # the first start with kept memory, from the Linux that runs
  local id
  id=$(on 'cat /proc/sys/kernel/random/boot_id')
  on 'sudo /usr/lib/raise/start.sh' > /dev/null 2>&1
  reach "$id"
}
from=$(bash "$server" console "$n" --size)
on "sudo sed -i 's#\$# init=/bin/false#' /usr/lib/raise/line"
first
check 'planted: a line with which Linux ends in a panic, and Linux has begun with it' 1 "$(begun 'kho=off init=/bin/false')"
as_before 'the server came back by itself, with the line from before'
out=$(install "$sizes"); rc=$?
check 'a further installation says so, and the next start is a try again' '0 1 start' "$rc $(grep -c 'did not come up' <<< "$out") $(tried)"
first
check 'a good start has the kept memory and its disk' '1 1' \
  "$(on "grep -cF 'crashkernel=${second}M panic=10' /proc/cmdline; findmnt -n /keep | wc -l" | xargs)"
for _ in $(seq 60); do [ "$(tried)" != ok ] || break; sleep 1; done
check 'GRUB gets our line then' 'ok 0' "$(tried) $(on 'bash /usr/lib/raise/came-up.sh check' > /dev/null; echo $?)"
out=$(on 'sudo /usr/lib/raise/start.sh'); rc=$?
check 'there is no second first start' '1 1' "$rc $(grep -c 'has the kept memory already' <<< "$out")"
restart
check 'and every start through GRUB has it' 1 "$(on "grep -cF 'crashkernel=${second}M panic=10' /proc/cmdline")"
check 'virtax runs' yes "$(alive)"
# udev reads an array behind our rules, with a rule of its own, and that one can be planted without its read.
array() { # array: our tag on the array of /boot after udev has looked at it, its names, and whether /boot is still there
  # shellcheck disable=SC2016 # it runs over there
  on 'drive=$(findmnt -n -o SOURCE /boot); label=$(e2label "$drive") uuid=$(blkid -s UUID -o value "$drive")
    udevadm trigger --action=change --settle "$drive"; sleep 1; udevadm info -q property "$drive" | grep -c raise-second-look
    ls "/dev/disk/by-label/$label" "/dev/disk/by-uuid/$uuid" 2> /dev/null | wc -l; findmnt -n /boot | wc -l' | xargs
}
check 'udev reads the array as it does without us, and nothing says that our rules have helped' '0 2 1' "$(array)"
on 'mkdir -p /run/udev/rules.d; sed "/^IMPORT{builtin}=\"blkid\"/d" /usr/lib/udev/rules.d/63-md-raid-arrays.rules > /run/udev/rules.d/63-md-raid-arrays.rules
  udevadm control --reload'
check 'planted: udev does not read it, and with our rules its names stay, and /boot' '0 2 1' "$(array)"
on 'mv /etc/udev/rules.d/61-raise-names.rules /root/; udevadm control --reload'
check 'without them all are gone' '0 0 0' "$(array)"
on 'mv /root/61-raise-names.rules /etc/udev/rules.d/; rm /run/udev/rules.d/63-md-raid-arrays.rules; udevadm control --reload; bash /usr/lib/raise/boot.sh' > /dev/null
out=$(install "$sizes --machines 24"); rc=$?
check 'another size is a try here too' '0 1 start' "$rc $(grep -c 'with /usr/lib/raise/start.sh, because GRUB' <<< "$out") $(tried)"
restart
check 'and a usual restart is with the words from before' 1 "$(on "grep -cF 'crashkernel=${second}M panic=10' /proc/cmdline")"
first
check 'the first start with it has each word once' "1 1 $(areas SECOND_WORDS | tr -d "'")" \
  "$(on "grep -o 'memmap=1024M!' /proc/cmdline | wc -l; grep -o ' panic=10' /proc/cmdline | wc -l; grep -o 'crashkernel=[^ ]*' /proc/cmdline" | xargs)"
for _ in $(seq 60); do [ "$(tried)" != ok ] || break; sleep 1; done
restart
check 'then every start through GRUB has it' 'ok yes' "$(tried) $(placed "$more")"
out=$(remove); rc=$?
check 'removal' 0 $rc
restart
check 'the line is the one from before' "$usual_line" "$(line_now)"
check 'the server is alive, and GRUB has no note of ours' 'yes .' "$(alive) $(tried)."

echo "install: $passed ok, $failed failed"
[ "$failed" = 0 ]
