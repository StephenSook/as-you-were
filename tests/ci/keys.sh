#!/usr/bin/env bash
# keys.sh <key file> <folder of a round>: is a line of the server's key in any file that the round left?
# tests/rounds/look_for_keys.py is what looks, and says which packed files it opens. It first plants the lines of the key itself, and
# has to find them: a search that found nothing before it was proved says nothing. It never prints the key.
#   exit 0   no line of the key is in the folder
#   exit 1   it is, and the files are named
#   exit 2   the search could not be done, did not find what was planted, or could not open a file to its end
set -euo pipefail
[ $# = 2 ] || { echo 'usage: keys.sh <key file> <folder>'; exit 2; }
exec python3 -I "$(dirname "${BASH_SOURCE[0]}")/../rounds/look_for_keys.py" --names "$2" "$1"
