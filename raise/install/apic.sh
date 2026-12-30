#!/usr/bin/env bash
# The processor can run a machine's interrupt controller itself: AVIC of AMD, APICv of Intel. What a guest did with it
# just before a crash is then partly in the processor alone, so a machine on such a server is not protected.
#   apic.sh check   says NOT PROTECTED with the reason and ends with 1, unless it is off here
#   apic.sh off     has it off from the next load of KVM on
#   apic.sh on      takes that back, also from the next load of KVM on
# virtax's installer writes /etc/modprobe.d/99-virtax-kvm-*.conf to have it on, again at each of its runs. When two
# files set one option the later name wins, so ours stands beside it and theirs is not touched.
set -euo pipefail
ours=/etc/modprobe.d/zz-raise-kvm.conf
seen=${SEEN:-}

check() {
  local module option value found=0 bad=0
  while read -r module option; do
    [ -d "$seen/sys/module/$module" ] || continue
    found=1
    value=$(cat "$seen/sys/module/$module/parameters/$option" 2> /dev/null) || value=
    case $value in
      N | 0) ;;
      *)
        echo "NOT PROTECTED: the processors of this server run the interrupt controllers of the machines themselves ($module $option=${value:-unknown})"
        bad=1
        ;;
    esac
  done <<< 'kvm_amd avic
kvm_intel enable_apicv'
  if [ "$found" = 0 ]; then
    echo 'NOT PROTECTED: neither kvm_amd nor kvm_intel is loaded, so what they do with interrupts is not known'
    bad=1
  fi
  return "$bad"
}

off() {
  local text new module option last bad=0
  text='options kvm_amd avic=0
options kvm_intel enable_apicv=0'
  if [ "$(cat "$ours" 2> /dev/null)" != "$text" ]; then
    new=$(mktemp /etc/modprobe.d/raise.XXXXXX)
    printf '%s\n' "$text" > "$new"
    chmod 644 "$new"
    mv "$new" "$ours"
  fi
  # A later file or the kernel's own line can still say something else.
  while read -r module option; do
    last=$(modprobe --showconfig | sed -nE "s/^options $module (.*)/\1/p" | tr ' ' '\n' | sed -n "s/^$option=//p" | tail -n 1)
    [ "$last" = 0 ] || { echo "$ours is there, but something later says $module $option=$last"; bad=1; }
  done <<< "$(sed -nE 's/^options ([a-z_]+) ([a-z_]+)=0$/\1 \2/p' <<< "$text")"
  [ "$bad" = 0 ] || return 1
  echo "$ours switches it off. It counts from the next load of KVM on, at the latest after a restart."
}

case ${1:-} in
  check) check ;;
  off) off ;;
  on) rm -f "$ours" ;;
  *) echo 'usage: apic.sh check | off | on'; exit 2 ;;
esac
# raise reads this last line: a file that is cut off would end with 0 too, and then it is not there.
[ "$1" != check ] || [ -z "${RAISE_LOOKED:-}" ] || echo "$RAISE_LOOKED"
