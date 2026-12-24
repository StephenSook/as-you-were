#!/usr/bin/env bash
# Does our kernel module follow the functions that it has to, for as long as a machine is kept, and how long does it take to
# begin? A crash round does not notice one that is not followed: a note is missing then, and that shows only when the crash
# comes within a few instructions. And the time counts for the first machine that is kept, which waits for it.
# Usage: hooks.sh <number of the virtual server> <times> <file for the list>
# The server is one of server.sh with our build and no machine. amdgpu is loaded there, whose functions are so many that a
# search by name goes through them for a second. The list has a line for each function that is followed while a machine is
# kept: where it begins, its name, its module, who follows it, and how many places and how many symbols have that name there.
# Two builds that follow the same have the same list, when nothing was loaded anew between them.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# = 3 && $1 =~ ^[1-9]$ && $2 =~ ^[1-9][0-9]*$ ]] || { sed -n '5s/^# *//p' "$0" >&2; exit 2; }
n=$1 times=$2 list=$3 bad=0
on() { bash "${SERVER:-$here/server.sh}" ssh "$n" "$@" < /dev/null; }
vx() { # its answer is shown only when it fails
  local answer
  answer=$(on "vx $*" 2>&1) || { echo "vx $*: $answer"; exit 2; }
}
check() { # check <what> <wanted> <got>
  if [ "$2" = "$3" ]; then echo "ok    $1"; else printf 'FAIL  %s\n  wanted: %s\n  got:    %s\n' "$1" "${2//$'\n'/; }" "${3//$'\n'/; }"; bad=$((bad + 1)); fi
}
# <function> <its module> <who follows it>
stopping='kdump_nmi_callback - virtax_still_stop
kdump_nmi_shootdown_cpus - virtax_still_ask'
kept='cpu_emergency_disable_virtualization - virtax_crash_all
kdump_nmi_callback - virtax_still_stop
kdump_nmi_shootdown_cpus - virtax_still_ask
kvm_apic_ack_interrupt [kvm] virtax_crash_takes
kvm_arch_vcpu_ioctl_run [kvm] virtax_crash_runs
kvm_check_and_inject_events [kvm] virtax_crash_hands
kvm_lapic_sync_from_vapic [kvm] virtax_crash_ends
kvm_pic_read_irq [kvm] virtax_crash_takes_old
kvm_vcpu_reset [kvm] virtax_crash_resets
svm_cancel_injection [kvm_amd] virtax_crash_takes_back'
followed() { # the kernel's own list, a line for each function; one that somebody else follows too has more than one "->" or none
  # shellcheck disable=SC2016 # for the server's own shell
  on 'awk '\''{ of = $2 ~ /^\[/ ? $2 : "-"; who = $0; if (gsub(/->/, "->", who) != 1) who = "?"; sub(/.*->/, "", who); sub(/\+.*/, "", who); print $1, of, who }'\'' \
    /sys/kernel/tracing/enabled_functions | LC_ALL=C sort'
}
places() { # the same with where each one begins, and in how many places its module has a function of that name
  # shellcheck disable=SC2016 # for the server's own shell
  followed | on_with_input 'while read -r name of who; do
      [ "$of" = - ] && has="^$name\$" || has="^$name \\$of\$"
      printf "%s %s %s %s places=%s symbols=%s\n" "$(awk -v n="$name" -v o="$of" '\''$3 == n && ($4 == "" ? "-" : $4) == o { print $1 }'\'' /proc/kallsyms | xargs)" \
        "$name" "$of" "$who" "$(grep -c "$has" /sys/kernel/tracing/available_filter_functions)" \
        "$(awk -v n="$name" -v o="$of" '\''$3 == n && ($4 == "" ? "-" : $4) == o'\'' /proc/kallsyms | wc -l)"
    done'
}
on_with_input() { bash "${SERVER:-$here/server.sh}" ssh "$n" "$@"; }
gone() { # waits until the last machine's functions are let go, which the kernel does some time after its end; what is left
  local left
  for _ in $(seq 60); do
    left=$(followed)
    [ "$left" != "$stopping" ] || break
    sleep 0.5
  done
  printf '%s\n' "$left"
}
took() { # what the monitor of the newest machine says its start took, in microseconds, with the time to be kept
  on "cat /run/virtax/vmm/*.log" | sed 's/\x1b\[[0-9;]*m//g' | grep 'the machine is made' | sort | tail -n 1 | grep -o 'started=[0-9]*' | cut -d= -f2
}

on 'modprobe amdgpu' || { echo "server $n has no amdgpu"; exit 2; }
# shellcheck disable=SC2016 # for the server's own shell
on 'echo "Linux $(uname -r), our kernel module $(cat /sys/module/virtax_host/srcversion)"'
echo "of amdgpu $(on "grep -c '\[amdgpu\]' /sys/kernel/tracing/available_filter_functions") functions can be followed"
check 'without a machine only the stop of the processors is followed' "$stopping" "$(followed)"
# shellcheck disable=SC2016 # for the server's own shell
machine=$(on 'set -e
  net=$(vx network create --json | jq -r .id)
  disk=$(vx disk copy $(cat /root/python.disk) --json | jq -r .id)
  vx disk wait $disk > /dev/null 2>&1
  vx machine create $disk --cpus 2 --memory 256M --net eth0=$net --wait --json -- sleep infinity 2> /dev/null | jq -r .id')
[ -n "$machine" ] || { echo "no machine could be made on server $n"; exit 2; }
check 'with one all are' "$kept" "$(followed)"
places | tee "$list"
check 'each name is there once in its module, as a place to follow and as a symbol' "$(wc -l <<< "$kept")" "$(grep -cE '^[0-9a-f]{16} .* places=1 symbols=1$' "$list")"
all=("$(took)")
right=0
for i in $(seq "$times"); do
  vx machine stop "$machine" --force --wait
  left=$(gone)
  vx machine start "$machine" --wait
  again=$(followed)
  all+=("$(took)")
  if [ "$left" = "$stopping" ] && [ "$again" = "$kept" ]; then right=$((right + 1)); else echo "$i: after its end: ${left//$'\n'/; }"; echo "$i: kept again: ${again//$'\n'/; }"; fi
  echo "$i: the start took ${all[-1]} us"
done
check 'and so each time that the last one goes and comes again' "$times" "$right"
check 'none of the probes that say where they begin is left' 0 "$(on 'wc -l < /sys/kernel/debug/kprobes/list')"
mapfile -t all < <(printf '%s\n' "${all[@]}" | sort -n)
echo "the start of a first machine that is kept: middle ${all[${#all[@]} / 2]} us, most ${all[-1]} us, of ${#all[@]} starts"
check 'that is under a tenth of a second' yes "$([ "${all[-1]}" -lt 100000 ] && echo yes || echo no)"
vx machine stop "$machine" --force --wait
vx machine remove "$machine" --disks boot
[ "$bad" = 0 ] || { echo "hooks: $bad wrong"; exit 1; }
echo 'hooks: all as it has to be'
