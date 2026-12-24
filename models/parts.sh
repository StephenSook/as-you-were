#!/usr/bin/env bash
# parts.sh json | check | page: the parts in which a build machine runs check.sh,
# twins.sh and loose.sh, so that no part takes long. Each part is a script and a word: the
# script then runs only the searches with that word in their name.
#   json   the parts as a list for a workflow
#   check  every search of the three scripts is in exactly one part
#   page   docs/MODELS.md gives for each finished search the number of states
#          that pins.txt holds
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

parts=(
  'check doors-two' 'check doors-three' 'check doors-3loss' 'check doors-ident' 'check doors-l'
  'check doors-back' 'check doors-all3' 'check doors-keep' 'check log-turns' 'check log-story'
  'check log-al'
  'twins doors-two-empty' 'twins doors-two-one-vote,doors-two-local,doors-two-early,doors-two-forgets,doors-two-fence,doors-two-no-'
  'twins doors-three-image-first-Safe' 'twins doors-three-image-first-Not' 'twins doors-three-resend'
  'twins doors-three-no' 'twins doors-three-one' 'twins doors-three-put' 'twins doors-three-short'
  'twins doors-ident' 'twins doors-late' 'twins doors-back'
  'twins log-turns' 'twins log-story' 'twins log-allback'
  'loose doors-two' 'loose log-turns-anyone' 'loose log-turns-cut' 'loose log-turns-own' 'loose log-allback,nocut'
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
    for script in check twins loose; do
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
  page)
    # The page gives a number of states for each finished search. It must be the
    # number that pins.txt holds, which a search has to find again to pass.
    rows=0
    while IFS='|' read -r _ name _ states _; do
      name=$(tr -d ' `' <<< "$name")
      states=$(tr -d ' ,' <<< "$states")
      pin=$(awk -F ' [|] ' -v n="$name" '$1 == n { print $3 }' pins.txt)
      [ -n "$pin" ] || { echo "docs/MODELS.md names the search $name, which has no line in pins.txt"; exit 1; }
      rows=$((rows + 1))
      [ "$pin" = "$states" ] || { echo "docs/MODELS.md says $states states for $name, pins.txt says $pin"; exit 1; }
    done < <(grep -E '^[|] `(doors|log)-' ../docs/MODELS.md)
    [ "$rows" -ge 10 ] || { echo "only $rows searches of the page have a pin, the check would prove nothing"; exit 1; }
    echo "docs/MODELS.md: the numbers of $rows searches are those of pins.txt"
    ;;
  *) echo 'parts.sh json | check | page'; exit 2 ;;
esac
