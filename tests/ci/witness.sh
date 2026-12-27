#!/usr/bin/env bash
# The tests of the judges and of what they judge with, in parts that run side by side.
# witness.sh part <name>; witness.sh parts names the parts.
#   crash, plain   the files named here: they take the longest
#   a-to-d         the others of tests/rounds whose names begin so. They take as long as all that come after them
#   rest           every other test below tests/rounds, plus tests/pictures, tests/second-count, tests/k3s-count, tests/hundred and
#                  tests/commit
#   root           those of tests/qemu, on a throwaway machine: they make a network namespace and look at what is left of it
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
stop() { echo "witness: $1"; exit 1; }
crash=(test_crash.py test_crash_round.py test_deaf.py test_row.py test_row_beside.py)
plain=(test_accept.py test_again.py test_form.py test_judge.py test_plain.py test_provenance.py)
# One pattern for two parts: what the first one takes the second one leaves out. So a new file is always in one of them.
early='test_[a-d]*.py'

case ${1:-} in
  parts) printf '%s\n' crash plain a-to-d rest root; exit 0 ;;
  part) ;;
  *) stop 'witness.sh part <name> | witness.sh parts' ;;
esac
# A name here that no file has any more would be left out without a word.
for file in "${crash[@]}" "${plain[@]}"; do
  [ -f "tests/rounds/$file" ] || stop "there is no tests/rounds/$file"
done
# conftest.py lays the files of a test into memory. Those of a test that passed go at once: all of them together do not fit
# into the memory of a small computer, and then hundreds of tests fail for want of room.
keep=(-o tmp_path_retention_policy=failed)
named=("${crash[@]}" "${plain[@]}")
case ${2:-} in
  crash) python3 -m pytest -q "${keep[@]}" "${crash[@]/#/tests/rounds/}" ;;
  plain) python3 -m pytest -q "${keep[@]}" "${plain[@]/#/tests/rounds/}" ;;
  a-to-d)
    # An --ignore does not hold for a file that is named, so the files of the other parts are taken out here.
    files=()
    for file in tests/rounds/$early; do
      case " ${named[*]} " in *" ${file##*/} "*) ;; *) files+=("$file") ;; esac
    done
    [ -f "${files[0]:-}" ] || stop "no file is like $early"
    python3 -m pytest -q "${keep[@]}" "${files[@]}"
    ;;
  rest)
    python3 -m pytest -q "${keep[@]}" tests/rounds tests/pictures tests/second-count "${named[@]/#/--ignore=tests/rounds/}" \
      --ignore-glob="$PWD/tests/rounds/$early"
    # Two files of one name cannot be read in one call.
    python3 -m pytest -q tests/k3s-count
    python3 -m pytest -q tests/hundred
    python3 -m pytest -q tests/commit
    ;;
  root)
    sudo apt-get update -qq
    sudo apt-get install -y -qq --no-install-recommends qemu-utils > /dev/null
    # needs QEMU: test_try.py is in the job text
    sudo env "PATH=$PATH" "HOME=$HOME" python3 -m pytest -q tests/qemu --ignore=tests/qemu/test_try.py
    ;;
  *) stop "no part called ${2:-}" ;;
esac
