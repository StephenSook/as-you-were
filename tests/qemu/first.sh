#!/usr/bin/env bash
# The first program of the second Linux in a small virtual computer, with nothing of a server beside it.
#   first.sh consoles <raise-first>   does it reach the serial port also where the screen is the last console on the kernel
#                                     line, and does a console that takes nothing keep nobody waiting?
#   first.sh waits <raise-first>      what becomes of the server when the program that goes on with the machines never
#                                     ends? <raise-first> is the build that goes on whatever it found
#                                     (--features control-go-on-anyway). This takes three minutes and a half.
#   first.sh ends <raise-first>       the same build, with a program that ends badly: is it said why, and does the server stay
#                                     when a machine runs again?
#   first.sh restart <raise-first>    a driver hangs when the server restarts, does its watchdog end that? This takes two
#                                     minutes, and needs the headers of the kernel that runs.
# It needs /dev/kvm, and root for the kernel's file. KERNEL names another one.
# Exit code: 0 all as it has to be, 1 it is not.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[ $# = 2 ] || { sed -n '3,11s/^# //p' "$0" >&2; exit 2; }
first=$2
kernel=${KERNEL:-/boot/vmlinuz-$(uname -r)}
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
failed=0 devices=()
check() { # check <what> <wanted> <got>
  if [ "$2" = "$3" ]; then echo "ok    $1"; else printf 'FAIL  %s\n  wanted: %s\n  got:    %s\n' "$1" "$2" "$3"; failed=1; fi
}

image() { # image <folder>: the first program and what the folder has
  install -m 755 "$first" "$1/init"
  echo machines > "$1/keeps"
  (cd "$1" && find . -mindepth 1 | cpio -o -H newc --quiet) > "$1.cpio"
}

boot() { # boot <image> <what comes behind the serial port> <seconds> <words>...: until the restart, and how long that took
  local begun=$SECONDS
  timeout "$3" qemu-system-x86_64 -nodefaults -no-reboot -display none -vga std -enable-kvm -cpu host -m 1024 -smp 1 \
    -kernel "$kernel" -initrd "$1" -chardev "$2" -serial chardev:port \
    "${devices[@]}" -append "${*:4} quiet kho=off maxcpus=1 oops=panic panic=-1" < /dev/null > "$1.said" 2>&1 ||
    { cat "$1.said"; echo 'qemu ended with an error, or not at all'; }
  took=$((SECONDS - begun))
}

consoles() {
  local all file="file,id=port,path=$work/serial"
  mkdir "$work/image"
  image "$work/image"
  names() { # how often the kernel's name, its line and a reason are on the serial port
    local what
    for what in '^\[ *[0-9.]*\] Linux version ' '^\[ *[0-9.]*\] Kernel command line: ' '^raise-first: NOT GOING ON: '; do
      # ignored: none is an answer here.
      tr -d '\r' < "$work/serial" | grep -cE "$what" || true
    done | xargs
  }
  boot "$work/image.cpio" "$file" 60 console=tty0 console=ttyS0
  all=$(names)
  check 'where the serial port is the last console, it has all of it' '1 1 some' "$(sed -E 's/^(1 1) [1-9][0-9]*$/\1 some/' <<< "$all")"
  boot "$work/image.cpio" "$file" 60 console=ttyS0 console=tty0
  check 'where the screen is the last one, the serial port has all of it too' "$all" "$(names)"
  # Linux writes to one serial port only, however many are named.
  boot "$work/image.cpio" "$file" 60 console=ttyS0 console=ttyS1 console=tty0
  check 'the same with a serial port on the line that the kernel does not take' "$all" "$(names)"

  # A pipe that is full and that nobody reads: the port gets rid of nothing. Its input has a pipe of its own, because the
  # virtual computer would else read the full one empty.
  mkfifo "$work/full.in" "$work/full.out"
  exec 8<> "$work/full.in" 9<> "$work/full.out"
  python3 -I -c '
import fcntl, os
fcntl.fcntl(9, fcntl.F_SETFL, os.O_NONBLOCK)
try:
    while True: os.write(9, b"x")
except BlockingIOError: pass'
  for file in 'console=ttyS0 console=tty0' 'console=tty0 console=ttyS0'; do
    # shellcheck disable=SC2086 # these are words
    boot "$work/image.cpio" "pipe,id=port,path=$work/full" 60 $file
    check "one that takes nothing keeps nobody waiting ($file)" yes "$([ "$took" -lt 30 ] && echo yes || echo "$took s")"
    echo "(that start took $took s)"
  done
}

said() { tr -d '\r' < "$work/$1.serial" | grep -c "$2" || [ $? = 1 ]; }
one_goes_on='  1034 ms machine web-1 goes on'

with_next() { # with_next <kind>...: a start for each folder of these names, all at once
  local kind
  for kind; do
    # It stands for /next, and for the server's own system.
    "${CC:-cc}" -O2 -Wall -Wextra -Werror -static -o "$work/$kind/next" "$here/first/next.c"
    image "$work/$kind"
    (
      boot "$work/$kind.cpio" "file,id=port,path=$work/$kind.serial" 240 console=ttyS0
      echo "$took" > "$work/$kind.took"
    ) &
  done
  wait
  for kind; do
    tr -d '\r' < "$work/$kind.serial" | sed "s/^/$kind: /"
    echo "$kind: $(cat "$work/$kind.took") s"
  done
}

