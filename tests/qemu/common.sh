# shellcheck shell=bash
# Words that image.sh and server.sh share. Read in by them, not run by itself.

die() { say "$*"; exit 1; }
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
