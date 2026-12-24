#!/usr/bin/env bash
# A server whose processors run the machines' interrupt controllers themselves is refused by name, and the file that
# switches it off wins over the one that virtax's installer writes.
# In a virtual server the processor never offers AVIC, so what KVM made of the option is read from another option of
# the same module, set in the same two files. That `avic` itself follows was seen only on a real server.
# Usage: apic.sh [number of the virtual server]
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 1
server=${SERVER:-tests/qemu/server.sh}
n=${1:-1}
passed=0 failed=0

on() { bash "$server" ssh "$n" "$1"; }
check() { # check <what> <wanted> <got>: two empty answers are no agreement
  if [ -n "$2" ] && [ "$2" = "$3" ]; then passed=$((passed + 1)); echo "ok    $1"; else
    failed=$((failed + 1)); printf 'FAIL  %s\n  wanted: %s\n  got:    %s\n' "$1" "$2" "$3"; fi
}
# A copy of what the script reads, with the values of a server that we do not have.
pretend() { # pretend <module> <parameter> <value>
  on "rm -rf /root/seen && mkdir -p /root/seen/sys/module/$1/parameters && echo '$3' > /root/seen/sys/module/$1/parameters/$2"
}
# A virtual server has kvm_amd or kvm_intel, whichever the processor below it needs.
module=$(on "sed -nE 's/^(kvm_amd|kvm_intel) .*/\1/p' /proc/modules")
[ -n "$module" ] || { echo 'no KVM in the virtual server'; exit 1; }
case $module in
  kvm_amd) option=avic theirs=/etc/modprobe.d/99-virtax-kvm-amd.conf ;;
  *) option=enable_apicv theirs=/etc/modprobe.d/99-virtax-kvm-intel.conf ;;
esac
on 'cat > /root/apic.sh' < raise/install/apic.sh || exit 1

echo '== refused by name'
for one in 'kvm_amd avic Y' 'kvm_intel enable_apicv Y'; do
  # shellcheck disable=SC2086 # three words
  pretend $one
  out=$(on 'SEEN=/root/seen bash /root/apic.sh check'); rc=$?
  read -r a b _ <<< "$one"
  check "$a with $b on is refused" 1 "$rc"
  check 'the reason names the module and the option' 1 "$(grep -c "^NOT PROTECTED: .*$a.*$b=Y" <<< "$out")"
done
pretend kvm_amd avic '(null)'
out=$(on 'SEEN=/root/seen bash /root/apic.sh check'); rc=$?
check 'a value that is no answer is refused' '1 1' "$rc $(grep -c '^NOT PROTECTED: ' <<< "$out")"
on 'rm -rf /root/seen && mkdir -p /root/seen/sys/module'
out=$(on 'SEEN=/root/seen bash /root/apic.sh check'); rc=$?
check 'a server without KVM is refused' '1 1' "$rc $(grep -c '^NOT PROTECTED: ' <<< "$out")"
pretend kvm_amd avic N
on 'SEEN=/root/seen bash /root/apic.sh check'; rc=$?
check 'with it off there is no refusal' 0 "$rc"
on 'bash /root/apic.sh check'; rc=$?
check 'nor on this virtual server as it is' 0 "$rc"

echo '== the last file wins'
on "echo 'options $module $option=1 nested=1' > $theirs"
asked() { on "modprobe --showconfig | sed -nE 's/^options $module(.*)/\1/p' | tr ' ' '\n' | sed -n 's/^$option=//p' | tail -1"; }
reload() { on "modprobe -r $module && modprobe $module && tr YN 10 < /sys/module/$module/parameters/nested"; }
check "virtax's file alone switches it on" 1 "$(asked)"
check 'and the module took its options' 1 "$(reload)"
out=$(on 'bash /root/apic.sh off'); rc=$?
echo "$out"
check 'off' 0 "$rc"
check 'now the last word is off' 0 "$(asked)"
# The same place in the row of files, with the option that a virtual server can show.
on "sed -i 's/^options $module .*/& nested=0/' /etc/modprobe.d/zz-raise-kvm.conf"
check 'and the module took the later file' 0 "$(reload)"
one=$(on 'bash /root/apic.sh off > /dev/null; sha256sum /etc/modprobe.d/zz-raise-kvm.conf; stat -c %Y /etc/modprobe.d/zz-raise-kvm.conf')
sleep 1.1
check 'a second call changes nothing' "$one" "$(on 'bash /root/apic.sh off > /dev/null; sha256sum /etc/modprobe.d/zz-raise-kvm.conf; stat -c %Y /etc/modprobe.d/zz-raise-kvm.conf')"

echo '== something later than ours'
on "echo 'options $module $option=1' > /etc/modprobe.d/zzz-later.conf"
out=$(on 'bash /root/apic.sh off'); rc=$?
check 'is seen and said' '1 1' "$rc $(grep -c "$option=1" <<< "$out")"
on "rm /etc/modprobe.d/zzz-later.conf $theirs /etc/modprobe.d/zz-raise-kvm.conf; modprobe -r $module; modprobe $module"

echo "apic: $passed ok, $failed failed"
[ "$failed" = 0 ]
