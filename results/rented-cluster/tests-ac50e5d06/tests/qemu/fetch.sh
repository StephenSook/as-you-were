# shellcheck shell=bash
# What the helper fetches of a release over HTTP, checked against a list that came another way, by ssh: never against the list
# that comes with it, which a party on the way could change together with a file. cluster.sh hands this to the helper.
fetch_checked() { # fetch_checked <url> <list> <file>...: each file into this folder, as the list says, or a refusal
  local url=$1 list=$2 f
  shift 2
  curl -fsS -o SHA256SUMS "$url/SHA256SUMS" || { echo 'the list of the release is not there: nothing is installed' >&2; return 1; }
  cmp -s SHA256SUMS "$list" || { echo 'the list of the release over HTTP is not the one that came by ssh: nothing is installed' >&2; return 1; }
  for f in "$@"; do
    curl -fsS -o "$f" "$url/$f" || { echo "$f could not be fetched: nothing is installed" >&2; return 1; }
    if [ "$(awk -v f="$f" '$2 == f' "$list" | wc -l)" != 1 ] || ! awk -v f="$f" '$2 == f' "$list" | sha256sum --check --quiet --status
    then
      echo "$f is not as the list that came by ssh says: nothing is installed" >&2
      return 1
    fi
  done
}
