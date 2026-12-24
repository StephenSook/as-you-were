#!/usr/bin/env bash
# The first program of the second Linux in a small virtual computer, with nothing of a server beside it.
#   first.sh consoles <raise-first>   does it reach the serial port also where the screen is the last console on the kernel
#                                     line, and does a console that takes nothing keep nobody waiting?
# It needs /dev/kvm, and root for the kernel's file. KERNEL names another one.
# Exit code: 0 all as it has to be, 1 it is not.
set -euo pipefail

[ $# = 2 ] || { sed -n '3,4s/^# //p' "$0" >&2; exit 2; }
first=$2
kernel=${KERNEL:-/boot/vmlinuz-$(uname -r)}
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
failed=0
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
    -append "${*:4} quiet kho=off maxcpus=1 oops=panic panic=-1" < /dev/null > "$1.said" 2>&1 ||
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

case $1 in
  consoles) consoles ;;
  *) echo "there is no $1" >&2; exit 2 ;;
esac
exit "$failed"
