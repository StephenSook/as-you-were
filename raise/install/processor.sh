#!/usr/bin/env bash
# Whether machines that run on the processors of this server can be kept over a crash. Only this file decides it:
# preflight.sh asks it before anything is installed, raise loaded and raise status ask it from then on.
# Usage: processor.sh check   says NOT PROTECTED with the reason and ends with 1 when they cannot
set -euo pipefail
[ "${1:-}" = check ] || { sed -n '4s/^# //p' "$0" >&2; exit 2; }
words() { sed -n "/^$1/{s/^[^:]*: //p;q}" "${SEEN:-}/proc/cpuinfo"; }

flags=" $(words flags) " model=$(words 'model name')
if [[ $flags != *' svm '* && $flags != *' vmx '* ]]; then
  echo "NOT PROTECTED: the processor runs no machines, it has neither svm nor vmx: ${model:-no name}"
  exit 1
fi
missing=
for flag in constant_tsc nonstop_tsc xsave; do [[ $flags == *" $flag "* ]] || missing+=" $flag"; done
[ -z "$missing" ] || { echo "NOT PROTECTED: the processor has no$missing: ${model:-no name}"; exit 1; }
