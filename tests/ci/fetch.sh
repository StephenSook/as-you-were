# shellcheck shell=bash
# Sourced by tools.sh and headers.sh. Every download here has time limits, since a transfer that only
# stalls is no error for curl, and is checked against its pinned hash whatever server gave it. A place
# has 90 seconds: a job of 10 minutes must have time left for the next one.
curl_limits=(--connect-timeout 20 --speed-limit 50000 --speed-time "${AYW_STALL_SECONDS:-30}" --max-time 90)

fetch_any() { # fetch_any <sha256> <file to write> <addresses...>: in turn, until one gives the file
  local sum=$1 out=$2 address again=()
  shift 2
  # With one place only, curl tries it a second time after a timeout or a server error, never after a
  # refusal. With more places the next one is the second try.
  if [ $# = 1 ]; then again=(--retry 1); fi
  for address in "$@"; do
    if curl -fsSL "${curl_limits[@]}" "${again[@]}" -o "$out" "$address" && echo "$sum  $out" | sha256sum -c -; then
      return 0
    fi
    echo "not from $address"
    rm -f "$out"
  done
  return 1
}
