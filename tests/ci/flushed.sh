#!/usr/bin/env bash
# flushed.sh <test program> [arguments]: runs a test of virtax's storage and reads from the kernel how it wrote the log of
# its disks. A machine is told that its write is done as soon as the call that wrote it returns, and the write has to
# outlive a power cut. No test sees that by itself: what was only in memory is read back all the same. So each write into a
# segment (a file in the folder "layers", written at a place in it) has to be one that returns only when the drive has it
# (RWF_DSYNC), and there has to be one. suite.sh runs the tests of flushed.txt through this.
set -uo pipefail
# A list of names runs no test.
case " ${*:2} " in *' --list '*) exec "$@" ;; esac
calls=$(mktemp)
strace -f --seccomp-bpf -qq -y -s 0 -e trace=pwrite64,pwritev,pwritev2 -e signal=none -o "$calls" "$@"
rc=$?
# "<... pwritev2 resumed>" is the end of a call that is counted where it begins.
all=$(grep -E '^[0-9]+ +pwrite[0-9v]+\([0-9]+<[^>]*/layers/' "$calls")
bare=$(grep -v 'RWF_DSYNC' <<< "$all")
rm -f -- "$calls"
n=$(grep -c . <<< "$all") without=$(grep -c . <<< "$bare")
echo "flushed: $n writes into the log, $without of them answered before the drive had it"
if [ "$rc" = 0 ] && { [ "$n" = 0 ] || [ "$without" != 0 ]; }; then
  sed -n '1,3s/^/flushed: /p' <<< "$bare"
  rc=1
fi
exit "$rc"
