# shellcheck shell=bash
# Sourced by tools.sh, headers.sh and suite.sh. Every download here has time limits, since a transfer that only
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

# apt-get has no limit of its own for a transfer that goes on without an end. On 26 December 2026 a job stood in it for 14
# minutes and said nothing. On GitHub all of this took 8 to 22 seconds in 24 jobs. A try only loads, so it can be ended
# at any point. What installs is not tried again. sudo is outside, because only root may end what root runs.
packages() { # packages <names...>: installs these packages of Ubuntu, on a throwaway machine
  local try limit=(sudo timeout -k 10 "${AYW_APT_SECONDS:-60}") install=(apt-get install -y -qq --no-install-recommends)
  for try in 1 2 3; do
    # shellcheck disable=SC2016 # the inner shell expands this
    if "${limit[@]}" sh -c 'apt-get update -qq && "$@" > /dev/null' - "${install[@]}" --download-only "$@"; then
      "${limit[@]}" "${install[@]}" "$@" > /dev/null && return 0
      echo "apt-get did not install $* in ${AYW_APT_SECONDS:-60} seconds, or refused"
      return 1
    fi
    echo "apt-get did not load $* in ${AYW_APT_SECONDS:-60} seconds, or refused: try $try of 3"
  done
  return 1
}
