#!/usr/bin/env bash
# Whether machines that run on the processors of this server can be kept over a crash. Only this file decides it:
# preflight.sh asks it before anything is installed, raise loaded and raise status ask it from then on.
# Usage: processor.sh check   says NOT PROTECTED with the reason and ends with 1 when they cannot
set -euo pipefail
[ "${1:-}" = check ] || { sed -n '4s/^# //p' "$0" >&2; exit 2; }
words() { sed -n "/^$1/{s/^[^:]*: //p;q}" "${SEEN:-}/proc/cpuinfo"; }

flags=" $(words flags) " model=$(words 'model name')
if [[ $flags != *' svm '* ]]; then
  # raise-state refuses the others too: it knows only where kvm_amd has the state of a machine.
  echo "NOT PROTECTED: only machines on AMD processors are kept, and this one has no svm: ${model:-no name}"
  exit 1
fi
missing=
for flag in constant_tsc nonstop_tsc xsave; do [[ $flags == *" $flag "* ]] || missing+=" $flag"; done
[ -z "$missing" ] || { echo "NOT PROTECTED: the processor has no$missing: ${model:-no name}"; exit 1; }
# raise reads this last line: a file that is cut off would end with 0 too, and then it is not there.
[ -z "${RAISE_LOOKED:-}" ] || echo "$RAISE_LOOKED"
