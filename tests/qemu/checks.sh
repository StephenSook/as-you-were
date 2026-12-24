# shellcheck shell=bash
# Counting for the tests of these scripts. Read in by them, not run by itself. They set dir, their own folder.
: "${dir:=}"
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/common.sh"

bad=0 count=0 missed=0
ok() { count=$((count + 1)); echo "PASS  $1"; }
no() { count=$((count + 1)); bad=$((bad + 1)); echo "FAIL  $1"; }
# A place on the internet that does not answer says nothing about these scripts. So it is no failure, and never a success.
unreached() { count=$((count + 1)); missed=$((missed + 1)); echo "NOT REACHED  $1"; }
takes() { # takes <what> <command...>: it has to end well
  local what=$1 said gone
  shift
  if said=$("$@" 2>&1); then ok "$what"; return; fi
  # Not with a 404: then we ask for something that is not there.
  gone=$(grep -m1 -E '^E: Failed to fetch .*(  5[0-9][0-9]  |Could not connect|Connection (failed|timed out)|Temporary failure resolving)' <<< "$said" || [ $? = 1 ])
  if [ -n "$gone" ]; then unreached "$what: ${gone:0:160}"; else no "$what: $(tail -5 <<< "$said")"; fi
}
stops() { # stops <what> <word in the reason> <command...>: it has to end with an error, and say why
  local what=$1 word=$2 said
  shift 2
  [ -n "$word" ] || { no "$what: the test names no reason"; return; }
  if said=$("$@" 2>&1); then no "$what: it went on"; return; fi
  if grep -q -- "$word" <<< "$said"; then
    ok "$what: $(tail -1 <<< "$said" | sed "s,${dir:-^$},(folder),g" | cut -c1-120)"
  else
    no "$what, but says: $(tail -1 <<< "$said")"
  fi
}
says() { # says <what> <expected> <command...>: it has to print exactly this, and to end well
  local what=$1 want=$2 said code=0
  shift 2
  said=$("$@" 2>&1) || code=$?
  if [ "$code" != 0 ]; then no "$what: it ended with $code"; elif [ "$said" = "$want" ]; then ok "$what"; else no "$what: '$(tail -1 <<< "$said" | cut -c1-120)' and not '$want'"; fi
}
finish() { # finish <name> <how many there have to be at least>; with 2 when only a place on the internet was missing
  echo "$1: $((count - bad - missed)) of $count$([ "$missed" = 0 ] || echo ", $missed not reached")"
  [ "$bad" = 0 ] && [ "$count" -ge "$2" ] || exit 1
  [ "$missed" = 0 ] || exit 2
}
