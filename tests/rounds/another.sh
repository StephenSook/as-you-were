#!/usr/bin/env bash
# Gives the test server that this runs on another kernel of Ubuntu 24.04, from its next start on, and says its release.
# cpu.sh and next.sh call it in the server when LINUX names a folder with the packages: image, modules and headers.
# Nothing is loaded from the network. What Ubuntu's own menu starts first is the newest kernel, and this one may be older.
# usage: another.sh <folder with the packages>
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive
said=$1/said.txt
dpkg --install "$1"/*.deb > "$said" 2>&1 || { tail -5 "$said" >&2; exit 1; }
release=$(dpkg-deb -f "$(ls "$1"/linux-modules-[0-9]*.deb)" Package)
release=${release#linux-modules-}
root=$(findmnt -n -o UUID /)
echo "GRUB_DEFAULT=\"gnulinux-advanced-$root>gnulinux-$release-advanced-$root\"" > /etc/default/grub.d/90-another.cfg
update-grub 2>> "$said"
echo "$release"
