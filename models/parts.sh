#!/usr/bin/env bash
# parts.sh json | check: the parts in which a build machine runs check.sh and
# twins.sh, so that no part takes long. Each part is a script and a word: the
# script then runs only the searches with that word in their name.
#   json   the parts as a list for a workflow
#   check  every search of both scripts is in exactly one part
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

parts=(
  'check doors-two' 'check doors-three' 'check doors-3loss' 'check doors-ident' 'check doors-l'
  'check doors-back' 'check doors-all3' 'check doors-keep' 'check log-turns' 'check log-story'
  'check log-al'
  'twins doors-two' 'twins doors-three-image' 'twins doors-three-resend' 'twins doors-three-no'
  'twins doors-three-one'
  'twins doors-ident' 'twins doors-late' 'twins doors-back'
  'twins log-turns' 'twins log-story' 'twins log-allback'
)

case ${1:-} in
  json)
    printf '['
    sep=''
    for p in "${parts[@]}"; do
      printf '%s{"script":"%s","word":"%s"}' "$sep" "${p%% *}" "${p##* }"
      sep=,
    done
    echo ']'
    ;;
  check)
    for script in check twins; do
      whole=$(LIST=1 bash "$script.sh" | sort)
      [ -n "$whole" ] || { echo "$script.sh names no search"; exit 1; }
      split=$(for p in "${parts[@]}"; do
        [ "${p%% *}" != "$script" ] || LIST=1 bash "$script.sh" "${p##* }"
      done | sort)
      if [ "$whole" != "$split" ]; then
        echo "the parts of $script.sh leave a search out or run one twice:"
        # ignored: diff ends with 1 because the lists differ, and the script fails on the next line
        diff <(echo "$whole") <(echo "$split") || true
        exit 1
      fi
      echo "$script.sh: $(wc -l <<< "$whole") searches, each in one part"
    done
    ;;
  *) echo 'parts.sh json | check'; exit 2 ;;
esac
