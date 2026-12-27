# shellcheck shell=bash
# Words that the scripts in here and tests/rounds/plain.sh share. Read in by them, not run by itself.
# Else a command that fails inside $(...) is passed over there, and what comes after it is taken for its result.
shopt -s inherit_errexit

# A script that ends by a command of which that was not expected says which one. Such an end must never read like a result.
broke_off_at() { # broke_off_at <line> <command> <its code>
  echo "STOPPED at ${BASH_SOURCE[1]##*/}:$1: ${2%%$'\n'*} (ended with $3)" >&2 || true # ignored: whoever reads this may be gone
}
set -E
trap 'broke_off_at "$LINENO" "$BASH_COMMAND" $?' ERR

die() { say "$*"; exit 1; }
of_virtax() { # of_virtax version|megabytes|sums: what virtax.txt says of the release that all of this goes by
  sed -n "s/^$1 \([0-9a-f.]*\)\$/\1/p" "${here:?}/virtax.txt" | grep . || die "$here/virtax.txt has no $1"
}
may_kvm() {
  [ -e /dev/kvm ] || die 'there is no /dev/kvm: this computer has no KVM, or is a virtual one that was given none'
  [ -w /dev/kvm ] || die "/dev/kvm is not ours to open: sudo usermod -aG kvm $(id -un), then log in again"
}
need() { command -v "$1" > /dev/null || die "$1 is missing (Ubuntu: apt-get install $2)"; }

own_folder() { # own_folder <path>: makes it if it is not there; stops when anybody else could have put something into it
  if [ ! -e "$1" ] && [ ! -L "$1" ]; then
    (umask 077 && mkdir -p "$1")
  fi
  [ ! -L "$1" ] || die "$1 is a link: name the folder itself"
  [ -d "$1" ] || die "$1 is not a folder"
  [ "$(stat -c %u "$1")" = "$(id -u)" ] || die "$1 belongs to $(stat -c %U "$1"), not to $(id -un): name another folder"
  [ "$(stat -c %a "$1")" = 700 ] || die "$1 is open to others: look at what lies in it, then chmod 700 it"
}

whole() { if [[ $1 = /* ]]; then echo "$1"; else echo "$PWD/$1"; fi; } # a path from the root on: programs here change folder

whole_line() { # whole_line <words>: the first line of the input that has them, and only when it is written to its end
  local line
  while IFS= read -r line; do
    if [[ $line = *"$1"* ]]; then
      printf '%s\n' "$line"
      return
    fi
  done
  return 1
}

serve() { # serve <folder> <file for its words> [address]: hands the folder out on this computer's loopback, or there; sets web (process) and port
  local folder at=${3:-127.0.0.1}
  folder=$(cd "$1" && pwd)
  : > "$2"
  # Python loads code from the folder it stands in. So it does not stand in this one, and -I takes such places out.
  (cd / && exec python3 -I -u -m http.server 0 --bind "$at" --directory "$folder") > "$2" 2>&1 6>&- 9>&- &
  web=$!
  for _ in $(seq 50); do
    port=$(sed -nE 's/.* port ([0-9]+) .*/\1/p' "$2")
    [ -z "$port" ] || return 0
    kill -0 "$web" 2> /dev/null || return 1
    sleep 0.1
  done
  return 1
}