ends() {
  mkdir "$work"/{why,none,one,between,gone,unasked,blind,deaf}
  echo 'no machine goes on: web-1: it is torn' > "$work/why/why"
  echo '   812 ms the storage server is started' | tee "$work"/{none,between,unasked,deaf}/steps > /dev/null
  echo "$one_goes_on" | tee "$work"/{one,gone,blind}/steps "$work/blind/blind" > /dev/null
  touch "$work"/{none,one,between,gone,unasked,blind,deaf}/killed "$work"/{why,none,gone}/living "$work/deaf/deaf"
  echo web-1 | tee "$work"/{one,between}/living > /dev/null
  with_next why none one deaf
  with_next between gone unasked blind
  check 'its own words are the reason' 1 "$(said why '^raise-first: no machine goes on: web-1: it is torn (/next ended: exit status: 1); the server starts again$')"
  check 'when it was killed, it is what it did last' 1 \
    "$(said none '^raise-first: /next ended: signal: 9 (SIGKILL), after: the storage server is started; the server starts again$')"
  check 'when one goes on, its server stays' '1 1 1 0' \
    "$(said one '^raise-first: /next ended: .*, but there are machines that run again$') $(said one '^raise-first: it went on in a second Linux with 1 of 1 machines; the network did not come back with it$') $(said one '^planted: the own system runs') $(said one 'the server starts again')"
  # Who answers here is first/next.c. What the real one hears from real monitors is another test's.
  check 'also when it was killed before it had written that down, and a further call of it names the machine' '1 1 0' \
    "$(said between '^raise-first: it went on in a second Linux with 1 of 1 machines') $(said between '^planted: the own system runs') $(said between 'the server starts again')"
  check 'when nobody can say which machines run, one counts whose monitor listens' '1 1 1' \
    "$(said unasked '^raise-first: the monitors could not be asked which machines run$') $(said unasked '^raise-first: it went on in a second Linux with 1 of 1 machines') $(said unasked '^planted: the own system runs')"
  check 'also one that takes no more callers, and nobody waits for it' '1 1 yes' \
    "$(said deaf '^raise-first: it went on in a second Linux with 1 of 1 machines') $(said deaf '^planted: the own system runs') $([ "$(cat "$work/deaf.took")" -lt 60 ] && echo yes)"
  check 'and when that cannot be seen either, the server stays, because one may run' '1 1 0' \
    "$(said blind '^raise-first: /run/virtax/vmm: .*, so every machine that went on counts$') $(said blind '^planted: the own system runs') $(said blind 'the server starts again')"
  check 'a machine that has ended since its line was written keeps no server' '1 0' "$(said gone '; the server starts again$') $(said gone 'own system')"
}

waits() {
  mkdir "$work"/{none,one}
  echo "$one_goes_on" > "$work/one/steps"
  touch "$work/none/living"
  echo web-1 > "$work/one/living"
  with_next none one
  check 'no machine goes on: the server starts again, and says why' '1 0 yes' \
    "$(said none '^raise-first: /next did not end in 180 s; the server starts again$') $(said none 'own system') $([ "$(cat "$work/none.took")" -lt 230 ] && echo yes)"
  check 'one goes on: its server stays, and /next with it' '1 1 0' \
    "$(said one '^raise-first: /next did not end in 180 s, but there are machines that run again$') $(said one '^planted: the own system runs, and /next is still there$') $(said one 'the server starts again')"
}

restart() {
  local module
  cp "$here/../rounds/still/hang.c" "$work"
  echo 'obj-m := hang.o' > "$work/Makefile"
  make -s -C "/lib/modules/$(uname -r)/build" "M=$work" modules
  mkdir -p "$work/image/modules" "$work/image/raise"
  mv "$work/hang.ko" "$work/image/modules"
  module=$(modinfo -n i6300esb)
  zstd -q -d -o "$work/image/modules/i6300esb.ko" "$module"
  for module in hang i6300esb; do echo "$module.ko" > "$work/image/modules/$module"; done
  # It is loaded as a watchdog that the dead Linux had, and is none.
  echo hang > "$work/image/raise/watchdogs"
  image "$work/image"
  devices=(-device i6300esb)
  boot "$work/image.cpio" "file,id=port,path=$work/serial" 240 console=ttyS0 watchdog.stop_on_reboot=0
  tr -d '\r' < "$work/serial"
  check 'planted: a driver hangs in the restart' 1 "$(tr -d '\r' < "$work/serial" | grep -c 'hang: planted: this driver')"
  check 'the watchdog is named' 1 "$(tr -d '\r' < "$work/serial" | grep -c '^raise-first: i6300ESB timer ends this restart if it hangs')"
  check 'and it ends that after two minutes' yes "$([ "$took" -ge 100 ] && [ "$took" -lt 200 ] && echo yes || echo "$took s")"
}

case $1 in
  consoles) consoles ;;
  ends) ends ;;
  restart) restart ;;
  waits) waits ;;
  *) echo "there is no $1" >&2; exit 2 ;;
esac
exit "$failed"
