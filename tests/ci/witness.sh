#!/usr/bin/env bash
# The tests of the judges and of what they judge with, in parts that run side by side.
# witness.sh part <name>      runs one part; a job of GitHub is told which tests passed there
# witness.sh whole            reads what the parts said ($SAID, and $RESULT of them all): each test has to have passed in exactly one
#                             of them (which.py)
# witness.sh parts            names the parts
# witness.sh listed [name]    the names of the tests of one part, or of all tests, without running one. In the list of all, a line has the
#                             number that `whole` calls its place
#   crash, plain   the files named here: they take the longest
#   a-to-d, e-to-r the others of tests/rounds whose names begin so. In December 2026 the second of these took about as long as the rest
#   rest           every other test below tests/rounds, plus tests/pictures, tests/second-count, tests/k3s-count, tests/hundred and
#                  tests/commit
#   root           those of tests/qemu, on a throwaway machine: they make a network namespace and look at what is left of it
# A test that was skipped makes its part red: what it needs is missing on that machine.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
stop() { echo "witness: $1"; exit 1; }
parts=(crash plain a-to-d e-to-r rest root)
crash=(test_crash.py test_crash_round.py test_deaf.py test_row.py test_row_beside.py)
plain=(test_accept.py test_again.py test_form.py test_judge.py test_plain.py test_provenance.py)
# A name here that no file has any more would be left out without a word.
for file in "${crash[@]}" "${plain[@]}"; do
  [ -f "tests/rounds/$file" ] || stop "there is no tests/rounds/$file"
done
crash=("${crash[@]/#/tests/rounds/}") plain=("${plain[@]/#/tests/rounds/}")
named=("${crash[@]}" "${plain[@]}")
# These files by name, for three parts: what the first two take the last one leaves out. A pattern would not do, because it means
# more files to pytest than to this shell.
early=() middle=()
for file in tests/rounds/test_[a-d]*.py; do
  [ -f "$file" ] || stop 'no file of tests/rounds is for the part a-to-d'
  case " ${named[*]} " in *" $file "*) ;; *) early+=("$file") ;; esac
done
for file in tests/rounds/test_[e-r]*.py; do
  [ -f "$file" ] || stop 'no file of tests/rounds is for the part e-to-r'
  case " ${named[*]} " in *" $file "*) ;; *) middle+=("$file") ;; esac
done
# conftest.py lays the files of a test into memory. Those of a test that passed go at once: all of them together do not fit
# into the memory of a small computer, and then hundreds of tests fail for want of room.
keep=(-o tmp_path_retention_policy=failed)

told=$(mktemp -d)
trap 'rm -r "$told"' EXIT
more=() before=()
run() { # run <what to run>...: these tests have to pass, and how each of them ended is added to $told/$to
  "${before[@]}" python3 tests/ci/pytest_told.py "$told/$to" -q "${more[@]}" "$@" || stop "pytest ended with $?"
}
tests_of() { # tests_of <part>. Two files of one name cannot be read in one call
  case $1 in
    crash) run "${keep[@]}" "${crash[@]}" ;;
    plain) run "${keep[@]}" "${plain[@]}" ;;
    a-to-d) run "${keep[@]}" "${early[@]}" ;;
    e-to-r) run "${keep[@]}" "${middle[@]}" ;;
    rest) others "${named[@]}" "${early[@]}" "${middle[@]}" ;;
    root) run tests/qemu --ignore=tests/qemu/test_try.py ;; # needs QEMU: test_try.py is in the job text
    all) others; tests_of root ;;
  esac
}
others() { # others <file>...: all but those of root, without these files
  run "${keep[@]}" tests/rounds tests/pictures tests/second-count "${@/#/--ignore=}"
  run tests/k3s-count
  run tests/hundred
  run tests/commit
}
list() { # list <part>: only the names, to $told/<part>
  local to=$1 more=(--collect-only) out
  out=$(tests_of "$1" 2>&1) || { echo "$out"; stop "the tests of $1 cannot be listed"; }
}

case ${1:-} in
  parts) printf '%s\n' "${parts[@]}"; exit 0 ;;
  whole)
    [ "${RESULT:-}" = success ] || stop "the parts together ended with '${RESULT:-nothing}'"
    all=$(python3 tests/ci/which.py whole "${SAID:-}" "${parts[@]}" 2>&1) || stop "$all"
    echo "witness: ${#parts[@]} parts, $all"
    exit 0
    ;;
  part | listed) ;;
  *) stop 'witness.sh part <name> | whole | parts | listed [name]' ;;
esac
part=${2:-}
[ "$1$part" != listed ] || part=all
case " ${parts[*]} all " in *" $part "*) ;; *) stop "no part called $part" ;; esac
[ "$1$part" != partall ] || stop 'no part called all'
list "$part"
if [ "$1" = listed ]; then
  cut -f 2- "$told/$part" | LC_ALL=C sort
  exit 0
fi
list all

if [ "$part" = root ]; then
  sudo apt-get update -qq
  sudo apt-get install -y -qq --no-install-recommends qemu-utils > /dev/null
  before=(sudo env "PATH=$PATH" "HOME=$HOME")
fi
to=ran
tests_of "$part"
said=$(python3 tests/ci/which.py share "$told/all" "$told/$part" "$told/ran" 2>&1) || stop "$said"
echo "$part=$said" >> "${GITHUB_OUTPUT:-/dev/null}"
echo "witness: $(wc -l < "$told/ran") tests of $(wc -l < "$told/all"), all passed"
